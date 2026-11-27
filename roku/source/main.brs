' NEXUS — Roku SceneGraph VOD channel entry point
sub Main(args as Dynamic)
    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.setMessagePort(port)

    cfg = LoadConfig()
    g = screen.getGlobalNode()
    viewer = ViewerIdentity()
    g.addFields({ cdn: cfg.cdn, appVersion: "1.1.0", compatAudio: NeedsCompatAudio(cfg), viewerId: viewer.id, viewerName: viewer.name })

    scene = screen.CreateScene("MainScene")
    screen.show()

    while true
        msg = wait(0, port)
        if type(msg) = "roSGScreenEvent" and msg.isScreenClosed() then return
    end while
end sub

' A stable id for this device's viewer profile (used by the recommendation agent via the CDN's MCP server).
function ViewerIdentity() as Object
    sec = CreateObject("roRegistrySection", "nexus")
    id = sec.Read("viewerId")
    if id = "" then
        di = CreateObject("roDeviceInfo")
        id = "tv-" + Left(LCase(di.GetRandomUUID().Replace("-", "")), 10)
        sec.Write("viewerId", id)
        sec.Flush()
    end if
    di = CreateObject("roDeviceInfo")
    name = ""
    if FindMemberFunction(di, "GetFriendlyName") <> invalid then name = di.GetFriendlyName()
    if name = invalid or name = "" then name = di.GetModelDisplayName()
    if name = invalid or name = "" then name = "Roku"
    return { id: id, name: name }
end function

' The CDN address is written into pkg:/config.json by build.sh (your Mac's LAN IP).
function LoadConfig() as Object
    cfg = { cdn: "http://127.0.0.1:8787", compatAudio: "auto" }
    raw = ReadAsciiFile("pkg:/config.json")
    if raw <> invalid and raw <> "" then
        j = ParseJson(raw)
        if j <> invalid and j.cdn <> invalid and j.cdn <> "" then cfg.cdn = j.cdn
        if j <> invalid and j.compatAudio <> invalid then cfg.compatAudio = LCase(j.compatAudio)
    end if
    return cfg
end function

' Dolby Digital: real Roku players decode AC3 (or pass it to a receiver). BrightScript Simulator
' plays video through Chromium, which can't, and reports that via CanDecodeAudio - in that case
' the app asks the CDN for its AAC "simulator copy" of AC3/E-AC3 titles.
function NeedsCompatAudio(cfg as Object) as Boolean
    if cfg.compatAudio = "always" then return true
    if cfg.compatAudio = "never" then return false
    di = CreateObject("roDeviceInfo")
    r = di.CanDecodeAudio({ Codec: "ac3" })
    return (r = invalid or r.result <> true)
end function

' NEXUS — Roku SceneGraph VOD channel entry point
sub Main(args as Dynamic)
    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.setMessagePort(port)

    cfg = LoadConfig()
    g = screen.getGlobalNode()
    viewer = ViewerIdentity()
    g.addFields({ cdn: cfg.cdn, appVersion: "1.1.0", compatAudio: NeedsCompatAudio(cfg), viewerId: viewer.id, viewerName: viewer.name,
                  screenName: "Home", appMem: {} })
    ' profiles build (config "profiles": true): viewerId becomes the chosen profile's viewer ("<tv>~<profile>"),
    ' deviceId stays the TV's. A profile is picked after the intro (ProfilePicker).
    g.addFields({ profilesOn: cfg.profiles, deviceId: viewer.id, deviceName: viewer.name, profileId: "main",
                  profileKind: "adult", profileName: "", profileAvatar: "" })

    g.addField("keyPing", "boolean", true)        ' screensaver idle clock (KeyPing in Utils.brs)
    g.addField("ssChanged", "boolean", true)
    scene = screen.CreateScene("MainScene")
    screen.show()

    hb = HeartbeatInit(port)
    while true
        msg = wait(1000, port)
        if type(msg) = "roSGScreenEvent" and msg.isScreenClosed() then return
        if type(msg) = "roAppMemoryNotificationEvent" then hb.warning = HbStr(msg.GetInfo().memoryLevel)
        HeartbeatTick(hb, g, viewer)
    end while
end sub

' ---- device heartbeat: every 5 s the app tells the CDN it is running, with its own memory view
' (roAppMemoryMonitor). The CDN then polls the Roku's developer ECP for CPU and memory
' (cdn/devperf.py) and hands the figures back to stats for nerds.
function HeartbeatInit(port as Object) as Object
    hb = { port: port, last: 0, clock: CreateObject("roTimespan"), xfer: invalid, mon: invalid, warning: "",
           di: CreateObject("roDeviceInfo") }
    mon = CreateObject("roAppMemoryMonitor")
    if mon <> invalid then
        hb.mon = mon
        if FindMemberFunction(mon, "EnableMemoryWarningEvent") <> invalid then
            mon.SetMessagePort(port)
            mon.EnableMemoryWarningEvent(true)
        end if
    end if
    hb.clock.Mark()
    hb.last = -10000
    return hb
end function

function AppMemory(hb as Object) as Object
    out = {}
    mon = hb.mon
    if mon = invalid then return out
    if FindMemberFunction(mon, "GetMemoryLimitPercent") <> invalid then out.limitPercent = mon.GetMemoryLimitPercent()
    if FindMemberFunction(mon, "GetChannelAvailableMemory") <> invalid then out.availableKB = mon.GetChannelAvailableMemory()
    if FindMemberFunction(mon, "GetChannelMemoryLimit") <> invalid then
        lim = mon.GetChannelMemoryLimit()
        if lim <> invalid then
            for each k in lim
                out[k] = lim[k]
            end for
        end if
    end if
    if hb.warning <> "" then out.warning = hb.warning
    return out
end function

function HbStr(v as Dynamic) as String
    if v = invalid then return ""
    if type(v) = "String" or type(v) = "roString" then return v
    if GetInterface(v, "ifToStr") <> invalid then return v.ToStr()
    return ""
end function

sub HeartbeatTick(hb as Object, g as Object, viewer as Object)
    now = hb.clock.TotalMilliseconds()
    if now - hb.last < 5000 then return
    hb.last = now
    mem = AppMemory(hb)
    g.appMem = mem
    body = { viewer: viewer.id, name: viewer.name, model: hb.di.GetModel(), screen: g.screenName, app: mem,
             version: g.appVersion }
    if FindMemberFunction(hb.di, "GetModelDisplayName") <> invalid then body.modelName = hb.di.GetModelDisplayName()
    if FindMemberFunction(hb.di, "GetOSVersion") <> invalid then
        v = hb.di.GetOSVersion()
        if v <> invalid then body.os = HbStr(v.major) + "." + HbStr(v.minor) + "." + HbStr(v.revision)
    end if
    x = CreateObject("roUrlTransfer")
    x.SetUrl(g.cdn + "/api/device/heartbeat")
    x.SetMessagePort(hb.port)
    x.AddHeader("Content-Type", "application/json")
    x.AsyncPostFromString(FormatJson(body))
    hb.xfer = x                                  ' keep it alive until the next beat
end sub

' A stable id for this device's viewer profile (used by the recommendation agent via the CDN's MCP server).
' "tvd-" ids come from the Roku's publisher id (the same for every build sideloaded with this developer
' account, so watch history survives a re-install, which wipes the app's registry). Where that isn't
' available (e.g. a simulator) a random "tv-" id is kept in the registry as before.
function ViewerIdentity() as Object
    di = CreateObject("roDeviceInfo")
    id = ""
    if FindMemberFunction(di, "GetPublisherId") <> invalid then
        pub = di.GetPublisherId()
        if pub <> invalid and pub <> "" then
            ba = CreateObject("roByteArray")
            ba.FromAsciiString("nexus-viewer:" + pub)
            md = CreateObject("roEVPDigest")
            md.Setup("sha1")
            id = "tvd-" + Left(LCase(md.Process(ba)), 10)
        end if
    end if
    sec = CreateObject("roRegistrySection", "nexus")
    if id = "" then id = sec.Read("viewerId")
    if id = "" then
        id = "tv-" + Left(LCase(di.GetRandomUUID().Replace("-", "")), 10)
    end if
    if sec.Read("viewerId") <> id then
        sec.Write("viewerId", id)
        sec.Flush()
    end if
    name = ""
    if FindMemberFunction(di, "GetFriendlyName") <> invalid then name = di.GetFriendlyName()
    if name = invalid or name = "" then name = di.GetModelDisplayName()
    if name = invalid or name = "" then name = "Roku"
    return { id: id, name: name }
end function

' The CDN address is written into pkg:/config.json by build.sh (your Mac's LAN IP).
function LoadConfig() as Object
    cfg = { cdn: "http://127.0.0.1:8787", compatAudio: "auto", profiles: false }
    raw = ReadAsciiFile("pkg:/config.json")
    if raw <> invalid and raw <> "" then
        j = ParseJson(raw)
        if j <> invalid and j.cdn <> invalid and j.cdn <> "" then cfg.cdn = j.cdn
        if j <> invalid and j.compatAudio <> invalid then cfg.compatAudio = LCase(j.compatAudio)
        if j <> invalid and j.profiles <> invalid then cfg.profiles = (j.profiles = true)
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

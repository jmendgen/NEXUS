' NEXUS-TestApp only: the fault injector (see TestAgent.xml). Every fault here is deliberate.
sub init()
    m.stage = m.top.findNode("stage")
    m.info = m.top.findNode("info")
    m.infoBox = m.top.findNode("infoBox")
    SetFont(m.top.findNode("chip"), 12, true)
    SetFont(m.info, 15, true)
    m.go = m.top.findNode("go")
    m.go.observeField("fire", "execute")
    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire", "onTick")
    m.after = m.top.findNode("after")
    m.after.observeField("fire", "onAfter")
    m.seen = {}
    m.plan = invalid
    m.pings = 0
    m.count = 0
    m.videos = []
    m.helpers = []
    m.beat = CreateObject("roSGNode", "TestTask")
    m.beat.mode = "beat"
    m.beat.launchId = Left(CreateObject("roDeviceInfo").GetRandomUUID().Replace("-", ""), 10)
    m.beat.observeField("plan", "onPlan")
    m.beat.control = "run"
end sub

sub showInfo(text as String)
    m.info.text = text
    m.infoBox.visible = true
end sub

sub setPhase(phase as String, note = "" as String)
    m.beat.phase = phase
    m.beat.note = note
end sub

' ---- a plan from the CDN: { id, scenario, name, seconds, title, mb, count }
sub onPlan(ev as Object)
    p = ev.getData()
    if p = invalid or p.id = invalid then return
    id = AnyToStr(p.id)
    if m.seen.DoesExist(id) then return
    m.seen[id] = true
    stopAll()
    m.beat.runId = id
    if AnyToStr(p.scenario) = "stop" then
        setPhase("stopped")
        m.infoBox.visible = false
        return
    end if
    m.plan = p
    setPhase("starting")
    showInfo("TEST  ·  " + UCase(AnyToStr(p.name)) + "  ·  STARTS IN A MOMENT")
    m.go.control = "start"          ' a beat goes out first, so the CDN knows the fault began
end sub

function num(v as Dynamic, fallback as Integer) as Integer
    n = Int(AnyToNum(v))
    if n <= 0 then return fallback
    return n
end function

sub execute()
    p = m.plan
    if p = invalid then return
    s = AnyToStr(p.scenario)
    setPhase("fault", s)
    showInfo("TEST  ·  " + UCase(AnyToStr(p.name)))
    ' -------- 1  BrightScript runtime errors
    if s = "err-invalid" or s = "err-startup" then
        target = invalid
        target.findNode("poster")                 ' "Dot operator attempted with invalid…"
    else if s = "err-type" then
        count = "4"
        total = count + 2                         ' type mismatch: String + Integer
        m.count = total
    else if s = "err-recursion" then
        dive(1)                                   ' stack overflow
    else if s = "err-stale" then
        staleCallback()
    ' -------- 2  memory
    else if s = "mem-textures" then
        m.mode = "textures"
        m.tick.control = "start"
    else if s = "mem-nodes" then
        m.mode = "nodes"
        m.leak = CreateObject("roSGNode", "ContentNode")
        m.tick.control = "start"
    else if s = "mem-json" then
        t = CreateObject("roSGNode", "TestTask")
        t.mode = "json"
        t.mb = num(p.mb, 24)
        t.observeField("progress", "onJsonProgress")
        t.control = "run"
        m.helpers.Push(t)
    else if s = "mem-play" then
        playTitle(AnyToStr(p.title), false)
        m.after.duration = num(p.seconds, 10)
        m.after.control = "start"                 ' then textures pile up while the video plays
    ' -------- 3  blocked screen (watchdog)
    else if s = "block-loop" or s = "block-startup" then
        busy(num(p.seconds, 30))
        setPhase("survived", "the screen was blocked and came back")
        showInfo("TEST  ·  " + UCase(AnyToStr(p.name)) + "  ·  THE SCREEN CAME BACK")
    else if s = "block-sync" then
        x = CreateObject("roUrlTransfer")        ' a Roku refuses this on the render thread
        x.SetUrl(m.global.cdn + "/api/test/slow?ms=" + (num(p.seconds, 30) * 1000).ToStr())
        r = x.GetToString()
        setPhase("survived", "the network call returned " + Len(r).ToStr() + " bytes")
    else if s = "block-storm" then
        t = CreateObject("roSGNode", "TestTask")
        t.mode = "storm"
        t.target = m.top
        t.count = num(p.count, 300000)
        t.observeField("progress", "onStormProgress")
        t.control = "run"
        m.helpers.Push(t)
        busy(num(p.seconds, 4))                   ' keep the render thread busy while the task waits on it
    ' -------- 4  playback failures that nothing handles
    else if s = "vid-missing" then
        playUrl(m.global.cdn + "/api/test/missing.m3u8", "hls", true)
    else if s = "vid-corrupt" then
        playUrl(m.global.cdn + "/api/test/corrupt.m3u8", "hls", true)
    else if s = "vid-two" then
        playTitle(AnyToStr(p.title), true)
        m.after.duration = num(p.seconds, 8)
        m.after.control = "start"                 ' then a second decoder starts
    end if
end sub

' ---- 1: helpers that crash on purpose
sub dive(depth as Integer)
    dive(depth + 1)
end sub

sub staleCallback()
    m.victim = CreateObject("roSGNode", "Group")
    lbl = CreateObject("roSGNode", "Label")
    lbl.id = "msg"
    m.victim.appendChild(lbl)
    m.stage.appendChild(m.victim)
    t = ApiGet("/api/test/slow?ms=1500", "onStaleResult")
    m.helpers.Push(t)
    m.stage.removeChild(m.victim)                ' the view goes away before its data arrives…
    m.victim = invalid
end sub

sub onStaleResult(ev as Object)
    m.victim.findNode("msg").text = "loaded"     ' …and the late result is applied to it anyway
end sub

' ---- 2: memory
sub onTick()
    if m.mode = "textures" then
        for i = 1 to 2
            m.count = m.count + 1
            pst = CreateObject("roSGNode", "Poster")
            pst.width = 96
            pst.height = 54
            k = (m.count - 1) MOD 117
            pst.translation = [20 + (k MOD 13) * 98, 40 + Int(k / 13) * 62]
            pst.uri = m.global.cdn + "/api/test/image/" + m.count.ToStr() + ".png?w=1920&h=1080"   ' no loadWidth: full-size texture
            m.stage.appendChild(pst)
        end for
        mb = Int(m.count * 1920 * 1080 * 4 / 1048576)
        showInfo("TEST  ·  " + UCase(AnyToStr(m.plan.name)) + "  ·  " + m.count.ToStr() + " FULL-SIZE IMAGES  ·  ~" + mb.ToStr() + " MB OF TEXTURES")
        m.beat.note = m.count.ToStr() + " images, ~" + mb.ToStr() + " MB"
    else if m.mode = "nodes" then
        for i = 1 to 4000
            c = m.leak.createChild("ContentNode")
            c.title = "leak " + m.count.ToStr()
            m.count = m.count + 1
        end for
        showInfo("TEST  ·  " + UCase(AnyToStr(m.plan.name)) + "  ·  " + m.count.ToStr() + " NODES KEPT")
        m.beat.note = m.count.ToStr() + " nodes"
    end if
end sub

sub onJsonProgress(ev as Object)
    n = ev.getData()
    showInfo("TEST  ·  " + UCase(AnyToStr(m.plan.name)) + "  ·  " + n.ToStr() + " COPIES PARSED AND KEPT")
    m.beat.note = n.ToStr() + " copies"
end sub

' ---- 3: blocked screen
sub busy(secs as Integer)
    t = CreateObject("roTimespan")
    n = 0
    while t.TotalMilliseconds() < secs * 1000
        n = n + 1
    end while
end sub

sub onPing()
    m.pings = m.pings + 1
end sub

sub onStormProgress(ev as Object)
    n = ev.getData()
    showInfo("TEST  ·  " + UCase(AnyToStr(m.plan.name)) + "  ·  " + n.ToStr() + " CROSS-THREAD WRITES")
    m.beat.note = n.ToStr() + " writes"
end sub

' ---- 4: playback
sub playTitle(id as String, fullScreen as Boolean)
    if id = "" then id = "jaws"
    q = {}
    if m.global.compatAudio = true then q.compat = "1"
    t = ApiGet("/api/playback/" + id, "onPlayback", q)
    m.helpers.Push(t)
end sub

sub onPlayback(ev as Object)
    r = ev.getData()
    if r = invalid or r.url = invalid then
        setPhase("fault", "no playback URL from the CDN")
        return
    end if
    fmt = AnyToStr(r.streamFormat)
    if fmt = "" then fmt = "mp4"
    m.titleUrl = AnyToStr(r.url)
    m.titleFmt = fmt
    playUrl(m.titleUrl, fmt, true)
end sub

sub playUrl(url as String, fmt as String, fullScreen as Boolean)
    v = CreateObject("roSGNode", "Video")
    if fullScreen then
        v.width = 1280
        v.height = 720
    else
        v.translation = [860, 44]
        v.width = 400
        v.height = 225
    end if
    v.enableUI = false
    c = CreateObject("roSGNode", "ContentNode")
    c.url = url
    c.streamFormat = fmt
    c.title = "NEXUS test"
    v.content = c
    v.observeField("state", "onVideoState")
    m.stage.appendChild(v)
    v.control = "play"
    m.videos.Push(v)
end sub

' The "nothing handles it" part: this handler assumes the error details always have the fields it wants
sub onVideoState(ev as Object)
    v = ev.getRoSGNode()
    st = ev.getData()
    m.beat.note = "video " + AnyToStr(st)
    if st = "error" then
        info = v.errorInfo
        m.beat.note = "video error " + info.detail.code.ToStr()
    end if
end sub

sub onAfter()
    s = AnyToStr(m.plan.scenario)
    if s = "vid-two" then
        if m.titleUrl <> invalid then playUrl(m.titleUrl, m.titleFmt, false)
        m.beat.note = "second video started"
    else if s = "mem-play" then
        m.mode = "textures"
        m.tick.control = "start"
    end if
end sub

sub stopAll()
    m.go.control = "stop"
    m.tick.control = "stop"
    m.after.control = "stop"
    for each v in m.videos
        v.control = "stop"
    end for
    m.videos = []
    for each t in m.helpers
        if t.hasField("quit") then t.quit = true
    end for
    m.helpers = []
    m.leak = invalid
    m.titleUrl = invalid
    m.mode = ""
    m.count = 0
    m.stage.removeChildrenIndex(m.stage.getChildCount(), 0)
end sub

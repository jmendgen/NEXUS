' NEXUS-TestApp only: see TestTask.xml
sub init()
    m.top.functionName = "work"
end sub

sub work()
    mode = m.top.mode
    if mode = "beat" then
        beatLoop()
    else if mode = "json" then
        jsonLoop()
    else if mode = "storm" then
        storm()
    end if
end sub

function httpGet(url as String) as String
    x = CreateObject("roUrlTransfer")
    x.SetUrl(url)
    x.RetainBodyOnError(true)
    s = x.GetToString()
    if s = invalid then return ""
    return s
end function

function httpPost(url as String, body as String) as String
    x = CreateObject("roUrlTransfer")
    port = CreateObject("roMessagePort")
    x.SetMessagePort(port)
    x.SetUrl(url)
    x.RetainBodyOnError(true)
    x.AddHeader("Content-Type", "application/json")
    if not x.AsyncPostFromString(body) then return ""
    msg = wait(4000, port)
    if type(msg) = "roUrlEvent" then return msg.GetString()
    x.AsyncCancel()
    return ""
end function

' One beat a second. Keys are lower-case on purpose (BrightScript lower-cases unquoted keys anyway).
sub beatLoop()
    cdn = m.global.cdn
    clock = CreateObject("roTimespan")
    di = CreateObject("roDeviceInfo")
    model = di.GetModel()
    while not m.top.quit
        body = { launch: m.top.launchId, uptime: clock.TotalMilliseconds(), run: m.top.runId, phase: m.top.phase,
                 note: m.top.note, model: model, screen: m.global.screenName, mem: m.global.appMem }
        r = httpPost(cdn + "/api/test/beat", FormatJson(body))
        if r <> "" then
            j = ParseJson(r)
            if j <> invalid and j.plan <> invalid then m.top.plan = j.plan
        end if
        sleep(1000)
    end while
end sub

' Memory: keep every parsed copy of a large JSON document (and its text) until the Roku runs out
sub jsonLoop()
    url = m.global.cdn + "/api/test/bigjson?mb=" + m.top.mb.ToStr()
    keep = []
    n = 0
    while not m.top.quit
        s = httpGet(url)
        j = ParseJson(s)
        keep.Push(s)
        keep.Push(j)
        n = n + 1
        m.top.progress = n
    end while
end sub

' Rendezvous storm: every write to a node owned by the render thread waits for the render thread
sub storm()
    t = m.top.target
    total = m.top.count
    for i = 1 to total
        t.ping = i
        if i MOD 5000 = 0 then m.top.progress = i
        if m.top.quit then return
    end for
    m.top.progress = total
end sub

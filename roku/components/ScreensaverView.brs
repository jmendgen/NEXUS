' Racing Years screensaver: shuffled photos, 7 s each, 1.5 s cross-fade. The next photo is loaded into the
' hidden poster ahead of time; if it isn't ready when the 7 s are up, the swap waits for it.
sub init()
    SetFont(m.top.findNode("capYr"), 15, true)
    SetFont(m.top.findNode("capTx"), 28, true)
    SetFont(m.top.findNode("capCr"), 12)
    SetFont(m.top.findNode("brand"), 22, true)
    SetFont(m.top.findNode("brand2"), 12, true)
    SetFont(m.top.findNode("msg"), 18)
    m.posters = [m.top.findNode("pA"), m.top.findNode("pB")]
    m.front = -1                      ' index of the poster on screen (-1 = none yet)
    m.photos = []
    m.idx = 0
    m.due = false
    m.pending = invalid
    m.cap = m.top.findNode("cap")
    m.fade = m.top.findNode("fade")
    m.next = m.top.findNode("next")
    m.next.observeField("fire", "onNext")
    SetFont(m.top.findNode("clock"), 30, true)
    SetFont(m.top.findNode("clockSh"), 30, true)
    m.clockTimer = m.top.findNode("clockTimer")
    m.clockTimer.observeField("fire", "tickClock")
    m.top.findNode("capOut").observeField("state", "onCapOut")
    m.fade.observeField("state", "onFaded")
    for each p in m.posters
        p.observeField("loadStatus", "onLoaded")
    end for
end sub

sub start(params as Dynamic)
    tickClock()
    m.clockTimer.control = "start"
    m.top.findNode("msg").text = ""
    m.task = ApiGet("/api/screensaver", "onList", { set: m.top.photoSet })
end sub

sub stopShow(params as Dynamic)
    m.next.control = "stop"
    m.clockTimer.control = "stop"
    m.fade.control = "stop"
    for each p in m.posters
        p.uri = ""
    end for
end sub

sub onList(ev as Object)
    r = ev.getData()
    if r = invalid or r.photos = invalid or r.photos.Count() = 0 then
        m.top.findNode("msg").text = "No screensaver photos on the NEXUS CDN yet."
        return
    end if
    m.photos = r.photos
    for i = m.photos.Count() - 1 to 1 step -1          ' shuffle: every photo once before any repeats
        j = Rnd(i + 1) - 1
        t = m.photos[i]
        m.photos[i] = m.photos[j]
        m.photos[j] = t
    end for
    m.idx = 0
    m.due = true                      ' show the first photo as soon as it loads
    preload()
    m.next.control = "start"
end sub

' load the next photo into the poster that isn't showing
sub preload()
    back = m.posters[backIndex()]
    p = m.photos[m.idx MOD m.photos.Count()]
    back.opacity = 0
    back.uri = p.url
end sub

function backIndex() as Integer
    if m.front = 0 then return 1
    return 0
end function

sub onNext()
    m.due = true
    swapIfReady()
end sub

sub onLoaded()
    swapIfReady()
end sub

sub swapIfReady()
    if not m.due or m.photos.Count() = 0 then return
    back = m.posters[backIndex()]
    st = back.loadStatus
    if st = "failed" then                       ' skip a photo that won't load
        m.idx = m.idx + 1
        preload()
        return
    end if
    if st <> "ready" then return
    m.due = false
    p = m.photos[m.idx MOD m.photos.Count()]
    m.pending = p                                  ' (the 1.5 s fade is always done long before the next 7 s are up)
    m.top.findNode("fadeIn").fieldToInterp = back.id + ".opacity"
    if m.front >= 0 then
        m.top.findNode("fadeOut").fieldToInterp = m.posters[m.front].id + ".opacity"
    else
        m.top.findNode("fadeOut").fieldToInterp = "dummy.opacity"
    end if
    m.front = backIndex()
    m.fade.control = "start"
    m.top.findNode("capOut").control = "start"     ' caption swaps once it has faded out (onCapOut)
    m.idx = m.idx + 1
end sub

sub onCapOut(ev as Object)
    if ev.getData() <> "stopped" or m.pending = invalid then return
    p = m.pending
    m.pending = invalid
    dec = AnyToStr(p.decade)
    m.top.findNode("capYr").text = AnyToStr(p.year) + "   ·   " + UCase(dec)
    m.top.findNode("capTx").text = AnyToStr(p.caption)
    m.top.findNode("capCr").text = AnyToStr(p.credit)
    m.top.findNode("capIn").control = "start"
end sub

sub onFaded(ev as Object)
    if ev.getData() = "stopped" and m.photos.Count() > 0 then preload()   ' fetch the next one while this one is up
end sub

sub tickClock()
    d = CreateObject("roDateTime")
    d.ToLocalTime()
    t = Pad2(d.GetHours()) + ":" + Pad2(d.GetMinutes())
    m.top.findNode("clock").text = t
    m.top.findNode("clockSh").text = t
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not m.top.closeOnKey then return false
    if press then
        stopShow(invalid)
        m.top.closed = true
    end if
    return true
end function

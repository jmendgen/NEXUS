' NEXUS Radio: Braun-inspired receiver. Stations come from /api/radio/epg; tuning asks /api/radio/tune/<id>
' for the programme on air now and how far into it the broadcast is, then streams it through the CDN relay.
sub init()
    m.t = Theme()
    m.led = "0xFF6A1AFF"
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("hint"), 12, true)
    SetFont(m.top.findNode("brand"), 13, true)
    SetFont(m.top.findNode("dLogo"), 12, true)
    SetFont(m.top.findNode("dCh"), 12, true)
    SetFont(m.top.findNode("dBand"), 30, true)
    SetFont(m.top.findNode("dKind"), 13, true)
    SetFont(m.top.findNode("dUnit"), 13, true)
    SetFont(m.top.findNode("dName"), 18, true)
    SetFont(m.top.findNode("dProg"), 14)
    SetFont(m.top.findNode("status"), 18)
    m.status = m.top.findNode("status")
    m.audio = m.top.findNode("audio")
    m.audio.observeField("state", "onAudioState")
    m.needle = m.top.findNode("needle")
    m.needleMark = m.top.findNode("needleMark")
    m.needleAnim = m.top.findNode("needleAnim")
    m.needleInterp = m.top.findNode("needleInterp")
    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire", "onTick")
    m.settle = m.top.findNode("settle")
    m.settle.observeField("fire", "tune")
    m.retry = m.top.findNode("retry")
    m.retry.observeField("fire", "load")

    m.freqDigits = ledDigits(m.top.findNode("freq"), 4, 56, 84, 62, true)
    m.chDigits = ledDigits(m.top.findNode("chDigits"), 2, 32, 48, 36, false)
    m.clockDigits = ledDigits(m.top.findNode("clock"), 4, 16, 24, 18, false)
    colon = m.top.findNode("clock").createChild("Label")
    colon.text = ":"
    colon.color = m.led
    colon.translation = [34, -2]
    SetFont(colon, 18, true)
    for k = 2 to 3     ' minutes sit to the right of the colon
        m.clockDigits[k].group.translation = [k * 18 + 10, 0]
    end for
    buildMeter()

    m.stations = []
    m.sel = 0
    m.on = false
    m.playing = -1
    m.level = []
    m.top.observeField("visible", "onVisible")
    m.top.observeField("focusedChild", "renderKeys")
end sub

' ---------------------------------------------------------------- LED pieces
function ledDigits(parent as Object, n as Integer, w as Integer, h as Integer, pitch as Integer, withDot as Boolean) as Object
    out = []
    for i = 0 to n - 1
        g = parent.createChild("Group")
        g.translation = [i * pitch, 0]
        ghost = g.createChild("Poster")
        ghost.uri = "pkg:/images/led-8.png"
        ghost.width = w
        ghost.height = h
        ghost.blendColor = m.led
        ghost.opacity = 0.07
        seg = g.createChild("Poster")
        seg.width = w
        seg.height = h
        seg.blendColor = m.led
        dot = invalid
        if withDot then
            dot = g.createChild("Poster")
            dot.uri = "pkg:/images/led-dot.png"
            dot.width = Int(h * 24 / 108)
            dot.height = h
            dot.translation = [w - 4, 0]
            dot.blendColor = m.led
            dot.opacity = 0.07
        end if
        out.Push({ group: g, seg: seg, dot: dot })
    end for
    return out
end function

' right-aligned digits; a "." lights the decimal point of the digit before it
sub setDigits(arr as Object, s as String, rightAlign as Boolean)
    chars = []
    dots = []
    for i = 0 to Len(s) - 1
        c = Mid(s, i + 1, 1)
        if c = "." then
            if dots.Count() > 0 then dots[dots.Count() - 1] = true
        else
            chars.Push(c)
            dots.Push(false)
        end if
    end for
    pad = 0
    if rightAlign then pad = arr.Count() - chars.Count()
    for i = 0 to arr.Count() - 1
        k = i - pad
        d = arr[i]
        if k >= 0 and k < chars.Count() and chars[k] <> " " then
            nm = chars[k]
            if nm = "-" then nm = "minus"
            d.seg.uri = "pkg:/images/led-" + nm + ".png"
            d.seg.visible = true
        else
            d.seg.visible = false
        end if
        if d.dot <> invalid then
            if k >= 0 and k < dots.Count() and dots[k] then d.dot.opacity = 1 else d.dot.opacity = 0.07
        end if
    end for
end sub

sub buildMeter()
    mt = m.top.findNode("meter")
    m.bars = []
    for i = 0 to 11
        b = mt.createChild("Rectangle")
        b.width = 6
        b.height = 3
        b.translation = [i * 11, 33]
        b.color = m.led
        m.bars.Push(b)
    end for
end sub

' ---------------------------------------------------------------- preset keys
sub buildKeys()
    holder = m.top.findNode("keys")
    holder.removeChildrenIndex(holder.getChildCount(), 0)
    m.keys = []
    for i = 0 to m.stations.Count() - 1
        g = holder.createChild("Group")
        g.translation = [(i MOD 10) * 88, Int(i / 10) * 78]
        cap = g.createChild("Poster")
        cap.width = 56
        cap.height = 56
        num = g.createChild("Label")
        num.width = 56
        num.height = 54
        num.horizAlign = "center"
        num.vertAlign = "center"
        num.text = Pad2(i + 1)
        SetFont(num, 17, true)
        lamp = g.createChild("Rectangle")
        lamp.width = 8
        lamp.height = 4
        lamp.translation = [24, 63]          ' on-air lamp under the key
        lamp.color = m.led
        m.keys.Push({ cap: cap, num: num, lamp: lamp })
    end for
    renderKeys()
end sub

sub renderKeys()
    if m.keys = invalid then return
    focused = m.top.isInFocusChain()
    for i = 0 to m.keys.Count() - 1
        k = m.keys[i]
        if i = m.sel then
            k.cap.uri = "pkg:/images/radio-key-on.png"
            k.num.color = "0xFFFFFFFF"
            k.cap.opacity = 1
            if not focused then k.cap.opacity = 0.7
        else
            k.cap.uri = "pkg:/images/radio-key.png"
            k.num.color = "0x3A3732FF"
            k.cap.opacity = 1
        end if
        k.lamp.visible = (i = m.playing and m.on)
    end for
end sub

' ---------------------------------------------------------------- data
sub onShow(params as Dynamic)
    m.tick.control = "start"
    if m.stations.Count() = 0 then load()
    renderDisplay()
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
    renderKeys()
end sub

sub onVisible()
    if not m.top.visible then
        powerOff()
        m.tick.control = "stop"
    end if
end sub

sub load()
    m.task = ApiGet("/api/radio/epg", "onStations", { hours: "1" })
end sub

sub onStations(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid or r.channels = invalid then
        m.status.visible = true
        m.status.text = "Can't reach the NEXUS CDN for the station list."
        m.retry.control = "start"
        return
    end if
    m.status.visible = false
    m.stations = r.channels
    building = false
    for each c in m.stations
        if c.programs = invalid or c.programs.Count() = 0 then building = true
    end for
    if building then m.retry.control = "start"      ' keep refreshing until every line-up is ready
    if m.sel >= m.stations.Count() then m.sel = 0
    buildKeys()
    renderDisplay()
    moveNeedle(false)
end sub

' ---------------------------------------------------------------- display
function cur() as Dynamic
    if m.stations.Count() = 0 then return invalid
    return m.stations[m.sel]
end function

sub renderDisplay()
    st = cur()
    d = CreateObject("roDateTime")
    d.ToLocalTime()
    setDigits(m.clockDigits, Pad2(d.GetHours()) + Pad2(d.GetMinutes()), false)
    if st = invalid then
        setDigits(m.freqDigits, "----", true)
        setDigits(m.chDigits, "--", false)
        m.top.findNode("dName").text = "SEARCHING…"
        return
    end if
    setDigits(m.freqDigits, AnyToStr(st.freq), true)
    setDigits(m.chDigits, Pad2(m.sel + 1), false)
    m.top.findNode("dBand").text = AnyToStr(st.band)
    m.top.findNode("dKind").text = UCase(AnyToStr(st.kind))
    if AnyToStr(st.band) = "AM" then m.top.findNode("dUnit").text = "kHz" else m.top.findNode("dUnit").text = "MHz"
    m.top.findNode("dName").text = UCase(AnyToStr(st.name))
    prog = m.top.findNode("dProg")
    if not m.on then
        prog.text = UCase(AnyToStr(st.tagline)) + "   ·   OK TO TURN ON"
    else if m.playing <> m.sel or m.now = invalid then
        prog.text = "TUNING…"
    else
        p = m.now.program
        line = AnyToStr(p.title)
        if AnyToStr(p.show) <> "" and LCase(AnyToStr(p.show)) <> LCase(line) then line = AnyToStr(p.show) + " · " + line
        if Len(AnyToStr(p.date)) >= 4 then line = line + " · " + Left(AnyToStr(p.date), 4)
        prog.text = UCase(line)
    end if
    lit = 1.0
    if not m.on then lit = 0.45
    for each g in [m.freqDigits, m.chDigits]
        for each x in g
            x.seg.opacity = lit
        end for
    end for
end sub

' needle position on the scale (same geometry as tools/media_gen.swift radioAssets)
function needleX(st as Object) as Float
    f = AnyToNum(st.freq)
    if AnyToStr(st.band) = "AM" then return 48 + (f - 520) * 484 / 1100
    return 48 + (f - 87.5) * 484 / 20.5
end function

sub moveNeedle(animate as Boolean)
    st = cur()
    if st = invalid then return
    x = needleX(st)
    if AnyToStr(st.band) = "AM" then m.needleMark.translation = [-5, 106] else m.needleMark.translation = [-5, 46]
    if animate then
        m.needleAnim.control = "stop"
        m.needleInterp.keyValue = [m.needle.translation, [x, 0]]
        m.needleAnim.control = "start"
    else
        m.needle.translation = [x, 0]
    end if
end sub

sub onTick()
    ' signal meter: lively while audio plays, a faint flicker while tuning, flat when off
    n = m.bars.Count()
    target = 0
    if m.on and m.audio.state = "playing" then
        target = 2
    else if m.on then
        target = 1
    end if
    for i = 0 to n - 1
        if target = 2 then
            h = 6 + Rnd(26) - Int(i * 1.2)
        else if target = 1 then
            h = 3 + Rnd(6)
        else
            h = 3
        end if
        if h < 3 then h = 3
        b = m.bars[i]
        b.height = h
        b.translation = [i * 11, 36 - h]
        if target = 0 then b.opacity = 0.25 else b.opacity = 1
    end for
    m.clockCount = AnyToNum(m.clockCount) + 1
    if m.clockCount MOD 40 = 0 then renderDisplay()
end sub

' ---------------------------------------------------------------- tuning & audio
sub powerOn()
    m.on = true
    tune()
end sub

sub powerOff()
    m.on = false
    m.playing = -1
    m.now = invalid
    m.settle.control = "stop"
    m.audio.control = "stop"
    renderKeys()
    renderDisplay()
end sub

sub tune()
    st = cur()
    if st = invalid or not m.on then return
    m.playing = m.sel
    m.now = invalid
    m.audio.control = "stop"
    renderKeys()
    renderDisplay()
    m.tuneTask = ApiGet("/api/radio/tune/" + AnyToStr(st.id), "onTune")
end sub

sub onTune(ev as Object)
    r = ev.getData()
    st = cur()
    if not m.on or st = invalid then return
    if r = invalid or r.error <> invalid or r.program = invalid then
        why = "NO SIGNAL"
        if r <> invalid and r.error <> invalid then why = "NO SIGNAL · " + UCase(AnyToStr(r.error))
        m.top.findNode("dProg").text = why
        return
    end if
    if AnyToStr(r.channel.id) <> AnyToStr(st.id) then return      ' listener already tuned elsewhere
    m.now = r
    m.joinClock = CreateObject("roTimespan")
    c = CreateObject("roSGNode", "ContentNode")
    c.url = AnyToStr(r.program.stream)
    c.streamFormat = "mp3"
    c.title = AnyToStr(r.program.title)
    m.audio.content = c
    m.audio.control = "play"
    renderDisplay()
end sub

sub onAudioState()
    ' the CDN relay already starts at the broadcast position, so the player never seeks
    s = m.audio.state
    if s = "finished" and m.on then
        if m.joinClock <> invalid and m.joinClock.TotalMilliseconds() < 15000 then
            ' ended straight away: don't spin through tune requests, wait and try again
            m.top.findNode("dProg").text = "NO SIGNAL · RETRYING"
            m.settle.control = "stop"
            m.settle.duration = 5
            m.settle.control = "start"
        else
            tune()                                      ' next programme on this station
        end if
    else if s = "error" and m.on then
        m.top.findNode("dProg").text = "NO SIGNAL · STREAM UNAVAILABLE"
    end if
end sub

sub pickStation(i as Integer)
    if i < 0 or i >= m.stations.Count() or i = m.sel then return
    m.sel = i
    renderKeys()
    moveNeedle(true)
    if m.on then
        m.audio.control = "stop"
        m.playing = -1
        m.now = invalid
        m.settle.control = "stop"
        m.settle.duration = 0.6
        m.settle.control = "start"                      ' tune once the listener stops on a station
    end if
    renderDisplay()
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press or m.stations.Count() = 0 then return false
    col = m.sel MOD 10
    if key = "left" then
        if col = 0 then return false                    ' to the side navigation
        pickStation(m.sel - 1)
        return true
    else if key = "right" then
        if col < 9 then pickStation(m.sel + 1)
        return true
    else if key = "up" then
        if m.sel >= 10 then pickStation(m.sel - 10)
        return true
    else if key = "down" then
        if m.sel + 10 < m.stations.Count() then pickStation(m.sel + 10)
        return true
    else if key = "OK" or key = "play" then
        if m.on and m.playing = m.sel then
            powerOff()
        else if m.on then
            m.settle.control = "stop"
            tune()
        else
            powerOn()
        end if
        return true
    else if key = "fastforward" then
        pickStation((m.sel + 1) MOD m.stations.Count())
        return true
    else if key = "rewind" then
        pickStation((m.sel - 1 + m.stations.Count()) MOD m.stations.Count())
        return true
    end if
    return false
end function

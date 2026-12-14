' NEXUS Radio: Braun-inspired receiver. Stations come from /api/radio/epg; tuning asks /api/radio/tune/<id>
' for the programme on air now and how far into it the broadcast is, then streams it through the CDN relay.
sub init()
    m.t = Theme()
    m.led = "0xFF6A1AFF"
    SetFont(m.top.findNode("head"), 34, true)
    for each id in ["sub", "subLive", "subRest"]
        SetFont(m.top.findNode(id), 13, true)
    end for
    SetFont(m.top.findNode("hint"), 12, true)
    IconLine("hint", m.top.findNode("hint"), ["@tri-l", "@tri-r", "TUNE", "|", "@tri-u", "@tri-d", "ROW", "|", "OK  ON / OFF"], 12, true, "right")
    SetFont(m.top.findNode("brand"), 13, true)
    SetFont(m.top.findNode("dLogo"), 12, true)
    SetFont(m.top.findNode("dCh"), 12, true)
    SetFont(m.top.findNode("dBand"), 30, true)
    SetFont(m.top.findNode("dKind"), 13, true)
    SetFont(m.top.findNode("dUnit"), 13, true)
    SetFont(m.top.findNode("dName"), 18, true)
    SetFont(m.top.findNode("dProg"), 14)
    SetFont(m.top.findNode("dProg2"), 14)
    m.progText = invalid
    m.progWait = m.top.findNode("progWait")
    m.progWait.observeField("fire", "startProgScroll")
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
    m.cols = 10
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
    ' two rows of preset keys: 10 per row, more (and a little closer) when live stations push past 20
    n = m.stations.Count()
    m.cols = 10
    if n > 20 then m.cols = Int((n + 1) / 2)
    pitch = 88
    if m.cols > 10 then pitch = Int(858 / (m.cols - 1))
    for i = 0 to n - 1
        g = holder.createChild("Group")
        g.translation = [(i MOD m.cols) * pitch, Int(i / m.cols) * 78]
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
    live = 0
    for each c in m.stations
        if c.status <> invalid and isTrue(c.status.live) then live = live + 1
    end for
    setSubtitle(m.stations.Count(), live)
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
    if not m.on then
        setProg(UCase(AnyToStr(st.tagline)), true)
    else if m.playing <> m.sel or m.now = invalid then
        setProg("TUNING…")
    else
        p = m.now.program
        line = AnyToStr(p.title)
        if AnyToStr(p.show) <> "" and LCase(AnyToStr(p.show)) <> LCase(line) then line = AnyToStr(p.show) + " · " + line
        if Len(AnyToStr(p.date)) >= 4 then line = line + " · " + Left(AnyToStr(p.date), 4)
        setProg(UCase(line))
    end if
    lit = 1.0
    if not m.on then lit = 0.45
    for each g in [m.freqDigits, m.chDigits]
        for each x in g
            x.seg.opacity = lit
        end for
    end for
end sub

' ---------------------------------------------------------------- programme line marquee
' Text that fits stays put unless always is set (station taglines always scroll). Scrolling text waits 1.5 s,
' then moves right to left at a steady speed, followed by a second copy, so the loop is seamless. Unchanged
' text keeps scrolling where it is.
sub setProg(text as String, always = false as Boolean)
    if m.progText <> invalid and text = m.progText then return
    m.progText = text
    a = m.top.findNode("dProg")
    b = m.top.findNode("dProg2")
    anim = m.top.findNode("progAnim")
    anim.control = "stop"
    m.progWait.control = "stop"
    m.top.findNode("progRow").translation = [0, 0]
    a.text = text
    b.text = text
    w = a.boundingRect().width
    if w <= 370 and not always then
        b.visible = false
        return
    end if
    span = w + 64                                  ' copy follows after a gap; short text enters from the right edge
    if span < 370 then span = 370
    b.translation = [span, 0]
    b.visible = true
    interp = m.top.findNode("progInterp")
    interp.keyValue = [[0, 0], [-span, 0]]
    anim.duration = span / 55.0                    ' about 55 px a second
    m.progWait.control = "start"
end sub

sub startProgScroll()
    m.top.findNode("progAnim").control = "start"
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
    ' live station: ask what's playing about every 20 s (the stream itself carries on untouched)
    if m.clockCount MOD 167 = 0 and m.on and m.now <> invalid and isTrue(m.now.live) and m.metaTask = invalid then
        m.metaTask = ApiGet("/api/radio/tune/" + AnyToStr(m.now.channel.id), "onMeta", { meta: "1" })
    end if
end sub

' ---------------------------------------------------------------- tuning & audio
sub powerOn()
    m.on = true
    tune()
end sub

sub powerOff()
    m.on = false
    m.pieceUrl = ""
    m.playing = -1
    m.now = invalid
    m.settle.control = "stop"
    m.audio.control = "stop"
    renderKeys()
    renderDisplay()
end sub

sub tune()
    tuneAfter("")
end sub

' after = the episode that just ended on a podcast-feed station, so the CDN hands over the next one
sub tuneAfter(after as String)
    st = cur()
    if st = invalid or not m.on then return
    m.pieceUrl = ""
    m.playing = m.sel
    m.now = invalid
    m.audio.control = "stop"
    renderKeys()
    renderDisplay()
    if after <> "" then
        m.tuneTask = ApiGet("/api/radio/tune/" + AnyToStr(st.id), "onTune", { after: after })
    else
        m.tuneTask = ApiGet("/api/radio/tune/" + AnyToStr(st.id), "onTune")
    end if
end sub

sub onTune(ev as Object)
    r = ev.getData()
    st = cur()
    if not m.on or st = invalid then return
    if r = invalid or r.error <> invalid or r.program = invalid then
        why = "NO SIGNAL"
        if r <> invalid and r.error <> invalid then why = "NO SIGNAL · " + UCase(AnyToStr(r.error))
        setProg(why)
        return
    end if
    if AnyToStr(r.channel.id) <> AnyToStr(st.id) then return      ' listener already tuned elsewhere
    m.now = r
    m.joinClock = CreateObject("roTimespan")
    m.pieceUrl = ""
    if isTrue(r.program.piece) then m.pieceUrl = AnyToStr(r.program.stream)
    if m.pieceUrl <> "" then
        playPiece()
    else
        c = CreateObject("roSGNode", "ContentNode")
        c.url = AnyToStr(r.program.stream)
        c.streamFormat = "mp3"
        c.title = AnyToStr(r.program.title)
        m.audio.content = c
        m.audio.control = "play"
    end if
    renderDisplay()
end sub

' simulator only: a live station arrives in finished pieces from the CDN, played back to back.
' Each piece gets its own URL, because the simulator keeps a sound it has loaded under its URL.
sub playPiece()
    m.pieceNo = AnyToNum(m.pieceNo) + 1
    c = CreateObject("roSGNode", "ContentNode")
    c.url = m.pieceUrl + "?n=" + Str(m.pieceNo).Trim()
    c.streamFormat = "mp3"
    m.audio.content = c
    m.audio.control = "play"
end sub

function isTrue(v as Dynamic) as Boolean
    t = type(v)
    if t = "Boolean" or t = "roBoolean" then return v
    return false
end function

sub onMeta(ev as Object)
    m.metaTask = invalid
    r = ev.getData()
    if r = invalid or r.program = invalid or m.now = invalid or not m.on then return
    if AnyToStr(r.channel.id) <> AnyToStr(m.now.channel.id) then return
    m.now.program = r.program
    renderDisplay()
end sub

sub onAudioState()
    ' the CDN relay already starts at the broadcast position, so the player never seeks
    s = m.audio.state
    if s = "finished" and m.on and AnyToStr(m.pieceUrl) <> "" and m.now <> invalid then
        playPiece()                                     ' next piece of the live station (simulator)
        return
    end if
    if s = "finished" and m.on then
        if m.joinClock <> invalid and m.joinClock.TotalMilliseconds() < 15000 then
            ' ended straight away: don't spin through tune requests, wait and try again
            setProg("NO SIGNAL · RETRYING")
            m.settle.control = "stop"
            m.settle.duration = 5
            m.settle.control = "start"
        else if m.now <> invalid and m.now.program <> invalid and isTrue(m.now.program.onDemand) then
            tuneAfter(AnyToStr(m.now.program.item))     ' podcast station: the next (older) episode
        else
            tune()                                      ' next programme on this station
        end if
    else if s = "error" and m.on then
        setProg("NO SIGNAL · STREAM UNAVAILABLE")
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
    KeyPing()
    if not press or m.stations.Count() = 0 then return false
    col = m.sel MOD m.cols
    if key = "left" then
        if col = 0 then return false                    ' to the side navigation
        pickStation(m.sel - 1)
        return true
    else if key = "right" then
        if col < m.cols - 1 and m.sel + 1 < m.stations.Count() then pickStation(m.sel + 1)
        return true
    else if key = "up" then
        if m.sel >= m.cols then pickStation(m.sel - m.cols)
        return true
    else if key = "down" then
        if m.sel + m.cols < m.stations.Count() then pickStation(m.sel + m.cols)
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

' "20 STATIONS  ·  11 LIVE  ·  1980s - 2020s  ·  ..." with the live count in the receiver's orange
sub setSubtitle(total as Integer, live as Integer)
    sep = "  ·  "
    a = m.top.findNode("sub")
    b = m.top.findNode("subLive")
    c = m.top.findNode("subRest")
    a.text = Str(total).Trim() + " STATIONS" + sep
    rest = "1980s - 2020s" + sep + "INTERNET ARCHIVE AND LIVE RADIO FOR THE DISCERNING LISTENER"
    if live > 0 then
        b.text = Str(live).Trim() + " LIVE"
        c.text = sep + rest
    else
        b.text = ""
        c.text = rest
    end if
    x = a.boundingRect().width
    b.translation = [x, 0]
    if live > 0 then x = x + b.boundingRect().width
    c.translation = [x, 0]
end sub

' NEXUS Amp: Audio node + a classic desktop-player skin.
' Spectrum frames come from the CDN (/api/music/spectrum): 24 bands x 10 fps, one digit (0-9) per band.
' Everything that moves (analyzer, EQ sliders, visualizer, title marquee) is driven by the same band levels.
sub init()
    m.t = Theme()
    m.c = AmpColors()
    m.list = m.top.findNode("list")
    m.list.font = "font:MediumSystemFont"
    m.list.font.size = 15
    m.list.focusedFont = "font:MediumBoldSystemFont"
    m.list.focusedFont.size = 15
    m.list.observeField("itemSelected", "onListSelect")
    SetFont(m.top.findNode("hint"), 12, true)
    IconLine("hint", m.top.findNode("hint"), ["OK  PLAY TRACK", "|", "@tri-l", "@tri-r", "PREV / NEXT", "|", "@playpause", "PAUSE",
             "|", "@rew", "@ffwd", "SEEK", "|", "@asterisk", "VISUALIZER", "|", "BACK  LIBRARY"], 12, true, "center")
    m.audio = m.top.findNode("audio")
    m.audio.notificationInterval = 0.1
    m.audio.observeField("state", "onAudioState")
    m.audio.observeField("position", "onAudioPos")
    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire", "onTick")
    m.specRetry = m.top.findNode("specRetry")
    m.specRetry.observeField("fire", "requestSpectrum")
    m.clock = CreateObject("roTimespan")
    m.lastSelect = -10000
    m.tasks = []
    m.cur = -1
    m.playing = false
    m.posBase = 0
    m.posMark = 0
    m.spec = invalid
    m.havePos = false
    m.frame = 0
    m.vizMode = 0
    m.nb = 24
    m.level = []
    m.peak = []
    m.sim = []
    for b = 0 to m.nb - 1
        m.level.Push(0.0)
        m.peak.Push(0.0)
        m.sim.Push(0.3)
    end for
    desk = m.top.findNode("desk")
    buildMain(desk)
    buildEq(desk)
    buildViz(desk)
    buildPlaylist(desk)
    m.tick.control = "start"
end sub

' ---------------------------------------------------------------- main window
sub buildMain(desk as Object)
    w = AmpWindow(desk, 60, 50, 560, 230, "N E X U S   A M P")
    lcd = AmpLcd(w, 12, 26, 536, 110)
    ' play-state glyph + LED clock
    m.stGlyph = lcd.createChild("Poster")
    m.stGlyph.translation = [12, 14]
    m.stGlyph.width = 16
    m.stGlyph.height = 16
    m.stGlyph.blendColor = m.c.green
    m.stGlyph.uri = "pkg:/images/amp-stop.png"
    m.timeDigits = []
    for i = 0 to 3
        x = 38 + i * 30
        if i >= 2 then x = x + 14
        gh = lcd.createChild("Poster")
        gh.uri = "pkg:/images/led-8.png"
        gh.translation = [x, 8]
        gh.width = 26
        gh.height = 40
        gh.blendColor = m.c.green
        gh.opacity = 0.08
        dg = lcd.createChild("Poster")
        dg.translation = [x, 8]
        dg.width = 26
        dg.height = 40
        dg.blendColor = m.c.green
        m.timeDigits.Push(dg)
    end for
    AmpRect(lcd, 99, 18, 4, 4, m.c.green)
    AmpRect(lcd, 99, 32, 4, 4, m.c.green)
    ' mini spectrum analyzer (gradient bars, masked from the top) with falling peak caps
    m.anaH = 44
    m.anaBars = []
    m.anaMasks = []
    m.anaCaps = []
    for b = 0 to m.nb - 1
        x = 12 + b * 8
        gp = lcd.createChild("Poster")
        gp.uri = "pkg:/images/amp-grad.png"
        gp.loadDisplayMode = "scaleToFill"
        gp.translation = [x, 58]
        gp.width = 7
        gp.height = m.anaH
        mk = AmpRect(lcd, x, 58, 7, m.anaH, m.c.lcd)
        cap = AmpRect(lcd, x, 58 + m.anaH - 1, 7, 1, "0xC8C8D8FF")
        m.anaBars.Push(gp)
        m.anaMasks.Push(mk)
        m.anaCaps.Push(cap)
    end for
    ' scrolling title marquee
    mq = lcd.createChild("Group")
    mq.translation = [220, 8]
    mq.clippingRect = [0, 0, 304, 22]
    m.marquee = AmpLabel(mq, 0, 0, 2000, "", m.c.green, 16, true)
    m.marqueeX = 0.0
    m.kbps = AmpLabel(lcd, 220, 38, 90, "", m.c.green, 12, true)
    m.khz = AmpLabel(lcd, 300, 38, 70, "44 kHz", m.c.green, 12, true)
    m.mono = AmpLabel(lcd, 380, 38, 50, "MONO", m.c.greenDim, 12, true)
    m.stereo = AmpLabel(lcd, 436, 38, 80, "STEREO", m.c.green, 12, true)
    m.artistLine = AmpLabel(lcd, 220, 62, 304, "", m.c.greenDim, 12, true)
    m.trackLine = AmpLabel(lcd, 220, 82, 304, "", m.c.green, 12, true)
    ' seek bar
    AmpRect(w, 12, 146, 536, 8, m.c.bodyLo)
    m.seekFill = AmpRect(w, 12, 146, 1, 8, "0x6A5418FF")
    m.seekThumb = w.createChild("Poster")
    m.seekThumb.uri = "pkg:/images/amp-thumb.png"
    m.seekThumb.width = 28
    m.seekThumb.height = 12
    m.seekThumb.translation = [12, 144]
    ' volume / balance (decorative)
    AmpLabel(w, 340, 162, 40, "VOL", m.c.title, 10, true)
    AmpRect(w, 372, 166, 110, 5, m.c.bodyLo)
    th = w.createChild("Poster")
    th.uri = "pkg:/images/amp-thumb.png"
    th.translation = [446, 162]
    th.width = 22
    th.height = 12
    AmpLabel(w, 490, 162, 30, "BAL", m.c.title, 10, true)
    AmpRect(w, 518, 166, 30, 5, m.c.bodyLo)
    ' transport buttons
    m.btns = {}
    names = ["prev", "play", "pause", "stop", "next", "eject"]
    for i = 0 to names.Count() - 1
        bg = w.createChild("Poster")
        bg.uri = "pkg:/images/amp-btn.png"
        bg.translation = [12 + i * 54, 182]
        bg.width = 50
        bg.height = 36
        ic = w.createChild("Poster")
        ic.uri = "pkg:/images/amp-" + names[i] + ".png"
        ic.translation = [12 + i * 54 + 13, 188]
        ic.width = 24
        ic.height = 24
        ic.blendColor = "0x1A1A24FF"
        m.btns[names[i]] = { bg: bg, ic: ic }
    end for
    m.shuf = AmpLabel(w, 352, 194, 60, "SHUFFLE", "0x8A8AA0FF", 10, true)
    m.rep = AmpLabel(w, 420, 194, 50, "REPEAT", "0x8A8AA0FF", 10, true)
    logo = AmpLabel(w, 470, 188, 80, "NEXUS", m.c.gold, 18, true)
    logo.horizAlign = "right"
end sub

' ---------------------------------------------------------------- equalizer (sliders drift with the music)
sub buildEq(desk as Object)
    w = AmpWindow(desk, 60, 292, 560, 146, "E Q U A L I Z E R")
    eqOn = w.createChild("Poster")
    eqOn.uri = "pkg:/images/amp-btn-on.png"
    eqOn.translation = [12, 24]
    eqOn.width = 44
    eqOn.height = 18
    onLb = AmpLabel(w, 12, 25, 44, "ON", "0x1A1A24FF", 10, true)
    onLb.horizAlign = "center"
    au = w.createChild("Poster")
    au.uri = "pkg:/images/amp-btn.png"
    au.translation = [62, 24]
    au.width = 50
    au.height = 18
    auLb = AmpLabel(w, 62, 25, 50, "AUTO", "0x1A1A24FF", 10, true)
    auLb.horizAlign = "center"
    ' response curve readout
    m.eqCurve = AmpLcd(w, 130, 24, 418, 18)
    m.eqDots = []
    for i = 0 to 40
        m.eqDots.Push(AmpRect(m.eqCurve, i * 10 + 4, 8, 3, 2, m.c.green))
    end for
    labels = ["PRE", "60", "170", "310", "600", "1K", "3K", "6K", "12K", "14K", "16K"]
    m.eqThumbs = []
    m.eqLevel = []
    for i = 0 to 10
        x = 22 + i * 48
        if i > 0 then x = x + 16
        AmpRect(w, x + 9, 52, 4, 68, m.c.bodyLo)
        tb = w.createChild("Poster")
        tb.uri = "pkg:/images/amp-thumb.png"
        tb.width = 22
        tb.height = 12
        tb.translation = [x, 80]
        m.eqThumbs.Push(tb)
        m.eqLevel.Push(0.5)
        lb = AmpLabel(w, x - 10, 124, 42, labels[i], m.c.title, 9, true)
        lb.horizAlign = "center"
    end for
end sub

' ---------------------------------------------------------------- visualizer
sub buildViz(desk as Object)
    w = AmpWindow(desk, 60, 450, 560, 228, "V I S U A L I Z A T I O N")
    m.vizTitle = AmpLabel(w, 12, 22, 300, "", m.c.title, 10, true)
    area = AmpLcd(w, 8, 40, 544, 180)
    m.vizArea = area
    m.vizW = 544
    m.vizH = 180
    ' oscilloscope: dots with a fading trail
    m.np = 92
    m.scope = []
    m.trail = []
    m.trail2 = []
    palette = ["0x00E03CFF", "0x2CE8B0FF", "0x3CB8FFFF", "0x9A6CFFFF", "0xFF5CC8FF", "0xFFB03CFF", "0xF2E21AFF", "0x00E03CFF"]
    for i = 0 to m.np - 1
        col = palette[Int(i * (palette.Count() - 1) / m.np)]
        t2 = AmpRect(area, i * 6 + 2, 90, 4, 4, col)
        t2.opacity = 0.18
        t1 = AmpRect(area, i * 6 + 2, 90, 4, 4, col)
        t1.opacity = 0.4
        d = AmpRect(area, i * 6 + 2, 90, 4, 4, col)
        m.trail2.Push(t2)
        m.trail.Push(t1)
        m.scope.Push(d)
    end for
    ' mirrored spectrum (second mode)
    m.vizSpec = area.createChild("Group")
    m.vizSpec.visible = false
    m.vsUp = []
    m.vsUpMask = []
    m.vsDn = []
    for b = 0 to m.nb - 1
        x = 8 + b * 22
        up = m.vizSpec.createChild("Poster")
        up.uri = "pkg:/images/amp-grad.png"
        up.loadDisplayMode = "scaleToFill"
        up.translation = [x, 10]
        up.width = 18
        up.height = 80
        mk = AmpRect(m.vizSpec, x, 10, 18, 80, m.c.lcd)
        dn = AmpRect(m.vizSpec, x, 92, 18, 1, "0x3BD62AFF")
        dn.opacity = 0.28
        m.vsUp.Push(up)
        m.vsUpMask.Push(mk)
        m.vsDn.Push(dn)
    end for
    setVizTitle()
end sub

sub setVizTitle()
    if m.vizMode = 0 then
        IconLine("viz", m.vizTitle, ["MODE: OSCILLOSCOPE   ·", "@asterisk", "TO CHANGE"], 10, true, "left")
    else
        IconLine("viz", m.vizTitle, ["MODE: SPECTRUM MIRROR   ·", "@asterisk", "TO CHANGE"], 10, true, "left")
    end if
    for each d in m.scope
        d.visible = (m.vizMode = 0)
    end for
    for each d in m.trail
        d.visible = (m.vizMode = 0)
    end for
    for each d in m.trail2
        d.visible = (m.vizMode = 0)
    end for
    m.vizSpec.visible = (m.vizMode = 1)
end sub

' ---------------------------------------------------------------- playlist editor
sub buildPlaylist(desk as Object)
    w = AmpWindow(desk, 650, 50, 570, 628, "P L A Y L I S T   E D I T O R")
    head = AmpLcd(w, 10, 26, 550, 96)
    m.logo = head.createChild("Poster")
    m.logo.translation = [6, 6]
    m.logo.width = 84
    m.logo.height = 84
    m.logo.loadDisplayMode = "scaleToFit"
    m.plArtist = AmpLabel(head, 104, 8, 440, "", m.c.white, 18, true)
    m.plTitle = AmpLabel(head, 104, 34, 440, "", m.c.green, 13, true)
    m.plVenue = AmpLabel(head, 104, 54, 440, "", m.c.greenDim, 12, true)
    m.plTotal = AmpLabel(head, 104, 72, 440, "", m.c.green, 12, true)
    AmpLcd(w, 10, 132, 550, 412)
    m.list.translation = [650 + 11, 50 + 133]
    ' footer buttons (decorative) + remaining time
    names = ["+ ADD", "− REM", "SEL", "MISC"]
    for i = 0 to 3
        bt = w.createChild("Poster")
        bt.uri = "pkg:/images/amp-btn.png"
        bt.translation = [10 + i * 60, 554]
        bt.width = 54
        bt.height = 24
        lb = AmpLabel(w, 10 + i * 60, 559, 54, names[i], "0x1A1A24FF", 10, true)
        lb.horizAlign = "center"
    end for
    m.plTime = AmpLcd(w, 330, 554, 230, 24)
    m.plTimeLabel = AmpLabel(m.plTime, 0, 3, 222, "", m.c.green, 13, true)
    m.plTimeLabel.horizAlign = "right"
    m.plState = AmpLabel(w, 10, 592, 550, "", m.c.title, 11, true)
end sub

' ---------------------------------------------------------------- show / tracks
sub onShowSet()
    s = m.top.show
    m.tracks = s.tracks
    m.top.findNode("photo").uri = AnyToStr(s.photo)
    m.logo.uri = AnyToStr(s.logo)
    artist = AnyToStr(s.artist)
    if artist = "" then artist = "Live"
    m.artist = artist
    m.plArtist.text = UCase(artist)
    m.plTitle.text = UCase(AnyToStr(s.date) + "  ·  " + AnyToStr(s.source))
    m.plVenue.text = UCase(AnyToStr(s.venue) + "  ·  " + AnyToStr(s.location))
    m.plTotal.text = AnyToStr(m.tracks.Count()) + " TRACKS  ·  " + FmtTime(s.duration)
    m.artistLine.text = UCase(artist + "  ·  " + AnyToStr(s.date))
    fillList()
    m.list.setFocus(true)
    playTrack(0)
end sub

sub fillList()
    c = CreateObject("roSGNode", "ContentNode")
    for i = 0 to m.tracks.Count() - 1
        n = c.createChild("ContentNode")
        mark = "  "
        if i = m.cur then mark = "» "         ' the Roku font has no ▶ (it draws a box)
        n.title = mark + AnyToStr(i + 1) + ". " + AnyToStr(m.tracks[i].title) + "   (" + FmtTime(m.tracks[i].length) + ")"
    end for
    focusAt = m.list.itemFocused
    m.list.content = c
    if focusAt >= 0 and focusAt < m.tracks.Count() then m.list.jumpToItem = focusAt
end sub

sub playTrack(i as Integer)
    if i < 0 or i >= m.tracks.Count() then return
    m.cur = i
    tr = m.tracks[i]
    m.marquee.text = AnyToStr(i + 1) + ". " + UCase(m.artist) + " - " + AnyToStr(tr.title) + " (" + FmtTime(tr.length) + ")   ***   "
    m.marquee.text = m.marquee.text + m.marquee.text
    m.marqueeX = 0.0
    kb = Int(AnyToNum(tr.kbps))
    if kb > 0 then m.kbps.text = AnyToStr(kb) + " kbps" else m.kbps.text = "VBR"
    m.trackLine.text = "TRACK " + Pad2(i + 1) + " / " + Pad2(m.tracks.Count())
    fillList()
    m.list.jumpToItem = i
    c = CreateObject("roSGNode", "ContentNode")
    c.url = tr.url
    c.streamFormat = "mp3"
    c.title = AnyToStr(tr.title)
    m.audio.control = "stop"
    m.audio.content = c
    m.audio.control = "play"
    m.posBase = 0
    m.posMark = m.clock.TotalMilliseconds()
    m.havePos = false
    m.spec = invalid
    m.plState.text = "LOADING…"
    requestSpectrum()
end sub

sub requestSpectrum()
    if m.cur < 0 then return
    m.specFor = m.cur
    m.tasks.Push(ApiGetUrl(m.tracks[m.cur].spectrum, "onSpectrum"))
    if m.tasks.Count() > 8 then m.tasks.Shift()
end sub

sub onSpectrum(ev as Object)
    r = ev.getData()
    if r = invalid or m.specFor <> m.cur then return
    if r.state = "ready" and r.frames <> invalid then
        m.spec = { fps: AnyToNum(r.fps), frames: r.frames }
    else if r.state = "running" then
        m.specRetry.control = "start"
    end if
end sub

' ---------------------------------------------------------------- levels
function playPosition() as Float
    p = m.posBase
    if m.playing and m.havePos then p = p + (m.clock.TotalMilliseconds() - m.posMark) / 1000.0
    return p
end function

function bandTargets() as Object
    out = []
    if not m.playing or not m.havePos then
        for b = 0 to m.nb - 1
            out.Push(0.0)
        end for
        return out
    end if
    if m.spec <> invalid then
        idx = Int(playPosition() * m.spec.fps)
        if idx >= 0 and idx < m.spec.frames.Count() then
            row = m.spec.frames[idx]
            for b = 0 to m.nb - 1
                out.Push(Val(Mid(row, b + 1, 1)) / 9.0)
            end for
            return out
        end if
    end if
    for b = 0 to m.nb - 1                               ' simulated until the analysis is ready
        shape = 0.85 - 0.5 * (b / m.nb)
        m.sim[b] = m.sim[b] * 0.7 + 0.3 * (Rnd(0) * shape + 0.15)
        out.Push(m.sim[b])
    end for
    return out
end function

sub onTick()
    m.frame = m.frame + 1
    targets = bandTargets()
    bass = 0.0
    mids = 0.0
    highs = 0.0
    for b = 0 to m.nb - 1
        v = targets[b]
        if v > m.level[b] then
            m.level[b] = m.level[b] * 0.35 + v * 0.65
        else
            m.level[b] = m.level[b] * 0.8 + v * 0.2
        end if
        if m.level[b] > m.peak[b] then m.peak[b] = m.level[b] else m.peak[b] = m.peak[b] - 0.025
        if m.peak[b] < 0 then m.peak[b] = 0
        if b < 8 then
            bass = bass + m.level[b] / 8
        else if b < 17 then
            mids = mids + m.level[b] / 9
        else
            highs = highs + m.level[b] / 7
        end if
        ' main-window analyzer
        h = Int(m.level[b] * m.anaH)
        m.anaMasks[b].height = m.anaH - h
        m.anaCaps[b].translation = [12 + b * 8, 58 + m.anaH - Int(m.peak[b] * m.anaH) - 1]
        ' mirrored spectrum visualizer
        if m.vizMode = 1 then
            hv = Int(m.level[b] * 80)
            m.vsUpMask[b].height = 80 - hv
            m.vsDn[b].height = Int(hv * 0.6) + 1
        end if
    end for
    renderEq()
    if m.vizMode = 0 then renderScope(bass, mids, highs)
    ' marquee scroll
    if m.playing then
        m.marqueeX = m.marqueeX - 2.2
        half = Len(m.marquee.text) * 4.6
        if half > 0 and -m.marqueeX > half then m.marqueeX = m.marqueeX + half
        m.marquee.translation = [Int(m.marqueeX), 0]
    end if
    updateTimes()
end sub

sub renderEq()
    curveY = []
    for i = 0 to 10
        if i = 0 then
            target = 0.55
        else
            b = Int((i - 1) * (m.nb - 1) / 9)
            target = 0.35 + m.level[b] * 0.55
        end if
        m.eqLevel[i] = m.eqLevel[i] * 0.85 + target * 0.15     ' slow drift, like an auto EQ
        x = 22 + i * 48
        if i > 0 then x = x + 16
        m.eqThumbs[i].translation = [x, 52 + Int((1 - m.eqLevel[i]) * 56)]
        if i > 0 then curveY.Push(m.eqLevel[i])
    end for
    n = m.eqDots.Count()
    for k = 0 to n - 1
        f = k * 9.0 / (n - 1)
        i0 = Int(f)
        if i0 > 8 then i0 = 8
        fr = f - i0
        v = curveY[i0] * (1 - fr) + curveY[i0 + 1] * fr
        m.eqDots[k].translation = [k * 10 + 4, Int((1 - v) * 15) + 1]
    end for
end sub

sub renderScope(bass as Float, mids as Float, highs as Float)
    ph = m.frame * 0.22
    mid = m.vizH / 2 - 2
    amp = 12 + bass * 70
    for i = 0 to m.np - 1
        m.trail2[i].translation = m.trail[i].translation
        m.trail[i].translation = m.scope[i].translation
        x = i * 6 + 2
        y = mid + amp * Sin(i * 0.13 + ph) + mids * 34 * Sin(i * 0.41 - ph * 1.7) + highs * 18 * Sin(i * 1.07 + ph * 3.1)
        if not m.playing then y = mid + 2 * Sin(i * 0.2 + ph)
        if y < 0 then y = 0
        if y > m.vizH - 4 then y = m.vizH - 4
        m.scope[i].translation = [x, Int(y)]
    end for
end sub

sub updateTimes()
    if m.cur < 0 then return
    p = playPosition()
    total = AnyToNum(m.tracks[m.cur].length)
    if m.havePos and m.audio.duration <> invalid and m.audio.duration > 0 then total = m.audio.duration
    mm = Int(p / 60)
    ss = Int(p) MOD 60
    if mm > 99 then mm = 99
    digits = Pad2(mm) + Pad2(ss)
    for k = 0 to 3
        m.timeDigits[k].uri = "pkg:/images/led-" + Mid(digits, k + 1, 1) + ".png"
    end for
    blink = (m.audio.state = "paused") and (m.frame MOD 14 < 7)
    for each d in m.timeDigits
        d.visible = not blink
    end for
    frac = 0
    if total > 0 then frac = p / total
    if frac > 1 then frac = 1
    m.seekFill.width = Int(536 * frac) + 1
    m.seekThumb.translation = [12 + Int(508 * frac), 144]
    m.plTimeLabel.text = FmtTime(p) + " / " + FmtTime(total)
end sub

' ---------------------------------------------------------------- state
sub setButtons(st as String)
    for each k in ["play", "pause", "stop"]
        if k = st then m.btns[k].bg.uri = "pkg:/images/amp-btn-on.png" else m.btns[k].bg.uri = "pkg:/images/amp-btn.png"
    end for
    m.stGlyph.uri = "pkg:/images/amp-" + st + ".png"
end sub

sub onAudioState()
    s = m.audio.state
    m.playing = (s = "playing")
    if s = "playing" then
        setButtons("play")
        if m.havePos then m.plState.text = "PLAYING" else m.plState.text = "BUFFERING…"
        m.posMark = m.clock.TotalMilliseconds()
    else if s = "paused" then
        setButtons("pause")
        m.plState.text = "PAUSED"
    else if s = "buffering" then
        m.plState.text = "BUFFERING…"
    else if s = "finished" then
        if m.cur + 1 < m.tracks.Count() then
            playTrack(m.cur + 1)
        else
            setButtons("stop")
            m.plState.text = "END OF SHOW"
        end if
    else if s = "stopped" then
        setButtons("stop")
    else if s = "error" then
        setButtons("stop")
        m.plState.text = "CAN'T PLAY THIS TRACK"
    end if
end sub

sub onAudioPos()
    if m.audio.position > 0 and not m.havePos then
        m.havePos = true
        if m.playing then m.plState.text = "PLAYING"
    end if
    m.posBase = m.audio.position
    m.posMark = m.clock.TotalMilliseconds()
end sub

' ---------------------------------------------------------------- input
sub selectItem(i as Integer)
    if m.clock.TotalMilliseconds() - m.lastSelect < 350 then return     ' same OK press seen twice
    m.lastSelect = m.clock.TotalMilliseconds()
    if i = m.cur then togglePause() else playTrack(i)
end sub

sub onListSelect()
    selectItem(m.list.itemSelected)
end sub

sub flash(name as String)
    m.btns[name].bg.uri = "pkg:/images/amp-btn-on.png"
    m.flashName = name
    if m.flashTimer = invalid then
        m.flashTimer = CreateObject("roSGNode", "Timer")
        m.flashTimer.duration = 0.2
        m.flashTimer.observeField("fire", "unflash")
    end if
    m.flashTimer.control = "start"
end sub

sub unflash()
    if m.flashName <> invalid then m.btns[m.flashName].bg.uri = "pkg:/images/amp-btn.png"
end sub

sub togglePause()
    if m.audio.state = "playing" then
        m.audio.control = "pause"
    else if m.audio.state = "paused" then
        m.audio.control = "resume"
    else
        playTrack(m.cur)
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if key = "back" then
        m.audio.control = "stop"
        m.tick.control = "stop"
        m.top.closed = true
        return true
    else if key = "OK" then
        selectItem(m.list.itemFocused)
        return true
    else if key = "play" then
        togglePause()
        return true
    else if key = "right" then
        flash("next")
        playTrack(m.cur + 1)
        return true
    else if key = "left" then
        flash("prev")
        playTrack(m.cur - 1)
        return true
    else if key = "options" then
        m.vizMode = (m.vizMode + 1) MOD 2
        setVizTitle()
        return true
    else if key = "fastforward" or key = "rewind" then
        d = 30
        if key = "rewind" then d = -30
        m.audio.seek = m.posBase + d
        return true
    end if
    return false
end function


' Minimal music player: Audio node + spectrum bars synced to playback.
' Spectrum frames come from the CDN (/api/music/spectrum): 24 bands x 10 fps, one digit (0-9) per band.
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("band"), 14, true)
    SetFont(m.top.findNode("date"), 44, true)
    SetFont(m.top.findNode("venue"), 18)
    SetFont(m.top.findNode("src"), 12, true)
    SetFont(m.top.findNode("npLabel"), 13, true)
    SetFont(m.top.findNode("trackTitle"), 30, true)
    SetFont(m.top.findNode("tLeft"), 14, true)
    SetFont(m.top.findNode("tRight"), 14, true)
    SetFont(m.top.findNode("state"), 13, true)
    SetFont(m.top.findNode("listHead"), 13, true)
    SetFont(m.top.findNode("specNote"), 12, true)
    SetFont(m.top.findNode("hint"), 12, true)
    m.list = m.top.findNode("list")
    m.list.font = "font:MediumSystemFont"
    m.list.font.size = 16
    m.list.focusedFont = "font:MediumBoldSystemFont"
    m.list.focusedFont.size = 16
    m.list.observeField("itemSelected", "onListSelect")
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
    buildBars()
    m.tick.control = "start"
end sub

' ---------------------------------------------------------------- spectrum bars
sub buildBars()
    m.nb = 24
    m.barW = 40
    m.gap = 7
    m.maxH = 210
    holder = m.top.findNode("spectrum")
    colors = []
    for b = 0 to m.nb - 1
        if b < 8 then
            colors.Push("0x46637FFF")      ' bass: Bauhaus blue
        else if b < 17 then
            colors.Push("0xC8A45CFF")      ' mids: ochre
        else
            colors.Push("0xB4553CFF")      ' highs: red
        end if
    end for
    m.bars = []
    m.refl = []
    m.caps = []
    m.level = []
    m.peak = []
    m.sim = []
    for b = 0 to m.nb - 1
        x = b * (m.barW + m.gap)
        r = holder.createChild("Rectangle")
        r.translation = [x, -2]
        r.width = m.barW
        r.height = 2
        r.color = colors[b]
        rf = holder.createChild("Rectangle")
        rf.translation = [x, 4]
        rf.width = m.barW
        rf.height = 1
        rf.color = colors[b]
        rf.opacity = 0.16
        cap = holder.createChild("Rectangle")
        cap.translation = [x, -6]
        cap.width = m.barW
        cap.height = 3
        cap.color = "0xE8DFCFFF"
        m.bars.Push(r)
        m.refl.Push(rf)
        m.caps.Push(cap)
        m.level.Push(0.0)
        m.peak.Push(0.0)
        m.sim.Push(0.3)
    end for
end sub

function bandTargets() as Object
    out = []
    if not m.playing or not m.havePos then          ' nothing audible yet (still loading) or paused
        for b = 0 to m.nb - 1
            out.Push(0.0)
        end for
        return out
    end if
    playPos = m.posBase + (m.clock.TotalMilliseconds() - m.posMark) / 1000.0
    if m.spec <> invalid then
        idx = Int(playPos * m.spec.fps)
        if idx >= 0 and idx < m.spec.frames.Count() then
            row = m.spec.frames[idx]
            for b = 0 to m.nb - 1
                out.Push(Val(Mid(row, b + 1, 1)) / 9.0)
            end for
            return out
        end if
    end if
    ' simulated while the analysis is warming up: a musical-looking random walk per band
    for b = 0 to m.nb - 1
        shape = 0.85 - 0.5 * (b / m.nb)
        m.sim[b] = m.sim[b] * 0.7 + 0.3 * (Rnd(0) * shape + 0.15)
        out.Push(m.sim[b])
    end for
    return out
end function

sub onTick()
    targets = bandTargets()
    for b = 0 to m.nb - 1
        v = targets[b]
        if v > m.level[b] then
            m.level[b] = m.level[b] * 0.35 + v * 0.65     ' fast attack
        else
            m.level[b] = m.level[b] * 0.8 + v * 0.2       ' slower release
        end if
        if m.level[b] > m.peak[b] then
            m.peak[b] = m.level[b]
        else
            m.peak[b] = m.peak[b] - 0.02
        end if
        if m.peak[b] < 0 then m.peak[b] = 0
        h = Int(m.level[b] * m.maxH) + 2
        m.bars[b].height = h
        m.bars[b].translation = [b * (m.barW + m.gap), -h]
        m.refl[b].height = Int(h * 0.3) + 1
        m.caps[b].translation = [b * (m.barW + m.gap), -Int(m.peak[b] * m.maxH) - 8]
    end for
    updateTimes()
end sub

' ---------------------------------------------------------------- show / tracks
sub onShowSet()
    s = m.top.show
    m.tracks = s.tracks
    m.top.findNode("logo").uri = AnyToStr(s.logo)
    m.top.findNode("photo").uri = AnyToStr(s.photo)
    m.top.findNode("date").text = AnyToStr(s.date)
    m.top.findNode("venue").text = AnyToStr(s.venue) + Chr(10) + AnyToStr(s.location)
    m.top.findNode("src").text = AnyToStr(s.source)
    c = CreateObject("roSGNode", "ContentNode")
    for i = 0 to m.tracks.Count() - 1
        n = c.createChild("ContentNode")
        n.title = "  " + Pad2(i + 1) + "   " + AnyToStr(m.tracks[i].title) + "   ·   " + FmtTime(m.tracks[i].length)
    end for
    m.list.content = c
    m.list.setFocus(true)
    playTrack(0)
end sub

sub playTrack(i as Integer)
    if i < 0 or i >= m.tracks.Count() then return
    m.cur = i
    t = m.tracks[i]
    m.top.findNode("trackTitle").text = AnyToStr(t.title)
    m.top.findNode("npLabel").text = "NOW PLAYING   ·   TRACK " + AnyToStr(i + 1) + " OF " + AnyToStr(m.tracks.Count())
    m.list.jumpToItem = i
    c = CreateObject("roSGNode", "ContentNode")
    c.url = t.url
    c.streamFormat = "mp3"
    c.title = AnyToStr(t.title)
    m.audio.control = "stop"
    m.audio.content = c
    m.audio.control = "play"
    m.posBase = 0
    m.posMark = m.clock.TotalMilliseconds()
    m.havePos = false
    m.spec = invalid
    m.top.findNode("specNote").text = "SPECTRUM  ·  ANALYSING THE RECORDING (SIMULATED UNTIL READY)"
    m.top.findNode("state").text = "LOADING"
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
        m.top.findNode("specNote").text = "SPECTRUM  ·  ANALYSED FROM THE RECORDING"
    else if r.state = "running" then
        m.specRetry.control = "start"
    else
        m.top.findNode("specNote").text = "SPECTRUM  ·  SIMULATED"
    end if
end sub

sub onAudioState()
    s = m.audio.state
    m.playing = (s = "playing")
    if s = "playing" then
        if m.havePos then
            m.top.findNode("state").text = "PLAYING"
        else
            m.top.findNode("state").text = "BUFFERING"
        end if
        m.posMark = m.clock.TotalMilliseconds()
    else if s = "paused" then
        m.top.findNode("state").text = "PAUSED"
    else if s = "buffering" then
        m.top.findNode("state").text = "BUFFERING"
    else if s = "finished" then
        if m.cur + 1 < m.tracks.Count() then
            playTrack(m.cur + 1)
        else
            m.top.findNode("state").text = "END OF SHOW"
        end if
    else if s = "error" then
        m.top.findNode("state").text = "CAN'T PLAY THIS TRACK"
    end if
end sub

sub onAudioPos()
    if m.audio.position > 0 and not m.havePos then
        m.havePos = true                               ' first real position: audio is audible now
        if m.playing then m.top.findNode("state").text = "PLAYING"
    end if
    m.posBase = m.audio.position
    m.posMark = m.clock.TotalMilliseconds()
end sub

sub updateTimes()
    if m.cur < 0 then return
    playPos = m.posBase
    if m.playing and m.havePos then playPos = playPos + (m.clock.TotalMilliseconds() - m.posMark) / 1000.0
    total = AnyToNum(m.tracks[m.cur].length)
    if m.havePos and m.audio.duration <> invalid and m.audio.duration > 0 then total = m.audio.duration
    m.top.findNode("tLeft").text = FmtTime(playPos)
    m.top.findNode("tRight").text = FmtTime(total)
    frac = 0
    if total > 0 then frac = playPos / total
    if frac > 1 then frac = 1
    m.top.findNode("pb").width = Int(640 * frac) + 1
end sub

' ---------------------------------------------------------------- input
sub selectItem(i as Integer)
    if m.clock.TotalMilliseconds() - m.lastSelect < 350 then return     ' same OK press seen twice
    m.lastSelect = m.clock.TotalMilliseconds()
    if i = m.cur then
        togglePause()
    else
        playTrack(i)
    end if
end sub

sub onListSelect()
    selectItem(m.list.itemSelected)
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
        playTrack(m.cur + 1)
        return true
    else if key = "left" then
        playTrack(m.cur - 1)
        return true
    else if key = "fastforward" or key = "rewind" then
        d = 30
        if key = "rewind" then d = -30
        m.audio.seek = m.posBase + d
        return true
    end if
    return false
end function

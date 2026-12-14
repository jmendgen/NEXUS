' Live: Kick cards (zone "kick") above a YouTube Live row (zone "yt").
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("ytHead"), 13, true)
    SetFont(m.top.findNode("ytStatus"), 13, true)
    SetFont(m.top.findNode("hint"), 13)
    m.cardHolder = m.top.findNode("cards")
    m.tileHolder = m.top.findNode("tiles")
    m.ytStatus = m.top.findNode("ytStatus")
    m.channels = []
    m.cards = []
    m.yt = []
    m.tiles = []
    m.index = 0
    m.ytIndex = 0
    m.zone = "kick"
    m.accents = [m.t.red, m.t.blue, m.t.ochre]
    m.timer = m.top.findNode("refresh")
    m.timer.observeField("fire", "load")
    m.statusClear = m.top.findNode("statusClear")
    m.statusClear.observeField("fire", "clearStatus")
    m.top.observeField("focusedChild", "render")
    m.top.observeField("visible", "onVisible")
    ' live preview
    m.pvLayer = m.top.findNode("previewLayer")
    m.preview = m.top.findNode("preview")
    m.pvLoading = m.top.findNode("pvLoading")
    SetFont(m.pvLoading, 11, true)
    SetFont(m.top.findNode("pvTag"), 10, true)
    m.preview.observeField("state", "onPreviewState")
    m.pvDelay = m.top.findNode("pvDelay")
    m.pvDelay.observeField("fire", "startPreview")
    m.pvBlink = m.top.findNode("pvBlink")
    m.pvBlink.observeField("fire", "onBlink")
    m.pvUrl = ""
    m.pvIndex = -1
    m.pvKey = ""
    ' YouTube hand-off (same card and simulator preview as Trailer+)
    m.handMode = ""              ' "" | "hand" (hand-off card) | "sim" (simulator preview)
    m.clock = CreateObject("roTimespan")
    for each id in ["hKicker", "simChip", "simLive", "simTime", "simHint"]
        SetFont(m.top.findNode(id), 13, true)
    end for
    SetFont(m.top.findNode("hTitle"), 30, true)
    SetFont(m.top.findNode("hSub"), 19, true)
    SetFont(m.top.findNode("hLink"), 15)
    SetFont(m.top.findNode("hHint"), 13, true)
    SetFont(m.top.findNode("simNote"), 15)
    SetFont(m.top.findNode("simTitle"), 32, true)
    SetFont(m.top.findNode("simMeta"), 16)
    m.handTick = m.top.findNode("handTick")
    m.handTick.observeField("fire", "onHandTick")
    m.simTick = m.top.findNode("simTick")
    m.simTick.observeField("fire", "onSimTick")
    m.simDelay = m.top.findNode("simDelay")
    m.simDelay.observeField("fire", "startSim")
    m.simAnim = m.top.findNode("simAnim")
    m.simAnim.observeField("state", "onSimAnim")
end sub

sub onShow(params as Dynamic)
    load()
    m.timer.control = "start"
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
    render()
end sub

sub load()
    m.task = ApiGet("/api/live", "onLive")
    m.ytTask = ApiGet("/api/youtube", "onYouTube")
end sub

sub onLive(ev as Object)
    r = ev.getData()
    if r = invalid or r.channels = invalid then return
    m.channels = r.channels
    buildCards()
end sub

sub onYouTube(ev as Object)
    r = ev.getData()
    if r = invalid or r.items = invalid then return
    m.yt = r.items
    buildTiles()
end sub

sub buildCards()
    m.cardHolder.removeChildrenIndex(m.cardHolder.getChildCount(), 0)
    m.cards = []
    for i = 0 to m.channels.Count() - 1
        ch = m.channels[i]
        g = m.cardHolder.createChild("Group")
        g.translation = [0, i * 110]
        frame = g.createChild("Rectangle")           ' gold focus frame (3px), behind the card
        frame.translation = [-3, -3]
        frame.width = 950
        frame.height = 106
        frame.color = m.t.ochre
        bg = g.createChild("Rectangle")              ' square card (panel / focused)
        bg.width = 944
        bg.height = 100
        if ch.avatarCustom = true then
            av = g.createChild("Poster")            ' a real picture (custom image or Kick profile photo)
            av.translation = [30, 12]
            av.width = 76
            av.height = 76
            av.uri = AnyToStr(ch.avatar)
        else
            disc = g.createChild("Poster")          ' Bauhaus disc in the card's accent colour + initials
            disc.translation = [30, 12]
            disc.width = 76
            disc.height = 76
            disc.uri = "pkg:/images/avatar-disc.png"
            disc.blendColor = m.accents[i MOD 3]
            shade = g.createChild("Poster")
            shade.translation = [77, 15]
            shade.width = 18
            shade.height = 18
            shade.uri = "pkg:/images/avatar-disc.png"
            shade.blendColor = m.t.dark
            shade.opacity = 0.35
            ini = g.createChild("Label")
            ini.translation = [30, 12]
            ini.width = 76
            ini.height = 76
            ini.horizAlign = "center"
            ini.vertAlign = "center"
            ini.text = AnyToStr(ch.initials)
            ini.color = m.t.text
            SetFont(ini, 26, true)
        end if
        ring = g.createChild("Poster")
        ring.translation = [26, 8]
        ring.width = 84
        ring.height = 84
        ring.uri = "pkg:/images/ring.png"
        name = g.createChild("Label")
        name.translation = [130, 10]
        name.width = 600
        name.text = AnyToStr(ch.name)
        name.color = m.t.text
        SetFont(name, 24, true)
        badge = g.createChild("Rectangle")           ' square badge
        badge.translation = [130, 44]
        badge.width = 72
        badge.height = 22
        badgeText = g.createChild("Label")
        badgeText.translation = [130, 44]
        badgeText.width = 72
        badgeText.height = 22
        badgeText.horizAlign = "center"
        badgeText.vertAlign = "center"
        SetFont(badgeText, 12, true)
        if ch.isLive = true and ch.fallback <> true then
            badge.color = m.t.red
            badgeText.text = "LIVE"
            badgeText.color = m.t.text
        else if ch.fallback = true then
            badge.color = m.t.blue
            badgeText.text = "TEST"
            badgeText.color = m.t.text
        else
            badge.color = m.t.line
            badgeText.text = "OFFLINE"
            badgeText.color = m.t.muted
        end if
        meta = g.createChild("Label")
        meta.translation = [214, 46]
        meta.width = 540
        metaText = AnyToStr(ch.category)
        if AnyToNum(ch.viewers) > 0 then metaText = metaText + "   ·   " + AnyToStr(ch.viewers) + " watching"
        metaText = metaText + "   ·   kick.com/" + AnyToStr(ch.slug)
        meta.text = UCase(metaText)
        meta.color = m.t.muted
        SetFont(meta, 13, true)
        desc = g.createChild("Label")
        desc.translation = [130, 72]
        desc.width = 620
        descLine = AnyToStr(ch.streamTitle)
        if descLine = "" then descLine = AnyToStr(ch.description)
        if ch.note <> invalid and ch.note <> "" then descLine = descLine + "   (" + ch.note + ")"
        desc.text = descLine
        desc.color = "0xD5CBB9FF"
        SetFont(desc, 15)
        ' ---- preview window (16:9, right edge): Kick's live thumbnail; the focused card gets live video
        pvBg = g.createChild("Rectangle")
        pvBg.translation = [774, 5]
        pvBg.width = 160
        pvBg.height = 90
        pvBg.color = "0x15120FFF"
        pvText = g.createChild("Label")
        pvText.translation = [774, 5]
        pvText.width = 160
        pvText.height = 90
        pvText.horizAlign = "center"
        pvText.vertAlign = "center"
        SetFont(pvText, 11, true)
        pvText.color = m.t.dim
        thumb = g.createChild("Poster")
        thumb.translation = [774, 5]
        thumb.width = 160
        thumb.height = 90
        thumb.loadDisplayMode = "scaleToZoom"
        thumb.uri = AnyToStr(ch.thumbnail)
        hasStream = (ch.isLive = true) and AnyToStr(ch.url) <> ""
        if not hasStream then
            pvText.text = "OFFLINE"
        else if ch.fallback = true then
            pvText.text = "TEST STREAM"
        else
            pvText.text = "LIVE NOW"           ' shown until (or unless) Kick's thumbnail loads on top
            pvText.color = m.t.muted
        end if
        m.cards.Push({ frame: frame, bg: bg, ring: ring, hasStream: hasStream })
    end for
    if m.index >= m.cards.Count() then m.index = 0
    render()
    schedulePreview()
end sub

sub buildTiles()
    m.tileHolder.removeChildrenIndex(m.tileHolder.getChildCount(), 0)
    m.tiles = []
    for i = 0 to m.yt.Count() - 1
        it = m.yt[i]
        g = m.tileHolder.createChild("Group")
        g.translation = [i * 240, 0]
        frame = g.createChild("Rectangle")           ' gold focus frame (3px), behind the picture
        frame.translation = [-3, -3]
        frame.width = 230
        frame.height = 132
        frame.color = m.t.ochre
        bg = g.createChild("Rectangle")
        bg.width = 224
        bg.height = 126
        bg.color = m.t.panel
        thumb = g.createChild("Poster")
        thumb.width = 224
        thumb.height = 126
        thumb.loadDisplayMode = "scaleToZoom"
        thumb.uri = AnyToStr(it.thumb)
        badge = g.createChild("Rectangle")
        badge.translation = [8, 8]
        badge.width = 78
        badge.height = 20
        badge.color = m.t.red
        bt = g.createChild("Label")
        bt.translation = [8, 8]
        bt.width = 78
        bt.height = 20
        bt.horizAlign = "center"
        bt.vertAlign = "center"
        bt.text = "YOUTUBE"
        bt.color = m.t.text
        SetFont(bt, 11, true)
        name = g.createChild("Label")
        name.translation = [0, 134]
        name.width = 224
        name.text = UCase(AnyToStr(it.name))
        SetFont(name, 14, true)
        sub2 = g.createChild("Label")
        sub2.translation = [0, 154]
        sub2.width = 224
        sub2.text = AnyToStr(it.author)
        sub2.color = m.t.dim
        SetFont(sub2, 12)
        m.tiles.Push({ frame: frame, name: name, thumb: thumb })
    end for
    if m.ytIndex >= m.tiles.Count() then m.ytIndex = 0
    if m.zone = "yt" and m.tiles.Count() = 0 then m.zone = "kick"
    render()
end sub

sub render()
    focused = m.top.isInFocusChain()
    if m.pvLayer <> invalid then schedulePreview()
    for i = 0 to m.cards.Count() - 1
        c = m.cards[i]
        isOn = (m.zone = "kick") and (i = m.index) and focused
        c.frame.visible = isOn
        if isOn then
            c.bg.color = m.t.surfaceHi
            c.ring.blendColor = m.t.ochre
        else
            c.bg.color = m.t.panel
            c.ring.blendColor = m.t.line
        end if
    end for
    for i = 0 to m.tiles.Count() - 1
        c = m.tiles[i]
        isOn = (m.zone = "yt") and (i = m.ytIndex) and focused
        c.frame.visible = isOn
        if isOn then
            c.name.color = m.t.text
            c.thumb.opacity = 1.0
        else
            c.name.color = m.t.muted
            c.thumb.opacity = 0.72
        end if
    end for
end sub

' ---- YouTube hand-off: the CDN sends ECP "launch 837" (YouTube) to this Roku with the video id.
' Same card as Trailer+; in the simulator (which can't run other channels) the hand-off is acted out.
sub openYouTube(it as Object)
    m.handItem = it
    m.top.findNode("hThumb").uri = AnyToStr(it.thumb)
    m.top.findNode("hTitle").text = AnyToStr(it.name)
    m.top.findNode("hHint").text = "BACK  RETURNS TO LIVE"
    m.top.findNode("hSub").text = "Opening in YouTube…"
    m.top.findNode("hLink").text = "Asking the Roku to switch channels…"
    m.top.findNode("hBar").width = 0
    m.top.findNode("hand").visible = true
    setNavVisible(false)                 ' the side menu is drawn above the views: hide it under the full-screen card
    m.handMode = "hand"
    m.handDone = false
    m.progress = 0
    m.enteredAt = m.clock.TotalMilliseconds()
    m.top.findNode("keyTrap").setFocus(true)
    m.handTick.control = "start"
    ip = ""
    ips = CreateObject("roDeviceInfo").GetIPAddrs()
    if ips <> invalid then
        for each k in ips
            if ip = "" then ip = AnyToStr(ips[k])
        end for
    end if
    m.launchTask = ApiPost("/api/youtube/launch", { id: it.id, ip: ip })
    m.launchTask.observeField("response", "onLaunch")
end sub

sub onHandTick()
    m.progress = m.progress + 0.02
    if m.progress > 0.9 then m.progress = 0.9            ' the CDN's answer fills the bar
    m.top.findNode("hBar").width = Int(420 * m.progress)
end sub

sub onLaunch(ev as Object)
    if m.handMode <> "hand" then return
    r = ev.getData()
    m.handDone = true
    m.handTick.control = "stop"
    sb = m.top.findNode("hSub")
    lk = m.top.findNode("hLink")
    if r = invalid then r = { ok: false, error: "No answer from the NEXUS CDN" }
    if r.ok = true then
        m.top.findNode("hBar").width = 420
        sb.text = "Opened in YouTube"
        lk.text = "Deep link sent: YouTube opens on this live stream. NEXUS closes while you watch; reopen it from Home."
        return
    end if
    if r.simulator = true then                          ' acted out instead: see startSim
        m.top.findNode("hBar").width = 420
        sb.text = "Opening in YouTube…"
        lk.text = "Simulator: showing what your Roku would do."
        m.simDelay.control = "start"
        return
    end if
    m.top.findNode("hBar").width = 0
    sb.text = AnyToStr(r.error)
    lk.text = "Watch it on the web: youtube.com/watch?v=" + AnyToStr(m.handItem.videoId)
end sub

' ---------- simulator only: black, the red play mark, then a mock YouTube player showing the stream as live
sub startSim()
    if m.handMode <> "hand" then return
    it = m.handItem
    m.handMode = "sim"
    m.simPos = 0
    m.simPaused = false
    m.top.findNode("simThumb").uri = AnyToStr(it.thumb)
    m.top.findNode("simTitle").text = AnyToStr(it.name)
    meta = AnyToStr(it.author)
    vt = AnyToStr(it.videoTitle)
    if vt <> "" and vt <> AnyToStr(it.name) then
        if meta <> "" then meta = meta + "   ·   "
        meta = meta + vt
    end if
    if meta = "" then meta = "YouTube Live"
    m.top.findNode("simMeta").text = meta
    m.top.findNode("simPlay").opacity = 0
    m.top.findNode("simPlayer").opacity = 0
    renderSim()
    m.top.findNode("sim").visible = true
    m.simAnim.control = "start"
end sub

sub onSimAnim()
    if m.simAnim.state = "stopped" and m.handMode = "sim" then
        m.top.findNode("hand").visible = false
        m.simTick.control = "start"
    end if
end sub

sub onSimTick()
    if m.simPaused then return
    m.simPos = m.simPos + 1
    renderSim()
end sub

sub renderSim()
    m.top.findNode("simTime").text = "WATCHING  " + FmtTime(m.simPos)
    if m.simPaused then
        m.top.findNode("simHint").text = "OK  PLAY     ·     BACK  RETURNS TO LIVE"
    else
        m.top.findNode("simHint").text = "OK  PAUSE     ·     BACK  RETURNS TO LIVE"
    end if
end sub

sub closeHandoff()
    m.handTick.control = "stop"
    m.simTick.control = "stop"
    m.simDelay.control = "stop"
    m.simAnim.control = "stop"
    m.handMode = ""
    m.top.findNode("hand").visible = false
    m.top.findNode("sim").visible = false
    m.top.findNode("sim").opacity = 0
    setNavVisible(true)
    m.top.setFocus(true)
    render()
end sub

sub setNavVisible(on as Boolean)
    nav = m.top.getScene().findNode("nav")
    if nav <> invalid then nav.visible = on
end sub

sub setStatus(text as String)
    m.ytStatus.text = text
    m.statusClear.control = "stop"
    m.statusClear.control = "start"
end sub

sub clearStatus()
    m.ytStatus.text = ""
end sub

'' ---- live preview: one muted Video node follows the focused Kick card
sub schedulePreview()
    want = (m.zone = "kick") and m.top.visible and m.top.isInFocusChain() and m.index < m.cards.Count()
    if want then want = m.cards[m.index].hasStream
    if not want then
        stopPreview()
        return
    end if
    key = m.index.ToStr() + "|" + AnyToStr(m.channels[m.index].url)
    if m.pvKey = key and m.preview.state <> "error" then return       ' already showing / starting this one
    stopPreview()
    m.pvKey = key
    m.pvIndex = m.index
    m.pvLayer.translation = [40 + 774, 140 + m.index * 110 + 5]
    if m.channels[m.index].fallback = true then
        m.top.findNode("pvTag").text = "TEST"
    else
        m.top.findNode("pvTag").text = "LIVE"
    end if
    m.pvLayer.visible = true
    m.pvLoading.visible = true
    m.preview.visible = false
    m.pvDelay.control = "stop"
    m.pvDelay.control = "start"         ' wait for focus to settle before opening a stream
end sub

sub startPreview()
    if m.pvIndex < 0 or m.pvIndex >= m.channels.Count() then return
    ch = m.channels[m.pvIndex]
    c = CreateObject("roSGNode", "ContentNode")
    c.url = AnyToStr(ch.url)
    c.streamFormat = "hls"
    c.live = true
    m.pvUrl = c.url
    m.preview.content = c
    m.preview.mute = true
    m.preview.control = "play"
end sub

sub onPreviewState()
    st = m.preview.state
    if st = "playing" then
        m.pvLoading.visible = false
        m.preview.visible = true
        m.pvBlink.control = "start"
    else if st = "error" or st = "finished" then
        m.preview.visible = false
        m.pvLoading.visible = true
        m.pvLoading.text = "PREVIEW UNAVAILABLE"
        m.pvBlink.control = "stop"
    end if
end sub

sub onBlink()
    d = m.top.findNode("pvDot")
    d.visible = not d.visible
end sub

sub stopPreview()
    m.pvDelay.control = "stop"
    m.pvBlink.control = "stop"
    if m.pvUrl <> "" then m.preview.control = "stop"
    m.pvUrl = ""
    m.pvIndex = -1
    m.pvKey = ""
    m.pvLayer.visible = false
    m.pvLoading.text = "LOADING…"
end sub

sub onVisible()
    if not m.top.visible then
        stopPreview()
        if m.handMode <> "" then closeHandoff()
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if m.handMode = "sim" then
        if key = "back" then
            closeHandoff()
        else if key = "OK" or key = "play" then
            m.simPaused = not m.simPaused
            if m.simPaused then m.top.findNode("simPlay").opacity = 1 else m.top.findNode("simPlay").opacity = 0
            renderSim()
        end if
        return true
    end if
    if m.handMode = "hand" then
        if key = "back" or key = "left" or (key = "OK" and m.handDone = true and m.clock.TotalMilliseconds() - m.enteredAt > 350) then
            closeHandoff()
        end if
        return true
    end if
    if m.zone = "kick" then
        if key = "up" then
            if m.index > 0 then m.index = m.index - 1
        else if key = "down" then
            if m.index < m.cards.Count() - 1 then
                m.index = m.index + 1
            else if m.tiles.Count() > 0 then
                m.zone = "yt"
            end if
        else if key = "OK" or key = "play" then
            if m.index < m.channels.Count() then
                ch = m.channels[m.index]
                stopPreview()                   ' free the decoder for the full-screen player
                m.top.selected = { id: ch.id, type: "live", title: ch.name }
            end if
            return true
        else
            return false
        end if
    else
        if key = "up" then
            m.zone = "kick"
            if m.index >= m.cards.Count() then m.index = m.cards.Count() - 1
            if m.index < 0 then m.index = 0
        else if key = "down" then
            ' last row
        else if key = "left" then
            if m.ytIndex = 0 then return false          ' MainScene opens the menu
            m.ytIndex = m.ytIndex - 1
        else if key = "right" then
            if m.ytIndex < m.tiles.Count() - 1 then m.ytIndex = m.ytIndex + 1
        else if key = "OK" or key = "play" then
            stopPreview()
            if m.ytIndex < m.yt.Count() then openYouTube(m.yt[m.ytIndex])
            return true
        else
            return false
        end if
    end if
    render()
    return true
end function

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
        frame = g.createChild("Rectangle")
        frame.translation = [-3, -3]
        frame.width = 950
        frame.height = 106
        frame.color = m.t.ochre
        bg = g.createChild("Rectangle")
        bg.width = 944
        bg.height = 100
        accent = g.createChild("Rectangle")
        accent.width = 10
        accent.height = 100
        accent.color = m.accents[i MOD 3]
        av = g.createChild("Poster")
        av.translation = [30, 12]
        av.width = 76
        av.height = 76
        av.uri = AnyToStr(ch.avatar)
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
        badge = g.createChild("Rectangle")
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
        meta.width = 700
        metaText = AnyToStr(ch.category)
        if AnyToNum(ch.viewers) > 0 then metaText = metaText + "   ·   " + AnyToStr(ch.viewers) + " watching"
        metaText = metaText + "   ·   kick.com/" + AnyToStr(ch.slug)
        meta.text = UCase(metaText)
        meta.color = m.t.muted
        SetFont(meta, 13, true)
        desc = g.createChild("Label")
        desc.translation = [130, 72]
        desc.width = 790
        descLine = AnyToStr(ch.streamTitle)
        if descLine = "" then descLine = AnyToStr(ch.description)
        if ch.note <> invalid and ch.note <> "" then descLine = descLine + "   (" + ch.note + ")"
        desc.text = descLine
        desc.color = "0xD5CBB9FF"
        SetFont(desc, 15)
        m.cards.Push({ frame: frame, bg: bg, ring: ring })
    end for
    if m.index >= m.cards.Count() then m.index = 0
    render()
end sub

sub buildTiles()
    m.tileHolder.removeChildrenIndex(m.tileHolder.getChildCount(), 0)
    m.tiles = []
    for i = 0 to m.yt.Count() - 1
        it = m.yt[i]
        g = m.tileHolder.createChild("Group")
        g.translation = [i * 240, 0]
        frame = g.createChild("Rectangle")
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

' ---- YouTube hand-off: the CDN sends ECP "launch 837" (YouTube) to this Roku with the video id
sub openYouTube(it as Object)
    setStatus("OPENING " + UCase(AnyToStr(it.name)) + " IN YOUTUBE…")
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

sub onLaunch(ev as Object)
    r = ev.getData()
    if r = invalid then return
    if r.error <> invalid then
        setStatus(UCase(AnyToStr(r.error)))
    else
        setStatus("OPENED IN YOUTUBE")
    end if
end sub

sub setStatus(text as String)
    m.ytStatus.text = text
    m.statusClear.control = "stop"
    m.statusClear.control = "start"
end sub

sub clearStatus()
    m.ytStatus.text = ""
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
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
            if m.ytIndex < m.yt.Count() then openYouTube(m.yt[m.ytIndex])
            return true
        else
            return false
        end if
    end if
    render()
    return true
end function

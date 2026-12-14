' Retro TV / Nexus TV / Trailer+ EPG: rows = channels, columns = time (span seconds from the current step;
' 2 hours from the half hour, or 20 minutes from the five minutes for Trailer+)
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("clock"), 24, true)
    SetFont(m.top.findNode("chNum"), 44, true)
    SetFont(m.top.findNode("chName"), 14, true)
    SetFont(m.top.findNode("nowTitle"), 24, true)
    SetFont(m.top.findNode("nowTime"), 16, true)
    SetFont(m.top.findNode("nextTitle"), 15)
    SetFont(m.top.findNode("okHint"), 12, true)
    SetFont(m.top.findNode("status"), 18)
    SetFont(m.top.findNode("liveText"), 11, true)
    m.tabs = m.top.findNode("tabs")
    m.all = []                   ' every channel the CDN sent; m.channels = the ones in the current section
    m.sections = []
    m.secIdx = 0
    m.onTabs = false
    m.dy = 0                     ' the guide moves down when the section tabs sit under the subtitle
    m.grid = m.top.findNode("grid")
    m.ruler = m.top.findNode("ruler")
    m.nowLine = m.top.findNode("nowLine")
    m.status = m.top.findNode("status")
    m.channels = []
    m.sel = 0
    m.first = 0
    m.rows = 6
    m.rowH = 64
    m.colX = 232                 ' timeline starts here
    m.colW = 752                 ' timeline width (2 hours)
    m.span = 7200
    m.offset = 0                 ' server clock - device clock
    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire", "onTick")
    m.top.observeField("focusedChild", "render")
end sub

sub onShow(params as Dynamic)
    ' Nexus TV: coming in from the menu always starts on the ARD Live tab (back from the player keeps the channel)
    if params = invalid or params.refresh <> true then
        m.secIdx = 0
        m.sel = 0
        m.first = 0
        m.onTabs = true
    end if
    applySection()
    if m.sections.Count() > 0 then applyView()     ' (after applySection, which resets the subtitle)
    load()
    m.tick.control = "start"
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
    render()
end sub

function serverNow() as Integer
    return NowSecs() + m.offset
end function

sub applySection()
    m.span = m.top.span
    m.step = m.top.step
    if m.span <= 0 then m.span = 7200
    if m.step <= 0 then m.step = 1800
    ac = m.top.accent
    m.top.findNode("head").text = m.top.section
    m.top.findNode("sub").text = m.top.subtitle
    m.top.findNode("headAccent").color = ac
    m.nowLine.color = ac
    m.top.findNode("pb").blendColor = ac
    if m.winStart = invalid then m.status.text = "Tuning in to " + m.top.section + "…"
end sub

sub load()
    hours = Str((m.span + m.step) / 3600.0).Trim()
    m.task = ApiGet(m.top.api + "/epg", "onEpg", { hours: hours, align: m.step.ToStr(), viewer: AnyToStr(m.global.viewerId) })
end sub

sub onTick()
    ' reload when the guide window should advance, otherwise just move the "now" line
    if m.winStart <> invalid and serverNow() - m.winStart >= m.step then
        load()
    else
        render()
    end if
end sub

sub onEpg(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid or r.channels = invalid then
        m.status.visible = true
        m.status.text = "Can't reach the NEXUS CDN for the programme guide."
        return
    end if
    m.offset = EpochOf(r.now) - NowSecs()
    m.winStart = EpochOf(r.start)
    m.all = r.channels
    m.sections = []
    if r.sections <> invalid then m.sections = r.sections
    if m.secIdx >= m.sections.Count() then m.secIdx = 0
    applyView()
    building = false
    for each c in m.channels
        if c.programs = invalid or c.programs.Count() = 0 then building = true
    end for
    m.status.visible = (m.channels.Count() = 0)
    if m.channels.Count() = 0 then m.status.text = "No " + m.top.section + " channels are configured."
    if m.sel >= m.channels.Count() then m.sel = 0
    render()
    if building then
        m.status.visible = false
        m.retry = CreateObject("roSGNode", "Timer")
        m.retry.duration = 15
        m.retry.observeField("fire", "load")
        m.retry.control = "start"
    end if
end sub

' Nexus TV sections: only the current section's channels are listed (and flipped through in the player)
sub applyView()
    if m.sections.Count() = 0 then
        m.channels = m.all
        m.tabs.visible = false
        m.onTabs = false
        layoutGuide(0)
        return
    end if
    layoutGuide(42)
    sec = m.sections[m.secIdx]
    m.channels = []
    for each c in m.all
        if AnyToStr(c.section) = AnyToStr(sec.id) then m.channels.Push(c)
    end for
    m.top.findNode("sub").text = AnyToStr(sec.subtitle)
    renderTabs()
end sub

sub layoutGuide(dy as Integer)
    m.dy = dy
    m.top.findNode("info").translation = [40, 136 + dy]
    m.ruler.translation = [0, 266 + dy]
    m.grid.translation = [0, 296 + dy]
end sub

sub renderTabs()
    m.tabs.visible = true
    m.tabs.removeChildrenIndex(m.tabs.getChildCount(), 0)
    focused = m.top.isInFocusChain()
    x = 0
    for i = 0 to m.sections.Count() - 1
        lb = m.tabs.createChild("Label")         ' measured once it is in the scene, then its pill goes under it
        SetFont(lb, 13, true)
        lb.text = AnyToStr(m.sections[i].title)
        w = Int(lb.boundingRect().width) + 24      ' six tabs fit across the guide
        if w < 60 then w = Len(lb.text) * 9 + 24
        pill = CreateObject("roSGNode", "Poster")
        m.tabs.insertChild(pill, m.tabs.getChildCount() - 1)
        pill.translation = [x, 0]
        pill.width = w
        pill.height = 30
        if i = m.secIdx and m.onTabs and focused then
            pill.uri = "pkg:/images/btn-fill-round.9.png"
            pill.blendColor = m.t.ochre
            lb.color = m.t.dark
        else if i = m.secIdx then
            pill.uri = "pkg:/images/btn-fill-round.9.png"
            pill.blendColor = m.top.accent
            lb.color = "0xFFFFFFFF"
        else
            pill.uri = "pkg:/images/btn-line-round.9.png"
            pill.blendColor = m.t.line
            lb.color = m.t.muted
        end if
        lb.translation = [x, 0]
        lb.width = w
        lb.height = 30
        lb.horizAlign = "center"
        lb.vertAlign = "center"
        x = x + w + 8
    end for
end sub

sub switchSection(d as Integer)
    n = m.secIdx + d
    if n < 0 or n >= m.sections.Count() then return
    m.secIdx = n
    m.sel = 0
    m.first = 0
    applyView()
    render()
end sub

function hhmm(epoch as Dynamic) as String
    d = CreateObject("roDateTime")
    d.FromSeconds(EpochOf(epoch))
    d.ToLocalTime()
    return Pad2(d.GetHours()) + ":" + Pad2(d.GetMinutes())
end function

function xFor(epoch as Dynamic) as Float
    return m.colX + (EpochOf(epoch) - m.winStart) * m.colW / m.span
end function

sub render()
    if m.winStart = invalid then return
    focused = m.top.isInFocusChain() and not m.onTabs
    if m.sections.Count() > 0 then renderTabs()
    now = serverNow()
    m.top.findNode("clock").text = hhmm(now)

    ' time ruler
    m.ruler.removeChildrenIndex(m.ruler.getChildCount(), 0)
    for k = 0 to Int(m.span / m.step)
        lb = m.ruler.createChild("Label")
        lb.text = hhmm(m.winStart + k * m.step)
        lb.translation = [xFor(m.winStart + k * m.step) + 6, 0]
        lb.color = m.t.muted
        SetFont(lb, 14, true)
        tickR = m.ruler.createChild("Rectangle")
        tickR.translation = [xFor(m.winStart + k * m.step), 0]
        tickR.width = 1
        tickR.height = 22
        tickR.color = m.t.line
    end for

    ' rows
    if m.sel < m.first then m.first = m.sel
    if m.sel >= m.first + m.rows then m.first = m.sel - m.rows + 1
    m.grid.removeChildrenIndex(m.grid.getChildCount(), 0)
    last = m.first + m.rows - 1
    if last > m.channels.Count() - 1 then last = m.channels.Count() - 1
    for i = m.first to last
        ch = m.channels[i]
        y = (i - m.first) * m.rowH
        isSel = (i = m.sel)
        g = m.grid.createChild("Group")
        g.translation = [0, y]
        head = g.createChild("Rectangle")
        head.translation = [40, 0]
        head.width = 184
        head.height = m.rowH - 6
        if isSel and focused then
            head.color = m.t.surfaceHi
        else
            head.color = m.t.panel
        end if
        stripe = g.createChild("Rectangle")
        stripe.translation = [40, 0]
        stripe.width = 6
        stripe.height = m.rowH - 6
        stripe.color = AnyToStr(ch.color)
        num = g.createChild("Label")
        num.translation = [56, 0]
        num.height = m.rowH - 6
        num.vertAlign = "center"
        num.text = Pad2(Int(AnyToNum(ch.number)))
        num.color = m.t.text
        SetFont(num, 22, true)
        nm = g.createChild("Label")
        nm.translation = [96, 0]
        nm.width = 124
        nm.height = m.rowH - 6
        nm.vertAlign = "center"
        nm.wrap = true
        nm.maxLines = 2
        nm.text = AnyToStr(ch.name)
        nm.color = m.t.text                                 ' as bright as the channel number
        SetFont(nm, 14, true)
        if AnyToStr(ch.logo) <> "" then
            nm.visible = false
            lg = g.createChild("Poster")
            ' the CDN sends the logo already fitted (and centred) in a 120 x 38 box, so it is shown 1:1 and never
            ' stretched: a real Roku fills the Poster's width and height whatever loadDisplayMode says
            lg.uri = AnyToStr(ch.logoRow)
            if lg.uri = "" then lg.uri = AnyToStr(ch.logo)
            lg.translation = [96, Int((m.rowH - 6 - 38) / 2)]
            lg.width = 120
            lg.height = 38
        end if
        if ch.programs = invalid or ch.programs.Count() = 0 then
            pend = g.createChild("Label")
            pend.translation = [m.colX + 12, 0]
            pend.height = m.rowH - 6
            pend.vertAlign = "center"
            pend.text = "Building line-up from the Internet Archive…"
            if ch.youtube = true then pend.text = "Fetching trailers…"
            if ch.status <> invalid and AnyToStr(ch.status.error) <> "" then
                pend.text = "Recording unavailable on the Internet Archive"
                if ch.youtube = true then pend.text = AnyToStr(ch.status.error)
            end if
            pend.color = m.t.dim
            SetFont(pend, 15)
        else
            for each p in ch.programs
                x0 = xFor(p.start)
                x1 = xFor(p.end)
                if x0 < m.colX then x0 = m.colX
                if x1 > m.colX + m.colW then x1 = m.colX + m.colW
                if x1 - x0 > 4 then
                    isNow = (EpochOf(p.start) <= now and now < EpochOf(p.end))
                    cell = g.createChild("Rectangle")
                    cell.translation = [x0 + 2, 0]
                    cell.width = x1 - x0 - 4
                    cell.height = m.rowH - 6
                    lab = g.createChild("Label")
                    lab.translation = [x0 + 12, 0]
                    lab.width = x1 - x0 - 22
                    lab.height = m.rowH - 6
                    lab.vertAlign = "center"
                    lab.text = AnyToStr(p.title)
                    if p.pick <> invalid then
                        ' the recommendation agent's pick for this channel: diamond image (the Roku font has
                        ' no glyph for "✦") plus a gold line along the top of the cell
                        sp = g.createChild("Poster")
                        sp.uri = "pkg:/images/spark.png"
                        sp.width = 12
                        sp.height = 12
                        sp.translation = [x0 + 10, Int((m.rowH - 6) / 2) - 6]
                        sp.blendColor = m.t.ochre
                        lab.translation = [x0 + 28, 0]
                        lab.width = x1 - x0 - 38
                        mark = g.createChild("Rectangle")
                        mark.translation = [x0 + 2, 0]
                        mark.width = x1 - x0 - 4
                        mark.height = 3
                        mark.color = m.t.ochre
                    end if
                    SetFont(lab, 15, isNow)
                    if isSel and isNow and focused then
                        cell.color = m.top.accent
                        lab.color = m.t.dark
                    else if isSel then
                        cell.color = m.t.surfaceHi
                        lab.color = m.t.text
                    else if isNow then
                        cell.color = m.t.surface
                        lab.color = m.t.text
                    else
                        cell.color = "0x2A2620FF"
                        lab.color = m.t.muted
                    end if
                end if
            end for
        end if
    end for
    nx = xFor(now)
    m.nowLine.visible = (nx >= m.colX and nx <= m.colX + m.colW)
    m.nowLine.translation = [nx, 286 + m.dy]
    m.nowLine.height = (last - m.first + 1) * m.rowH + 4
    renderInfo(now)
end sub

sub renderInfo(now as Dynamic)
    if m.channels.Count() = 0 then return
    ch = m.channels[m.sel]
    m.top.findNode("infoAccent").color = AnyToStr(ch.color)
    m.top.findNode("chNum").text = Pad2(Int(AnyToNum(ch.number)))
    hasLogo = (AnyToStr(ch.logo) <> "")
    isLive = (ch.live = true)
    m.top.findNode("chNum").visible = not hasLogo
    lgo = m.top.findNode("chLogo")
    lgo.visible = hasLogo
    if hasLogo then
        lgo.uri = AnyToStr(ch.logoBig)              ' pre-fitted 96 x 60 box (see the guide rows)
        if lgo.uri = "" then lgo.uri = AnyToStr(ch.logo)
    end if
    m.top.findNode("liveBadge").visible = isLive
    m.top.findNode("liveText").visible = isLive
    if isLive then
        m.top.findNode("chName").translation = [194, 12]
        m.top.findNode("chName").maxWidth = 426
    else
        m.top.findNode("chName").translation = [130, 12]
        m.top.findNode("chName").maxWidth = 490
    end if
    nmText = UCase(AnyToStr(ch.name))
    if isLive then nmText = Pad2(Int(AnyToNum(ch.number))) + "   ·   " + nmText
    if ch.blocked = true and AnyToStr(ch.section) <> "ard" then
        nmText = nmText + "   ·   OFF AIR RIGHT NOW"
    else if ch.blocked = true then
        nmText = nmText + "   ·   GERMANY ONLY RIGHT NOW"
    else if AnyToStr(ch.geo) = "partly" then
        nmText = nmText + "   ·   SOME SHOWS GERMANY ONLY"
    end if
    if AnyToStr(ch.region) <> "" then nmText = nmText + "   ·   " + UCase(AnyToStr(ch.region))
    if AnyToStr(ch.tagline) <> "" and AnyToStr(ch.region) = "" then nmText = nmText + "   ·   " + UCase(AnyToStr(ch.tagline))
    hint = m.top.findNode("okHint")
    if m.opening <> invalid and m.opening = ch.id then
        ' leave the hand-off message up
    else if ch.youtube = true then
        hint.text = "OK  OPEN TRAILER IN YOUTUBE"
    else if ch.blocked = true and AnyToStr(ch.section) <> "ard" then
        hint.text = "OFF AIR RIGHT NOW"
    else if ch.blocked = true then
        hint.text = "GERMANY ONLY RIGHT NOW"
    else
        hint.text = "OK  WATCH LIVE"
    end if
    SetTicker(m.top.findNode("chName"), nmText)
    cur = invalid
    nxt = invalid
    if ch.programs <> invalid then
        for each p in ch.programs
            if cur = invalid and EpochOf(p.start) <= now and now < EpochOf(p.end) then
                cur = p
            else if cur <> invalid and nxt = invalid then
                nxt = p
            end if
        end for
    end if
    if cur = invalid then
        m.top.findNode("nowTitle").text = "Line-up loading…"
        m.top.findNode("nowTime").text = ""
        m.top.findNode("pb").width = 1
        m.top.findNode("nextTitle").text = ""
        return
    end if
    SetTicker(m.top.findNode("nowTitle"), AnyToStr(cur.title))
    m.top.findNode("nowTime").text = "NOW   " + hhmm(cur.start) + " – " + hhmm(cur.end)
    frac = (now - EpochOf(cur.start)) / ((EpochOf(cur.end) - EpochOf(cur.start)) * 1.0)
    if frac < 0 then frac = 0
    if frac > 1 then frac = 1
    m.top.findNode("pb").width = Int(300 * frac) + 1
    pick = invalid
    for each p in ch.programs
        if pick = invalid and p.pick <> invalid and EpochOf(p.end) > now then pick = p
    end for
    nt = m.top.findNode("nextTitle")
    m.top.findNode("nextSpark").visible = (pick <> invalid)
    if pick <> invalid then
        when = "ON NOW"
        if EpochOf(pick.start) > now then when = hhmm(pick.start)
        nt.color = m.t.ochre
        nt.text = "     PICK  " + when + "  ·  " + AnyToStr(pick.title) + Chr(10) + AnyToStr(pick.pick)   ' room for the diamond
    else if nxt <> invalid then
        nt.color = m.t.muted
        nt.text = "NEXT  " + hhmm(nxt.start) + Chr(10) + AnyToStr(nxt.title)
    else
        nt.text = ""
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if m.onTabs and m.sections.Count() > 0 then
        if key = "left" then
            switchSection(-1)
        else if key = "right" then
            switchSection(1)
        else if key = "down" or key = "OK" then
            m.onTabs = false
            renderTabs()
            render()
        else if key = "up" then
            ' stay on the tabs
        else
            return false
        end if
        return true
    end if
    if key = "up" then
        if m.sel > 0 then
            m.sel = m.sel - 1
        else if m.sections.Count() > 0 then
            m.onTabs = true                  ' up from the top channel: the section tabs
            renderTabs()
        end if
        render()
        return true
    else if key = "down" then
        if m.sel < m.channels.Count() - 1 then m.sel = m.sel + 1
        render()
        return true
    else if key = "OK" or key = "play" then
        if m.channels.Count() > 0 then
            ch = m.channels[m.sel]
            if ch.youtube = true then
                openTrailer(ch)
                return true
            end if
            ' channels that open in YouTube are skipped by channel up / down in the player
            ids = []
            idx = 0
            for each c in m.channels
                if c.youtube <> true then
                    if c.id = ch.id then idx = ids.Count()
                    ids.Push(c.id)
                end if
            end for
            m.top.selected = { id: ch.id, type: "fast", title: ch.name, channels: ids, index: idx,
                               api: m.top.api, section: m.top.section }
        end if
        return true
    end if
    return false
end function

' ---- Trailer+: a current trailer opens in the YouTube app (the CDN sends ECP "launch 837" to this Roku).
' NEXUS never plays these itself. Opening one counts its genres for the viewer's For You channel.
sub openTrailer(ch as Object)
    now = serverNow()
    cur = invalid
    if ch.programs <> invalid then
        for each p in ch.programs
            if cur = invalid and EpochOf(p.start) <= now and now < EpochOf(p.end) then cur = p
        end for
    end if
    hint = m.top.findNode("okHint")
    if cur = invalid then
        hint.text = "NO TRAILER ON RIGHT NOW"
        return
    end if
    ip = ""
    ips = CreateObject("roDeviceInfo").GetIPAddrs()
    if ips <> invalid then
        for each k in ips
            if ip = "" then ip = AnyToStr(ips[k])
        end for
    end if
    m.opening = ch.id
    hint.text = "OPENING IN YOUTUBE…"
    m.openTask = ApiPost("/api/trailers/open", { viewer: AnyToStr(m.global.viewerId), channel: AnyToStr(ch.id),
                                                 schedId: AnyToStr(ch.schedId), start: EpochOf(cur.start), ip: ip })
    m.openTask.observeField("response", "onTrailerOpened")
end sub

sub onTrailerOpened(ev as Object)
    r = ev.getData()
    hint = m.top.findNode("okHint")
    if r = invalid or r.error <> invalid then
        why = "YOUTUBE DIDN'T OPEN"
        if r <> invalid and r.error <> invalid then why = UCase(AnyToStr(r.error))
        hint.text = why
    else
        hint.text = "OPENED IN YOUTUBE"
    end if
    m.reopen = CreateObject("roSGNode", "Timer")
    m.reopen.duration = 4
    m.reopen.observeField("fire", "clearOpening")
    m.reopen.control = "start"
end sub

sub clearOpening()
    m.opening = invalid
    render()
end sub


' ScrollingLabel restarts its scroll whenever text is set, so only set it when it changes (the panel redraws every 30 s)
sub SetTicker(lbl as Object, txt as String)
    if lbl.text <> txt then lbl.text = txt
end sub

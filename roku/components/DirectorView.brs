' Discover > Director / Actor. Modes: grid (filmography) | services (Where to watch list) | launch (hand-off to another channel)
sub init()
    m.t = Theme()
    m.grid = m.top.findNode("grid")
    m.state = m.top.findNode("state")
    m.svcHolder = m.top.findNode("services")
    m.launch = m.top.findNode("launch")
    m.poll = m.top.findNode("poll")
    m.tick = m.top.findNode("tick")
    SetFont(m.top.findNode("name"), 24, true)
    SetFont(m.top.findNode("meta"), 13, true)
    SetFont(m.state, 18)
    SetFont(m.top.findNode("dTitle"), 19, true)
    SetFont(m.top.findNode("dMeta"), 12, true)
    SetFont(m.top.findNode("dSynopsis"), 13)
    SetFont(m.top.findNode("dBadgeText"), 10, true)
    SetFont(m.top.findNode("watchHead"), 12, true)
    SetFont(m.top.findNode("svcHint"), 11, true)
    SetFont(m.top.findNode("lKicker"), 13, true)
    SetFont(m.top.findNode("lTitle"), 30, true)
    SetFont(m.top.findNode("lSub"), 18, true)
    SetFont(m.top.findNode("lLink"), 13)
    SetFont(m.top.findNode("lHint"), 13, true)
    m.items = []
    m.allItems = []
    m.rows = []
    m.rowNodes = []
    m.visRows = 4
    m.svcIndex = 0
    m.svcOffset = 0
    m.cur = invalid
    m.mode = "grid"
    m.clock = CreateObject("roTimespan")
    m.enteredAt = -10000
    m.installOffer = false
    m.handDone = true
    m.grid.observeField("itemFocused", "onItemFocused")
    m.grid.observeField("itemSelected", "onItemSelected")
    m.poll.observeField("fire", "fetch")
    m.tick.observeField("fire", "onTick")
    m.top.observeField("focusedChild", "renderRows")
    buildRowNodes()
end sub

sub focusIn(params as Dynamic)
    if m.mode = "launch" then
        focusSelf()
    else if m.mode = "services" and m.rows.Count() > 0 then
        focusSelf()
    else if m.items.Count() > 0 then
        m.mode = "grid"
        m.grid.setFocus(true)
    else
        focusSelf()
    end if
    renderRows()
end sub

' ---------- data
sub onDirector()
    m.items = []
    m.allItems = []
    m.grid.content = CreateObject("roSGNode", "ContentNode")
    m.cur = invalid
    m.mode = "grid"
    closeLaunch()
    showDetail(invalid)
    m.top.findNode("name").text = UCase(m.top.director)
    m.top.findNode("meta").text = ""
    m.state.text = "Loading filmography…"
    m.state.visible = true
    m.top.count = "LOADING"
    if m.top.director <> "" then fetch()
end sub

sub fetch()
    api = "/api/directors/filmography"
    if m.top.role = "actor" then api = "/api/actors/filmography"
    m.task = ApiGet(api, "onFilmography", { name: m.top.director })
end sub

sub onFilmography(ev as Object)
    r = ev.getData()
    if r = invalid or (r.error <> invalid and r.items = invalid) then
        m.state.text = "Can't reach the NEXUS CDN."
        return
    end if
    if AnyToStr(r.name) <> m.top.director then return          ' a newer person was picked
    if AnyToStr(r.label) <> "" then m.top.findNode("name").text = UCase(AnyToStr(r.label))   ' Wikidata spelling
    if r.loading = true then
        note = AnyToStr(r.note)
        if note = "" then note = "(first time only, can take a minute)"
        m.state.text = "Fetching " + m.top.director + "'s filmography from Wikidata…" + Chr(10) + note
        m.poll.control = "start"
        return
    end if
    if r.items.Count() = 0 then
        msg = "No filmography found for " + m.top.director + "."
        if r.error <> invalid then msg = AnyToStr(r.error)
        m.state.text = msg
        m.top.count = "0 TITLES"
        return
    end if
    m.allItems = r.items
    streaming = 0
    for each it in m.allItems
        if it.services <> invalid and it.services.Count() > 0 then streaming = streaming + 1
    end for
    meta = ""
    if m.top.role = "actor" then meta = "ACTOR   ·   "
    meta = meta + AnyToStr(r.count) + " TITLES   ·   " + AnyToStr(r.span) + "   ·   " + streaming.ToStr() + " ON STREAMING"
    if AnyToNum(r.inNexus) > 0 then meta = meta + "   ·   " + AnyToStr(r.inNexus) + " IN NEXUS"
    m.top.findNode("meta").text = meta
    showDecade()
end sub

sub onDecade()
    if m.allItems <> invalid and m.allItems.Count() > 0 then showDecade()
end sub

' the filmography, narrowed to Discover's decade (newest first, the CDN's order)
sub showDecade()
    d = m.top.decade
    m.items = []
    for each it in m.allItems
        y = Int(AnyToNum(it.year))
        if d = 0 or (y >= d and y < d + 10) then m.items.Push(it)
    end for
    c = CreateObject("roSGNode", "ContentNode")
    for each it in m.items
        n = c.createChild("ContentNode")
        n.addFields({ raw: it })
        n.title = AnyToStr(it.title)
    end for
    m.grid.content = c
    if d = 0 then
        m.top.count = m.allItems.Count().ToStr() + " TITLES"
    else
        m.top.count = m.items.Count().ToStr() + " OF " + m.allItems.Count().ToStr() + " TITLES  ·  " + d.ToStr() + "s"
    end if
    if m.items.Count() = 0 then
        m.state.text = "No titles from the " + d.ToStr() + "s."
        m.state.visible = true
        showDetail(invalid)
        return
    end if
    m.state.visible = false
    m.grid.jumpToItem = 0
    showDetail(m.items[0])
    if m.top.isInFocusChain() and m.mode = "grid" then m.grid.setFocus(true)
end sub

' ---------- detail panel
sub onItemFocused()
    i = m.grid.itemFocused
    if i >= 0 and i < m.items.Count() then showDetail(m.items[i])
end sub

sub showDetail(it as Dynamic)
    m.cur = it
    d = m.top.findNode("detail")
    d.visible = (it <> invalid)
    if it = invalid then
        m.rows = []
        renderRows()
        return
    end if
    m.top.findNode("dPoster").uri = AnyToStr(it.poster)
    meta = AnyToStr(it.year)
    if meta = "0" then meta = "Year unknown"
    meta = meta + "  ·  " + UCase(AnyToStr(it.kind))
    if AnyToNum(it.episodes) > 0 then meta = meta + "  ·  " + AnyToStr(it.episodes) + " EP" + Plural(Int(AnyToNum(it.episodes)))
    syn = AnyToStr(it.synopsis)
    if syn = "" then syn = "No synopsis available."
    layoutText(AnyToStr(it.title), meta, syn)
    inNexus = AnyToStr(it.nexusId) <> ""
    m.top.findNode("dBadge").visible = inNexus
    m.top.findNode("dBadgeText").visible = inNexus

    m.rows = []
    if inNexus then m.rows.Push({ kind: "nexus", name: "NEXUS", action: "PLAY", color: m.t.ochre, sub: "In your catalogue" })
    if it.services <> invalid then
        for each s in it.services
            m.rows.Push({ kind: "service", name: s.name, action: "OPEN", color: s.color, sub: "", svc: s })
        end for
    end if
    m.rows.Push({ kind: "search", name: "Roku Search", action: "FIND", color: "0x6C3C97FF", sub: "All channels" })
    m.svcIndex = 0
    m.svcOffset = 0
    n = m.rows.Count() - 1
    if inNexus then n = n - 1
    if n = 0 then
        m.top.findNode("watchHead").text = "WHERE TO WATCH  ·  NO STREAMING LISTING"
    else
        m.top.findNode("watchHead").text = "WHERE TO WATCH  ·  " + n.ToStr() + " SERVICE" + Plural(n)
    end if
    renderRows()
end sub

'' Stack title -> year/type -> synopsis in the column next to the cover (title may take 1 or 2 lines)
sub layoutText(title as String, meta as String, syn as String)
    t = m.top.findNode("dTitle")
    mt = m.top.findNode("dMeta")
    sy = m.top.findNode("dSynopsis")
    t.text = title
    mt.text = meta
    sy.text = syn
    h = 0
    r = t.boundingRect()
    if r <> invalid and r.height <> invalid then h = r.height
    if h < 18 or h > 60 then h = 24
    y = h + 2
    mt.translation = [118, y]
    y = y + 22
    sy.translation = [118, y]
    sy.height = 226 - y
    sy.maxLines = Int((226 - y) / 17)
end sub

function Plural(n as Integer) as String
    if n = 1 then return ""
    return "S"
end function

' m.visRows reusable row widgets; the list scrolls through m.rows
sub buildRowNodes()
    m.rowNodes = []
    for i = 0 to m.visRows - 1
        g = m.svcHolder.createChild("Group")
        g.translation = [0, i * 46]
        bg = g.createChild("Rectangle")
        bg.width = 296
        bg.height = 40
        edge = g.createChild("Rectangle")
        edge.width = 4
        edge.height = 40
        tile = g.createChild("Rectangle")
        tile.translation = [12, 6]
        tile.width = 28
        tile.height = 28
        ini = g.createChild("Label")
        ini.translation = [12, 6]
        ini.width = 28
        ini.height = 28
        ini.horizAlign = "center"
        ini.vertAlign = "center"
        ini.color = "0xFFFFFFFF"
        SetFont(ini, 15, true)
        nm = g.createChild("Label")
        nm.translation = [52, 2]
        nm.width = 160
        SetFont(nm, 17, true)
        sb = g.createChild("Label")
        sb.translation = [52, 22]
        sb.width = 160
        SetFont(sb, 11, true)
        act = g.createChild("Label")
        act.translation = [210, 0]
        act.width = 74
        act.height = 40
        act.horizAlign = "right"
        act.vertAlign = "center"
        SetFont(act, 12, true)
        m.rowNodes.Push({ g: g, bg: bg, edge: edge, tile: tile, ini: ini, nm: nm, sb: sb, act: act })
    end for
end sub

sub renderRows()
    if m.rowNodes = invalid then return
    active = (m.mode = "services") and m.top.isInFocusChain()
    for i = 0 to m.visRows - 1
        w = m.rowNodes[i]
        k = m.svcOffset + i
        if k >= m.rows.Count() then
            w.g.visible = false
        else
            r = m.rows[k]
            w.g.visible = true
            w.tile.color = r.color
            w.ini.text = Left(r.name, 1)
            if r.kind = "nexus" then w.ini.color = m.t.dark else w.ini.color = "0xFFFFFFFF"
            w.nm.text = r.name
            w.sb.text = UCase(r.sub)
            isOn = active and (k = m.svcIndex)
            if isOn then
                w.bg.color = m.t.surfaceHi
                w.edge.color = m.t.ochre
                w.nm.color = m.t.text
                w.act.color = m.t.ochre
                w.act.text = r.action + "  ›"
            else
                w.bg.color = m.t.surface
                w.edge.color = m.t.surface
                w.nm.color = "0xD5CBB9FF"
                w.act.color = m.t.dim
                w.act.text = r.action
            end if
            if r.sub = "" then
                w.nm.translation = [52, 10]
            else
                w.nm.translation = [52, 2]
            end if
            w.sb.color = m.t.dim
        end if
    end for
    hint = ""
    if m.rows.Count() > m.visRows then hint = (m.rows.Count() - m.visRows).ToStr() + " MORE BELOW   ·   "
    if active then
        hint = hint + "OK OPENS   ·   LEFT BACK TO TITLES"
    else
        hint = hint + "OK OR RIGHT TO CHOOSE A SERVICE"
    end if
    m.top.findNode("svcHint").text = hint
    if active then
        m.top.findNode("panelEdge").color = m.t.ochre
    else
        m.top.findNode("panelEdge").color = m.t.blue
    end if
end sub

' Take focus onto this node itself (the grid must let go explicitly or it keeps receiving keys)
sub focusSelf()
    m.grid.setFocus(false)
    m.top.setFocus(true)
end sub

sub blur(params as Dynamic)
    m.grid.setFocus(false)
end sub

sub enterServices()
    if m.cur = invalid or m.rows.Count() = 0 then return
    m.mode = "services"
    m.enteredAt = m.clock.TotalMilliseconds()     ' the OK that got us here may bubble up next
    focusSelf()
    renderRows()
end sub

sub leaveServices()
    m.mode = "grid"
    m.grid.setFocus(true)
    renderRows()
end sub

sub onItemSelected()
    enterServices()
end sub

' ---------- hand-off to another Roku channel (the CDN sends ECP launch / search / install, see cdn/handoff.py)
sub activate(r as Object)
    it = m.cur
    if r.kind = "nexus" then
        m.top.selected = { id: it.nexusId, type: AnyToStr(it.nexusType), title: it.title }
        return
    end if
    m.handRow = r
    m.webUrl = ""
    if r.kind = "service" then
        s = r.svc
        m.handName = AnyToStr(s.name)
        m.webUrl = AnyToStr(s.url)
        m.top.findNode("lKicker").text = "HAND-OFF  ·  " + UCase(m.handName)
        sub1 = "Opening in " + m.handName + "…"
    else
        m.handName = "Roku Search"
        m.top.findNode("lKicker").text = "HAND-OFF  ·  ROKU SEARCH"
        sub1 = "Searching every Roku channel…"
    end if
    m.top.findNode("lBand").color = r.color
    m.top.findNode("lPoster").uri = AnyToStr(it.poster)
    m.top.findNode("lTitle").text = AnyToStr(it.title)
    m.top.findNode("lHint").text = "BACK  RETURNS TO THE FILMOGRAPHY"
    m.launch.visible = true
    m.mode = "launch"
    m.enteredAt = m.clock.TotalMilliseconds()
    focusSelf()
    if r.kind = "service" then sendHandoff("open") else sendHandoff("search")
    m.top.findNode("lSub").text = sub1
end sub

sub sendHandoff(action as String)
    it = m.cur
    m.handAction = action
    m.installOffer = false
    body = { action: action, title: AnyToStr(it.title), year: AnyToNum(it.year), kind: AnyToStr(it.kind), ip: DeviceIp() }
    if m.handRow.kind = "service" then
        body["service"] = AnyToStr(m.handRow.svc.id)
        body["contentId"] = AnyToStr(m.handRow.svc.contentId)      ' quoted key keeps its case in the JSON
    end if
    m.top.findNode("lLink").text = "Asking the Roku to switch channels…"
    m.top.findNode("lBar").width = 0
    m.progress = 0
    m.handDone = false
    m.tick.control = "start"
    m.handTask = ApiPost("/api/handoff", body)
    m.handTask.observeField("response", "onHandoff")
end sub

function DeviceIp() as String
    ips = CreateObject("roDeviceInfo").GetIPAddrs()
    if ips <> invalid then
        for each k in ips
            return AnyToStr(ips[k])
        end for
    end if
    return ""
end function

sub onHandoff(ev as Object)
    r = ev.getData()
    if m.mode <> "launch" then return
    m.handDone = true
    m.tick.control = "stop"
    sb = m.top.findNode("lSub")
    lk = m.top.findNode("lLink")
    hint = m.top.findNode("lHint")
    if r = invalid then
        r = { ok: false, error: "No answer from the NEXUS CDN" }
    end if
    if r.ok = true then
        m.top.findNode("lBar").width = 540
        sb.text = AnyToStr(r.message)
        if r.method = "deeplink" then
            lk.text = "Deep link sent: " + m.handName + " opens on this title. NEXUS closes while you watch; reopen it from Home."
        else if r.method = "search-launch" then
            lk.text = "Roku Search is finding the title in " + m.handName + " and will open it there."
        else if r.method = "install" then
            lk.text = "Add the channel, then choose " + m.handName + " again to open the title."
        else
            lk.text = "Roku Search lists every channel this title streams on."
        end if
        return
    end if
    m.top.findNode("lBar").width = 0
    sb.text = AnyToStr(r.error)
    if r.notInstalled = true then
        m.installOffer = true
        lk.text = "Press OK to open " + AnyToStr(r.channelName) + " in the Roku Channel Store."
        hint.text = "OK  CHANNEL STORE     ·     BACK  CANCEL"
    else if r.simulator = true then
        lk.text = "On your Roku this opens " + m.handName + " on this title."
        if m.webUrl <> "" then lk.text = lk.text + Chr(10) + "Web: " + m.webUrl
    else if m.webUrl <> "" then
        lk.text = "Watch on the web: " + m.webUrl
    else
        lk.text = "Search for it on the Roku home screen."
    end if
end sub

sub onTick()
    m.progress = m.progress + 0.02
    if m.progress > 0.9 then m.progress = 0.9            ' the CDN's answer fills the bar
    m.top.findNode("lBar").width = Int(540 * m.progress)
end sub

sub closeLaunch()
    m.tick.control = "stop"
    m.launch.visible = false
    m.installOffer = false
    if m.mode = "launch" then
        m.mode = "services"
        focusSelf()
        renderRows()
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.mode = "launch" then
        if key = "OK" and m.installOffer = true then
            m.top.findNode("lSub").text = "Opening the Channel Store…"
            m.top.findNode("lHint").text = "BACK  RETURNS TO THE FILMOGRAPHY"
            sendHandoff("install")
        else if key = "back" or key = "left" or (key = "OK" and m.handDone = true and m.clock.TotalMilliseconds() - m.enteredAt > 350) then
            closeLaunch()
        end if
        return true
    end if
    if m.mode = "services" then
        if key = "up" then
            if m.svcIndex > 0 then m.svcIndex = m.svcIndex - 1
            if m.svcIndex < m.svcOffset then m.svcOffset = m.svcIndex
        else if key = "down" then
            if m.svcIndex < m.rows.Count() - 1 then m.svcIndex = m.svcIndex + 1
            if m.svcIndex > m.svcOffset + m.visRows - 1 then m.svcOffset = m.svcIndex - m.visRows + 1
        else if key = "left" or key = "back" then
            leaveServices()
            return true
        else if key = "OK" or key = "play" then
            if m.clock.TotalMilliseconds() - m.enteredAt > 350 then activate(m.rows[m.svcIndex])
            return true
        else if key = "right" then
            return true
        else
            return false
        end if
        renderRows()
        return true
    end if
    ' grid: keys the MarkupGrid did not use
    if key = "right" then
        enterServices()
        return true
    end if
    return false        ' up from the top row / left from the first column -> DiscoverView
end function

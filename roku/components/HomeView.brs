sub init()
    m.rows = m.top.findNode("rows")
    m.status = m.top.findNode("status")
    m.heroBg = m.top.findNode("heroBg")
    m.heroTitle = m.top.findNode("heroTitle")
    m.heroMeta = m.top.findNode("heroMeta")
    m.heroGenres = m.top.findNode("heroGenres")
    m.heroDesc = m.top.findNode("heroDesc")
    m.kicker = m.top.findNode("kicker")
    SetFont(m.heroTitle, 42, true)
    SetFont(m.heroMeta, 17, true)
    SetFont(m.heroGenres, 16)
    SetFont(m.heroDesc, 17)
    SetFont(m.kicker, 13, true)
    SetFont(m.status, 18)
    m.rows.rowLabelFont = "font:MediumBoldSystemFont"
    m.rows.rowLabelFont.size = 19
    m.rows.observeField("rowItemFocused", "onItemFocused")
    m.rows.observeField("rowItemSelected", "onItemSelected")
    m.data = invalid
    m.wantFocus = false
    m.loading = false
    m.recsSig = ""
    ' pick up recommendations an MCP agent publishes while Home is open
    m.recsTimer = m.top.findNode("recsTimer")
    m.recsTimer.observeField("fire", "onRecsTimer")
    m.recsTimer.control = "start"
end sub

function homeQuery() as Object
    return { viewer: m.global.viewerId, name: m.global.viewerName }
end function

' changes worth a quiet rebuild: agent rows (recommended, announcement), My List, parental limit
function recsSignature(r as Object) as String
    if r = invalid or r.rows = invalid then return ""
    sig = AnyToStr(r.limit)
    for each row in r.rows
        if row.agent = true then sig = sig + "|" + AnyToStr(row.id) + AnyToStr(row.published) + ":" + AnyToStr(row.items.Count())
        if row.id = "mylist" then
            for each it in row.items
                sig = sig + "," + AnyToStr(it.id)
            end for
        end if
    end for
    return sig
end function

sub onRecsTimer()
    if m.data = invalid or m.loading or m.bgTask <> invalid then return
    m.bgTask = ApiGet("/api/home", "onHomeQuiet", homeQuery())
end sub

' Background refresh: only rebuild when the agent's row changed, keeping the viewer's focus.
sub onHomeQuiet(ev as Object)
    m.bgTask = invalid
    r = ev.getData()
    if r = invalid or r.error <> invalid or r.rows = invalid then return
    sig = recsSignature(r)
    if sig = m.recsSig then return
    m.recsSig = sig
    m.data = r
    buildRows(true)
end sub

sub onShow(params as Dynamic)
    if m.data = invalid then
        load()
    else if params <> invalid and params.refresh = true then
        buildRows(true)
        onRecsTimer()          ' new watch history may have produced new picks
    end if
end sub

sub focusIn(params as Dynamic)
    m.wantFocus = true
    if m.rows.content <> invalid and m.rows.content.getChildCount() > 0 then
        m.rows.setFocus(true)
    else
        m.top.setFocus(true)
    end if
end sub

sub load()
    if m.loading then return
    m.loading = true
    m.status.visible = true
    m.status.text = "Connecting to NEXUS CDN at " + m.global.cdn + " …"
    m.task = ApiGet("/api/home", "onHome", homeQuery())
end sub

sub onHome(ev as Object)
    m.loading = false
    r = ev.getData()
    if r = invalid or r.error <> invalid then
        msg = "unknown error"
        if r <> invalid then msg = AnyToStr(r.error)
        m.status.text = "Can't reach the NEXUS CDN at " + m.global.cdn + "  (" + msg + ")." + Chr(10) + "Start it on your Mac with:  python3 cdn/server.py  — then press OK on Home to retry."
        return
    end if
    m.data = r
    m.recsSig = recsSignature(r)
    m.status.visible = false
    buildRows(false)
    kicker = "FEATURED"
    if r.heroKicker <> invalid then kicker = r.heroKicker
    if r.hero <> invalid then showHero(r.hero, kicker)
end sub

sub buildRows(keepFocus as Boolean)
    if m.data = invalid then return
    focusPos = m.rows.rowItemFocused
    root = CreateObject("roSGNode", "ContentNode")
    cw = []
    known = {}
    if m.data.ids <> invalid then
        for each id in m.data.ids
            known[id] = true
        end for
    end if
    for each p in ProgressList()
        pid = AnyToStr(p.item.id)
        if m.data.ids = invalid or known.DoesExist(pid) then
            cw.Push(p)
        else
            ProgressRemove(pid)          ' title was removed from the CDN
        end if
    end for
    if cw.Count() > 0 then
        row = root.CreateChild("ContentNode")
        row.title = "Continue Watching"
        for each p in cw
            n = MakeItemNode(row, p.item)
            d = AnyToNum(p.duration)
            if d > 0 then n.progress = AnyToNum(p.position) / d
        end for
    end if
    for each r in m.data.rows
        row = root.CreateChild("ContentNode")
        row.title = r.title
        row.id = AnyToStr(r.id)
        for each it in r.items
            n = MakeItemNode(row, it)
            if r.agent = true then n.badge = "AI"
        end for
    end for
    m.rows.content = root
    if keepFocus and focusPos <> invalid and focusPos.Count() = 2 and focusPos[0] < root.getChildCount() then
        if focusPos[1] < root.getChild(focusPos[0]).getChildCount() then m.rows.jumpToRowItem = focusPos
    end if
    if m.wantFocus and m.top.isInFocusChain() then m.rows.setFocus(true)
end sub

sub showHero(it as Object, kicker as String)
    if it = invalid then return
    m.kicker.text = kicker
    m.heroTitle.text = AnyToStr(it.title)
    m.heroMeta.text = MetaLine(it)
    reason = AnyToStr(it.reason)
    if reason <> "" then
        m.heroGenres.color = "0xC8A45CFF"
        m.heroGenres.text = "✦  " + reason
    else
        m.heroGenres.color = "0xA39883FF"
        m.heroGenres.text = UCase(JoinArr(it.genres, "  ·  "))
    end if
    m.heroDesc.text = AnyToStr(it.description)
    bd = AnyToStr(it.backdrop)
    if bd <> "" and m.heroBg.uri <> bd then m.heroBg.uri = bd
end sub

sub onItemFocused()
    n = focusedNode(m.rows.rowItemFocused)
    if n <> invalid then
        row = m.rows.content.getChild(m.rows.rowItemFocused[0])
        kicker = UCase(row.title)
        if AnyToStr(n.raw.reason) <> "" then
            kicker = "PICKED FOR YOU"
            if row.id = "announcement" then kicker = "JUST ADDED"
        end if
        showHero(n.raw, kicker)
    end if
end sub

sub onItemSelected()
    n = focusedNode(m.rows.rowItemSelected)
    if n <> invalid then m.top.selected = n.raw
end sub

function focusedNode(atPos as Dynamic) as Dynamic
    if atPos = invalid or atPos.Count() < 2 or m.rows.content = invalid then return invalid
    row = m.rows.content.getChild(atPos[0])
    if row = invalid then return invalid
    return row.getChild(atPos[1])
end function

function onKeyEvent(key as String, press as Boolean) as Boolean
    if press and key = "OK" and m.data = invalid then
        load()
        return true
    end if
    return false
end function

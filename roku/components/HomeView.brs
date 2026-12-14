sub init()
    m.rows = m.top.findNode("rows")
    m.perRow = 6                 ' titles per line: (984 + 22) / (140 + 22)
    m.status = m.top.findNode("status")
    m.heroBg = m.top.findNode("heroBg")
    m.heroTitle = m.top.findNode("heroTitle")
    m.heroMeta = m.top.findNode("heroMeta")
    m.heroGenres = m.top.findNode("heroGenres")
    m.heroSpark = m.top.findNode("heroSpark")
    m.heroDesc = m.top.findNode("heroDesc")
    m.kicker = m.top.findNode("kicker")
    KidsBackdrop(m.top, "home", m.heroBg, 0.72)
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
        if row.id = "premium" then            ' a purchase turns the price badge into OWNED
            for each it in row.items
                if it.premium <> invalid and it.premium.owned = true then sig = sig + ",$" + AnyToStr(it.id)
            end for
        end if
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
    ' the hero shows the title the viewer starts on (the first tile), so the card and the selection match
    if not heroForPos([0, 0]) then
        kicker = "FEATURED"
        if r.heroKicker <> invalid then kicker = r.heroKicker
        if r.hero <> invalid then showHero(r.hero, kicker)
    end if
end sub

sub addRow(root as Object, r as Object)
    st = { root: root, title: AnyToStr(r.title), id: AnyToStr(r.id), cur: invalid, parts: 0 }
    for each it in r.items
        row = rowFor(st)
        n = MakeItemNode(row, it)
        if r.agent = true then n.badge = "AI"
        if it.premium <> invalid then
            if it.premium.owned = true then n.badge = "OWNED" else n.badge = AnyToStr(it.premium.price)
        end if
    end for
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
    ' the device keeps a copy of each title from when it was watched; refresh it from the current
    ' catalogue so changed artwork / details show up (the watch progress stays as saved)
    fresh = {}
    for each r in m.data.rows
        for each it in r.items
            if it.id <> invalid then fresh[AnyToStr(it.id)] = it
        end for
    end for
    if m.data.hero <> invalid and m.data.hero.id <> invalid then fresh[AnyToStr(m.data.hero.id)] = m.data.hero
    ' rows wrap after m.perRow titles (what fits on screen) instead of scrolling off to the right
    m.rowLabels = []
    m.rowHeights = []
    ' New Arrivals always comes first, above Continue Watching
    for each r in m.data.rows
        if AnyToStr(r.id) = "new" then addRow(root, r)
    end for
    if cw.Count() > 0 then
        st = { root: root, title: "Continue Watching", id: "continue", cur: invalid, parts: 0 }
        for each p in cw
            row = rowFor(st)
            item = p.item
            cur = fresh[AnyToStr(item.id)]
            if cur <> invalid then
                upd = LightItem(cur)
                if item.episodeId <> invalid then upd.episodeId = item.episodeId     ' keep any episode context
                if item.episodeTitle <> invalid then upd.episodeTitle = item.episodeTitle
                for each k in item
                    if not upd.DoesExist(k) then upd[k] = item[k]
                end for
                if AnyToStr(upd.backdrop) <> AnyToStr(item.backdrop) or AnyToStr(upd.poster) <> AnyToStr(item.poster) then
                    p.item = upd
                    ProgressSet(AnyToStr(item.id), p)         ' save the refreshed copy
                end if
                item = upd
            end if
            n = MakeItemNode(row, item)
            d = AnyToNum(p.duration)
            if d > 0 then n.progress = AnyToNum(p.position) / d
        end for
    end if
    ' Premium sits right under Continue Watching
    for each r in m.data.rows
        if AnyToStr(r.id) = "premium" then addRow(root, r)
    end for
    for each r in m.data.rows
        if AnyToStr(r.id) <> "new" and AnyToStr(r.id) <> "premium" then addRow(root, r)
    end for
    m.rows.showRowLabel = m.rowLabels
    m.rows.rowHeights = m.rowHeights
    m.rows.content = root
    if keepFocus and focusPos <> invalid and focusPos.Count() = 2 and focusPos[0] < root.getChildCount() then
        if focusPos[1] < root.getChild(focusPos[0]).getChildCount() then m.rows.jumpToRowItem = focusPos
    end if
    if m.wantFocus and m.top.isInFocusChain() then m.rows.setFocus(true)
end sub

' next row to fill for a section: a new line every m.perRow titles; only the first line has a heading
function rowFor(st as Object) as Object
    if st.cur = invalid or st.cur.getChildCount() >= m.perRow then
        st.cur = st.root.createChild("ContentNode")
        first = (st.parts = 0)
        if first then st.cur.title = st.title else st.cur.title = ""
        st.cur.id = st.id
        st.cur.description = st.title
        m.rowLabels.Push(first)
        if first then m.rowHeights.Push(300) else m.rowHeights.Push(262)
        st.parts = st.parts + 1
    end if
    return st.cur
end function

sub showHero(it as Object, kicker as String)
    if it = invalid then return
    m.kicker.text = kicker
    m.heroTitle.text = AnyToStr(it.title)
    SetMeta(m.heroMeta, it)
    reason = AnyToStr(it.reason)
    if reason <> "" then
        ' the recommendation mark is an image: the Roku font has no glyph for "✦" and draws a box
        m.heroSpark.visible = true
        m.heroGenres.translation = [62, 142]
        m.heroGenres.color = "0xC8A45CFF"
        m.heroGenres.text = reason
    else
        m.heroSpark.visible = false
        m.heroGenres.translation = [40, 142]
        m.heroGenres.color = "0xA39883FF"
        m.heroGenres.text = UCase(JoinArr(it.genres, "  ·  "))
    end if
    m.heroDesc.text = AnyToStr(it.description)
    bd = AnyToStr(it.backdrop)
    if bd <> "" and m.heroBg.uri <> bd then m.heroBg.uri = bd
end sub

sub onItemFocused()
    heroForPos(m.rows.rowItemFocused)
end sub

' shows the title at [row, item] in the hero card; false when there is no such tile
' (not "pos": Pos() is a BrightScript built-in, and a real Roku refuses to compile pos[0])
function heroForPos(at as Dynamic) as Boolean
    n = focusedNode(at)
    if n = invalid then return false
    row = m.rows.content.getChild(at[0])
    kicker = UCase(row.description)
    if AnyToStr(n.raw.reason) <> "" then
        kicker = "PICKED FOR YOU"
        if row.id = "announcement" then kicker = "JUST ADDED"
    end if
    showHero(n.raw, kicker)
    return true
end function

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
    KeyPing()
    if press and key = "OK" and m.data = invalid then
        load()
        return true
    end if
    return false
end function

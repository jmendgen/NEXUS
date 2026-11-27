' Four dropdowns: Type (movie/series/livestream) · Collection (popular/new/featured) · Genre · Director.
' Picking a director swaps the grid for DirectorView (complete filmography + where to watch).
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("head"), 34, true)
    m.count = m.top.findNode("count")
    SetFont(m.count, 16)
    m.grid = m.top.findNode("grid")
    m.empty = m.top.findNode("empty")
    SetFont(m.empty, 20)
    m.dropdown = m.top.findNode("dropdown")
    m.ddList = m.top.findNode("ddList")
    m.ddList.font = "font:MediumSystemFont"
    m.ddList.font.size = 18
    m.ddList.focusedFont = "font:MediumBoldSystemFont"
    m.ddList.focusedFont.size = 18

    m.filters = [
        { caption: "TYPE", options: [["Movie", "movie"], ["Series", "series"], ["Livestream", "live"]], index: 0 },
        { caption: "SHOW", options: [["Popular", "popular"], ["New", "new"], ["Featured", "featured"]], index: 0 },
        { caption: "GENRE", options: [["All genres", "all"]], index: 0 },
        { caption: "DIRECTOR", options: [["All directors", ""]], index: 0 }
    ]
    m.dirView = m.top.findNode("dirView")
    m.dirView.observeField("selected", "onDirSelected")
    m.dirView.observeField("count", "onDirCount")
    m.btnIndex = 0
    m.clock = CreateObject("roTimespan")
    m.closedAt = -10000
    m.mode = "filters"   ' filters | dropdown | grid
    m.loaded = false
    buildButtons()

    m.grid.observeField("itemSelected", "onGridSelect")
    m.ddList.observeField("itemSelected", "onDropdownSelect")
    m.top.observeField("focusedChild", "renderButtons")
end sub

sub onShow(params as Dynamic)
    if not m.loaded then
        m.loaded = true
        m.genreTask = ApiGet("/api/genres", "onGenres")
        m.dirTask = ApiGet("/api/directors", "onDirectors")
        fetch()
    else
        fetch()          ' picks up parental-limit changes made in Settings
    end if
end sub

sub focusIn(params as Dynamic)
    if m.mode = "director" then
        m.dirView.callFunc("focusIn", {})
    else if m.mode = "grid" and m.grid.content <> invalid and m.grid.content.getChildCount() > 0 then
        m.grid.setFocus(true)
    else
        closeDropdown()
        m.mode = "filters"
        m.top.setFocus(true)
    end if
    renderButtons()
end sub

sub onGenres(ev as Object)
    r = ev.getData()
    if r = invalid or r.genres = invalid then return
    opts = [["All genres", "all"]]
    for each g in r.genres
        opts.Push([g, g])
    end for
    m.filters[2].options = opts
    renderButtons()
end sub

sub onDirectors(ev as Object)
    r = ev.getData()
    if r = invalid or r.directors = invalid then return
    opts = [["All directors", ""]]
    for each d in r.directors
        opts.Push([d.name, d.name])
    end for
    m.filters[3].options = opts
    renderButtons()
end sub

function directorOn() as Boolean
    f = m.filters[3]
    return f.options[f.index][1] <> ""
end function

sub applyDirector()
    name = m.filters[3].options[m.filters[3].index][1]
    isOn = (name <> "")
    m.dirView.visible = isOn
    m.grid.visible = not isOn
    if isOn then
        m.empty.visible = false
        m.dirView.director = name
    else
        fetch()
    end if
end sub

sub onDirCount()
    if directorOn() then m.count.text = m.dirView.count
end sub

sub onDirSelected(ev as Object)
    m.top.selected = ev.getData()
end sub

' ---------- filter buttons
sub buildButtons()
    holder = m.top.findNode("buttons")
    m.btns = []
    for i = 0 to 3
        g = holder.createChild("Group")
        g.translation = [i * 240, 0]
        bg = g.createChild("Rectangle")
        bg.width = 224
        bg.height = 56
        cap = g.createChild("Label")
        cap.translation = [16, 6]
        cap.text = m.filters[i].caption
        SetFont(cap, 11, true)
        valLbl = g.createChild("Label")
        valLbl.translation = [16, 22]
        valLbl.width = 166
        SetFont(valLbl, 19, true)
        caret = g.createChild("Poster")
        caret.uri = "pkg:/images/caret-down.png"
        caret.width = 24
        caret.height = 24
        caret.translation = [190, 16]
        m.btns.Push({ group: g, bg: bg, cap: cap, valLbl: valLbl, caret: caret })
    end for
    renderButtons()
end sub

sub renderButtons()
    for i = 0 to 3
        b = m.btns[i]
        f = m.filters[i]
        if f.index < 0 or f.index >= f.options.Count() then f.index = 0
        b.valLbl.text = f.options[f.index][0]
        focused = (i = m.btnIndex) and (m.mode = "filters" or m.mode = "dropdown") and m.top.isInFocusChain()
        if focused then
            b.bg.color = m.t.ochre
            b.cap.color = "0x1E1B17AA"
            b.valLbl.color = m.t.dark
            b.caret.blendColor = m.t.dark
        else
            b.bg.color = m.t.surface
            b.cap.color = m.t.muted
            b.valLbl.color = m.t.text
            b.caret.blendColor = m.t.muted
        end if
    end for
end sub

sub openDropdown()
    f = m.filters[m.btnIndex]
    c = CreateObject("roSGNode", "ContentNode")
    for each o in f.options
        n = c.createChild("ContentNode")
        n.title = "   " + o[0]
    end for
    m.ddList.content = c
    rows = f.options.Count()
    if rows > 9 then rows = 9
    m.top.findNode("ddBg").height = rows * 40 + 16
    m.dropdown.translation = [40 + m.btnIndex * 240, 180]
    m.dropdown.visible = true
    m.ddList.jumpToItem = f.index
    m.mode = "dropdown"
    m.ddList.setFocus(true)
    renderButtons()
end sub

sub closeDropdown()
    m.dropdown.visible = false
    if m.mode = "dropdown" then
        m.mode = "filters"
        m.ddList.setFocus(false)        ' the hidden list must not keep focus (it would eat Down)
        m.top.setFocus(true)
    end if
    renderButtons()
end sub

sub onDropdownSelect()
    if m.mode <> "dropdown" then return
    f = m.filters[m.btnIndex]
    idx = m.ddList.itemSelected
    if idx = invalid or idx < 0 or idx >= f.options.Count() then idx = 0
    changed = (idx <> f.index)
    f.index = idx
    m.closedAt = m.clock.TotalMilliseconds()   ' the same OK press may bubble up afterwards
    closeDropdown()
    if not changed then return
    if m.btnIndex = 3 then
        applyDirector()
    else if directorOn() then
        m.filters[3].index = 0          ' a Type/Show/Genre change returns to the catalogue grid
        renderButtons()
        applyDirector()
    else
        fetch()
    end if
end sub

' ---------- data
sub fetch()
    typ = m.filters[0].options[m.filters[0].index][1]
    m.count.text = "Loading…"
    if typ = "live" then
        m.task = ApiGet("/api/live", "onLive")
    else
        q = {
            type: typ,
            filter: m.filters[1].options[m.filters[1].index][1],
            genre: m.filters[2].options[m.filters[2].index][1],
            viewer: m.global.viewerId
        }
        m.task = ApiGet("/api/catalog", "onCatalog", q)
    end if
end sub

sub onCatalog(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid then
        showItems([], "Can't reach the NEXUS CDN.")
        return
    end if
    showItems(r.items, "No titles match these filters.")
end sub

sub onLive(ev as Object)
    r = ev.getData()
    items = []
    if r <> invalid and r.channels <> invalid then
        for each ch in r.channels
            items.Push({ id: ch.id, type: "live", title: ch.name, poster: ch.avatar, description: ch.description })
        end for
    end if
    showItems(items, "No live channels configured.")
end sub

sub showItems(items as Object, emptyText as String)
    if directorOn() then return
    c = CreateObject("roSGNode", "ContentNode")
    for each it in items
        MakeItemNode(c, it)
    end for
    m.grid.content = c
    n = items.Count()
    m.empty.visible = (n = 0)
    m.empty.text = emptyText
    if n = 1 then
        m.count.text = "1 TITLE"
    else
        m.count.text = n.ToStr() + " TITLES"
    end if
    if n = 0 and m.mode = "grid" then
        m.mode = "filters"
        m.top.setFocus(true)
        renderButtons()
    end if
end sub

sub onGridSelect()
    n = m.grid.content.getChild(m.grid.itemSelected)
    if n <> invalid then m.top.selected = n.raw
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.mode = "dropdown" then
        if key = "back" or key = "left" or key = "right" then closeDropdown()
        return true
    end if
    if m.mode = "filters" then
        if key = "left" then
            if m.btnIndex > 0 then
                m.btnIndex = m.btnIndex - 1
                renderButtons()
                return true
            end if
            return false          ' bubble to MainScene -> side nav
        else if key = "right" then
            if m.btnIndex < 3 then m.btnIndex = m.btnIndex + 1
            renderButtons()
            return true
        else if key = "OK" then
            if m.clock.TotalMilliseconds() - m.closedAt > 350 then openDropdown()
            return true
        else if key = "down" then
            if directorOn() then
                m.mode = "director"
                m.dirView.callFunc("focusIn", {})
                renderButtons()
            else if m.grid.content <> invalid and m.grid.content.getChildCount() > 0 then
                m.mode = "grid"
                m.grid.setFocus(true)
                renderButtons()
            end if
            return true
        else if key = "up" then
            return true
        end if
        return false
    end if
    ' grid / director mode: keys the grid (or DirectorView) did not consume
    if key = "up" or key = "back" then
        m.grid.setFocus(false)
        m.dirView.callFunc("blur", {})
        m.mode = "filters"
        m.top.setFocus(true)
        renderButtons()
        return true
    end if
    return false
end function

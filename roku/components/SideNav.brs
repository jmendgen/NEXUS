sub init()
    m.t = Theme()
    SetFont(m.top.findNode("foot"), 12)
    m.defs = [
        { label: "Home", icon: "pkg:/images/icon-home.png", color: m.t.red },
        { label: "Discover", icon: "pkg:/images/icon-discover.png", color: m.t.blue },
        { label: "Live", icon: "pkg:/images/icon-live.png", color: m.t.ochre },
        { label: "Nexus TV", icon: "pkg:/images/icon-nexustv.png", color: "0xE04A3FFF", idle: "0xB0453CFF" },
        { label: "Trailer+", icon: "pkg:/images/icon-trailers.png", color: "0xC8A45CFF" },
        { label: "Radio", icon: "pkg:/images/icon-radio.png", color: "0xE8611AFF" },
        { label: "Music", icon: "pkg:/images/icon-music.png", color: m.t.red },
        { label: "Settings", icon: "pkg:/images/icon-settings.png", color: m.t.olive },
        { label: "Games", icon: "pkg:/images/icon-games.png", color: "0xF2C14EFF" }
    ]
    m.top.observeField("selectedIndex", "render")
    rebuild()
end sub

' The rows on show: every section, plus the profile row in the profiles build; a Kids profile sees fewer sections.
sub rebuild()
    pr = m.top.profile
    defs = []
    for i = 0 to m.defs.Count() - 1
        defs.Push(m.defs[i])
    end for
    show = [0, 1, 2, 3, 4, 5, 6, 7]
    kids = false
    if pr <> invalid and pr.name <> invalid then
        if pr.kids <> invalid then kids = (pr.kids = true)
        defs.Push({ label: AnyToStr(pr.name), icon: "pkg:/images/icon-profile.png", color: AnyToStr(pr.color) })
        if defs[9].color = "" then defs[9].color = m.t.ochre
        if kids then
            show = [0, 1, 3, 8, 9]                      ' Kids: Home, Discover, Nexus TV, Games, profile
        else
            show = [0, 1, 2, 3, 4, 5, 6, 7, 9]
        end if
    end if
    holder = m.top.findNode("items")
    holder.removeChildrenIndex(holder.getChildCount(), 0)
    gap = 62
    holder.translation = [0, 128]
    if show.Count() > 8 then
        gap = 56
        holder.translation = [0, 113]               ' profiles build (extra profile row): the menu sits 15 px higher
    end if
    m.rows = []
    m.order = show
    for n = 0 to show.Count() - 1
        i = show[n]
        d = defs[i]
        g = holder.createChild("Group")
        g.translation = [0, n * gap]
        if i = 9 then g.translation = [0, n * gap + 8]          ' a little apart from the sections
        bg = g.createChild("Rectangle")
        bg.width = 255
        bg.height = 50
        if gap = 62 then bg.height = 54
        bar = g.createChild("Rectangle")
        bar.width = 5
        bar.height = bg.height
        bar.color = d.color
        ic = g.createChild("Poster")
        ic.uri = d.icon
        ic.width = 26
        ic.height = 26
        ic.translation = [48, (bg.height - 26) / 2]             ' icon + label block centred in the 256 px sidebar
        lb = g.createChild("Label")
        lb.text = UCase(d.label)
        lb.translation = [94, 2]                 ' capitals sit high in the line box: +2 centres them on the icon
        lb.height = bg.height
        lb.width = 150
        lb.vertAlign = "center"
        SetFont(lb, 18, true)
        idle = m.t.dim
        if d.idle <> invalid then idle = d.idle                ' icons that keep their colour (the Nexus TV heart)
        m.rows.Push({ index: i, bg: bg, bar: bar, icon: ic, label: lb, color: d.color, idle: idle })
    end for
    side = "0x24201BFF"
    foot = "LOCAL CDN"
    if kids then
        side = "0x1F2B3AFF"                      ' Kids: a brighter, bluer side bar
        foot = "KIDS PROFILE"
    end if
    m.top.findNode("sideBg").color = side
    m.top.findNode("foot").text = foot
    m.side = side
    render()
end sub

sub render()
    sel = m.top.selectedIndex
    for each r in m.rows
        isSel = (r.index = sel)
        r.bar.visible = isSel
        if isSel and m.top.active then
            r.bg.color = "0x353029FF"
        else if isSel then
            r.bg.color = "0x2C2721FF"
        else
            r.bg.color = Left(m.side, 8) + "00"
        end if
        if isSel then
            r.icon.blendColor = r.color
            r.label.color = m.t.text
        else
            r.icon.blendColor = r.idle
            r.label.color = m.t.muted
        end if
    end for
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    at = 0
    for n = 0 to m.order.Count() - 1
        if m.order[n] = m.top.selectedIndex then at = n
    end for
    if key = "up" and at > 0 then
        m.top.selectedIndex = m.order[at - 1]
        return true
    else if key = "down" and at < m.order.Count() - 1 then
        m.top.selectedIndex = m.order[at + 1]
        return true
    else if key = "OK" or key = "right" then
        m.top.activate = true
        return true
    else if key = "up" or key = "down" then
        return true
    end if
    return false
end function

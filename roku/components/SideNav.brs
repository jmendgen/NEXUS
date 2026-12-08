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
        { label: "Settings", icon: "pkg:/images/icon-settings.png", color: m.t.olive }
    ]
    m.rows = []
    holder = m.top.findNode("items")
    for i = 0 to m.defs.Count() - 1
        d = m.defs[i]
        g = holder.createChild("Group")
        g.translation = [0, i * 62]
        bg = g.createChild("Rectangle")
        bg.width = 255
        bg.height = 54
        bar = g.createChild("Rectangle")
        bar.width = 5
        bar.height = 54
        bar.color = d.color
        ic = g.createChild("Poster")
        ic.uri = d.icon
        ic.width = 26
        ic.height = 26
        ic.translation = [48, 14]                ' icon + label block centred in the 256 px sidebar
        lb = g.createChild("Label")
        lb.text = UCase(d.label)
        lb.translation = [94, 2]                 ' capitals sit high in the line box: +2 centres them on the icon
        lb.height = 54
        lb.width = 150
        lb.vertAlign = "center"
        SetFont(lb, 18, true)
        idle = m.t.dim
        if d.idle <> invalid then idle = d.idle                ' icons that keep their colour (the Nexus TV heart)
        m.rows.Push({ bg: bg, bar: bar, icon: ic, label: lb, color: d.color, idle: idle })
    end for
    m.top.observeField("selectedIndex", "render")
    render()
end sub

sub render()
    sel = m.top.selectedIndex
    for i = 0 to m.rows.Count() - 1
        r = m.rows[i]
        isSel = (i = sel)
        r.bar.visible = isSel
        if isSel and m.top.active then
            r.bg.color = "0x353029FF"
        else if isSel then
            r.bg.color = "0x2C2721FF"
        else
            r.bg.color = "0x24201B00"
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
    if not press then return false
    if key = "up" and m.top.selectedIndex > 0 then
        m.top.selectedIndex = m.top.selectedIndex - 1
        return true
    else if key = "down" and m.top.selectedIndex < m.rows.Count() - 1 then
        m.top.selectedIndex = m.top.selectedIndex + 1
        return true
    else if key = "OK" or key = "right" then
        m.top.activate = true
        return true
    else if key = "up" or key = "down" then
        return true
    end if
    return false
end function

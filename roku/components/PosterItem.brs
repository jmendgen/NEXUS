sub init()
    m.frame = m.top.findNode("frame")
    m.poster = m.top.findNode("poster")
    m.title = m.top.findNode("title")
    m.titleFull = m.top.findNode("titleFull")
    m.ph = m.top.findNode("ph")
    m.pb = m.top.findNode("pb")
    m.pbBg = m.top.findNode("pbBg")
    m.badge = m.top.findNode("badge")
    m.badgeText = m.top.findNode("badgeText")
    SetFont(m.title, 15)
    SetFont(m.titleFull, 15)
    SetFont(m.ph, 16, true)
    SetFont(m.badgeText, 11, true)
end sub

sub onContent()
    c = m.top.itemContent
    if c = invalid then return
    m.title.text = c.title
    m.titleFull.text = c.title
    m.ph.text = UCase(c.title)
    m.poster.uri = c.HDPosterUrl
    p = 0.0
    if c.progress <> invalid then p = c.progress
    if p > 1 then p = 1
    hasP = p > 0.01
    m.pbBg.visible = hasP
    m.pb.visible = hasP
    if hasP then m.pb.width = Int(140 * p)
    isLive = (c.itemType = "live")
    tag = ""
    if isLive then tag = "LIVE"
    if c.badge <> invalid and c.badge <> "" then tag = c.badge
    m.badge.visible = (tag <> "")
    m.badgeText.visible = (tag <> "")
    m.badgeText.text = tag
    if tag = "AI" or tag = "OWNED" or Left(tag, 1) = "£" or Left(tag, 1) = "$" then m.badge.color = "0xC8A45CFF" else m.badge.color = "0xB4553CFF"
    if tag = "AI" or tag = "LIVE" then w = 44 else w = 16 + Len(tag) * 8       ' premium price / OWNED need more room
    m.badge.width = w
    m.badgeText.width = w
    if tag = "AI" or tag = "LIVE" then m.badgeText.color = "0xE8DFCFFF" else m.badgeText.color = "0x1E1B17FF"
    if isLive then m.poster.loadDisplayMode = "scaleToFit"
end sub

sub onFocus()
    has = (m.top.rowListHasFocus = true) or (m.top.gridHasFocus = true)
    f = m.top.focusPercent
    if not has then f = 0
    m.frame.opacity = f
    if f > 0.5 then
        m.titleFull.visible = true
        m.title.visible = false
    else
        m.titleFull.visible = false
        m.title.visible = true
    end if
end sub

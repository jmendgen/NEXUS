sub init()
    m.frame = m.top.findNode("frame")
    m.poster = m.top.findNode("poster")
    m.title = m.top.findNode("title")
    m.ph = m.top.findNode("ph")
    m.len = m.top.findNode("len")
    SetFont(m.title, 15)
    SetFont(m.ph, 16, true)
    SetFont(m.len, 12, true)
    SetFont(m.top.findNode("badgeText"), 11, true)
end sub

sub onContent()
    c = m.top.itemContent
    if c = invalid then return
    m.title.text = c.title
    m.ph.text = UCase(c.title)
    m.poster.uri = c.HDPosterUrl
    m.len.text = FmtTime(AnyToNum(c.length))
    classic = (AnyToStr(c.classicItem) <> "")
    m.top.findNode("badge").visible = classic
    m.top.findNode("badgeText").visible = classic
    m.top.findNode("wantBg").visible = (c.want = true)
    m.top.findNode("want").visible = (c.want = true)
end sub

sub onFocus()
    f = m.top.focusPercent
    if m.top.rowListHasFocus <> true then f = 0
    m.frame.opacity = f
    if f > 0.5 then
        m.title.color = "0xE8DFCFFF"
    else
        m.title.color = "0xA39883FF"
    end if
end sub

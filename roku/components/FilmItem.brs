sub init()
    m.frame = m.top.findNode("frame")
    m.poster = m.top.findNode("poster")
    m.title = m.top.findNode("title")
    m.year = m.top.findNode("year")
    m.phText = m.top.findNode("phText")
    m.phBar = m.top.findNode("phBar")
    m.dots = m.top.findNode("dots")
    SetFont(m.title, 15)
    SetFont(m.year, 11, true)
    SetFont(m.phText, 14, true)
    SetFont(m.top.findNode("badgeText"), 10, true)
    m.poster.observeField("loadStatus", "onPosterLoad")
end sub

' the placeholder title would show through covers with transparent or letterboxed edges
sub onPosterLoad()
    loaded = (m.poster.loadStatus = "ready")
    m.phText.visible = not loaded
    m.phBar.visible = not loaded
end sub

sub onContent()
    c = m.top.itemContent
    if c = invalid then return
    it = c.raw
    m.title.text = AnyToStr(it.title)
    m.phText.text = UCase(AnyToStr(it.title))
    y = AnyToStr(it.year)
    if y = "0" then y = "—"
    kind = AnyToStr(it.kind)
    if kind <> "Film" then y = y + " · " + UCase(kind)
    m.year.text = y
    ' chip in the poster's bottom-right corner, as wide as its text
    m.year.width = 0
    w = m.year.boundingRect().width + 12
    if w < 40 then w = 40
    m.year.width = w
    m.year.translation = [134 - w, 186]
    yb = m.top.findNode("yearBg")
    yb.width = w
    yb.translation = [134 - w, 186]
    m.phText.visible = true
    m.phBar.visible = true
    m.poster.uri = AnyToStr(it.poster)
    if m.poster.loadStatus = "ready" then onPosterLoad()
    accents = ["0x46637FFF", "0xB4553CFF", "0x7A7A52FF", "0xC8A45CFF"]
    m.phBar.color = accents[AnyToNum(it.year) MOD 4]
    inNexus = AnyToStr(it.nexusId) <> ""
    m.top.findNode("badge").visible = inNexus
    m.top.findNode("badgeText").visible = inNexus
    ' one colour dot per streaming service (max 6)
    m.dots.removeChildrenIndex(m.dots.getChildCount(), 0)
    if it.services <> invalid then
        n = it.services.Count()
        if n > 6 then n = 6
        for i = 0 to n - 1
            ring = m.dots.createChild("Rectangle")
            ring.translation = [i * 14 - 1, -1]
            ring.width = 12
            ring.height = 12
            ring.color = "0x1E1B17FF"
            d = m.dots.createChild("Rectangle")
            d.translation = [i * 14, 0]
            d.width = 10
            d.height = 10
            d.color = it.services[i].color
        end for
    end if
end sub

sub onFocus()
    f = m.top.focusPercent
    if m.top.gridHasFocus <> true then f = 0
    m.frame.opacity = f
    if f > 0.5 then
        m.title.color = "0xE8DFCFFF"
    else
        m.title.color = "0xA39883FF"
    end if
end sub

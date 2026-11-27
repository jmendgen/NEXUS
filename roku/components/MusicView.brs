sub init()
    m.t = Theme()
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("status"), 18)
    SetFont(m.top.findNode("credit"), 12)
    m.cardHolder = m.top.findNode("cards")
    m.shows = []
    m.cards = []
    m.index = 0
    m.top.observeField("focusedChild", "render")
end sub

sub onShow(params as Dynamic)
    if m.shows.Count() = 0 then m.task = ApiGet("/api/music", "onShows")
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
    render()
end sub

sub onShows(ev as Object)
    r = ev.getData()
    st = m.top.findNode("status")
    if r = invalid then
        st.text = "Can't reach the NEXUS CDN."
        return
    end if
    if r.shows = invalid or r.shows.Count() = 0 then
        st.text = "Picking tonight's shows from the Internet Archive…"
        m.retry = CreateObject("roSGNode", "Timer")
        m.retry.duration = 5
        m.retry.observeField("fire", "retry")
        m.retry.control = "start"
        return
    end if
    st.visible = false
    m.top.findNode("credit").text = AnyToStr(r.credit)
    m.shows = r.shows
    build()
end sub

sub retry()
    m.task = ApiGet("/api/music", "onShows")
end sub

function prettyDate(d as String) as String
    months = ["", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    if Len(d) < 10 then return d
    mo = Val(Mid(d, 6, 2))
    if mo < 1 or mo > 12 then return d
    return Mid(d, 9, 2) + " " + months[mo] + " " + Left(d, 4)
end function

sub build()
    m.cardHolder.removeChildrenIndex(m.cardHolder.getChildCount(), 0)
    m.cards = []
    accents = [m.t.red, m.t.blue, m.t.ochre, m.t.red, m.t.blue]
    for i = 0 to m.shows.Count() - 1
        s = m.shows[i]
        g = m.cardHolder.createChild("Group")
        g.translation = [0, i * 106]
        frame = g.createChild("Rectangle")
        frame.translation = [-3, -3]
        frame.width = 950
        frame.height = 100
        frame.color = m.t.ochre
        bg = g.createChild("Rectangle")
        bg.width = 944
        bg.height = 94
        acc = g.createChild("Rectangle")
        acc.width = 8
        acc.height = 94
        acc.color = accents[i MOD 5]
        art = g.createChild("Poster")
        art.translation = [22, 7]
        art.width = 80
        art.height = 80
        art.loadDisplayMode = "scaleToFit"
        art.uri = AnyToStr(s.logo)
        dt = g.createChild("Label")
        dt.translation = [124, 12]
        dt.width = 200
        dt.text = prettyDate(AnyToStr(s.date))
        dt.color = m.t.text
        SetFont(dt, 24, true)
        venue = g.createChild("Label")
        venue.translation = [124, 48]
        venue.width = 560
        venue.text = AnyToStr(s.venue) + "   ·   " + AnyToStr(s.location)
        venue.color = "0xD5CBB9FF"
        SetFont(venue, 17)
        badge = g.createChild("Rectangle")
        badge.translation = [330, 15]
        badge.width = 52
        badge.height = 24
        badge.color = m.t.line
        bt = g.createChild("Label")
        bt.translation = [330, 15]
        bt.width = 52
        bt.height = 24
        bt.horizAlign = "center"
        bt.vertAlign = "center"
        bt.text = AnyToStr(s.source)
        bt.color = m.t.text
        SetFont(bt, 12, true)
        meta = g.createChild("Label")
        meta.translation = [700, 0]
        meta.width = 220
        meta.height = 94
        meta.horizAlign = "right"
        meta.vertAlign = "center"
        meta.text = AnyToStr(s.tracks.Count()) + " TRACKS   ·   " + FmtTime(s.duration)
        meta.color = m.t.muted
        SetFont(meta, 14, true)
        m.cards.Push({ frame: frame, bg: bg })
    end for
    render()
end sub

sub render()
    focused = m.top.isInFocusChain()
    for i = 0 to m.cards.Count() - 1
        isOn = (i = m.index) and focused
        m.cards[i].frame.visible = isOn
        if isOn then
            m.cards[i].bg.color = m.t.surfaceHi
        else
            m.cards[i].bg.color = m.t.panel
        end if
    end for
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "up" then
        if m.index > 0 then m.index = m.index - 1
        render()
        return true
    else if key = "down" then
        if m.index < m.cards.Count() - 1 then m.index = m.index + 1
        render()
        return true
    else if (key = "OK" or key = "play") and m.index < m.shows.Count() then
        m.top.selected = { id: m.shows[m.index].id, type: "music", show: m.shows[m.index] }
        return true
    end if
    return false
end function

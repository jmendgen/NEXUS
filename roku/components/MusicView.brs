' Music library in the NEXUS Amp skin: a window listing the live shows, with an idle LCD animation.
sub init()
    m.t = Theme()
    m.c = AmpColors()
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("status"), 16, true)
    SetFont(m.top.findNode("credit"), 12)
    m.shows = []
    m.rows = []
    m.index = 0
    m.frame = 0
    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire", "onTick")
    buildWindow()
    m.top.observeField("focusedChild", "render")
    m.top.observeField("visible", "onVisible")
end sub

sub buildWindow()
    lib = m.top.findNode("lib")
    w = AmpWindow(lib, 40, 140, 944, 536, "M E D I A   L I B R A R Y")
    ' LCD strip: scrolling banner + idle analyzer
    lcd = AmpLcd(w, 12, 26, 920, 64)
    mq = lcd.createChild("Group")
    mq.translation = [12, 10]
    mq.clippingRect = [0, 0, 620, 22]
    m.marquee = AmpLabel(mq, 0, 0, 3000, "", m.c.green, 16, true)
    m.marqueeX = 0.0
    m.count = AmpLabel(lcd, 12, 38, 600, "", m.c.greenDim, 12, true)
    m.bars = []
    m.masks = []
    m.lv = []
    for b = 0 to 31
        x = 660 + b * 8
        gp = lcd.createChild("Poster")
        gp.uri = "pkg:/images/amp-grad.png"
        gp.loadDisplayMode = "scaleToFill"
        gp.translation = [x, 8]
        gp.width = 7
        gp.height = 48
        mk = AmpRect(lcd, x, 8, 7, 48, m.c.lcd)
        m.masks.Push(mk)
        m.lv.Push(0.2)
    end for
    ' list area
    AmpLabel(w, 14, 100, 300, "LIVE SHOWS", m.c.title, 11, true)
    m.listArea = AmpLcd(w, 12, 120, 920, 404)
end sub

sub onShow(params as Dynamic)
    m.tick.control = "start"
    if m.shows.Count() = 0 then m.task = ApiGet("/api/music", "onShows")
end sub

sub onVisible()
    if not m.top.visible then m.tick.control = "stop"
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
    render()
end sub

sub onShows(ev as Object)
    r = ev.getData()
    st = m.top.findNode("status")
    if r = invalid then
        st.text = "CAN'T REACH THE NEXUS CDN"
        return
    end if
    if r.shows = invalid or r.shows.Count() = 0 then
        st.text = "LOADING LIBRARY FROM THE INTERNET ARCHIVE…"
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

sub build()
    holder = m.listArea
    holder.removeChildrenIndex(holder.getChildCount(), 0)
    m.rows = []
    total = 0
    banner = ""
    for i = 0 to m.shows.Count() - 1
        s = m.shows[i]
        total = total + AnyToNum(s.duration)
        g = holder.createChild("Group")
        g.translation = [0, 8 + i * 150]
        sel = AmpRect(g, 4, 0, 912, 140, m.c.select)
        art = g.createChild("Poster")
        art.translation = [16, 10]
        art.width = 120
        art.height = 120
        art.loadDisplayMode = "scaleToFit"
        art.uri = AnyToStr(s.logo)
        num = AmpLabel(g, 152, 12, 60, Pad2(i + 1) + ".", m.c.green, 22, true)
        artist = AmpLabel(g, 196, 12, 520, UCase(AnyToStr(s.artist)), m.c.white, 24, true)
        line1 = AmpLabel(g, 196, 48, 680, UCase(AnyToStr(s.venue) + "  ·  " + AnyToStr(s.location)), m.c.green, 15, true)
        line2 = AmpLabel(g, 196, 74, 680, AnyToStr(s.date) + "   ·   " + AnyToStr(s.tracks.Count()) + " TRACKS   ·   " + FmtTime(s.duration), m.c.greenDim, 14, true)
        badge = AmpLabel(g, 196, 100, 300, "SOURCE: " + AnyToStr(s.source), m.c.greenDim, 12, true)
        play = AmpLabel(g, 700, 100, 200, "", m.c.white, 13, true)
        play = IconLine("play" + i.ToStr(), play, ["OK", "@tri-r", "PLAY"], 13, true, "right")
        m.rows.Push({ sel: sel, play: play, dim: [line2, badge] })
        banner = banner + UCase(AnyToStr(s.artist)) + " - LIVE " + AnyToStr(s.date) + "   ***   "
    end for
    m.marquee.text = "NEXUS AMP MEDIA LIBRARY   ***   " + banner
    m.marquee.text = m.marquee.text + m.marquee.text
    m.count.text = AnyToStr(m.shows.Count()) + " SHOWS  ·  TOTAL " + FmtTime(total) + "  ·  STREAMING FROM ARCHIVE.ORG"
    render()
end sub

sub render()
    focused = m.top.isInFocusChain()
    for i = 0 to m.rows.Count() - 1
        isOn = (i = m.index)
        m.rows[i].sel.visible = isOn
        if not focused then m.rows[i].sel.opacity = 0.45 else m.rows[i].sel.opacity = 1
        m.rows[i].play.visible = isOn and focused
        for each lb in m.rows[i].dim             ' dim green is unreadable on the blue selection
            if isOn then lb.color = "0xB8F5C8FF" else lb.color = m.c.greenDim
        end for
    end for
end sub

sub onTick()
    m.frame = m.frame + 1
    m.marqueeX = m.marqueeX - 1.6
    half = Len(m.marquee.text) * 4.6
    if half > 0 and -m.marqueeX > half then m.marqueeX = m.marqueeX + half
    m.marquee.translation = [Int(m.marqueeX), 0]
    ' idle "demo" analyzer: a slow travelling wave with a little noise
    for b = 0 to m.masks.Count() - 1
        target = 0.35 + 0.3 * Sin(b * 0.35 + m.frame * 0.18) + 0.25 * Sin(b * 0.9 - m.frame * 0.11) + Rnd(0) * 0.15
        if target < 0.04 then target = 0.04
        if target > 1 then target = 1
        m.lv[b] = m.lv[b] * 0.6 + target * 0.4
        m.masks[b].height = 48 - Int(m.lv[b] * 48)
    end for
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if key = "up" then
        if m.index > 0 then m.index = m.index - 1
        render()
        return true
    else if key = "down" then
        if m.index < m.rows.Count() - 1 then m.index = m.index + 1
        render()
        return true
    else if (key = "OK" or key = "play") and m.index < m.shows.Count() then
        m.top.selected = { id: m.shows[m.index].id, type: "music", show: m.shows[m.index] }
        return true
    end if
    return false
end function

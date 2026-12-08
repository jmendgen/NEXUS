sub init()
    m.t = Theme()
    m.title = m.top.findNode("title")
    SetFont(m.title, 46, true)
    SetFont(m.top.findNode("kind"), 13, true)
    SetFont(m.top.findNode("meta"), 18, true)
    SetFont(m.top.findNode("genres"), 16)
    SetFont(m.top.findNode("desc"), 18)
    SetFont(m.top.findNode("credits"), 15)
    SetFont(m.top.findNode("hint"), 13)
    SetFont(m.top.findNode("epHead"), 13, true)
    m.eps = m.top.findNode("eps")
    m.eps.font = "font:MediumSystemFont"
    m.eps.font.size = 16
    m.eps.focusedFont = "font:MediumBoldSystemFont"
    m.eps.focusedFont.size = 16
    m.eps.observeField("itemSelected", "onEpisodeSelected")
    m.btnHolder = m.top.findNode("buttons")
    m.btnHolder2 = m.top.findNode("buttons2")
    m.extra = []
    m.extraIndex = 0
    m.state = { myList: [], ratings: {} }
    m.full = invalid
    m.episodes = []
    m.btnIndex = 0
    m.area = "buttons"
    m.buttons = []
    buildPad()
end sub

' ---------- Premium: buy with the purchase PIN
sub buildPad()
    m.pad = m.top.findNode("pad")
    SetFont(m.top.findNode("padHead"), 14, true)
    SetFont(m.top.findNode("padTitle"), 20, true)
    SetFont(m.top.findNode("padError"), 15)
    SetFont(m.top.findNode("padNote"), 13)
    SetFont(m.top.findNode("padHint"), 12)
    holder = m.top.findNode("digits")
    m.digitBoxes = []
    for i = 0 to 3
        bg = holder.createChild("Poster")
        bg.uri = "pkg:/images/round-set-digit.png"
        bg.translation = [i * 104, 0]
        bg.width = 80
        bg.height = 96
        lb = holder.createChild("Label")
        lb.translation = [i * 104, 0]
        lb.width = 80
        lb.height = 96
        lb.horizAlign = "center"
        lb.vertAlign = "center"
        SetFont(lb, 44, true)
        m.digitBoxes.Push({ bg: bg, lb: lb })
    end for
end sub

function premiumLocked() as Boolean
    it = currentItem()
    return it.premium <> invalid and it.premium.owned <> true
end function

sub openPad()
    it = currentItem()
    m.top.findNode("padHead").text = "BUY  " + UCase(AnyToStr(it.title)) + "  ·  " + AnyToStr(it.premium.price)
    m.top.findNode("padError").text = ""
    m.digits = [0, 0, 0, 0]
    m.digitPos = 0
    m.buying = false
    m.top.removeChild(m.pad)            ' on top of the meta badges, which are added after the XML children
    m.top.appendChild(m.pad)
    m.pad.visible = true
    renderPad()
end sub

sub closePad()
    m.pad.visible = false
    renderButtons()
end sub

sub renderPad()
    for i = 0 to 3
        b = m.digitBoxes[i]
        b.lb.text = m.digits[i].ToStr()
        if i = m.digitPos then
            b.bg.blendColor = m.t.ochre
            b.lb.color = m.t.dark
        else
            b.bg.blendColor = m.t.surfaceHi
            b.lb.color = m.t.text
        end if
    end for
end sub

sub submitPin()
    if m.buying then return
    m.buying = true
    pin = m.digits[0].ToStr() + m.digits[1].ToStr() + m.digits[2].ToStr() + m.digits[3].ToStr()
    m.top.findNode("padError").text = "Checking…"
    m.buyTask = ApiPost("/api/premium/buy", { viewer: m.global.viewerId, id: AnyToStr(currentItem().id), pin: pin })
    m.buyTask.observeField("response", "onBought")
end sub

sub onBought(ev as Object)
    r = ev.getData()
    m.buying = false
    if r = invalid then return
    if r.error <> invalid or r.ok <> true then
        msg = "Couldn't complete the purchase."
        if r.error <> invalid then msg = AnyToStr(r.error)
        m.top.findNode("padError").text = msg
        m.digits = [0, 0, 0, 0]
        m.digitPos = 0
        renderPad()
        return
    end if
    it = currentItem()
    it.premium = r.premium
    m.full = it                     ' an assocarray field hands out copies, so keep this one
    m.pad.visible = false
    m.btnIndex = 0
    buildButtons()
    renderButtons()
    m.top.findNode("hint").text = "Bought. " + AnyToStr(it.title) + " is yours on this TV."
    requestPlay(invalid, 0)             ' start the film straight away; the details page (with PLAY) is there on return
end sub

function padKey(key as String) as Boolean
    if key = "back" then
        closePad()
        return true
    else if key = "up" then
        m.digits[m.digitPos] = (m.digits[m.digitPos] + 1) MOD 10
    else if key = "down" then
        m.digits[m.digitPos] = (m.digits[m.digitPos] + 9) MOD 10
    else if key = "left" then
        if m.digitPos > 0 then m.digitPos = m.digitPos - 1
    else if key = "right" then
        if m.digitPos < 3 then m.digitPos = m.digitPos + 1
    else if key = "OK" or key = "play" then
        submitPin()
        return true
    end if
    renderPad()
    return true
end function

sub onItem()
    it = m.top.item
    if it = invalid then return
    render(it)
    m.task = ApiGet("/api/titles/" + AnyToStr(it.id), "onFull", { viewer: m.global.viewerId })
    m.stateTask = ApiGet("/api/viewer/state", "onState", { viewer: m.global.viewerId })
end sub

sub onState(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid then return
    m.state = { myList: r.myList, ratings: r.ratings }
    if m.state.myList = invalid then m.state.myList = []
    if m.state.ratings = invalid then m.state.ratings = {}
    buildExtra()
end sub

function inMyList() as Boolean
    id = AnyToStr(currentItem().id)
    for each x in m.state.myList
        if x = id then return true
    end for
    return false
end function

function myRating() as Integer
    r = m.state.ratings[AnyToStr(currentItem().id)]
    if r = invalid then return 0
    return Int(AnyToNum(r))
end function

' second row: My List + thumbs. Changes are saved on the CDN (per TV) and feed the recommendation agent.
sub buildExtra()
    m.extra = []
    if inMyList() then
        m.extra.Push({ label: "IN MY LIST", action: "list", icon: "pkg:/images/glyph-check.png", on: true })
    else
        m.extra.Push({ label: "MY LIST", action: "list", icon: "pkg:/images/glyph-plus.png", on: false })
    end if
    r = myRating()
    if r = 1 then
        m.extra.Push({ label: "LIKED", action: "like", icon: "pkg:/images/glyph-up.png", on: true })
    else
        m.extra.Push({ label: "LIKE", action: "like", icon: "pkg:/images/glyph-up.png", on: false })
    end if
    if r = -1 then
        m.extra.Push({ label: "NOT FOR ME", action: "dislike", icon: "pkg:/images/glyph-down.png", on: true })
    else
        m.extra.Push({ label: "DISLIKE", action: "dislike", icon: "pkg:/images/glyph-down.png", on: false })
    end if
    drawButtons(m.btnHolder2, m.extra, 44, 15)
    if m.extraIndex >= m.extra.Count() then m.extraIndex = 0
    renderButtons()
end sub

sub doExtra()
    b = m.extra[m.extraIndex]
    id = AnyToStr(currentItem().id)
    vid = m.global.viewerId
    if b.action = "list" then
        add = not inMyList()
        lst = []
        if add then lst.Push(id)
        for each x in m.state.myList
            if x <> id then lst.Push(x)
        end for
        m.state.myList = lst
        m.writeTask = ApiPost("/api/viewer/list", { viewer: vid, id: id, add: add })
    else
        want = 1
        if b.action = "dislike" then want = -1
        if myRating() = want then want = 0          ' pressing again clears the thumb
        if want = 0 then
            m.state.ratings.Delete(id)
        else
            m.state.ratings[id] = want
        end if
        m.writeTask = ApiPost("/api/viewer/rate", { viewer: vid, id: id, value: want })
    end if
    buildExtra()
end sub

sub onFull(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid then return
    m.full = r
    render(r)
    if r.premium <> invalid then buildButtons()
    renderButtons()
end sub

sub render(it as Object)
    m.top.findNode("kind").text = UCase(AnyToStr(it.type))
    m.title.text = AnyToStr(it.title)
    SetMeta(m.top.findNode("meta"), it)
    m.top.findNode("genres").text = UCase(JoinArr(it.genres, "  ·  "))
    m.top.findNode("desc").text = AnyToStr(it.description)
    m.top.findNode("poster").uri = AnyToStr(it.poster)
    bd = AnyToStr(it.backdrop)
    if bd <> "" then m.top.findNode("backdrop").uri = bd
    credits = ""
    if AnyToStr(it.director) <> "" then credits = "Director   " + AnyToStr(it.director)
    if it.cast <> invalid and it.cast.Count() > 0 then
        if credits <> "" then credits = credits + Chr(10)
        credits = credits + "Cast   " + JoinArr(it.cast, ", ")
    end if
    m.top.findNode("credits").text = credits

    m.episodes = []
    if it.episodes <> invalid then m.episodes = it.episodes
    isSeries = (AnyToStr(it.type) = "series") and m.episodes.Count() > 0
    m.top.findNode("epPanel").visible = isSeries
    if isSeries then
        c = CreateObject("roSGNode", "ContentNode")
        for each e in m.episodes
            n = c.createChild("ContentNode")
            n.title = "  " + AnyToStr(e.episode) + ".  " + AnyToStr(e.title) + "   ·   " + AnyToStr(e.runtime) + "m"
            if e.hasSubtitles = true then n.title = n.title + "   CC"
        end for
        m.eps.content = c
        m.top.findNode("hint").text = "OK  PLAY     ·     DOWN  MY LIST / RATE     ·     RIGHT  EPISODES     ·     BACK  RETURN"
    else
        m.top.findNode("hint").text = "OK  PLAY     ·     DOWN  MY LIST / RATE     ·     BACK  RETURN"
        if it.premium <> invalid and it.premium.owned <> true then m.top.findNode("hint").text = "OK  BUY WITH PIN     ·     DOWN  MY LIST / RATE     ·     BACK  RETURN"
    end if
    buildButtons()
end sub

function currentItem() as Object
    if m.full <> invalid then return m.full
    return m.top.item
end function

sub refreshProgress(params as Dynamic)
    buildButtons()
end sub

sub buildButtons()
    it = currentItem()
    m.btnHolder.removeChildrenIndex(m.btnHolder.getChildCount(), 0)
    m.buttons = []
    prog = ProgressLoad()[AnyToStr(it.id)]
    if premiumLocked() then
        m.buttons.Push({ label: "BUY  " + AnyToStr(it.premium.price), action: "buy", icon: "pkg:/images/glyph-lock.png" })
        prog = invalid
    else if prog <> invalid and AnyToNum(prog.position) > 10 then
        lbl = "RESUME  " + FmtTime(prog.position)
        if AnyToStr(prog.episodeLabel) <> "" then lbl = "RESUME  " + AnyToStr(prog.episodeLabel).Split(" ·")[0] + "  " + FmtTime(prog.position)
        m.buttons.Push({ label: lbl, action: "resume" })
        m.buttons.Push({ label: "FROM START", action: "restart" })
    else
        m.buttons.Push({ label: "PLAY", action: "play" })
    end if
    series = (m.episodes.Count() > 0)
    subsWord = "CC"
    if hasSubtitles() then
        if SubsEnabled() then
            m.buttons.Push({ label: subsWord + " ON", action: "subs", icon: "pkg:/images/dot.png" })
        else
            m.buttons.Push({ label: subsWord + " OFF", action: "subs", icon: "pkg:/images/dot.png" })
        end if
    end if
    maxW = 920                                      ' row starts at x=320; keep a 40px right margin
    if series then maxW = 580                       ' episode panel starts at x=920
    drawButtons(m.btnHolder, m.buttons, 54, 17, maxW)
    if m.btnIndex >= m.buttons.Count() then m.btnIndex = 0
    buildExtra()
end sub

sub drawButtons(holder as Object, list as Object, h as Integer, fontSize as Integer, maxW = 0 as Integer)
    holder.removeChildrenIndex(holder.getChildCount(), 0)
    ' shrink the type until the row fits in maxW (0 = no limit)
    while maxW > 0 and fontSize > 13
        total = 0
        for each b in list
            total = total + 70 + Len(b.label) * (fontSize - 6) + 14
        end for
        if total - 14 <= maxW then exit while
        fontSize = fontSize - 1
    end while
    x = 0
    icon = Int(h * 0.44)
    for each b in list
        g = holder.createChild("Group")
        g.translation = [x, 0]
        w = 70 + Len(b.label) * (fontSize - 6)
        bg = g.createChild("Rectangle")
        bg.width = w
        bg.height = h
        ic = g.createChild("Poster")
        ic.uri = "pkg:/images/glyph-play.png"
        if b.icon <> invalid then ic.uri = b.icon
        ic.width = icon
        ic.height = icon
        ic.translation = [18, (h - icon) / 2]
        lb = g.createChild("Label")
        lb.text = b.label
        lb.translation = [26 + icon, 0]
        lb.width = w - 34 - icon
        lb.height = h
        lb.vertAlign = "center"
        SetFont(lb, fontSize, true)
        b.bg = bg
        b.lb = lb
        b.ic = ic
        x = x + w + 14
    end for
end sub

sub renderButtons()
    for i = 0 to m.buttons.Count() - 1
        paintButton(m.buttons[i], (i = m.btnIndex) and m.area = "buttons", false)
    end for
    for i = 0 to m.extra.Count() - 1
        paintButton(m.extra[i], (i = m.extraIndex) and m.area = "extra", m.extra[i].on = true)
    end for
end sub

sub paintButton(b as Object, isOn as Boolean, active as Boolean)
    if b.bg = invalid then return
    if isOn then
        b.bg.color = m.t.ochre
        b.lb.color = m.t.dark
        b.ic.blendColor = m.t.dark
    else
        b.bg.color = m.t.surface
        b.lb.color = m.t.text
        if active then
            b.ic.blendColor = m.t.ochre
        else
            b.ic.blendColor = m.t.muted
        end if
    end if
end sub

sub focusIn(params as Dynamic)
    if m.area = "eps" and m.episodes.Count() > 0 then
        m.eps.setFocus(true)
    else
        if m.area <> "extra" then m.area = "buttons"
        m.top.setFocus(true)
    end if
    renderButtons()
end sub

function episodeLabel(e as Object) as String
    return "S" + AnyToStr(e.season) + "E" + AnyToStr(e.episode)
end function

sub requestPlay(episode as Dynamic, position as Dynamic)
    it = currentItem()
    req = { mode: "vod", id: AnyToStr(it.id), position: position, item: LightItem(it), episodeId: "", episodeLabel: "" }
    if episode <> invalid then
        req.episodeId = AnyToStr(episode.id)
        req.episodeLabel = episodeLabel(episode)
    end if
    m.top.play = req
end sub

function findEpisode(id as String) as Dynamic
    for each e in m.episodes
        if AnyToStr(e.id) = id then return e
    end for
    return invalid
end function

function hasSubtitles() as Boolean
    it = currentItem()
    if it.subtitles <> invalid and it.subtitles.Count() > 0 then return true
    for each e in m.episodes
        if e.hasSubtitles = true then return true
    end for
    return false
end function

sub doAction()
    it = currentItem()
    b = m.buttons[m.btnIndex]
    if b.action = "buy" then
        openPad()
        return
    end if
    if b.action = "subs" then
        SetSubsEnabled(not SubsEnabled())
        buildButtons()
        return
    end if
    prog = ProgressLoad()[AnyToStr(it.id)]
    ep = invalid
    if m.episodes.Count() > 0 then ep = m.episodes[0]
    if b.action = "resume" and prog <> invalid then
        if prog.episodeId <> invalid and prog.episodeId <> "" then
            e2 = findEpisode(prog.episodeId)
            if e2 <> invalid then ep = e2
        end if
        requestPlay(ep, AnyToNum(prog.position))
    else if b.action = "restart" and prog <> invalid then
        if prog.episodeId <> invalid and prog.episodeId <> "" then
            e2 = findEpisode(prog.episodeId)
            if e2 <> invalid then ep = e2
        end if
        requestPlay(ep, 0)
    else
        requestPlay(ep, 0)
    end if
end sub

sub onEpisodeSelected()
    playEpisode(m.eps.itemSelected)
end sub

sub playEpisode(idx as Dynamic)
    if idx = invalid or idx < 0 or idx >= m.episodes.Count() then return
    e = m.episodes[idx]
    atPos = 0
    prog = ProgressLoad()[AnyToStr(currentItem().id)]
    if prog <> invalid and AnyToStr(prog.episodeId) = AnyToStr(e.id) then atPos = AnyToNum(prog.position)
    requestPlay(e, atPos)
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.pad.visible then return padKey(key)
    if key = "back" then
        m.top.close = true
        return true
    end if
    if m.area = "eps" then
        if key = "OK" or key = "play" then
            playEpisode(m.eps.itemFocused)
        else if key = "left" then
            m.area = "buttons"
            m.top.setFocus(true)
            renderButtons()
        end if
        return true
    end if
    if m.area = "extra" then
        if key = "up" then
            m.area = "buttons"
        else if key = "left" then
            if m.extraIndex > 0 then m.extraIndex = m.extraIndex - 1
        else if key = "right" then
            if m.extraIndex < m.extra.Count() - 1 then
                m.extraIndex = m.extraIndex + 1
            else if m.episodes.Count() > 0 then
                m.area = "eps"
                m.eps.setFocus(true)
            end if
        else if key = "OK" then
            doExtra()
        end if
        renderButtons()
        return true
    end if
    if key = "down" then
        if m.extra.Count() > 0 then m.area = "extra"
        renderButtons()
    else if key = "left" then
        if m.btnIndex > 0 then m.btnIndex = m.btnIndex - 1
        renderButtons()
    else if key = "right" then
        if m.btnIndex < m.buttons.Count() - 1 then
            m.btnIndex = m.btnIndex + 1
        else if m.episodes.Count() > 0 then
            m.area = "eps"
            m.eps.setFocus(true)
        end if
        renderButtons()
    else if key = "OK" or key = "play" then
        doAction()
    end if
    return true
end function

' Trailer+ rows screen. Cards come from GET /api/trailers/rows. OK on a current trailer asks the CDN
' to open it in the YouTube app on this Roku (ECP); OK on a classic plays it here, then that channel
' carries on. The options key (✱) toggles Want to see.
sub init()
    m.rows = m.top.findNode("rows")
    m.status = m.top.findNode("status")
    m.heroBg = m.top.findNode("heroBg")
    m.heroTitle = m.top.findNode("heroTitle")
    m.heroMeta = m.top.findNode("heroMeta")
    m.heroGenres = m.top.findNode("heroGenres")
    m.heroSyn = m.top.findNode("heroSyn")
    m.kicker = m.top.findNode("kicker")
    m.okText = m.top.findNode("okText")
    m.wantText = m.top.findNode("wantText")
    m.wantBg = m.top.findNode("wantBg")
    m.okBg = m.top.findNode("okBg")
    m.okIcon = m.top.findNode("okIcon")
    m.wantBtn = m.top.findNode("wantBtn")
    m.wantIcon = m.top.findNode("wantIcon")
    m.note = m.top.findNode("note")
    SetFont(m.heroTitle, 40, true)
    SetFont(m.heroMeta, 17, true)
    SetFont(m.heroGenres, 16)
    SetFont(m.heroSyn, 16)
    SetFont(m.kicker, 13, true)
    SetFont(m.status, 18)
    SetFont(m.note, 15)
    SetFont(m.okText, 16, true)
    SetFont(m.wantText, 16)
    m.rows.rowLabelFont = "font:MediumBoldSystemFont"
    m.rows.rowLabelFont.size = 19
    m.rows.observeField("rowItemFocused", "onItemFocused")
    m.rows.observeField("rowItemSelected", "onItemSelected")
    m.data = invalid
    m.loading = false
    m.wantFocus = false
    m.restore = invalid
    m.tasks = []
    m.handMode = ""              ' "" | "hand" (hand-off card) | "sim" (simulator preview)
    m.clock = CreateObject("roTimespan")
    for each id in ["hKicker", "simChip", "simTime", "simHint"]
        SetFont(m.top.findNode(id), 13, true)
    end for
    SetFont(m.top.findNode("hTitle"), 30, true)
    SetFont(m.top.findNode("hSub"), 19, true)
    SetFont(m.top.findNode("hLink"), 15)
    SetFont(m.top.findNode("hHint"), 13, true)
    SetFont(m.top.findNode("simNote"), 15)
    SetFont(m.top.findNode("simTitle"), 32, true)
    SetFont(m.top.findNode("simMeta"), 16)
    m.handTick = m.top.findNode("handTick")
    m.handTick.observeField("fire", "onHandTick")
    m.simTick = m.top.findNode("simTick")
    m.simTick.observeField("fire", "onSimTick")
    m.simDelay = m.top.findNode("simDelay")
    m.simDelay.observeField("fire", "startSim")
    m.simAnim = m.top.findNode("simAnim")
    m.simAnim.observeField("state", "onSimAnim")
end sub

sub onShow(params as Dynamic)
    if m.data = invalid or (params <> invalid and params.refresh = true) then load()
end sub

sub focusIn(params as Dynamic)
    m.wantFocus = true
    if m.handMode <> "" then
        m.top.findNode("keyTrap").setFocus(true)
        return
    end if
    if m.rows.content <> invalid and m.rows.content.getChildCount() > 0 then
        m.rows.setFocus(true)
    else
        m.top.setFocus(true)
    end if
end sub

sub load()
    if m.loading then return
    m.loading = true
    if m.data = invalid then m.status.text = "Loading trailers…"
    m.task = ApiGet("/api/trailers/rows", "onRows", { viewer: AnyToStr(m.global.viewerId) })
end sub

sub onRows(ev as Object)
    m.loading = false
    r = ev.getData()
    if r = invalid or r.error <> invalid or r.rows = invalid then
        if m.data = invalid then m.status.text = "Couldn't reach the NEXUS CDN. Press OK to try again."
        return
    end if
    if r.rows.Count() = 0 then
        m.status.text = "No trailers yet. Fetch them in the CDN admin (Trailer+ tab)."
        return
    end if
    m.data = r
    m.status.visible = false
    build()
end sub

sub build()
    keep = m.restore
    if keep = invalid and m.rows.content <> invalid then keep = focusKey()
    m.restore = invalid
    root = CreateObject("roSGNode", "ContentNode")
    m.cards = []
    m.classicChannels = []
    seenCh = {}
    for each r in m.data.rows
        row = root.createChild("ContentNode")
        row.title = AnyToStr(r.title)
        row.addFields({ rowId: AnyToStr(r.id) })
        list = []
        for each c in r.items
            n = row.createChild("ContentNode")
            n.title = AnyToStr(c.title)
            n.HDPosterUrl = AnyToStr(c.thumb)
            n.addFields({ length: AnyToNum(c.duration), want: (c.want = true), classicItem: "" })
            if c.classic <> invalid then
                n.classicItem = AnyToStr(c.classic.item)
                ch = AnyToStr(c.classic.channel)
                if not seenCh.DoesExist(ch) then
                    seenCh[ch] = true
                    m.classicChannels.Push(ch)
                end if
            end if
            list.Push(c)
        end for
        m.cards.Push(list)
    end for
    m.rows.content = root
    showHero(m.data.hero, "MOST-WATCHED NEW TRAILER")
    ' keep the viewer on the same card (rows move when Want to see appears or empties)
    if keep <> invalid then
        for ri = 0 to m.data.rows.Count() - 1
            if AnyToStr(m.data.rows[ri].id) = keep.row then
                ci = 0
                for k = 0 to m.cards[ri].Count() - 1
                    if AnyToStr(m.cards[ri][k].key) = keep.key then ci = k
                end for
                m.rows.jumpToRowItem = [ri, ci]
            end if
        end for
    end if
    if m.wantFocus and m.handMode = "" then m.rows.setFocus(true)    ' a reload never takes focus from a hand-off
end sub

function focusKey() as Dynamic
    f = m.rows.rowItemFocused
    c = cardAt(f)
    if c = invalid then return invalid
    return { row: AnyToStr(m.data.rows[f[0]].id), key: AnyToStr(c.key) }
end function

function cardAt(f as Dynamic) as Dynamic
    if f = invalid or m.cards = invalid or f.Count() < 2 then return invalid
    if f[0] < 0 or f[0] >= m.cards.Count() then return invalid
    if f[1] < 0 or f[1] >= m.cards[f[0]].Count() then return invalid
    return m.cards[f[0]][f[1]]
end function

sub onItemFocused()
    f = m.rows.rowItemFocused
    c = cardAt(f)
    if c = invalid then return
    showHero(c, UCase(AnyToStr(m.data.rows[f[0]].title)))
end sub

sub showHero(c as Dynamic, kicker as String)
    if c = invalid then return
    m.hero = c
    m.top.findNode("chips").visible = true
    m.kicker.text = kicker
    m.heroTitle.text = AnyToStr(c.title)
    meta = AnyToStr(c.label)
    if AnyToNum(c.duration) > 0 then meta = meta + "   ·   " + FmtTime(c.duration)
    m.heroMeta.text = meta
    m.heroGenres.text = JoinArr(c.genres, "  ·  ")
    syn = AnyToStr(c.synopsis)
    m.heroSyn.text = syn
    chipsY = 182
    if syn <> "" then chipsY = 220                    ' two lines of synopsis above the buttons
    m.top.findNode("chips").translation = [40, chipsY]
    m.note.translation = [40, chipsY + 44]
    if m.heroBg.uri <> AnyToStr(c.thumb) then m.heroBg.uri = AnyToStr(c.thumb)
    m.note.text = ""
    if c.classic <> invalid then
        m.okText.text = "Play here"
        m.okIcon.uri = "pkg:/images/glyph-play.png"
        m.wantBtn.visible = false
    else
        m.okText.text = "Watch in YouTube"
        m.okIcon.uri = "pkg:/images/glyph-yt.png"
        m.wantBtn.visible = true
        m.wantText.text = "Want to see"
        if c.want = true then                 ' marked: filled bookmark, ochre outline
            m.wantIcon.uri = "pkg:/images/glyph-bookmark-on.png"
            m.wantIcon.blendColor = "0xC8A45CFF"
            m.wantBg.blendColor = "0xC8A45CFF"
            m.wantText.color = "0xC8A45CFF"
            m.top.findNode("wantStar").blendColor = "0xC8A45CFF"
        else
            m.wantIcon.uri = "pkg:/images/glyph-bookmark.png"
            m.wantIcon.blendColor = "0xE8DFCFFF"
            m.wantBg.blendColor = "0x8A806EFF"
            m.wantText.color = "0xE8DFCFFF"
            m.top.findNode("wantStar").blendColor = "0xE8DFCFFF"
        end if
    end if
    layoutButtons()
end sub

' each button hugs its label: icon, 8 px, text, 14 px
sub layoutButtons()
    okW = textWidth(m.okText) + 36 + 14
    m.okBg.width = okW
    m.wantBtn.translation = [okW + 10, 0]
    tw = textWidth(m.wantText)
    m.top.findNode("wantStar").translation = [34 + tw + 9, 11]       ' ✱ drawn as an image: the Roku font has no glyph for it
    m.wantBg.width = 34 + tw + 9 + 12 + 14
end sub

function textWidth(lbl as Object) as Float
    lbl.width = 0
    w = lbl.boundingRect().width
    if w <= 0 then w = Len(lbl.text) * 8.5
    return w
end function

sub onItemSelected()
    if m.handMode <> "" then return
    f = m.rows.rowItemSelected
    c = cardAt(f)
    if c = invalid then return
    if c.classic <> invalid then
        ids = m.classicChannels
        idx = 0
        for i = 0 to ids.Count() - 1
            if ids[i] = AnyToStr(c.classic.channel) then idx = i
        end for
        m.top.selected = { id: AnyToStr(c.classic.channel), type: "fast", title: AnyToStr(c.title), channels: ids,
                           index: idx, api: "/api/trailers", section: "Trailer+", startItem: AnyToStr(c.classic.item) }
        return
    end if
    showHandoff(c)
end sub

' ---------- YouTube hand-off (works like Discover > Where to watch: the CDN sends Roku ECP to this Roku)
sub showHandoff(c as Object)
    m.handCard = c
    m.top.findNode("hThumb").uri = AnyToStr(c.thumb)
    m.top.findNode("hTitle").text = AnyToStr(c.title)
    m.top.findNode("hHint").text = "BACK  RETURNS TO TRAILER+"
    m.top.findNode("hand").visible = true
    setNavVisible(false)                 ' the side menu is drawn above the views: hide it under the full-screen card
    m.handMode = "hand"
    m.enteredAt = m.clock.TotalMilliseconds()
    m.top.findNode("keyTrap").setFocus(true)
    sendOpen("open")
end sub

sub sendOpen(action as String)
    m.installOffer = false
    m.handDone = false
    m.progress = 0
    m.top.findNode("hSub").text = "Opening in YouTube…"
    if action = "install" then m.top.findNode("hSub").text = "Opening the Channel Store…"
    m.top.findNode("hLink").text = "Asking the Roku to switch channels…"
    m.top.findNode("hBar").width = 0
    m.handTick.control = "start"
    t = ApiPost("/api/trailers/open", { viewer: AnyToStr(m.global.viewerId), key: AnyToStr(m.handCard.key),
                                       ip: DeviceIp(), action: action })
    t.observeField("response", "onOpened")
    keepTask(t)
end sub

function DeviceIp() as String
    ips = CreateObject("roDeviceInfo").GetIPAddrs()
    if ips <> invalid then
        for each k in ips
            return AnyToStr(ips[k])
        end for
    end if
    return ""
end function

sub onHandTick()
    m.progress = m.progress + 0.02
    if m.progress > 0.9 then m.progress = 0.9            ' the CDN's answer fills the bar
    m.top.findNode("hBar").width = Int(420 * m.progress)
end sub

sub onOpened(ev as Object)
    if m.handMode <> "hand" then return
    r = ev.getData()
    m.handDone = true
    m.handTick.control = "stop"
    sb = m.top.findNode("hSub")
    lk = m.top.findNode("hLink")
    if r = invalid then r = { ok: false, error: "No answer from the NEXUS CDN" }
    if r.ok = true then
        m.top.findNode("hBar").width = 420
        sb.text = AnyToStr(r.message)
        if r.method = "install" then
            lk.text = "Add YouTube, then choose the trailer again to watch it there."
        else
            lk.text = "Deep link sent: YouTube opens on this trailer. NEXUS closes while you watch; reopen it from Home."
        end if
        return
    end if
    if r.simulator = true then                          ' acted out instead: see startSim
        m.top.findNode("hBar").width = 420
        sb.text = "Opening in YouTube…"
        lk.text = "Simulator: showing what your Roku would do."
        m.simDelay.control = "start"
        return
    end if
    m.top.findNode("hBar").width = 0
    sb.text = AnyToStr(r.error)
    if r.notInstalled = true then
        m.installOffer = true
        lk.text = "Press OK to open YouTube in the Roku Channel Store."
        m.top.findNode("hHint").text = "OK  CHANNEL STORE     ·     BACK  CANCEL"
    else
        lk.text = "Watch it on the web: youtube.com/watch?v=" + AnyToStr(r.videoId)
    end if
end sub

' ---------- simulator only: black, the red play mark, then a mock player running for the trailer's length
sub startSim()
    if m.handMode <> "hand" then return
    c = m.handCard
    m.handMode = "sim"
    m.simLen = AnyToNum(c.duration)
    if m.simLen <= 0 then m.simLen = 150
    m.simPos = 0
    m.simPaused = false
    m.top.findNode("simThumb").uri = AnyToStr(c.thumb)
    m.top.findNode("simTitle").text = AnyToStr(c.title)
    m.top.findNode("simMeta").text = AnyToStr(c.label) + "   ·   " + JoinArr(c.genres, "  ·  ")
    m.top.findNode("simPlay").opacity = 0
    m.top.findNode("simPlayer").opacity = 0
    renderSim()
    m.top.findNode("sim").visible = true
    m.simAnim.control = "start"
end sub

sub onSimAnim()
    if m.simAnim.state = "stopped" and m.handMode = "sim" then
        m.top.findNode("hand").visible = false
        m.simTick.control = "start"
    end if
end sub

sub onSimTick()
    if m.simPaused then return
    m.simPos = m.simPos + 0.25
    if m.simPos >= m.simLen then
        m.simPos = m.simLen
        m.simTick.control = "stop"
        m.top.findNode("simHint").text = "TRAILER ENDED     ·     OK OR BACK  RETURNS TO TRAILER+"
    end if
    renderSim()
end sub

sub renderSim()
    w = Int(1184 * m.simPos / m.simLen)
    m.top.findNode("simBar").width = w
    m.top.findNode("simDot").translation = [42 + w, 656]
    m.top.findNode("simTime").text = FmtTime(m.simPos) + " / " + FmtTime(m.simLen)
    if m.simPos < m.simLen then m.top.findNode("simHint").text = "OK  PAUSE     ·     BACK  RETURNS TO TRAILER+"
end sub

sub closeHandoff()
    m.handTick.control = "stop"
    m.simTick.control = "stop"
    m.simDelay.control = "stop"
    m.simAnim.control = "stop"
    m.handMode = ""
    m.installOffer = false
    m.top.findNode("hand").visible = false
    m.top.findNode("sim").visible = false
    m.top.findNode("sim").opacity = 0
    setNavVisible(true)
    m.rows.setFocus(true)
end sub

sub setNavVisible(on as Boolean)
    nav = m.top.getScene().findNode("nav")
    if nav <> invalid then nav.visible = on
end sub

sub toggleWant()
    f = m.rows.rowItemFocused
    c = cardAt(f)
    if c = invalid or c.classic <> invalid then return
    wantOn = not (c.want = true)
    t = ApiPost("/api/trailers/want", { viewer: AnyToStr(m.global.viewerId), key: AnyToStr(c.key), want: wantOn })
    t.observeField("response", "onWantSaved")
    keepTask(t)
    ' update every card of this trailer right away (it can sit in several rows)
    root = m.rows.content
    for ri = 0 to m.cards.Count() - 1
        for ci = 0 to m.cards[ri].Count() - 1
            if AnyToStr(m.cards[ri][ci].key) = AnyToStr(c.key) then
                m.cards[ri][ci].want = wantOn
                root.getChild(ri).getChild(ci).want = wantOn
            end if
        end for
    end for
    showHero(c, m.kicker.text)
    m.restore = { row: AnyToStr(m.data.rows[f[0]].id), key: AnyToStr(c.key) }
end sub

sub onWantSaved(ev as Object)
    load()                         ' the Want to see row appears, grows or empties
end sub

sub keepTask(t as Object)
    m.tasks.Push(t)
    if m.tasks.Count() > 8 then m.tasks.Shift()
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if m.handMode = "sim" then
        if key = "back" or (key = "OK" and m.simPos >= m.simLen) then
            closeHandoff()
        else if key = "OK" or key = "play" then
            m.simPaused = not m.simPaused
            if m.simPaused then
                m.top.findNode("simPlay").opacity = 1
                m.top.findNode("simHint").text = "OK  PLAY     ·     BACK  RETURNS TO TRAILER+"
            else
                m.top.findNode("simPlay").opacity = 0
                renderSim()
            end if
        end if
        return true
    end if
    if m.handMode = "hand" then
        if key = "OK" and m.installOffer = true then
            m.top.findNode("hHint").text = "BACK  RETURNS TO TRAILER+"
            sendOpen("install")
        else if key = "back" or key = "left" or (key = "OK" and m.handDone = true and m.clock.TotalMilliseconds() - m.enteredAt > 350) then
            closeHandoff()
        end if
        return true
    end if
    if key = "OK" and m.data = invalid then
        load()
        return true
    end if
    if key = "options" and m.data <> invalid then
        toggleWant()
        return true
    end if
    return false
end function

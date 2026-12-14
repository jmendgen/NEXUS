' Memory Match: a 4 x 4 grid of face-down cards. Turn two; a pair stays face up, two different cards turn back
' after a moment. All 8 pairs found ends the round; the fewest moves is the profile's best.

sub init()
    m.N = 4
    m.STEP = 134                                  ' card 120 + gap 14
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    for each id in ["movesHead", "pairsHead", "bestHead"]
        SetFont(m.top.findNode(id), 13, true)
    end for
    for each id in ["moves", "pairs", "best"]
        SetFont(m.top.findNode(id), 30, true)
    end for
    SetFont(m.top.findNode("help"), 15)
    SetFont(m.top.findNode("msgTitle"), 28, true)
    SetFont(m.top.findNode("msgText"), 17)
    m.pics = ["planet", "rocket", "star", "moon", "plane", "house", "heart", "fish"]
    m.ring = m.top.findNode("ring")
    m.msg = m.top.findNode("msg")
    m.backTimer = m.top.findNode("back")
    m.backTimer.observeField("fire", "onTurnBack")

    holder = m.top.findNode("cards")
    m.cards = []
    for i = 0 to m.N * m.N - 1
        g = holder.createChild("Group")
        g.translation = [(i MOD m.N) * m.STEP, (i \ m.N) * m.STEP]
        back = g.createChild("Group")
        b = back.createChild("Poster")
        b.uri = "pkg:/images/game-card.png"
        b.width = 120
        b.height = 120
        b.blendColor = "0x3F6FA8FF"
        p = back.createChild("Poster")
        p.uri = "pkg:/images/memory-back.png"
        p.width = 120
        p.height = 120
        p.blendColor = "0x5B8CC4FF"
        face = g.createChild("Group")
        face.visible = false
        f = face.createChild("Poster")
        f.uri = "pkg:/images/game-card.png"
        f.width = 120
        f.height = 120
        f.blendColor = "0xEEF0F4FF"
        pic = face.createChild("Poster")
        pic.width = 80
        pic.height = 80
        pic.translation = [20, 20]
        m.cards.Push({ group: g, back: back, face: face, pic: pic })
    end for
    GameSfxLoad(["tick", "flip", "match", "miss", "win", "start"])
    m.sel = 0
    m.best = 0
    deal()
end sub

sub onShow(params as Dynamic)
    m.best = GameBest("memory")
    showBest()
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
end sub

sub showBest()
    if m.best > 0 then m.top.findNode("best").text = StrI(m.best).Trim() else m.top.findNode("best").text = "-"
end sub

' shuffle the 8 pairs and lay every card face down
sub deal()
    deck = []
    for k = 0 to 7
        deck.Push(k)
        deck.Push(k)
    end for
    for i = deck.Count() - 1 to 1 step -1
        j = Rnd(i + 1) - 1
        t = deck[i]
        deck[i] = deck[j]
        deck[j] = t
    end for
    m.deck = deck
    m.up = []
    m.done = []
    for i = 0 to deck.Count() - 1
        m.up.Push(false)
        m.done.Push(false)
        c = m.cards[i]
        c.pic.uri = "pkg:/images/memory-" + m.pics[deck[i]] + ".png"
        c.pic.opacity = 1
        c.face.visible = false
        c.back.visible = true
    end for
    m.first = -1
    m.second = -1
    m.busy = false
    m.moves = 0
    m.pairs = 0
    m.over = false
    m.msg.visible = false
    stats()
    placeRing()
end sub

sub stats()
    m.top.findNode("moves").text = StrI(m.moves).Trim()
    m.top.findNode("pairs").text = StrI(m.pairs).Trim() + " / 8"
end sub

sub placeRing()
    m.ring.translation = [360 + (m.sel MOD m.N) * m.STEP - 6, 96 + (m.sel \ m.N) * m.STEP - 6]
end sub

sub showCard(i as Integer, up as Boolean)
    m.up[i] = up
    m.cards[i].face.visible = up
    m.cards[i].back.visible = not up
end sub

sub turnOver(i as Integer)
    if m.busy or m.done[i] or m.up[i] then return
    showCard(i, true)
    GameSfx("flip")
    if m.first < 0 then
        m.first = i
        return
    end if
    m.second = i
    m.moves = m.moves + 1
    if m.deck[m.first] = m.deck[m.second] then
        m.done[m.first] = true
        m.done[m.second] = true
        m.cards[m.first].pic.opacity = 0.55          ' found pairs fade back a little
        m.cards[m.second].pic.opacity = 0.55
        m.pairs = m.pairs + 1
        m.first = -1
        m.second = -1
        stats()
        if m.pairs = 8 then win() else GameSfx("match")
    else
        stats()
        GameSfx("miss")
        m.busy = true
        m.backTimer.control = "start"
    end if
end sub

sub onTurnBack()
    m.backTimer.control = "stop"
    if m.first >= 0 then showCard(m.first, false)
    if m.second >= 0 then showCard(m.second, false)
    m.first = -1
    m.second = -1
    m.busy = false
end sub

sub win()
    m.over = true
    GameSfx("win")
    t = "All pairs in " + StrI(m.moves).Trim() + " moves.  Press OK to play again"
    if m.best = 0 or m.moves < m.best then
        m.best = m.moves
        SetGameBest("memory", m.best)
        showBest()
        t = "New best: " + StrI(m.moves).Trim() + " moves!  Press OK to play again"
    end if
    m.top.findNode("msgTitle").text = "Well done!"
    m.top.findNode("msgText").text = t
    m.msg.visible = true
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if key = "options" then return false              ' * : sound on / off, handled by the Games menu
    if not press then return false
    if key = "back" then return false                ' the Games menu closes the game
    if m.over then
        if key = "OK" or key = "play" then
            deal()
            GameSfx("start")
            return true
        end if
        return false
    end if
    col = m.sel MOD m.N
    row = m.sel \ m.N
    if key = "left" then
        if col = 0 then return false                 ' first column: on to the side bar
        m.sel = m.sel - 1
    else if key = "right" and col < m.N - 1 then
        m.sel = m.sel + 1
    else if key = "up" and row > 0 then
        m.sel = m.sel - m.N
    else if key = "down" and row < m.N - 1 then
        m.sel = m.sel + m.N
    else if key = "OK" then
        if m.busy then onTurnBack()                  ' OK straight away: don't make small players wait
        turnOver(m.sel)
        return true
    else
        return (key = "right" or key = "up" or key = "down")
    end if
    placeRing()
    GameSfx("tick")
    return true
end function

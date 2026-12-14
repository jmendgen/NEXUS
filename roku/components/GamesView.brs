' Kids Games menu: three cards (Stack Up, Memory Match, Bunny Hop) with each profile's best score.
' Keys a game does not use (BACK, LEFT on its edge) come up here: BACK closes the game, the rest go on to MainScene.

sub init()
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("hint"), 14, true)
    SetFont(m.top.findNode("sound"), 14, true)
    GameSfxLoad(["tick", "select"])
    showSound()
    m.ring = m.top.findNode("ring")
    m.hub = m.top.findNode("hub")
    m.games = [
        { id: "stack", name: "Stack Up", text: "Turn the falling blocks and fill rows to clear them", best: "BEST SCORE" },
        { id: "memory", name: "Memory Match", text: "Turn the cards over and find all eight pairs", best: "FEWEST MOVES" },
        { id: "hop", name: "Bunny Hop", text: "Hop over the road and ride the logs home", best: "BEST SCORE" }
    ]
    holder = m.top.findNode("cards")
    m.bestLabels = []
    for i = 0 to m.games.Count() - 1
        gm = m.games[i]
        g = holder.createChild("Group")
        g.translation = [i * 300, 0]
        bg = g.createChild("Poster")
        bg.uri = "pkg:/images/game-hub-card.png"
        bg.width = 260
        bg.height = 330
        bg.blendColor = "0x1F2B3AFF"
        pv = g.createChild("Poster")
        pv.uri = "pkg:/images/game-prev-" + gm.id + ".png"
        pv.width = 200
        pv.height = 150
        pv.translation = [30, 24]
        nm = g.createChild("Label")
        nm.text = gm.name
        nm.translation = [24, 190]
        nm.width = 212
        nm.color = "0xE8DFCFFF"
        SetFont(nm, 24, true)
        tx = g.createChild("Label")
        tx.text = gm.text
        tx.translation = [24, 226]
        tx.width = 212
        tx.height = 50
        tx.wrap = true
        tx.maxLines = 2
        tx.color = "0x9DB2C8FF"
        SetFont(tx, 15)
        bl = g.createChild("Label")
        bl.translation = [24, 290]
        bl.width = 212
        bl.color = "0xF2C14EFF"
        SetFont(bl, 13, true)
        m.bestLabels.Push(bl)
        m.games[i].node = m.top.findNode(gm.id)
    end for
    m.sel = 0
    m.open = invalid
    placeRing()
end sub

sub onShow(params as Dynamic)
    for i = 0 to m.games.Count() - 1
        gm = m.games[i]
        gm.node.callFunc("onShow", {})
        b = GameBest(gm.id)
        if b > 0 then m.bestLabels[i].text = gm.best + "  " + StrI(b).Trim() else m.bestLabels[i].text = "NEW"
    end for
end sub

sub focusIn(params as Dynamic)
    if m.open <> invalid then
        m.open.callFunc("focusIn", {})
    else
        m.hub.setFocus(true)                     ' the menu group (focusing m.top would leave focus on the closed game)
    end if
end sub

sub showSound()
    lb = m.top.findNode("sound")
    if GameSoundOn() then
        lb.text = "SOUND ON   ·   * TO TURN OFF"
        lb.color = "0xE8DFCFFF"
    else
        lb.text = "SOUND OFF   ·   * TO TURN ON"
        lb.color = "0x7F9AB5FF"
    end if
end sub

sub placeRing()
    m.ring.translation = [60 + m.sel * 300 - 4, 170 - 4]
end sub

sub openGame(i as Integer)
    m.open = m.games[i].node
    m.hub.visible = false
    m.open.visible = true
    m.open.callFunc("focusIn", {})
end sub

sub closeGame()
    m.open.visible = false
    m.open = invalid
    m.hub.visible = true
    m.hub.setFocus(true)                     ' the menu group (focusing m.top would leave focus on the closed game)
    onShow({})                                       ' fresh best scores on the cards
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if key = "options" then                          ' * : sound on / off, in the menu or during a game
        SetGameSound(not GameSoundOn())
        showSound()
        GameSfx("select")                            ' heard only when it has just been turned on
        return true
    end if
    if m.open <> invalid then
        if key = "back" then
            closeGame()
            return true
        end if
        return false
    end if
    if key = "left" and m.sel > 0 then
        m.sel = m.sel - 1
        placeRing()
        GameSfx("tick")
        return true
    else if key = "right" then
        if m.sel < m.games.Count() - 1 then
            m.sel = m.sel + 1
            placeRing()
            GameSfx("tick")
        end if
        return true
    else if key = "OK" then
        GameSfx("select")
        openGame(m.sel)
        return true
    end if
    return false
end function

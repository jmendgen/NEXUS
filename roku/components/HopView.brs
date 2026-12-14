' Bunny Hop: rows 0 (burrows), 1-5 river, 6 grass, 7-11 road, 12 start. Each arrow press is one hop.
' Lanes slide continuously (a 30 fps timer, timed with roTimespan); the bunny rides logs and lily pads, a car or
' the water costs a life. Four burrows filled -> next level, a little faster. States: ready, play, pause, ouch,
' level, over. Kid-friendly: slow lanes, 5 lives, no timer, and hopping into the hedge simply doesn't happen.

sub init()
    m.C = 44
    m.W = 572
    m.SPAN = 748                                   ' lane loop: board width + the longest object (176)
    for each id in ["head"]
        SetFont(m.top.findNode(id), 34, true)
    end for
    SetFont(m.top.findNode("sub"), 13, true)
    for each id in ["scoreHead", "livesHead", "levelHead", "bestHead"]
        SetFont(m.top.findNode(id), 13, true)
    end for
    for each id in ["score", "level", "best"]
        SetFont(m.top.findNode(id), 30, true)
    end for
    SetFont(m.top.findNode("help"), 15)
    SetFont(m.top.findNode("msgTitle"), 28, true)
    SetFont(m.top.findNode("msgText"), 17)
    m.msg = m.top.findNode("msg")
    m.bunny = m.top.findNode("bunny")
    m.ouch = m.top.findNode("ouch")
    m.homeCols = [1, 4, 8, 11]

    ' lanes: row, what, how many, speed (px/s; minus = to the left), tints for vehicles
    m.lanes = [
        { row: 1, kind: "log3", len: 3, n: 3, v: 36 },
        { row: 2, kind: "pads", len: 2, n: 3, v: -48 },
        { row: 3, kind: "log4", len: 4, n: 2, v: 28 },
        { row: 4, kind: "log2", len: 2, n: 3, v: -40 },
        { row: 5, kind: "log3", len: 3, n: 3, v: 44 },
        { row: 7, kind: "truck", len: 2, n: 2, v: -34, tints: ["0xF2C14EFF", "0xF2994AFF"] },
        { row: 8, kind: "car", len: 1, n: 3, v: 54, tints: ["0xE8645AFF", "0xA77BD6FF", "0x4FB3D9FF"] },
        { row: 9, kind: "car", len: 1, n: 3, v: -44, tints: ["0x4FB3D9FF", "0x6CC56CFF", "0xF2C14EFF"] },
        { row: 10, kind: "truck", len: 2, n: 2, v: 30, tints: ["0xA77BD6FF", "0x6CC56CFF"] },
        { row: 11, kind: "car", len: 1, n: 2, v: -60, tints: ["0x6CC56CFF", "0xE8645AFF"] }
    ]
    holder = m.top.findNode("lanes")
    m.laneAt = {}
    for each ln in m.lanes
        ln.shift = 0.0
        ln.river = (ln.row <= 5)
        ln.items = []
        for i = 0 to ln.n - 1
            p = holder.createChild("Poster")
            p.width = ln.len * m.C
            p.height = m.C
            if ln.river then
                p.uri = "pkg:/images/hop-" + ln.kind + ".png"
            else
                dirn = "r"
                if ln.v < 0 then dirn = "l"
                p.uri = "pkg:/images/hop-" + ln.kind + "-" + dirn + ".png"
                p.blendColor = ln.tints[i MOD ln.tints.Count()]
            end if
            ' spread out evenly, with a small per-lane offset so the lanes don't line up
            ln.items.Push({ node: p, base: i * m.SPAN / ln.n + ln.row * 37, x: 0.0 })
        end for
        m.laneAt[StrI(ln.row).Trim()] = ln
    end for

    homes = m.top.findNode("homes")
    m.homeNodes = []
    for each c in m.homeCols
        h = homes.createChild("Poster")
        h.uri = "pkg:/images/hop-bunny.png"
        h.width = m.C
        h.height = m.C
        h.translation = [c * m.C, 0]
        h.visible = false
        m.homeNodes.Push(h)
    end for
    lv = m.top.findNode("lives")
    m.lifeNodes = []
    for i = 0 to 4
        h = lv.createChild("Poster")
        h.uri = "pkg:/images/hop-bunny.png"
        h.width = 30
        h.height = 30
        h.translation = [i * 34, 0]
        m.lifeNodes.Push(h)
    end for

    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire", "onTick")
    m.wait = m.top.findNode("wait")
    m.wait.observeField("fire", "onWait")
    m.clock = CreateObject("roTimespan")
    m.top.observeField("focusedChild", "onFocusChange")
    GameSfxLoad(["hop", "splash", "bonk", "home", "level", "start", "pause", "over"])

    m.best = 0
    newGame()
    m.state = "ready"
    placeLanes()
    showMsg("Bunny Hop", "Hop home to the burrows.  Press OK to start")
end sub

sub onShow(params as Dynamic)
    m.best = GameBest("hop")
    m.top.findNode("best").text = StrI(m.best).Trim()
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
end sub

sub onFocusChange()
    if not m.top.isInFocusChain() and m.state = "play" then pauseGame()
end sub

' ---------- game flow
sub newGame()
    m.score = 0
    m.lives = 5
    m.level = 1
    m.speed = 1.0
    m.filled = [false, false, false, false]
    for each h in m.homeNodes
        h.visible = false
    end for
    stats()
    respawn()
end sub

sub respawn()
    m.bx = 6.0 * m.C
    m.br = 12
    m.maxRow = 12
    m.ouch.visible = false
    m.bunny.visible = true
    drawBunny()
end sub

sub startGame()
    newGame()
    m.state = "play"
    m.msg.visible = false
    GameSfx("start")
    m.clock.Mark()
    m.tick.control = "start"
end sub

sub pauseGame()
    m.state = "pause"
    m.tick.control = "stop"
    GameSfx("pause")
    showMsg("Paused", "Press OK or Play to carry on")
end sub

sub resumeGame()
    m.state = "play"
    m.msg.visible = false
    m.clock.Mark()
    m.tick.control = "start"
end sub

sub gameOver()
    m.state = "over"
    m.tick.control = "stop"
    GameSfx("over")
    t = "Score " + StrI(m.score).Trim() + ".  Press OK to play again"
    if m.score > m.best then
        m.best = m.score
        SetGameBest("hop", m.best)
        m.top.findNode("best").text = StrI(m.best).Trim()
        t = "New best: " + StrI(m.score).Trim() + "!  Press OK to play again"
    end if
    showMsg("Game over", t)
end sub

sub showMsg(title as String, text as String)
    m.top.findNode("msgTitle").text = title
    m.top.findNode("msgText").text = text
    m.msg.visible = true
end sub

sub stats()
    m.top.findNode("score").text = StrI(m.score).Trim()
    m.top.findNode("level").text = StrI(m.level).Trim()
    for i = 0 to 4
        m.lifeNodes[i].visible = (i < m.lives)
    end for
end sub

' ---------- lanes
function wrapPos(v as Float, span as Float) as Float
    return v - span * Int(v / span)
end function

sub placeLanes()
    for each ln in m.lanes
        for each it in ln.items
            it.x = wrapPos(it.base + ln.shift, m.SPAN) - 176
            it.node.translation = [Int(it.x), ln.row * m.C]
        end for
    end for
end sub

sub onTick()
    dt = m.clock.TotalMilliseconds() / 1000.0
    m.clock.Mark()
    if dt > 0.1 then dt = 0.1                       ' after a stall, don't jump
    if m.state <> "play" and m.state <> "ouch" and m.state <> "level" then return
    for each ln in m.lanes
        ln.shift = wrapPos(ln.shift + ln.v * m.speed * dt, m.SPAN)
    end for
    placeLanes()
    if m.state <> "play" then return
    ln = m.laneAt[StrI(m.br).Trim()]
    if ln <> invalid and ln.river then
        under = riding(ln)
        if under then
            m.bx = m.bx + ln.v * m.speed * dt       ' carried along by the log
            if m.bx < -12 or m.bx > m.W - m.C + 12 then
                ouch("splash")
                return
            end if
            drawBunny()
        else
            ouch("splash")
            return
        end if
    end if
    checkRoad()
end sub

function riding(ln as Object) as Boolean
    cx = m.bx + m.C / 2
    for each it in ln.items
        if cx >= it.x + 4 and cx <= it.x + ln.len * m.C - 4 then return true
    end for
    return false
end function

sub checkRoad()
    ln = m.laneAt[StrI(m.br).Trim()]
    if ln = invalid or ln.river then return
    a = m.bx + 9
    b = m.bx + m.C - 9
    for each it in ln.items
        if b > it.x + 4 and a < it.x + ln.len * m.C - 4 then
            ouch("bonk")
            return
        end if
    end for
end sub

sub drawBunny()
    m.bunny.translation = [Int(m.bx), m.br * m.C]
end sub

sub ouch(kind as String)
    m.state = "ouch"
    GameSfx(kind)
    m.bunny.visible = false
    m.ouch.uri = "pkg:/images/hop-" + kind + ".png"
    m.ouch.translation = [Int(m.bx), m.br * m.C]
    m.ouch.visible = true
    m.lives = m.lives - 1
    stats()
    m.wait.duration = 0.8
    m.wait.control = "start"
end sub

sub onWait()
    if m.state = "ouch" then
        if m.lives <= 0 then
            m.ouch.visible = false
            gameOver()
        else
            respawn()
            m.state = "play"
        end if
    else if m.state = "level" then
        m.filled = [false, false, false, false]
        for each h in m.homeNodes
            h.visible = false
        end for
        m.level = m.level + 1
        m.speed = m.speed * 1.15                    ' each level a little quicker
        stats()
        respawn()
        m.state = "play"
    end if
end sub

' ---------- hopping
sub hop(dx as Integer, dy as Integer)
    nr = m.br + dy
    if nr > 12 then return
    if nr = 0 then
        ' into a burrow if the bunny is in front of an empty one; otherwise the hedge stops it
        cx = m.bx + m.C / 2
        for i = 0 to m.homeCols.Count() - 1
            hx = m.homeCols[i] * m.C + m.C / 2
            if not m.filled[i] and Abs(cx - hx) < 24 then
                reachHome(i)
                return
            end if
        end for
        return
    end if
    nx = m.bx + dx * m.C
    if nx < 0 then nx = 0
    if nx > m.W - m.C then nx = m.W - m.C
    if dx <> 0 and nx = m.bx then return
    m.bx = nx
    m.br = nr
    ln = m.laneAt[StrI(nr).Trim()]
    if ln = invalid or not ln.river then m.bx = m.C * Int(m.bx / m.C + 0.5)     ' tidy onto the grid on land
    if nr < m.maxRow then
        m.maxRow = nr
        m.score = m.score + 10
        stats()
    end if
    GameSfx("hop")
    drawBunny()
    if ln <> invalid and ln.river and not riding(ln) then
        ouch("splash")
        return
    end if
    checkRoad()
end sub

sub reachHome(i as Integer)
    m.filled[i] = true
    m.homeNodes[i].visible = true
    m.score = m.score + 100
    allIn = true
    for each f in m.filled
        if not f then allIn = false
    end for
    if allIn then
        m.score = m.score + 500
        stats()
        GameSfx("level")
        m.bunny.visible = false
        m.state = "level"
        m.wait.duration = 1.2
        m.wait.control = "start"
        return
    end if
    stats()
    GameSfx("home")
    respawn()
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if key = "options" then return false              ' * : sound on / off, handled by the Games menu
    if not press then return false
    if key = "back" then
        if m.state = "play" then pauseGame()
        return false                                  ' the Games menu closes the game
    end if
    if m.state = "ready" or m.state = "over" then
        if key = "OK" or key = "play" then
            startGame()
            return true
        end if
        return false
    end if
    if m.state = "pause" then
        if key = "OK" or key = "play" then
            resumeGame()
            return true
        end if
        return false
    end if
    if m.state <> "play" then return true
    if key = "up" then
        hop(0, -1)
    else if key = "down" then
        hop(0, 1)
    else if key = "left" then
        hop(-1, 0)
    else if key = "right" then
        hop(1, 0)
    else if key = "play" then
        pauseGame()
    end if
    return true
end function

' Stack Up: falling blocks for Kids profiles. States: "ready" -> "play" <-> "pause", "clear" (rows flashing), "over".
' The board is 200 cells (row * 10 + col) holding "" or a colour; only cells that change are redrawn.

sub init()
    m.W = 10
    m.H = 20
    m.CELL = 30
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    for each id in ["scoreHead", "linesHead", "levelHead", "bestHead", "nextHead"]
        SetFont(m.top.findNode(id), 13, true)
    end for
    for each id in ["score", "lines", "level", "best"]
        SetFont(m.top.findNode(id), 30, true)
    end for
    SetFont(m.top.findNode("help"), 15)
    SetFont(m.top.findNode("msgTitle"), 26, true)
    SetFont(m.top.findNode("msgText"), 16)
    m.msg = m.top.findNode("msg")

    ' the pieces: cells in a size x size box, turned by (x, y) -> (size - 1 - y, x)
    m.pieces = [
        { size: 4, color: "0x4FB3D9FF", cells: [[0, 1], [1, 1], [2, 1], [3, 1]] },
        { size: 2, color: "0xF2C14EFF", cells: [[0, 0], [1, 0], [0, 1], [1, 1]] },
        { size: 3, color: "0xA77BD6FF", cells: [[1, 0], [0, 1], [1, 1], [2, 1]] },
        { size: 3, color: "0x6CC56CFF", cells: [[1, 0], [2, 0], [0, 1], [1, 1]] },
        { size: 3, color: "0xE8645AFF", cells: [[0, 0], [1, 0], [1, 1], [2, 1]] },
        { size: 3, color: "0x5B86E5FF", cells: [[0, 0], [0, 1], [1, 1], [2, 1]] },
        { size: 3, color: "0xF2994AFF", cells: [[2, 0], [0, 1], [1, 1], [2, 1]] }
    ]

    ' the well: a faint empty grid, then one block per cell on top
    well = m.top.findNode("well")
    m.blocks = []
    for i = 0 to m.W * m.H - 1
        x = (i MOD m.W) * m.CELL
        y = (i \ m.W) * m.CELL
        e = well.createChild("Poster")
        e.uri = "pkg:/images/block-empty.png"
        e.width = m.CELL
        e.height = m.CELL
        e.translation = [x, y]
        e.blendColor = "0x1C2A3AFF"
    end for
    for i = 0 to m.W * m.H - 1
        b = well.createChild("Poster")
        b.uri = "pkg:/images/block-cell.png"
        b.width = m.CELL
        b.height = m.CELL
        b.translation = [(i MOD m.W) * m.CELL, (i \ m.W) * m.CELL]
        b.visible = false
        m.blocks.Push(b)
    end for
    m.shown = []
    for i = 0 to m.W * m.H - 1
        m.shown.Push("")
    end for

    ' next piece preview: 4 x 2 cells of 30 px
    nx = m.top.findNode("next")
    m.nextCells = []
    for i = 0 to 7
        b = nx.createChild("Poster")
        b.uri = "pkg:/images/block-cell.png"
        b.width = 28
        b.height = 28
        b.visible = false
        m.nextCells.Push(b)
    end for

    m.fall = m.top.findNode("fall")
    m.fall.observeField("fire", "onFall")
    m.flash = m.top.findNode("flash")
    m.flash.observeField("fire", "onFlashDone")
    m.rep = m.top.findNode("rep")
    m.rep.observeField("fire", "onRepeat")
    m.repKey = ""
    m.repWait = 0
    m.top.observeField("focusedChild", "onFocusChange")

    GameSfxLoad(["tick", "turn", "land", "drop", "clear", "clear4", "level", "start", "pause", "over"])
    m.state = "ready"
    m.best = 0
    newBoard()
    showMsg("Stack Up", "Fill a row to clear it.  Press OK to start")
end sub

sub onShow(params as Dynamic)
    m.best = LoadBest()
    m.top.findNode("best").text = StrI(m.best).Trim()
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
end sub

' leaving the screen (Back, or Left to the side bar) pauses the game
sub onFocusChange()
    if not m.top.isInFocusChain() and m.state = "play" then pauseGame()
end sub

' ---------- game flow
sub newBoard()
    m.board = []
    for i = 0 to m.W * m.H - 1
        m.board.Push("")
    end for
    m.score = 0
    m.lines = 0
    m.level = 1
    m.bag = []
    m.cur = invalid
    m.nextP = takeFromBag()
    updateStats()
    draw()
    drawNext()
end sub

sub startGame()
    newBoard()
    m.state = "play"
    m.msg.visible = false
    GameSfx("start")
    spawn()
    setSpeed()
    m.fall.control = "start"
end sub

sub pauseGame()
    m.state = "pause"
    m.fall.control = "stop"
    stopRepeat()
    GameSfx("pause")
    showMsg("Paused", "Press OK or Play to carry on")
end sub

sub resumeGame()
    m.state = "play"
    m.msg.visible = false
    m.fall.control = "start"
end sub

sub gameOver()
    m.state = "over"
    m.fall.control = "stop"
    stopRepeat()
    GameSfx("over")
    t = "Score " + StrI(m.score).Trim() + ".  Press OK to play again"
    if m.score > m.best then
        m.best = m.score
        SaveBest(m.best)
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

' a fair shuffle: every piece once per bag of seven
function takeFromBag() as Integer
    if m.bag.Count() = 0 then
        m.bag = [0, 1, 2, 3, 4, 5, 6]
        for i = 6 to 1 step -1
            j = Rnd(i + 1) - 1
            t = m.bag[i]
            m.bag[i] = m.bag[j]
            m.bag[j] = t
        end for
    end if
    return m.bag.Pop()
end function

function cellsFor(p as Integer, rot as Integer) as Object
    pc = m.pieces[p]
    out = []
    for each c in pc.cells
        x = c[0]
        y = c[1]
        for r = 1 to rot
            nx = pc.size - 1 - y
            y = x
            x = nx
        end for
        out.Push([x, y])
    end for
    return out
end function

function fits(p as Integer, rot as Integer, px as Integer, py as Integer) as Boolean
    for each c in cellsFor(p, rot)
        x = px + c[0]
        y = py + c[1]
        if x < 0 or x >= m.W or y >= m.H then return false
        if y >= 0 and m.board[y * m.W + x] <> "" then return false
    end for
    return true
end function

sub spawn()
    p = m.nextP
    m.nextP = takeFromBag()
    x = 3
    if m.pieces[p].size = 2 then x = 4
    m.cur = { p: p, rot: 0, x: x, y: 0 }
    if m.pieces[p].size = 4 then m.cur.y = -1
    drawNext()
    if not fits(p, 0, m.cur.x, m.cur.y) then
        draw()
        gameOver()
        return
    end if
    draw()
end sub

function move(dx as Integer, dy as Integer) as Boolean
    c = m.cur
    if c = invalid then return false
    if fits(c.p, c.rot, c.x + dx, c.y + dy) then
        c.x = c.x + dx
        c.y = c.y + dy
        draw()
        return true
    end if
    return false
end function

' turn clockwise, nudging off the walls when the turn would not fit where it is
sub turn()
    c = m.cur
    if c = invalid then return
    r = (c.rot + 1) MOD 4
    for each dx in [0, -1, 1, -2, 2]
        if fits(c.p, r, c.x + dx, c.y) then
            c.rot = r
            c.x = c.x + dx
            draw()
            GameSfx("turn")
            return
        end if
    end for
end sub

sub onFall()
    if m.state <> "play" then return
    if not move(0, 1) then lockPiece()
end sub

sub hardDrop()
    n = 0
    while move(0, 1)
        n = n + 1
    end while
    m.score = m.score + n * 2
    m.hard = true                                   ' lockPiece plays the drop sound instead of the landing
    lockPiece()
end sub

sub lockPiece()
    c = m.cur
    if c = invalid then return
    col = m.pieces[c.p].color
    for each q in cellsFor(c.p, c.rot)
        y = c.y + q[1]
        if y >= 0 then m.board[y * m.W + c.x + q[0]] = col
    end for
    m.cur = invalid
    if m.hard = true then GameSfx("drop") else GameSfx("land")
    m.hard = false
    ' full rows flash white, then drop away
    m.full = []
    for y = 0 to m.H - 1
        isFull = true
        for x = 0 to m.W - 1
            if m.board[y * m.W + x] = "" then isFull = false
        end for
        if isFull then m.full.Push(y)
    end for
    if m.full.Count() > 0 then
        for each y in m.full
            for x = 0 to m.W - 1
                m.board[y * m.W + x] = "0xFFFFFFFF"
            end for
        end for
        m.state = "clear"
        m.fall.control = "stop"
        if m.full.Count() >= 4 then GameSfx("clear4") else GameSfx("clear")
        draw()
        m.flash.control = "start"
    else
        updateStats()
        spawn()
    end if
end sub

sub onFlashDone()
    if m.state <> "clear" then return
    nb = []
    for i = 0 to m.full.Count() * m.W - 1
        nb.Push("")
    end for
    for y = 0 to m.H - 1
        keep = true
        for each f in m.full
            if f = y then keep = false
        end for
        if keep then
            for x = 0 to m.W - 1
                nb.Push(m.board[y * m.W + x])
            end for
        end if
    end for
    m.board = nb
    n = m.full.Count()
    pts = [0, 100, 300, 500, 800]
    m.score = m.score + pts[n] * m.level
    m.lines = m.lines + n
    lv = 1 + m.lines \ 10
    if lv <> m.level then
        m.level = lv
        setSpeed()
        GameSfx("level")
    end if
    updateStats()
    m.state = "play"
    spawn()
    if m.state = "play" then m.fall.control = "start"
end sub

' gentle for small hands: level 1 drops a row every 0.8 s, quicker each 10 lines, never faster than 0.12 s
sub setSpeed()
    d = 0.8 - (m.level - 1) * 0.07
    if d < 0.12 then d = 0.12
    m.fall.duration = d
end sub

sub updateStats()
    m.top.findNode("score").text = StrI(m.score).Trim()
    m.top.findNode("lines").text = StrI(m.lines).Trim()
    m.top.findNode("level").text = StrI(m.level).Trim()
end sub

' ---------- drawing: board + landing shadow + falling piece
sub draw()
    want = []
    for i = 0 to m.W * m.H - 1
        want.Push(m.board[i])
    end for
    c = m.cur
    if c <> invalid then
        gy = c.y
        while fits(c.p, c.rot, c.x, gy + 1)
            gy = gy + 1
        end while
        col = m.pieces[c.p].color
        cells = cellsFor(c.p, c.rot)
        for each q in cells                       ' where it will land: a faint shadow
            y = gy + q[1]
            if y >= 0 then want[y * m.W + c.x + q[0]] = "g" + col
        end for
        for each q in cells
            y = c.y + q[1]
            if y >= 0 then want[y * m.W + c.x + q[0]] = col
        end for
    end if
    for i = 0 to m.W * m.H - 1
        w = want[i]
        if w <> m.shown[i] then
            b = m.blocks[i]
            if w = "" then
                b.visible = false
            else if Left(w, 1) = "g" then
                b.blendColor = Mid(w, 2)
                b.opacity = 0.25
                b.visible = true
            else
                b.blendColor = w
                b.opacity = 1
                b.visible = true
            end if
            m.shown[i] = w
        end if
    end for
end sub

sub drawNext()
    for each b in m.nextCells
        b.visible = false
    end for
    pc = m.pieces[m.nextP]
    cells = cellsFor(m.nextP, 0)
    ox = Int((4 - pc.size) * 15)
    oy = 0
    if pc.size = 4 then oy = -15                  ' the long piece sits on its middle row
    n = 0
    for each q in cells
        b = m.nextCells[n]
        b.translation = [ox + q[0] * 30, oy + q[1] * 30 + 24]
        b.blendColor = pc.color
        b.visible = true
        n = n + 1
    end for
end sub

' ---------- keys (arrows repeat while held)
function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if key = "options" then return false              ' * : sound on / off, handled by the Games menu
    if not press then
        if key = m.repKey then stopRepeat()
        return (m.state = "play" and (key = "left" or key = "right" or key = "down"))
    end if
    if key = "back" then
        if m.state = "play" then pauseGame()
        return false                                 ' MainScene moves focus to the side bar
    end if
    if m.state = "ready" or m.state = "over" then
        if key = "OK" or key = "play" then
            startGame()
            return true
        end if
        return false                                 ' left still reaches the side bar
    end if
    if m.state = "pause" then
        if key = "OK" or key = "play" then
            resumeGame()
            return true
        end if
        return false
    end if
    if m.state = "clear" then return true
    ' playing
    if key = "left" then
        if move(-1, 0) then GameSfx("tick")
        startRepeat(key)
    else if key = "right" then
        if move(1, 0) then GameSfx("tick")
        startRepeat(key)
    else if key = "down" then
        if move(0, 1) then m.score = m.score + 1
        updateStats()
        startRepeat(key)
    else if key = "OK" or key = "up" then
        turn()
    else if key = "fastforward" then
        hardDrop()
    else if key = "play" then
        pauseGame()
    end if
    return true
end function

sub startRepeat(key as String)
    m.repKey = key
    m.repWait = 3                                    ' about 0.18 s before the key starts repeating
    m.rep.control = "start"
end sub

sub stopRepeat()
    m.repKey = ""
    m.rep.control = "stop"
end sub

sub onRepeat()
    if m.state <> "play" or m.repKey = "" then
        stopRepeat()
        return
    end if
    if m.repWait > 0 then
        m.repWait = m.repWait - 1
        return
    end if
    if m.repKey = "left" then
        if move(-1, 0) then GameSfx("tick")
    else if m.repKey = "right" then
        if move(1, 0) then GameSfx("tick")
    else if m.repKey = "down" then
        if move(0, 1) then
            m.score = m.score + 1
            updateStats()
        end if
    end if
end sub

' ---------- best score, one per profile on this TV
function BestKey() as String
    return "stackBest~" + AnyToStr(m.global.profileId)
end function

function LoadBest() as Integer
    sec = CreateObject("roRegistrySection", "nexus")
    if sec.Exists(BestKey()) then return sec.Read(BestKey()).ToInt()
    return 0
end function

sub SaveBest(v as Integer)
    sec = CreateObject("roRegistrySection", "nexus")
    sec.Write(BestKey(), StrI(v).Trim())
    sec.Flush()
end sub

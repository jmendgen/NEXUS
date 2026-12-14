' The PIN pad shared by screens that ask for the TV's PIN (the CDN checks it; nothing is stored here).
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("padTitle"), 22, true)
    SetFont(m.top.findNode("padError"), 15, true)
    SetFont(m.top.findNode("padHint"), 11, true)
    m.boxes = []
    holder = m.top.findNode("digits")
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
        m.boxes.Push({ bg: bg, lb: lb })
    end for
    m.digits = [0, 0, 0, 0]
    m.at = 0
end sub

sub open(params as Dynamic)
    m.digits = [0, 0, 0, 0]
    m.at = 0
    m.top.visible = true
    m.top.setFocus(true)
    draw()
end sub

sub close(params as Dynamic)
    closePad()
end sub

sub onTitle()
    m.top.findNode("padTitle").text = m.top.title
end sub

sub onError()
    m.top.findNode("padError").text = m.top.error
    if m.top.error <> "" and m.top.error <> "Checking…" then        ' a wrong PIN: start again
        m.digits = [0, 0, 0, 0]
        m.at = 0
        draw()
    end if
end sub

sub draw()
    for i = 0 to 3
        b = m.boxes[i]
        b.lb.text = m.digits[i].ToStr()
        if i = m.at then
            b.bg.blendColor = m.t.ochre
            b.lb.color = m.t.dark
        else
            b.bg.blendColor = m.t.surfaceHi
            b.lb.color = m.t.text
        end if
    end for
end sub

' Hide and let go of the keys (a hidden pad that keeps focus would swallow every key press)
sub closePad()
    m.top.setFocus(false)
    m.top.visible = false
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
    if not press then return false
    if not m.top.visible then return false
    if key = "back" then
        closePad()
        m.top.cancelled = true
        return true
    else if key = "up" then
        m.digits[m.at] = (m.digits[m.at] + 1) MOD 10
    else if key = "down" then
        m.digits[m.at] = (m.digits[m.at] + 9) MOD 10
    else if key = "left" then
        if m.at > 0 then m.at = m.at - 1
    else if key = "right" then
        if m.at < 3 then m.at = m.at + 1
    else if key = "OK" then
        m.top.error = "Checking…"
        m.top.pin = m.digits[0].ToStr() + m.digits[1].ToStr() + m.digits[2].ToStr() + m.digits[3].ToStr()
        return true
    end if
    draw()
    return true
end function

' Settings: parental controls (rating limit + PIN) for this TV. The CDN stores a salted hash of the PIN
' and enforces the limit on Home, Discover, details, playback and the recommendation agent.
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("head"), 34, true)
    SetFont(m.top.findNode("sub"), 13, true)
    SetFont(m.top.findNode("limitHead"), 13, true)
    SetFont(m.top.findNode("limitInfo"), 16)
    SetFont(m.top.findNode("pinHead"), 13, true)
    SetFont(m.top.findNode("pinInfo"), 15)
    SetFont(m.top.findNode("status"), 16, true)
    SetFont(m.top.findNode("hint"), 13)
    SetFont(m.top.findNode("credits"), 12)
    SetFont(m.top.findNode("padTitle"), 22, true)
    SetFont(m.top.findNode("padError"), 15, true)
    SetFont(m.top.findNode("padHint"), 11, true)
    m.levels = ["G", "PG", "PG-13", "PG-16"]       ' PG-18 is the top rating, so "OFF" covers it
    m.chipLabels = ["OFF", "G", "PG", "PG-13", "PG-16"]
    m.parental = { maxRating: "", hasPin: false }
    m.zone = "chips"
    m.chipIndex = 0
    m.pad = m.top.findNode("pad")
    m.digitsHolder = m.top.findNode("digits")
    m.flow = invalid
    buildChips()
    buildPinButton()
    buildDigits()
    m.top.observeField("focusedChild", "render")
end sub

sub onShow(params as Dynamic)
    load()
end sub

sub focusIn(params as Dynamic)
    m.top.setFocus(true)
    render()
end sub

sub load()
    m.stateTask = ApiGet("/api/viewer/state", "onState", { viewer: m.global.viewerId })
end sub

sub onState(ev as Object)
    r = ev.getData()
    if r = invalid or r.error <> invalid or r.parental = invalid then
        m.top.findNode("status").text = "Can't reach the NEXUS CDN to read parental controls."
        return
    end if
    m.parental = r.parental
    m.chipIndex = currentChip()
    render()
end sub

function currentChip() as Integer
    for i = 0 to m.levels.Count() - 1
        if m.levels[i] = AnyToStr(m.parental.maxRating) then return i + 1
    end for
    return 0
end function

' ---------- drawing
sub buildChips()
    holder = m.top.findNode("chips")
    m.chips = []
    for i = 0 to m.chipLabels.Count() - 1
        g = holder.createChild("Group")
        g.translation = [i * 164, 0]
        bg = g.createChild("Poster")                 ' rounded chip, tinted
        bg.uri = "pkg:/images/round-set-chip.png"
        bg.width = 150
        bg.height = 50
        dot = g.createChild("Poster")
        dot.uri = "pkg:/images/dot.png"
        dot.width = 12
        dot.height = 12
        dot.translation = [18, 19]
        lb = g.createChild("Label")
        lb.text = m.chipLabels[i]
        lb.translation = [40, 0]
        lb.width = 100
        lb.height = 50
        lb.vertAlign = "center"
        SetFont(lb, 17, true)
        m.chips.Push({ bg: bg, dot: dot, lb: lb })
    end for
end sub

sub buildPinButton()
    holder = m.top.findNode("pinBtn")
    m.pinBg = holder.createChild("Poster")          ' rounded button, tinted
    m.pinBg.uri = "pkg:/images/round-set-pin.png"
    m.pinBg.width = 220
    m.pinBg.height = 52
    m.pinLb = holder.createChild("Label")
    m.pinLb.width = 220
    m.pinLb.height = 52
    m.pinLb.horizAlign = "center"
    m.pinLb.vertAlign = "center"
    SetFont(m.pinLb, 17, true)
end sub

sub buildDigits()
    m.digitBoxes = []
    for i = 0 to 3
        bg = m.digitsHolder.createChild("Poster")    ' rounded digit box, tinted
        bg.uri = "pkg:/images/round-set-digit.png"
        bg.translation = [i * 104, 0]
        bg.width = 80
        bg.height = 96
        lb = m.digitsHolder.createChild("Label")
        lb.translation = [i * 104, 0]
        lb.width = 80
        lb.height = 96
        lb.horizAlign = "center"
        lb.vertAlign = "center"
        SetFont(lb, 44, true)
        m.digitBoxes.Push({ bg: bg, lb: lb })
    end for
end sub

sub render()
    focused = m.top.isInFocusChain()
    active = currentChip()
    for i = 0 to m.chips.Count() - 1
        c = m.chips[i]
        isOn = focused and m.zone = "chips" and i = m.chipIndex and not m.pad.visible
        if isOn then
            c.bg.blendColor = m.t.ochre
            c.lb.color = m.t.dark
        else
            c.bg.blendColor = m.t.surface
            c.lb.color = m.t.text
        end if
        c.dot.visible = (i = active)
        if isOn then
            c.dot.blendColor = m.t.dark
        else
            c.dot.blendColor = m.t.ochre
        end if
    end for
    if active = 0 then
        m.top.findNode("limitInfo").text = "No limit: every title is shown on this TV."
    else
        m.top.findNode("limitInfo").text = "Titles rated above " + m.chipLabels[active] + " are hidden on this TV: Home, Discover, My List and the AI recommendations."
    end if
    if m.parental.hasPin = true then
        m.pinLb.text = "CHANGE PIN"
        m.pinInfo = "PIN is set. It's needed to change the rating limit."
    else
        m.pinLb.text = "SET PIN"
        m.pinInfo = "No PIN yet. You'll choose one when you set a limit."
    end if
    if m.parental.lockedFor <> invalid and AnyToNum(m.parental.lockedFor) > 0 then m.pinInfo = "Locked after too many wrong PINs. Try again in a few minutes."
    m.top.findNode("pinInfo").text = m.pinInfo
    pinOn = focused and m.zone = "pin" and not m.pad.visible
    if pinOn then
        m.pinBg.blendColor = m.t.ochre
        m.pinLb.color = m.t.dark
    else
        m.pinBg.blendColor = m.t.surface
        m.pinLb.color = m.t.text
    end if
end sub

' ---------- PIN pad
sub openPad(title as String)
    m.digits = [0, 0, 0, 0]
    m.pos = 0
    m.top.findNode("padTitle").text = title
    m.top.findNode("padError").text = ""
    m.pad.visible = true
    renderPad()
    render()
end sub

sub closePad()
    m.pad.visible = false
    m.flow = invalid
    render()
end sub

sub renderPad()
    for i = 0 to 3
        b = m.digitBoxes[i]
        b.lb.text = m.digits[i].ToStr()
        if i = m.pos then
            b.bg.blendColor = m.t.ochre
            b.lb.color = m.t.dark
        else
            b.bg.blendColor = m.t.surfaceHi
            b.lb.color = m.t.text
        end if
    end for
end sub

function padValue() as String
    return m.digits[0].ToStr() + m.digits[1].ToStr() + m.digits[2].ToStr() + m.digits[3].ToStr()
end function

' ---------- flows
' steps: "auth" (current PIN) -> "new" -> "confirm" -> save
sub startLimit(target as String)
    if target = AnyToStr(m.parental.maxRating) then return
    m.flow = { kind: "limit", target: target, pin: "", newPin: invalid }
    if m.parental.hasPin = true then
        m.flow.step = "auth"
        openPad("Enter your PIN")
    else if target = "" then
        m.flow = invalid
    else
        m.flow.step = "new"
        openPad("Choose a 4-digit PIN")
    end if
end sub

sub startPinChange()
    m.flow = { kind: "pin", pin: "", newPin: invalid }
    if m.parental.hasPin = true then
        m.flow.step = "auth"
        openPad("Enter your current PIN")
    else
        m.flow.step = "new"
        openPad("Choose a 4-digit PIN")
    end if
end sub

sub padEntered()
    v = padValue()
    f = m.flow
    if f.step = "auth" then
        f.pin = v
        if f.kind = "limit" then
            save({ pin: v, maxRating: f.target })
        else
            f.step = "new"
            openPad("Choose a new 4-digit PIN")
        end if
    else if f.step = "new" then
        f.newPin = v
        f.step = "confirm"
        openPad("Enter the new PIN again")
    else if f.step = "confirm" then
        if v <> f.newPin then
            f.step = "new"
            openPad("Choose a 4-digit PIN")
            m.top.findNode("padError").text = "The PINs didn't match. Try again."
            return
        end if
        body = { pin: f.pin, newPin: f.newPin }
        if f.kind = "limit" then body.AddReplace("maxRating", f.target)   ' dot syntax would lowercase the key
        save(body)
    end if
end sub

sub save(body as Object)
    body.viewer = m.global.viewerId
    m.top.findNode("padError").text = "Checking…"
    m.saveTask = ApiPost("/api/viewer/parental", body)
    m.saveTask.observeField("response", "onSaved")
end sub

sub onSaved(ev as Object)
    r = ev.getData()
    if r = invalid then return
    if r.error <> invalid then
        m.top.findNode("padError").text = AnyToStr(r.error)
        m.digits = [0, 0, 0, 0]
        m.pos = 0
        renderPad()
        return
    end if
    kind = m.flow.kind
    closePad()
    if r.parental <> invalid then m.parental = r.parental
    m.chipIndex = currentChip()
    if kind = "limit" then
        if AnyToStr(m.parental.maxRating) = "" then
            m.top.findNode("status").text = "Rating limit turned off."
        else
            m.top.findNode("status").text = "Rating limit set to " + AnyToStr(m.parental.maxRating) + ". Home and Discover update within a few seconds."
        end if
    else
        m.top.findNode("status").text = "PIN saved."
    end if
    render()
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.pad.visible then
        if key = "back" then
            closePad()
        else if key = "up" then
            m.digits[m.pos] = (m.digits[m.pos] + 1) MOD 10
        else if key = "down" then
            m.digits[m.pos] = (m.digits[m.pos] + 9) MOD 10
        else if key = "left" then
            if m.pos > 0 then m.pos = m.pos - 1
        else if key = "right" then
            if m.pos < 3 then m.pos = m.pos + 1
        else if key = "OK" then
            padEntered()
            return true
        end if
        renderPad()
        return true
    end if
    if m.zone = "chips" then
        if key = "left" then
            if m.chipIndex = 0 then return false     ' MainScene opens the menu
            m.chipIndex = m.chipIndex - 1
        else if key = "right" then
            if m.chipIndex < m.chips.Count() - 1 then m.chipIndex = m.chipIndex + 1
        else if key = "down" then
            m.zone = "pin"
        else if key = "OK" then
            target = ""
            if m.chipIndex > 0 then target = m.levels[m.chipIndex - 1]
            m.top.findNode("status").text = ""
            startLimit(target)
        else
            return false
        end if
    else
        if key = "up" then
            m.zone = "chips"
        else if key = "OK" then
            m.top.findNode("status").text = ""
            startPinChange()
        else if key = "left" then
            return false
        else if key = "down" then
            ' nothing below
        else
            return false
        end if
    end if
    render()
    return true
end function

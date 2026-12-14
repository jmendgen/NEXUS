' Profiles build: choose, enter and add profiles. The CDN keeps the profiles (/api/profiles) and checks the
' TV's PIN; this screen only asks for it. Steps: "list" (profiles + add) -> "kind" (grown-up / kids) ->
' "avatar" -> PIN when needed -> back to "list".
sub init()
    m.t = Theme()
    SetFont(m.top.findNode("title"), 40, true)
    SetFont(m.top.findNode("sub"), 16)
    SetFont(m.top.findNode("msg"), 17, true)
    SetFont(m.top.findNode("hint"), 13)
    SetFont(m.top.findNode("padTitle"), 22, true)
    SetFont(m.top.findNode("padError"), 15, true)
    SetFont(m.top.findNode("padHint"), 11, true)
    m.avatars = [
        { id: "fox", name: "Fox", color: "0xD9822BFF" }, { id: "owl", name: "Owl", color: "0x46637FFF" },
        { id: "bear", name: "Bear", color: "0xB4553CFF" }, { id: "otter", name: "Otter", color: "0x7A7A52FF" },
        { id: "lynx", name: "Lynx", color: "0xC8A45CFF" }, { id: "heron", name: "Heron", color: "0x5E8C8AFF" },
        { id: "whale", name: "Whale", color: "0x3D5A99FF" }, { id: "hare", name: "Hare", color: "0x9A6FB0FF" }
    ]
    m.list = []
    m.hasPin = false
    m.maxProfiles = 6
    m.step = "list"
    m.sel = 0
    m.pad = m.top.findNode("pad")
    m.padPurpose = ""
    m.add = invalid
    m.renamed = invalid
    m.busy = false
    buildDigits()
end sub

function AvatarOf(id as String) as Object
    for each a in m.avatars
        if a.id = id then return a
    end for
    return m.avatars[0]
end function

sub start(params as Dynamic)
    m.step = "list"
    m.sel = 0
    m.top.findNode("msg").text = "Loading profiles…"
    m.top.setFocus(true)
    m.task = ApiGet("/api/profiles", "onList", { tv: m.top.tv })
end sub

sub onList(ev as Object)
    r = ev.getData()
    if r = invalid then return
    if r.error <> invalid then
        m.top.findNode("msg").text = AnyToStr(r.error)
        return
    end if
    m.list = r.profiles
    m.hasPin = (r.hasPin = true)
    if r.max <> invalid then m.maxProfiles = Int(AnyToNum(r.max))
    m.top.findNode("msg").text = ""
    cur = m.top.current
    m.sel = 0
    if cur <> invalid and cur.viewer <> invalid then
        for i = 0 to m.list.Count() - 1
            if m.list[i].viewer = cur.viewer then m.sel = i
        end for
    end if
    render()
end sub

function isKidsNow() as Boolean
    cur = m.top.current
    if cur <> invalid and cur.kind <> invalid then return cur.kind = "kids"
    return m.top.lastKind = "kids"
end function

' ---------- what the row shows in each step
function tilesFor() as Object
    out = []
    if m.step = "list" then
        for each p in m.list
            a = AvatarOf(AnyToStr(p.avatar))
            tag = ""
            if p.kind = "kids" then tag = "KIDS"
            out.Push({ letter: UCase(Left(AnyToStr(p.name), 1)), name: AnyToStr(p.name), color: a.color, tag: tag })
        end for
        if m.list.Count() < m.maxProfiles and not isKidsNow() then out.Push({ letter: "+", name: "Add profile", color: m.t.surfaceHi, tag: "" })
    else if m.step = "kind" then
        out.Push({ letter: "A", name: "Grown-up", color: m.t.ochre, tag: "" })
        out.Push({ letter: "K", name: "Kids", color: "0x4F9BD9FF", tag: "PG AND BELOW" })
    else if m.step = "avatar" then
        for each a in m.avatars
            out.Push({ letter: UCase(Left(a.name, 1)), name: a.name, color: a.color, tag: "" })
        end for
    end if
    return out
end function

sub render()
    tiles = tilesFor()
    holder = m.top.findNode("tiles")
    holder.removeChildrenIndex(holder.getChildCount(), 0)
    slot = 170
    circle = 130
    if tiles.Count() > 7 then
        slot = 150
        circle = 110
    end if
    x0 = Int((1280 - tiles.Count() * slot) / 2)
    for i = 0 to tiles.Count() - 1
        d = tiles[i]
        g = holder.createChild("Group")
        g.translation = [x0 + i * slot, 0]
        cx = Int((slot - circle) / 2)
        if i = m.sel then
            ring = g.createChild("Poster")
            ring.uri = "pkg:/images/profile-ring.png"
            ring.width = circle + 20
            ring.height = circle + 20
            ring.translation = [cx - 10, -10]
            ring.blendColor = m.t.text
        end if
        c = g.createChild("Poster")
        c.uri = "pkg:/images/profile-circle.png"
        c.width = circle
        c.height = circle
        c.translation = [cx, 0]
        c.blendColor = d.color
        lt = g.createChild("Label")
        lt.text = d.letter
        lt.width = circle
        lt.height = circle
        lt.translation = [cx, 0]
        lt.horizAlign = "center"
        lt.vertAlign = "center"
        lt.color = "0xFFFFFFFF"
        SetFont(lt, Int(circle * 0.42), true)
        nm = g.createChild("Label")
        nm.text = d.name
        nm.width = slot
        nm.translation = [0, circle + 18]
        nm.horizAlign = "center"
        if i = m.sel then nm.color = m.t.text else nm.color = m.t.muted
        SetFont(nm, 18, true)
        if d.tag <> "" then
            tg = g.createChild("Label")
            tg.text = d.tag
            tg.width = slot
            tg.translation = [0, circle + 46]
            tg.horizAlign = "center"
            tg.color = "0x4F9BD9FF"
            SetFont(tg, 12, true)
        end if
    end for
    t = m.top.findNode("title")
    s = m.top.findNode("sub")
    h = m.top.findNode("hint")
    if m.step = "list" then
        t.text = "Who's watching?"
        s.text = ""
        if isKidsNow() then s.text = "Leaving a Kids profile needs the TV's PIN"
        h.text = "LEFT / RIGHT  CHOOSE      ·      OK  OPEN      ·      *  RENAME"
        cur = m.top.current
        if cur <> invalid and cur.viewer <> invalid then h.text = h.text + "      ·      BACK  KEEP WATCHING"
    else if m.step = "kind" then
        t.text = "Who is the new profile for?"
        s.text = "A Kids profile shows only titles rated PG and below, child-safe channels and no shopping"
        h.text = "LEFT / RIGHT  CHOOSE      ·      OK  NEXT      ·      BACK  CANCEL"
    else
        t.text = "Pick a picture"
        s.text = "Next, type the profile's name. Rename any profile later with the * button."
        h.text = "LEFT / RIGHT  CHOOSE      ·      OK  CREATE      ·      BACK  CANCEL"
    end if
end sub

' ---------- actions
sub activate()
    if m.busy then return
    m.top.findNode("msg").text = ""
    if m.step = "list" then
        if m.sel < m.list.Count() then
            p = m.list[m.sel]
            cur = m.top.current
            if cur <> invalid and cur.viewer <> invalid and cur.viewer = p.viewer then
                m.top.result = p                          ' the profile that's already open
                return
            end if
            enterProfile(p, "")
        else
            m.step = "kind"
            m.sel = 0
            m.add = {}
            render()
        end if
    else if m.step = "kind" then
        m.add.kind = "adult"
        if m.sel = 1 then m.add.kind = "kids"
        m.step = "avatar"
        m.sel = 0
        render()
    else if m.step = "avatar" then
        a = m.avatars[m.sel]
        m.add.avatar = a.id
        m.add.name = uniqueName(a.name)
        openKeyboard("Name the new profile", m.add.name, "add")
    end if
end sub

' After the name: the TV's PIN (or, for a first Kids profile on a TV without one, a new PIN), then create it.
sub continueAdd()
    if m.hasPin then
        m.padPurpose = "add"
        openPad("Enter this TV's PIN")
    else if m.add.kind = "kids" then
        m.padPurpose = "newpin"
        openPad("Kids profiles need a PIN. Choose one for this TV")
    else
        postAdd("", invalid)
    end if
end sub

' ---------- typing a name (the Roku's on-screen keyboard)
sub openKeyboard(title as String, text as String, purpose as String)
    d = CreateObject("roSGNode", "StandardKeyboardDialog")
    d.title = title
    d.message = ["Up to 20 characters."]
    d.text = text
    d.buttons = ["Save", "Cancel"]
    d.observeField("buttonSelected", "onKbButton")
    d.observeField("wasClosed", "onKbClosed")
    m.kbPurpose = purpose
    m.kb = d
    m.top.getScene().dialog = d
end sub

sub onKbButton()
    if m.kb = invalid then return
    idx = m.kb.buttonSelected
    txt = AnyToStr(m.kb.text).Trim()
    m.kb.close = true
    m.kb = invalid
    m.top.setFocus(true)
    if idx <> 0 then return                          ' Cancel
    if Len(txt) > 20 then txt = Left(txt, 20)
    if m.kbPurpose = "add" then
        if txt <> "" then m.add.name = txt
        continueAdd()
    else if m.kbPurpose = "rename" then
        if txt = "" then
            m.top.findNode("msg").text = "A profile needs a name."
            return
        end if
        m.renameName = txt
        if m.hasPin then
            m.padPurpose = "rename"
            openPad("Enter this TV's PIN to rename")
        else
            postRename("")
        end if
    end if
end sub

sub onKbClosed()
    m.kb = invalid
    m.top.setFocus(true)
end sub

sub postRename(pin as String)
    m.busy = true
    m.renTask = ApiPost("/api/profiles/rename", { tv: m.top.tv, profile: AnyToStr(m.renaming.id), name: m.renameName, pin: pin })
    m.renTask.observeField("response", "onRenamed")
end sub

sub onRenamed(ev as Object)
    m.busy = false
    r = ev.getData()
    if r = invalid then return
    if r.error <> invalid then
        if m.pad.visible then showPadError(AnyToStr(r.error)) else m.top.findNode("msg").text = AnyToStr(r.error)
        return
    end if
    closePad()
    m.list = r.profiles
    cur = m.top.current
    if cur <> invalid and cur.viewer <> invalid and cur.viewer = r.profile.viewer then m.top.current = r.profile
    m.renamed = r.profile
    m.top.findNode("msg").text = "Renamed to " + AnyToStr(r.profile.name) + "."
    render()
end sub

function uniqueName(base as String) as String
    n = 1
    name = base
    while true
        taken = false
        for each p in m.list
            if LCase(AnyToStr(p.name)) = LCase(name) then taken = true
        end for
        if not taken then return name
        n = n + 1
        name = base + " " + n.ToStr()
    end while
    return name
end function

sub enterProfile(p as Object, pin as String)
    m.entering = p
    from = m.top.lastViewer
    cur = m.top.current
    if cur <> invalid and cur.viewer <> invalid then from = cur.viewer
    m.busy = true
    m.enterTask = ApiPost("/api/profiles/enter", { tv: m.top.tv, profile: AnyToStr(p.id), from: from, pin: pin })
    m.enterTask.observeField("response", "onEnter")
end sub

sub onEnter(ev as Object)
    m.busy = false
    r = ev.getData()
    if r = invalid then return
    if r.error <> invalid then
        if r.code <> invalid and r.code = 403 then
            m.padPurpose = "enter"
            if m.pad.visible then
                showPadError(AnyToStr(r.error))
            else
                openPad("Enter this TV's PIN")
            end if
        else
            m.top.findNode("msg").text = AnyToStr(r.error)
            if m.list.Count() = 1 then render()
        end if
        return
    end if
    closePad()
    m.top.result = r.profile
end sub

sub postAdd(pin as String, newPin as Dynamic)
    body = { tv: m.top.tv, kind: m.add.kind, avatar: m.add.avatar, name: m.add.name, pin: pin, from: m.top.lastViewer }
    cur = m.top.current
    if cur <> invalid and cur.viewer <> invalid then body.from = cur.viewer
    if newPin <> invalid then body.AddReplace("newPin", newPin)       ' dot syntax would lowercase the key
    m.busy = true
    m.addTask = ApiPost("/api/profiles/add", body)
    m.addTask.observeField("response", "onAdded")
end sub

sub onAdded(ev as Object)
    m.busy = false
    r = ev.getData()
    if r = invalid then return
    if r.error <> invalid then
        if m.pad.visible then
            showPadError(AnyToStr(r.error))
        else
            m.top.findNode("msg").text = AnyToStr(r.error)
        end if
        return
    end if
    closePad()
    m.list = r.profiles
    m.hasPin = m.hasPin or (m.add.kind = "kids")
    m.step = "list"
    m.sel = m.list.Count() - 1
    m.top.findNode("msg").text = AnyToStr(r.profile.name) + " is ready. Press OK to open it."
    render()
end sub

' ---------- PIN pad
sub buildDigits()
    m.digitBoxes = []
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
        m.digitBoxes.Push({ bg: bg, lb: lb })
    end for
end sub

sub openPad(title as String)
    m.digits = [0, 0, 0, 0]
    m.pos = 0
    m.top.findNode("padTitle").text = title
    m.top.findNode("padError").text = ""
    m.pad.visible = true
    renderPad()
end sub

sub showPadError(text as String)
    m.top.findNode("padError").text = text
    m.digits = [0, 0, 0, 0]
    m.pos = 0
    renderPad()
end sub

sub closePad()
    m.pad.visible = false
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

sub padEntered()
    if m.busy then return
    v = m.digits[0].ToStr() + m.digits[1].ToStr() + m.digits[2].ToStr() + m.digits[3].ToStr()
    m.top.findNode("padError").text = "Checking…"
    if m.padPurpose = "enter" then
        enterProfile(m.entering, v)
    else if m.padPurpose = "rename" then
        postRename(v)
    else if m.padPurpose = "add" then
        postAdd(v, invalid)
    else if m.padPurpose = "newpin" then
        m.newPin = v
        m.padPurpose = "confirm"
        openPad("Enter the new PIN again")
    else if m.padPurpose = "confirm" then
        if v <> m.newPin then
            m.padPurpose = "newpin"
            openPad("Kids profiles need a PIN. Choose one for this TV")
            m.top.findNode("padError").text = "The PINs didn't match. Try again."
            return
        end if
        postAdd("", v)
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    KeyPing()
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
    n = tilesFor().Count()
    if key = "left" then
        if m.sel > 0 then m.sel = m.sel - 1
        render()
    else if key = "right" then
        if m.sel < n - 1 then m.sel = m.sel + 1
        render()
    else if key = "OK" then
        activate()
    else if key = "options" then
        if m.step = "list" and m.sel < m.list.Count() and not m.busy then
            m.renaming = m.list[m.sel]
            openKeyboard("Rename " + AnyToStr(m.renaming.name), AnyToStr(m.renaming.name), "rename")
        end if
    else if key = "back" then
        if m.step <> "list" then
            m.step = "list"
            m.sel = 0
            m.top.findNode("msg").text = ""
            render()
        else
            cur = m.top.current
            if cur = invalid or cur.viewer = invalid then return false      ' at start-up BACK leaves the channel
            if m.renamed <> invalid and m.renamed.viewer = cur.viewer then
                m.top.result = cur                       ' the open profile was renamed: MainScene shows the new name
                return true
            end if
            m.top.closed = true
        end if
    end if
    return true
end function

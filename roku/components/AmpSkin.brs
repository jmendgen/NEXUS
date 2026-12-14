' NEXUS Amp skin: bevelled late-90s desktop-player windows, drawn with plain nodes.
function AmpColors() as Object
    return {
        frame: "0x15151EFF", body: "0x2E2E3EFF", bodyHi: "0x4A4A60FF", bodyLo: "0x0C0C12FF",
        title: "0xC8C8D8FF", grip: "0xC8A45CFF", lcd: "0x000000FF", lcdEdge: "0x3A3A4CFF",
        green: "0x00E03CFF", greenDim: "0x00E03C66", select: "0x1830B0FF", white: "0xFFFFFFFF", gold: "0xE8C46AFF"
    }
end function

' window with bevel, ridged title bar and a centred title; returns the window group
function AmpWindow(parent as Object, x as Integer, y as Integer, w as Integer, h as Integer, title as String) as Object
    c = AmpColors()
    g = parent.createChild("Group")
    g.translation = [x, y]
    AmpRect(g, -2, -2, w + 4, h + 4, c.frame)
    AmpRect(g, 0, 0, w, h, c.body)
    AmpRect(g, 0, 0, w, 1, c.bodyHi)
    AmpRect(g, 0, 0, 1, h, c.bodyHi)
    AmpRect(g, 0, h - 1, w, 1, c.bodyLo)
    AmpRect(g, w - 1, 0, 1, h, c.bodyLo)
    ' title bar: grips either side of the title
    tw = Len(title) * 8 + 24
    gl = g.createChild("Poster")
    gl.uri = "pkg:/images/amp-grip.png"
    gl.translation = [8, 4]
    gl.width = (w - tw) / 2 - 12
    gl.height = 12
    gl.blendColor = c.grip
    gr = g.createChild("Poster")
    gr.uri = "pkg:/images/amp-grip.png"
    gr.translation = [(w + tw) / 2 + 4, 4]
    gr.width = (w - tw) / 2 - 12
    gr.height = 12
    gr.blendColor = c.grip
    lb = g.createChild("Label")
    lb.text = title
    lb.translation = [0, 1]
    lb.width = w
    lb.height = 18
    lb.horizAlign = "center"
    lb.color = c.title
    SetFont(lb, 11, true)
    ' close / shade boxes (decorative)
    AmpRect(g, w - 18, 5, 9, 9, c.bodyLo)
    AmpRect(g, w - 30, 5, 9, 9, c.bodyLo)
    return g
end function

function AmpRect(parent as Object, x as Integer, y as Integer, w as Integer, h as Integer, col as String) as Object
    r = parent.createChild("Rectangle")
    r.translation = [x, y]
    r.width = w
    r.height = h
    r.color = col
    return r
end function

' sunken black LCD panel
function AmpLcd(parent as Object, x as Integer, y as Integer, w as Integer, h as Integer) as Object
    c = AmpColors()
    AmpRect(parent, x - 1, y - 1, w + 2, h + 2, c.lcdEdge)
    AmpRect(parent, x, y, w, h, c.lcd)
    g = parent.createChild("Group")
    g.translation = [x, y]
    return g
end function

function AmpLabel(parent as Object, x as Integer, y as Integer, w as Integer, txt as String, col as String, size as Integer, bold as Boolean) as Object
    lb = parent.createChild("Label")
    lb.translation = [x, y]
    lb.width = w
    lb.text = txt
    lb.color = col
    SetFont(lb, size, bold)
    return lb
end function

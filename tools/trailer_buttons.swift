// Draws the Trailer+ hero buttons (white, tinted in the app with blendColor):
//   roku/images/btn-fill.9.png  rounded pill, filled      (9-patch: stretches to the label's width)
//   roku/images/btn-line.9.png  rounded pill, 1 px outline (at 1280x720)
//   roku/images/glyph-yt.png, glyph-bookmark.png, glyph-bookmark-on.png  32 x 32 icons shown at 16 x 16
// Run: swift tools/trailer_buttons.swift
import AppKit

let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
let dir = root.appendingPathComponent("roku/images")

func image(_ w: Int, _ h: Int, _ name: String, _ draw: () -> Void) {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: w, pixelsHigh: h, bitsPerSample: 8, samplesPerPixel: 4,
                               hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSGraphicsContext.current?.shouldAntialias = true
    draw()
    NSGraphicsContext.restoreGraphicsState()
    try! rep.representation(using: .png, properties: [:])!.write(to: dir.appendingPathComponent(name))
    print("wrote \(name)")
}

// 9-patch: 1 px border; black marks on the top row and left column say which middle part stretches
func ninePatch(_ name: String, outline: Bool) {
    let c = 24, s = c + 2, r: CGFloat = 6
    image(s, s, name) {
        let body = NSRect(x: 1, y: 1, width: c, height: c)
        NSColor.white.set()
        if outline {
            let p = NSBezierPath(roundedRect: body.insetBy(dx: 0.75, dy: 0.75), xRadius: r - 0.75, yRadius: r - 0.75)
            p.lineWidth = 1.5
            p.stroke()
        } else {
            NSBezierPath(roundedRect: body, xRadius: r, yRadius: r).fill()
        }
        NSColor.black.set()
        NSGraphicsContext.current?.shouldAntialias = false
        NSBezierPath(rect: NSRect(x: 10, y: s - 1, width: 6, height: 1)).fill()   // top: stretch x
        NSBezierPath(rect: NSRect(x: 0, y: 10, width: 1, height: 6)).fill()       // left: stretch y
    }
}
ninePatch("btn-fill.9.png", outline: false)
ninePatch("btn-line.9.png", outline: true)

// play button in a rounded box (Watch in YouTube)
image(32, 32, "glyph-yt.png") {
    NSColor.white.set()
    let box = NSBezierPath(roundedRect: NSRect(x: 3, y: 6, width: 26, height: 20), xRadius: 4, yRadius: 4)
    box.lineWidth = 2.6
    box.stroke()
    let t = NSBezierPath()
    t.move(to: NSPoint(x: 13, y: 11)); t.line(to: NSPoint(x: 13, y: 21)); t.line(to: NSPoint(x: 21, y: 16)); t.close()
    t.fill()
}

func bookmark() -> NSBezierPath {
    let p = NSBezierPath()
    p.move(to: NSPoint(x: 8, y: 3)); p.line(to: NSPoint(x: 8, y: 26))
    p.appendArc(withCenter: NSPoint(x: 11, y: 26), radius: 3, startAngle: 180, endAngle: 90, clockwise: true)
    p.line(to: NSPoint(x: 21, y: 29))
    p.appendArc(withCenter: NSPoint(x: 21, y: 26), radius: 3, startAngle: 90, endAngle: 0, clockwise: true)
    p.line(to: NSPoint(x: 24, y: 3)); p.line(to: NSPoint(x: 16, y: 10)); p.close()
    p.lineJoinStyle = .round
    return p
}
image(32, 32, "glyph-bookmark.png") {
    NSColor.white.set()
    let p = bookmark(); p.lineWidth = 2.6; p.stroke()
}
image(32, 32, "glyph-bookmark-on.png") {
    NSColor.white.set()
    let p = bookmark(); p.lineWidth = 2.6; p.stroke(); p.fill()
}

// red play mark for the simulator's YouTube hand-off animation (shown at 120 x 84)
image(240, 168, "yt-mark.png") {
    NSColor(srgbRed: 1, green: 0, blue: 0, alpha: 1).setFill()
    NSBezierPath(roundedRect: NSRect(x: 0, y: 0, width: 240, height: 168), xRadius: 44, yRadius: 44).fill()
    NSColor.white.setFill()
    let t = NSBezierPath()
    t.move(to: NSPoint(x: 96, y: 52)); t.line(to: NSPoint(x: 96, y: 116)); t.line(to: NSPoint(x: 152, y: 84)); t.close()
    t.fill()
}
// a soft bottom shade for the mock player (black, transparent at the top)
image(8, 256, "shade-bottom.png") {
    let g = NSGradient(starting: NSColor(white: 0, alpha: 0.9), ending: NSColor(white: 0, alpha: 0))!
    g.draw(in: NSRect(x: 0, y: 0, width: 8, height: 256), angle: 90)
}

// the remote's ✱ (options) key as an icon: the Roku system font has no ✱ glyph (it draws a box)
image(32, 32, "glyph-asterisk.png") {
    NSColor.white.set()
    let p = NSBezierPath()
    for i in 0..<3 {
        let a = CGFloat(i) * .pi / 3 + .pi / 2
        p.move(to: NSPoint(x: 16 + 12 * cos(a), y: 16 + 12 * sin(a)))
        p.line(to: NSPoint(x: 16 - 12 * cos(a), y: 16 - 12 * sin(a)))
    }
    p.lineWidth = 4.2
    p.lineCapStyle = .round
    p.stroke()
}

// key-hint arrows (◀ ▶ ▲ ▼ ▶‖ ◀◀ ▶▶): the Roku system font has none of these either. 32 px high;
// the double ones are 48 wide. Used by IconLine in Utils.brs.
func poly(_ pts: [(CGFloat, CGFloat)]) {
    let p = NSBezierPath()
    p.move(to: NSPoint(x: pts[0].0, y: pts[0].1))
    for q in pts.dropFirst() { p.line(to: NSPoint(x: q.0, y: q.1)) }
    p.close(); p.fill()
}
image(32, 32, "glyph-tri-r.png") { NSColor.white.setFill(); poly([(8, 4), (8, 28), (27, 16)]) }
image(32, 32, "glyph-tri-l.png") { NSColor.white.setFill(); poly([(24, 4), (24, 28), (5, 16)]) }
image(32, 32, "glyph-tri-u.png") { NSColor.white.setFill(); poly([(4, 8), (28, 8), (16, 27)]) }
image(32, 32, "glyph-tri-d.png") { NSColor.white.setFill(); poly([(4, 24), (28, 24), (16, 5)]) }
image(48, 32, "glyph-playpause.png") {
    NSColor.white.setFill(); poly([(2, 4), (2, 28), (21, 16)])
    NSBezierPath(rect: NSRect(x: 28, y: 4, width: 6, height: 24)).fill()
    NSBezierPath(rect: NSRect(x: 39, y: 4, width: 6, height: 24)).fill()
}
image(48, 32, "glyph-rew.png") { NSColor.white.setFill(); poly([(23, 4), (23, 28), (3, 16)]); poly([(45, 4), (45, 28), (25, 16)]) }
image(48, 32, "glyph-ffwd.png") { NSColor.white.setFill(); poly([(3, 4), (3, 28), (23, 16)]); poly([(25, 4), (25, 28), (45, 16)]) }

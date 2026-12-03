// Draws the Trailer+ sidebar icon (roku/images/icon-trailers.png): a white film frame with sprocket
// holes and a play triangle, 48 x 48 like the other sidebar icons (the app tints nothing; white on clear).
// Run: swift tools/icon_trailers.swift
import AppKit

let s = 48
let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
let out = root.appendingPathComponent("roku/images/icon-trailers.png")
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: s, pixelsHigh: s, bitsPerSample: 8, samplesPerPixel: 4,
                           hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
NSColor.white.setFill()
// frame outline
let outer = NSBezierPath(roundedRect: NSRect(x: 4, y: 8, width: 40, height: 32), xRadius: 4, yRadius: 4)
let inner = NSBezierPath(roundedRect: NSRect(x: 11, y: 12, width: 26, height: 24), xRadius: 2, yRadius: 2)
outer.append(inner.reversed)
outer.windingRule = .evenOdd
outer.fill()
// sprocket holes punched out of the side strips
NSGraphicsContext.current?.compositingOperation = .clear
for y in stride(from: 12, through: 32, by: 7) {
    NSBezierPath(rect: NSRect(x: 6, y: y, width: 3, height: 4)).fill()
    NSBezierPath(rect: NSRect(x: 39, y: y, width: 3, height: 4)).fill()
}
NSGraphicsContext.current?.compositingOperation = .sourceOver
// play triangle
let tri = NSBezierPath()
tri.move(to: NSPoint(x: 20, y: 17)); tri.line(to: NSPoint(x: 20, y: 31)); tri.line(to: NSPoint(x: 31, y: 24)); tri.close()
tri.fill()
NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: out)
print("wrote \(out.path)")

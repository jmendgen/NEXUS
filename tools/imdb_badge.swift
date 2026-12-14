// Draws the IMDb rating badge used next to title scores in the Roku app (roku/images/imdb.png).
// Ratings come from IMDb's datasets (cdn/imdb_ratings.py); the badge attributes them to IMDb.
// Run: swift tools/imdb_badge.swift
import AppKit

let w = 92, h = 44                                   // drawn at 2x, shown at 46 x 22 on the TV
let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
let out = root.appendingPathComponent("roku/images/imdb.png")

let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: w, pixelsHigh: h, bitsPerSample: 8,
                           samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                           bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)

NSColor(srgbRed: 0xF5 / 255.0, green: 0xC5 / 255.0, blue: 0x18 / 255.0, alpha: 1).setFill()
NSBezierPath(roundedRect: NSRect(x: 0, y: 0, width: w, height: h), xRadius: 8, yRadius: 8).fill()

let font = NSFont(name: "Impact", size: 30) ?? NSFont(name: "HelveticaNeue-CondensedBlack", size: 30)
    ?? NSFont.boldSystemFont(ofSize: 28)
let attrs: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor.black, .kern: 0.5]
let text = NSAttributedString(string: "IMDb", attributes: attrs)
let size = text.size()
text.draw(at: NSPoint(x: (CGFloat(w) - size.width) / 2, y: (CGFloat(h) - size.height) / 2 + 1))

NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: out)
print("wrote \(out.path)")

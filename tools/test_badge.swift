// Adds a "TEST BUILD" band to the channel icons for NEXUS-TestApp (./build.sh --test).
// The normal icons in roku/images are only read; the results go to roku-test/images.
//
//   swiftc -O tools/test_badge.swift -o tools/build/test_badge && tools/build/test_badge
import AppKit

let root = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent().deletingLastPathComponent().path
let fm = FileManager.default
let src = fm.fileExists(atPath: "\(root)/roku/images") ? root : fm.currentDirectoryPath
let out = "\(src)/roku-test/images"
try? fm.createDirectory(atPath: out, withIntermediateDirectories: true)

for name in ["channel-poster_hd.png", "channel-poster_fhd.png"] {
    guard let data = fm.contents(atPath: "\(src)/roku/images/\(name)"),
          let rep = NSBitmapImageRep(data: data), let img = rep.cgImage else { print("cannot read \(name)"); exit(1) }
    let w = img.width, h = img.height
    let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
    // red band across the lower part (CG's origin is bottom-left), the same red as the TEST BUILD chip
    let bandH = CGFloat(h) * 0.17
    let bandY = CGFloat(h) * 0.09
    ctx.setFillColor(CGColor(red: 0xB4 / 255.0, green: 0x55 / 255.0, blue: 0x3C / 255.0, alpha: 1))
    ctx.fill(CGRect(x: 0, y: bandY, width: CGFloat(w), height: bandH))
    let ns = NSGraphicsContext(cgContext: ctx, flipped: false)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = ns
    let size = bandH * 0.56
    let font = NSFont(name: "Futura-Bold", size: size) ?? NSFont.boldSystemFont(ofSize: size)
    let text = NSAttributedString(string: "TEST BUILD", attributes: [.font: font, .foregroundColor: NSColor.white, .kern: size * 0.22])
    let tb = text.size()
    text.draw(at: NSPoint(x: (CGFloat(w) - tb.width + size * 0.22) / 2, y: bandY + (bandH - tb.height) / 2))
    NSGraphicsContext.restoreGraphicsState()
    let res = NSBitmapImageRep(cgImage: ctx.makeImage()!)
    try! res.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(out)/\(name)"))
    print("wrote roku-test/images/\(name) (\(w)x\(h))")
}

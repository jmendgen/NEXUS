// NEXUS media generator — artwork, UI assets, splash letters, demo videos and demo ads.
// Uses only Apple frameworks (CoreGraphics, CoreText, ImageIO, AVFoundation), no ffmpeg needed.
//
//   swiftc -O tools/media_gen.swift -o /tmp/media_gen && /tmp/media_gen <projectRoot> [art|video|all]
import AVFoundation
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
let root = args.count > 1 ? args[1] : FileManager.default.currentDirectoryPath
let mode = args.count > 2 ? args[2] : "all"
let cdnImages = root + "/cdn/media/images"
let cdnVideos = root + "/cdn/media/videos"
let cdnAds = root + "/cdn/media/ads"
let rokuImages = root + "/roku/images"
for d in [cdnImages, cdnVideos, cdnAds, rokuImages] {
    try? FileManager.default.createDirectory(atPath: d, withIntermediateDirectories: true)
}

// ---------------------------------------------------------------- palette (Bauhaus, muted dark beige)
func rgb(_ hex: UInt32, _ a: CGFloat = 1) -> CGColor {
    CGColor(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255, alpha: a)
}
let BG: UInt32 = 0x1E1B17, PANEL: UInt32 = 0x2A2620, CREAM: UInt32 = 0xE8DFCF, MUTED: UInt32 = 0xA39883
let RED: UInt32 = 0xB4553C, OCHRE: UInt32 = 0xC8A45C, BLUE: UInt32 = 0x46637F, OLIVE: UInt32 = 0x7A7A52
let NAVY: UInt32 = 0x0B1A3A
let MIDNIGHT: UInt32 = 0x1E1B17       // intro / brand background (CDN dark brown, same as BG)
let MIDNIGHT_GLOW: UInt32 = 0x4A4238  // warm brown glow behind the title (CDN line colour)

// ---------------------------------------------------------------- helpers
func makeContext(_ w: Int, _ h: Int) -> CGContext {
    let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                      space: CGColorSpace(name: CGColorSpace.sRGB)!,
                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    // flip to top-left origin
    c.translateBy(x: 0, y: CGFloat(h)); c.scaleBy(x: 1, y: -1)
    return c
}

func save(_ c: CGContext, _ path: String, jpeg: Bool = false) {
    let img = c.makeImage()!
    let url = URL(fileURLWithPath: path) as CFURL
    let type = (jpeg ? UTType.jpeg : UTType.png).identifier as CFString
    let dest = CGImageDestinationCreateWithURL(url, type, 1, nil)!
    CGImageDestinationAddImage(dest, img, jpeg ? [kCGImageDestinationLossyCompressionQuality: 0.86] as CFDictionary : nil)
    CGImageDestinationFinalize(dest)
}

/// Draws text with its top-left at (x, y) in the flipped context.
@discardableResult
func text(_ c: CGContext, _ s: String, _ x: CGFloat, _ y: CGFloat, size: CGFloat, font: String = "Futura-Bold",
          color: UInt32 = CREAM, alpha: CGFloat = 1, kern: CGFloat = 0, maxWidth: CGFloat = 0) -> CGFloat {
    var fsize = size
    func line(_ sz: CGFloat) -> CTLine {
        let f = CTFontCreateWithName(font as CFString, sz, nil)
        let attrs: [NSAttributedString.Key: Any] = [
            NSAttributedString.Key(kCTFontAttributeName as String): f,
            NSAttributedString.Key(kCTForegroundColorAttributeName as String): rgb(color, alpha),
            NSAttributedString.Key(kCTKernAttributeName as String): kern,
        ]
        return CTLineCreateWithAttributedString(NSAttributedString(string: s, attributes: attrs))
    }
    var l = line(fsize)
    if maxWidth > 0 {
        while CGFloat(CTLineGetTypographicBounds(l, nil, nil, nil)) > maxWidth && fsize > 8 {
            fsize -= 1; l = line(fsize)
        }
    }
    c.saveGState()
    c.textMatrix = .identity
    c.translateBy(x: x, y: y + fsize)
    c.scaleBy(x: 1, y: -1)
    c.textPosition = .zero
    CTLineDraw(l, c)
    c.restoreGState()
    return CGFloat(CTLineGetTypographicBounds(l, nil, nil, nil))
}

func fill(_ c: CGContext, _ col: UInt32, _ r: CGRect, _ a: CGFloat = 1) { c.setFillColor(rgb(col, a)); c.fill(r) }
func circle(_ c: CGContext, _ col: UInt32, _ cx: CGFloat, _ cy: CGFloat, _ r: CGFloat, _ a: CGFloat = 1) {
    c.setFillColor(rgb(col, a)); c.fillEllipse(in: CGRect(x: cx - r, y: cy - r, width: 2 * r, height: 2 * r))
}
func triangle(_ c: CGContext, _ col: UInt32, _ p: [CGPoint], _ a: CGFloat = 1) {
    c.setFillColor(rgb(col, a)); c.beginPath(); c.addLines(between: p); c.closePath(); c.fillPath()
}

struct RNG { var s: UInt64; mutating func next() -> CGFloat { s = s &* 6364136223846793005 &+ 1442695040888963407; return CGFloat((s >> 33) % 10000) / 10000 } }
func seed(_ str: String) -> RNG { var h: UInt64 = 1469598103934665603; for b in str.utf8 { h = (h ^ UInt64(b)) &* 1099511628211 }; return RNG(s: h) }

// Bauhaus composition used by posters, backdrops and video frames
func composition(_ c: CGContext, _ w: CGFloat, _ h: CGFloat, key: String, t: CGFloat = 0, bg: UInt32? = nil) {
    var r = seed(key)
    let palettes: [[UInt32]] = [[RED, OCHRE, BLUE, CREAM], [BLUE, OCHRE, CREAM, RED], [OLIVE, RED, CREAM, OCHRE],
                                [OCHRE, BLUE, RED, CREAM], [RED, CREAM, BLUE, OLIVE]]
    let pal = palettes[Int(r.next() * CGFloat(palettes.count)) % palettes.count]
    fill(c, bg ?? PANEL, CGRect(x: 0, y: 0, width: w, height: h))
    // big block
    fill(c, pal[0], CGRect(x: w * (0.05 + r.next() * 0.3), y: h * (0.05 + r.next() * 0.2), width: w * 0.5, height: h * 0.45), 0.85)
    // circle (moves with t)
    let cx = w * (0.3 + r.next() * 0.4) + sin(t * 0.9) * w * 0.08
    let cy = h * (0.3 + r.next() * 0.25) + cos(t * 0.7) * h * 0.05
    circle(c, pal[1], cx, cy, min(w, h) * (0.18 + r.next() * 0.12), 0.92)
    // triangle
    let tx = w * (0.1 + r.next() * 0.6), ty = h * (0.45 + r.next() * 0.2), ts = min(w, h) * 0.35
    c.saveGState()
    c.translateBy(x: tx, y: ty); c.rotate(by: t * 0.25 + r.next() * 0.5)
    triangle(c, pal[2], [CGPoint(x: 0, y: -ts / 2), CGPoint(x: ts / 2, y: ts / 2), CGPoint(x: -ts / 2, y: ts / 2)], 0.88)
    c.restoreGState()
    // lines
    c.setStrokeColor(rgb(pal[3], 0.9)); c.setLineWidth(max(2, w * 0.008))
    let ly = h * (0.2 + r.next() * 0.5)
    c.move(to: CGPoint(x: 0, y: ly)); c.addLine(to: CGPoint(x: w, y: ly)); c.strokePath()
    let lx = w * (0.15 + r.next() * 0.7)
    c.move(to: CGPoint(x: lx, y: 0)); c.addLine(to: CGPoint(x: lx, y: h)); c.strokePath()
    // small dot grid
    for i in 0..<5 { circle(c, pal[3], w * 0.82 + CGFloat(i % 3) * w * 0.04, h * 0.08 + CGFloat(i / 3) * w * 0.04, w * 0.008) }
}

// ---------------------------------------------------------------- catalog artwork
struct Art { let id: String; let title: String; let year: String; let tag: String }
func loadCatalog() -> [Art] {
    let p = root + "/cdn/data/seed.json"
    guard let d = FileManager.default.contents(atPath: p),
          let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
          let titles = j["titles"] as? [[String: Any]] else { return [] }
    return titles.map { t in
        Art(id: t["id"] as? String ?? "x", title: t["title"] as? String ?? "",
            year: "\(t["year"] ?? "")", tag: ((t["genres"] as? [String]) ?? []).prefix(2).joined(separator: " · ").uppercased())
    }
}

func poster(_ a: Art) {
    let w = 300, h = 450
    let c = makeContext(w, h)
    composition(c, CGFloat(w), CGFloat(h), key: a.id)
    // lower title band
    fill(c, BG, CGRect(x: 0, y: 300, width: w, height: 150), 0.92)
    fill(c, OCHRE, CGRect(x: 18, y: 318, width: 36, height: 4))
    text(c, a.title.uppercased(), 18, 332, size: 30, font: "Futura-Bold", kern: 1.5, maxWidth: 264)
    text(c, a.tag, 18, 378, size: 13, font: "Futura-Medium", color: MUTED, kern: 2, maxWidth: 264)
    text(c, a.year, 18, 404, size: 15, font: "Futura-Medium", color: OCHRE, kern: 2)
    save(c, "\(cdnImages)/\(a.id)-poster.png")
}

func backdrop(_ a: Art) {
    let w = 1280, h = 720
    let c = makeContext(w, h)
    composition(c, CGFloat(w), CGFloat(h), key: a.id + "-bd", bg: PANEL)
    text(c, a.title.uppercased(), 640, 560, size: 64, font: "Futura-Bold", color: CREAM, alpha: 0.18, kern: 8, maxWidth: 620)
    save(c, "\(cdnImages)/\(a.id)-backdrop.jpg", jpeg: true)
}

func avatar(_ i: Int, _ initials: String, _ col: UInt32) {
    let s = 240
    let c = makeContext(s, s)
    circle(c, col, 120, 120, 120)
    circle(c, BG, 170, 70, 28, 0.35)
    let f = CTFontCreateWithName("Futura-Bold" as CFString, 86, nil)
    let tw = CGFloat(CTLineGetTypographicBounds(CTLineCreateWithAttributedString(
        NSAttributedString(string: initials, attributes: [NSAttributedString.Key(kCTFontAttributeName as String): f])), nil, nil, nil))
    text(c, initials, 120 - tw / 2, 62, size: 86, font: "Futura-Bold", color: CREAM)
    save(c, "\(cdnImages)/live-\(i)-avatar.png")
}

// ---------------------------------------------------------------- Roku UI assets
func navIcons() {
    let s = 48
    // white shapes, tinted in-app via Poster.blendColor
    var c = makeContext(s, s); fill(c, 0xFFFFFF, CGRect(x: 8, y: 8, width: 32, height: 32)); save(c, "\(rokuImages)/icon-home.png")
    c = makeContext(s, s); triangle(c, 0xFFFFFF, [CGPoint(x: 24, y: 6), CGPoint(x: 43, y: 40), CGPoint(x: 5, y: 40)]); save(c, "\(rokuImages)/icon-discover.png")
    c = makeContext(s, s); circle(c, 0xFFFFFF, 24, 24, 18); save(c, "\(rokuImages)/icon-live.png")
    // Retro TV: rounded screen with two antennae
    c = makeContext(s, s); c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(4); c.setLineCap(.round)
    c.addPath(CGPath(roundedRect: CGRect(x: 6, y: 16, width: 36, height: 26), cornerWidth: 6, cornerHeight: 6, transform: nil)); c.strokePath()
    c.move(to: CGPoint(x: 24, y: 15)); c.addLine(to: CGPoint(x: 15, y: 5)); c.strokePath()
    c.move(to: CGPoint(x: 24, y: 15)); c.addLine(to: CGPoint(x: 33, y: 5)); c.strokePath()
    fill(c, 0xFFFFFF, CGRect(x: 14, y: 24, width: 20, height: 10))
    save(c, "\(rokuImages)/icon-retro.png")
    // Recommendation mark: four-pointed diamond star (the agent's picks and reasons), tinted gold in-app.
    // Drawn as an image because the Roku system font has no glyph for U+2726 and shows a box.
    c = makeContext(32, 32)
    let star = CGMutablePath(), cx: CGFloat = 16, cy: CGFloat = 16, r: CGFloat = 15, k: CGFloat = 4.2
    star.move(to: CGPoint(x: cx, y: cy - r))
    star.addQuadCurve(to: CGPoint(x: cx + r, y: cy), control: CGPoint(x: cx + k, y: cy - k))
    star.addQuadCurve(to: CGPoint(x: cx, y: cy + r), control: CGPoint(x: cx + k, y: cy + k))
    star.addQuadCurve(to: CGPoint(x: cx - r, y: cy), control: CGPoint(x: cx - k, y: cy + k))
    star.addQuadCurve(to: CGPoint(x: cx, y: cy - r), control: CGPoint(x: cx - k, y: cy - k))
    star.closeSubpath()
    c.setFillColor(rgb(0xFFFFFF)); c.addPath(star); c.fillPath()
    save(c, "\(rokuImages)/spark.png")
    // Nexus TV: heart (same shape as the intro heart), tinted red in-app
    c = makeContext(s, s); c.setFillColor(rgb(0xFFFFFF)); c.addPath(heartPath(24, 25, 38)); c.fillPath()
    save(c, "\(rokuImages)/icon-nexustv.png")
    // Radio: Braun-style receiver (rounded body, grille dots, tuning line)
    c = makeContext(s, s); c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(4)
    c.addPath(CGPath(roundedRect: CGRect(x: 4, y: 11, width: 40, height: 28), cornerWidth: 7, cornerHeight: 7, transform: nil)); c.strokePath()
    for i in 0..<3 { for j in 0..<3 { circle(c, 0xFFFFFF, 13 + CGFloat(i) * 6, 19 + CGFloat(j) * 6, 2) } }
    fill(c, 0xFFFFFF, CGRect(x: 32, y: 17, width: 3, height: 16))
    save(c, "\(rokuImages)/icon-radio.png")
    // Music: Bauhaus eighth note (circle head, stem, flag)
    c = makeContext(s, s); circle(c, 0xFFFFFF, 17, 36, 8)
    fill(c, 0xFFFFFF, CGRect(x: 22, y: 6, width: 4, height: 31))
    triangle(c, 0xFFFFFF, [CGPoint(x: 26, y: 6), CGPoint(x: 40, y: 15), CGPoint(x: 26, y: 20)])
    save(c, "\(rokuImages)/icon-music.png")
    // Settings / parental controls: padlock (shackle ring + square body)
    c = makeContext(s, s)
    c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(4)
    c.addArc(center: CGPoint(x: 24, y: 20), radius: 9, startAngle: .pi, endAngle: 0, clockwise: false); c.strokePath()
    c.move(to: CGPoint(x: 15, y: 20)); c.addLine(to: CGPoint(x: 15, y: 24)); c.move(to: CGPoint(x: 33, y: 20)); c.addLine(to: CGPoint(x: 33, y: 24)); c.strokePath()
    fill(c, 0xFFFFFF, CGRect(x: 10, y: 23, width: 28, height: 20))
    save(c, "\(rokuImages)/icon-settings.png")
    // detail-page glyphs: My List (+ / check), like (up triangle), dislike (down triangle)
    c = makeContext(32, 32); fill(c, 0xFFFFFF, CGRect(x: 14, y: 5, width: 4, height: 22)); fill(c, 0xFFFFFF, CGRect(x: 5, y: 14, width: 22, height: 4))
    save(c, "\(rokuImages)/glyph-plus.png")
    c = makeContext(32, 32); c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(4); c.setLineCap(.square)
    c.move(to: CGPoint(x: 6, y: 17)); c.addLine(to: CGPoint(x: 13, y: 24)); c.addLine(to: CGPoint(x: 26, y: 9)); c.strokePath()
    save(c, "\(rokuImages)/glyph-check.png")
    c = makeContext(32, 32); triangle(c, 0xFFFFFF, [CGPoint(x: 16, y: 6), CGPoint(x: 28, y: 25), CGPoint(x: 4, y: 25)]); save(c, "\(rokuImages)/glyph-up.png")
    c = makeContext(32, 32); triangle(c, 0xFFFFFF, [CGPoint(x: 4, y: 7), CGPoint(x: 28, y: 7), CGPoint(x: 16, y: 26)]); save(c, "\(rokuImages)/glyph-down.png")
    // intro scanline trails: light-blue-white streak fading to transparent (L = fades toward the left)
    do {
        let tw = 256, th = 4
        for (name, leftFade) in [("trail-l", true), ("trail-r", false)] {
            let tc = makeContext(tw, th)
            for x in 0..<tw {
                let f = CGFloat(x) / CGFloat(tw - 1)
                let a = leftFade ? f : 1 - f
                fill(tc, 0xDCE6FF, CGRect(x: x, y: 0, width: 1, height: th), pow(a, 1.6) * 0.8)
            }
            save(tc, "\(rokuImages)/\(name).png")
        }
    }
    // TV static for channel changes (exact display size so no scaling is needed)
    do {
        let w = 1280, h = 720
        let sc = makeContext(w, h)
        var r = seed("static")
        for y in stride(from: 0, to: h, by: 2) {
            for x in stride(from: 0, to: w, by: 2) {
                let v = r.next()
                sc.setFillColor(CGColor(red: v, green: v, blue: v * 0.95 + 0.05, alpha: 1)); sc.fill(CGRect(x: x, y: y, width: 2, height: 2))
            }
            if y % 6 == 0 { fill(sc, 0x000000, CGRect(x: 0, y: y, width: w, height: 1), 0.35) }
        }
        save(sc, "\(rokuImages)/tv-static.jpg", jpeg: true)
    }
    // small UI glyphs
    c = makeContext(24, 24); triangle(c, 0xFFFFFF, [CGPoint(x: 5, y: 8), CGPoint(x: 19, y: 8), CGPoint(x: 12, y: 17)]); save(c, "\(rokuImages)/caret-down.png")
    c = makeContext(32, 32); triangle(c, 0xFFFFFF, [CGPoint(x: 9, y: 6), CGPoint(x: 27, y: 16), CGPoint(x: 9, y: 26)]); save(c, "\(rokuImages)/glyph-play.png")
    c = makeContext(16, 16); circle(c, 0xFFFFFF, 8, 8, 6); save(c, "\(rokuImages)/dot.png")
    c = makeContext(8, 8); fill(c, 0xFFFFFF, CGRect(x: 0, y: 0, width: 8, height: 8)); save(c, "\(rokuImages)/solid.png")
    // splash background: dark brown with a soft radial glow behind the title
    c = makeContext(1280, 720); fill(c, MIDNIGHT, CGRect(x: 0, y: 0, width: 1280, height: 720))
    let grad = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB)!, colors: [rgb(MIDNIGHT_GLOW, 0.85), rgb(MIDNIGHT, 0)] as CFArray, locations: [0, 1])!
    c.drawRadialGradient(grad, startCenter: CGPoint(x: 640, y: 355), startRadius: 0, endCenter: CGPoint(x: 640, y: 355), endRadius: 620, options: [])
    c.setFillColor(rgb(0xFFFFFF, 0.018)); for y in stride(from: 0, to: 720, by: 4) { c.fill(CGRect(x: 0, y: y, width: 1280, height: 1)) }
    save(c, "\(rokuImages)/splash-bg.png")
    // circular avatar mask-ring
    c = makeContext(96, 96); c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(4); c.strokeEllipse(in: CGRect(x: 2, y: 2, width: 92, height: 92)); save(c, "\(rokuImages)/ring.png")
    // white disc the Live cards tint per channel and letter with the streamer's initials
    c = makeContext(160, 160); circle(c, 0xFFFFFF, 80, 80, 79); save(c, "\(rokuImages)/avatar-disc.png")
}

/// 9-patch focus frame (1px marker border: top/left = stretch regions).
func focusNinePatch() {
    let n = 34
    let c = makeContext(n, n)
    c.setStrokeColor(rgb(OCHRE)); c.setLineWidth(4)
    c.stroke(CGRect(x: 3, y: 3, width: n - 6, height: n - 6))
    // markers
    c.setFillColor(rgb(0x000000))
    c.fill(CGRect(x: 12, y: 0, width: 10, height: 1)); c.fill(CGRect(x: 0, y: 12, width: 1, height: 10))
    save(c, "\(rokuImages)/focus.9.png")
}

func fadeH(_ name: String, _ w: Int, _ h: Int) {      // bg (left) -> transparent (right)
    let c = makeContext(w, h)
    for x in 0..<w { let a = 1 - pow(CGFloat(x) / CGFloat(w), 1.6); fill(c, BG, CGRect(x: x, y: 0, width: 1, height: h), a) }
    save(c, "\(rokuImages)/\(name).png")
}
func fadeV(_ name: String, _ w: Int, _ h: Int) {      // transparent (top) -> bg (bottom)
    let c = makeContext(w, h)
    for y in 0..<h { let a = pow(CGFloat(y) / CGFloat(h), 1.4); fill(c, BG, CGRect(x: 0, y: y, width: w, height: 1), a) }
    save(c, "\(rokuImages)/\(name).png")
}

func gradients() {
    // exact display sizes (no stretching needed, works in every renderer)
    fadeH("home-fade-left", 460, 330); fadeV("home-fade-bottom", 680, 160)
    fadeH("det-fade-left", 640, 506); fadeV("det-fade-bottom", 900, 210)
    // left fade (bg -> transparent) for hero overlay
    var c = makeContext(640, 8)
    for x in 0..<640 { let a = 1 - pow(CGFloat(x) / 640, 1.6); fill(c, BG, CGRect(x: x, y: 0, width: 1, height: 8), a) }
    save(c, "\(rokuImages)/fade-left.png")
    c = makeContext(8, 240)
    for y in 0..<240 { let a = pow(CGFloat(y) / 240, 1.4); fill(c, BG, CGRect(x: 0, y: y, width: 8, height: 1), a) }
    save(c, "\(rokuImages)/fade-bottom.png")
    c = makeContext(8, 260)
    for y in 0..<260 { let a = 0.85 - pow(CGFloat(y) / 260, 0.8) * 0.85; fill(c, 0x000000, CGRect(x: 0, y: y, width: 8, height: 1), a) }
    save(c, "\(rokuImages)/fade-top-black.png")
}

// ---------------------------------------------------------------- NEXUS letters (original geometric "retro-future" design)
/// Polyline with rounded corners (radius per vertex, 0 = sharp).
func roundedPolyline(_ pts: [CGPoint], _ radii: [CGFloat]) -> CGPath {
    let p = CGMutablePath()
    p.move(to: pts[0])
    for i in 1..<pts.count {
        if i < pts.count - 1 && radii[i] > 0 { p.addArc(tangent1End: pts[i], tangent2End: pts[i + 1], radius: radii[i]) }
        else { p.addLine(to: pts[i]) }
    }
    return p
}

func letterPaths(_ ch: Character, _ x0: CGFloat, _ y0: CGFloat, _ w: CGFloat, _ h: CGFloat, _ sw: CGFloat) -> [CGPath] {
    let l = x0 + sw / 2, r = x0 + w - sw / 2, t = y0 + sw / 2, b = y0 + h - sw / 2, m = y0 + h / 2
    let R: CGFloat = 26 * (h / 120)
    func lines(_ pts: [CGPoint]) -> CGPath { let p = CGMutablePath(); p.addLines(between: pts); return p }
    switch ch {
    case "N": return [lines([CGPoint(x: l, y: b + sw / 2), CGPoint(x: l, y: t), CGPoint(x: r, y: b), CGPoint(x: r, y: t - sw / 2)])]
    case "E": return [lines([CGPoint(x: r, y: t), CGPoint(x: l, y: t), CGPoint(x: l, y: b), CGPoint(x: r, y: b)]),
                      lines([CGPoint(x: l, y: m), CGPoint(x: r - w * 0.12, y: m)])]
    case "X": return [lines([CGPoint(x: l, y: t), CGPoint(x: r, y: b)]), lines([CGPoint(x: r, y: t), CGPoint(x: l, y: b)])]
    case "U": return [roundedPolyline([CGPoint(x: l, y: t - sw / 2), CGPoint(x: l, y: b), CGPoint(x: r, y: b), CGPoint(x: r, y: t - sw / 2)], [0, R, R, 0])]
    case "S": return [roundedPolyline([CGPoint(x: r, y: t), CGPoint(x: l, y: t), CGPoint(x: l, y: m), CGPoint(x: r, y: m),
                                       CGPoint(x: r, y: b), CGPoint(x: l, y: b)], [0, R, R, R, R, 0])]
    default: return []
    }
}

func nexusLetters() {
    let W = 190, H = 170, lw: CGFloat = 150, lh: CGFloat = 120, sw: CGFloat = 13
    for ch in "NEXUS" {
        let c = makeContext(W, H)
        let paths = letterPaths(ch, (CGFloat(W) - lw) / 2, (CGFloat(H) - lh) / 2, lw, lh, sw)
        c.setLineCap(.butt); c.setLineJoin(.miter); c.setMiterLimit(2.2)
        // glow pass
        c.setShadow(offset: .zero, blur: 16, color: rgb(0xBFD8FF, 0.85))
        c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(sw)
        for p in paths { c.addPath(p); c.strokePath() }
        // crisp pass
        c.setShadow(offset: .zero, blur: 0, color: nil)
        for p in paths { c.addPath(p); c.strokePath() }
        // thin inner sheen line
        c.setStrokeColor(rgb(0xDCE8FF, 0.9)); c.setLineWidth(2)
        for p in paths { c.addPath(p); c.strokePath() }
        save(c, "\(rokuImages)/letter-\(ch).png")
    }
    // full logo for channel art
    func logo(_ c: CGContext, _ cx: CGFloat, _ cy: CGFloat, _ scale: CGFloat) {
        let lw = 150 * scale, lh = 120 * scale, gap = 30 * scale, sw = 13 * scale
        let total = 5 * lw + 4 * gap
        var x = cx - total / 2
        c.setLineJoin(.miter); c.setMiterLimit(2.2); c.setLineWidth(sw)
        c.setShadow(offset: .zero, blur: 14 * scale + 2, color: rgb(0xBFD8FF, 0.8)); c.setStrokeColor(rgb(0xFFFFFF))
        for ch in "NEXUS" { for p in letterPaths(ch, x, cy - lh / 2, lw, lh, sw) { c.addPath(p); c.strokePath() }; x += lw + gap }
        c.setShadow(offset: .zero, blur: 0, color: nil)
    }
    var c = makeContext(290, 218); fill(c, MIDNIGHT, CGRect(x: 0, y: 0, width: 290, height: 218)); logo(c, 145, 109, 0.28)
    save(c, "\(rokuImages)/channel-poster_hd.png")
    c = makeContext(1280, 720); fill(c, MIDNIGHT, CGRect(x: 0, y: 0, width: 1280, height: 720)); save(c, "\(rokuImages)/splash_hd.png")
    c = makeContext(1920, 1080); fill(c, MIDNIGHT, CGRect(x: 0, y: 0, width: 1920, height: 1080)); save(c, "\(rokuImages)/splash_fhd.png")
    c = makeContext(540, 405); fill(c, MIDNIGHT, CGRect(x: 0, y: 0, width: 540, height: 405)); logo(c, 270, 202, 0.52)
    save(c, "\(rokuImages)/channel-poster_fhd.png")
    c = makeContext(1100, 220); logo(c, 550, 110, 1.0); save(c, "\(rokuImages)/nexus-logo.png")
    c = makeContext(360, 80); logo(c, 180, 40, 0.34); save(c, "\(rokuImages)/nexus-logo-small.png")
}

// ---------------------------------------------------------------- video rendering (H.264 via AVAssetWriter)
func renderVideo(path: String, w: Int, h: Int, fps: Int32, seconds: Int, draw: (CGContext, Int, CGFloat) -> Void) {
    try? FileManager.default.removeItem(atPath: path)
    let writer = try! AVAssetWriter(outputURL: URL(fileURLWithPath: path), fileType: .mp4)
    let settings: [String: Any] = [
        AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: w, AVVideoHeightKey: h,
        AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: w >= 1920 ? 6_000_000 : 3_000_000,
                                          AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
                                          AVVideoMaxKeyFrameIntervalKey: Int(fps) * 2],
    ]
    let input = AVAssetWriterInput(mediaType: .video, outputSettings: settings)
    input.expectsMediaDataInRealTime = false
    let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: w, kCVPixelBufferHeightKey as String: h])
    writer.add(input)
    writer.shouldOptimizeForNetworkUse = true  // moov atom up front -> fast start over HTTP
    writer.startWriting(); writer.startSession(atSourceTime: .zero)
    let frames = seconds * Int(fps)
    for f in 0..<frames {
        while !input.isReadyForMoreMediaData { usleep(2000) }
        var pb: CVPixelBuffer?
        CVPixelBufferPoolCreatePixelBuffer(nil, adaptor.pixelBufferPool!, &pb)
        guard let buf = pb else { continue }
        CVPixelBufferLockBaseAddress(buf, [])
        let c = CGContext(data: CVPixelBufferGetBaseAddress(buf), width: w, height: h, bitsPerComponent: 8,
                          bytesPerRow: CVPixelBufferGetBytesPerRow(buf), space: CGColorSpace(name: CGColorSpace.sRGB)!,
                          bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        c.translateBy(x: 0, y: CGFloat(h)); c.scaleBy(x: 1, y: -1)
        draw(c, f, CGFloat(f) / CGFloat(fps))
        CVPixelBufferUnlockBaseAddress(buf, [])
        adaptor.append(buf, withPresentationTime: CMTime(value: CMTimeValue(f), timescale: fps))
    }
    input.markAsFinished()
    let sem = DispatchSemaphore(value: 0)
    writer.finishWriting { sem.signal() }
    sem.wait()
    print("  wrote \(path) (\(writer.status == .completed ? "ok" : "FAILED: \(String(describing: writer.error))"))")
}

func tc(_ t: CGFloat) -> String { let s = Int(t); return String(format: "%02d:%02d", s / 60, s % 60) }

func demoVideos() {
    print("rendering demo content (1080p)…")
    renderVideo(path: "\(cdnVideos)/nexus-signal-1080p.mp4", w: 1920, h: 1080, fps: 24, seconds: 90) { c, f, t in
        composition(c, 1920, 1080, key: "nexus-signal-video", t: t, bg: NAVY)
        fill(c, 0x000000, CGRect(x: 0, y: 860, width: 1920, height: 220), 0.55)
        text(c, "NEXUS SIGNAL", 96, 890, size: 64, font: "Futura-Bold", kern: 10)
        text(c, "1920×1080 · 24 fps · served by NEXUS CDN", 96, 976, size: 30, font: "Futura-Medium", color: MUTED, kern: 2)
        text(c, tc(t), 1560, 880, size: 120, font: "Menlo-Bold", color: OCHRE)
        // progress bar with midroll marker at 45s
        fill(c, CREAM, CGRect(x: 0, y: 1072, width: 1920, height: 8), 0.25)
        fill(c, OCHRE, CGRect(x: 0, y: 1072, width: 1920 * t / 90, height: 8))
        fill(c, RED, CGRect(x: 1920 * 45 / 90 - 4, y: 1060, width: 8, height: 20))
        if t >= 40 && t < 45 { text(c, "MID-ROLL BREAK IN \(Int(45 - t) + 1)…", 96, 60, size: 44, font: "Futura-Bold", color: RED, kern: 4) }
    }
    renderVideo(path: "\(cdnVideos)/bauhaus-motion-1080p.mp4", w: 1920, h: 1080, fps: 24, seconds: 60) { c, f, t in
        composition(c, 1920, 1080, key: "bauhaus-\(Int(t / 6))", t: t * 2, bg: PANEL)
        text(c, "FORM FOLLOWS FUNCTION", 96, 950, size: 56, font: "Futura-Bold", kern: 12)
        text(c, tc(t), 1640, 960, size: 56, font: "Menlo-Bold", color: OCHRE)
    }
}

func demoAds() {
    print("rendering demo ads (10s, 1080p)…")
    let ads: [(String, String, UInt32, UInt32)] = [("ORBITAL COFFEE", "Brewed in low orbit.", OCHRE, BG),
                                                   ("KINETIC MOTORS", "Motion, refined.", RED, CREAM),
                                                   ("OFF-WORLD COLONIES", "A new life awaits.", BLUE, CREAM)]
    for (i, ad) in ads.enumerated() {
        renderVideo(path: "\(cdnAds)/nexus-ad-\(i + 1).mp4", w: 1920, h: 1080, fps: 24, seconds: 10) { c, f, t in
            fill(c, ad.2, CGRect(x: 0, y: 0, width: 1920, height: 1080))
            let p = min(1, t / 1.2)
            circle(c, ad.3, 1500, 540, 320 * p, 0.25)
            fill(c, ad.3, CGRect(x: 0, y: 700, width: 1920 * p, height: 14), 0.8)
            text(c, ad.0, 120, 420, size: 110, font: "Futura-Bold", color: ad.3, kern: 8, maxWidth: 1500)
            text(c, ad.1, 124, 560, size: 52, font: "Futura-Medium", color: ad.3, alpha: min(1, max(0, (t - 0.8) / 0.8)), kern: 3)
            text(c, "DEMO AD \(i + 1) · 10s · NEXUS CDN", 124, 760, size: 30, font: "Futura-Medium", color: ad.3, alpha: 0.7, kern: 4)
        }
    }
}

// ---------------------------------------------------------------- intro heart (rises from the final "S")
// 144x144 px = 72x72 design px at 2x; the heart is 26 design px wide, centred, with a soft red glow.
func heartPath(_ cx: CGFloat, _ cy: CGFloat, _ size: CGFloat) -> CGPath {
    let w = size, h = size * 0.9
    let p = CGMutablePath()
    let top = cy - h * 0.5, bottom = cy + h * 0.5
    p.move(to: CGPoint(x: cx, y: bottom))
    p.addCurve(to: CGPoint(x: cx - w * 0.5, y: top + h * 0.32), control1: CGPoint(x: cx - w * 0.12, y: bottom - h * 0.22), control2: CGPoint(x: cx - w * 0.5, y: top + h * 0.62))
    p.addArc(center: CGPoint(x: cx - w * 0.25, y: top + h * 0.28), radius: w * 0.25, startAngle: .pi * 1.02, endAngle: .pi * 2, clockwise: false)
    p.addArc(center: CGPoint(x: cx + w * 0.25, y: top + h * 0.28), radius: w * 0.25, startAngle: .pi, endAngle: .pi * 1.98, clockwise: false)
    p.addCurve(to: CGPoint(x: cx, y: bottom), control1: CGPoint(x: cx + w * 0.5, y: top + h * 0.62), control2: CGPoint(x: cx + w * 0.12, y: bottom - h * 0.22))
    p.closeSubpath()
    return p
}

// ---------------------------------------------------------------- NEXUS Radio (Braun-inspired receiver)
// The scale geometry here must match RadioView.brs: x0 = 48, x1 = 532, FM 87.5-108 MHz, AM 520-1620 kHz.
let RADIO_LED: UInt32 = 0xFF6A1A, RADIO_BODY: UInt32 = 0xE7E3DA, RADIO_INK: UInt32 = 0x3A3732
func roundRect(_ c: CGContext, _ r: CGRect, _ rad: CGFloat) -> CGPath {
    CGPath(roundedRect: r, cornerWidth: rad, cornerHeight: rad, transform: nil)
}
func radioDigits() {
    // 7-segment digits, white (tinted in-app), slight forward slant
    let segs: [Character: String] = ["0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
                                     "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g"]
    let t: CGFloat = 10, g: CGFloat = 2
    func hseg(_ c: CGContext, _ x0: CGFloat, _ x1: CGFloat, _ y: CGFloat) {
        triangle(c, 0xFFFFFF, [CGPoint(x: x0, y: y), CGPoint(x: x0 + t / 2, y: y - t / 2), CGPoint(x: x1 - t / 2, y: y - t / 2),
                               CGPoint(x: x1, y: y), CGPoint(x: x1 - t / 2, y: y + t / 2), CGPoint(x: x0 + t / 2, y: y + t / 2)])
    }
    func vseg(_ c: CGContext, _ x: CGFloat, _ y0: CGFloat, _ y1: CGFloat) {
        triangle(c, 0xFFFFFF, [CGPoint(x: x, y: y0), CGPoint(x: x + t / 2, y: y0 + t / 2), CGPoint(x: x + t / 2, y: y1 - t / 2),
                               CGPoint(x: x, y: y1), CGPoint(x: x - t / 2, y: y1 - t / 2), CGPoint(x: x - t / 2, y: y0 + t / 2)])
    }
    for (ch, on) in segs {
        let c = makeContext(72, 108)
        c.concatenate(CGAffineTransform(a: 1, b: 0, c: -0.1, d: 1, tx: 13, ty: 0))     // italic slant
        let L: CGFloat = 5, R: CGFloat = 55, T: CGFloat = 5, M: CGFloat = 54, B: CGFloat = 103
        for s in on {
            switch s {
            case "a": hseg(c, L + g, R - g, T)
            case "g": hseg(c, L + g, R - g, M)
            case "d": hseg(c, L + g, R - g, B)
            case "f": vseg(c, L, T + g, M - g)
            case "b": vseg(c, R, T + g, M - g)
            case "e": vseg(c, L, M + g, B - g)
            default: vseg(c, R, M + g, B - g)
            }
        }
        save(c, "\(rokuImages)/led-\(ch == "-" ? "minus" : String(ch)).png")
    }
    let d = makeContext(24, 108); circle(d, 0xFFFFFF, 10, 101, 6); save(d, "\(rokuImages)/led-dot.png")
}
func radioAssets() {
    radioDigits()
    // receiver body: warm off-white, soft top light, hairline edge
    var c = makeContext(944, 548)
    c.addPath(roundRect(c, CGRect(x: 0, y: 0, width: 944, height: 548), 28)); c.clip()
    let grad = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: [rgb(0xF2EFE8), rgb(RADIO_BODY), rgb(0xD9D4C9)] as CFArray,
                          locations: [0, 0.5, 1])!
    c.drawLinearGradient(grad, start: CGPoint(x: 0, y: 0), end: CGPoint(x: 0, y: 548), options: [])
    c.resetClip()
    c.setStrokeColor(rgb(0xBDB7AB)); c.setLineWidth(2)
    c.addPath(roundRect(c, CGRect(x: 1, y: 1, width: 942, height: 546), 27)); c.strokePath()
    save(c, "\(rokuImages)/radio-body.png")
    // LED display glass
    c = makeContext(552, 196)
    c.addPath(roundRect(c, CGRect(x: 0, y: 0, width: 552, height: 196), 14)); c.clip()
    fill(c, 0x100E0C, CGRect(x: 0, y: 0, width: 552, height: 196))
    triangle(c, 0xFFFFFF, [CGPoint(x: 0, y: 0), CGPoint(x: 230, y: 0), CGPoint(x: 120, y: 196), CGPoint(x: 0, y: 196)], 0.035)   // glass sheen
    c.resetClip()
    c.setStrokeColor(rgb(0x000000, 0.55)); c.setLineWidth(3)
    c.addPath(roundRect(c, CGRect(x: 1.5, y: 1.5, width: 549, height: 193), 13)); c.strokePath()
    save(c, "\(rokuImages)/radio-glass.png")
    // perforated speaker grille
    c = makeContext(320, 332)
    var y: CGFloat = 12
    while y < 328 { var x: CGFloat = 12; while x < 316 { circle(c, 0x2B2925, x, y, 4.4); x += 14 }; y += 14 }
    save(c, "\(rokuImages)/radio-grille.png")
    // preset keys (off-white / Braun orange) and the focus ring
    for (name, top, bot) in [("radio-key", UInt32(0xF7F5F0), UInt32(0xD6D1C6)), ("radio-key-on", UInt32(0xFF8A3D), UInt32(0xD9541A))] {
        c = makeContext(64, 64)
        circle(c, 0x000000, 32, 34, 30, 0.18)
        c.addEllipse(in: CGRect(x: 3, y: 2, width: 58, height: 58)); c.clip()
        let g2 = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: [rgb(top), rgb(bot)] as CFArray, locations: [0, 1])!
        c.drawLinearGradient(g2, start: CGPoint(x: 0, y: 2), end: CGPoint(x: 0, y: 60), options: [])
        c.resetClip()
        save(c, "\(rokuImages)/\(name).png")
    }
    c = makeContext(80, 80); c.setStrokeColor(rgb(0xFFFFFF)); c.setLineWidth(4)
    c.addEllipse(in: CGRect(x: 4, y: 4, width: 72, height: 72)); c.strokePath(); save(c, "\(rokuImages)/radio-ring.png")
    // tuning scale: FM row on top, AM row below
    c = makeContext(552, 120)
    c.addPath(roundRect(c, CGRect(x: 0, y: 0, width: 552, height: 120), 10)); c.setFillColor(rgb(0xF3F0EA)); c.fillPath()
    let x0: CGFloat = 48, x1: CGFloat = 532
    func fx(_ f: CGFloat) -> CGFloat { x0 + (f - 87.5) / (108 - 87.5) * (x1 - x0) }
    func ax(_ f: CGFloat) -> CGFloat { x0 + (f - 520) / (1620 - 520) * (x1 - x0) }
    _ = text(c, "FM", 12, 30, size: 13, font: "Futura-Bold", color: RADIO_INK)
    _ = text(c, "AM", 12, 88, size: 13, font: "Futura-Bold", color: RADIO_INK)
    var f: CGFloat = 88
    while f <= 108.01 {
        let major = Int((f * 2).rounded()) % 8 == 0
        fill(c, RADIO_INK, CGRect(x: fx(f) - 0.75, y: major ? 32 : 39, width: 1.5, height: major ? 14 : 7))
        if major { _ = text(c, String(Int(f)), fx(f) - 9, 12, size: 12, font: "Futura-Medium", color: RADIO_INK) }
        f += 0.5
    }
    fill(c, 0xCFC9BD, CGRect(x: 12, y: 59, width: 528, height: 1))
    var a: CGFloat = 550
    while a <= 1600 {
        let major = Int(a) % 200 == 0
        fill(c, RADIO_INK, CGRect(x: ax(a) - 0.75, y: major ? 92 : 99, width: 1.5, height: major ? 14 : 7))
        if major { _ = text(c, String(Int(a)), ax(a) - (a >= 1000 ? 14 : 10), 71, size: 12, font: "Futura-Medium", color: RADIO_INK) }
        a += 50
    }
    save(c, "\(rokuImages)/radio-scale.png")
}


// ---------------------------------------------------------------- NEXUS Amp (classic desktop-player skin for Music)
func ampAssets() {
    // analyzer gradient: green at the bottom, yellow, red at the top
    var c = makeContext(16, 256)
    let g = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                       colors: [rgb(0xFF2A10), rgb(0xF2D21A), rgb(0x3BD62A), rgb(0x169A2A)] as CFArray, locations: [0, 0.35, 0.72, 1])!
    c.drawLinearGradient(g, start: CGPoint(x: 0, y: 0), end: CGPoint(x: 0, y: 256), options: [])
    save(c, "\(rokuImages)/amp-grad.png")
    // title-bar grip: fine horizontal ridges (white, tinted in-app)
    c = makeContext(200, 12)
    for y in stride(from: 1, to: 12, by: 3) { fill(c, 0xFFFFFF, CGRect(x: 0, y: y, width: 200, height: 1)) }
    save(c, "\(rokuImages)/amp-grip.png")
    // bevelled button (normal / lit)
    for (name, top, bot) in [("amp-btn", UInt32(0x8C8CA0), UInt32(0x464658)), ("amp-btn-on", UInt32(0xE8C46A), UInt32(0x9A6E1E))] {
        c = makeContext(52, 36)
        let gb = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: [rgb(top), rgb(bot)] as CFArray, locations: [0, 1])!
        c.drawLinearGradient(gb, start: CGPoint(x: 0, y: 0), end: CGPoint(x: 0, y: 36), options: [])
        fill(c, 0xFFFFFF, CGRect(x: 0, y: 0, width: 52, height: 1), 0.55); fill(c, 0xFFFFFF, CGRect(x: 0, y: 0, width: 1, height: 36), 0.4)
        fill(c, 0x000000, CGRect(x: 0, y: 35, width: 52, height: 1), 0.7); fill(c, 0x000000, CGRect(x: 51, y: 0, width: 1, height: 36), 0.6)
        save(c, "\(rokuImages)/\(name).png")
    }
    // slider thumb
    c = makeContext(28, 14)
    let gt = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: [rgb(0xF0D890), rgb(0xA07828)] as CFArray, locations: [0, 1])!
    c.drawLinearGradient(gt, start: CGPoint(x: 0, y: 0), end: CGPoint(x: 0, y: 14), options: [])
    fill(c, 0x000000, CGRect(x: 0, y: 13, width: 28, height: 1), 0.6)
    for x in [10, 13, 16] { fill(c, 0x5A4010, CGRect(x: x, y: 4, width: 1, height: 6)) }
    save(c, "\(rokuImages)/amp-thumb.png")
    // transport glyphs (white, 24x24)
    func glyph(_ name: String, _ draw: (CGContext) -> Void) { let gc = makeContext(24, 24); draw(gc); save(gc, "\(rokuImages)/amp-\(name).png") }
    glyph("prev") { gc in fill(gc, 0xFFFFFF, CGRect(x: 3, y: 5, width: 3, height: 14))
        triangle(gc, 0xFFFFFF, [CGPoint(x: 13, y: 5), CGPoint(x: 13, y: 19), CGPoint(x: 6, y: 12)])
        triangle(gc, 0xFFFFFF, [CGPoint(x: 21, y: 5), CGPoint(x: 21, y: 19), CGPoint(x: 14, y: 12)]) }
    glyph("play") { gc in triangle(gc, 0xFFFFFF, [CGPoint(x: 6, y: 4), CGPoint(x: 6, y: 20), CGPoint(x: 20, y: 12)]) }
    glyph("pause") { gc in fill(gc, 0xFFFFFF, CGRect(x: 6, y: 5, width: 4, height: 14)); fill(gc, 0xFFFFFF, CGRect(x: 14, y: 5, width: 4, height: 14)) }
    glyph("stop") { gc in fill(gc, 0xFFFFFF, CGRect(x: 6, y: 6, width: 12, height: 12)) }
    glyph("next") { gc in triangle(gc, 0xFFFFFF, [CGPoint(x: 3, y: 5), CGPoint(x: 3, y: 19), CGPoint(x: 10, y: 12)])
        triangle(gc, 0xFFFFFF, [CGPoint(x: 11, y: 5), CGPoint(x: 11, y: 19), CGPoint(x: 18, y: 12)])
        fill(gc, 0xFFFFFF, CGRect(x: 18, y: 5, width: 3, height: 14)) }
    glyph("eject") { gc in triangle(gc, 0xFFFFFF, [CGPoint(x: 4, y: 14), CGPoint(x: 20, y: 14), CGPoint(x: 12, y: 5)])
        fill(gc, 0xFFFFFF, CGRect(x: 4, y: 16, width: 16, height: 3)) }
}

func introHeart() {
    let s: CGFloat = 2, c = makeContext(144, 144)
    c.scaleBy(x: s, y: s)
    c.setShadow(offset: .zero, blur: 16 * s, color: rgb(0xE04A3F, 0.85))
    c.setFillColor(rgb(0xE04A3F)); c.addPath(heartPath(36, 36, 26)); c.fillPath()
    c.setShadow(offset: .zero, blur: 0, color: nil)
    c.setFillColor(rgb(0xFFFFFF, 0.28)); c.fillEllipse(in: CGRect(x: 36 - 26 * 0.36, y: 36 - 26 * 0.36, width: 26 * 0.18, height: 26 * 0.14))
    save(c, "\(rokuImages)/intro-heart.png")
}

// ---------------------------------------------------------------- main
if mode == "art" || mode == "all" {
    print("artwork…")
    for a in loadCatalog() { poster(a); backdrop(a) }
    avatar(1, "XQ", RED); avatar(2, "AR", BLUE); avatar(3, "AM", OCHRE)
    navIcons(); focusNinePatch(); gradients(); nexusLetters(); introHeart(); radioAssets(); ampAssets()
}
if mode == "brand" { navIcons(); nexusLetters(); introHeart(); radioAssets(); ampAssets() }   // icon, splash and intro artwork only
/// One 1080p clip per catalog title / episode that has a local media/videos/*-1080p.mp4 source.
func catalogVideos() {
    let p = root + "/cdn/data/seed.json"
    guard let d = FileManager.default.contents(atPath: p),
          let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
          let titles = j["titles"] as? [[String: Any]] else { return }
    var jobs: [(String, String, String, Int)] = []   // (file, heading, sub, seconds)
    for t in titles {
        let name = (t["title"] as? String ?? "").uppercased()
        if let v = t["video"] as? String, v.hasPrefix("media/videos/") {
            jobs.append((v, name, "FEATURE · 1080p", (t["durationSeconds"] as? Int) ?? 90))
        }
        for e in (t["episodes"] as? [[String: Any]]) ?? [] {
            if let v = e["video"] as? String, v.hasPrefix("media/videos/") {
                jobs.append((v, name, "EPISODE \(e["episode"] ?? 1) · \((e["title"] as? String ?? "").uppercased())", 45))
            }
        }
    }
    for (file, heading, sub, secs) in jobs {
        var path = root + "/cdn/" + file
        if file.hasSuffix(".mkv") {   // AVFoundation writes MP4; tools/mp4_to_mkv.py remuxes it afterwards
            try? FileManager.default.createDirectory(atPath: root + "/tools/build/mkv-src", withIntermediateDirectories: true)
            path = root + "/tools/build/mkv-src/" + ((file as NSString).lastPathComponent as NSString).deletingPathExtension + ".mp4"
        }
        if file.contains("nexus-signal") || file.contains("bauhaus-motion") { continue }   // rendered by demoVideos()
        if args.count > 3 && args[3] == "skip-existing" && (FileManager.default.fileExists(atPath: path) || FileManager.default.fileExists(atPath: root + "/cdn/" + file)) { continue }
        renderVideo(path: path, w: 1920, h: 1080, fps: 24, seconds: secs) { c, f, t in
            composition(c, 1920, 1080, key: file + "-\(Int(t / 15))", t: t, bg: PANEL)
            fill(c, 0x000000, CGRect(x: 0, y: 860, width: 1920, height: 220), 0.55)
            text(c, heading, 96, 890, size: 60, font: "Futura-Bold", kern: 8, maxWidth: 1350)
            text(c, sub + " · NEXUS CDN DEMO", 96, 970, size: 28, font: "Futura-Medium", color: MUTED, kern: 2, maxWidth: 1350)
            text(c, tc(t), 1600, 890, size: 96, font: "Menlo-Bold", color: OCHRE)
            fill(c, CREAM, CGRect(x: 0, y: 1072, width: 1920, height: 8), 0.25)
            fill(c, OCHRE, CGRect(x: 0, y: 1072, width: 1920 * t / CGFloat(secs), height: 8))
        }
    }
}

if mode == "video" || mode == "all" { demoAds(); demoVideos(); catalogVideos() }
if mode == "catalog" { catalogVideos() }
print("done")

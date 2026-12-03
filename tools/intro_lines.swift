// Preview renderer for the "scanline assembly" NEXUS intro (7 s, synced to the orchestral cue).
// Each letter is sliced into horizontal scanline segments that stream in alternately from the
// left and right with motion trails, decelerate and lock into place; letters complete at
// 2.1 / 2.7 / 3.3 / 3.9 / 4.5 s (the celesta lock-ins), tutti at 4.6 s.
//
//   swiftc -O tools/intro_lines.swift -o tools/build/intro_lines
//   tools/build/intro_lines <projectRoot> <out.gif> [fps=20] [width=800]
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

let A = CommandLine.arguments
let root = A.count > 1 ? A[1] : FileManager.default.currentDirectoryPath
let outPath = A.count > 2 ? A[2] : root + "/previews/nexus-intro-lines.gif"
let fps = A.count > 3 ? Double(A[3]) ?? 20 : 20
let outW = A.count > 4 ? Int(A[4]) ?? 800 : 800
let outH = outW * 9 / 16
let S = CGFloat(outW) / 1280                         // design space is 1280x720
let DUR = 7.0
let STOPS = (0..<5).map { 2.10 + 0.60 * Double($0) }
let FINAL = STOPS[4] + 0.10

func rgb(_ h: UInt32, _ a: CGFloat = 1) -> CGColor {
    CGColor(red: CGFloat((h >> 16) & 255) / 255, green: CGFloat((h >> 8) & 255) / 255, blue: CGFloat(h & 255) / 255, alpha: a)
}
func clamp(_ v: Double, _ a: Double = 0, _ b: Double = 1) -> Double { min(b, max(a, v)) }
func easeOutCubic(_ p: Double) -> Double { 1 - pow(1 - p, 3) }
func easeOutExpo(_ p: Double) -> Double { p >= 1 ? 1 : 1 - pow(2, -10 * p) }

// ---------------------------------------------------------------- NEXUS letter geometry (same as media_gen.swift)
func roundedPolyline(_ pts: [CGPoint], _ radii: [CGFloat]) -> CGPath {
    let p = CGMutablePath(); p.move(to: pts[0])
    for i in 1..<pts.count {
        if i < pts.count - 1 && radii[i] > 0 { p.addArc(tangent1End: pts[i], tangent2End: pts[i + 1], radius: radii[i]) } else { p.addLine(to: pts[i]) }
    }
    return p
}
func letterPaths(_ ch: Character, _ x0: CGFloat, _ y0: CGFloat, _ w: CGFloat, _ h: CGFloat, _ sw: CGFloat) -> [CGPath] {
    let l = x0 + sw / 2, r = x0 + w - sw / 2, t = y0 + sw / 2, b = y0 + h - sw / 2, m = y0 + h / 2
    let R: CGFloat = 26 * (h / 120)
    func lines(_ pts: [CGPoint]) -> CGPath { let p = CGMutablePath(); p.addLines(between: pts); return p }
    switch ch {
    case "N": return [lines([CGPoint(x: l, y: b + sw / 2), CGPoint(x: l, y: t), CGPoint(x: r, y: b), CGPoint(x: r, y: t - sw / 2)])]
    case "E": return [lines([CGPoint(x: r, y: t), CGPoint(x: l, y: t), CGPoint(x: l, y: b), CGPoint(x: r, y: b)]), lines([CGPoint(x: l, y: m), CGPoint(x: r - w * 0.12, y: m)])]
    case "X": return [lines([CGPoint(x: l, y: t), CGPoint(x: r, y: b)]), lines([CGPoint(x: r, y: t), CGPoint(x: l, y: b)])]
    case "U": return [roundedPolyline([CGPoint(x: l, y: t - sw / 2), CGPoint(x: l, y: b), CGPoint(x: r, y: b), CGPoint(x: r, y: t - sw / 2)], [0, R, R, 0])]
    case "S": return [roundedPolyline([CGPoint(x: r, y: t), CGPoint(x: l, y: t), CGPoint(x: l, y: m), CGPoint(x: r, y: m), CGPoint(x: r, y: b), CGPoint(x: l, y: b)], [0, R, R, R, R, 0])]
    default: return []
    }
}

// letters laid out exactly like the app's splash (design coordinates, y down)
let LW: CGFloat = 150, LH: CGFloat = 120, SW: CGFloat = 13
let letterX = (0..<5).map { CGFloat(205 + 180 * $0) }
let letterY: CGFloat = 295
let word = Array("NEXUS")

// ---------------------------------------------------------------- scanline segments from a glyph mask
struct Seg { let letter: Int; let band: Int; let x: CGFloat; let y: CGFloat; let w: CGFloat; let h: CGFloat; let dir: CGFloat; let jitter: Double; let streak: CGFloat }
let BAND: Int = 5                                    // scanline height in design px
var segs: [Seg] = []
do {
    let W = 1280, H = 720
    let ctx = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: W, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
    ctx.translateBy(x: 0, y: CGFloat(H)); ctx.scaleBy(x: 1, y: -1)
    ctx.setStrokeColor(gray: 1, alpha: 1); ctx.setLineWidth(SW); ctx.setLineJoin(.miter); ctx.setMiterLimit(2.2); ctx.setLineCap(.butt)
    for (k, ch) in word.enumerated() { for p in letterPaths(ch, letterX[k], letterY, LW, LH, SW) { ctx.addPath(p); ctx.strokePath() } }
    let px = ctx.data!.assumingMemoryBound(to: UInt8.self)
    var rng = SystemRandomNumberGenerator()
    for k in 0..<5 {
        let x0 = Int(letterX[k]) - 12, x1 = Int(letterX[k] + LW) + 12
        var band = 0
        var y = Int(letterY) - 10
        while y < Int(letterY + LH) + 10 {
            var x = x0
            var any = false
            while x < x1 {
                // a column is "ink" if any pixel in this band row-range is set
                func ink(_ cx: Int) -> Bool { for yy in y..<min(y + BAND, H) where px[yy * W + cx] > 110 { return true }; return false }
                if ink(x) {
                    let start = x
                    while x < x1 && ink(x) { x += 1 }
                    any = true
                    let dir: CGFloat = (band % 2 == 0) ? -1 : 1      // even bands from the left, odd from the right
                    segs.append(Seg(letter: k, band: band, x: CGFloat(start), y: CGFloat(y), w: CGFloat(x - start), h: CGFloat(BAND),
                                    dir: dir, jitter: Double.random(in: -0.06...0.06, using: &rng), streak: CGFloat.random(in: 0.8...1.25, using: &rng)))
                } else { x += 1 }
            }
            if any { band += 1 }
            y += BAND
        }
    }
}
let bandsPerLetter = (0..<5).map { k in (segs.filter { $0.letter == k }.map { $0.band }.max() ?? 0) + 1 }
print("segments: \(segs.count)  bands per letter: \(bandsPerLetter)")

// ambient streaks (deterministic, exported for the app)
struct Amb { let t0: Double; let life: Double; let y: Double; let len: Double }
let ambient: [Amb] = {
    var r = UInt64(7)
    func rnd() -> Double { r = r &* 6364136223846793005 &+ 1442695040888963407; return Double((r >> 33) % 100000) / 100000 }
    return (0..<38).map { _ in Amb(t0: rnd() * 4.4, life: 0.5 + rnd() * 0.6, y: 120 + rnd() * 480, len: 120 + rnd() * 380) }
}()

// ---------------------------------------------------------------- timing
let TRAVEL = 0.42
func arrival(_ s: Seg) -> Double {
    let end = STOPS[s.letter], start = end - 1.15
    let n = max(1, bandsPerLetter[s.letter] - 1)
    return start + TRAVEL + (end - start - TRAVEL) * Double(s.band) / Double(n) + s.jitter * (s.band == n ? 0 : 1)
}

// background (midnight splash) + final crisp glyph images
func loadImage(_ path: String) -> CGImage? {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { return nil }
    return CGImageSourceCreateImageAtIndex(src, 0, nil)
}
let bg = loadImage(root + "/roku/images/splash-bg.png")
let glyphs = word.map { loadImage(root + "/roku/images/letter-\($0).png") }

// ---------------------------------------------------------------- rising heart on the last letter
let HEART = ProcessInfo.processInfo.environment["HEART"] == "1"
let HEART_T0 = STOPS[4] + 0.25                       // just after the "S" locks in (on the tutti)
let HEART_RED: UInt32 = 0xE04A3F

/// Heart shape centred on (cx, cy), `size` = full width, in y-down design space.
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

func drawHeart(_ c: CGContext, _ t: Double) {
    let dt = t - HEART_T0
    if dt < 0 { return }
    // anchor: top-right terminal of the S
    let ax = letterX[4] + LW - SW / 2, ay = letterY - 4
    let pop = dt < 0.35 ? 1.0 + 0.25 * sin(.pi * dt / 0.35) * (1 - dt / 0.35) : 1.0       // small overshoot
    let grow = easeOutCubic(clamp(dt / 0.3))
    let rise = easeOutCubic(clamp(dt / 1.4)) * 52 + (dt > 1.4 ? 3 * sin((dt - 1.4) * 3.2) : 0)   // rise, then a gentle bob
    let drift = 6 * sin(dt * 2.4) * clamp(dt / 0.6)
    let size = 26 * CGFloat(grow * pop)
    if size < 0.5 { return }
    let cx = ax + 4 + CGFloat(drift), cy = ay - 14 - CGFloat(rise)
    c.saveGState()
    c.setShadow(offset: .zero, blur: 16, color: rgb(HEART_RED, 0.85))
    c.setFillColor(rgb(HEART_RED, CGFloat(clamp(dt / 0.15))))
    c.addPath(heartPath(cx, cy, size)); c.fillPath()
    c.restoreGState()
    // soft highlight on the left lobe
    c.saveGState()
    c.setFillColor(rgb(0xFFFFFF, 0.28 * CGFloat(grow)))
    c.fillEllipse(in: CGRect(x: cx - size * 0.36, y: cy - size * 0.36, width: size * 0.18, height: size * 0.14))
    c.restoreGState()
}

// ---------------------------------------------------------------- frame renderer
func frame(_ t: Double) -> CGImage {
    let c = CGContext(data: nil, width: outW, height: outH, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    if let bg { c.draw(bg, in: CGRect(x: 0, y: 0, width: outW, height: outH)) } else { c.setFillColor(rgb(0x1E1B17)); c.fill(CGRect(x: 0, y: 0, width: outW, height: outH)) }
    c.translateBy(x: 0, y: CGFloat(outH)); c.scaleBy(x: S, y: -S)            // design space, y down
    // slow push-in after the tutti
    let push = 1.0                                                          // title stays fixed (no push-in)
    c.translateBy(x: 640, y: 355); c.scaleBy(x: push, y: push); c.translateBy(x: -640, y: -355)

    // ambient data lines (thin streaks crossing the screen while the title builds)
    for (i, a) in ambient.enumerated() {
        let (t0, life, yy, len) = (a.t0, a.life, a.y, a.len)
        let fromLeft = i % 2 == 0
        let p = (t - t0) / life
        if p < 0 || p > 1 { continue }
        let x = fromLeft ? -len + (1280 + len) * easeOutCubic(p) : 1280 - (1280 + len) * easeOutCubic(p)
        let a = 0.18 * sin(.pi * p)
        let g = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB)!, colors: [rgb(0x9FB4FF, 0), rgb(0xC9D6FF, CGFloat(a))] as CFArray, locations: [0, 1])!
        c.saveGState(); c.clip(to: CGRect(x: x, y: yy, width: len, height: 1.5))
        c.drawLinearGradient(g, start: CGPoint(x: fromLeft ? x : x + len, y: 0), end: CGPoint(x: fromLeft ? x + len : x, y: 0), options: [])
        c.restoreGState()
    }

    // scanline segments
    for s in segs {
        let arr = arrival(s), st = arr - TRAVEL
        if t < st { continue }
        let settled = clamp((t - STOPS[s.letter] - 0.02) / 0.22)           // crossfade to the crisp glyph once the letter is complete
        if settled >= 1 { continue }
        let p = clamp((t - st) / TRAVEL)
        let e = easeOutExpo(p)
        let dist = (s.dir < 0 ? s.x + s.w + 160 : 1280 - s.x + 160) * s.streak
        let x = s.x + s.dir * CGFloat(1 - e) * dist
        // motion trail behind the segment (toward where it came from)
        let speed = 1 - e
        let trail = CGFloat(speed) * 520 * s.streak
        if trail > 2 {
            let tx = s.dir < 0 ? x - trail : x + s.w
            let g = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB)!, colors: [rgb(0x7F9CFF, 0), rgb(0xDCE6FF, 0.75)] as CFArray, locations: [0, 1])!
            c.saveGState(); c.clip(to: CGRect(x: tx, y: s.y + 1, width: trail, height: s.h - 2))
            c.drawLinearGradient(g, start: CGPoint(x: s.dir < 0 ? tx : tx + trail, y: 0), end: CGPoint(x: s.dir < 0 ? tx + trail : tx, y: 0), options: [])
            c.restoreGState()
        }
        // segment body: hot white while arriving, a short flash on impact
        let flash = p >= 1 ? max(0, 1 - (t - arr) / 0.18) : 0
        c.setShadow(offset: .zero, blur: 10 + 14 * CGFloat(flash), color: rgb(0xBFD8FF, 0.9))
        c.setFillColor(rgb(0xFFFFFF, CGFloat(1 - settled)))
        c.fill(CGRect(x: x, y: s.y + 0.5, width: s.w, height: s.h - 1))
        c.setShadow(offset: .zero, blur: 0, color: nil)
    }

    // completed letters: crisp glowing glyphs (identical to the logo artwork)
    for k in 0..<5 {
        let a = clamp((t - STOPS[k] - 0.02) / 0.22)
        guard a > 0, let g = glyphs[k] else { continue }
        c.saveGState(); c.setAlpha(CGFloat(a))
        // glyph PNGs are 190x170 with the letter centred; draw flipped back to image orientation
        let rect = CGRect(x: letterX[k] - 20, y: letterY - 25, width: 190, height: 170)
        c.translateBy(x: rect.minX, y: rect.maxY); c.scaleBy(x: 1, y: -1)
        c.draw(g, in: CGRect(x: 0, y: 0, width: rect.width, height: rect.height))
        c.restoreGState()
    }

    // tutti: underline sweep, tagline, flash
    let u = easeOutCubic(clamp((t - FINAL) / 0.5))
    if u > 0 {
        c.setFillColor(rgb(0xDCE8FF, 0.95))
        c.fill(CGRect(x: 640 - 435 * u, y: 447, width: 870 * u, height: 2))
        let ta = clamp((t - FINAL - 0.25) / 0.7)
        let font = CTFontCreateWithName("Futura-Medium" as CFString, 19.2, nil)      // +20% (was 16)
        let text = "S T R E A M I N G     N E T W O R K"
        let attr = NSAttributedString(string: text, attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font,
                                                                  NSAttributedString.Key(kCTForegroundColorAttributeName as String): rgb(0x9FB4DC, CGFloat(ta))])
        let line = CTLineCreateWithAttributedString(attr)
        let tw = CTLineGetTypographicBounds(line, nil, nil, nil)
        c.saveGState(); c.textMatrix = .identity
        c.translateBy(x: 640 - CGFloat(tw) / 2, y: 480); c.scaleBy(x: 1, y: -1); c.textPosition = .zero
        CTLineDraw(line, c); c.restoreGState()
    }
    // optional: a little red heart that pops out of the final "S" and rises (HEART=1)
    if HEART { drawHeart(c, t) }
    let flash = t >= FINAL ? max(0, 0.32 * (1 - (t - FINAL) / 0.3)) : 0
    // screen-space overlays (undo push-in)
    c.resetClip()
    let fade = clamp((t - 6.5) / 0.5)
    let ov = c.makeImage()!
    let out = CGContext(data: nil, width: outW, height: outH, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    out.draw(ov, in: CGRect(x: 0, y: 0, width: outW, height: outH))
    if flash > 0 { out.setFillColor(rgb(0xFFFFFF, CGFloat(flash))); out.fill(CGRect(x: 0, y: 0, width: outW, height: outH)) }
    if fade > 0 { out.setFillColor(rgb(0x1E1B17, CGFloat(fade))); out.fill(CGRect(x: 0, y: 0, width: outW, height: outH)) }
    return out.makeImage()!
}

// ---------------------------------------------------------------- data export for the Roku app (pkg:/data/intro.json)
if let jp = ProcessInfo.processInfo.environment["JSON_OUT"] {
    func r2(_ v: Double) -> Double { (v * 1000).rounded() / 1000 }
    let segData: [[Double]] = segs.map { s in
        let arr = arrival(s)
        let dist = Double((s.dir < 0 ? s.x + s.w + 160 : 1280 - s.x + 160) * s.streak)
        return [Double(s.letter), Double(s.x), Double(s.y), Double(s.w), Double(s.h), Double(s.dir), r2(arr - TRAVEL), r2(arr), r2(dist), r2(Double(s.streak))]
    }
    let amb: [[Double]] = ambient.map { [r2($0.t0), r2($0.life), r2($0.y), r2($0.len)] }
    let obj: [String: Any] = ["duration": DUR, "travel": TRAVEL, "stops": STOPS, "final": FINAL,
                              "fields": ["letter", "x", "y", "w", "h", "dir", "start", "arrive", "dist", "streak"], "segs": segData, "ambient": amb]
    let data = try! JSONSerialization.data(withJSONObject: obj)
    FileManager.default.createFile(atPath: jp, contents: data)
    print("wrote \(jp) (\(segData.count) segments, \(data.count) bytes)")
}

// ---------------------------------------------------------------- GIF output (+ optional PNG stills)
try? FileManager.default.createDirectory(atPath: (outPath as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
let count = Int(DUR * fps)
let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, UTType.gif.identifier as CFString, count, nil)!
CGImageDestinationSetProperties(dest, [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFLoopCount: 0]] as CFDictionary)
let frameProps = [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFDelayTime: 1.0 / fps, kCGImagePropertyGIFUnclampedDelayTime: 1.0 / fps]] as CFDictionary
let stillsDir = ProcessInfo.processInfo.environment["STILLS"]
for f in 0..<count {
    let t = Double(f) / fps
    let img = frame(t)
    CGImageDestinationAddImage(dest, img, frameProps)
    if let dir = stillsDir, [0.9, 1.6, 2.3, 3.0, 3.7, 4.4, 4.9, 6.0].contains(where: { abs($0 - t) < 0.5 / fps }) {
        let d = CGImageDestinationCreateWithURL(URL(fileURLWithPath: "\(dir)/still-\(String(format: "%.1f", t)).png") as CFURL, UTType.png.identifier as CFString, 1, nil)!
        CGImageDestinationAddImage(d, img, nil); CGImageDestinationFinalize(d)
    }
}
CGImageDestinationFinalize(dest)
print("wrote \(outPath)  \(count) frames @ \(Int(fps)) fps, \(outW)x\(outH)")

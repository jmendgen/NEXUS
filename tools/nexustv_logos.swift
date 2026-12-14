// Themed (fictional) channel logos for the Nexus TV sections NASA TV, History and Aviation.
// None of them copies a real mark: no NASA insignia, no Universal globe, no government seal.
//
//   section   emblem
//   nasa      a planet with a tilted orbit and a star (NASA Live adds a red on-air dot)
//   aviation  a plane seen from above on a disc
//   law-*     Law: a disc with a capitol, scales, a fingerprint or two linked figures
//   arc-*     Architecture: a disc with Bauhaus shapes, a skyline, a house, a bridge or a column
//   eu-*      History tab (European history): a disc with a castle, crown, shield, sun, arch or temple
//
// Each logo is written three times, pre-fitted to the exact boxes the guide shows (a real Roku stretches a
// picture to fill its Poster): <id>.png 240x76, <id>-row.png 180x57 (120x38 rows), <id>-big.png 144x90 (96x60 panel).
//
//   swift tools/nexustv_logos.swift channels.json cdn/media/images/nexustv
//   channels.json: [{"id", "name", "section", "color": "0xRRGGBBFF"}]
import AppKit
import CoreText
import Foundation

struct Ch: Decodable { let id: String; let name: String; let section: String; let color: String }

func rgb(_ hex: String) -> CGColor {
    var s = hex.replacingOccurrences(of: "0x", with: "")
    if s.count > 6 { s = String(s.prefix(6)) }
    let v = UInt32(s, radix: 16) ?? 0x888888
    return CGColor(red: CGFloat((v >> 16) & 255) / 255, green: CGFloat((v >> 8) & 255) / 255,
                   blue: CGFloat(v & 255) / 255, alpha: 1)
}

func shade(_ c: CGColor, _ k: CGFloat) -> CGColor {
    let p = c.components ?? [0.5, 0.5, 0.5, 1]
    func f(_ x: CGFloat) -> CGFloat { k >= 1 ? x + (1 - x) * (k - 1) : x * k }
    return CGColor(red: f(p[0]), green: f(p[1]), blue: f(p[2]), alpha: 1)
}

let white = CGColor(red: 1, green: 1, blue: 1, alpha: 1)
let red = CGColor(red: 0.84, green: 0.25, blue: 0.17, alpha: 1)

func emblem(_ g: CGContext, _ ch: Ch, _ r: CGRect) {
    let col = rgb(ch.color)
    let cx = r.midX, cy = r.midY, d = min(r.width, r.height)
    if ch.id.hasPrefix("eu-") { history(g, ch, col, cx, cy, d); return }
    if ch.id.hasPrefix("arc-") { architecture(g, ch, col, cx, cy, d); return }
    if ch.id.hasPrefix("law-") { law(g, ch, col, cx, cy, d); return }
    switch ch.section {
    case "nasa":
        g.setFillColor(col)
        g.fillEllipse(in: CGRect(x: cx - d * 0.36, y: cy - d * 0.36, width: d * 0.72, height: d * 0.72))
        g.saveGState()
        g.translateBy(x: cx, y: cy)
        g.rotate(by: 0.42)
        g.setStrokeColor(white)
        g.setLineWidth(max(1.5, d * 0.06))
        g.strokeEllipse(in: CGRect(x: -d * 0.5, y: -d * 0.17, width: d, height: d * 0.34))
        g.restoreGState()
        g.setFillColor(white)
        g.fillEllipse(in: CGRect(x: cx + d * 0.2, y: cy + d * 0.2, width: d * 0.12, height: d * 0.12))
        if ch.id == "nasa-live" {
            g.setFillColor(red)
            g.fillEllipse(in: CGRect(x: cx - d * 0.5, y: cy - d * 0.5, width: d * 0.24, height: d * 0.24))
        }
    case "aviation": // a plane seen from above, nose up, on a disc
        g.setFillColor(col)
        g.fillEllipse(in: CGRect(x: cx - d * 0.46, y: cy - d * 0.46, width: d * 0.92, height: d * 0.92))
        let s = d * 0.36
        let plane = CGMutablePath()
        let pts: [(CGFloat, CGFloat)] = [(0, 1.0), (0.09, 0.72), (0.09, 0.22), (0.95, -0.12), (0.95, -0.3), (0.09, -0.12),
                                         (0.07, -0.62), (0.36, -0.82), (0.36, -0.96), (0, -0.86)]
        let half = pts.map { CGPoint(x: cx + $0.0 * s, y: cy + $0.1 * s) }
        let mirror = pts.reversed().map { CGPoint(x: cx - $0.0 * s, y: cy + $0.1 * s) }
        plane.addLines(between: half + mirror)
        plane.closeSubpath()
        g.setFillColor(white)
        g.addPath(plane)
        g.fillPath()
    default: // any other section: an isometric cube
        let s = d * 0.44
        let top = CGPoint(x: cx, y: cy + s), c = CGPoint(x: cx, y: cy)
        let l = CGPoint(x: cx - s * 0.87, y: cy + s * 0.5), rt = CGPoint(x: cx + s * 0.87, y: cy + s * 0.5)
        let lb = CGPoint(x: cx - s * 0.87, y: cy - s * 0.5), rb = CGPoint(x: cx + s * 0.87, y: cy - s * 0.5)
        let b = CGPoint(x: cx, y: cy - s)
        for (pts, k) in [([top, rt, c, l], 1.35), ([l, c, b, lb], 1.0), ([c, rt, rb, b], 0.7)] as [([CGPoint], CGFloat)] {
            let p = CGMutablePath()
            p.addLines(between: pts)
            p.closeSubpath()
            g.setFillColor(shade(col, k))
            g.addPath(p)
            g.fillPath()
        }
    }
}

/// Law emblems: white shapes on a coloured disc.
func law(_ g: CGContext, _ ch: Ch, _ col: CGColor, _ cx: CGFloat, _ cy: CGFloat, _ d: CGFloat) {
    g.setFillColor(col)
    g.fillEllipse(in: CGRect(x: cx - d * 0.46, y: cy - d * 0.46, width: d * 0.92, height: d * 0.92))
    g.setFillColor(white); g.setStrokeColor(white)
    let u = d * 0.05
    func rect(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) { g.fill(CGRect(x: cx + x * u, y: cy + y * u, width: w * u, height: h * u)) }
    func poly(_ pts: [(CGFloat, CGFloat)]) {
        let p = CGMutablePath(); p.addLines(between: pts.map { CGPoint(x: cx + $0.0 * u, y: cy + $0.1 * u) }); p.closeSubpath()
        g.addPath(p); g.fillPath()
    }
    switch ch.id {
    case "law-civics":                               // capitol: dome, drum, colonnade, steps
        g.fillEllipse(in: CGRect(x: cx - 2.2 * u, y: cy + 0.6 * u, width: 4.4 * u, height: 4.4 * u))
        rect(-0.25, 4.6, 0.5, 1.0)
        rect(-2.8, 0.4, 5.6, 0.9)
        for x in [-4.6, -2.5, -0.5, 1.5, 3.5] { rect(CGFloat(x), -3.2, 1.0, 3.4) }
        rect(-5.2, -4.2, 10.4, 1.0); rect(-5.6, -5.0, 11.2, 0.8)
    case "law-courts":                               // scales of justice
        rect(-0.4, -4.0, 0.8, 8.2); rect(-4.6, 3.2, 9.2, 0.7); rect(-2.2, -4.8, 4.4, 0.8)
        g.setLineWidth(max(1, u * 0.35))
        for sx in [-3.4, 3.4] as [CGFloat] {
            let p = CGMutablePath()
            p.move(to: CGPoint(x: cx + sx * u, y: cy + 3.2 * u)); p.addLine(to: CGPoint(x: cx + (sx - 1.8) * u, y: cy - 0.6 * u))
            p.move(to: CGPoint(x: cx + sx * u, y: cy + 3.2 * u)); p.addLine(to: CGPoint(x: cx + (sx + 1.8) * u, y: cy - 0.6 * u))
            g.addPath(p); g.strokePath()
            let pan = CGMutablePath()
            pan.move(to: CGPoint(x: cx + (sx - 2.1) * u, y: cy - 0.6 * u))
            pan.addQuadCurve(to: CGPoint(x: cx + (sx + 2.1) * u, y: cy - 0.6 * u), control: CGPoint(x: cx + sx * u, y: cy - 3.0 * u))
            pan.closeSubpath(); g.addPath(pan); g.fillPath()
        }
    case "law-crime":                                // fingerprint: concentric open loops
        g.setLineWidth(max(1, u * 0.55)); g.setLineCap(.round)
        for (i, r) in [1.0, 2.1, 3.2, 4.3].enumerated() {
            let rr = CGFloat(r) * u
            let p = CGMutablePath()
            p.addArc(center: CGPoint(x: cx, y: cy - 0.4 * u), radius: rr, startAngle: -.pi * 0.15 + CGFloat(i) * 0.12,
                     endAngle: .pi * 1.15 - CGFloat(i) * 0.05, clockwise: false)
            p.addLine(to: CGPoint(x: cx + cos(.pi * 1.15 - CGFloat(i) * 0.05) * rr, y: cy - 0.4 * u - CGFloat(4 - i) * u))
            g.addPath(p); g.strokePath()
        }
    default:                                         // law-civilrights: two figures side by side
        for sx in [-2.3, 2.3] as [CGFloat] {
            g.fillEllipse(in: CGRect(x: cx + (sx - 1.3) * u, y: cy + 1.6 * u, width: 2.6 * u, height: 2.6 * u))
            let p = CGMutablePath()
            p.move(to: CGPoint(x: cx + (sx - 2.2) * u, y: cy - 4.4 * u))
            p.addLine(to: CGPoint(x: cx + (sx - 2.2) * u, y: cy - 0.4 * u))
            p.addQuadCurve(to: CGPoint(x: cx + (sx + 2.2) * u, y: cy - 0.4 * u), control: CGPoint(x: cx + sx * u, y: cy + 2.0 * u))
            p.addLine(to: CGPoint(x: cx + (sx + 2.2) * u, y: cy - 4.4 * u)); p.closeSubpath()
            g.addPath(p); g.fillPath()
        }
        g.setFillColor(col); rect(-0.15, -4.4, 0.3, 4.0); g.setFillColor(white)
        rect(-1.4, -1.6, 2.8, 0.9)                  // joined hands
    }
}

/// Architecture emblems: white shapes on a coloured disc (the Bauhaus one in its primary colours).
func architecture(_ g: CGContext, _ ch: Ch, _ col: CGColor, _ cx: CGFloat, _ cy: CGFloat, _ d: CGFloat) {
    g.setFillColor(col)
    g.fillEllipse(in: CGRect(x: cx - d * 0.46, y: cy - d * 0.46, width: d * 0.92, height: d * 0.92))
    g.setFillColor(white)
    let u = d * 0.05
    func rect(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) { g.fill(CGRect(x: cx + x * u, y: cy + y * u, width: w * u, height: h * u)) }
    func poly(_ pts: [(CGFloat, CGFloat)]) {
        let p = CGMutablePath(); p.addLines(between: pts.map { CGPoint(x: cx + $0.0 * u, y: cy + $0.1 * u) }); p.closeSubpath()
        g.addPath(p); g.fillPath()
    }
    switch ch.id {
    case "arc-bauhaus":                              // triangle, square and circle
        g.setFillColor(CGColor(red: 0.96, green: 0.77, blue: 0.13, alpha: 1)); poly([(-5, -3.2), (-1.4, -3.2), (-3.2, 0.4)])
        g.setFillColor(CGColor(red: 0.13, green: 0.31, blue: 0.62, alpha: 1)); rect(-0.8, -3.2, 3.4, 3.4)
        g.setFillColor(white); g.fillEllipse(in: CGRect(x: cx - 2.2 * u, y: cy + 0.8 * u, width: 3.6 * u, height: 3.6 * u))
    case "arc-cities":                               // skyline
        for (x, h) in [(-5.0, 4.0), (-3.2, 7.0), (-1.2, 9.4), (0.8, 6.0), (2.6, 8.0)] as [(CGFloat, CGFloat)] { rect(x, -4.6, 1.6, h) }
    case "arc-home":                                 // flat-roofed modern house
        rect(-5, -3.6, 10, 0.9); rect(-4.2, -2.7, 1.2, 4.2); rect(-1.6, -2.7, 6.0, 4.2)
        rect(-5.4, 1.5, 10.8, 1.0)
        g.setFillColor(col); rect(-0.8, -1.8, 4.4, 2.4); g.setFillColor(white)
    case "arc-building":                             // suspension bridge
        rect(-3.4, -3.2, 1.0, 8.0); rect(2.4, -3.2, 1.0, 8.0); rect(-5.6, -1.6, 11.2, 0.8)
        g.setStrokeColor(white); g.setLineWidth(max(1, u * 0.6))
        let p = CGMutablePath()
        p.move(to: CGPoint(x: cx - 5.6 * u, y: cy + 1.2 * u))
        p.addQuadCurve(to: CGPoint(x: cx - 2.9 * u, y: cy + 4.8 * u), control: CGPoint(x: cx - 4.6 * u, y: cy + 2.0 * u))
        p.move(to: CGPoint(x: cx - 2.9 * u, y: cy + 4.8 * u))
        p.addQuadCurve(to: CGPoint(x: cx + 2.9 * u, y: cy + 4.8 * u), control: CGPoint(x: cx, y: cy - 2.0 * u))
        p.move(to: CGPoint(x: cx + 2.9 * u, y: cy + 4.8 * u))
        p.addQuadCurve(to: CGPoint(x: cx + 5.6 * u, y: cy + 1.2 * u), control: CGPoint(x: cx + 4.6 * u, y: cy + 2.0 * u))
        g.addPath(p); g.strokePath()
    default:                                         // arc-landmarks: a dome on a colonnade
        g.fillEllipse(in: CGRect(x: cx - 3.4 * u, y: cy + 0.6 * u, width: 6.8 * u, height: 6.8 * u))
        g.setFillColor(col); rect(-4, -1, 8, 4.4); g.setFillColor(white)
        rect(-4.6, 2.0, 9.2, 0.9); rect(-3.0, 5.4, 6.0, 0)
        for x in [-4.0, -1.9, 0.2, 2.3] { rect(CGFloat(x) + 0.3, -3.4, 1.0, 5.4) }
        rect(-5.2, -4.4, 10.4, 1.0)
        rect(-0.3, 4.0, 0.6, 1.8)
    }
}

/// European history emblems: white shapes on a coloured disc, one per channel.
func history(_ g: CGContext, _ ch: Ch, _ col: CGColor, _ cx: CGFloat, _ cy: CGFloat, _ d: CGFloat) {
    g.setFillColor(col)
    g.fillEllipse(in: CGRect(x: cx - d * 0.46, y: cy - d * 0.46, width: d * 0.92, height: d * 0.92))
    g.setFillColor(white)
    let u = d * 0.05                                 // one unit; shapes span about ±5 units
    func rect(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) { g.fill(CGRect(x: cx + x * u, y: cy + y * u, width: w * u, height: h * u)) }
    func poly(_ pts: [(CGFloat, CGFloat)]) {
        let p = CGMutablePath(); p.addLines(between: pts.map { CGPoint(x: cx + $0.0 * u, y: cy + $0.1 * u) }); p.closeSubpath()
        g.addPath(p); g.fillPath()
    }
    switch ch.id {
    case "eu-german":                                // castle: wall with battlements and a gate
        rect(-5, -4.5, 10, 6)
        for x in stride(from: -5.0, through: 3.0, by: 4.0) { rect(CGFloat(x), 1.5, 2, 1.6) }
        rect(-1.4, 1.5, 2.8, 3.4)
        g.setFillColor(col); rect(-1.2, -4.5, 2.4, 3.4); g.setFillColor(white)
    case "eu-french":                                // crown
        poly([(-5, -3.5), (5, -3.5), (5, 3), (2.5, 0), (0, 4.2), (-2.5, 0), (-5, 3)])
        rect(-5, -5, 10, 1)
    case "eu-british":                               // shield with a cross
        poly([(-4.4, 4.6), (4.4, 4.6), (4.4, -0.5), (0, -5.2), (-4.4, -0.5)])
        g.setFillColor(col); rect(-0.8, -5.2, 1.6, 9.8); rect(-4.4, 0.6, 8.8, 1.6); g.setFillColor(white)
    case "eu-spanish":                               // sun
        g.fillEllipse(in: CGRect(x: cx - 2.4 * u, y: cy - 2.4 * u, width: 4.8 * u, height: 4.8 * u))
        for i in 0..<12 {
            let a = CGFloat(i) * .pi / 6, b = 0.22 as CGFloat
            poly([(cos(a - b) * 3.0, sin(a - b) * 3.0), (cos(a) * 5.2, sin(a) * 5.2), (cos(a + b) * 3.0, sin(a + b) * 3.0)])
        }
    case "eu-rome":                                  // triumphal arch
        rect(-5, -4.5, 10, 8); rect(-5.6, 3.5, 11.2, 1.3)
        g.setFillColor(col)
        let p = CGMutablePath()
        p.addRect(CGRect(x: cx - 2 * u, y: cy - 4.5 * u, width: 4 * u, height: 4.5 * u))
        p.addEllipse(in: CGRect(x: cx - 2 * u, y: cy - 2 * u, width: 4 * u, height: 4 * u))
        g.addPath(p); g.fillPath(); g.setFillColor(white)
    default:                                         // eu-greece: temple, pediment, four columns, steps
        poly([(-5.4, 2.4), (5.4, 2.4), (0, 5.2)])
        rect(-5, 1.4, 10, 0.8)
        for x in [-4.4, -1.9, 0.7, 3.2] { rect(CGFloat(x), -3.4, 1.2, 4.6) }
        rect(-5.2, -4.4, 10.4, 0.8); rect(-5.8, -5.2, 11.6, 0.8)
    }
}

func font(_ section: String, _ size: CGFloat) -> CTFont {
    let name = "HelveticaNeue-Bold"
    return CTFontCreateWithName(name as CFString, size, nil)
}

func line(_ s: String, _ f: CTFont, _ c: CGColor) -> CTLine {
    let a = NSAttributedString(string: s, attributes: [.font: f, .foregroundColor: c, .kern: 0.6])
    return CTLineCreateWithAttributedString(a)
}

func width(_ l: CTLine) -> CGFloat { CGFloat(CTLineGetTypographicBounds(l, nil, nil, nil)) }

/// Split the name into at most two lines, balancing their length.
func lines(_ name: String) -> [String] {
    // upper case, but decades stay "'40s"
    let up = name.uppercased().replacingOccurrences(of: "'(\\d\\d)S", with: "'$1s", options: .regularExpression)
    let w = up.split(separator: " ").map(String.init)
    if w.count < 2 || name.count <= 11 { return [w.joined(separator: " ")] }
    var best = [w.joined(separator: " ")], score = CGFloat.infinity
    for i in 1..<w.count {
        let a = w[..<i].joined(separator: " "), b = w[i...].joined(separator: " ")
        let s = CGFloat(max(a.count, b.count))
        if s < score { score = s; best = [a, b] }
    }
    return best
}

func draw(_ ch: Ch, _ W: Int, _ H: Int, _ path: String) {
    let cs = CGColorSpace(name: CGColorSpace.sRGB)!
    let g = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: 0, space: cs,
                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    g.setShouldAntialias(true)
    let Wf = CGFloat(W), Hf = CGFloat(H)
    // the logo's own frame is 3.2 : 1 (emblem + lettering), fitted and centred in the box
    let fw = min(Wf, Hf * 3.2), fh = fw / 3.2
    let ox = (Wf - fw) / 2, oy = (Hf - fh) / 2
    let parts = lines(ch.name)
    // Fit the lettering; a long name would shrink it past legibility at guide-row size, so first try the
    // condensed face, then a smaller emblem, and keep whichever gives the biggest letters.
    func fit(_ em: CGFloat, _ condensed: Bool) -> (CGFloat, [CTLine], CGFloat) {
        let tw = fw - em - fh * 0.22
        func f(_ z: CGFloat) -> CTFont { condensed ? CTFontCreateWithName("HelveticaNeue-CondensedBold" as CFString, z, nil) : font(ch.section, z) }
        var size = fh * (parts.count == 1 ? 0.46 : 0.36)
        var ls = parts.map { line($0, f(size), white) }
        while let m = ls.map(width).max(), m > tw, size > 6 {
            size -= 0.5
            ls = parts.map { line($0, f(size), white) }
        }
        return (size, ls, em)
    }
    var (size, ls, em) = fit(fh, false)
    if size < fh * 0.33 {
        for (e, c) in [(fh, true), (fh * 0.78, true)] as [(CGFloat, Bool)] {
            let r = fit(e, c)
            if r.0 > size + 0.5 { (size, ls, em) = r }
            if size >= fh * 0.33 { break }
        }
    }
    emblem(g, ch, CGRect(x: ox, y: oy + (fh - em) / 2, width: em, height: em))
    let tx = ox + em + fh * 0.22
    let lh = size * 1.12
    var y = oy + fh / 2 + (CGFloat(ls.count) * lh) / 2 - size * 0.86
    for l in ls {
        g.textPosition = CGPoint(x: tx, y: y)
        CTLineDraw(l, g)
        y -= lh
    }
    let img = g.makeImage()!
    let rep = NSBitmapImageRep(cgImage: img)
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
}

let args = CommandLine.arguments
let chans = try! JSONDecoder().decode([Ch].self, from: Data(contentsOf: URL(fileURLWithPath: args[1])))
let out = args[2]
try? FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
for ch in chans {
    draw(ch, 240, 76, "\(out)/\(ch.id).png")
    draw(ch, 180, 57, "\(out)/\(ch.id)-row.png")
    draw(ch, 144, 90, "\(out)/\(ch.id)-big.png")
}
print("wrote \(chans.count * 3) logos to \(out)")

// premium_art: poster and backdrop for a premium title, made from a frame of the film itself
// (the films are public domain, so their frames are too; no studio key art is used).
//
//   swift tools/premium_art.swift <video> <seconds> <title> <year> <poster.jpg> <backdrop.jpg> [4:3]
//
// The optional 4:3 crops the frame to its centre 4:3 picture first (a 4:3 film in a 16:9 file
// with black side bars).
//
// Backdrop: the frame filling 1280x720. Poster: 420x750, the frame cropped to fill, darkened
// towards the bottom, with the title and year set in the app's cream and ochre.
import AVFoundation
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

let a = CommandLine.arguments
guard a.count == 7 || a.count == 8, let secs = Double(a[2]) else {
    print("usage: premium_art <video> <seconds> <title> <year> <poster.jpg> <backdrop.jpg> [4:3]"); exit(1)
}
let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
gen.requestedTimeToleranceBefore = .zero
gen.requestedTimeToleranceAfter = CMTime(seconds: 1, preferredTimescale: 600)
var frame = try gen.copyCGImage(at: CMTime(seconds: secs, preferredTimescale: 600), actualTime: nil)
if a.count == 8 && a[7] == "4:3" {
    let w = frame.height * 4 / 3
    frame = frame.cropping(to: CGRect(x: (frame.width - w) / 2, y: 0, width: w, height: frame.height))!
}
let cs = CGColorSpace(name: CGColorSpace.sRGB)!

func canvas(_ w: Int, _ h: Int) -> CGContext {
    CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: cs,
              bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
}

func fill(_ ctx: CGContext, _ w: Int, _ h: Int) {        // aspect fill, centred
    let s = max(Double(w) / Double(frame.width), Double(h) / Double(frame.height)) * 1.05   // trims thin black edges
    let dw = Double(frame.width) * s, dh = Double(frame.height) * s
    ctx.interpolationQuality = .high
    ctx.draw(frame, in: CGRect(x: (Double(w) - dw) / 2, y: (Double(h) - dh) / 2, width: dw, height: dh))
}

func save(_ ctx: CGContext, _ path: String) {
    let d = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, UTType.jpeg.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(d, ctx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.88] as CFDictionary)
    CGImageDestinationFinalize(d)
    print("wrote", path)
}

func text(_ ctx: CGContext, _ s: String, font: String, size: CGFloat, color: CGColor, box: CGRect) {
    let f = CTFontCreateWithName(font as CFString, size, nil)
    var align = CTTextAlignment.center
    let para = withUnsafeBytes(of: &align) { p in
        CTParagraphStyleCreate([CTParagraphStyleSetting(spec: .alignment, valueSize: MemoryLayout<CTTextAlignment>.size,
                                                        value: p.baseAddress!)], 1)
    }
    let str = NSAttributedString(string: s, attributes: [
        NSAttributedString.Key(kCTFontAttributeName as String): f,
        NSAttributedString.Key(kCTForegroundColorAttributeName as String): color,
        NSAttributedString.Key(kCTParagraphStyleAttributeName as String): para])
    let fs = CTFramesetterCreateWithAttributedString(str)
    CTFrameDraw(CTFramesetterCreateFrame(fs, CFRange(location: 0, length: 0), CGPath(rect: box, transform: nil), nil), ctx)
}

// backdrop
let bd = canvas(1280, 720)
fill(bd, 1280, 720)
save(bd, a[6])

// poster
let W = 420, H = 750
let p = canvas(W, H)
fill(p, W, H)
let shade = CGGradient(colorsSpace: cs, colors: [CGColor(srgbRed: 0.118, green: 0.106, blue: 0.09, alpha: 0.96),
                                                CGColor(srgbRed: 0.118, green: 0.106, blue: 0.09, alpha: 0)] as CFArray,
                       locations: [0, 1])!
p.drawLinearGradient(shade, start: CGPoint(x: 0, y: 0), end: CGPoint(x: 0, y: 420), options: [])
p.setFillColor(CGColor(srgbRed: 0.784, green: 0.643, blue: 0.361, alpha: 1))       // ochre rule
p.fill(CGRect(x: W / 2 - 24, y: 196, width: 48, height: 4))
text(p, a[3].uppercased(), font: "Georgia-Bold", size: 40,
     color: CGColor(srgbRed: 0.91, green: 0.875, blue: 0.81, alpha: 1), box: CGRect(x: 24, y: 70, width: W - 48, height: 116))
text(p, a[4], font: "HelveticaNeue-Medium", size: 22,
     color: CGColor(srgbRed: 0.784, green: 0.643, blue: 0.361, alpha: 1), box: CGRect(x: 24, y: 30, width: W - 48, height: 34))
save(p, a[5])

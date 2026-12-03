// Re-encodes any image macOS can decode (progressive JPEG, WebP, JPEG XL, HEIC, AVIF, TIFF, ...)
// into a format every Roku can draw: baseline JPEG, or PNG when the image has transparency.
// Images larger than MAX px on their longest side are scaled down (Roku texture memory).
//
//   swiftc -O tools/roku_image.swift -o tools/build/roku_image
//   tools/build/roku_image <in> <out> [auto|jpeg|png]
// Prints one JSON line: {"ok":true,"format":"jpeg","width":1280,"height":720,"scaled":false}
import AppKit

let MAX = 1920
let a = CommandLine.arguments
func fail(_ msg: String) -> Never {
    print("{\"ok\":false,\"error\":\"\(msg.replacingOccurrences(of: "\"", with: "'"))\"}")
    exit(1)
}
guard a.count >= 3 else { fail("usage: roku_image <in> <out> [auto|jpeg|png]") }
let mode = a.count > 3 ? a[3] : "auto"
guard let data = FileManager.default.contents(atPath: a[1]) else { fail("cannot read input") }
guard let rep = NSBitmapImageRep(data: data), let src = rep.cgImage else { fail("macOS cannot decode this image") }

var w = src.width, h = src.height
let scaled = max(w, h) > MAX
if scaled {
    let f = Double(MAX) / Double(max(w, h))
    w = max(1, Int((Double(w) * f).rounded())); h = max(1, Int((Double(h) * f).rounded()))
}

// draw into a known RGBA buffer (also normalises colour space / orientation)
let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                    space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
ctx.interpolationQuality = .high
ctx.draw(src, in: CGRect(x: 0, y: 0, width: w, height: h))

var hasAlpha = false
if src.alphaInfo != .none && src.alphaInfo != .noneSkipLast && src.alphaInfo != .noneSkipFirst {
    let px = ctx.data!.assumingMemoryBound(to: UInt8.self)
    var i = 3
    while i < w * h * 4 { if px[i] < 250 { hasAlpha = true; break }; i += 4 }
}
let format = mode == "auto" ? (hasAlpha ? "png" : "jpeg") : mode

var img = ctx.makeImage()!
if format == "jpeg" && hasAlpha {
    // JPEG has no transparency: flatten onto the NEXUS background colour
    let flat = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                         space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    flat.setFillColor(CGColor(red: 0x1E / 255.0, green: 0x1B / 255.0, blue: 0x17 / 255.0, alpha: 1))
    flat.fill(CGRect(x: 0, y: 0, width: w, height: h))
    flat.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
    img = flat.makeImage()!
}
let outRep = NSBitmapImageRep(cgImage: img)
let out: Data? = format == "png"
    ? outRep.representation(using: .png, properties: [.interlaced: false])
    : outRep.representation(using: .jpeg, properties: [.compressionFactor: 0.92, .progressive: false])
guard let bytes = out else { fail("could not encode \(format)") }
do { try bytes.write(to: URL(fileURLWithPath: a[2]), options: .atomic) } catch { fail("cannot write output") }
print("{\"ok\":true,\"format\":\"\(format)\",\"width\":\(w),\"height\":\(h),\"scaled\":\(scaled)}")

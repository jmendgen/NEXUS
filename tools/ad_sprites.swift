// ad_sprites — turn an ad video into JPEG sprite sheets for picture-in-picture playback.
//
// Roku players (and BrightScript Simulator) have a single video decoder, so a second video
// can't play on top of the feature. NEXUS instead shows PIP ads as a silent flip-book:
// frames are packed into sprite sheets that the app animates in a clipped Poster.
//
//   swiftc -O tools/ad_sprites.swift -o tools/build/ad_sprites
//   tools/build/ad_sprites <ad.mp4|mov> <outDir> [fps=10] [frameWidth=320] [blur=0.3]
//
// Sheets hold as many frames as fit in 1920x1080 (a 320x180 frame gives a 6x6 grid = 3.6 s at 10 fps).
// Each frame gets a light Gaussian blur (sigma in frame pixels) so the upscaled PIP looks soft, not blocky.
// A Roku Premiere needs about 1.4 s to fetch and decode a full-HD sheet, so a sheet must cover more time than
// that or the PIP stalls.
// Writes outDir/sheet-NN.jpg + outDir/sprites.json
import AVFoundation
import CoreGraphics
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers

let a = CommandLine.arguments
guard a.count >= 3 else { print("usage: ad_sprites <video> <outDir> [fps] [frameWidth] [blur]"); exit(2) }
let fps = a.count > 3 ? Double(a[3]) ?? 10 : 10
let fw = a.count > 4 ? Int(a[4]) ?? 320 : 320
let blur = a.count > 5 ? Double(a[5]) ?? 0.3 : 0.3
let fh = fw * 9 / 16
let cols = max(1, 1920 / fw), rows = max(1, 1080 / fh)     // 320x180 -> 6x6 = 36 frames per sheet
let outDir = a[2]
try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)

let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))

// Read the video once, front to back (AVAssetReader), and keep the decoded frame nearest each output
// time. Seeking for every frame (AVAssetImageGenerator) took minutes per ad at 24 fps.
let sem = DispatchSemaphore(value: 0)
var duration = 0.0
var track: AVAssetTrack?
var transform = CGAffineTransform.identity
Task {
    duration = (try? await asset.load(.duration).seconds) ?? 0
    track = try? await asset.loadTracks(withMediaType: .video).first
    if let track { transform = (try? await track.load(.preferredTransform)) ?? .identity }
    sem.signal()
}
sem.wait()
guard duration > 0, let track else { print("could not read video"); exit(1) }
let frames = max(1, Int(duration * fps))

func newSheet() -> CGContext {
    let c = CGContext(data: nil, width: cols * fw, height: rows * fh, bitsPerComponent: 8, bytesPerRow: 0,
                      space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    c.setFillColor(CGColor(red: 0, green: 0, blue: 0, alpha: 1))
    c.fill(CGRect(x: 0, y: 0, width: cols * fw, height: rows * fh))
    c.interpolationQuality = .high
    return c
}

func save(_ c: CGContext, _ index: Int) -> String {
    let name = String(format: "sheet-%02d.jpg", index)
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outDir + "/" + name) as CFURL, UTType.jpeg.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, c.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.78] as CFDictionary)
    CGImageDestinationFinalize(dest)
    return name
}

// A decoded video frame as a CGImage (copied, since the reader reuses its buffers), turned upright.
func image(_ sample: CMSampleBuffer) -> CGImage? {
    guard let pb = CMSampleBufferGetImageBuffer(sample) else { return nil }
    CVPixelBufferLockBaseAddress(pb, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
    let w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb)
    guard let src = CGContext(data: CVPixelBufferGetBaseAddress(pb), width: w, height: h, bitsPerComponent: 8,
                              bytesPerRow: CVPixelBufferGetBytesPerRow(pb), space: CGColorSpace(name: CGColorSpace.sRGB)!,
                              bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue),
          let img = src.makeImage() else { return nil }
    if transform.isIdentity { return img }
    let r = CGRect(x: 0, y: 0, width: w, height: h).applying(transform)
    let out = CGContext(data: nil, width: Int(abs(r.width)), height: Int(abs(r.height)), bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    out.concatenate(CGAffineTransform(translationX: -r.minX, y: -r.minY).concatenating(.identity))
    out.concatenate(transform)
    out.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
    return out.makeImage()
}

// The source frame scaled to fw x fh and lightly blurred; the last result is reused while the
// video frame doesn't change (the output rate can be above the video's own rate).
let ci = CIContext(options: [.workingColorSpace: CGColorSpace(name: CGColorSpace.sRGB)!])
var lastSrc: CGImage?, lastOut: CGImage?
func frame(_ src: CGImage) -> CGImage? {
    if src === lastSrc { return lastOut }
    let c = CGContext(data: nil, width: fw, height: fh, bitsPerComponent: 8, bytesPerRow: 0,
                      space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    c.interpolationQuality = .high
    c.draw(src, in: CGRect(x: 0, y: 0, width: fw, height: fh))
    var out = c.makeImage()
    if blur > 0, let o = out {
        let im = CIImage(cgImage: o)
        out = ci.createCGImage(im.clampedToExtent().applyingGaussianBlur(sigma: blur).cropped(to: im.extent), from: im.extent)
    }
    lastSrc = src
    lastOut = out
    return out
}

let reader = try! AVAssetReader(asset: asset)
let output = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
output.alwaysCopiesSampleData = false
reader.add(output)
reader.startReading()

var sheets: [String] = []
var ctx = newSheet()
let perSheet = cols * rows
var last: CGImage?
var pending: CMSampleBuffer? = output.copyNextSampleBuffer()
for f in 0..<frames {
    let t = Double(f) / fps
    // advance to the last decoded frame that starts at or before t
    while let s = pending, CMSampleBufferGetPresentationTimeStamp(s).seconds <= t + 0.001 {
        if let img = image(s) { last = img }
        pending = output.copyNextSampleBuffer()
    }
    if last == nil, let s = pending, let img = image(s) { last = img }   // video starts a little after 0
    let slot = f % perSheet
    let x = (slot % cols) * fw, y = (rows - 1 - slot / cols) * fh   // CG origin is bottom-left
    if let last, let small = frame(last) { ctx.draw(small, in: CGRect(x: x, y: y, width: fw, height: fh)) }
    if slot == perSheet - 1 || f == frames - 1 {
        sheets.append(save(ctx, sheets.count))
        ctx = newSheet()
    }
}
let meta: [String: Any] = ["fps": fps, "blur": blur, "frames": frames, "frameWidth": fw, "frameHeight": fh,
                           "cols": cols, "rows": rows, "perSheet": perSheet, "duration": duration, "sheets": sheets]
let json = try! JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted])
FileManager.default.createFile(atPath: outDir + "/sprites.json", contents: json)
print("ok \(frames) frames, \(sheets.count) sheets, \(fw)x\(fh) @ \(fps) fps")

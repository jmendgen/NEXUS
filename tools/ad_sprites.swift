// ad_sprites — turn an ad video into JPEG sprite sheets for picture-in-picture playback.
//
// Roku players (and BrightScript Simulator) have a single video decoder, so a second video
// can't play on top of the feature. NEXUS instead shows PIP ads as a silent flip-book:
// frames are packed into sprite sheets that the app animates in a clipped Poster.
//
//   swiftc -O tools/ad_sprites.swift -o tools/build/ad_sprites
//   tools/build/ad_sprites <ad.mp4|mov> <outDir> [fps=10] [frameWidth=640]
// Writes outDir/sheet-NN.jpg + outDir/sprites.json
import AVFoundation
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

let a = CommandLine.arguments
guard a.count >= 3 else { print("usage: ad_sprites <video> <outDir> [fps] [frameWidth]"); exit(2) }
let fps = a.count > 3 ? Double(a[3]) ?? 10 : 10
let fw = a.count > 4 ? Int(a[4]) ?? 640 : 640
let fh = fw * 9 / 16
let cols = 3, rows = 3                                   // 9 frames per sheet (1920x1080 at 640x360)
let outDir = a[2]
try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)

let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
gen.requestedTimeToleranceBefore = CMTime(value: 1, timescale: 100)
gen.requestedTimeToleranceAfter = CMTime(value: 1, timescale: 100)
gen.maximumSize = CGSize(width: fw, height: fh)

let sem = DispatchSemaphore(value: 0)
var duration = 0.0
Task {
    duration = (try? await asset.load(.duration).seconds) ?? 0
    sem.signal()
}
sem.wait()
guard duration > 0 else { print("could not read duration"); exit(1) }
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

var sheets: [String] = []
var ctx = newSheet()
let perSheet = cols * rows
var last: CGImage?
for f in 0..<frames {
    let t = CMTime(seconds: Double(f) / fps, preferredTimescale: 600)
    let img = (try? gen.copyCGImage(at: t, actualTime: nil)) ?? last
    last = img
    let slot = f % perSheet
    let x = (slot % cols) * fw, y = (rows - 1 - slot / cols) * fh   // CG origin is bottom-left
    if let img { ctx.draw(img, in: CGRect(x: x, y: y, width: fw, height: fh)) }
    if slot == perSheet - 1 || f == frames - 1 {
        sheets.append(save(ctx, sheets.count))
        ctx = newSheet()
    }
}
let meta: [String: Any] = ["fps": fps, "frames": frames, "frameWidth": fw, "frameHeight": fh,
                           "cols": cols, "rows": rows, "perSheet": perSheet, "duration": duration, "sheets": sheets]
let json = try! JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted])
FileManager.default.createFile(atPath: outDir + "/sprites.json", contents: json)
print("ok \(frames) frames, \(sheets.count) sheets, \(fw)x\(fh) @ \(fps) fps")

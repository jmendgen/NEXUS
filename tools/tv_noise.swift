// Draws the analog "snow" texture for the Retro TV / Nexus TV tuning screen (roku/images/tv-noise.png).
// 480 x 540 grey noise, smeared a little along each scan line like an analog tuner. The app shows it at
// 1920 x 1080 (4x wide, 2x tall) and jumps it to a random offset ~20 times a second, which reads as live
// snow while costing one small texture.
// Run: swift tools/tv_noise.swift
import AppKit

let w = 480, h = 540
let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
let out = root.appendingPathComponent("roku/images/tv-noise.png")

var rng = SystemRandomNumberGenerator()
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: w, pixelsHigh: h, bitsPerSample: 8,
                           samplesPerPixel: 1, hasAlpha: false, isPlanar: false, colorSpaceName: .deviceWhite,
                           bytesPerRow: w, bitsPerPixel: 8)!
let px = rep.bitmapData!
for y in 0..<h {
    let gain = Double.random(in: 0.75...1.15, using: &rng)          // some scan lines brighter than others
    var prev = Double.random(in: 0...255, using: &rng)
    for x in 0..<w {
        let n = Double.random(in: 0...255, using: &rng)
        prev = prev * 0.35 + n * 0.65                                // short horizontal smear
        let v = pow(prev / 255, 1.3) * 255 * gain                  // more dark than light, like real snow
        px[y * w + x] = UInt8(max(0, min(255, v)))
    }
}
try! rep.representation(using: .png, properties: [:])!.write(to: out)
print("wrote \(out.path)")

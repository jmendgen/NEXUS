// trickplay — thumbnail frames for scrubbing previews in the NEXUS player.
//
//   swiftc -O tools/trickplay.swift -o tools/build/trickplay
//   tools/build/trickplay asset <video.mp4|mov> <outDir> <intervalSeconds> <width>
//   tools/build/trickplay raw   <job.bin>       <outDir> <width>
//
// "asset" reads anything AVFoundation can open. "raw" decodes keyframes that the CDN pulled
// out of a Matroska file (AVFoundation can't open MKV) with VideoToolbox. Job file layout
// (big-endian): "NXTP" | codec[4] ("avc1"/"hvc1") | width u32 | height u32 | privLen u32 | priv
//               | count u32 | count x (index u32, len u32, bytes)
// Output: outDir/NNNNN.jpg, where NNNNN = time / interval.
import AVFoundation
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers
import VideoToolbox

let a = CommandLine.arguments
guard a.count >= 5 else { print("usage: trickplay asset|raw ..."); exit(2) }
let outDir = a[3]
try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)

func writeJPEG(_ img: CGImage, _ index: Int, _ w: Int) {
    let h = w * 9 / 16
    let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                      space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    c.setFillColor(CGColor(red: 0, green: 0, blue: 0, alpha: 1))
    c.fill(CGRect(x: 0, y: 0, width: w, height: h))
    c.interpolationQuality = .high
    // letterbox into 16:9
    let s = min(Double(w) / Double(img.width), Double(h) / Double(img.height))
    let dw = Double(img.width) * s, dh = Double(img.height) * s
    c.draw(img, in: CGRect(x: (Double(w) - dw) / 2, y: (Double(h) - dh) / 2, width: dw, height: dh))
    let url = URL(fileURLWithPath: outDir + String(format: "/%05d.jpg", index))
    let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.jpeg.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, c.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.72] as CFDictionary)
    CGImageDestinationFinalize(dest)
}

if a[1] == "asset" {
    let interval = Double(a[4]) ?? 10
    let w = a.count > 5 ? Int(a[5]) ?? 320 : 320
    let asset = AVURLAsset(url: URL(fileURLWithPath: a[2]))
    let gen = AVAssetImageGenerator(asset: asset)
    gen.appliesPreferredTrackTransform = true
    gen.requestedTimeToleranceBefore = CMTime(seconds: interval / 2, preferredTimescale: 600)
    gen.requestedTimeToleranceAfter = CMTime(seconds: interval / 2, preferredTimescale: 600)
    gen.maximumSize = CGSize(width: w * 2, height: w * 2)
    let sem = DispatchSemaphore(value: 0)
    var duration = 0.0
    Task { duration = (try? await asset.load(.duration).seconds) ?? 0; sem.signal() }
    sem.wait()
    guard duration > 0 else { print("could not read duration"); exit(1) }
    let n = Int(duration / interval) + 1
    var made = 0
    for i in 0..<n {
        let t = CMTime(seconds: min(Double(i) * interval + 0.5, max(0, duration - 0.5)), preferredTimescale: 600)
        if let img = try? gen.copyCGImage(at: t, actualTime: nil) { writeJPEG(img, i, w); made += 1 }
    }
    print("\(made) frames")
    exit(0)
}

// ---- raw: VideoToolbox decode of individual keyframes
let w = Int(a[4]) ?? 320
guard let job = FileManager.default.contents(atPath: a[2]), job.count > 24 else { print("bad job"); exit(1) }
var off = 0
func u32() -> Int { let v = job[off..<off + 4].reduce(0) { ($0 << 8) | Int($1) }; off += 4; return v }
func bytes(_ n: Int) -> Data { let d = job.subdata(in: off..<off + n); off += n; return d }
guard String(data: bytes(4), encoding: .ascii) == "NXTP" else { print("bad magic"); exit(1) }
let codec = String(data: bytes(4), encoding: .ascii) ?? "avc1"
let vw = u32(), vh = u32()
let priv = bytes(u32())
let codecType = codec == "hvc1" ? kCMVideoCodecType_HEVC : kCMVideoCodecType_H264
let atoms: [String: Any] = [codec == "hvc1" ? "hvcC" : "avcC": priv]
var fmt: CMVideoFormatDescription?
CMVideoFormatDescriptionCreate(allocator: nil, codecType: codecType, width: Int32(vw), height: Int32(vh),
                               extensions: [kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms: atoms] as CFDictionary,
                               formatDescriptionOut: &fmt)
guard let fmt else { print("format description failed"); exit(1) }
var session: VTDecompressionSession?
let attrs = [kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA] as CFDictionary
VTDecompressionSessionCreate(allocator: nil, formatDescription: fmt, decoderSpecification: nil,
                             imageBufferAttributes: attrs, outputCallback: nil, decompressionSessionOut: &session)
guard let session else { print("decoder unavailable for \(codec)"); exit(1) }
let ci = CIContext()
let count = u32()
var made = 0
for _ in 0..<count {
    let index = u32()
    var frame = bytes(u32())
    var block: CMBlockBuffer?
    let len = frame.count
    let mem = UnsafeMutableRawPointer.allocate(byteCount: len, alignment: 16)
    frame.withUnsafeMutableBytes { mem.copyMemory(from: $0.baseAddress!, byteCount: len) }
    CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: mem, blockLength: len, blockAllocator: kCFAllocatorDefault,
                                       customBlockSource: nil, offsetToData: 0, dataLength: len, flags: 0, blockBufferOut: &block)
    var sample: CMSampleBuffer?
    var size = len
    CMSampleBufferCreateReady(allocator: nil, dataBuffer: block, formatDescription: fmt, sampleCount: 1,
                              sampleTimingEntryCount: 0, sampleTimingArray: nil, sampleSizeEntryCount: 1,
                              sampleSizeArray: &size, sampleBufferOut: &sample)
    guard let sample else { continue }
    var out: CGImage?
    VTDecompressionSessionDecodeFrame(session, sampleBuffer: sample, flags: [], infoFlagsOut: nil) { status, _, buf, _, _ in
        if status == noErr, let buf { out = ci.createCGImage(CIImage(cvPixelBuffer: buf), from: CGRect(x: 0, y: 0, width: vw, height: vh)) }
    }
    VTDecompressionSessionWaitForAsynchronousFrames(session)
    if let out { writeJPEG(out, index, w); made += 1 }
}
print("\(made) frames")

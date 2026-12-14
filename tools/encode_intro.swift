// Encode the cloud intro frames (PNG sequence, exported from docs/mockups/intro-clouds) plus the
// score into an H.264/AAC MP4 the Roku can play from the package. No ffmpeg needed (AVFoundation).
//   swift tools/encode_intro.swift <frames-dir> <prefix> <count> <fps> <audio.wav> <out.mp4> <kbps>
import AVFoundation
import AppKit

let a = CommandLine.arguments
guard a.count == 8 else { print("usage: encode_intro <frames-dir> <prefix> <count> <fps> <audio.wav> <out.mp4> <kbps>"); exit(2) }
let dir = a[1], prefix = a[2], count = Int(a[3])!, fps = Int32(a[4])!, wav = a[5], out = URL(fileURLWithPath: a[6]), kbps = Int(a[7])!
try? FileManager.default.removeItem(at: out)

func cg(_ i: Int) -> CGImage {
    let p = "\(dir)/\(prefix)\(String(format: "%04d", i)).png"
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil),
          let im = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fatalError("can't read \(p)") }
    return im
}
let first = cg(0), W = first.width, H = first.height

let writer = try AVAssetWriter(outputURL: out, fileType: .mp4)
let vIn = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: W, AVVideoHeightKey: H,
    AVVideoCompressionPropertiesKey: [
        AVVideoAverageBitRateKey: kbps * 1000,
        AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
        AVVideoMaxKeyFrameIntervalKey: Int(fps) * 2,
        AVVideoExpectedSourceFrameRateKey: Int(fps),
    ] as [String: Any],
])
vIn.expectsMediaDataInRealTime = false
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: vIn, sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32ARGB, kCVPixelBufferWidthKey as String: W, kCVPixelBufferHeightKey as String: H,
])
writer.add(vIn)

// audio: decode the WAV and re-encode as AAC
let asset = AVURLAsset(url: URL(fileURLWithPath: wav))
let aTrack = asset.tracks(withMediaType: .audio).first!
let reader = try AVAssetReader(asset: asset)
let rOut = AVAssetReaderTrackOutput(track: aTrack, outputSettings: [AVFormatIDKey: kAudioFormatLinearPCM])
reader.add(rOut)
let aIn = AVAssetWriterInput(mediaType: .audio, outputSettings: [
    AVFormatIDKey: kAudioFormatMPEG4AAC, AVNumberOfChannelsKey: 2, AVSampleRateKey: 44100, AVEncoderBitRateKey: 160_000,
])
aIn.expectsMediaDataInRealTime = false
writer.add(aIn)

writer.startWriting(); reader.startReading()
writer.startSession(atSourceTime: .zero)

// feed both tracks as the writer asks for them (feeding all video first stalls: it waits to interleave)
let group = DispatchGroup()
var frame = 0
group.enter()
vIn.requestMediaDataWhenReady(on: DispatchQueue(label: "video")) {
    while vIn.isReadyForMoreMediaData {
        if frame >= count { vIn.markAsFinished(); group.leave(); return }
        var pb: CVPixelBuffer?
        CVPixelBufferPoolCreatePixelBuffer(nil, adaptor.pixelBufferPool!, &pb)
        let buf = pb!
        CVPixelBufferLockBaseAddress(buf, [])
        let ctx = CGContext(data: CVPixelBufferGetBaseAddress(buf), width: W, height: H, bitsPerComponent: 8,
                            bytesPerRow: CVPixelBufferGetBytesPerRow(buf), space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue)!
        ctx.draw(frame == 0 ? first : cg(frame), in: CGRect(x: 0, y: 0, width: W, height: H))
        CVPixelBufferUnlockBaseAddress(buf, [])
        adaptor.append(buf, withPresentationTime: CMTime(value: CMTimeValue(frame), timescale: fps))
        frame += 1
    }
}
group.enter()
aIn.requestMediaDataWhenReady(on: DispatchQueue(label: "audio")) {
    while aIn.isReadyForMoreMediaData {
        guard let s = rOut.copyNextSampleBuffer() else { aIn.markAsFinished(); group.leave(); return }
        aIn.append(s)
    }
}
group.wait()
let done = DispatchSemaphore(value: 0)
writer.finishWriting { done.signal() }
done.wait()
if writer.status != .completed { print("failed: \(String(describing: writer.error))"); exit(1) }
let size = (try FileManager.default.attributesOfItem(atPath: out.path)[.size] as! NSNumber).intValue
print("wrote \(out.path): \(W)x\(H) \(count) frames @\(fps) fps, \(size / 1024) KB")

// dolby2aac — Dolby Digital (AC3) / Dolby Digital Plus (E-AC3) elementary stream -> stereo AAC.
//
// macOS ships an E-AC3 decoder but no plain-AC3 decoder. E-AC3 decoders are required to
// decode AC3 frames too, so this tool parses the Dolby frames itself and feeds them to the
// E-AC3 AudioConverter, then downmixes 5.1/7.1 to stereo (ITU-R BS.775 coefficients) and
// encodes AAC-LC with AVAudioFile — one streaming pass, constant memory.
//
//   swiftc -O tools/dolby2aac.swift -o tools/build/dolby2aac
//   tools/build/dolby2aac in.ac3 out.m4a [bitrate=192000]
import AudioToolbox
import AVFoundation
import Foundation

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write("dolby2aac: \(msg)\n".data(using: .utf8)!)
    exit(1)
}

let args = CommandLine.arguments
guard args.count >= 3 else { fail("usage: dolby2aac <in.ac3|in.ec3> <out.m4a> [bitrate]") }
let bitrate = args.count > 3 ? Int(args[3]) ?? 192_000 : 192_000
guard let es = FileManager.default.contents(atPath: args[1]), es.count > 7 else { fail("cannot read \(args[1])") }
let bytes = [UInt8](es)

// ---------------------------------------------------------------- frame parsing
struct Frame { let offset: Int; let size: Int }
let ac3Rates: [Int] = [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384, 448, 512, 576, 640]
let sampleRates: [Double] = [48000, 44100, 32000]
let acmodChannels = [2, 1, 2, 3, 3, 4, 4, 5]

var frames: [Frame] = []
var rate = 48000.0
var channels = 2
var i = 0
while i + 7 < bytes.count {
    guard bytes[i] == 0x0B, bytes[i + 1] == 0x77 else { i += 1; continue }
    let bsid = Int(bytes[i + 5] >> 3)
    var size = 0
    if bsid <= 10 {                                   // AC3
        let fscod = Int(bytes[i + 4] >> 6), frmsizecod = Int(bytes[i + 4] & 0x3F)
        guard fscod < 3, frmsizecod / 2 < ac3Rates.count else { i += 1; continue }
        let kbps = ac3Rates[frmsizecod / 2]
        size = fscod == 0 ? kbps * 4 : fscod == 2 ? kbps * 6 : 2 * (kbps * 1000 * 1536 / (44100 * 16) + (frmsizecod & 1))
        if frames.isEmpty {
            rate = sampleRates[fscod]
            let acmod = Int(bytes[i + 6] >> 5)
            var bit = 3                                  // bits already used in byte 6 by acmod
            if acmod & 1 != 0 && acmod != 1 { bit += 2 }  // cmixlev
            if acmod & 4 != 0 { bit += 2 }                // surmixlev
            if acmod == 2 { bit += 2 }                    // dsurmod
            let lfe = (Int(bytes[i + 6 + bit / 8]) >> (7 - bit % 8)) & 1
            channels = acmodChannels[acmod] + lfe
        }
    } else {                                          // E-AC3 (bsid 11..16)
        let frmsiz = (Int(bytes[i + 2] & 0x07) << 8) | Int(bytes[i + 3])
        size = (frmsiz + 1) * 2
        if frames.isEmpty {
            let fscod = Int(bytes[i + 4] >> 6)
            rate = fscod < 3 ? sampleRates[fscod] : sampleRates[Int((bytes[i + 4] >> 4) & 3)] / 2
            let acmod = Int((bytes[i + 4] >> 1) & 7), lfe = Int(bytes[i + 4] & 1)
            channels = acmodChannels[acmod] + lfe
        }
    }
    guard size > 7, i + size <= bytes.count else { break }
    frames.append(Frame(offset: i, size: size))
    i += size
}
guard !frames.isEmpty else { fail("no Dolby frames found") }

// ---------------------------------------------------------------- decoder (E-AC3 handles AC3 frames)
var inFmt = AudioStreamBasicDescription(mSampleRate: rate, mFormatID: kAudioFormatEnhancedAC3, mFormatFlags: 0,
                                        mBytesPerPacket: 0, mFramesPerPacket: 1536, mBytesPerFrame: 0,
                                        mChannelsPerFrame: UInt32(channels), mBitsPerChannel: 0, mReserved: 0)
var pcmFmt = AudioStreamBasicDescription(mSampleRate: rate, mFormatID: kAudioFormatLinearPCM,
                                         mFormatFlags: kLinearPCMFormatFlagIsFloat | kLinearPCMFormatFlagIsPacked,
                                         mBytesPerPacket: UInt32(4 * channels), mFramesPerPacket: 1,
                                         mBytesPerFrame: UInt32(4 * channels), mChannelsPerFrame: UInt32(channels),
                                         mBitsPerChannel: 32, mReserved: 0)
var decoder: AudioConverterRef?
var st = AudioConverterNew(&inFmt, &pcmFmt, &decoder)
if st != noErr {                                      // some systems only expose the AC3 id
    inFmt.mFormatID = kAudioFormatAC3
    st = AudioConverterNew(&inFmt, &pcmFmt, &decoder)
}
guard st == noErr, let dec = decoder else { fail("no Dolby decoder available on this Mac (status \(st))") }

// which output channel is which speaker?
var labels = [AudioChannelLabel](repeating: kAudioChannelLabel_Unknown, count: channels)
var layoutSize: UInt32 = 0
if AudioConverterGetPropertyInfo(dec, kAudioConverterOutputChannelLayout, &layoutSize, nil) == noErr, layoutSize > 0 {
    let raw = UnsafeMutableRawPointer.allocate(byteCount: Int(layoutSize), alignment: 8)
    defer { raw.deallocate() }
    if AudioConverterGetProperty(dec, kAudioConverterOutputChannelLayout, &layoutSize, raw) == noErr {
        var layout = raw.assumingMemoryBound(to: AudioChannelLayout.self)
        var expanded: UnsafeMutableRawPointer?
        if layout.pointee.mChannelLayoutTag != kAudioChannelLayoutTag_UseChannelDescriptions {
            var tag = layout.pointee.mChannelLayoutTag
            var sz: UInt32 = 0
            AudioFormatGetPropertyInfo(kAudioFormatProperty_ChannelLayoutForTag, 4, &tag, &sz)
            if sz > 0 {
                expanded = UnsafeMutableRawPointer.allocate(byteCount: Int(sz), alignment: 8)
                AudioFormatGetProperty(kAudioFormatProperty_ChannelLayoutForTag, 4, &tag, &sz, expanded!)
                layout = expanded!.assumingMemoryBound(to: AudioChannelLayout.self)
            }
        }
        let n = Int(layout.pointee.mNumberChannelDescriptions)
        withUnsafeMutablePointer(to: &layout.pointee.mChannelDescriptions) { p in
            let descs = UnsafeMutableRawPointer(p).assumingMemoryBound(to: AudioChannelDescription.self)
            for k in 0..<min(n, channels) { labels[k] = descs[k].mChannelLabel }
        }
        expanded?.deallocate()
    }
}
if labels.allSatisfy({ $0 == kAudioChannelLabel_Unknown }) {
    // fallback: SMPTE/WAV order L R C LFE Ls Rs
    let wav: [AudioChannelLabel] = [kAudioChannelLabel_Left, kAudioChannelLabel_Right, kAudioChannelLabel_Center,
                                    kAudioChannelLabel_LFEScreen, kAudioChannelLabel_LeftSurround, kAudioChannelLabel_RightSurround]
    for k in 0..<channels { labels[k] = channels == 2 ? (k == 0 ? kAudioChannelLabel_Left : kAudioChannelLabel_Right) : (k < wav.count ? wav[k] : kAudioChannelLabel_Unknown) }
}
// ITU-R BS.775 Lo/Ro downmix: centre and surrounds at -3 dB, LFE dropped
let k3 = Float(0.7071)
var gl = [Float](repeating: 0, count: channels), gr = [Float](repeating: 0, count: channels)
for (c, label) in labels.enumerated() {
    switch label {
    case kAudioChannelLabel_Left, kAudioChannelLabel_LeftWide: gl[c] = 1
    case kAudioChannelLabel_Right, kAudioChannelLabel_RightWide: gr[c] = 1
    case kAudioChannelLabel_Mono: gl[c] = k3; gr[c] = k3
    case kAudioChannelLabel_Center: gl[c] = k3; gr[c] = k3
    case kAudioChannelLabel_LeftSurround, kAudioChannelLabel_RearSurroundLeft, kAudioChannelLabel_LeftSurroundDirect: gl[c] = k3
    case kAudioChannelLabel_RightSurround, kAudioChannelLabel_RearSurroundRight, kAudioChannelLabel_RightSurroundDirect: gr[c] = k3
    case kAudioChannelLabel_CenterSurround: gl[c] = 0.5; gr[c] = 0.5
    default: break
    }
}
// soft limiter: transparent below 0.9, smoothly bends peaks so the full-level Lo/Ro mix never hard-clips
@inline(__always) func soft(_ v: Float) -> Float {
    let a = abs(v)
    return a <= 0.9 ? v : (v < 0 ? -1 : 1) * (0.9 + 0.1 * tanh((a - 0.9) / 0.1))
}

// ---------------------------------------------------------------- AAC writer
guard let stereo = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: rate, channels: 2, interleaved: false) else { fail("format") }
try? FileManager.default.removeItem(atPath: args[2])
var out: AVAudioFile?          // released explicitly at the end so the AAC file is finalised
do {
    out = try AVAudioFile(forWriting: URL(fileURLWithPath: args[2]), settings: [
        AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: rate, AVNumberOfChannelsKey: 2, AVEncoderBitRateKey: bitrate,
    ], commonFormat: .pcmFormatFloat32, interleaved: false)
} catch { fail("cannot create \(args[2]): \(error.localizedDescription)") }

// ---------------------------------------------------------------- decode loop
final class Feed {
    var index = 0
    var desc = AudioStreamPacketDescription()
    var buffer: UnsafeMutableRawPointer?
}
let feed = Feed()
let framesPerChunk: UInt32 = 1536 * 16
let pcm = UnsafeMutablePointer<Float>.allocate(capacity: Int(framesPerChunk) * channels)
defer { pcm.deallocate() }
let outBuf = AVAudioPCMBuffer(pcmFormat: stereo, frameCapacity: framesPerChunk)!
var totalFrames = 0
let feedPtr = Unmanaged.passUnretained(feed).toOpaque()

let inputProc: AudioConverterComplexInputDataProc = { _, ioNumPackets, ioData, outDesc, user in
    let f = Unmanaged<Feed>.fromOpaque(user!).takeUnretainedValue()
    if f.index >= frames.count { ioNumPackets.pointee = 0; return noErr }
    let fr = frames[f.index]
    f.buffer?.deallocate()
    f.buffer = UnsafeMutableRawPointer.allocate(byteCount: fr.size, alignment: 1)
    bytes.withUnsafeBufferPointer { src in f.buffer!.copyMemory(from: src.baseAddress! + fr.offset, byteCount: fr.size) }
    ioData.pointee.mNumberBuffers = 1
    ioData.pointee.mBuffers.mData = f.buffer
    ioData.pointee.mBuffers.mDataByteSize = UInt32(fr.size)
    ioData.pointee.mBuffers.mNumberChannels = UInt32(channels)
    f.desc = AudioStreamPacketDescription(mStartOffset: 0, mVariableFramesInPacket: 0, mDataByteSize: UInt32(fr.size))
    if let outDesc { withUnsafeMutablePointer(to: &f.desc) { outDesc.pointee = $0 } }
    ioNumPackets.pointee = 1
    f.index += 1
    return noErr
}

while true {
    var ioFrames = framesPerChunk
    var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: UInt32(channels),
                                                                       mDataByteSize: framesPerChunk * UInt32(4 * channels),
                                                                       mData: UnsafeMutableRawPointer(pcm)))
    let s = AudioConverterFillComplexBuffer(dec, inputProc, feedPtr, &ioFrames, &abl, nil)
    if s != noErr && ioFrames == 0 { if feed.index < frames.count { fail("decode error \(s) at frame \(feed.index)") }; break }
    if ioFrames == 0 { break }
    let l = outBuf.floatChannelData![0], r = outBuf.floatChannelData![1]
    for n in 0..<Int(ioFrames) {
        var a: Float = 0, b: Float = 0
        let base = n * channels
        for c in 0..<channels { let v = pcm[base + c]; a += gl[c] * v; b += gr[c] * v }
        l[n] = soft(a)
        r[n] = soft(b)
    }
    outBuf.frameLength = ioFrames
    do { try out!.write(from: outBuf) } catch { fail("write failed: \(error.localizedDescription)") }
    totalFrames += Int(ioFrames)
}
feed.buffer?.deallocate()
AudioConverterDispose(dec)
out = nil
let names = labels.map { l -> String in
    switch l { case kAudioChannelLabel_Left: return "L"; case kAudioChannelLabel_Right: return "R"; case kAudioChannelLabel_Center: return "C"
    case kAudioChannelLabel_LFEScreen: return "LFE"; case kAudioChannelLabel_LeftSurround: return "Ls"; case kAudioChannelLabel_RightSurround: return "Rs"
    default: return "\(l)" } }
print("ok \(frames.count) Dolby frames, \(channels)ch [\(names.joined(separator: " "))] \(Int(rate))Hz -> stereo AAC \(bitrate / 1000)k, \(String(format: "%.1f", Double(totalFrames) / rate))s")

// hls_ladder: one video file in, an adaptive HLS ladder out (fMP4 / CMAF segments).
//
// The source is decoded once. Every frame goes to one AVAssetWriter per quality level
// (H.264 video only, 6 s segments) and the sound to one more writer (stereo AAC only), so
// audio is a separate rendition (#EXT-X-MEDIA TYPE=AUDIO) shared by every level: the CMAF
// layout Apple recommends. Roku plays no sound from fMP4 segments that mux audio with video.
// The writers use the Apple HLS output profile and hand back finished segments, which this
// tool writes next to a media playlist per rendition and one master playlist. Roku and the BrightScript simulator (hls.js) then switch
// between the levels as the measured Wi-Fi throughput changes.
//
//   swiftc -O tools/hls_ladder.swift -o tools/build/hls_ladder
//   hls_ladder asset <in.mp4|mov|m4v> <outdir> <1080,720,480,360> [audioFile audioStartMs]
//   hls_ladder mkv   <job.bin>        <outdir> <1080,720,480,360> [audioFile audioStartMs]
//
// "mkv" reads a packet index made by cdn/hls.py (AVFoundation can't open Matroska); the
// H.264/HEVC packets are read from the .mkv at their offsets and decoded by VideoToolbox.
// The optional audio file (AAC/ADTS, M4A, MP3) replaces the source's own audio; it starts
// audioStartMs after the first video frame. Progress lines: "progress 0.42". The last line
// is JSON: {"ok":true,"duration":..,"renditions":[{"height":..,"bandwidth":..}]}.
import AVFoundation
import CoreMedia
import Foundation
import VideoToolbox

setvbuf(stdout, nil, _IOLBF, 0)

func fail(_ msg: String) -> Never {
    print("{\"ok\":false,\"error\":\"\(msg.replacingOccurrences(of: "\"", with: "'"))\"}")
    exit(1)
}

let args = CommandLine.arguments
guard args.count >= 5 else { fail("usage: hls_ladder asset|mkv <in> <outdir> <heights> [audioFile audioStartMs]") }
let mode = args[1], input = args[2], outDir = args[3]
let wanted = args[4].split(separator: ",").compactMap { Int($0) }.sorted(by: >)
let extAudio: String? = args.count > 5 ? args[5] : nil
let extAudioStart = args.count > 6 ? (Double(args[6]) ?? 0) / 1000 : 0
let SEGMENT = 6.0
let AUDIO_BPS = 128_000

// ------------------------------------------------------------------ ladder
struct Rung {
    let height: Int, kbps: Int, profile: String, codec: String
    var width = 0
}
let table: [Int: Rung] = [
    2160: Rung(height: 2160, kbps: 14000, profile: AVVideoProfileLevelH264HighAutoLevel, codec: "avc1.640033"),
    1080: Rung(height: 1080, kbps: 5000, profile: AVVideoProfileLevelH264High40, codec: "avc1.640028"),
    720: Rung(height: 720, kbps: 2800, profile: AVVideoProfileLevelH264HighAutoLevel, codec: "avc1.64001f"),
    480: Rung(height: 480, kbps: 1400, profile: AVVideoProfileLevelH264Main31, codec: "avc1.4d401f"),
    360: Rung(height: 360, kbps: 750, profile: AVVideoProfileLevelH264Main30, codec: "avc1.4d401e"),
]

func even(_ v: Double) -> Int { max(2, Int((v / 2).rounded()) * 2) }

func ladder(srcW: Int, srcH: Int) -> [Rung] {
    var out: [Rung] = []
    for h in wanted where h <= srcH {
        guard var r = table[h] else { continue }
        r.width = even(Double(srcW) * Double(h) / Double(srcH))
        // bit rates in the table are for 16:9; narrower pictures need proportionally fewer bits
        let area = Double(r.width * h) / (Double(h) * 16 / 9 * Double(h))
        r = Rung(height: h, kbps: Int(Double(r.kbps) * min(1, area)), profile: r.profile, codec: r.codec, width: r.width)
        out.append(r)
    }
    if out.isEmpty {                         // smaller than every level: one level at source size
        let h = srcH - srcH % 2
        out.append(Rung(height: h, kbps: max(400, h * 3), profile: AVVideoProfileLevelH264MainAutoLevel,
                        codec: "avc1.4d401e", width: even(Double(srcW))))
    }
    return out
}

// ------------------------------------------------------------------ one writer per level
final class Rendition: NSObject, AVAssetWriterDelegate {
    let rung: Rung?                 // nil = the audio-only rendition
    let name: String
    let dir: String
    let writer: AVAssetWriter
    var video: AVAssetWriterInput?
    var audio: AVAssetWriterInput?
    var segments: [(name: String, dur: Double, bytes: Int)] = []
    let lock = NSLock()
    var failed: String?

    init(_ rung: Rung?, fps: Double) {
        self.rung = rung
        name = rung.map { "\($0.height)p" } ?? "audio"
        dir = (outDir as NSString).appendingPathComponent(name)
        try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        writer = AVAssetWriter(contentType: .mpeg4Movie)
        writer.outputFileTypeProfile = .mpeg4AppleHLS
        writer.preferredOutputSegmentInterval = CMTime(seconds: SEGMENT, preferredTimescale: 1)
        writer.initialSegmentStartTime = .zero
        super.init()
        writer.delegate = self
        if let rung {
        let gop = max(1, Int((fps * 2).rounded()))
        let v = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: rung.width,
            AVVideoHeightKey: rung.height,
            AVVideoScalingModeKey: AVVideoScalingModeResizeAspect,
            AVVideoCompressionPropertiesKey: [
                AVVideoAverageBitRateKey: rung.kbps * 1000,
                AVVideoProfileLevelKey: rung.profile,
                AVVideoMaxKeyFrameIntervalKey: gop,            // same GOP on every level: aligned switch points
                AVVideoMaxKeyFrameIntervalDurationKey: 2.0,
                AVVideoExpectedSourceFrameRateKey: Int(fps.rounded()),
                AVVideoAllowFrameReorderingKey: true,
            ] as [String: Any],
        ])
        v.expectsMediaDataInRealTime = false
        v.mediaTimeScale = 90000
        writer.add(v)
        video = v
        } else {
            let a = AVAssetWriterInput(mediaType: .audio, outputSettings: [
                AVFormatIDKey: kAudioFormatMPEG4AAC,
                AVNumberOfChannelsKey: 2,
                AVSampleRateKey: 48000,
                AVEncoderBitRateKey: AUDIO_BPS,
            ])
            a.expectsMediaDataInRealTime = false
            writer.add(a)
            audio = a
        }
        guard writer.startWriting() else { fail("writer \(name): \(writer.error?.localizedDescription ?? "?")") }
        writer.startSession(atSourceTime: .zero)
    }

    func assetWriter(_ writer: AVAssetWriter, didOutputSegmentData segmentData: Data,
                     segmentType: AVAssetSegmentType, segmentReport: AVAssetSegmentReport?) {
        lock.lock(); defer { lock.unlock() }
        let name: String
        if segmentType == .initialization {
            name = "init.mp4"
        } else {
            name = String(format: "seg%05d.m4s", segments.count + 1)
            let rep = segmentReport?.trackReports.first
            segments.append((name, rep?.duration.seconds ?? SEGMENT, segmentData.count))
        }
        do { try segmentData.write(to: URL(fileURLWithPath: (dir as NSString).appendingPathComponent(name))) }
        catch { failed = "cannot write \(name)" }
    }

    func wait(_ input: AVAssetWriterInput) {
        var n = 0
        while !input.isReadyForMoreMediaData && writer.status == .writing && n < 5000 { usleep(1000); n += 1 }
    }

    func append(video sb: CMSampleBuffer) {
        guard let video else { return }
        wait(video)
        if writer.status == .writing { video.append(sb) }
    }

    func append(audio sb: CMSampleBuffer) {
        guard let audio else { return }
        wait(audio)
        if writer.status == .writing { audio.append(sb) }
    }

    func finish() {
        video?.markAsFinished()
        audio?.markAsFinished()
        let sem = DispatchSemaphore(value: 0)
        writer.finishWriting { sem.signal() }
        sem.wait()
        if writer.status != .completed { fail("\(name): \(writer.error?.localizedDescription ?? "writer failed")") }
        if let failed { fail(failed) }
    }

    // media playlist; returns (peak bps, average bps)
    func playlist() -> (Int, Int) {
        let target = Int((segments.map { $0.dur }.max() ?? SEGMENT).rounded(.up))
        var s = "#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-TARGETDURATION:\(target)\n#EXT-X-MEDIA-SEQUENCE:0\n"
        s += "#EXT-X-PLAYLIST-TYPE:VOD\n#EXT-X-INDEPENDENT-SEGMENTS\n#EXT-X-MAP:URI=\"init.mp4\"\n"
        var peak = 0.0, bytes = 0, total = 0.0
        for g in segments {
            s += String(format: "#EXTINF:%.5f,\n", g.dur) + g.name + "\n"
            if g.dur > 0.5 { peak = max(peak, Double(g.bytes * 8) / g.dur) }
            bytes += g.bytes
            total += g.dur
        }
        s += "#EXT-X-ENDLIST\n"
        try? s.write(toFile: (dir as NSString).appendingPathComponent("index.m3u8"), atomically: true, encoding: .utf8)
        let avg = total > 0 ? Double(bytes * 8) / total : Double(rung?.kbps ?? AUDIO_BPS / 1000) * 1000
        return (Int(max(peak, avg)), Int(avg))
    }
}

// ------------------------------------------------------------------ sources
protocol VideoSource { func next() -> (CVPixelBuffer, CMTime)? }

let pixelAttrs: [String: Any] = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange]

/// The picture of an AVFoundation file, on a reader of its own. When a frame can't be decoded
/// (AVFoundation then fails the whole reader, e.g. -12137 in one Internet Archive upload), reading
/// restarts a second further on, so one damaged spot costs about a second instead of the rest of the film.
final class AssetVideo: VideoSource {
    let asset: AVAsset, track: AVAssetTrack
    var reader: AVAssetReader!, out: AVAssetReaderTrackOutput!
    var last = -1.0, restarts = 0
    init(_ asset: AVAsset, _ track: AVAssetTrack) {
        self.asset = asset; self.track = track
        guard open(from: nil) else { fail(reader?.error?.localizedDescription ?? "cannot decode video") }
    }
    @discardableResult func open(from: Double?) -> Bool {
        guard let r = try? AVAssetReader(asset: asset) else { return false }
        if let from { r.timeRange = CMTimeRange(start: CMTime(seconds: from, preferredTimescale: 600), end: asset.duration) }
        let o = AVAssetReaderTrackOutput(track: track, outputSettings: pixelAttrs)
        o.alwaysCopiesSampleData = false
        r.add(o)
        reader = r; out = o
        return r.startReading()
    }
    func next() -> (CVPixelBuffer, CMTime)? {
        while true {
            while let sb = out.copyNextSampleBuffer() {
                let pts = CMSampleBufferGetPresentationTimeStamp(sb)
                if pts.seconds <= last { continue }                 // frames before the restart point
                if let pb = CMSampleBufferGetImageBuffer(sb) { last = pts.seconds; return (pb, pts) }
            }
            guard reader.status == .failed, restarts < 50, last < asset.duration.seconds - 1.5 else { return nil }
            restarts += 1
            let resume = max(last, 0) + 1.0
            FileHandle.standardError.write("hls_ladder: undecodable frame after \(String(format: "%.1f", last)) s (\(reader.error?.localizedDescription ?? "?")), resuming at \(String(format: "%.1f", resume)) s\n".data(using: .utf8)!)
            last = resume - 0.001
            if !open(from: resume) { return nil }
        }
    }
}

/// Matroska packets (from the job index) -> VideoToolbox -> frames in presentation order.
final class MkvVideo: VideoSource {
    struct Packet { let pos: UInt64; let size: Int; let us: Int64 }
    let file: FileHandle
    let fmt: CMVideoFormatDescription
    var session: VTDecompressionSession!
    var packets: [Packet] = []
    var i = 0
    var pending: [(CVPixelBuffer, Int64)] = []
    let depth = 16

    init(job: Data) {
        var off = 0
        func u32() -> Int { let v = job[off..<off + 4].reduce(0) { ($0 << 8) | Int($1) }; off += 4; return v }
        func u64() -> UInt64 { let v = job[off..<off + 8].reduce(UInt64(0)) { ($0 << 8) | UInt64($1) }; off += 8; return v }
        func bytes(_ n: Int) -> Data { let d = job.subdata(in: off..<off + n); off += n; return d }
        guard String(data: bytes(4), encoding: .ascii) == "NXHL" else { fail("bad job file") }
        let codec = String(data: bytes(4), encoding: .ascii) ?? "avc1"
        let w = u32(), h = u32()
        let priv = bytes(u32())
        guard let path = String(data: bytes(u32()), encoding: .utf8), let fh = FileHandle(forReadingAtPath: path) else { fail("cannot open source") }
        file = fh
        let n = u32()
        packets.reserveCapacity(n)
        for _ in 0..<n {
            let pos = u64(), size = u32()
            let us = Int64(bitPattern: u64())
            packets.append(Packet(pos: pos, size: size, us: us))
        }
        var f: CMVideoFormatDescription?
        let atoms: [String: Any] = [codec == "hvc1" ? "hvcC" : "avcC": priv]
        CMVideoFormatDescriptionCreate(allocator: nil, codecType: codec == "hvc1" ? kCMVideoCodecType_HEVC : kCMVideoCodecType_H264,
                                       width: Int32(w), height: Int32(h),
                                       extensions: [kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms: atoms] as CFDictionary,
                                       formatDescriptionOut: &f)
        guard let f else { fail("video format description failed") }
        fmt = f
        var s: VTDecompressionSession?
        VTDecompressionSessionCreate(allocator: nil, formatDescription: fmt, decoderSpecification: nil,
                                     imageBufferAttributes: pixelAttrs as CFDictionary, outputCallback: nil, decompressionSessionOut: &s)
        guard let s else { fail("no decoder for \(codec)") }
        session = s
    }

    var firstUs: Int64 { packets.map { $0.us }.min() ?? 0 }
    var lastUs: Int64 { packets.map { $0.us }.max() ?? 0 }

    func decode(_ p: Packet) {
        file.seek(toFileOffset: p.pos)
        let data = file.readData(ofLength: p.size)
        guard data.count == p.size else { return }
        let mem = UnsafeMutableRawPointer.allocate(byteCount: p.size, alignment: 16)
        data.withUnsafeBytes { mem.copyMemory(from: $0.baseAddress!, byteCount: p.size) }
        var block: CMBlockBuffer?
        CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: mem, blockLength: p.size, blockAllocator: kCFAllocatorDefault,
                                           customBlockSource: nil, offsetToData: 0, dataLength: p.size, flags: 0, blockBufferOut: &block)
        var sb: CMSampleBuffer?
        var size = p.size
        var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: CMTime(value: p.us, timescale: 1_000_000), decodeTimeStamp: .invalid)
        CMSampleBufferCreateReady(allocator: nil, dataBuffer: block, formatDescription: fmt, sampleCount: 1,
                                  sampleTimingEntryCount: 1, sampleTimingArray: &timing, sampleSizeEntryCount: 1,
                                  sampleSizeArray: &size, sampleBufferOut: &sb)
        guard let sb else { return }
        let us = p.us
        VTDecompressionSessionDecodeFrame(session, sampleBuffer: sb, flags: [], infoFlagsOut: nil) { status, _, buf, _, _ in
            if status == noErr, let buf { self.pending.append((buf, us)) }
        }
        VTDecompressionSessionWaitForAsynchronousFrames(session)
    }

    func next() -> (CVPixelBuffer, CMTime)? {
        while pending.count < depth && i < packets.count {
            decode(packets[i])
            i += 1
        }
        guard !pending.isEmpty else { return nil }
        let k = pending.indices.min { pending[$0].1 < pending[$1].1 }!
        let f = pending.remove(at: k)
        return (f.0, CMTime(value: f.1, timescale: 1_000_000))
    }
}

let lpcm: [String: Any] = [
    AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 48000, AVNumberOfChannelsKey: 2,
    AVLinearPCMBitDepthKey: 16, AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false,
]

func shifted(_ sb: CMSampleBuffer, by off: CMTime) -> CMSampleBuffer? {
    var count: CMItemCount = 0
    CMSampleBufferGetSampleTimingInfoArray(sb, entryCount: 0, arrayToFill: nil, entriesNeededOut: &count)
    var info = [CMSampleTimingInfo](repeating: CMSampleTimingInfo(), count: max(count, 1))
    CMSampleBufferGetSampleTimingInfoArray(sb, entryCount: count, arrayToFill: &info, entriesNeededOut: &count)
    for k in 0..<count {
        info[k].presentationTimeStamp = CMTimeAdd(info[k].presentationTimeStamp, off)
        if info[k].decodeTimeStamp.isValid { info[k].decodeTimeStamp = CMTimeAdd(info[k].decodeTimeStamp, off) }
    }
    var out: CMSampleBuffer?
    CMSampleBufferCreateCopyWithNewTiming(allocator: nil, sampleBuffer: sb, sampleTimingEntryCount: count,
                                          sampleTimingArray: &info, sampleBufferOut: &out)
    return out
}

// ------------------------------------------------------------------ set up
var vsrc: VideoSource
var readers: [AVAssetReader] = []
var audioOut: AVAssetReaderOutput?
var srcW = 1920, srcH = 1080, fps = 25.0
var t0 = CMTime.zero          // first video frame -> 0
var audioShift = CMTime.zero  // added to audio times
var duration = 0.0

func audioReader(_ path: String) -> AVAssetReaderOutput? {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    let tracks = asset.tracks(withMediaType: .audio)
    guard !tracks.isEmpty, let r = try? AVAssetReader(asset: asset) else { return nil }
    let o = AVAssetReaderAudioMixOutput(audioTracks: [tracks[0]], audioSettings: lpcm)
    o.alwaysCopiesSampleData = false
    guard r.canAdd(o) else { return nil }
    r.add(o)
    guard r.startReading() else { return nil }
    readers.append(r)
    return o
}

if mode == "asset" {
    let asset = AVURLAsset(url: URL(fileURLWithPath: input))
    guard let vt = asset.tracks(withMediaType: .video).first else { fail("no video track") }
    let size = vt.naturalSize.applying(vt.preferredTransform)
    srcW = Int(abs(size.width)); srcH = Int(abs(size.height))
    fps = Double(vt.nominalFrameRate) > 1 ? Double(vt.nominalFrameRate) : 25
    duration = asset.duration.seconds
    // picture and sound on separate readers: a picture decode error then can't cut the sound short
    let av = AssetVideo(asset, vt)
    vsrc = av
    var ownAudio: AVAssetReaderAudioMixOutput?
    if extAudio == nil, let at = asset.tracks(withMediaType: .audio).first, let ra = try? AVAssetReader(asset: asset) {
        let ao = AVAssetReaderAudioMixOutput(audioTracks: [at], audioSettings: lpcm)
        ao.alwaysCopiesSampleData = false
        if ra.canAdd(ao) {
            ra.add(ao)
            if ra.startReading() { readers.append(ra); ownAudio = ao }   // e.g. Dolby audio macOS can't decode: picture only
        }
    }
    audioOut = ownAudio
    t0 = vt.timeRange.start
    if ownAudio != nil { audioShift = CMTimeMultiply(t0, multiplier: -1) }
} else if mode == "mkv" {
    guard let job = FileManager.default.contents(atPath: input) else { fail("cannot read job") }
    let mv = MkvVideo(job: job)
    srcW = Int(CMVideoFormatDescriptionGetDimensions(mv.fmt).width)
    srcH = Int(CMVideoFormatDescriptionGetDimensions(mv.fmt).height)
    if mv.packets.count > 2 {
        let span = Double(mv.lastUs - mv.firstUs) / 1e6
        fps = span > 0 ? Double(mv.packets.count - 1) / span : 25
    }
    t0 = CMTime(value: mv.firstUs, timescale: 1_000_000)
    duration = Double(mv.lastUs - mv.firstUs) / 1e6
    vsrc = mv
} else {
    fail("mode must be asset or mkv")
}
if let extAudio {
    audioOut = audioReader(extAudio)
    if audioOut == nil { FileHandle.standardError.write("hls_ladder: audio file unreadable, writing video only\n".data(using: .utf8)!) }
    audioShift = CMTime(seconds: extAudioStart, preferredTimescale: 48000)
}
fps = min(max(fps, 10), 60)

let rungs = ladder(srcW: srcW, srcH: srcH)
let levels = rungs.map { Rendition($0, fps: fps) }
let audioLevel: Rendition? = audioOut != nil ? Rendition(nil, fps: fps) : nil
let frameDur = CMTime(seconds: 1 / fps, preferredTimescale: 90000)

func nextAudio() -> CMSampleBuffer? {
    while let o = audioOut, let sb = o.copyNextSampleBuffer() {
        guard let s = shifted(sb, by: audioShift) else { continue }
        if CMSampleBufferGetPresentationTimeStamp(s).seconds >= 0 { return s }
    }
    return nil
}

func nextVideo() -> (CMSampleBuffer, CMTime)? {
    while let (pb, pts) = vsrc.next() {
        let t = CMTimeSubtract(pts, t0)
        if t.seconds < 0 { continue }
        var fmt: CMVideoFormatDescription?
        CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: pb, formatDescriptionOut: &fmt)
        var timing = CMSampleTimingInfo(duration: frameDur, presentationTimeStamp: t, decodeTimeStamp: .invalid)
        var sb: CMSampleBuffer?
        if let fmt { CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: pb, formatDescription: fmt, sampleTiming: &timing, sampleBufferOut: &sb) }
        if let sb { return (sb, t) }
    }
    return nil
}

// ------------------------------------------------------------------ encode (interleaved by time)
var v = nextVideo()
var au = nextAudio()
var lastV = CMTime.negativeInfinity
var lastReport = Date()
while v != nil || au != nil {
    let takeVideo: Bool
    if let v, let au { takeVideo = v.1 <= CMSampleBufferGetPresentationTimeStamp(au) } else { takeVideo = v != nil }
    if takeVideo, let cur = v {
        if cur.1 > lastV {
            for l in levels { l.append(video: cur.0) }
            lastV = cur.1
        }
        v = nextVideo()
        if Date().timeIntervalSince(lastReport) > 2, duration > 0 {
            print(String(format: "progress %.4f", min(1, cur.1.seconds / duration)))
            lastReport = Date()
        }
    } else if let a = au {
        audioLevel?.append(audio: a)
        au = nextAudio()
        // audio running far past the end of the picture: stop there
        if v == nil, CMSampleBufferGetPresentationTimeStamp(a) > CMTimeAdd(lastV, CMTime(seconds: 1, preferredTimescale: 1)) { au = nil }
    }
}
guard lastV.isNumeric else { fail("no video frames decoded") }
for l in levels { l.finish() }
audioLevel?.finish()

// ------------------------------------------------------------------ playlists
var master = "#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-INDEPENDENT-SEGMENTS\n"
var audioPeak = 0, audioAvg = 0
if let audioLevel {
    (audioPeak, audioAvg) = audioLevel.playlist()
    master += "#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID=\"aac\",NAME=\"Stereo\",DEFAULT=YES,AUTOSELECT=YES,CHANNELS=\"2\",URI=\"audio/index.m3u8\"\n"
}
var report: [[String: Any]] = []
for l in levels {
    guard let rung = l.rung else { continue }
    let (peak, avg) = l.playlist()
    let codecs = audioLevel != nil ? "\(rung.codec),mp4a.40.2" : rung.codec
    master += "#EXT-X-STREAM-INF:BANDWIDTH=\(peak + audioPeak),AVERAGE-BANDWIDTH=\(avg + audioAvg),RESOLUTION=\(rung.width)x\(rung.height),"
    master += String(format: "FRAME-RATE=%.3f,", fps) + "CODECS=\"\(codecs)\"" + (audioLevel != nil ? ",AUDIO=\"aac\"" : "")
    master += "\n\(rung.height)p/index.m3u8\n"
    report.append(["height": rung.height, "width": rung.width, "bandwidth": peak + audioPeak, "average": avg + audioAvg,
                   "segments": l.segments.count, "codecs": codecs])
}
try? master.write(toFile: (outDir as NSString).appendingPathComponent("master.m3u8"), atomically: true, encoding: .utf8)
let json = try! JSONSerialization.data(withJSONObject: ["ok": true, "duration": lastV.seconds, "fps": fps,
                                                         "audio": audioOut != nil, "renditions": report])
print(String(data: json, encoding: .utf8)!)

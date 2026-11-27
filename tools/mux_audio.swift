// Mux an audio file into an MP4 (video copied as-is, audio passthrough AAC). No ffmpeg needed.
//   swiftc -O tools/mux_audio.swift -o /tmp/mux_audio
//   /tmp/mux_audio <video-in.mp4> <audio.m4a> <out.mp4>
import AVFoundation
import Foundation

let a = CommandLine.arguments
guard a.count == 4 else { print("usage: mux_audio <video.mp4> <audio.m4a> <out.mp4>"); exit(2) }
let video = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let audio = AVURLAsset(url: URL(fileURLWithPath: a[2]))
let out = URL(fileURLWithPath: a[3])
try? FileManager.default.removeItem(at: out)

let comp = AVMutableComposition()
let sem = DispatchSemaphore(value: 0)
Task {
    do {
        let vTrack = try await video.loadTracks(withMediaType: .video).first!
        let aTrack = try await audio.loadTracks(withMediaType: .audio).first!
        let vDur = try await video.load(.duration)
        let aDur = try await audio.load(.duration)
        let range = CMTimeRange(start: .zero, duration: vDur)
        let cv = comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid)!
        try cv.insertTimeRange(range, of: vTrack, at: .zero)
        cv.preferredTransform = try await vTrack.load(.preferredTransform)
        let ca = comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)!
        try ca.insertTimeRange(CMTimeRange(start: .zero, duration: CMTimeMinimum(vDur, aDur)), of: aTrack, at: .zero)

        let ex = AVAssetExportSession(asset: comp, presetName: AVAssetExportPresetPassthrough)!
        ex.outputURL = out
        ex.outputFileType = .mp4
        ex.shouldOptimizeForNetworkUse = true
        await ex.export()
        print(ex.status == .completed ? "muxed \(out.path)" : "FAILED: \(String(describing: ex.error))")
    } catch {
        print("FAILED: \(error)")
    }
    sem.signal()
}
sem.wait()

import AVFoundation
import CoreMedia
import Foundation
import ScreenCaptureKit

/// Captures system-wide macOS audio (Meet, Zoom, Teams, Slack, YouTube, Discord) via ScreenCaptureKit
/// with `excludesCurrentProcessAudio = true` so Tonal AI never hears its own translated TTS playback.
final class SystemAudioCapture: NSObject, SCStreamOutput, SCStreamDelegate {
    enum CaptureError: LocalizedError {
        case noDisplayAvailable
        case failedToStart(String)

        var errorDescription: String? {
            switch self {
            case .noDisplayAvailable:
                return "No display found for ScreenCaptureKit system audio capture."
            case .failedToStart(let reason):
                return "System audio capture failed: \(reason)"
            }
        }
    }

    private var stream: SCStream?
    private let sampleQueue = DispatchQueue(label: "ai.tonal.system-audio", qos: .userInteractive)
    private let targetFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16_000,
        channels: 1,
        interleaved: true
    )!
    private var converter: AVAudioConverter?
    private var lastSourceFormat: AVAudioFormat?
    private var onPCMChunk: ((Data) -> Void)?
    private var onError: ((Error) -> Void)?

    func start(
        onPCMChunk: @escaping (Data) -> Void,
        onError: @escaping (Error) -> Void
    ) async throws {
        self.onPCMChunk = onPCMChunk
        self.onError = onError

        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        guard let display = content.displays.first else {
            throw CaptureError.noDisplayAvailable
        }

        let filter = SCContentFilter(display: display, excludingWindows: [])
        let config = SCStreamConfiguration()
        config.capturesAudio = true
        config.excludesCurrentProcessAudio = true
        config.sampleRate = 16_000
        config.channelCount = 1
        // Minimize video overhead since we only need the audio track.
        config.width = 2
        config.height = 2
        config.minimumFrameInterval = CMTime(value: 1, timescale: 1)

        let scStream = SCStream(filter: filter, configuration: config, delegate: self)
        try scStream.addStreamOutput(self, type: .audio, sampleHandlerQueue: sampleQueue)
        do {
            try await scStream.startCapture()
        } catch {
            throw CaptureError.failedToStart(error.localizedDescription)
        }
        self.stream = scStream
    }

    func stop() async {
        guard let active = stream else { return }
        stream = nil
        converter = nil
        lastSourceFormat = nil
        onPCMChunk = nil
        onError = nil
        try? await active.stopCapture()
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio,
              CMSampleBufferDataIsReady(sampleBuffer),
              let pcmData = convertSampleBufferToPCM16(sampleBuffer),
              !pcmData.isEmpty else {
            return
        }
        onPCMChunk?(pcmData)
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        onError?(error)
    }

    private func convertSampleBufferToPCM16(_ sampleBuffer: CMSampleBuffer) -> Data? {
        guard let formatDesc = CMSampleBufferGetFormatDescription(sampleBuffer),
              let asbdPtr = CMAudioFormatDescriptionGetStreamBasicDescription(formatDesc) else {
            return nil
        }

        var asbd = asbdPtr.pointee
        guard let srcFormat = AVAudioFormat(streamDescription: &asbd) else {
            return nil
        }

        let numSamples = CMSampleBufferGetNumSamples(sampleBuffer)
        guard numSamples > 0 else { return nil }

        // Fast path: already 16kHz mono Int16
        if srcFormat.commonFormat == .pcmFormatInt16 &&
            Int(srcFormat.sampleRate) == 16_000 &&
            srcFormat.channelCount == 1 {
            return extractRawBytes(from: sampleBuffer)
        }

        if converter == nil || lastSourceFormat != srcFormat {
            converter = AVAudioConverter(from: srcFormat, to: targetFormat)
            lastSourceFormat = srcFormat
        }

        guard let converter,
              let inputBuffer = AVAudioPCMBuffer(pcmFormat: srcFormat, frameCapacity: AVAudioFrameCount(numSamples)) else {
            return nil
        }
        inputBuffer.frameLength = AVAudioFrameCount(numSamples)

        let copyStatus = CMSampleBufferCopyPCMDataIntoAudioBufferList(
            sampleBuffer,
            at: 0,
            frameCount: Int32(numSamples),
            into: inputBuffer.mutableAudioBufferList
        )
        guard copyStatus == noErr else {
            return nil
        }

        let ratio = targetFormat.sampleRate / srcFormat.sampleRate
        let outputCapacity = AVAudioFrameCount(Double(numSamples) * ratio) + 32
        guard let outputBuffer = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outputCapacity) else {
            return nil
        }

        var provided = false
        var error: NSError?
        let status = converter.convert(to: outputBuffer, error: &error) { _, outStatus in
            if provided {
                outStatus.pointee = .noDataNow
                return nil
            }
            provided = true
            outStatus.pointee = .haveData
            return inputBuffer
        }

        guard status != .error, error == nil,
              outputBuffer.frameLength > 0,
              let channelData = outputBuffer.int16ChannelData else {
            return nil
        }

        return Data(bytes: channelData[0], count: Int(outputBuffer.frameLength) * 2)
    }

    private func extractRawBytes(from sampleBuffer: CMSampleBuffer) -> Data? {
        guard let blockBuffer = CMSampleBufferGetDataBuffer(sampleBuffer) else { return nil }
        var lengthAtOffset = 0
        var totalLength = 0
        var dataPointer: UnsafeMutablePointer<Int8>?
        let status = CMBlockBufferGetDataPointer(
            blockBuffer,
            atOffset: 0,
            lengthAtOffsetOut: &lengthAtOffset,
            totalLengthOut: &totalLength,
            dataPointerOut: &dataPointer
        )
        guard status == kCMBlockBufferNoErr, let ptr = dataPointer, totalLength > 0 else {
            return nil
        }
        return Data(bytes: ptr, count: totalLength)
    }
}

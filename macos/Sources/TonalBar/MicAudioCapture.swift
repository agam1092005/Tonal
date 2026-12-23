import AVFoundation
import Foundation

/// Captures microphone audio via AVAudioEngine with Apple hardware voice-processing AEC enabled
/// to prevent acoustic feedback during two-way calls. Outputs 16kHz mono Int16 PCM Data chunks.
final class MicAudioCapture {
    enum MicError: LocalizedError {
        case permissionDenied
        case invalidInputFormat
        case startFailed(String)

        var errorDescription: String? {
            switch self {
            case .permissionDenied:
                return "Microphone access is denied. Enable Tonal AI in System Settings → Privacy & Security → Microphone."
            case .invalidInputFormat:
                return "No valid microphone input format detected."
            case .startFailed(let reason):
                return "Microphone capture failed: \(reason)"
            }
        }
    }

    private let engine = AVAudioEngine()
    private let targetFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16_000,
        channels: 1,
        interleaved: true
    )!
    private var converter: AVAudioConverter?
    private var isRunning = false

    func start(onPCMChunk: @escaping (Data) -> Void) async throws {
        let granted = await Self.requestPermission()
        guard granted else {
            throw MicError.permissionDenied
        }

        stop()

        let inputNode = engine.inputNode
        // Enable Apple hardware acoustic echo cancellation where supported.
        try? inputNode.setVoiceProcessingEnabled(true)

        let inputFormat = inputNode.outputFormat(forBus: 0)
        guard inputFormat.sampleRate > 0, inputFormat.channelCount > 0 else {
            throw MicError.invalidInputFormat
        }

        converter = AVAudioConverter(from: inputFormat, to: targetFormat)
        let targetFormat = self.targetFormat

        inputNode.installTap(onBus: 0, bufferSize: 1024, format: inputFormat) { [weak self] buffer, _ in
            guard let self, let converter = self.converter else { return }
            let ratio = targetFormat.sampleRate / inputFormat.sampleRate
            let capacity = AVAudioFrameCount(Double(buffer.frameLength) * ratio) + 32
            guard let converted = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: capacity) else {
                return
            }

            var provided = false
            var convError: NSError?
            let status = converter.convert(to: converted, error: &convError) { _, outStatus in
                if provided {
                    outStatus.pointee = .noDataNow
                    return nil
                }
                provided = true
                outStatus.pointee = .haveData
                return buffer
            }

            guard status != .error, convError == nil,
                  converted.frameLength > 0,
                  let channelData = converted.int16ChannelData else {
                return
            }

            let data = Data(bytes: channelData[0], count: Int(converted.frameLength) * 2)
            if !data.isEmpty {
                onPCMChunk(data)
            }
        }

        do {
            engine.prepare()
            try engine.start()
            isRunning = true
        } catch {
            inputNode.removeTap(onBus: 0)
            throw MicError.startFailed(error.localizedDescription)
        }
    }

    func stop() {
        guard isRunning else { return }
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        converter = nil
        isRunning = false
    }

    private static func requestPermission() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized:
            return true
        case .notDetermined:
            return await withCheckedContinuation { continuation in
                AVCaptureDevice.requestAccess(for: .audio) { granted in
                    continuation.resume(returning: granted)
                }
            }
        default:
            return false
        }
    }
}

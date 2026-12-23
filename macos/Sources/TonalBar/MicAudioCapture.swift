import AVFoundation
import CoreAudio
import CoreMedia
import Foundation

/// Captures a specific physical microphone by UID via AVCaptureSession + AVCaptureAudioDataOutput.
/// Unlike AVAudioEngine.inputNode, AVCaptureSession pinned to a device UID is 100% immune to
/// macOS System Default Input Device switching to BlackHole 2ch.
final class MicAudioCapture: NSObject, AVCaptureAudioDataOutputSampleBufferDelegate {
    enum MicError: LocalizedError {
        case permissionDenied
        case deviceNotFound(String)
        case startFailed(String)

        var errorDescription: String? {
            switch self {
            case .permissionDenied:
                return "Microphone access is denied. Enable Tonal AI in System Settings → Privacy & Security → Microphone."
            case .deviceNotFound(let label):
                return "Physical microphone '\(label)' could not be opened."
            case .startFailed(let reason):
                return "Microphone capture failed: \(reason)"
            }
        }
    }

    private var session: AVCaptureSession?
    private let sampleQueue = DispatchQueue(label: "ai.tonal.mic-capture", qos: .userInteractive)
    private let targetFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16_000,
        channels: 1,
        interleaved: true
    )!
    private var converter: AVAudioConverter?
    private var lastSourceFormat: AVAudioFormat?
    private var onPCMChunk: ((Data) -> Void)?
    private var onLevel: ((Float) -> Void)?
    private var lastLevelReport: CFAbsoluteTime = 0

    func start(
        inputDeviceUID: String? = nil,
        onPCMChunk: @escaping (Data) -> Void,
        onLevel: ((Float) -> Void)? = nil
    ) async throws {
        let granted = await Self.requestPermission()
        guard granted else {
            throw MicError.permissionDenied
        }

        stop()
        self.onPCMChunk = onPCMChunk
        self.onLevel = onLevel

        let device: AVCaptureDevice?
        if let uid = inputDeviceUID, !uid.isEmpty {
            device = AVCaptureDevice(uniqueID: uid) ?? Self.fallbackPhysicalCaptureDevice()
        } else {
            device = Self.fallbackPhysicalCaptureDevice() ?? AVCaptureDevice.default(for: .audio)
        }

        guard let micDevice = device else {
            throw MicError.deviceNotFound(inputDeviceUID ?? "default")
        }

        let captureSession = AVCaptureSession()
        captureSession.beginConfiguration()

        do {
            let input = try AVCaptureDeviceInput(device: micDevice)
            guard captureSession.canAddInput(input) else {
                captureSession.commitConfiguration()
                throw MicError.startFailed("Cannot add microphone input \(micDevice.localizedName).")
            }
            captureSession.addInput(input)

            let output = AVCaptureAudioDataOutput()
            output.setSampleBufferDelegate(self, queue: sampleQueue)
            guard captureSession.canAddOutput(output) else {
                captureSession.commitConfiguration()
                throw MicError.startFailed("Cannot attach audio output.")
            }
            captureSession.addOutput(output)
        } catch let err as MicError {
            throw err
        } catch {
            captureSession.commitConfiguration()
            throw MicError.startFailed(error.localizedDescription)
        }

        captureSession.commitConfiguration()
        self.session = captureSession
        captureSession.startRunning()
    }

    func stop() {
        if let active = session {
            active.stopRunning()
            session = nil
        }
        converter = nil
        lastSourceFormat = nil
        onPCMChunk = nil
        onLevel = nil
    }

    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard CMSampleBufferDataIsReady(sampleBuffer),
              let pcmData = convertSampleBufferToPCM16(sampleBuffer),
              !pcmData.isEmpty else {
            return
        }
        onPCMChunk?(pcmData)
        if let onLevel {
            let now = CFAbsoluteTimeGetCurrent()
            if now - lastLevelReport >= 0.15 {
                lastLevelReport = now
                onLevel(EchoFilter.rms(ofPCM16: pcmData))
            }
        }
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
        guard copyStatus == noErr else { return nil }

        let ratio = targetFormat.sampleRate / srcFormat.sampleRate
        let capacity = AVAudioFrameCount(Double(numSamples) * ratio) + 32
        guard let outputBuffer = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: capacity) else {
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

    private static func fallbackPhysicalCaptureDevice() -> AVCaptureDevice? {
        let discovery = AVCaptureDevice.DiscoverySession(
            deviceTypes: [.builtInMicrophone, .externalUnknown],
            mediaType: .audio,
            position: .unspecified
        )
        return discovery.devices.first(where: {
            let name = $0.localizedName.lowercased()
            return !name.contains("blackhole") && !name.contains("virtual") && !name.contains("teams audio")
        })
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

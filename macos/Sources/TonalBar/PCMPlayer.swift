import AVFoundation
import AudioToolbox
import CoreAudio
import Foundation

/// Sequential PCM16 (16kHz mono) playback queue backed by AVAudioEngine + AVAudioPlayerNode.
/// Supports explicit CoreAudio output device routing (e.g. BlackHole 2ch) and defends against
/// macOS CoreAudio resetting `CurrentDevice` back to speakers when default input/output changes.
final class PCMPlayer {
    enum PlayerError: LocalizedError {
        case deviceNotFound(String)
        case failedToSetDevice(OSStatus)
        case engineStartFailed(String)

        var errorDescription: String? {
            switch self {
            case .deviceNotFound(let name):
                return "Output device '\(name)' is not connected."
            case .failedToSetDevice(let status):
                return "Failed to bind audio output device (CoreAudio status \(status))."
            case .engineStartFailed(let reason):
                return "Audio playback failed to start: \(reason)"
            }
        }
    }

    private let engine = AVAudioEngine()
    private let playerNode = AVAudioPlayerNode()
    private let pcmFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16_000,
        channels: 1,
        interleaved: true
    )!
    private let queue = DispatchQueue(label: "ai.tonal.pcm-player")
    private let stateLock = NSLock()
    private var playbackBusyUntil: CFAbsoluteTime = 0
    private var lastReferenceRMS: Float = 0
    private var isConfigured = false
    private var isRunning = false
    private var configuredDeviceUID: String?
    private var targetDeviceID: AudioDeviceID?
    private var configChangeObserver: NSObjectProtocol?

    init() {
        // Re-assert our pinned virtual cable whenever macOS changes system audio routing
        // (e.g. switching Default Input to BlackHole 2ch snaps unbound engines back to speakers!).
        configChangeObserver = NotificationCenter.default.addObserver(
            forName: .AVAudioEngineConfigurationChange,
            object: engine,
            queue: nil
        ) { [weak self] _ in
            guard let self else { return }
            self.queue.async {
                guard self.isRunning, let expectedID = self.targetDeviceID else { return }
                if self.currentOutputDeviceIDLocked() != expectedID {
                    self.rebindAndRestartLocked(expectedID)
                }
            }
        }
    }

    deinit {
        if let observer = configChangeObserver {
            NotificationCenter.default.removeObserver(observer)
        }
    }

    /// Returns true while TTS audio is actively playing or within the room-reverb tail window.
    var isSpeaking: Bool {
        stateLock.lock()
        defer { stateLock.unlock() }
        return CFAbsoluteTimeGetCurrent() < playbackBusyUntil
    }

    /// Smooth instantaneous reference RMS of Tonal's TTS output for full-duplex double-talk detection.
    var currentReferenceRMS: Float {
        stateLock.lock()
        defer { stateLock.unlock() }
        let active = CFAbsoluteTimeGetCurrent() < playbackBusyUntil
        return active ? lastReferenceRMS : 0
    }

    func configure(outputDeviceUID: String?) throws {
        try queue.sync {
            if isRunning {
                playerNode.stop()
                engine.stop()
                isRunning = false
            }

            if !isConfigured {
                engine.attach(playerNode)
                engine.connect(playerNode, to: engine.mainMixerNode, format: pcmFormat)
                isConfigured = true
            }

            if let uid = outputDeviceUID, !uid.isEmpty {
                guard let deviceID = AudioDeviceManager.deviceID(forUID: uid) else {
                    throw PlayerError.deviceNotFound(uid)
                }
                targetDeviceID = deviceID
                try setOutputDeviceLocked(deviceID)
            } else {
                targetDeviceID = nil
            }

            configuredDeviceUID = outputDeviceUID
            try startEngineLocked()

            // Verify macOS actually honored the requested output device after engine.start().
            if let expectedID = targetDeviceID, currentOutputDeviceIDLocked() != expectedID {
                try setOutputDeviceLocked(expectedID)
                engine.stop()
                try startEngineLocked()
                guard currentOutputDeviceIDLocked() == expectedID else {
                    engine.stop()
                    isRunning = false
                    throw PlayerError.failedToSetDevice(-2)
                }
            }
        }
    }

    func enqueue(pcmOrWavData data: Data) {
        queue.async { [weak self] in
            guard let self else { return }
            guard !data.isEmpty else { return }

            // Hard safety check: NEVER leak virtual-mic audio onto laptop speakers if CoreAudio drifted!
            if let expectedID = self.targetDeviceID {
                let actual = self.currentOutputDeviceIDLocked()
                if actual != expectedID {
                    self.rebindAndRestartLocked(expectedID)
                    guard self.currentOutputDeviceIDLocked() == expectedID else {
                        return
                    }
                }
            }

            if !self.isRunning {
                do {
                    try self.startEngineLocked()
                } catch {
                    return
                }
            }

            let pcmBytes = Self.stripWavHeaderIfPresent(data)
            let frameCount = UInt32(pcmBytes.count / 2)
            guard frameCount > 0,
                  let buffer = AVAudioPCMBuffer(pcmFormat: self.pcmFormat, frameCapacity: frameCount),
                  let channelData = buffer.int16ChannelData else {
                return
            }

            buffer.frameLength = frameCount
            pcmBytes.withUnsafeBytes { rawBuffer in
                guard let src = rawBuffer.baseAddress else { return }
                memcpy(channelData[0], src, Int(frameCount) * 2)
            }

            // Track scheduled playback end time (+900ms room/device-echo tail) and smooth reference RMS.
            let chunkRMS = EchoFilter.rms(ofPCM16: pcmBytes)
            let durationSeconds = Double(frameCount) / 16_000.0
            let now = CFAbsoluteTimeGetCurrent()
            self.stateLock.lock()
            let startAt = max(now, self.playbackBusyUntil)
            self.playbackBusyUntil = startAt + durationSeconds + 0.90
            self.lastReferenceRMS = max(chunkRMS, self.lastReferenceRMS * 0.78)
            self.stateLock.unlock()

            self.playerNode.scheduleBuffer(buffer, completionHandler: nil)
            if !self.playerNode.isPlaying {
                self.playerNode.play()
            }
        }
    }

    func stop() {
        queue.sync {
            playerNode.stop()
            engine.stop()
            isRunning = false
        }
        stateLock.lock()
        playbackBusyUntil = 0
        lastReferenceRMS = 0
        stateLock.unlock()
    }

    private func rebindAndRestartLocked(_ expectedID: AudioDeviceID) {
        playerNode.stop()
        engine.stop()
        isRunning = false
        try? setOutputDeviceLocked(expectedID)
        try? startEngineLocked()
    }

    private func startEngineLocked() throws {
        do {
            engine.prepare()
            try engine.start()
            playerNode.play()
            isRunning = true
        } catch {
            throw PlayerError.engineStartFailed(error.localizedDescription)
        }
    }

    private func currentOutputDeviceIDLocked() -> AudioDeviceID? {
        guard let audioUnit = engine.outputNode.audioUnit else { return nil }
        var current: AudioDeviceID = kAudioObjectUnknown
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        let status = AudioUnitGetProperty(
            audioUnit,
            kAudioOutputUnitProperty_CurrentDevice,
            kAudioUnitScope_Global,
            0,
            &current,
            &size
        )
        return (status == noErr && current != kAudioObjectUnknown) ? current : nil
    }

    private func setOutputDeviceLocked(_ deviceID: AudioDeviceID) throws {
        guard let audioUnit = engine.outputNode.audioUnit else {
            throw PlayerError.failedToSetDevice(-1)
        }
        var mutableID = deviceID
        let status = AudioUnitSetProperty(
            audioUnit,
            kAudioOutputUnitProperty_CurrentDevice,
            kAudioUnitScope_Global,
            0,
            &mutableID,
            UInt32(MemoryLayout<AudioDeviceID>.size)
        )
        guard status == noErr else {
            throw PlayerError.failedToSetDevice(status)
        }
    }

    /// Google Cloud TTS LINEAR16 returns a 44-byte RIFF/WAVE header before raw PCM16 samples.
    private static func stripWavHeaderIfPresent(_ data: Data) -> Data {
        guard data.count > 44 else { return data }
        let riff = data.prefix(4)
        let wave = data.subdata(in: 8..<12)
        if riff == Data("RIFF".utf8) && wave == Data("WAVE".utf8) {
            return data.subdata(in: 44..<data.count)
        }
        return data
    }
}

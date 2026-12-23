import AVFoundation
import AudioToolbox
import CoreAudio
import Foundation

/// Captures system-wide macOS audio using CoreAudio Process Taps (macOS 14.2+).
/// Excludes Tonal AI's own AudioObject process ID (zero digital echo) AND sets
/// `muteBehavior = .mutedWhenTapped` so the original voice is muted at the OS mixer
/// while you hear only Tonal AI's translated voice.
@available(macOS 14.2, *)
final class CoreAudioProcessTap {
    enum TapError: LocalizedError {
        case failedToResolveProcessObject(OSStatus)
        case failedToCreateTap(OSStatus)
        case failedToCreateAggregateDevice(OSStatus)
        case failedToCreateIOProc(OSStatus)
        case failedToStartDevice(OSStatus)

        var errorDescription: String? {
            switch self {
            case .failedToResolveProcessObject(let status):
                return "Could not resolve Tonal AI audio process object (status \(status))."
            case .failedToCreateTap(let status):
                return "Could not create system audio mute tap (status \(status)). Ensure Screen & System Audio Recording permission is granted."
            case .failedToCreateAggregateDevice(let status):
                return "Could not create aggregate capture device (status \(status))."
            case .failedToCreateIOProc(let status):
                return "Could not attach CoreAudio IO callback (status \(status))."
            case .failedToStartDevice(let status):
                return "Could not start CoreAudio mute tap device (status \(status))."
            }
        }
    }

    private var tapID: AudioObjectID = kAudioObjectUnknown
    private var aggregateDeviceID: AudioObjectID = kAudioObjectUnknown
    private var ioProcID: AudioDeviceIOProcID?
    private let callbackQueue = DispatchQueue(label: "ai.tonal.process-tap", qos: .userInteractive)

    private let targetFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16_000,
        channels: 1,
        interleaved: true
    )!
    private var converter: AVAudioConverter?
    private var sourceFormat: AVAudioFormat?
    private var onPCMChunk: ((Data) -> Void)?
    private var onLevel: ((Float) -> Void)?
    private var lastLevelReport: CFAbsoluteTime = 0

    func start(
        targetProcessObjectIDs: [AudioObjectID] = [],
        onPCMChunk: @escaping (Data) -> Void,
        onLevel: ((Float) -> Void)? = nil
    ) throws {
        stop()
        self.onPCMChunk = onPCMChunk
        self.onLevel = onLevel

        // 1. Resolve Tonal AI's own CoreAudio Process AudioObjectID so we never capture our own TTS.
        let myProcessObject = try currentProcessAudioObjectID()
        let filteredTargets = targetProcessObjectIDs.filter { $0 != myProcessObject }

        // 2. Prefer a surgical per-app tap so YouTube/Spotify/other apps play completely untouched.
        let tapDescription: CATapDescription
        if !filteredTargets.isEmpty {
            tapDescription = CATapDescription(stereoMixdownOfProcesses: filteredTargets)
            tapDescription.name = "Tonal AI Call Tap"
        } else {
            tapDescription = CATapDescription(stereoGlobalTapButExcludeProcesses: [myProcessObject])
            tapDescription.name = "Tonal AI Mute Tap"
        }
        tapDescription.uuid = UUID()
        tapDescription.muteBehavior = .mutedWhenTapped
        tapDescription.isPrivate = true

        var createdTapID: AudioObjectID = kAudioObjectUnknown
        let tapStatus = AudioHardwareCreateProcessTap(tapDescription, &createdTapID)
        guard tapStatus == noErr, createdTapID != kAudioObjectUnknown else {
            throw TapError.failedToCreateTap(tapStatus)
        }
        self.tapID = createdTapID

        // 3. Query the tap's native stream format (usually 48kHz Float32 interleaved stereo).
        let asbd = try streamFormat(for: createdTapID)
        var mutableASBD = asbd
        guard let srcFmt = AVAudioFormat(streamDescription: &mutableASBD) else {
            stop()
            throw TapError.failedToCreateTap(-1)
        }
        self.sourceFormat = srcFmt
        self.converter = AVAudioConverter(from: srcFmt, to: targetFormat)

        // 4. Create a private aggregate device that reads from the tap.
        let tapUID = tapDescription.uuid.uuidString
        let aggUID = "ai.tonal.tap.\(UUID().uuidString)"
        let aggDescription: [String: Any] = [
            kAudioAggregateDeviceNameKey: "Tonal AI Capture",
            kAudioAggregateDeviceUIDKey: aggUID,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceTapListKey: [
                [
                    kAudioSubTapUIDKey: tapUID,
                    kAudioSubTapDriftCompensationKey: true,
                ]
            ],
            kAudioAggregateDeviceTapAutoStartKey: true,
        ]

        var createdAggID: AudioObjectID = kAudioObjectUnknown
        let aggStatus = AudioHardwareCreateAggregateDevice(aggDescription as CFDictionary, &createdAggID)
        guard aggStatus == noErr, createdAggID != kAudioObjectUnknown else {
            stop()
            throw TapError.failedToCreateAggregateDevice(aggStatus)
        }
        self.aggregateDeviceID = createdAggID

        // 5. Attach IOProc block to receive clean digital PCM buffers.
        var createdIOProc: AudioDeviceIOProcID?
        let ioStatus = AudioDeviceCreateIOProcIDWithBlock(&createdIOProc, createdAggID, callbackQueue) { [weak self] _, inInputData, _, _, _ in
            self?.handleAudioBufferList(inInputData)
        }
        guard ioStatus == noErr, let proc = createdIOProc else {
            stop()
            throw TapError.failedToCreateIOProc(ioStatus)
        }
        self.ioProcID = proc

        // 6. Start the aggregate device.
        let startStatus = AudioDeviceStart(createdAggID, proc)
        guard startStatus == noErr else {
            stop()
            throw TapError.failedToStartDevice(startStatus)
        }
    }

    func stop() {
        if aggregateDeviceID != kAudioObjectUnknown {
            if let proc = ioProcID {
                AudioDeviceStop(aggregateDeviceID, proc)
                AudioDeviceDestroyIOProcID(aggregateDeviceID, proc)
                ioProcID = nil
            }
            AudioHardwareDestroyAggregateDevice(aggregateDeviceID)
            aggregateDeviceID = kAudioObjectUnknown
        }
        if tapID != kAudioObjectUnknown {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = kAudioObjectUnknown
        }
        converter = nil
        sourceFormat = nil
        onPCMChunk = nil
        onLevel = nil
    }

    deinit {
        stop()
    }

    private func handleAudioBufferList(_ inputPointer: UnsafePointer<AudioBufferList>) {
        guard let srcFmt = sourceFormat,
              let converter = converter,
              let callback = onPCMChunk else {
            return
        }

        let buffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: inputPointer))
        guard let first = buffers.first, first.mData != nil, first.mDataByteSize > 0 else {
            return
        }

        let bytesPerFrame = max(1, Int(srcFmt.streamDescription.pointee.mBytesPerFrame))
        let frameCount = AVAudioFrameCount(Int(first.mDataByteSize) / bytesPerFrame)
        guard frameCount > 0,
              let inputBuffer = AVAudioPCMBuffer(pcmFormat: srcFmt, frameCapacity: frameCount) else {
            return
        }
        inputBuffer.frameLength = frameCount

        let destList = UnsafeMutableAudioBufferListPointer(inputBuffer.mutableAudioBufferList)
        for i in 0..<min(buffers.count, destList.count) {
            guard let src = buffers[i].mData, let dst = destList[i].mData else { continue }
            let byteCount = min(Int(buffers[i].mDataByteSize), Int(destList[i].mDataByteSize))
            memcpy(dst, src, byteCount)
            destList[i].mDataByteSize = UInt32(byteCount)
        }

        let ratio = targetFormat.sampleRate / srcFmt.sampleRate
        let outputCapacity = AVAudioFrameCount(Double(frameCount) * ratio) + 32
        guard let outputBuffer = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outputCapacity) else {
            return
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
            return
        }

        let sampleCount = Int(outputBuffer.frameLength)
        let data = Data(bytes: channelData[0], count: sampleCount * 2)
        if !data.isEmpty {
            callback(data)
            if let onLevel {
                let now = CFAbsoluteTimeGetCurrent()
                if now - lastLevelReport >= 0.15 {
                    lastLevelReport = now
                    var sumSq: Float = 0
                    let ptr = channelData[0]
                    for i in 0..<sampleCount {
                        let s = Float(ptr[i]) / 32768.0
                        sumSq += s * s
                    }
                    let rms = sqrtf(sumSq / Float(max(1, sampleCount)))
                    onLevel(rms)
                }
            }
        }
    }

    private func currentProcessAudioObjectID() throws -> AudioObjectID {
        var pid = getpid()
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyTranslatePIDToProcessObject,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var processObject: AudioObjectID = kAudioObjectUnknown
        var size = UInt32(MemoryLayout<AudioObjectID>.size)
        let status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject),
            &address,
            UInt32(MemoryLayout<pid_t>.size),
            &pid,
            &size,
            &processObject
        )
        guard status == noErr, processObject != kAudioObjectUnknown else {
            throw TapError.failedToResolveProcessObject(status)
        }
        return processObject
    }

    private func streamFormat(for tapID: AudioObjectID) throws -> AudioStreamBasicDescription {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyFormat,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var asbd = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        let status = AudioObjectGetPropertyData(tapID, &address, 0, nil, &size, &asbd)
        guard status == noErr else {
            throw TapError.failedToCreateTap(status)
        }
        return asbd
    }
}

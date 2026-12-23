import CoreAudio
import Foundation
import SwiftUI

@MainActor
final class AppController: ObservableObject {
    @Published var isSignedIn: Bool = false
    @Published var userEmail: String = ""
    @Published var isCallActive: Bool = false
    @Published var isMicMuted: Bool = false
    @Published var incomingStatus: ConnectionStatus = .disconnected
    @Published var outgoingStatus: ConnectionStatus = .disconnected
    @Published var errorMessage: String?

    @Published var sourceLang: LanguageOption = .en
    @Published var targetLang: LanguageOption = .hi
    @Published var voiceGender: VoiceGenderOption = .male
    @Published var twoWayEnabled: Bool = false
    @Published var autoSwitchSystemMic: Bool = true
    @Published var muteOriginalAudio: Bool = true
    @Published var guardrails: GuardrailConfig = GuardrailConfig()

    @Published var outputDevices: [AudioOutputDevice] = []
    @Published var virtualOutputUID: String = ""
    @Published var apiBaseURL: String = "http://localhost:8000"
    @Published var wsBaseURL: String = "ws://localhost:8000"

    @Published var transcripts: [TranscriptEntry] = []
    @Published var activeHold: HoldPrompt?
    @Published var glossaryTerms: [GlossaryEntry] = []
    @Published var usingHeadphones: Bool = false
    @Published var incomingAudioLevel: Float = 0
    @Published var sawNonSilentIncomingAudio: Bool = false
    @Published var outgoingAudioLevel: Float = 0
    @Published var sawNonSilentOutgoingAudio: Bool = false

    private let auth = AuthService()
    private let systemCapture = SystemAudioCapture()
    private var processTapBox: AnyObject?
    private let micCapture = MicAudioCapture()
    private var previousDefaultInputID: AudioDeviceID?
    private let incomingPlayer = PCMPlayer()
    private let outgoingPlayer = PCMPlayer()
    private let incomingSocket = TonalWebSocket()
    private let outgoingSocket = TonalWebSocket()

    init() {
        sourceLang = auth.sourceLang
        targetLang = auth.targetLang
        voiceGender = auth.voiceGender
        twoWayEnabled = auth.twoWayEnabled
        autoSwitchSystemMic = auth.autoSwitchSystemMic
        muteOriginalAudio = auth.muteOriginalAudio
        guardrails = auth.guardrails
        apiBaseURL = auth.apiBaseURL
        wsBaseURL = auth.wsBaseURL
        virtualOutputUID = auth.virtualOutputUID
        userEmail = auth.userEmail ?? ""
        isSignedIn = auth.isSignedIn
        refreshAudioDevices()
        if isSignedIn {
            Task { await loadGlossary() }
        }
    }

    var overallStatus: ConnectionStatus {
        if incomingStatus == .error || (twoWayEnabled && outgoingStatus == .error) {
            return .error
        }
        if incomingStatus == .connected {
            return .connected
        }
        if incomingStatus == .connecting || outgoingStatus == .connecting {
            return .connecting
        }
        return .disconnected
    }

    var hasVirtualCableSelected: Bool {
        outputDevices.first(where: { $0.uid == virtualOutputUID })?.isVirtualCable == true
    }

    var selectedVirtualDeviceName: String {
        outputDevices.first(where: { $0.uid == virtualOutputUID })?.name ?? "None selected"
    }

    func refreshAudioDevices() {
        outputDevices = AudioDeviceManager.outputDevices()
        usingHeadphones = AudioDeviceManager.isHeadphonesActive()
        if virtualOutputUID.isEmpty || !outputDevices.contains(where: { $0.uid == virtualOutputUID }) {
            if let blackHole = outputDevices.first(where: { $0.isVirtualCable }) {
                virtualOutputUID = blackHole.uid
                auth.virtualOutputUID = blackHole.uid
            } else {
                virtualOutputUID = ""
            }
        }
    }

    func persistPreferences() {
        auth.sourceLang = sourceLang
        auth.targetLang = targetLang
        auth.voiceGender = voiceGender
        auth.twoWayEnabled = twoWayEnabled
        auth.autoSwitchSystemMic = autoSwitchSystemMic
        auth.muteOriginalAudio = muteOriginalAudio
        auth.guardrails = guardrails
        auth.virtualOutputUID = virtualOutputUID
        auth.apiBaseURL = apiBaseURL
        auth.wsBaseURL = wsBaseURL
    }

    func signIn(email: String, password: String) async {
        errorMessage = nil
        persistPreferences()
        do {
            _ = try await auth.login(email: email, password: password)
            userEmail = auth.userEmail ?? email
            isSignedIn = true
            await loadGlossary()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func signOut() {
        stopCall()
        auth.signOut()
        isSignedIn = false
        userEmail = ""
        errorMessage = nil
    }

    func startCall() async {
        guard !isCallActive else { return }
        errorMessage = nil
        transcripts.removeAll()
        activeHold = nil
        incomingAudioLevel = 0
        sawNonSilentIncomingAudio = false
        outgoingAudioLevel = 0
        sawNonSilentOutgoingAudio = false
        persistPreferences()
        refreshAudioDevices()

        let token: String
        do {
            token = try await auth.validAccessToken()
        } catch {
            errorMessage = error.localizedDescription
            isSignedIn = false
            return
        }

        // Configure incoming playback on the macOS default output device.
        do {
            try incomingPlayer.configure(outputDeviceUID: nil)
        } catch {
            errorMessage = error.localizedDescription
            return
        }

        // For two-way mic injection, require an explicit output device (never silently fall back to speakers).
        if twoWayEnabled {
            if virtualOutputUID.isEmpty {
                errorMessage = "Two-way mic needs a virtual cable output (e.g. BlackHole 2ch). Install BlackHole or turn off Two-way mic."
                return
            }
            do {
                try outgoingPlayer.configure(outputDeviceUID: virtualOutputUID)
            } catch {
                errorMessage = error.localizedDescription
                return
            }
        }

        isCallActive = true
        wireSocketCallbacks(socket: incomingSocket, direction: .incoming, player: incomingPlayer)

        incomingSocket.connect(config: .init(
            wsBaseURL: wsBaseURL,
            callID: UUID().uuidString.lowercased(),
            token: token,
            sourceLang: sourceLang,
            targetLang: targetLang,
            voiceGender: voiceGender,
            direction: .incoming,
            guardrails: guardrails
        ))

        var usingMuteTap = false
        if muteOriginalAudio, #available(macOS 14.2, *) {
            do {
                let tap = CoreAudioProcessTap()
                try tap.start(
                    onPCMChunk: { [weak self] data in
                        guard let self else { return }
                        let rms = EchoFilter.rms(ofPCM16: data)
                        let suppress = EchoFilter.shouldSuppressEcho(
                            capturedRMS: rms,
                            referenceTTSRMS: self.incomingPlayer.currentReferenceRMS,
                            isSpeakingWindow: self.incomingPlayer.isSpeaking,
                            usingHeadphones: self.usingHeadphones
                        )
                        if suppress { return }
                        self.incomingSocket.sendPCM(data)
                    },
                    onLevel: { [weak self] rms in
                        Task { @MainActor in
                            guard let self else { return }
                            let suppress = EchoFilter.shouldSuppressEcho(
                                capturedRMS: rms,
                                referenceTTSRMS: self.incomingPlayer.currentReferenceRMS,
                                isSpeakingWindow: self.incomingPlayer.isSpeaking,
                                usingHeadphones: self.usingHeadphones
                            )
                            self.incomingAudioLevel = suppress ? 0 : rms
                            if !suppress && rms > 0.002 {
                                self.sawNonSilentIncomingAudio = true
                            }
                        }
                    }
                )
                processTapBox = tap
                usingMuteTap = true
            } catch {
                // Fall back to ScreenCaptureKit if CoreAudio tap isn't permitted yet.
                errorMessage = "Original-audio mute unavailable (\(error.localizedDescription)). Falling back to ScreenCaptureKit."
            }
        }

        if !usingMuteTap {
            do {
                try await systemCapture.start(
                    onPCMChunk: { [weak self] data in
                        guard let self else { return }
                        if self.incomingPlayer.isSpeaking { return }
                        self.incomingSocket.sendPCM(data)
                    },
                    onError: { [weak self] err in
                        Task { @MainActor in
                            self?.errorMessage = err.localizedDescription
                        }
                    }
                )
            } catch {
                stopCall()
                errorMessage = error.localizedDescription
                return
            }
        }

        if twoWayEnabled {
            // Capture the real physical mic BEFORE switching macOS default input to BlackHole.
            let currentDefault = AudioDeviceManager.defaultInputDeviceID()
            let physicalMic = AudioDeviceManager.physicalInputDevice(preferredID: currentDefault)
            let virtualInputID = AudioDeviceManager.inputDevices().first(where: { $0.uid == virtualOutputUID })?.deviceID

            if autoSwitchSystemMic, let virtualInputID, let physicalMic {
                if previousDefaultInputID == nil {
                    previousDefaultInputID = physicalMic.deviceID
                }
                AudioDeviceManager.setDefaultInputDevice(virtualInputID)
            }

            wireSocketCallbacks(socket: outgoingSocket, direction: .outgoing, player: outgoingPlayer)
            // Outgoing mic translates YOUR language (targetLang) into THEIR language (sourceLang).
            outgoingSocket.connect(config: .init(
                wsBaseURL: wsBaseURL,
                callID: UUID().uuidString.lowercased(),
                token: token,
                sourceLang: targetLang,
                targetLang: sourceLang,
                voiceGender: voiceGender,
                direction: .outgoing,
                guardrails: guardrails
            ))

            do {
                try await micCapture.start(
                    inputDeviceID: physicalMic?.deviceID,
                    onPCMChunk: { [weak self] data in
                        guard let self else { return }
                        if self.isMicMuted { return }
                        let rms = EchoFilter.rms(ofPCM16: data)
                        let refRMS = max(self.incomingPlayer.currentReferenceRMS, self.outgoingPlayer.currentReferenceRMS)
                        let speaking = self.incomingPlayer.isSpeaking || self.outgoingPlayer.isSpeaking
                        if EchoFilter.shouldSuppressEcho(
                            capturedRMS: rms,
                            referenceTTSRMS: refRMS,
                            isSpeakingWindow: speaking,
                            usingHeadphones: self.usingHeadphones
                        ) {
                            return
                        }
                        self.outgoingSocket.sendPCM(data)
                    },
                    onLevel: { [weak self] rms in
                        Task { @MainActor in
                            guard let self else { return }
                            let refRMS = max(self.incomingPlayer.currentReferenceRMS, self.outgoingPlayer.currentReferenceRMS)
                            let speaking = self.incomingPlayer.isSpeaking || self.outgoingPlayer.isSpeaking
                            let gated = self.isMicMuted || EchoFilter.shouldSuppressEcho(
                                capturedRMS: rms,
                                referenceTTSRMS: refRMS,
                                isSpeakingWindow: speaking,
                                usingHeadphones: self.usingHeadphones
                            )
                            self.outgoingAudioLevel = gated ? 0 : rms
                            if !gated && rms > 0.002 {
                                self.sawNonSilentOutgoingAudio = true
                            }
                        }
                    }
                )
            } catch {
                outgoingSocket.disconnect()
                outgoingStatus = .error
                errorMessage = error.localizedDescription
            }
        }
    }

    func restoreSystemMicIfNeeded() {
        guard let previousID = previousDefaultInputID else { return }
        AudioDeviceManager.setDefaultInputDevice(previousID)
        previousDefaultInputID = nil
    }

    func stopCall() {
        isCallActive = false
        isMicMuted = false
        incomingSocket.disconnect()
        outgoingSocket.disconnect()
        micCapture.stop()
        restoreSystemMicIfNeeded()
        if #available(macOS 14.2, *), let tap = processTapBox as? CoreAudioProcessTap {
            tap.stop()
        }
        processTapBox = nil
        incomingPlayer.stop()
        outgoingPlayer.stop()
        incomingStatus = .disconnected
        outgoingStatus = .disconnected
        activeHold = nil
        incomingAudioLevel = 0
        sawNonSilentIncomingAudio = false
        outgoingAudioLevel = 0
        sawNonSilentOutgoingAudio = false
        Task {
            await systemCapture.stop()
        }
    }

    /// Stops capturing new audio immediately but lets in-flight translations finish playing
    /// before tearing down sockets and audio output.
    func endCallGracefully() {
        guard isCallActive else { return }
        isCallActive = false
        isMicMuted = false
        micCapture.stop()
        if #available(macOS 14.2, *), let tap = processTapBox as? CoreAudioProcessTap {
            tap.stop()
        }
        processTapBox = nil
        incomingAudioLevel = 0
        outgoingAudioLevel = 0
        Task {
            await systemCapture.stop()
            try? await Task.sleep(nanoseconds: 2_500_000_000)
            await MainActor.run {
                if !self.isCallActive {
                    self.incomingSocket.disconnect()
                    self.outgoingSocket.disconnect()
                    self.incomingPlayer.stop()
                    self.outgoingPlayer.stop()
                    self.restoreSystemMicIfNeeded()
                    self.incomingStatus = .disconnected
                    self.outgoingStatus = .disconnected
                    self.activeHold = nil
                    self.sawNonSilentIncomingAudio = false
                    self.sawNonSilentOutgoingAudio = false
                }
            }
        }
    }

    func decideHold(approved: Bool) {
        guard let hold = activeHold else { return }
        let socket = hold.direction == .incoming ? incomingSocket : outgoingSocket
        socket.sendGuardrailApproval(holdID: hold.holdID, approved: approved)
        activeHold = nil
    }

    private func wireSocketCallbacks(socket: TonalWebSocket, direction: StreamDirection, player: PCMPlayer) {
        socket.onStatusChange = { [weak self] status in
            Task { @MainActor in
                guard let self else { return }
                if direction == .incoming {
                    self.incomingStatus = status
                } else {
                    self.outgoingStatus = status
                }
            }
        }

        socket.onAuthFailure = { [weak self] message in
            Task { @MainActor in
                self?.stopCall()
                self?.auth.signOut()
                self?.isSignedIn = false
                self?.errorMessage = message
            }
        }

        socket.onError = { [weak self] message in
            Task { @MainActor in
                self?.errorMessage = message
            }
        }

        socket.onMessage = { [weak self] msg in
            Task { @MainActor in
                self?.handleServerMessage(msg, direction: direction, player: player)
            }
        }

        socket.onBinaryAudio = { _, pcmData in
            player.enqueue(pcmOrWavData: pcmData)
        }
    }

    func loadGlossary() async {
        guard let token = try? await auth.validAccessToken(),
              let url = URL(string: "\(apiBaseURL)/api/users/glossary") else {
            return
        }
        var request = URLRequest(url: url)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let http = response as? HTTPURLResponse,
              http.statusCode < 400,
              let entries = try? JSONDecoder().decode([GlossaryEntry].self, from: data) else {
            return
        }
        glossaryTerms = entries
    }

    func addGlossaryTerm(source: String, target: String, pronunciationHint: String) async {
        let s = source.trimmingCharacters(in: .whitespacesAndNewlines)
        let t = target.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty, !t.isEmpty,
              let token = try? await auth.validAccessToken(),
              let url = URL(string: "\(apiBaseURL)/api/users/glossary") else {
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONEncoder().encode([
            "source_term": s,
            "target_term": t,
            "pronunciation_hint": pronunciationHint.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
        if let (_, response) = try? await URLSession.shared.data(for: request),
           let http = response as? HTTPURLResponse,
           http.statusCode < 400 {
            await loadGlossary()
        }
    }

    func deleteGlossaryTerm(id: Int) async {
        guard let token = try? await auth.validAccessToken(),
              let url = URL(string: "\(apiBaseURL)/api/users/glossary/\(id)") else {
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = "DELETE"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let (_, response) = try? await URLSession.shared.data(for: request),
           let http = response as? HTTPURLResponse,
           http.statusCode < 400 {
            glossaryTerms.removeAll { $0.id == id }
        }
    }

    private func handleServerMessage(_ msg: ServerMessage, direction: StreamDirection, player: PCMPlayer) {
        switch msg.type {
        case "transcription":
            guard let original = msg.text, !original.trimmingCharacters(in: .whitespaces).isEmpty else {
                return
            }
            let isFinal = msg.is_final ?? false
            let entry = TranscriptEntry(
                direction: direction,
                original: original,
                translated: msg.translatedText,
                isFinal: isFinal
            )
            if let lastIdx = transcripts.lastIndex(where: { $0.direction == direction && !$0.isFinal }) {
                transcripts[lastIdx] = entry
            } else {
                transcripts.append(entry)
                if transcripts.count > 12 {
                    transcripts.removeFirst(transcripts.count - 12)
                }
            }

        case "guardrail_hold":
            let text = msg.translatedText ?? msg.originalText ?? ""
            activeHold = HoldPrompt(
                id: "\(direction.rawValue)-\(msg.holdId ?? 0)-\(UUID().uuidString)",
                direction: direction,
                holdID: msg.holdId,
                reason: msg.holdReason ?? "Sensitive data hold",
                text: text
            )

        case "tts":
            if let base64 = msg.audio, let audioData = Data(base64Encoded: base64) {
                player.enqueue(pcmOrWavData: audioData)
            }

        default:
            break
        }
    }
}

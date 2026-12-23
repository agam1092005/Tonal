import CoreAudio
import Foundation
import SwiftUI

@MainActor
final class AppController: ObservableObject {
    @Published var isSignedIn: Bool = false
    @Published var userEmail: String = ""
    @Published var isArmed: Bool = true
    @Published var isCallActive: Bool = false
    @Published var activeCallAppName: String?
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
    private let callWatcher = CallWatcher()
    private let systemCapture = SystemAudioCapture()
    private var processTapBox: AnyObject?
    private let micCapture = MicAudioCapture()
    private var previousDefaultInputID: AudioDeviceID?
    private var activeCallProcess: ActiveCallProcess?
    private let incomingPlayer = PCMPlayer()
    private let outgoingPlayer = PCMPlayer()
    private let incomingSocket = TonalWebSocket()
    private let outgoingSocket = TonalWebSocket()
    private var pendingDrainTask: Task<Void, Never>?
    private var settingsRestartTask: Task<Void, Never>?

    init() {
        sourceLang = auth.sourceLang
        targetLang = auth.targetLang
        voiceGender = auth.voiceGender
        twoWayEnabled = auth.twoWayEnabled
        isArmed = auth.isArmed
        autoSwitchSystemMic = auth.autoSwitchSystemMic
        muteOriginalAudio = auth.muteOriginalAudio
        guardrails = auth.guardrails
        apiBaseURL = auth.apiBaseURL
        wsBaseURL = auth.wsBaseURL
        virtualOutputUID = auth.virtualOutputUID
        userEmail = auth.userEmail ?? ""
        isSignedIn = auth.isSignedIn
        refreshAudioDevices()

        callWatcher.onCallStateChange = { [weak self] detected in
            Task { @MainActor in
                self?.handleDetectedCallChange(detected)
            }
        }

        if isSignedIn {
            Task { await loadGlossary() }
            if isArmed {
                callWatcher.start()
            }
        }
    }

    var statusPillText: String {
        if !isSignedIn { return "Signed out" }
        if !isArmed { return "Paused" }
        if let app = activeCallAppName, isCallActive {
            return "Live · \(app)"
        }
        if incomingStatus == .error || (twoWayEnabled && outgoingStatus == .error) {
            return "Error"
        }
        return "Standby"
    }

    var overallStatus: ConnectionStatus {
        if !isSignedIn || !isArmed { return .disconnected }
        if incomingStatus == .error || (twoWayEnabled && outgoingStatus == .error) {
            return .error
        }
        if isCallActive && incomingStatus == .connected {
            return .connected
        }
        if isCallActive && (incomingStatus == .connecting || outgoingStatus == .connecting) {
            return .connecting
        }
        return .disconnected
    }

    var hasVirtualCableSelected: Bool {
        outputDevices.first(where: { $0.uid == virtualOutputUID })?.isVirtualCable == true
    }

    var activeOutputSpeakerName: String {
        if let outID = AudioDeviceManager.defaultOutputDeviceID(),
           let match = outputDevices.first(where: { $0.deviceID == outID }) {
            return match.name
        }
        return "Speakers"
    }

    var selectedVirtualDeviceName: String {
        outputDevices.first(where: { $0.uid == virtualOutputUID })?.name ?? "virtual mic"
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
        auth.isArmed = isArmed
        auth.autoSwitchSystemMic = autoSwitchSystemMic
        auth.muteOriginalAudio = muteOriginalAudio
        auth.guardrails = guardrails
        auth.virtualOutputUID = virtualOutputUID
        auth.apiBaseURL = apiBaseURL
        auth.wsBaseURL = wsBaseURL
    }

    func toggleArmed() {
        isArmed.toggle()
        persistPreferences()
        if isArmed && isSignedIn {
            errorMessage = nil
            callWatcher.start()
        } else {
            callWatcher.stop()
            stopCall()
        }
    }

    /// Seamlessly restarts the active call pipeline when the user toggles languages, voice, or routing.
    func preferencesDidChange() {
        persistPreferences()
        guard isCallActive, let active = activeCallProcess else { return }
        settingsRestartTask?.cancel()
        settingsRestartTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 250_000_000)
            guard !Task.isCancelled, let self, self.isArmed else { return }
            self.stopCall()
            await self.startCall(for: active)
        }
    }

    func signIn(email: String, password: String) async {
        errorMessage = nil
        persistPreferences()
        do {
            _ = try await auth.login(email: email, password: password)
            userEmail = auth.userEmail ?? email
            isSignedIn = true
            await loadGlossary()
            if isArmed {
                callWatcher.start()
            }
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func signOut() {
        callWatcher.stop()
        stopCall()
        auth.signOut()
        isSignedIn = false
        userEmail = ""
        errorMessage = nil
    }

    private func handleDetectedCallChange(_ detected: ActiveCallProcess?) {
        guard isSignedIn && isArmed else { return }
        if let active = detected {
            // Cancel any pending hang-up drain if the user rejoined/toggled mic quickly.
            pendingDrainTask?.cancel()
            pendingDrainTask = nil
            if isCallActive {
                if activeCallProcess?.processObjectIDs == active.processObjectIDs {
                    return
                }
                // Update tap target set cleanly if a second call process joined.
                stopCall()
            }
            activeCallProcess = active
            activeCallAppName = active.appName
            Task { await startCall(for: active) }
        } else if isCallActive {
            endCallGracefully()
        }
    }

    func startCall(for callProcess: ActiveCallProcess) async {
        guard !isCallActive, isSignedIn, isArmed else { return }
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
            callWatcher.stop()
            return
        }

        // Resolve the real physical mic BEFORE any OS default-input switching.
        let currentDefault = AudioDeviceManager.defaultInputDeviceID()
        let physicalMic = AudioDeviceManager.physicalInputDevice(preferredID: currentDefault)
        let virtualInputID = AudioDeviceManager.inputDevices().first(where: { $0.uid == virtualOutputUID })?.deviceID

        // CRITICAL: Switch OS default input BEFORE configuring AVAudioEngine players,
        // otherwise macOS fires a route reset that snaps outgoingPlayer back to speakers!
        if twoWayEnabled && autoSwitchSystemMic, let virtualInputID, let physicalMic {
            if previousDefaultInputID == nil {
                previousDefaultInputID = physicalMic.deviceID
            }
            AudioDeviceManager.setDefaultInputDevice(virtualInputID)
            try? await Task.sleep(nanoseconds: 120_000_000)
        }

        // Configure incoming playback on default speakers/headphones.
        do {
            try incomingPlayer.configure(outputDeviceUID: nil)
        } catch {
            restoreSystemMicIfNeeded()
            errorMessage = error.localizedDescription
            return
        }

        // Configure outgoing playback strictly on the selected virtual mic cable.
        if twoWayEnabled {
            if virtualOutputUID.isEmpty {
                restoreSystemMicIfNeeded()
                errorMessage = "Two-way mic needs a virtual cable output (e.g. BlackHole 2ch)."
                return
            }
            do {
                try outgoingPlayer.configure(outputDeviceUID: virtualOutputUID)
            } catch {
                restoreSystemMicIfNeeded()
                errorMessage = error.localizedDescription
                return
            }
        }

        isCallActive = true
        activeCallAppName = callProcess.appName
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
                    targetProcessObjectIDs: callProcess.processObjectIDs,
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
                errorMessage = "Original-audio mute unavailable (\(error.localizedDescription)). Using fallback capture."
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
                    inputDeviceUID: physicalMic?.uid,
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

    func shutdown() {
        callWatcher.stop()
        pendingDrainTask?.cancel()
        settingsRestartTask?.cancel()
        stopCall()
        restoreSystemMicIfNeeded()
    }

    func stopCall() {
        pendingDrainTask?.cancel()
        pendingDrainTask = nil
        isCallActive = false
        activeCallAppName = nil
        activeCallProcess = nil
        isMicMuted = false
        incomingSocket.disconnect()
        outgoingSocket.disconnect()
        micCapture.stop()
        if #available(macOS 14.2, *), let tap = processTapBox as? CoreAudioProcessTap {
            tap.stop()
        }
        processTapBox = nil
        incomingPlayer.stop()
        outgoingPlayer.stop()
        restoreSystemMicIfNeeded()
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

    /// Stops capturing new audio immediately when a call ends, giving in-flight translations
    /// 2.5s to finish delivering before tearing down sockets and restoring the physical mic.
    private func endCallGracefully() {
        guard isCallActive else { return }
        isCallActive = false
        activeCallAppName = nil
        activeCallProcess = nil
        isMicMuted = false
        micCapture.stop()
        if #available(macOS 14.2, *), let tap = processTapBox as? CoreAudioProcessTap {
            tap.stop()
        }
        processTapBox = nil
        incomingAudioLevel = 0
        outgoingAudioLevel = 0
        pendingDrainTask?.cancel()
        pendingDrainTask = Task {
            await systemCapture.stop()
            try? await Task.sleep(nanoseconds: 2_500_000_000)
            guard !Task.isCancelled else { return }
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
                self?.callWatcher.stop()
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

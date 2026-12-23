import Foundation

/// Direct binary WebSocket client for `/ws/call/<uuid>/`.
/// Sends raw 16kHz mono PCM16 frames with zero base64 overhead and handles JSON control messages.
final class TonalWebSocket {
    struct Config {
        let wsBaseURL: String
        let callID: String
        let token: String
        let sourceLang: LanguageOption
        let targetLang: LanguageOption
        let voiceGender: VoiceGenderOption
        let direction: StreamDirection
        let guardrails: GuardrailConfig
    }

    var onMessage: ((ServerMessage) -> Void)?
    var onBinaryAudio: ((StreamDirection, Data) -> Void)?
    var onStatusChange: ((ConnectionStatus) -> Void)?
    var onAuthFailure: ((String) -> Void)?
    var onError: ((String) -> Void)?

    private var config: Config?
    private var session: URLSession?
    private var task: URLSessionWebSocketTask?
    private var receiveTask: Task<Void, Never>?
    private var isStopped = true
    private var reconnectAttempt = 0
    private let maxReconnectAttempts = 3

    func connect(config: Config) {
        self.config = config
        self.isStopped = false
        self.reconnectAttempt = 0
        openConnection()
    }

    func disconnect() {
        isStopped = true
        receiveTask?.cancel()
        receiveTask = nil
        if let task {
            let payload = ["type": "end_call"]
            if let data = try? JSONSerialization.data(withJSONObject: payload),
               let text = String(data: data, encoding: .utf8) {
                task.send(.string(text)) { _ in }
            }
            task.cancel(with: .normalClosure, reason: nil)
        }
        task = nil
        session?.invalidateAndCancel()
        session = nil
        onStatusChange?(.disconnected)
    }

    func sendPCM(_ data: Data) {
        guard !isStopped, let task, !data.isEmpty else { return }
        task.send(.data(data)) { _ in }
    }

    func sendGuardrailApproval(holdID: Int?, approved: Bool) {
        var payload: [String: Any] = [
            "type": "guardrail_approval",
            "approved": approved,
        ]
        if let holdID {
            payload["holdId"] = holdID
        }
        sendJSON(payload)
    }

    private func openConnection() {
        guard !isStopped, let config else { return }
        let base = config.wsBaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        guard let url = URL(string: "\(base)/ws/call/\(config.callID)/") else {
            onStatusChange?(.error)
            onError?("Invalid WebSocket URL: \(base)")
            return
        }

        onStatusChange?(.connecting)
        let urlSession = URLSession(configuration: .default)
        let wsTask = urlSession.webSocketTask(with: url)
        self.session = urlSession
        self.task = wsTask
        wsTask.resume()

        // Send JSON auth handshake immediately.
        let authPayload: [String: Any] = [
            "type": "auth",
            "token": config.token,
            "sourceLang": config.sourceLang.rawValue,
            "targetLang": config.targetLang.rawValue,
            "voiceGender": config.voiceGender.rawValue,
            "direction": config.direction.rawValue,
            "binaryTts": true,
            "guardrails": [
                "sensitiveData": config.guardrails.sensitiveData,
                "register": config.guardrails.register,
                "profanity": config.guardrails.profanity,
            ],
        ]
        sendJSON(authPayload)

        receiveTask?.cancel()
        receiveTask = Task { [weak self] in
            await self?.receiveLoop(task: wsTask)
        }
    }

    private func receiveLoop(task: URLSessionWebSocketTask) async {
        while !Task.isCancelled && !isStopped {
            do {
                let message = try await task.receive()
                switch message {
                case .string(let text):
                    handleTextMessage(text)
                case .data(let data):
                    if data.count > 1, (data[data.startIndex] == 0x01 || data[data.startIndex] == 0x02) {
                        let dir: StreamDirection = data[data.startIndex] == 0x02 ? .outgoing : .incoming
                        let pcm = data.subdata(in: 1..<data.count)
                        onBinaryAudio?(dir, pcm)
                    } else if let text = String(data: data, encoding: .utf8) {
                        handleTextMessage(text)
                    }
                @unknown default:
                    break
                }
            } catch {
                guard !isStopped else { return }
                let closeCode = task.closeCode.rawValue
                if closeCode == 4001 {
                    isStopped = true
                    onStatusChange?(.error)
                    onAuthFailure?("Session expired or invalid token.")
                    return
                }
                scheduleReconnect(reason: error.localizedDescription)
                return
            }
        }
    }

    private func handleTextMessage(_ text: String) {
        guard let data = text.data(using: .utf8),
              let msg = try? JSONDecoder().decode(ServerMessage.self, from: data) else {
            return
        }

        if msg.type == "ready" {
            reconnectAttempt = 0
            onStatusChange?(.connected)
        } else if msg.type == "error" && msg.code == "auth_failed" {
            isStopped = true
            onStatusChange?(.error)
            onAuthFailure?(msg.message ?? "Invalid JWT token.")
            return
        } else if msg.type == "error" {
            onError?(msg.message ?? "Pipeline error.")
        }

        onMessage?(msg)
    }

    private func scheduleReconnect(reason: String) {
        guard !isStopped, reconnectAttempt < maxReconnectAttempts else {
            onStatusChange?(.error)
            onError?("Disconnected: \(reason)")
            return
        }
        reconnectAttempt += 1
        onStatusChange?(.connecting)
        let delay = UInt64(reconnectAttempt) * 1_000_000_000
        Task { [weak self] in
            try? await Task.sleep(nanoseconds: delay)
            guard let self, !self.isStopped else { return }
            self.openConnection()
        }
    }

    private func sendJSON(_ payload: [String: Any]) {
        guard let task,
              let data = try? JSONSerialization.data(withJSONObject: payload),
              let text = String(data: data, encoding: .utf8) else {
            return
        }
        task.send(.string(text)) { _ in }
    }
}

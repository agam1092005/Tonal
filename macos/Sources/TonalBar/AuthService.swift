import Foundation

/// Manages JWT login, refresh, expiry validation, and UserDefaults persistence for the macOS app.
final class AuthService {
    enum AuthError: LocalizedError {
        case invalidURL
        case serverError(String)
        case invalidResponse
        case sessionExpired

        var errorDescription: String? {
            switch self {
            case .invalidURL:
                return "Invalid API base URL."
            case .serverError(let message):
                return message
            case .invalidResponse:
                return "Unexpected response from server."
            case .sessionExpired:
                return "Session expired. Please sign in again."
            }
        }
    }

    private struct LoginResponse: Decodable {
        let access: String?
        let refresh: String?
        let tokens: TokenPair?
        let user: UserInfo?
    }

    private struct TokenPair: Decodable {
        let access: String
        let refresh: String
    }

    private struct RefreshResponse: Decodable {
        let access: String
    }

    struct UserInfo: Decodable {
        let email: String?
        let username: String?
    }

    private enum Keys {
        static let apiBaseURL = "tonal.apiBaseURL"
        static let wsBaseURL = "tonal.wsBaseURL"
        static let accessToken = "tonal.accessToken"
        static let refreshToken = "tonal.refreshToken"
        static let userEmail = "tonal.userEmail"
        static let sourceLang = "tonal.sourceLang"
        static let targetLang = "tonal.targetLang"
        static let voiceGender = "tonal.voiceGender"
        static let twoWayEnabled = "tonal.twoWayEnabled"
        static let isArmed = "tonal.isArmed"
        static let autoSwitchSystemMic = "tonal.autoSwitchSystemMic"
        static let muteOriginalAudio = "tonal.muteOriginalAudio"
        static let virtualOutputUID = "tonal.virtualOutputUID"
        static let guardrails = "tonal.guardrails"
    }

    private let defaults = UserDefaults.standard

    var apiBaseURL: String {
        get { defaults.string(forKey: Keys.apiBaseURL) ?? "http://localhost:8000" }
        set { defaults.set(newValue.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")), forKey: Keys.apiBaseURL) }
    }

    var wsBaseURL: String {
        get { defaults.string(forKey: Keys.wsBaseURL) ?? "ws://localhost:8000" }
        set { defaults.set(newValue.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")), forKey: Keys.wsBaseURL) }
    }

    var accessToken: String? {
        get { defaults.string(forKey: Keys.accessToken) }
        set { defaults.set(newValue, forKey: Keys.accessToken) }
    }

    var refreshToken: String? {
        get { defaults.string(forKey: Keys.refreshToken) }
        set { defaults.set(newValue, forKey: Keys.refreshToken) }
    }

    var userEmail: String? {
        get { defaults.string(forKey: Keys.userEmail) }
        set { defaults.set(newValue, forKey: Keys.userEmail) }
    }

    var sourceLang: LanguageOption {
        get { LanguageOption(rawValue: defaults.string(forKey: Keys.sourceLang) ?? "") ?? .en }
        set { defaults.set(newValue.rawValue, forKey: Keys.sourceLang) }
    }

    var targetLang: LanguageOption {
        get { LanguageOption(rawValue: defaults.string(forKey: Keys.targetLang) ?? "") ?? .hi }
        set { defaults.set(newValue.rawValue, forKey: Keys.targetLang) }
    }

    var voiceGender: VoiceGenderOption {
        get { VoiceGenderOption(rawValue: defaults.string(forKey: Keys.voiceGender) ?? "") ?? .male }
        set { defaults.set(newValue.rawValue, forKey: Keys.voiceGender) }
    }

    var twoWayEnabled: Bool {
        get { defaults.bool(forKey: Keys.twoWayEnabled) }
        set { defaults.set(newValue, forKey: Keys.twoWayEnabled) }
    }

    var isArmed: Bool {
        get {
            if defaults.object(forKey: Keys.isArmed) == nil {
                return true
            }
            return defaults.bool(forKey: Keys.isArmed)
        }
        set { defaults.set(newValue, forKey: Keys.isArmed) }
    }

    var autoSwitchSystemMic: Bool {
        get {
            if defaults.object(forKey: Keys.autoSwitchSystemMic) == nil {
                return true
            }
            return defaults.bool(forKey: Keys.autoSwitchSystemMic)
        }
        set { defaults.set(newValue, forKey: Keys.autoSwitchSystemMic) }
    }

    var muteOriginalAudio: Bool {
        get {
            if defaults.object(forKey: Keys.muteOriginalAudio) == nil {
                return true
            }
            return defaults.bool(forKey: Keys.muteOriginalAudio)
        }
        set { defaults.set(newValue, forKey: Keys.muteOriginalAudio) }
    }

    var virtualOutputUID: String {
        get { defaults.string(forKey: Keys.virtualOutputUID) ?? "" }
        set { defaults.set(newValue, forKey: Keys.virtualOutputUID) }
    }

    var guardrails: GuardrailConfig {
        get {
            guard let data = defaults.data(forKey: Keys.guardrails),
                  let decoded = try? JSONDecoder().decode(GuardrailConfig.self, from: data) else {
                return GuardrailConfig()
            }
            return decoded
        }
        set {
            if let data = try? JSONEncoder().encode(newValue) {
                defaults.set(data, forKey: Keys.guardrails)
            }
        }
    }

    var isSignedIn: Bool {
        guard let token = accessToken, !token.isEmpty else { return false }
        return !isJWTExpired(token) || (refreshToken?.isEmpty == false)
    }

    func login(email: String, password: String) async throws -> String {
        guard let url = URL(string: "\(apiBaseURL)/api/auth/login") else {
            throw AuthError.invalidURL
        }

        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode([
            "email": email.trimmingCharacters(in: .whitespacesAndNewlines),
            "password": password,
        ])

        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw AuthError.invalidResponse
        }

        if http.statusCode >= 400 {
            let msg = parseErrorMessage(from: data) ?? "Sign in failed (HTTP \(http.statusCode))."
            throw AuthError.serverError(msg)
        }

        let decoded = try JSONDecoder().decode(LoginResponse.self, from: data)
        let access = decoded.access ?? decoded.tokens?.access
        let refresh = decoded.refresh ?? decoded.tokens?.refresh
        guard let access, !access.isEmpty else {
            throw AuthError.invalidResponse
        }

        accessToken = access
        refreshToken = refresh
        userEmail = decoded.user?.email ?? email.trimmingCharacters(in: .whitespacesAndNewlines)
        return access
    }

    func validAccessToken() async throws -> String {
        if let token = accessToken, !token.isEmpty, !isJWTExpired(token) {
            return token
        }
        guard let refresh = refreshToken, !refresh.isEmpty else {
            throw AuthError.sessionExpired
        }
        return try await refreshAccessToken(refreshToken: refresh)
    }

    func signOut() {
        accessToken = nil
        refreshToken = nil
        userEmail = nil
    }

    private func refreshAccessToken(refreshToken: String) async throws -> String {
        guard let url = URL(string: "\(apiBaseURL)/api/auth/refresh") else {
            throw AuthError.invalidURL
        }

        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(["refresh": refreshToken])

        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw AuthError.invalidResponse
        }
        guard http.statusCode < 400 else {
            signOut()
            throw AuthError.sessionExpired
        }

        let decoded = try JSONDecoder().decode(RefreshResponse.self, from: data)
        accessToken = decoded.access
        return decoded.access
    }

    private func isJWTExpired(_ token: String, skewSeconds: TimeInterval = 30) -> Bool {
        let parts = token.split(separator: ".")
        guard parts.count == 3 else { return true }
        var base64 = String(parts[1])
            .replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
        let remainder = base64.count % 4
        if remainder > 0 {
            base64 += String(repeating: "=", count: 4 - remainder)
        }
        guard let data = Data(base64Encoded: base64),
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let exp = json["exp"] as? TimeInterval else {
            return true
        }
        return Date().timeIntervalSince1970 + skewSeconds >= exp
    }

    private func parseErrorMessage(from data: Data) -> String? {
        guard let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        if let error = json["error"] as? String { return error }
        if let detail = json["detail"] as? String { return detail }
        if let message = json["message"] as? String { return message }
        return nil
    }
}

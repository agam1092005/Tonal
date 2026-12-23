import CoreAudio
import Foundation

enum LanguageOption: String, CaseIterable, Identifiable, Codable {
    case en
    case hi

    var id: String { rawValue }
    var displayName: String {
        switch self {
        case .en: return "English"
        case .hi: return "Hindi"
        }
    }
}

enum VoiceGenderOption: String, CaseIterable, Identifiable, Codable {
    case male
    case female

    var id: String { rawValue }
    var displayName: String { rawValue.capitalized }
}

enum StreamDirection: String, Codable {
    case incoming
    case outgoing
}

enum ConnectionStatus: String {
    case disconnected
    case connecting
    case connected
    case error

    var label: String { rawValue.capitalized }
}

struct GuardrailConfig: Codable, Equatable {
    var sensitiveData: Bool = true
    var register: Bool = true
    var profanity: Bool = true
}

struct AudioOutputDevice: Identifiable, Hashable {
    let deviceID: AudioDeviceID
    let uid: String
    let name: String

    var id: String { uid }
    var isVirtualCable: Bool {
        let lower = name.lowercased()
        return lower.contains("blackhole") || lower.contains("vb-cable") || lower.contains("soundflower") || lower.contains("virtual")
    }
}

struct TranscriptEntry: Identifiable, Equatable {
    let id = UUID()
    let direction: StreamDirection
    let original: String
    let translated: String?
    let isFinal: Bool
}

struct HoldPrompt: Identifiable, Equatable {
    let id: String
    let direction: StreamDirection
    let holdID: Int?
    let reason: String
    let text: String
}

struct GlossaryEntry: Identifiable, Codable, Equatable {
    let id: Int
    let source_term: String
    let target_term: String
    let pronunciation_hint: String?
    let case_sensitive: Bool?
    let is_active: Bool?
}

struct ServerMessage: Decodable {
    let type: String
    let direction: String?
    let callId: String?
    let text: String?
    let translatedText: String?
    let is_final: Bool?
    let holdId: Int?
    let originalText: String?
    let holdReason: String?
    let audio: String?
    let code: String?
    let message: String?
}

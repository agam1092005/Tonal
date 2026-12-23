import CoreAudio
import Foundation

/// Detected active voice/video call session from CoreAudio process objects.
struct ActiveCallProcess: Equatable {
    let processObjectIDs: [AudioObjectID]
    let appName: String
    let bundleIDs: [String]
}

/// Passively monitors macOS CoreAudio process objects (~0% CPU) to detect when a real call
/// starts or ends (FaceTime, WhatsApp, Meet/Chrome, Zoom, Teams, Slack, Discord, etc.).
/// Normal media apps (YouTube, Spotify, Netflix, Apple Music) do NOT hold input mic, so
/// Tonal AI stays completely asleep and never disturbs them.
final class CallWatcher {
    private var timer: DispatchSourceTimer?
    private let queue = DispatchQueue(label: "ai.tonal.call-watcher")
    private var lastDetected: ActiveCallProcess?
    private var idleStreak = 0
    private let idleChecksRequired = 3

    var onCallStateChange: ((ActiveCallProcess?) -> Void)?

    private static let ignoredPrefixes = [
        "ai.tonal.",
        "com.apple.CoreSpeech",
        "com.apple.Siri",
        "com.apple.assistantd",
        "com.apple.PowerChime",
        "com.apple.universalaccessd",
        "com.apple.accessibility.",
        "com.apple.audiomxd",
        "com.apple.mediaremoted",
        "com.apple.controlcenter",
        "com.apple.audio.",
        "com.apple.cmio.",
        "com.electron.wispr-flow",
    ]

    private static let friendlyNames: [(String, String)] = [
        ("com.apple.avconferenced", "FaceTime"),
        ("com.apple.TelephonyUtilities", "Phone / FaceTime"),
        ("net.whatsapp.WhatsApp", "WhatsApp"),
        ("us.zoom.xos", "Zoom"),
        ("com.microsoft.teams", "Teams"),
        ("com.tinyspeck.slackmacgap", "Slack"),
        ("com.hnc.Discord", "Discord"),
        ("com.cisco.webex", "Webex"),
        ("com.google.Chrome", "Chrome"),
        ("com.brave.Browser", "Brave"),
        ("company.thebrowser.Browser", "Arc"),
        ("org.mozilla.firefox", "Firefox"),
        ("com.microsoft.edgemac", "Edge"),
        ("com.apple.WebKit", "Safari"),
    ]

    func start() {
        guard timer == nil else { return }
        let source = DispatchSource.makeTimerSource(queue: queue)
        source.schedule(deadline: .now() + 0.3, repeating: 1.0)
        source.setEventHandler { [weak self] in
            self?.poll()
        }
        timer = source
        source.resume()
    }

    func stop() {
        timer?.cancel()
        timer = nil
        lastDetected = nil
        idleStreak = 0
    }

    private func poll() {
        let detected = Self.detectActiveCall()
        if let active = detected {
            idleStreak = 0
            if lastDetected?.processObjectIDs != active.processObjectIDs {
                lastDetected = active
                onCallStateChange?(active)
            }
        } else if lastDetected != nil {
            idleStreak += 1
            if idleStreak >= idleChecksRequired {
                lastDetected = nil
                idleStreak = 0
                onCallStateChange?(nil)
            }
        }
    }

    static func detectActiveCall() -> ActiveCallProcess? {
        var listAddr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyProcessObjectList,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var size: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &listAddr, 0, nil, &size) == noErr,
              size > 0 else {
            return nil
        }

        let count = Int(size) / MemoryLayout<AudioObjectID>.size
        var objects = Array(repeating: AudioObjectID(0), count: count)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &listAddr, 0, nil, &size, &objects) == noErr else {
            return nil
        }

        var matchedIDs: [AudioObjectID] = []
        var matchedBundles: [String] = []
        var primaryName: String?

        for objID in objects {
            let bundle = stringProperty(objectID: objID, selector: kAudioProcessPropertyBundleID) ?? ""
            if bundle.isEmpty || ignoredPrefixes.contains(where: { bundle.hasPrefix($0) }) {
                continue
            }

            let isRunningIn = uint32Property(objectID: objID, selector: kAudioProcessPropertyIsRunningInput) == 1
            let isRunningOut = uint32Property(objectID: objID, selector: kAudioProcessPropertyIsRunningOutput) == 1

            // Only treat processes actively using the microphone (or actively in a two-way audio session) as calls.
            guard isRunningIn else { continue }

            // Require output running too OR known communication app (avoids triggering on voice-dictation tools).
            let matchedApp = friendlyNames.first(where: { bundle.hasPrefix($0.0) })
            guard isRunningOut || matchedApp != nil else { continue }

            matchedIDs.append(objID)
            matchedBundles.append(bundle)
            if primaryName == nil {
                primaryName = matchedApp?.1 ?? bundle.split(separator: ".").last.map(String.init) ?? "Call"
            }
        }

        guard !matchedIDs.isEmpty else { return nil }
        return ActiveCallProcess(
            processObjectIDs: matchedIDs.sorted(),
            appName: primaryName ?? "Call",
            bundleIDs: matchedBundles
        )
    }

    private static func uint32Property(objectID: AudioObjectID, selector: AudioObjectPropertySelector) -> UInt32 {
        var addr = AudioObjectPropertyAddress(
            mSelector: selector,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var value: UInt32 = 0
        var size = UInt32(MemoryLayout<UInt32>.size)
        guard AudioObjectGetPropertyData(objectID, &addr, 0, nil, &size, &value) == noErr else {
            return 0
        }
        return value
    }

    private static func stringProperty(objectID: AudioObjectID, selector: AudioObjectPropertySelector) -> String? {
        var addr = AudioObjectPropertyAddress(
            mSelector: selector,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var value: Unmanaged<CFString>?
        var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        guard AudioObjectGetPropertyData(objectID, &addr, 0, nil, &size, &value) == noErr,
              let cfString = value?.takeRetainedValue() else {
            return nil
        }
        return cfString as String
    }
}

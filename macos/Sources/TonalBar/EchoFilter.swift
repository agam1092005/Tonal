import Foundation

/// Full-duplex double-talk-aware echo suppressor.
/// - When headphones/AirPods are connected: unrestricted full-duplex (zero gating).
/// - When playing over open speakers: compares live capture RMS against the smooth TTS
///   reference energy envelope. Quiet speaker bleed is suppressed, while louder real-human
///   speech (barge-in / double-talk) passes through immediately.
enum EchoFilter {
    static func rms(ofPCM16 data: Data) -> Float {
        let sampleCount = data.count / 2
        guard sampleCount > 0 else { return 0 }
        var sumSq: Float = 0
        data.withUnsafeBytes { rawBuffer in
            let samples = rawBuffer.bindMemory(to: Int16.self)
            for i in 0..<sampleCount {
                let s = Float(samples[i]) / 32768.0
                sumSq += s * s
            }
        }
        return sqrtf(sumSq / Float(sampleCount))
    }

    /// Returns true if the captured frame should be suppressed as likely acoustic speaker echo.
    static func shouldSuppressEcho(
        capturedRMS: Float,
        referenceTTSRMS: Float,
        isSpeakingWindow: Bool,
        usingHeadphones: Bool,
        bleedMultiplier: Float = 1.45,
        bargeInFloor: Float = 0.035
    ) -> Bool {
        // Headphones eliminate speaker-to-mic acoustic bleed — keep true unrestricted full-duplex.
        if usingHeadphones {
            return false
        }
        guard isSpeakingWindow || referenceTTSRMS > 0.002 else {
            return false
        }
        // Allow genuine human barge-in / double-talk when voice is clearly louder than speaker bleed.
        let threshold = max(bargeInFloor, referenceTTSRMS * bleedMultiplier)
        return capturedRMS < threshold
    }
}

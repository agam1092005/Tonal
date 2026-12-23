import AppKit
import SwiftUI

private enum Hallmark {
    static let canvas = Color(red: 0.969, green: 0.969, blue: 0.961)   // #f7f7f5
    static let surface = Color.white                                   // #ffffff
    static let border = Color(red: 0.898, green: 0.894, blue: 0.875)   // #e5e4df
    static let ink = Color(red: 0.090, green: 0.090, blue: 0.082)      // #171715
    static let muted = Color(red: 0.420, green: 0.416, blue: 0.392)    // #6b6a64
    static let accent = Color(red: 0.114, green: 0.306, blue: 0.847)   // #1d4ed8
    static let danger = Color(red: 0.725, green: 0.110, blue: 0.110)   // #b91c1c
    static let dangerBg = Color(red: 0.996, green: 0.949, blue: 0.949) // #fef2f2
    static let infoBg = Color(red: 0.937, green: 0.965, blue: 1.000)   // #eff6ff
    static let okText = Color(red: 0.082, green: 0.502, blue: 0.239)   // #15803d
    static let okBg = Color(red: 0.941, green: 0.992, blue: 0.957)     // #f0fdf4
}

struct MenuBarView: View {
    @ObservedObject var controller: AppController
    @State private var email = ""
    @State private var password = ""
    @State private var showSettings = false
    @State private var newSourceTerm = ""
    @State private var newTargetTerm = ""
    @State private var newHint = ""

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider().overlay(Hallmark.border)

            if showSettings {
                settingsView
            } else if !controller.isSignedIn {
                signInView
            } else {
                mainView
            }

            Divider().overlay(Hallmark.border)
            footer
        }
        .frame(width: 344)
        .background(Hallmark.canvas)
        .foregroundStyle(Hallmark.ink)
        .onAppear {
            if email.isEmpty && !controller.userEmail.isEmpty {
                email = controller.userEmail
            }
        }
    }

    private var header: some View {
        HStack(spacing: 8) {
            Text("T")
                .font(.system(size: 12, weight: .bold))
                .foregroundStyle(.white)
                .frame(width: 24, height: 24)
                .background(Hallmark.ink)
                .clipShape(RoundedRectangle(cornerRadius: 6))

            Text("Tonal AI")
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(Hallmark.ink)

            Spacer()

            statusPill
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 11)
        .background(Hallmark.surface)
    }

    private var statusPill: some View {
        let colors: (Color, Color, Color) = {
            if controller.isCallActive && controller.incomingStatus == .connected {
                return (Hallmark.okText, Hallmark.okBg, Hallmark.okText.opacity(0.35))
            }
            switch controller.overallStatus {
            case .connecting: return (Hallmark.accent, Hallmark.infoBg, Hallmark.accent.opacity(0.35))
            case .error: return (Hallmark.danger, Hallmark.dangerBg, Hallmark.danger.opacity(0.35))
            default: return (Hallmark.muted, Hallmark.canvas, Hallmark.border)
            }
        }()
        return Text(controller.statusPillText)
            .font(.system(size: 11, weight: .medium))
            .foregroundStyle(colors.0)
            .padding(.horizontal, 9)
            .padding(.vertical, 3)
            .background(colors.1)
            .overlay(Capsule().stroke(colors.2, lineWidth: 1))
            .clipShape(Capsule())
    }

    private var signInView: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let error = controller.errorMessage {
                errorBanner(error)
            }

            Text("Sign in once. Tonal AI stays quietly in your menu bar and activates only during calls.")
                .font(.system(size: 12))
                .foregroundStyle(Hallmark.muted)
                .fixedSize(horizontal: false, vertical: true)

            VStack(alignment: .leading, spacing: 4) {
                Text("Work email")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(Hallmark.muted)
                TextField("you@company.com", text: $email)
                    .textFieldStyle(.roundedBorder)
            }

            VStack(alignment: .leading, spacing: 4) {
                Text("Password")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(Hallmark.muted)
                SecureField("Password", text: $password)
                    .textFieldStyle(.roundedBorder)
            }

            Button {
                Task {
                    await controller.signIn(email: email, password: password)
                }
            } label: {
                Text("Sign in")
                    .font(.system(size: 13, weight: .semibold))
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 7)
            }
            .buttonStyle(.borderedProminent)
            .tint(Hallmark.accent)
            .disabled(email.isEmpty || password.isEmpty)
        }
        .padding(14)
    }

    private var mainView: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let error = controller.errorMessage {
                errorBanner(error)
            }

            // Language pair
            HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("They speak")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(Hallmark.muted)
                    Picker("", selection: $controller.sourceLang) {
                        ForEach(LanguageOption.allCases) { lang in
                            Text(lang.displayName).tag(lang)
                        }
                    }
                    .labelsHidden()
                    .onChange(of: controller.sourceLang) { _ in controller.preferencesDidChange() }
                }
                .frame(maxWidth: .infinity, alignment: .leading)

                VStack(alignment: .leading, spacing: 4) {
                    Text("You hear")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(Hallmark.muted)
                    Picker("", selection: $controller.targetLang) {
                        ForEach(LanguageOption.allCases) { lang in
                            Text(lang.displayName).tag(lang)
                        }
                    }
                    .labelsHidden()
                    .onChange(of: controller.targetLang) { _ in controller.preferencesDidChange() }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }

            // Voice & Two-way toggle
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Voice")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(Hallmark.muted)
                    Picker("", selection: $controller.voiceGender) {
                        ForEach(VoiceGenderOption.allCases) { gender in
                            Text(gender.displayName).tag(gender)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 110)
                    .onChange(of: controller.voiceGender) { _ in controller.preferencesDidChange() }
                }

                Spacer()

                Toggle("Two-way mic", isOn: $controller.twoWayEnabled)
                    .font(.system(size: 12, weight: .medium))
                    .toggleStyle(.checkbox)
                    .padding(.top, 16)
                    .onChange(of: controller.twoWayEnabled) { _ in controller.preferencesDidChange() }
            }

            Toggle("Mute original call audio", isOn: $controller.muteOriginalAudio)
                .font(.system(size: 12, weight: .medium))
                .toggleStyle(.checkbox)
                .onChange(of: controller.muteOriginalAudio) { _ in controller.preferencesDidChange() }

            // Virtual cable picker when two-way is enabled
            if controller.twoWayEnabled {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("Virtual mic output")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(Hallmark.muted)
                        Spacer()
                        Button("Refresh") {
                            controller.refreshAudioDevices()
                        }
                        .font(.system(size: 11))
                        .buttonStyle(.plain)
                        .foregroundStyle(Hallmark.accent)
                    }

                    Picker("", selection: $controller.virtualOutputUID) {
                        Text("Select output device…").tag("")
                        ForEach(controller.outputDevices) { device in
                            Text(device.isVirtualCable ? "\(device.name) (virtual)" : device.name)
                                .tag(device.uid)
                        }
                    }
                    .labelsHidden()
                    .onChange(of: controller.virtualOutputUID) { _ in controller.preferencesDidChange() }

                    if !controller.hasVirtualCableSelected {
                        Text("Install BlackHole 2ch (`brew install --cask blackhole-2ch`) to translate your outgoing voice automatically.")
                            .font(.system(size: 11))
                            .foregroundStyle(Hallmark.accent)
                            .fixedSize(horizontal: false, vertical: true)
                    } else {
                        Toggle("Auto-switch Mac mic during calls", isOn: $controller.autoSwitchSystemMic)
                            .font(.system(size: 11, weight: .medium))
                            .toggleStyle(.checkbox)
                            .onChange(of: controller.autoSwitchSystemMic) { _ in controller.preferencesDidChange() }
                    }
                }
                .padding(10)
                .background(Hallmark.infoBg)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Hallmark.accent.opacity(0.2), lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Guardrails card
            VStack(alignment: .leading, spacing: 8) {
                Text("Guardrails")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(Hallmark.muted)

                Toggle("Sensitive data hold", isOn: $controller.guardrails.sensitiveData)
                Toggle("Formal register control", isOn: $controller.guardrails.register)
                Toggle("Profanity sanitization", isOn: $controller.guardrails.profanity)
            }
            .font(.system(size: 12))
            .toggleStyle(.checkbox)
            .onChange(of: controller.guardrails) { _ in controller.preferencesDidChange() }
            .padding(11)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Hallmark.surface)
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Hallmark.border, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 8))

            // HITL Hold Prompt
            if let hold = controller.activeHold {
                VStack(alignment: .leading, spacing: 8) {
                    Text("Approval needed · \(hold.reason)")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(Hallmark.danger)
                    Text(hold.text)
                        .font(.system(size: 12))
                        .lineLimit(3)
                    HStack(spacing: 8) {
                        Button("Approve") {
                            controller.decideHold(approved: true)
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(Hallmark.accent)
                        .controlSize(.small)

                        Button("Block") {
                            controller.decideHold(approved: false)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Hallmark.dangerBg)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Hallmark.danger.opacity(0.25), lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Active call telemetry (appears automatically only during a real call)
            if controller.isCallActive {
                VStack(spacing: 6) {
                    HStack(spacing: 8) {
                        Text(controller.sawNonSilentIncomingAudio ? "Call → \(controller.activeOutputSpeakerName)" : "Listening to call…")
                            .font(.system(size: 11))
                            .foregroundStyle(controller.sawNonSilentIncomingAudio ? Hallmark.okText : Hallmark.muted)
                            .lineLimit(1)
                        Spacer()
                        ProgressView(value: Double(min(1.0, controller.incomingAudioLevel * 12)))
                            .frame(width: 64)
                            .tint(Hallmark.accent)
                    }
                    if controller.twoWayEnabled {
                        HStack(spacing: 8) {
                            Text(controller.sawNonSilentOutgoingAudio ? "Mic → \(controller.selectedVirtualDeviceName)" : "Listening to mic…")
                                .font(.system(size: 11))
                                .foregroundStyle(controller.sawNonSilentOutgoingAudio ? Hallmark.okText : Hallmark.muted)
                                .lineLimit(1)
                            Spacer()
                            ProgressView(value: Double(min(1.0, controller.outgoingAudioLevel * 12)))
                                .frame(width: 64)
                                .tint(Hallmark.accent)
                        }
                    }
                    HStack {
                        Text(controller.usingHeadphones ? "Full-duplex (headphones)" : "Double-talk AEC (speakers)")
                            .font(.system(size: 10))
                            .foregroundStyle(Hallmark.muted)
                        Spacer()
                        if controller.twoWayEnabled {
                            Button(controller.isMicMuted ? "Unmute mic" : "Mute mic") {
                                controller.isMicMuted.toggle()
                            }
                            .font(.system(size: 10, weight: .medium))
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                        }
                    }
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(Hallmark.surface)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Hallmark.border, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 8))

                if controller.twoWayEnabled && controller.activeCallAppName == "Chrome" {
                    Text("Tip: if Meet was already open before joining, select \(controller.selectedVirtualDeviceName) once in Meet's mic arrow.")
                        .font(.system(size: 10))
                        .foregroundStyle(Hallmark.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            } else {
                Text(controller.isArmed
                     ? "Standing by — YouTube, music, and other apps stay untouched until a call begins."
                     : "Paused — Tonal AI will ignore calls until resumed.")
                    .font(.system(size: 11))
                    .foregroundStyle(Hallmark.muted)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 2)
            }

            // Live transcripts
            if !controller.transcripts.isEmpty {
                ScrollView {
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(controller.transcripts.suffix(4)) { entry in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(entry.direction == .incoming ? "Incoming" : "Outgoing")
                                    .font(.system(size: 10, weight: .semibold))
                                    .foregroundStyle(Hallmark.muted)
                                Text(entry.translated ?? entry.original)
                                    .font(.system(size: 12))
                                    .foregroundStyle(entry.isFinal ? Hallmark.ink : Hallmark.muted)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
                .frame(maxHeight: 90)
                .padding(9)
                .background(Hallmark.surface)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Hallmark.border, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
        .padding(14)
    }

    private var settingsView: some View {
        VStack(alignment: .leading, spacing: 11) {
            Text("Connection settings")
                .font(.system(size: 12, weight: .semibold))

            VStack(alignment: .leading, spacing: 4) {
                Text("API base URL")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(Hallmark.muted)
                TextField("http://localhost:8000", text: $controller.apiBaseURL)
                    .textFieldStyle(.roundedBorder)
            }

            VStack(alignment: .leading, spacing: 4) {
                Text("WebSocket base URL")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(Hallmark.muted)
                TextField("ws://localhost:8000", text: $controller.wsBaseURL)
                    .textFieldStyle(.roundedBorder)
            }

            Button("Save") {
                controller.persistPreferences()
                showSettings = false
            }
            .buttonStyle(.borderedProminent)
            .tint(Hallmark.accent)
            .controlSize(.small)

            if controller.isSignedIn {
                Divider().overlay(Hallmark.border).padding(.vertical, 4)

                Text("Dictionary & pronunciation")
                    .font(.system(size: 12, weight: .semibold))

                HStack(spacing: 6) {
                    TextField("Term (e.g. ARR)", text: $newSourceTerm)
                        .textFieldStyle(.roundedBorder)
                    TextField("Keep/translate as", text: $newTargetTerm)
                        .textFieldStyle(.roundedBorder)
                }

                HStack(spacing: 6) {
                    TextField("Pronunciation hint (optional)", text: $newHint)
                        .textFieldStyle(.roundedBorder)
                    Button("Add") {
                        let s = newSourceTerm
                        let t = newTargetTerm
                        let h = newHint
                        newSourceTerm = ""
                        newTargetTerm = ""
                        newHint = ""
                        Task { await controller.addGlossaryTerm(source: s, target: t, pronunciationHint: h) }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(newSourceTerm.trimmingCharacters(in: .whitespaces).isEmpty || newTargetTerm.trimmingCharacters(in: .whitespaces).isEmpty)
                }

                if !controller.glossaryTerms.isEmpty {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(controller.glossaryTerms) { term in
                                HStack {
                                    Text("\(term.source_term) → \(term.target_term)")
                                        .font(.system(size: 11))
                                        .lineLimit(1)
                                    Spacer()
                                    Button("Remove") {
                                        Task { await controller.deleteGlossaryTerm(id: term.id) }
                                    }
                                    .font(.system(size: 10))
                                    .buttonStyle(.plain)
                                    .foregroundStyle(Hallmark.danger)
                                }
                            }
                        }
                    }
                    .frame(maxHeight: 88)
                    .padding(7)
                    .background(Hallmark.surface)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(Hallmark.border, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                }
            }
        }
        .padding(14)
    }

    private var footer: some View {
        HStack {
            Button(showSettings ? "Back" : "Settings") {
                showSettings.toggle()
            }
            .font(.system(size: 11, weight: .medium))
            .buttonStyle(.plain)
            .foregroundStyle(Hallmark.accent)

            if controller.isSignedIn {
                Button(controller.isArmed ? "Pause" : "Resume") {
                    controller.toggleArmed()
                }
                .font(.system(size: 11, weight: .medium))
                .buttonStyle(.plain)
                .foregroundStyle(controller.isArmed ? Hallmark.muted : Hallmark.okText)
                .padding(.leading, 8)
            }

            Spacer()

            if controller.isSignedIn {
                Button("Sign out") {
                    controller.signOut()
                }
                .font(.system(size: 11))
                .buttonStyle(.plain)
                .foregroundStyle(Hallmark.muted)
            }

            Button("Quit") {
                controller.shutdown()
                NSApplication.shared.terminate(nil)
            }
            .font(.system(size: 11))
            .buttonStyle(.plain)
            .foregroundStyle(Hallmark.muted)
            .padding(.leading, 8)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(Hallmark.surface)
    }

    private func errorBanner(_ message: String) -> some View {
        Text(message)
            .font(.system(size: 11))
            .foregroundStyle(Hallmark.danger)
            .fixedSize(horizontal: false, vertical: true)
            .padding(9)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Hallmark.dangerBg)
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Hallmark.danger.opacity(0.25), lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

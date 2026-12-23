import AppKit
import SwiftUI

@main
struct TonalBarApp: App {
    @StateObject private var controller = AppController()

    var body: some Scene {
        MenuBarExtra {
            MenuBarView(controller: controller)
                .onReceive(NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)) { _ in
                    controller.stopCall()
                    controller.restoreSystemMicIfNeeded()
                }
        } label: {
            Image(systemName: controller.isCallActive ? "waveform.circle.fill" : "waveform")
        }
        .menuBarExtraStyle(.window)
    }
}

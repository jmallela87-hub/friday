import AppKit
import ApplicationServices
import AVFoundation
import CoreGraphics
import Observation

/// Reads the real macOS permission state and opens the right System Settings pane.
/// It never reports a permission as granted unless the system says so.
@MainActor
@Observable
final class PermissionManager {
    enum Status: Equatable {
        case granted
        case denied
        case notDetermined
        /// macOS offers no side-effect-free check for this permission.
        case notCheckable

        var label: String {
            switch self {
            case .granted: return "Allowed"
            case .denied: return "Not allowed"
            case .notDetermined: return "Not asked yet"
            case .notCheckable: return "Not checked"
            }
        }
    }

    enum Kind: CaseIterable, Identifiable {
        case microphone, screenRecording, accessibility, automation
        var id: Self { self }

        var title: String {
            switch self {
            case .microphone: return "Microphone"
            case .screenRecording: return "Screen Recording"
            case .accessibility: return "Accessibility"
            case .automation: return "Automation"
            }
        }

        var purpose: String {
            switch self {
            case .microphone: return "Hear the wake phrase and your requests. Audio is recognised on this Mac."
            case .screenRecording: return "Take a screenshot of the window a task works in, only when the model can read images."
            case .accessibility: return "Read buttons and text, and press buttons or type for you during a task."
            case .automation: return "Not used by this version. FRIDAY does not send Apple events."
            }
        }

        /// System Settings deep link for this permission's pane.
        var settingsURL: URL {
            let pane: String
            switch self {
            case .microphone: pane = "Privacy_Microphone"
            case .screenRecording: pane = "Privacy_ScreenCapture"
            case .accessibility: pane = "Privacy_Accessibility"
            case .automation: pane = "Privacy_Automation"
            }
            return URL(string: "x-apple.systempreferences:com.apple.preference.security?\(pane)")!
        }
    }

    private(set) var microphone: Status = .notDetermined
    private(set) var screenRecording: Status = .notDetermined
    private(set) var accessibility: Status = .notDetermined
    private(set) var automation: Status = .notCheckable

    init() {
        refresh()
    }

    func status(for kind: Kind) -> Status {
        switch kind {
        case .microphone: return microphone
        case .screenRecording: return screenRecording
        case .accessibility: return accessibility
        case .automation: return automation
        }
    }

    func refresh() {
        microphone = Self.microphoneStatus()
        screenRecording = CGPreflightScreenCaptureAccess() ? .granted : .denied
        accessibility = AXIsProcessTrusted() ? .granted : .denied
        automation = .notCheckable
    }

    /// Shows the system microphone prompt when the answer is still undecided.
    func requestMicrophone() async {
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            _ = await AVCaptureDevice.requestAccess(for: .audio)
        }
        refresh()
    }

    /// Shows the system Screen Recording prompt. macOS may require a relaunch before it applies.
    func requestScreenRecording() {
        _ = CGRequestScreenCaptureAccess()
        refresh()
    }

    /// Shows the Accessibility prompt that links to System Settings.
    func requestAccessibility() {
        let options = ["AXTrustedCheckOptionPrompt": true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(options)
        refresh()
    }

    func openSettings(for kind: Kind) {
        NSWorkspace.shared.open(kind.settingsURL)
    }

    private static func microphoneStatus() -> Status {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return .granted
        case .notDetermined: return .notDetermined
        case .denied, .restricted: return .denied
        @unknown default: return .denied
        }
    }
}

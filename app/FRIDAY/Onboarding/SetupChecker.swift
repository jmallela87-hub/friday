// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Real checks only. A row shows "ok" only when the system or the engine reported it. Anything that
// cannot be verified from here is "unverified", never a green check.
import AppKit
import ApplicationServices
import AVFoundation
import CoreGraphics
import Observation

@MainActor
@Observable
final class SetupChecker {
    enum Check: Equatable {
        case checking
        /// Verified by the system or the engine.
        case ok(String)
        /// Missing, denied or not reachable. `fix` says what to do.
        case missing(String)
        /// Present but not verified from here (for example, a voice list without a speech test).
        case unverified(String)
    }

    enum Item: String, CaseIterable, Identifiable {
        case ollama, model, engine, microphone, accessibility, screenRecording, speech, voices
        var id: Self { self }

        var title: String {
            switch self {
            case .ollama: return "Ollama is running"
            case .model: return "Model is installed"
            case .engine: return "Engine is connected"
            case .microphone: return "Microphone"
            case .accessibility: return "Accessibility"
            case .screenRecording: return "Screen Recording"
            case .speech: return "On-device speech recognition"
            case .voices: return "Speech output voices"
            }
        }

        /// Items FRIDAY cannot run without. Speech output is optional.
        var required: Bool { self != .voices }
    }

    private(set) var checks: [Item: Check] = [:]
    private(set) var lastChecked: Date?

    /// Re-reads every item. Network checks are awaited; permission checks are immediate.
    func refresh(ollama: OllamaClient, settings: AppSettings, permissions: PermissionManager,
                 engineRunning: Bool, backendAvailable: Bool) async {
        for item in Item.allCases { checks[item] = .checking }

        await ollama.testConnection(baseURL: settings.ollamaURL)
        switch ollama.status {
        case .connected(let count):
            checks[.ollama] = .ok("Answered at \(settings.ollamaURL) with \(count) model\(count == 1 ? "" : "s").")
        case .unreachable(let message):
            checks[.ollama] = .missing("\(message) Start Ollama, then check again.")
        case .unknown, .checking:
            checks[.ollama] = .missing("Ollama has not answered yet.")
        }

        let selected = settings.selectedModel.trimmingCharacters(in: .whitespacesAndNewlines)
        if selected.isEmpty {
            checks[.model] = .missing("No model is chosen. Pick one in Models.")
        } else if ollama.models.contains(where: { $0.name == selected }) {
            checks[.model] = .ok("\(selected) is installed.")
        } else {
            checks[.model] = .missing("\(selected) is not installed. Run `ollama pull \(selected)` in Terminal.")
        }

        checks[.engine] = engineRunning && backendAvailable
            ? .ok("The engine answered with the expected protocol.")
            : .missing("The engine is not connected. Turn FRIDAY on, then check again.")

        checks[.microphone] = permissions.microphone == .granted
            ? .ok("Allowed for FRIDAY.")
            : .missing("Not allowed yet. Allow it in System Settings.")

        checks[.accessibility] = AXIsProcessTrusted()
            ? .ok("Allowed for FRIDAY.")
            : .missing("Not allowed yet. Turn on FRIDAY in Accessibility.")

        checks[.screenRecording] = CGPreflightScreenCaptureAccess()
            ? .ok("Allowed for FRIDAY.")
            : .missing("Not allowed yet. macOS may need FRIDAY restarted after you allow it.")

        let recognizer = SpeechRecognizer()
        switch recognizer.availability {
        case .ready:
            checks[.speech] = .ok("On-device recognition is available for English.")
        case .notDetermined:
            checks[.speech] = .missing("Not allowed yet. Use Allow Speech Recognition below.")
        case .notAuthorized(let detail):
            checks[.speech] = .missing(detail)
        case .onDeviceUnavailable:
            checks[.speech] = .missing(recognizer.availability.message)
        }

        checks[.voices] = AVSpeechSynthesisVoice.speechVoices().isEmpty
            ? .missing("No speech voices were found on this Mac.")
            : .unverified("Voices are installed. Speech itself has not been tested.")

        lastChecked = Date()
    }

    /// True only when every required item is verified "ok".
    var requiredReady: Bool {
        Item.allCases.allSatisfy { item in
            guard item.required else { return true }
            if case .ok = checks[item] { return true }
            return false
        }
    }
}

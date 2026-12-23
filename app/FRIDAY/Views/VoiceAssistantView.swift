import SwiftUI

/// The floating assistant: orb, status, confirmation prompt, and stop, pause and resume.
/// It has no text input, by design. Every state shown comes from the engine or the voice pipeline.
struct VoiceAssistantView: View {
    @Environment(AppModel.self) private var model
    var compact = false

    var body: some View {
        VStack(spacing: compact ? 10 : 18) {
            AnimatedOrb(state: orbState, level: model.voice.level, diameter: compact ? 110 : 190)
                .padding(.top, compact ? 0 : 8)

            VStack(spacing: 4) {
                Text(title)
                    .font(compact ? .headline : .title2.weight(.semibold))
                Text(subtitle)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .lineLimit(3)
                    .frame(maxWidth: 320)
            }

            if let request = model.state.pendingConfirmation {
                confirmationPrompt(request)
            }

            if !compact {
                WaveformView(level: model.voice.level)
            }

            controls

            if let notice = model.voice.notice ?? model.state.notice {
                Text(notice)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 320)
            }
        }
        .frame(maxWidth: .infinity)
    }

    private func confirmationPrompt(_ request: ConfirmationRequest) -> some View {
        VStack(spacing: 8) {
            Text(request.reason)
                .font(.callout)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 320)
            HStack(spacing: 12) {
                Button("Refuse") { run { try await model.bridge.answerConfirmation(false) } }
                    .buttonStyle(.bordered)
                Button("Allow") { run { try await model.bridge.answerConfirmation(true) } }
                    .buttonStyle(.borderedProminent)
            }
            .controlSize(compact ? .small : .regular)
        }
    }

    private var controls: some View {
        HStack(spacing: 14) {
            Button {
                run { try await model.bridge.control(.cancel) }
            } label: {
                Label("Stop", systemImage: "stop.fill")
            }
            .disabled(!model.state.isTaskActive)

            Button {
                let word: ControlWord = model.state.phase == .paused ? .resume : .pause
                run { try await model.bridge.control(word) }
            } label: {
                Label(model.state.phase == .paused ? "Resume" : "Pause",
                      systemImage: model.state.phase == .paused ? "play.fill" : "pause.fill")
            }
            .disabled(!model.state.isTaskActive)
        }
        .controlSize(compact ? .small : .regular)
        .buttonStyle(.bordered)
    }

    /// Voice states take precedence while the microphone or speech is active. Otherwise the
    /// task state decides. Nothing animates unless one of these real states is active.
    private var orbState: OrbState {
        let base = OrbState(phase: model.state.phase, enabled: model.settings.enabled)
        guard base != .off else { return .off }
        switch model.voice.mode {
        case .speaking: return .speaking
        case .awake: return .listening
        default: return base
        }
    }

    private var title: String {
        if case .unavailable = model.voice.mode { return "Voice is unavailable" }
        if model.voice.mode == .awake { return "Listening" }
        if model.voice.mode == .speaking { return "Speaking" }
        switch model.state.phase {
        case .off: return "FRIDAY is off"
        case .idle: return "Ready"
        case .thinking: return "Thinking"
        case .working: return "Working"
        case .paused: return "Paused"
        case .completed: return "Done"
        case .cancelled: return "Cancelled"
        case .stopped: return "Stopped"
        case .blocked: return "Blocked"
        case .failed: return "Could not finish"
        }
    }

    private var subtitle: String {
        if case .unavailable(let reason) = model.voice.mode { return reason }
        if model.voice.mode == .awake { return "Say what you want done. I will wait a few seconds." }
        if let failure = model.state.lastFailure, model.state.phase == .failed(model.state.detail) {
            return failureHint(failure, detail: model.state.detail)
        }
        switch model.state.phase {
        case .off:
            return "Turn FRIDAY on in Settings or the menu bar."
        case .idle:
            if !model.state.backendAvailable {
                return model.state.notice ?? "The engine is not connected. Open Setup to check it."
            }
            return model.settings.selectedModel.isEmpty
                ? "Choose a model in Models before giving a task."
                : "Waiting for a task."
        case .thinking, .working, .paused:
            return model.state.goal.isEmpty ? model.state.detail : model.state.goal
        case .completed:
            return model.state.lastSummary.isEmpty ? "The task is finished and verified." : model.state.lastSummary
        case .cancelled, .stopped:
            return model.state.detail
        case .blocked(let reason), .failed(let reason):
            return reason
        }
    }

    /// Plain words for each kind of failure. The kind comes from the engine's reason code.
    private func failureHint(_ failure: FailureKind, detail: String) -> String {
        switch failure {
        case .permission: return "A permission is missing. \(detail) Open Setup to allow it."
        case .model: return "The model could not answer. \(detail) Check Ollama and the chosen model."
        case .desktop: return "The screen action did not work. \(detail)"
        case .blocked: return "FRIDAY refused this step. \(detail)"
        case .cancelled, .completed, .engine: return detail
        }
    }

    /// Runs an engine request and reports any refusal in the status line.
    private func run(_ operation: @escaping () async throws -> Void) {
        Task {
            do {
                try await operation()
            } catch {
                model.state.noteError(error.localizedDescription)
            }
        }
    }
}

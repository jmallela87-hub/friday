// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
import SwiftUI

/// First-run setup. Every row shows the result of a real check. Nothing is pre-ticked.
struct OnboardingView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Set up FRIDAY").font(.title2.weight(.semibold))
            Text("FRIDAY runs its language model on this Mac through Ollama. Nothing is sent to a cloud service "
                 + "for recognition or speech. A model is a large download and needs enough memory to load.")
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)

            List {
                ForEach(SetupChecker.Item.allCases) { item in
                    SetupRow(item: item, check: model.setup.checks[item])
                }
            }
            .listStyle(.inset)
            .frame(minHeight: 340)

            if let last = model.setup.lastChecked {
                Text("Last checked \(last.formatted(date: .omitted, time: .standard)).")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            HStack {
                Button("Check Again") { Task { await model.refreshSetup() } }
                Button("Allow Speech Recognition") {
                    Task {
                        _ = await model.voice.requestSpeechAuthorization()
                        await model.refreshSetup()
                    }
                }
                Spacer()
                Button("Finish Later") { dismiss() }
                Button("Finish") {
                    model.settings.onboardingCompleted = true
                    dismiss()
                }
                .buttonStyle(.borderedProminent)
                .disabled(!model.setup.requiredReady)
            }
        }
        .padding(22)
        .frame(width: 620)
        .task { await model.refreshSetup() }
    }
}

private struct SetupRow: View {
    @Environment(AppModel.self) private var model
    let item: SetupChecker.Item
    let check: SetupChecker.Check?

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            indicator
                .frame(width: 22)
            VStack(alignment: .leading, spacing: 3) {
                Text(item.title).font(.headline)
                Text(detail).font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            actions
        }
        .padding(.vertical, 4)
    }

    @ViewBuilder
    private var indicator: some View {
        switch check {
        case .ok:
            Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                .accessibilityLabel("Verified")
        case .missing:
            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                .accessibilityLabel("Needs attention")
        case .unverified:
            Image(systemName: "questionmark.circle").foregroundStyle(.secondary)
                .accessibilityLabel("Not verified")
        case .checking:
            ProgressView().controlSize(.small)
        case nil:
            Image(systemName: "circle.dashed").foregroundStyle(.secondary)
                .accessibilityLabel("Not checked")
        }
    }

    private var detail: String {
        switch check {
        case .ok(let text), .missing(let text), .unverified(let text): return text
        case .checking: return "Checking…"
        case nil: return "Not checked yet."
        }
    }

    @ViewBuilder
    private var actions: some View {
        switch item {
        case .microphone where model.permissions.microphone != .granted:
            Button("Allow") { Task { await model.permissions.requestMicrophone(); await model.refreshSetup() } }
            Button("Open Settings") { model.permissions.openSettings(for: .microphone) }
        case .accessibility where !isOK:
            Button("Ask macOS") { model.permissions.requestAccessibility(); Task { await model.refreshSetup() } }
            Button("Open Settings") { model.permissions.openSettings(for: .accessibility) }
        case .screenRecording where !isOK:
            Button("Ask macOS") { model.permissions.requestScreenRecording(); Task { await model.refreshSetup() } }
            Button("Open Settings") { model.permissions.openSettings(for: .screenRecording) }
        case .speech where !isOK:
            Button("Open Settings") {
                NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_SpeechRecognition")!)
            }
        case .ollama where !isOK:
            Button("Open Ollama") {
                if let url = URL(string: "https://ollama.com/download") { NSWorkspace.shared.open(url) }
            }
        default:
            EmptyView()
        }
    }

    private var isOK: Bool {
        if case .ok = check { return true }
        return false
    }
}

import SwiftUI

struct PrivacySettings: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Section {
            ForEach(PermissionManager.Kind.allCases) { kind in
                VStack(alignment: .leading, spacing: 6) {
                    LabeledContent(kind.title) {
                        Text(model.permissions.status(for: kind).label)
                            .foregroundStyle(model.permissions.status(for: kind) == .granted ? .green : .secondary)
                    }
                    Text(kind.purpose).font(.caption).foregroundStyle(.secondary)
                    HStack {
                        if let request = requestAction(for: kind) {
                            Button(request.title, action: request.action)
                        }
                        Button("Open System Settings") { model.permissions.openSettings(for: kind) }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                .padding(.vertical, 2)
            }
            Button("Check Again") { model.permissions.refresh() }
        } header: {
            Text("Permissions")
        } footer: {
            Text("FRIDAY reads these from macOS and does not assume them. Screen Recording and Accessibility may need FRIDAY to restart before they take effect. Automation cannot be checked without asking, so it shows as not checked.")
        }

        Section {
            Picker("Keep task history", selection: Binding(
                get: { model.settings.historyRetention },
                set: { value in
                    model.settings.historyRetention = value
                    model.history.setRetention(days: value.days)
                }
            )) {
                ForEach(HistoryRetention.allCases) { Text($0.label).tag($0) }
            }
            LabeledContent("Saved tasks", value: "\(model.history.records.count)")
            Button("Delete All Task History", role: .destructive) {
                model.history.clear()
            }
            .disabled(model.history.records.isEmpty)
        } header: {
            Text("Data Retention and History")
        } footer: {
            Text("Task history is stored on this Mac only, in Application Support. Older records are removed when retention changes.")
        }

        Section {
            LabeledContent("Sensitive and destructive actions", value: "Always confirmed")
            LabeledContent("Terminal commands", value: "Allowlist only")
            LabeledContent("Model-written shell text", value: "Never run")
        } header: {
            Text("Confirmation Requirements")
        } footer: {
            Text("These rules are enforced by the Python engine. The app cannot switch them off.")
        }
    }

    private struct RequestAction {
        let title: String
        let action: () -> Void
    }

    private func requestAction(for kind: PermissionManager.Kind) -> RequestAction? {
        let status = model.permissions.status(for: kind)
        guard status != .granted else { return nil }
        switch kind {
        case .microphone:
            return RequestAction(title: "Request Access") { Task { await model.permissions.requestMicrophone() } }
        case .screenRecording:
            return RequestAction(title: "Request Access") { model.permissions.requestScreenRecording() }
        case .accessibility:
            return RequestAction(title: "Request Access") { model.permissions.requestAccessibility() }
        case .automation:
            return nil
        }
    }
}

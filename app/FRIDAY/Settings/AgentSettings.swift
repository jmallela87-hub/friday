import AppKit
import SwiftUI

struct AgentSettings: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var settings = model.settings

        Section {
            Toggle("Screen observation", isOn: $settings.screenObservation)
        } header: {
            Text("Observation")
        } footer: {
            Text("When on, FRIDAY may take a screenshot of the window a task works in, and only if the chosen model can read images. It needs Screen Recording.")
        }

        Section {
            Toggle("Computer control", isOn: $settings.computerControl)
            Toggle("Run tasks", isOn: $settings.taskExecution)
            LabeledContent("Confirm sensitive actions", value: "Always on")
        } header: {
            Text("Control and Tasks")
        } footer: {
            Text("FRIDAY refuses a task unless both switches above are on. Confirmation is enforced by the engine and cannot be turned off here.")
        }

        Section {
            ForEach(AppSettings.defaultApps, id: \.self) { app in
                Toggle(app, isOn: Binding(
                    get: { model.settings.allowedApps.contains(app) },
                    set: { on in
                        var apps = model.settings.allowedApps
                        if on { if !apps.contains(app) { apps.append(app) } } else { apps.removeAll { $0 == app } }
                        model.settings.allowedApps = apps
                        Task { await model.bridge.applySettings() }
                    }
                ))
            }
        } header: {
            Text("Applications FRIDAY May Open or Focus")
        } footer: {
            Text("The engine checks this list before any app is opened or focused.")
        }

        Section {
            if model.settings.allowedFolders.isEmpty {
                Text("No folders are allowed. FRIDAY cannot read or change files until you add one.")
                    .foregroundStyle(.secondary)
            }
            ForEach(model.settings.allowedFolders, id: \.self) { path in
                HStack {
                    Text(path).lineLimit(1).truncationMode(.middle)
                    Spacer()
                    Button(role: .destructive) {
                        model.settings.allowedFolders.removeAll { $0 == path }
                        Task { await model.bridge.applySettings() }
                    } label: {
                        Image(systemName: "minus.circle")
                    }
                    .buttonStyle(.borderless)
                    .accessibilityLabel("Remove folder")
                }
            }
            Button("Add Folder…") { chooseFolder() }
        } header: {
            Text("Allowed Folders")
        } footer: {
            Text("Files outside these folders are refused by the engine. Deleting or writing a file always asks you first.")
        }

        Section {
            LabeledContent("Desktop backend") {
                Text(model.state.backendAvailable ? "Connected" : "Not connected")
                    .foregroundStyle(.secondary)
            }
        } footer: {
            Text("Shows whether the engine answered with a desktop connection. Open Setup to check each permission.")
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.prompt = "Allow"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let path = url.standardizedFileURL.path
        guard !model.settings.allowedFolders.contains(path) else { return }
        model.settings.allowedFolders.append(path)
        Task { await model.bridge.applySettings() }
    }
}

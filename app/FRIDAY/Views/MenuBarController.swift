import SwiftUI

/// The menu bar item and its popover. Same state and controls as the main window, in a compact panel.
enum MenuBarController {
    @MainActor
    static func scene(model: AppModel) -> some Scene {
        MenuBarExtra(isInserted: Binding(
            get: { model.settings.menuBarVisible },
            set: { model.settings.menuBarVisible = $0 }
        )) {
            MenuBarPopover()
                .environment(model)
                .preferredColorScheme(model.theme.colorScheme)
        } label: {
            // SF Symbol placeholder. A custom FRIDAY template image is not in this build.
            Image(systemName: "waveform")
                .accessibilityLabel("FRIDAY")
        }
        .menuBarExtraStyle(.window)
    }
}

private struct MenuBarPopover: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        VStack(spacing: 14) {
            HStack {
                Text("FRIDAY")
                    .font(.headline)
                Spacer()
                Toggle("Enabled", isOn: Binding(
                    get: { model.settings.enabled },
                    set: { model.setEnabled($0) }
                ))
                .toggleStyle(.switch)
                .labelsHidden()
            }

            VoiceAssistantView(compact: true)

            Divider()

            HStack {
                Button("Open FRIDAY") {
                    openWindow(id: "main")
                    NSApp.activate(ignoringOtherApps: true)
                }
                Spacer()
                Button("Settings…") {
                    openSettings()
                    NSApp.activate(ignoringOtherApps: true)
                }
                Button("Quit") { NSApp.terminate(nil) }
            }
            .buttonStyle(.borderless)
            .font(.callout)
        }
        .padding(16)
        .frame(width: 300)
    }
}

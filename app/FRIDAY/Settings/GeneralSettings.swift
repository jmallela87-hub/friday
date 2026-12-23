import SwiftUI

struct GeneralSettings: View {
    @Environment(AppModel.self) private var model
    @State private var loginEnabled = LoginItem.isEnabled
    @State private var loginError: String?

    var body: some View {
        @Bindable var settings = model.settings

        Section {
            Toggle("Enable FRIDAY", isOn: Binding(
                get: { model.settings.enabled },
                set: { model.setEnabled($0) }
            ))
        } footer: {
            Text("Off stops the engine process and any running task. Nothing listens while FRIDAY is off.")
        }

        Section {
            Toggle("Launch at Login", isOn: Binding(
                get: { loginEnabled },
                set: { setLaunchAtLogin($0) }
            ))
            if let loginError {
                Text(loginError).foregroundStyle(.red).font(.callout)
            }
        } footer: {
            Text("Uses the system login-item service. macOS may ask you to approve it in Login Items.")
        }

        Section {
            Toggle("Show FRIDAY in the menu bar", isOn: $settings.menuBarVisible)
        }

        Section {
            Toggle("Start the engine when FRIDAY opens", isOn: $settings.startEngineOnLaunch)
            Picker("Appearance", selection: Binding(
                get: { model.theme.appearance },
                set: { model.theme.appearance = $0 }
            )) {
                ForEach(ThemeManager.Appearance.allCases) { Text($0.label).tag($0) }
            }
        } header: {
            Text("Startup and Appearance")
        }
    }

    private func setLaunchAtLogin(_ on: Bool) {
        do {
            try LoginItem.set(enabled: on)
            loginError = nil
        } catch {
            loginError = "Could not change Launch at Login: \(error.localizedDescription)"
        }
        loginEnabled = LoginItem.isEnabled
    }
}

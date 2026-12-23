import SwiftUI

@main
struct FRIDAYApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup("FRIDAY", id: "main") {
            MainWindow()
                .environment(model)
                .preferredColorScheme(model.theme.colorScheme)
                .frame(minWidth: 820, minHeight: 560)
        }
        .windowResizability(.contentMinSize)

        Settings {
            SettingsWindow()
                .environment(model)
                .preferredColorScheme(model.theme.colorScheme)
        }

        MenuBarController.scene(model: model)
    }
}

import SwiftUI
import Observation

/// Appearance choice and the colours the views share. Blue accent, system materials.
@MainActor
@Observable
final class ThemeManager {
    enum Appearance: String, CaseIterable, Identifiable {
        case system, light, dark
        var id: String { rawValue }
        var label: String {
            switch self {
            case .system: return "Match system"
            case .light: return "Light"
            case .dark: return "Dark"
            }
        }
    }

    private let settings: AppSettings

    init(settings: AppSettings) {
        self.settings = settings
    }

    var appearance: Appearance {
        get { Appearance(rawValue: settings.appearance) ?? .system }
        set { settings.appearance = newValue.rawValue }
    }

    /// nil follows the system. Applied to every window through preferredColorScheme.
    var colorScheme: ColorScheme? {
        switch appearance {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }

    let accent = Color.accentColor
}

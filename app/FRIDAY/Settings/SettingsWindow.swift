import SwiftUI

enum SettingsCategory: String, CaseIterable, Identifiable {
    case general, voice, agent, models, privacy, about

    var id: String { rawValue }

    var title: String {
        switch self {
        case .general: return "General"
        case .voice: return "Voice"
        case .agent: return "Agent"
        case .models: return "Models"
        case .privacy: return "Privacy & Security"
        case .about: return "About"
        }
    }

    var symbol: String {
        switch self {
        case .general: return "gearshape"
        case .voice: return "mic"
        case .agent: return "sparkles"
        case .models: return "cube"
        case .privacy: return "hand.raised"
        case .about: return "info.circle"
        }
    }
}

/// One settings category as a native grouped form.
struct SettingsPane: View {
    let category: SettingsCategory

    var body: some View {
        Form {
            switch category {
            case .general: GeneralSettings()
            case .voice: VoiceSettings()
            case .agent: AgentSettings()
            case .models: ModelSettings()
            case .privacy: PrivacySettings()
            case .about: AboutSettings()
            }
        }
        .formStyle(.grouped)
        .navigationTitle(category.title)
    }
}

/// The Settings scene (Cmd-,): a System Settings-style sidebar with one pane per category.
struct SettingsWindow: View {
    @State private var selection: SettingsCategory? = .general

    var body: some View {
        NavigationSplitView {
            List(SettingsCategory.allCases, selection: $selection) { category in
                Label(category.title, systemImage: category.symbol)
                    .tag(category)
            }
            .listStyle(.sidebar)
            .navigationSplitViewColumnWidth(min: 180, ideal: 200)
        } detail: {
            SettingsPane(category: selection ?? .general)
        }
        .frame(minWidth: 760, minHeight: 520)
    }
}

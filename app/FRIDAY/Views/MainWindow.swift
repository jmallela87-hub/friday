import SwiftUI

enum MainSection: String, CaseIterable, Identifiable {
    case home, activity, models, settings, privacy, about

    var id: String { rawValue }

    var title: String {
        switch self {
        case .home: return "Home"
        case .activity: return "Activity"
        case .models: return "Models"
        case .settings: return "Settings"
        case .privacy: return "Privacy & Security"
        case .about: return "About"
        }
    }

    var symbol: String {
        switch self {
        case .home: return "house"
        case .activity: return "clock.arrow.circlepath"
        case .models: return "cube"
        case .settings: return "gearshape"
        case .privacy: return "hand.raised"
        case .about: return "info.circle"
        }
    }
}

/// Main window: native sidebar, detail pane, and the confirmation sheet the engine asks for.
struct MainWindow: View {
    @Environment(AppModel.self) private var model
    @State private var selection: MainSection? = .home
    @State private var showingSetup = false

    var body: some View {
        NavigationSplitView {
            List(MainSection.allCases, selection: $selection) { section in
                Label(section.title, systemImage: section.symbol)
                    .tag(section)
            }
            .listStyle(.sidebar)
            .navigationTitle("FRIDAY")
            .navigationSplitViewColumnWidth(min: 190, ideal: 210)
        } detail: {
            detail
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .sheet(isPresented: $showingSetup) {
            OnboardingView()
                .environment(model)
        }
        .onAppear {
            if !model.settings.onboardingCompleted { showingSetup = true }
        }
    }

    @ViewBuilder
    private var detail: some View {
        switch selection ?? .home {
        case .home:
            HomeView(openSetup: { showingSetup = true })
        case .activity:
            ActivityView()
        case .models:
            Form { ModelSettings() }.formStyle(.grouped).navigationTitle("Models")
        case .settings:
            EmbeddedSettings()
        case .privacy:
            Form { PrivacySettings() }.formStyle(.grouped).navigationTitle("Privacy & Security")
        case .about:
            Form { AboutSettings() }.formStyle(.grouped).navigationTitle("About")
        }
    }
}

private struct HomeView: View {
    @Environment(AppModel.self) private var model
    let openSetup: () -> Void

    var body: some View {
        ScrollView {
            VStack(spacing: 20) {
                VoiceAssistantView()
                    .padding(.top, 24)
                Button("Setup and Checks", action: openSetup)
                    .buttonStyle(.link)
                if !model.settings.enabled {
                    Text("FRIDAY is off. Its engine and any tasks are stopped.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle("Home")
    }
}

/// Settings inside the main window: one category at a time, chosen with a native segmented control.
private struct EmbeddedSettings: View {
    @State private var category: SettingsCategory = .general

    var body: some View {
        VStack(spacing: 0) {
            Picker("Category", selection: $category) {
                ForEach(SettingsCategory.allCases) { Text($0.title).tag($0) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .padding([.horizontal, .top], 16)
            SettingsPane(category: category)
        }
        .navigationTitle("Settings")
    }
}

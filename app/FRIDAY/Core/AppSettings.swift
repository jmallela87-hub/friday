import Foundation
import Observation

enum HistoryRetention: String, CaseIterable, Identifiable {
    case sevenDays, thirtyDays, ninetyDays, forever
    var id: String { rawValue }
    var days: Int? {
        switch self {
        case .sevenDays: return 7
        case .thirtyDays: return 30
        case .ninetyDays: return 90
        case .forever: return nil
        }
    }
    var label: String {
        switch self {
        case .sevenDays: return "7 days"
        case .thirtyDays: return "30 days"
        case .ninetyDays: return "90 days"
        case .forever: return "Keep until I delete it"
        }
    }
}

/// Every stored preference lives here. Views bind to these; nothing is decorative.
@MainActor
@Observable
final class AppSettings {
    private let defaults: UserDefaults

    var enabled: Bool { didSet { defaults.set(enabled, forKey: "enabled") } }
    var startEngineOnLaunch: Bool { didSet { defaults.set(startEngineOnLaunch, forKey: "startEngineOnLaunch") } }
    var menuBarVisible: Bool { didSet { defaults.set(menuBarVisible, forKey: "menuBarVisible") } }
    var appearance: String { didSet { defaults.set(appearance, forKey: "appearance") } }

    /// Agent permissions. Computer control must be on before the engine receives any task.
    var computerControl: Bool { didSet { defaults.set(computerControl, forKey: "computerControl") } }
    var taskExecution: Bool { didSet { defaults.set(taskExecution, forKey: "taskExecution") } }
    /// When on, the engine may ask for a fresh screenshot, and only if the chosen model can read images.
    var screenObservation: Bool { didSet { defaults.set(screenObservation, forKey: "screenObservation") } }
    /// Off by default. Turning it on starts on-device speech recognition to listen for "Hey Friday".
    var wakeWordEnabled: Bool { didSet { defaults.set(wakeWordEnabled, forKey: "wakeWordEnabled") } }
    var onboardingCompleted: Bool { didSet { defaults.set(onboardingCompleted, forKey: "onboardingCompleted") } }
    var allowedApps: [String] { didSet { defaults.set(allowedApps, forKey: "allowedApps") } }
    var allowedFolders: [String] { didSet { defaults.set(allowedFolders, forKey: "allowedFolders") } }

    var pythonPath: String { didSet { defaults.set(pythonPath, forKey: "pythonPath") } }
    /// Empty means the engine copy bundled inside the app.
    var engineFolderOverride: String { didSet { defaults.set(engineFolderOverride, forKey: "engineFolderOverride") } }

    var ollamaURL: String { didSet { defaults.set(ollamaURL, forKey: "ollamaURL") } }
    var selectedModel: String { didSet { defaults.set(selectedModel, forKey: "selectedModel") } }

    var microphoneID: String { didSet { defaults.set(microphoneID, forKey: "microphoneID") } }
    var voiceIdentifier: String { didSet { defaults.set(voiceIdentifier, forKey: "voiceIdentifier") } }

    var historyRetentionRaw: String { didSet { defaults.set(historyRetentionRaw, forKey: "historyRetention") } }
    var historyRetention: HistoryRetention {
        get { HistoryRetention(rawValue: historyRetentionRaw) ?? .thirtyDays }
        set { historyRetentionRaw = newValue.rawValue }
    }

    /// The first Python 3 found in the usual install places. Apple's /usr/bin/python3 is older
    /// (Command Line Tools) and is only the last resort. The user can change it in Settings.
    static func detectPython() -> String {
        let candidates = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
        return candidates.first { FileManager.default.isExecutableFile(atPath: $0) } ?? "/usr/bin/python3"
    }

    static let defaultApps = ["Safari", "Google Chrome", "Visual Studio Code", "Terminal", "Finder"]

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        enabled = defaults.object(forKey: "enabled") as? Bool ?? true
        startEngineOnLaunch = defaults.object(forKey: "startEngineOnLaunch") as? Bool ?? true
        menuBarVisible = defaults.object(forKey: "menuBarVisible") as? Bool ?? true
        appearance = defaults.string(forKey: "appearance") ?? "system"
        computerControl = defaults.object(forKey: "computerControl") as? Bool ?? false
        taskExecution = defaults.object(forKey: "taskExecution") as? Bool ?? false
        screenObservation = defaults.object(forKey: "screenObservation") as? Bool ?? false
        wakeWordEnabled = defaults.object(forKey: "wakeWordEnabled") as? Bool ?? false
        onboardingCompleted = defaults.object(forKey: "onboardingCompleted") as? Bool ?? false
        allowedApps = defaults.stringArray(forKey: "allowedApps") ?? AppSettings.defaultApps
        allowedFolders = defaults.stringArray(forKey: "allowedFolders") ?? []
        pythonPath = defaults.string(forKey: "pythonPath") ?? AppSettings.detectPython()
        engineFolderOverride = defaults.string(forKey: "engineFolderOverride") ?? ""
        ollamaURL = defaults.string(forKey: "ollamaURL") ?? "http://127.0.0.1:11434"
        selectedModel = defaults.string(forKey: "selectedModel") ?? ""
        microphoneID = defaults.string(forKey: "microphoneID") ?? ""
        voiceIdentifier = defaults.string(forKey: "voiceIdentifier") ?? ""
        historyRetentionRaw = defaults.string(forKey: "historyRetention") ?? HistoryRetention.thirtyDays.rawValue
    }

    /// The folder that contains the `friday_engine` package.
    var engineFolderURL: URL {
        if !engineFolderOverride.isEmpty {
            return URL(fileURLWithPath: engineFolderOverride, isDirectory: true)
        }
        return Bundle.main.resourceURL ?? URL(fileURLWithPath: ".", isDirectory: true)
    }
}

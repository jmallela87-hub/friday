import Foundation
import Observation

/// Composition root. Owns every service once and hands them to views through the environment.
@MainActor
@Observable
final class AppModel {
    let settings: AppSettings
    let theme: ThemeManager
    let permissions: PermissionManager
    let state: TaskStateManager
    let engine: EngineManager
    let bridge: AgentBridge
    let ollama: OllamaClient
    let history: TaskHistoryStore
    let voice: VoiceController
    let setup: SetupChecker

    init() {
        let settings = AppSettings()
        let history = TaskHistoryStore(retentionDays: settings.historyRetention.days)
        let state = TaskStateManager()
        let engine = EngineManager()
        let bridge = AgentBridge(engine: engine, state: state, history: history, settings: settings)
        let voice = VoiceController(settings: settings, bridge: bridge, state: state)
        self.settings = settings
        self.theme = ThemeManager(settings: settings)
        self.permissions = PermissionManager()
        self.history = history
        self.state = state
        self.engine = engine
        self.bridge = bridge
        self.ollama = OllamaClient()
        self.voice = voice
        self.setup = SetupChecker()
        bridge.onTaskFinished = { [weak voice] status, summary, detail, failure in
            voice?.taskFinished(status: status, summary: summary, detail: detail, failure: failure)
        }

        if settings.enabled && settings.startEngineOnLaunch {
            startEngine()
        } else {
            state.turnedOff()
        }
    }

    /// Master switch. Off stops the engine process, any running task and the microphone.
    func setEnabled(_ on: Bool) {
        settings.enabled = on
        if on {
            startEngine()
        } else {
            stopEngine()
        }
    }

    func startEngine() {
        guard settings.enabled else { return }
        let folder = settings.engineFolderURL
        // The engine plans only with the model named here; an empty model means tasks are refused.
        engine.start(pythonPath: settings.pythonPath, workingDirectory: folder,
                     arguments: ["--remote-desktop", "--model", settings.selectedModel,
                                 "--ollama-url", settings.ollamaURL])
        state.engineStarted()
        Task { await bridge.applySettings() }
        if settings.wakeWordEnabled {
            Task { await voice.start() }
        }
    }

    func stopEngine() {
        voice.stop()
        bridge.cancelAll()
        engine.stop()
        state.turnedOff()
    }

    func restartEngine() {
        stopEngine()
        if settings.enabled { startEngine() }
    }

    /// Turns the wake phrase on or off. On starts microphone and on-device recognition.
    func setWakeWord(_ on: Bool) {
        settings.wakeWordEnabled = on
        if on, settings.enabled {
            Task { await voice.start() }
        } else {
            voice.stop()
        }
    }

    /// Re-checks every setup item from the real system and engine state.
    func refreshSetup() async {
        permissions.refresh()
        await setup.refresh(ollama: ollama, settings: settings, permissions: permissions,
                            engineRunning: engine.lifeState == .running,
                            backendAvailable: state.backendAvailable)
    }
}

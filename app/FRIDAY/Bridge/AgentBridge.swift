import Foundation
import Observation

/// Sends typed requests to the engine and routes replies and events.
/// Policy is never checked here: the engine decides what may run.
@MainActor
@Observable
final class AgentBridge {
    private let engine: EngineManager
    private let state: TaskStateManager
    private let history: TaskHistoryStore
    private let settings: AppSettings
    /// Answers the engine's desktop_request events with real Accessibility and CGEvent work.
    private let desktop: DesktopBridge
    /// Called once per terminal task event, so the voice layer can speak the outcome.
    var onTaskFinished: ((EngineTaskStatus, String?, String?, FailureKind?) -> Void)?

    @ObservationIgnored private var nextID = 0
    @ObservationIgnored private var pending: [String: CheckedContinuation<EngineResult?, Error>] = [:]
    @ObservationIgnored private var taskRecordIDs: [String: UUID] = [:]
    @ObservationIgnored private var pendingGoal: String = ""

    init(engine: EngineManager, state: TaskStateManager, history: TaskHistoryStore, settings: AppSettings) {
        self.engine = engine
        self.state = state
        self.history = history
        self.settings = settings
        self.desktop = DesktopBridge(engine: engine, screenEnabled: { settings.screenObservation })
        engine.onLine = { [weak self] data in self?.handle(line: data) }
        engine.onExit = { [weak self] _ in self?.engineExited() }
    }

    // MARK: Requests

    func hello() async throws -> EngineResult? {
        try await send(EngineRequest(id: newID(), type: "hello"))
    }

    /// Start a task. Refused here if the agent permissions are off, so the engine never receives it.
    func startTask(goal: String) async throws {
        guard settings.computerControl, settings.taskExecution else {
            throw BridgeFailure.engine(code: "permission_off",
                                       message: "Computer control or task execution is off in Settings › Agent.")
        }
        pendingGoal = goal
        let result = try await send(EngineRequest(id: newID(), type: "start_task", goal: goal))
        if let taskID = result?.taskId {
            ensureRecord(taskID: taskID)
            state.beginTask(id: taskID, goal: goal)
        }
    }

    func control(_ word: ControlWord) async throws {
        let result = try await send(EngineRequest(id: newID(), type: "control", word: word.rawValue))
        switch result?.applied {
        case "pause": state.markPaused(true)
        case "resume": state.markPaused(false)
        case "cancel": break // the terminal task_update event reports the outcome
        case "confirm", "deny":
            // A voice answer settles the pending confirmation without the sheet's button.
            state.pendingConfirmation = nil
        default: break
        }
    }

    func answerConfirmation(_ allow: Bool) async throws {
        guard let request = state.pendingConfirmation else { return }
        state.pendingConfirmation = nil
        _ = try await send(EngineRequest(id: newID(), type: "confirm_answer",
                                         confirmId: request.confirmId, allow: allow))
    }

    /// Push the folder and app allowlists from Settings to the engine, which enforces them.
    func applySettings() async {
        do {
            _ = try await push(allowedRoots: settings.allowedFolders, allowedApps: settings.allowedApps)
            state.noteSettingsApplied()
        } catch {
            state.noteError("Settings were not applied: \(error.localizedDescription)")
        }
    }

    /// Ask the engine which backend it has. Shown in Settings and the menu bar.
    func refreshBackend() async {
        do {
            let result = try await hello()
            // A protocol mismatch means the engine and app disagree on message shapes: refuse to use it.
            guard result?.protocolVersion == EngineProtocol.version else {
                state.backendAvailable = false
                state.noteError("The engine speaks protocol \(result?.protocolVersion ?? -1), this app needs \(EngineProtocol.version). Reinstall FRIDAY.")
                return
            }
            state.backendAvailable = (result?.backend == "configured")
        } catch {
            state.backendAvailable = false
        }
    }

    func push(allowedRoots: [String], allowedApps: [String]) async throws -> EngineResult? {
        try await send(EngineRequest(id: newID(), type: "configure",
                                     allowedRoots: allowedRoots, allowedApps: allowedApps))
    }

    /// Fail every waiting request. Used when the switch is turned off.
    func cancelAll() {
        for (_, continuation) in pending {
            continuation.resume(throwing: BridgeFailure.engineStopped)
        }
        pending.removeAll()
    }

    // MARK: Transport

    private func newID() -> String {
        nextID += 1
        return "r\(nextID)"
    }

    private func send(_ request: EngineRequest) async throws -> EngineResult? {
        guard engine.lifeState == .running || engine.lifeState == .starting else {
            throw BridgeFailure.engineNotRunning
        }
        guard let data = try? EngineJSON.encoder.encode(request) else {
            throw BridgeFailure.encodingFailed
        }
        return try await withCheckedThrowingContinuation { continuation in
            pending[request.id] = continuation
            if !engine.send(data) {
                pending.removeValue(forKey: request.id)
                continuation.resume(throwing: BridgeFailure.engineNotRunning)
            }
        }
    }

    private func handle(line: Data) {
        guard let message = try? EngineJSON.decoder.decode(EngineMessage.self, from: line) else {
            state.noteError("The engine sent a line the app could not read.")
            return
        }
        if message.isEvent {
            handle(event: message)
        } else if let id = message.id, let continuation = pending.removeValue(forKey: id) {
            if message.ok == true {
                continuation.resume(returning: message.result)
            } else {
                let body = message.error ?? EngineErrorBody(code: "unknown", message: "The engine refused the request.")
                continuation.resume(throwing: BridgeFailure.engine(code: body.code, message: body.message))
            }
        }
    }

    private func handle(event: EngineMessage) {
        switch event.event {
        case "ready":
            engine.markRunning()
            Task { await refreshBackend() }
        case "task_update":
            guard let taskID = event.taskId, let raw = event.status else { return }
            // An event can arrive before the start_task reply, so the record is created here too.
            ensureRecord(taskID: taskID)
            if let status = EngineTaskStatus(rawValue: raw) {
                state.apply(taskID: taskID, status: status, detail: event.detail,
                            steps: event.steps, summary: event.summary,
                            failure: FailureKind.from(status: status, code: event.code))
                if status.isTerminal, let recordID = taskRecordIDs.removeValue(forKey: taskID) {
                    history.finish(recordID: recordID, status: status.rawValue,
                                   detail: event.detail ?? "", summary: event.summary ?? "",
                                   steps: event.steps ?? 0)
                }
                if status.isTerminal {
                    onTaskFinished?(status, event.summary, event.detail,
                                    FailureKind.from(status: status, code: event.code))
                }
            }
        case "desktop_request":
            desktop.handle(event: event)
        case "confirm_resolved":
            // The engine has settled this confirmation (voice answer or timeout). Drop the sheet.
            if state.pendingConfirmation?.confirmId == event.confirmId {
                state.pendingConfirmation = nil
            }
            if event.timedOut == true {
                state.noteError("A confirmation timed out, so FRIDAY refused the action.")
            }
        case "confirm_request":
            guard let cid = event.confirmId else { return }
            state.pendingConfirmation = ConfirmationRequest(
                confirmId: cid,
                action: event.action ?? "action",
                reason: event.reason ?? "This needs your confirmation.",
                receivedAt: Date()
            )
        default:
            break
        }
    }

    private func ensureRecord(taskID: String) {
        guard taskRecordIDs[taskID] == nil else { return }
        let record = history.begin(taskID: taskID, goal: pendingGoal)
        taskRecordIDs[taskID] = record.id
    }

    private func engineExited() {
        cancelAll()
        state.engineStopped()
    }
}

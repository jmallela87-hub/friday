import Foundation
import Observation

/// A confirmation the engine is waiting on. The engine denies it if no answer arrives in time.
struct ConfirmationRequest: Identifiable, Equatable {
    var id: String { confirmId }
    let confirmId: String
    let action: String
    let reason: String
    let receivedAt: Date
}

/// What the app shows. Every value here comes from an engine reply or event, or from the
/// user's own action that the engine confirmed. Nothing is guessed.
@MainActor
@Observable
final class TaskStateManager {
    enum Phase: Equatable {
        case off
        case idle
        case thinking
        case working
        case paused
        case completed
        case cancelled
        case stopped
        case blocked(String)
        case failed(String)
    }

    private(set) var phase: Phase = .idle
    private(set) var currentTaskID: String?
    private(set) var goal: String = ""
    private(set) var detail: String = ""
    private(set) var steps: Int = 0
    private(set) var lastSummary: String = ""
    private(set) var notice: String?
    var pendingConfirmation: ConfirmationRequest?
    /// True only after the engine reports a configured desktop backend (remote desktop mode with a planner).
    var backendAvailable: Bool = false

    var isTaskActive: Bool {
        switch phase {
        case .thinking, .working, .paused: return true
        default: return false
        }
    }

    func beginTask(id: String, goal: String) {
        if currentTaskID == nil { currentTaskID = id }
        if currentTaskID == id {
            self.goal = goal
            steps = 0
            detail = ""
            notice = nil
        }
    }

    /// Why the last task ended, when it did not complete. Nil while running.
    private(set) var lastFailure: FailureKind?

    func apply(taskID: String, status: EngineTaskStatus, detail: String?, steps: Int?, summary: String?,
               failure: FailureKind?) {
        lastFailure = failure
        if let current = currentTaskID, current != taskID { return }
        currentTaskID = taskID
        if let detail { self.detail = detail }
        if let steps { self.steps = steps }
        switch status {
        case .running:
            phase = .working
        case .thinking:
            phase = .thinking
        case .done:
            phase = .completed
            lastSummary = summary ?? ""
            finishTask()
        case .cancelled:
            phase = .cancelled
            finishTask()
        case .stopped:
            phase = .stopped
            finishTask()
        case .blocked:
            phase = .blocked(detail ?? "Blocked by the engine.")
            finishTask()
        case .failed:
            phase = .failed(detail ?? "The task failed.")
            finishTask()
        }
    }

    func markPaused(_ paused: Bool) {
        guard isTaskActive || phase == .paused else { return }
        phase = paused ? .paused : .working
    }

    func noteError(_ message: String) {
        notice = message
    }

    func noteSettingsApplied() {
        notice = nil
    }

    /// Clears the live task. The terminal status stays visible until the next task starts.
    private func finishTask() {
        currentTaskID = nil
        pendingConfirmation = nil
    }

    func engineStopped() {
        pendingConfirmation = nil
        currentTaskID = nil
        backendAvailable = false
        if phase != .off {
            phase = .off
        }
        notice = "The engine stopped."
    }

    func engineStarted() {
        if phase == .off { phase = .idle }
        notice = nil
    }

    func turnedOff() {
        phase = .off
        pendingConfirmation = nil
        currentTaskID = nil
        notice = nil
    }
}

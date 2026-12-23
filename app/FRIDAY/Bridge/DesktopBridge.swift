// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
import AppKit

/// A failure with a stable code. The engine receives the code, never a stack trace.
struct DesktopFailure: Error {
    let code: String
    let message: String
}

/// Answers `desktop_request` events from the engine. Each operation runs real macOS code or fails
/// with a code. Nothing is simulated, and a missing permission is never worked around.
@MainActor
final class DesktopBridge {
    /// An action that does not finish in this time is reported as failed. The underlying action may
    /// still complete; the engine then verifies the screen before it decides anything.
    static let actionDeadline: Duration = .seconds(25)

    private let engine: EngineManager
    private let screenEnabled: @MainActor () -> Bool
    private let accessibility = AccessibilityObserver()
    private let screenshots = ScreenCaptureObserver()
    private let executor = ComputerExecutor()
    private let ownProcessID = ProcessInfo.processInfo.processIdentifier
    /// The last app that was in front and is not FRIDAY. FRIDAY is often in front while the user
    /// speaks, so the target is this app, not whatever is frontmost right now.
    private var lastExternalProcessID: pid_t?
    private var activationObserver: NSObjectProtocol?

    init(engine: EngineManager, screenEnabled: @escaping @MainActor () -> Bool) {
        self.engine = engine
        self.screenEnabled = screenEnabled
        activationObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main
        ) { [weak self] note in
            guard let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
            Task { @MainActor in self?.noteActivated(app.processIdentifier) }
        }
        if let front = NSWorkspace.shared.frontmostApplication, front.processIdentifier != ownProcessID {
            lastExternalProcessID = front.processIdentifier
        }
    }

    private func noteActivated(_ pid: pid_t) {
        if pid != ownProcessID { lastExternalProcessID = pid }
    }

    /// The app FRIDAY acts on, or nil when no other app has been in front yet.
    var targetProcessID: pid_t? {
        if let front = NSWorkspace.shared.frontmostApplication, front.processIdentifier != ownProcessID {
            return front.processIdentifier
        }
        return lastExternalProcessID
    }

    func handle(event: EngineMessage) {
        guard let reqID = event.reqId, let op = event.op else { return }
        switch op {
        case "observe":
            let wantScreenshot: Bool = {
                if case .object(let object)? = event.payload, case .bool(let flag)? = object["screenshot"] {
                    return flag
                }
                return false
            }()
            Task { [weak self] in
                guard let self else { return }
                self.reply(reqID, await self.observe(wantScreenshot: wantScreenshot))
            }
        case "execute":
            let payload = event.payload
            Task { [weak self] in
                guard let self else { return }
                self.reply(reqID, await self.execute(payload))
            }
        default:
            reply(reqID, .failure(DesktopFailure(code: "unknown_op", message: "unknown desktop operation")))
        }
    }

    // MARK: Operations

    private func observe(wantScreenshot: Bool) async -> Result<JSONValue, DesktopFailure> {
        guard let target = targetProcessID else {
            return .failure(DesktopFailure(code: "no_frontmost_app", message: "no app to observe yet"))
        }
        let axText: String
        do {
            axText = try accessibility.snapshot(processID: target)
        } catch let failure as DesktopFailure {
            return .failure(failure)
        } catch {
            return .failure(DesktopFailure(code: "observe_failed", message: "the screen could not be read"))
        }

        var object: [String: JSONValue] = ["text": .string(axText)]
        if wantScreenshot {
            guard screenEnabled() else {
                return .failure(DesktopFailure(code: "screenshot_unavailable",
                                               message: "screen observation is off in Settings"))
            }
            // Capture the target app's window, never FRIDAY's own window.
            let shotTarget: pid_t? = target == ownProcessID ? nil : target
            do {
                let shot = try await screenshots.capture(frontmostPID: shotTarget)
                object["screenshot"] = .object([
                    "format": .string("png"),
                    "encoding": .string("base64"),
                    "data": .string(shot.png.base64EncodedString()),
                    "sha256": .string(shot.sha256Hex),
                    "width": .number(Double(shot.width)),
                    "height": .number(Double(shot.height)),
                    "captured_at": .number(shot.capturedAt.timeIntervalSince1970),
                    "source": .string(shot.source),
                    "changed": .bool(shot.changed),
                ])
            } catch let failure as DesktopFailure {
                return .failure(failure)
            } catch {
                return .failure(DesktopFailure(code: "capture_failed", message: "the screenshot failed"))
            }
        }
        return .success(.object(object))
    }

    private func execute(_ payload: JSONValue?) async -> Result<JSONValue, DesktopFailure> {
        guard case .object(let object)? = payload,
              case .string(let kind)? = object["kind"],
              case .object(let params)? = object["params"] else {
            return .failure(DesktopFailure(code: "bad_request", message: "execute needs a kind and params"))
        }
        guard let target = targetProcessID else {
            return .failure(DesktopFailure(code: "no_frontmost_app", message: "no app to act on yet"))
        }
        // Keyboard and pointer events go to the app in front, so bring the target forward first.
        if kind != "open_app", kind != "focus_app", NSWorkspace.shared.frontmostApplication?.processIdentifier != target {
            if let app = NSRunningApplication(processIdentifier: target) {
                _ = app.activate()
                try? await Task.sleep(for: .milliseconds(150))
            }
        }
        do {
            try await withDeadline {
                try await self.executor.perform(kind: kind, params: params, targetProcessID: target)
            }
            return .success(.object(["performed": .bool(true)]))
        } catch let failure as DesktopFailure {
            return .failure(failure)
        } catch {
            return .failure(DesktopFailure(code: "execute_failed", message: "the action failed"))
        }
    }

    /// Runs `work`, failing with `desktop_timeout` when it does not finish in `actionDeadline`.
    private func withDeadline(_ work: @escaping @MainActor () async throws -> Void) async throws {
        try await withThrowingTaskGroup(of: Bool.self) { group in
            group.addTask { try await work(); return true }
            group.addTask {
                try await Task.sleep(for: Self.actionDeadline)
                throw DesktopFailure(code: "desktop_timeout", message: "the action did not finish in time")
            }
            defer { group.cancelAll() }
            _ = try await group.next()
        }
    }

    // MARK: Replies

    private func reply(_ id: String, _ outcome: Result<JSONValue, DesktopFailure>) {
        let body: DesktopReply
        switch outcome {
        case .success(let value):
            body = DesktopReply(reqId: id, ok: true, result: value)
        case .failure(let failure):
            body = DesktopReply(reqId: id, ok: false,
                                error: EngineErrorBody(code: failure.code, message: failure.message))
        }
        guard let data = try? EngineJSON.encoder.encode(body) else { return }
        _ = engine.send(data)
    }
}

import Foundation

/// Typed mirror of the JSON-lines protocol in friday_engine/bridge.py.
enum EngineProtocol {
    /// Must equal PROTOCOL_VERSION in friday_engine/bridge.py. Checked on every hello.
    static let version = 1
}

/// Outgoing request. Optional fields are omitted from the JSON when nil.
struct EngineRequest: Encodable {
    var id: String
    var type: String
    var goal: String? = nil
    var word: String? = nil
    var confirmId: String? = nil
    var allow: Bool? = nil
    var allowedRoots: [String]? = nil
    var allowedApps: [String]? = nil
}

/// The `result` object of a successful reply. Only the fields the app reads are declared.
struct EngineResult: Decodable {
    var protocolVersion: Int?
    var backend: String?
    var taskId: String?
    var taskStatus: String?
    var applied: String?
    var recorded: Bool?
    var stopping: Bool?
    var allowedRoots: [String]?
    var allowedApps: [String]?

    enum CodingKeys: String, CodingKey {
        case protocolVersion = "protocol"
        case backend, taskId, taskStatus, applied, recorded, stopping, allowedRoots, allowedApps
    }
}

struct EngineErrorBody: Codable {
    var code: String
    var message: String
}

/// Any JSON value. Used for desktop request payloads and desktop reply results, whose shape
/// depends on the operation.
indirect enum JSONValue: Codable, Equatable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case null
    case array([JSONValue])
    case object([String: JSONValue])

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else if let o = try? c.decode([String: JSONValue].self) { self = .object(o) }
        else { throw DecodingError.dataCorruptedError(in: c, debugDescription: "unsupported JSON value") }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .number(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .null: try c.encodeNil()
        case .array(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        }
    }
}

/// A reply to a `desktop_request` event. The engine only accepts `ok`, `result` or `error`.
struct DesktopReply: Encodable {
    var type: String = "desktop_reply"
    var reqId: String
    var ok: Bool
    var result: JSONValue? = nil
    var error: EngineErrorBody? = nil
}

/// Every line the engine writes. A line is either a reply (has `ok`) or an event (has `event`).
struct EngineMessage: Decodable {
    // Reply fields
    var id: String?
    var ok: Bool?
    var result: EngineResult?
    var error: EngineErrorBody?
    // Event fields
    var event: String?
    var taskId: String?
    var status: String?
    var detail: String?
    var steps: Int?
    var summary: String?
    var history: [String]?
    var confirmId: String?
    var action: String?
    var reason: String?
    var protocolVersion: Int?
    // Desktop request events (engine asks the app to observe or act)
    var reqId: String?
    var op: String?
    var payload: JSONValue?
    /// Stable reason code on terminal task events (see FailureKind).
    var code: String?
    /// confirm_resolved: whether the confirmation was allowed, and whether it timed out.
    var allowed: Bool?
    var timedOut: Bool?

    enum CodingKeys: String, CodingKey {
        case id, ok, result, error, event, taskId, status, detail, steps, summary, history
        case confirmId, action, reason
        case reqId, op, payload
        case code, allowed, timedOut
        case protocolVersion = "protocol"
    }

    var isEvent: Bool { event != nil }
}

/// Task states the engine can report, plus the app-only states.
enum EngineTaskStatus: String {
    case running, thinking, done, cancelled, stopped, blocked, failed

    var isTerminal: Bool {
        switch self {
        case .done, .cancelled, .stopped, .blocked, .failed: return true
        case .running, .thinking: return false
        }
    }
}

/// Why something ended or failed. The UI branches on this, never on message text.
enum FailureKind: Equatable {
    case completed
    case cancelled
    case blocked
    case permission
    case model
    case desktop
    case engine

    /// Maps the engine's terminal status and reason code. Unknown codes fall back to `engine`.
    static func from(status: EngineTaskStatus, code: String?) -> FailureKind? {
        switch status {
        case .done: return .completed
        case .cancelled: return .cancelled
        case .running, .thinking: return nil
        case .stopped, .blocked, .failed: break
        }
        switch code ?? "" {
        case "cancelled": return .cancelled
        case "policy_refused", "user_declined", "budget_reached": return .blocked
        case "no_accessibility", "screen_permission_denied", "microphone_denied",
             "speech_denied", "permission_off": return .permission
        case "model_error", "planner_failed", "invalid_plan", "model_unavailable": return .model
        case "observe_failed", "execute_failed", "target_not_found", "target_ambiguous", "press_failed",
             "post_failed", "app_not_found", "app_not_running", "open_failed", "focus_failed",
             "not_performed", "desktop_timeout", "stale_screenshot", "screenshot_unavailable",
             "desktop_bad_reply", "not_app_action", "no_frontmost_app":
            return .desktop
        default:
            return status == .blocked ? .blocked : .engine
        }
    }
}

enum ControlWord: String {
    case pause, resume, cancel, confirm, deny
}

enum BridgeFailure: Error, LocalizedError {
    case engineNotRunning
    case engine(code: String, message: String)
    case encodingFailed
    case engineStopped

    var errorDescription: String? {
        switch self {
        case .engineNotRunning: return "The FRIDAY engine is not running."
        case .engine(_, let message): return message
        case .encodingFailed: return "A request could not be encoded."
        case .engineStopped: return "The engine stopped before it answered."
        }
    }

    /// Stable code for the UI to branch on, when the engine gave one.
    var code: String? {
        if case .engine(let code, _) = self { return code }
        return nil
    }
}

enum EngineJSON {
    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        return e
    }()

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()
}

// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Performs GUI actions the engine has already validated and allowed. Policy lives in the engine;
// this file refuses anything outside its own supported set and any action without permission.
// Typing uses Unicode key events. The clipboard is never used.
import AppKit
import ApplicationServices

@MainActor
final class ComputerExecutor {
    /// Must equal OUR_TAG in friday_engine/adapters/mac_quartz.py. The input monitor ignores events
    /// carrying this tag, so FRIDAY's own keystrokes do not trigger its kill switch.
    static let ownTag: Int64 = 0x05C7D1FE
    static let maxTypeUnitsPerEvent = 20
    /// Every kind this file can perform. Anything else is refused.
    static let supportedKinds: Set<String> = ["click_element", "type_text", "press_keys", "scroll", "open_app", "focus_app"]

    private let accessibility = AccessibilityObserver()

    func perform(kind: String, params: [String: JSONValue], targetProcessID: pid_t) async throws {
        guard Self.supportedKinds.contains(kind) else {
            throw DesktopFailure(code: "not_app_action", message: "'\(kind)' is not a desktop action")
        }
        guard AXIsProcessTrusted() else {
            throw DesktopFailure(code: "no_accessibility", message: "Accessibility permission is off for FRIDAY")
        }
        switch kind {
        case "click_element":
            try click(target: try string(params, "target"), processID: targetProcessID)
        case "type_text":
            try typeText(try string(params, "text"))
        case "press_keys":
            try pressKeys(try string(params, "keys"))
        case "scroll":
            try scroll(direction: try string(params, "direction"), amount: try integer(params, "amount"))
        case "open_app":
            try await openApp(try appName(params))
        case "focus_app":
            try focusApp(try appName(params))
        default:
            throw DesktopFailure(code: "not_app_action", message: "'\(kind)' is not a desktop action")
        }
    }

    // MARK: Actions

    private func click(target: String, processID: pid_t) throws {
        let element = try accessibility.uniquePressable(titled: target, processID: processID)
        let result = AXUIElementPerformAction(element, kAXPressAction as CFString)
        guard result == .success else {
            throw DesktopFailure(code: "press_failed", message: "the element did not accept a press (AXError \(result.rawValue))")
        }
    }

    private func typeText(_ text: String) throws {
        let units = Array(text.utf16)
        var index = 0
        while index < units.count {
            let end = min(index + Self.maxTypeUnitsPerEvent, units.count)
            try postUnicode(Array(units[index..<end]))
            index = end
            usleep(8_000) // let the receiving app keep up
        }
    }

    private func postUnicode(_ units: [UInt16]) throws {
        for keyDown in [true, false] {
            guard let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: keyDown) else {
                throw DesktopFailure(code: "post_failed", message: "a key event could not be created")
            }
            units.withUnsafeBufferPointer { buffer in
                event.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: buffer.baseAddress)
            }
            tag(event)
            event.post(tap: .cghidEventTap)
        }
    }

    /// "cmd+shift+s" style: up to three modifiers then one key.
    private func pressKeys(_ spec: String) throws {
        let parts = spec.lowercased().split(separator: "+").map(String.init)
        guard (1...4).contains(parts.count), let key = parts.last else {
            throw DesktopFailure(code: "bad_request", message: "keys must look like cmd+s")
        }
        var flags: CGEventFlags = []
        for modifier in parts.dropLast() {
            switch modifier {
            case "cmd", "command": flags.insert(.maskCommand)
            case "shift": flags.insert(.maskShift)
            case "alt", "option": flags.insert(.maskAlternate)
            case "ctrl", "control": flags.insert(.maskControl)
            default: throw DesktopFailure(code: "bad_request", message: "unknown modifier '\(modifier)'")
            }
        }
        guard let code = Self.keyCodes[key] else {
            throw DesktopFailure(code: "bad_request", message: "unknown key '\(key)'")
        }
        for keyDown in [true, false] {
            guard let event = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: keyDown) else {
                throw DesktopFailure(code: "post_failed", message: "a key event could not be created")
            }
            event.flags = flags
            tag(event)
            event.post(tap: .cghidEventTap)
        }
    }

    private func scroll(direction: String, amount: Int) throws {
        guard direction == "up" || direction == "down" else {
            throw DesktopFailure(code: "bad_request", message: "direction must be up or down")
        }
        guard (1...20).contains(amount) else {
            throw DesktopFailure(code: "bad_request", message: "amount must be 1 to 20")
        }
        let lines = Int32(direction == "up" ? amount : -amount)
        guard let event = CGEvent(scrollWheelEvent2Source: nil, units: .line,
                                  wheelCount: 1, wheel1: lines, wheel2: 0, wheel3: 0) else {
            throw DesktopFailure(code: "post_failed", message: "a scroll event could not be created")
        }
        tag(event)
        event.post(tap: .cghidEventTap)
    }

    private func openApp(_ name: String) async throws {
        let url = URL(fileURLWithPath: "/Applications/\(name).app")
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw DesktopFailure(code: "app_not_found", message: "no app named \"\(name)\" in /Applications")
        }
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.activates = true
        do {
            try await NSWorkspace.shared.openApplication(at: url, configuration: configuration)
        } catch {
            throw DesktopFailure(code: "open_failed", message: "\"\(name)\" could not be opened")
        }
    }

    private func focusApp(_ name: String) throws {
        guard let app = NSWorkspace.shared.runningApplications.first(where: { $0.localizedName == name }) else {
            throw DesktopFailure(code: "app_not_running", message: "\"\(name)\" is not running")
        }
        guard app.activate() else {
            throw DesktopFailure(code: "focus_failed", message: "\"\(name)\" could not be brought forward")
        }
    }

    // MARK: Helpers

    private func tag(_ event: CGEvent) {
        event.setIntegerValueField(.eventSourceUserData, value: Self.ownTag)
    }

    private func string(_ params: [String: JSONValue], _ key: String) throws -> String {
        guard case .string(let value)? = params[key] else {
            throw DesktopFailure(code: "bad_request", message: "\(key) must be a string")
        }
        return value
    }

    private func integer(_ params: [String: JSONValue], _ key: String) throws -> Int {
        guard case .number(let value)? = params[key], value == value.rounded(), abs(value) < 1_000_000 else {
            throw DesktopFailure(code: "bad_request", message: "\(key) must be a whole number")
        }
        return Int(value)
    }

    private func appName(_ params: [String: JSONValue]) throws -> String {
        let name = try string(params, "app")
        guard !name.isEmpty, name.count <= 100, !name.contains("/"), !name.contains("..") else {
            throw DesktopFailure(code: "bad_request", message: "app name is not valid")
        }
        return name
    }

    /// US ANSI virtual key codes. Keys outside this table are refused.
    private static let keyCodes: [String: CGKeyCode] = [
        "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11,
        "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32, "i": 34, "p": 35,
        "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
        "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29,
        "return": 36, "tab": 48, "space": 49, "delete": 51, "escape": 53,
        "left": 123, "right": 124, "down": 125, "up": 126,
    ]
}

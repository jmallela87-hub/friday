// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Reads the frontmost app's accessibility tree. Every line comes from the OS. Missing information
// is reported as missing, never filled in. Traversal is capped in depth, count and queue size.
import AppKit
import ApplicationServices

struct AXFoundElement {
    let element: AXUIElement
    let role: String
    let title: String
    let value: String?
    let identifier: String?
}

@MainActor
final class AccessibilityObserver {
    static let maxElements = 60
    static let maxDepth = 8
    static let maxQueue = 2_000
    static let maxValueLength = 200
    static let maxMenuItems = 12

    private static let readableRoles: Set<String> = [
        "AXButton", "AXTextField", "AXTextArea", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
        "AXMenuItem", "AXMenuButton", "AXLink", "AXStaticText", "AXComboBox", "AXSlider",
        "AXTabGroup", "AXRadioGroup", "AXScrollArea", "AXTable", "AXOutline",
    ]
    private static let pressableRoles: Set<String> = [
        "AXButton", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuItem", "AXMenuButton", "AXLink",
    ]

    /// Readable text of the frontmost app: focused element, focused window contents, menu titles,
    /// and scroll areas. Throws `no_accessibility` without permission.
    func snapshot(processID: pid_t) throws -> String {
        let context = try appContext(processID: processID)
        var lines = ["Frontmost app: \(context.name)"]
        guard let window = context.window else {
            lines.append("Focused window: not available from this app.")
            return lines.joined(separator: "\n")
        }

        if let focusedValue = copy(context.app, kAXFocusedUIElementAttribute as CFString),
   CFGetTypeID(focusedValue) == AXUIElementGetTypeID() {
    let focused = focusedValue as! AXUIElement
            lines.append("Focused element: \(describe(focused))")
        } else {
            lines.append("Focused element: none reported.")
        }

        if let menus = menuTitles(context.app), !menus.isEmpty {
            lines.append("Menu bar: " + menus.prefix(Self.maxMenuItems).joined(separator: ", "))
        }

        let (found, scrollAreas) = traverse(window)
        lines.append("Elements (up to \(Self.maxElements)):")
        if found.isEmpty {
            lines.append("- none readable in the focused window")
        }
        for item in found {
            var parts = item.title.isEmpty ? item.role : "\(item.role): \(item.title)"
            if let value = item.value, !value.isEmpty { parts += " = \"\(value)\"" }
            if let id = item.identifier, !id.isEmpty { parts += " [id=\(id)]" }
            lines.append("- \(parts)")
        }
        if scrollAreas > 0 {
            lines.append("Scroll areas in focused window: \(scrollAreas)")
        }
        return lines.joined(separator: "\n")
    }

    /// The single pressable element whose title matches exactly (case-insensitive).
    /// Zero or several matches are refused: FRIDAY never guesses which one was meant.
    func uniquePressable(titled target: String, processID: pid_t) throws -> AXUIElement {
        let context = try appContext(processID: processID)
        guard let window = context.window else {
            throw DesktopFailure(code: "target_not_found", message: "the focused window is not readable")
        }
        let (found, _) = traverse(window)
        let matches = found.filter {
            Self.pressableRoles.contains($0.role) && $0.title.caseInsensitiveCompare(target) == .orderedSame
        }
        guard !matches.isEmpty else {
            throw DesktopFailure(code: "target_not_found", message: "no button or link is titled \"\(target)\"")
        }
        guard matches.count == 1 else {
            throw DesktopFailure(code: "target_ambiguous", message: "more than one element is titled \"\(target)\"")
        }
        return matches[0].element
    }

    // MARK: Context

    private struct AppContext {
        let name: String
        let app: AXUIElement
        let window: AXUIElement?
    }

    private func appContext(processID: pid_t) throws -> AppContext {
        guard AXIsProcessTrusted() else {
            throw DesktopFailure(code: "no_accessibility", message: "Accessibility permission is off for FRIDAY")
        }
        guard let running = NSRunningApplication(processIdentifier: processID) else {
            throw DesktopFailure(code: "no_frontmost_app", message: "the target app is no longer running")
        }
        let app = AXUIElementCreateApplication(processID)
        AXUIElementSetMessagingTimeout(app, 1.0)
        var value: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(app, kAXFocusedWindowAttribute as CFString, &value)
        let name = running.localizedName ?? "unknown app"
        switch status {
        case .success:
            guard let value, CFGetTypeID(value) == AXUIElementGetTypeID() else {
                return AppContext(name: name, app: app, window: nil)
            }
            return AppContext(name: name, app: app, window: (value as! AXUIElement))
        case .apiDisabled:
            throw DesktopFailure(code: "no_accessibility", message: "Accessibility permission is off for FRIDAY")
        default:
            // The app does not expose a focused window (some apps do not implement accessibility).
            return AppContext(name: name, app: app, window: nil)
        }
    }

    // MARK: Traversal

    /// Breadth-first, capped. Returns readable elements and how many scroll areas were seen.
    private func traverse(_ window: AXUIElement) -> ([AXFoundElement], Int) {
        var found: [AXFoundElement] = []
        var scrollAreas = 0
        var queue: [(AXUIElement, Int)] = [(window, 0)]
        var index = 0
        while index < queue.count, found.count < Self.maxElements {
            let (element, depth) = queue[index]
            index += 1
            let role = string(element, kAXRoleAttribute as CFString) ?? ""
            if role == "AXScrollArea" { scrollAreas += 1 }
            if Self.readableRoles.contains(role) {
                let title = [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute]
                    .compactMap { string(element, $0 as CFString) }
                    .first(where: { !$0.isEmpty }) ?? ""
                let value = string(element, kAXValueAttribute as CFString).map {
                    String($0.prefix(Self.maxValueLength))
                }
                let identifier = string(element, "AXIdentifier" as CFString)
                if !title.isEmpty || value != nil {
                    found.append(AXFoundElement(element: element, role: role, title: title,
                                                value: value, identifier: identifier))
                }
            }
            if depth < Self.maxDepth, queue.count < Self.maxQueue,
               let children = copy(element, kAXChildrenAttribute as CFString) as? [AXUIElement] {
                queue.append(contentsOf: children.map { ($0, depth + 1) })
            }
        }
        return (found, scrollAreas)
    }

    private func menuTitles(_ app: AXUIElement) -> [String]? {
        guard let barValue = copy(app, kAXMenuBarAttribute as CFString),
      CFGetTypeID(barValue) == AXUIElementGetTypeID(),
      let bar = Optional(barValue as! AXUIElement),
              let items = copy(bar, kAXChildrenAttribute as CFString) as? [AXUIElement] else {
            return nil
        }
        return items.compactMap { string($0, kAXTitleAttribute as CFString) }.filter { !$0.isEmpty }
    }

    private func describe(_ element: AXUIElement) -> String {
        let role = string(element, kAXRoleAttribute as CFString) ?? "element"
        let title = string(element, kAXTitleAttribute as CFString) ?? string(element, kAXDescriptionAttribute as CFString) ?? ""
        return title.isEmpty ? role : "\(role) '\(title)'"
    }

    private func copy(_ element: AXUIElement, _ attribute: CFString) -> CFTypeRef? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attribute, &value) == .success else { return nil }
        return value
    }

    private func string(_ element: AXUIElement, _ attribute: CFString) -> String? {
        copy(element, attribute) as? String
    }
}

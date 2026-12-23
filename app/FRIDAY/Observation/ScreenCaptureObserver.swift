// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Real screen capture with ScreenCaptureKit (macOS 14+ for SCScreenshotManager). Captures the
// frontmost app's window when one is found, otherwise the main display. Captures only when the
// engine asks for an observation; there is no continuous capture.
import AppKit
import CoreGraphics
import CryptoKit
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers

struct ScreenshotResult {
    let png: Data
    let width: Int
    let height: Int
    let capturedAt: Date
    /// "window" or "display".
    let source: String
    let sha256Hex: String
    /// Whether the pixels differ from the previous screenshot this observer took.
    let changed: Bool
}

@MainActor
final class ScreenCaptureObserver {
    /// Longest edge of the image sent to the engine. Keeps the payload small and the model input bounded.
    static let maxLongEdge: CGFloat = 1280
    private var lastDigest: String?

    /// Throws `screen_permission_denied` when Screen Recording is off, and `capture_failed` for
    /// any ScreenCaptureKit error. Never returns a placeholder image.
    func capture(frontmostPID: pid_t?) async throws -> ScreenshotResult {
        guard CGPreflightScreenCaptureAccess() else {
            throw DesktopFailure(code: "screen_permission_denied",
                                 message: "Screen Recording is off for FRIDAY in System Settings")
        }
        let content: SCShareableContent
        do {
            content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        } catch {
            throw DesktopFailure(code: "capture_failed", message: "the screen list could not be read")
        }

        let filter: SCContentFilter
        let source: String
        let size: CGSize
        if let pid = frontmostPID,
           let window = content.windows.first(where: {
               $0.owningApplication?.processID == pid && $0.isOnScreen && $0.windowLayer == 0
                   && $0.frame.width > 80 && $0.frame.height > 80
           }) {
            filter = SCContentFilter(desktopIndependentWindow: window)
            source = "window"
            size = window.frame.size
        } else if let display = content.displays.first {
            filter = SCContentFilter(display: display, excludingWindows: [])
            source = "display"
            size = CGSize(width: display.width, height: display.height)
        } else {
            throw DesktopFailure(code: "capture_failed", message: "no display is available to capture")
        }

        let scale = min(1, Self.maxLongEdge / max(size.width, size.height, 1))
        let configuration = SCStreamConfiguration()
        configuration.width = max(1, Int(size.width * scale))
        configuration.height = max(1, Int(size.height * scale))
        configuration.showsCursor = false

        let image: CGImage
        do {
            image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: configuration)
        } catch {
            throw DesktopFailure(code: "capture_failed", message: "the screenshot could not be taken")
        }
        guard let png = Self.pngData(image) else {
            throw DesktopFailure(code: "capture_failed", message: "the screenshot could not be encoded")
        }
        let digest = SHA256.hash(data: png).map { String(format: "%02x", $0) }.joined()
        let changed = digest != lastDigest
        lastDigest = digest
        return ScreenshotResult(png: png, width: image.width, height: image.height,
                                capturedAt: Date(), source: source, sha256Hex: digest, changed: changed)
    }

    static func pngData(_ image: CGImage) -> Data? {
        let data = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(data, UTType.png.identifier as CFString, 1, nil) else {
            return nil
        }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination) else { return nil }
        return data as Data
    }
}

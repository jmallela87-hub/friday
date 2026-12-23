// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// On-device speech recognition only. If the on-device model is not available, this refuses to start
// and says why. It never falls back to Apple's server recognition.
import AVFoundation
import Speech

@MainActor
final class SpeechRecognizer {
    enum Availability: Equatable {
        case ready
        case notDetermined
        case notAuthorized(String)
        case onDeviceUnavailable

        var message: String {
            switch self {
            case .ready: return "On-device recognition is ready."
            case .notDetermined: return "Speech recognition has not been allowed yet."
            case .notAuthorized(let detail): return detail
            case .onDeviceUnavailable: return "This Mac cannot recognise speech on the device, so FRIDAY will not listen."
            }
        }
    }

    /// Callbacks arrive on the main actor. `isFinal` marks a completed utterance.
    var onTranscript: ((String, Bool) -> Void)?
    var onError: ((String) -> Void)?

    private let recognizer: SFSpeechRecognizer?
    private var task: SFSpeechRecognitionTask?
    private let requestBox = RequestBox()

    init(locale: Locale = Locale(identifier: "en-US")) {
        recognizer = SFSpeechRecognizer(locale: locale)
    }

    var availability: Availability {
        switch SFSpeechRecognizer.authorizationStatus() {
        case .notDetermined: return .notDetermined
        case .denied: return .notAuthorized("Speech recognition is off for FRIDAY in System Settings.")
        case .restricted: return .notAuthorized("Speech recognition is restricted on this Mac.")
        case .authorized:
            guard let recognizer, recognizer.isAvailable else {
                return .notAuthorized("Speech recognition is not available for this language right now.")
            }
            return recognizer.supportsOnDeviceRecognition ? .ready : .onDeviceUnavailable
        @unknown default: return .notAuthorized("Speech recognition status is unknown.")
        }
    }

    func requestAuthorization() async -> Availability {
        if SFSpeechRecognizer.authorizationStatus() == .notDetermined {
            _ = await withCheckedContinuation { (continuation: CheckedContinuation<SFSpeechRecognizerAuthorizationStatus, Never>) in
                SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
            }
        }
        return availability
    }

    /// Starts an on-device recognition task. Refuses unless on-device recognition is ready.
    func begin() throws {
        guard availability == .ready, let recognizer else {
            throw RecognizerError.notReady(availability.message)
        }
        task?.cancel()
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = true   // never server recognition
        request.shouldReportPartialResults = true
        request.taskHint = .dictation
        requestBox.set(request)
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            // Recognition callbacks arrive on a background queue: hop to the main actor.
            let text = result?.bestTranscription.formattedString
            let isFinal = result?.isFinal ?? false
            let failure = error?.localizedDescription
            Task { @MainActor in
                guard let self else { return }
                if let text { self.onTranscript?(text, isFinal) }
                if let failure { self.onError?(failure) }
            }
        }
    }

    /// Called from the audio thread. Safe to call while a task is starting or ending.
    nonisolated func append(_ buffer: AVAudioPCMBuffer) {
        requestBox.append(buffer)
    }

    func end() {
        requestBox.finish()
        task?.cancel()
        task = nil
    }

    enum RecognizerError: LocalizedError {
        case notReady(String)
        var errorDescription: String? {
            switch self {
            case .notReady(let message): return message
            }
        }
    }
}

/// Thread-safe holder for the current recognition request. The audio thread appends while the
/// main actor starts and ends requests.
final class RequestBox: @unchecked Sendable {
    private let lock = NSLock()
    private var request: SFSpeechAudioBufferRecognitionRequest?

    func set(_ new: SFSpeechAudioBufferRecognitionRequest?) {
        lock.lock(); defer { lock.unlock() }
        request?.endAudio()
        request = new
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        lock.lock(); defer { lock.unlock() }
        request?.append(buffer)
    }

    func finish() {
        set(nil)
    }
}

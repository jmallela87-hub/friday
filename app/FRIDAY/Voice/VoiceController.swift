// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Voice pipeline: microphone (AudioCapture) → on-device recognition (SpeechRecognizer) → wake phrase
// (WakeWordProvider) → command routing (VoiceCommandRouter) → engine (AgentBridge) → outcome spoken
// back (Speaker). Every stage reports failures to `notice`; none fails silently.
import AVFoundation
import Observation

@MainActor
@Observable
final class VoiceController {
    enum Mode: Equatable {
        case off
        /// Listening for the wake phrase only.
        case listening
        /// Wake phrase heard; waiting for the request.
        case awake
        /// Speaking. Only "stop" is accepted, so FRIDAY does not act on its own voice.
        case speaking
        /// Cannot listen. The reason is shown to the user.
        case unavailable(String)
    }

    /// How long FRIDAY waits for a request after the wake phrase.
    static let awakeSeconds: Double = 8
    static let maxRecognitionRestarts = 3

    private(set) var mode: Mode = .off
    /// Input level 0...1 from the real microphone buffers. Zero while off.
    private(set) var level: Double = 0
    private(set) var lastHeard: String = ""
    private(set) var notice: String?

    @ObservationIgnored private let capture = AudioCapture()
    @ObservationIgnored private let recognizer = SpeechRecognizer()
    @ObservationIgnored private let wake: WakeWordProvider = TextWakePhraseProvider()
    @ObservationIgnored private let speaker = Speaker()
    @ObservationIgnored private let settings: AppSettings
    @ObservationIgnored private let bridge: AgentBridge
    @ObservationIgnored private let state: TaskStateManager
    @ObservationIgnored private var awakeTimer: Task<Void, Never>?
    @ObservationIgnored private var restartAttempts = 0
    @ObservationIgnored private var lastLevelUpdate = Date.distantPast
    @ObservationIgnored private var running = false

    init(settings: AppSettings, bridge: AgentBridge, state: TaskStateManager) {
        self.settings = settings
        self.bridge = bridge
        self.state = state
        speaker.onFinish = { [weak self] in self?.speechEnded() }
    }

    /// Asks for the needed permissions, then starts capture and recognition. Refuses without
    /// on-device recognition rather than falling back to a server.
    func start() async {
        guard !running else { return }
        let recognition = await recognizer.requestAuthorization()
        guard recognition == .ready else {
            mode = .unavailable(recognition.message)
            notice = recognition.message
            return
        }
        guard await microphoneAllowed() else {
            let message = "Microphone access is off for FRIDAY. Allow it in System Settings, then try again."
            mode = .unavailable(message)
            notice = message
            return
        }
        recognizer.onTranscript = { [weak self] text, isFinal in self?.heard(text, isFinal: isFinal) }
        recognizer.onError = { [weak self] message in self?.recognitionFailed(message) }
        let sink = recognizer
        do {
            try capture.start { buffer, level in
                sink.append(buffer)
                Task { @MainActor [weak self] in self?.updateLevel(level) }
            }
            try recognizer.begin()
        } catch {
            capture.stop()
            mode = .unavailable(error.localizedDescription)
            notice = error.localizedDescription
            return
        }
        running = true
        restartAttempts = 0
        mode = .listening
        notice = nil
    }

    func stop() {
        running = false
        awakeTimer?.cancel()
        awakeTimer = nil
        speaker.stop()
        capture.stop()
        recognizer.end()
        level = 0
        mode = .off
    }

    /// Asks macOS for speech recognition permission. Setup uses this so the user never has to
    /// find the right pane by hand first.
    func requestSpeechAuthorization() async -> SpeechRecognizer.Availability {
        await recognizer.requestAuthorization()
    }

    /// Speaks the outcome of a finished task. Silent when voice is off.
    func taskFinished(status: EngineTaskStatus, summary: String?, detail: String?, failure: FailureKind?) {
        guard running else { return }
        let text: String
        switch status {
        case .done: text = (summary?.isEmpty == false) ? summary! : "Done."
        case .cancelled: text = "Cancelled."
        case .stopped: text = "Stopped. \(detail ?? "")"
        case .blocked: text = "Blocked. \(detail ?? "")"
        case .failed: text = "I could not finish. \(detail ?? "")"
        case .running, .thinking: return
        }
        speak(text)
    }

    // MARK: Input

    private func heard(_ text: String, isFinal: Bool) {
        guard running, isFinal else { return }
        restartAttempts = 0
        lastHeard = text
        restartRecognitionForNextUtterance()

        if mode == .speaking {
            // Only "stop" may interrupt FRIDAY. Everything else during speech is dropped.
            if case .control(.cancel) = VoiceCommandRouter.route(text, taskActive: state.isTaskActive,
                                                                confirmationPending: state.pendingConfirmation != nil) {
                speaker.stop()
                dispatch(text)
            }
            return
        }
        if isEcho(text) { return }

        switch mode {
        case .listening:
            guard let rest = wake.remainder(after: text) else { return }
            if rest.isEmpty {
                becomeAwake()
            } else {
                dispatch(rest)
            }
        case .awake:
            awakeTimer?.cancel()
            mode = .listening
            dispatch(wake.remainder(after: text) ?? text)
        default:
            return
        }
    }

    private func becomeAwake() {
        mode = .awake
        notice = "Listening for your request."
        awakeTimer?.cancel()
        awakeTimer = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(Self.awakeSeconds))
            guard let self, self.mode == .awake else { return }
            self.mode = .listening
            self.notice = nil
        }
    }

    private func dispatch(_ text: String) {
        let intent = VoiceCommandRouter.route(text, taskActive: state.isTaskActive,
                                              confirmationPending: state.pendingConfirmation != nil)
        switch intent {
        case .control(let word):
            run { try await self.bridge.control(word) }
        case .startTask(let goal):
            run { try await self.bridge.startTask(goal: goal) }
        case .refused(let say):
            notice = say
            speak(say)
        }
    }

    private func run(_ operation: @escaping () async throws -> Void) {
        Task { @MainActor in
            do {
                try await operation()
            } catch {
                notice = error.localizedDescription
                speak(error.localizedDescription)
            }
        }
    }

    /// Restarts recognition after each completed utterance, so listening continues. Audio that
    /// arrives during the restart gap is not recognised; this is a known limit.
    private func restartRecognitionForNextUtterance() {
        recognizer.end()
        do {
            try recognizer.begin()
        } catch {
            recognitionFailed(error.localizedDescription)
        }
    }

    /// Recognition errors are reported, then retried a few times before voice stops.
    private func recognitionFailed(_ message: String) {
        guard running else { return }
        restartAttempts += 1
        if restartAttempts > Self.maxRecognitionRestarts {
            stop()
            mode = .unavailable("Speech recognition stopped repeatedly: \(message)")
            notice = mode == .off ? nil : "Speech recognition stopped: \(message)"
            return
        }
        notice = "Speech recognition had a problem (\(message)). Retrying."
        Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(1))
            guard let self, self.running else { return }
            try? self.recognizer.begin()
        }
    }

    // MARK: Output

    private func speak(_ text: String) {
        guard running else { return }
        mode = .speaking
        speaker.speak(text, voiceIdentifier: settings.voiceIdentifier)
    }

    private func speechEnded() {
        guard running, mode == .speaking else { return }
        mode = .listening
    }

    private func updateLevel(_ value: Double) {
        let now = Date()
        guard now.timeIntervalSince(lastLevelUpdate) >= 0.05 else { return }
        lastLevelUpdate = now
        level = value
    }

    /// True when the transcript is mostly FRIDAY's own recent speech coming back through the microphone.
    private func isEcho(_ text: String) -> Bool {
        let heard = TextWakePhraseProvider.normalise(text)
        guard heard.count >= 3 else { return false }
        let spoken = Set(TextWakePhraseProvider.normalise(speaker.recentlySpoken))
        guard !spoken.isEmpty else { return false }
        let matched = heard.filter { spoken.contains($0) }.count
        return Double(matched) / Double(heard.count) >= 0.6
    }

    private func microphoneAllowed() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return true
        case .notDetermined: return await AVCaptureDevice.requestAccess(for: .audio)
        default: return false
        }
    }
}

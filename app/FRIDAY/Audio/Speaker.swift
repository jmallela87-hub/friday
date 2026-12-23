// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Speaks with AVSpeechSynthesizer (system voices). The Python Piper path is not used: its license
// (GPL-3.0-or-later for piper-tts) is an open decision recorded in NOTICE.md.
import AVFoundation

@MainActor
final class Speaker: NSObject, AVSpeechSynthesizerDelegate {
    static let maxCharacters = 500

    private(set) var isSpeaking = false
    /// Called when speech ends, finishes or is cancelled. Used to re-open the microphone.
    var onFinish: (() -> Void)?

    private let synthesizer = AVSpeechSynthesizer()
    private var lastSpoken = ""

    override init() {
        super.init()
        synthesizer.delegate = self
    }

    /// The text most recently spoken, so the controller can ignore its own voice coming back.
    var recentlySpoken: String { lastSpoken }

    func speak(_ text: String, voiceIdentifier: String?) {
        let cleaned = String(text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(Self.maxCharacters))
        guard !cleaned.isEmpty else { return }
        let utterance = AVSpeechUtterance(string: cleaned)
        if let identifier = voiceIdentifier, !identifier.isEmpty,
           let voice = AVSpeechSynthesisVoice(identifier: identifier) {
            utterance.voice = voice
        }
        lastSpoken = cleaned
        isSpeaking = true
        synthesizer.speak(utterance)
    }

    func stop() {
        guard synthesizer.isSpeaking else { return }
        synthesizer.stopSpeaking(at: .immediate)
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in self.ended() }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        Task { @MainActor in self.ended() }
    }

    private func ended() {
        isSpeaking = false
        onFinish?()
    }
}

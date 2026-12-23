// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Pure routing from a recognised utterance to one action. The engine and the app both still
// enforce policy; this only decides what the user meant.
import Foundation

enum VoiceIntent: Equatable {
    case control(ControlWord)
    case startTask(goal: String)
    /// Nothing is sent to the engine. `say` is spoken back to the user.
    case refused(say: String)
}

enum VoiceCommandRouter {
    static let maxGoalLength = 500

    /// `taskActive` and `confirmationPending` come from the app's real state, not from guesses.
    static func route(_ utterance: String, taskActive: Bool, confirmationPending: Bool) -> VoiceIntent {
        let words = TextWakePhraseProvider.normalise(utterance)
        let phrase = words.joined(separator: " ")
        guard !phrase.isEmpty else { return .refused(say: "I did not catch that.") }

        switch phrase {
        case "stop", "cancel", "stop that", "cancel that", "stop friday", "cancel the task":
            guard taskActive else { return .refused(say: "No task is running.") }
            return .control(.cancel)
        case "pause", "pause that":
            guard taskActive else { return .refused(say: "No task is running.") }
            return .control(.pause)
        case "resume", "continue", "carry on":
            guard taskActive else { return .refused(say: "No task is paused.") }
            return .control(.resume)
        case "yes", "yes please", "confirm", "allow", "allow it", "go ahead":
            guard confirmationPending else { return .refused(say: "Nothing is waiting for a yes or no.") }
            return .control(.confirm)
        case "no", "deny", "refuse", "do not":
            guard confirmationPending else { return .refused(say: "Nothing is waiting for a yes or no.") }
            return .control(.deny)
        case "sleep", "go to sleep", "disable friday", "repeat", "repeat that":
            return .refused(say: "I cannot do that yet.")
        default:
            break
        }

        if confirmationPending {
            return .refused(say: "Say yes or no to the request on screen.")
        }
        if taskActive {
            return .refused(say: "A task is running. Say stop, pause, or resume.")
        }
        let goal = utterance.trimmingCharacters(in: .whitespacesAndNewlines)
        guard goal.count <= maxGoalLength else {
            return .refused(say: "That request is too long. Please shorten it.")
        }
        return .startTask(goal: goal)
    }
}

// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
import Foundation

/// Decides whether a transcript opens with the wake phrase. Implementations must say honestly what
/// they detect. There is no acoustic "Hey Friday" model in this build.
protocol WakeWordProvider {
    /// Returns the words that follow the wake phrase ("" when nothing follows), or nil if the
    /// transcript does not start with it.
    func remainder(after transcript: String) -> String?
}

/// Matches the wake phrase in on-device transcripts. This is text matching on speech recognition
/// output, not an acoustic keyword spotter. It can miss the phrase and it can match speech that
/// merely sounds similar, so it is labelled "approximate" in Settings.
struct TextWakePhraseProvider: WakeWordProvider {
    /// Accepted spellings the recogniser commonly produces, already normalised.
    static let phrases: [[String]] = [
        ["hey", "friday"],
        ["hey", "fri", "day"],
        ["hey", "fryday"],
    ]

    func remainder(after transcript: String) -> String? {
        let words = Self.normalise(transcript)
        for phrase in Self.phrases where words.count >= phrase.count {
            if Array(words.prefix(phrase.count)) == phrase {
                return words.dropFirst(phrase.count).joined(separator: " ")
            }
        }
        return nil
    }

    /// Lowercase words with punctuation removed.
    static func normalise(_ text: String) -> [String] {
        text.lowercased()
            .components(separatedBy: CharacterSet.alphanumerics.inverted)
            .filter { !$0.isEmpty }
    }
}

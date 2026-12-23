import AVFoundation
import SwiftUI

struct VoiceSettings: View {
    @Environment(AppModel.self) private var model

    private var microphones: [AVCaptureDevice] {
        AVCaptureDevice.DiscoverySession(deviceTypes: [.microphone], mediaType: .audio, position: .unspecified).devices
    }

    private var wakeStatus: String {
        switch model.voice.mode {
        case .off: return "Off"
        case .listening: return "Listening for the phrase"
        case .awake: return "Heard it, waiting for your request"
        case .speaking: return "Speaking"
        case .unavailable(let reason): return reason
        }
    }

    private var englishVoices: [AVSpeechSynthesisVoice] {
        AVSpeechSynthesisVoice.speechVoices()
            .filter { $0.language.hasPrefix("en") }
            .sorted { $0.name < $1.name }
    }

    var body: some View {
        @Bindable var settings = model.settings

        Section {
            Toggle("Listen for “Hey Friday”", isOn: Binding(
                get: { model.settings.wakeWordEnabled },
                set: { model.setWakeWord($0) }
            ))
            LabeledContent("Status", value: wakeStatus)
        } header: {
            Text("Wake Word")
        } footer: {
            Text("Approximate. FRIDAY matches the phrase in on-device speech text, so it can miss it or react to similar speech. It is not a trained keyword model. Nothing is sent to a server for recognition.")
        }

        Section {
            Picker("Input device", selection: $settings.microphoneID) {
                Text("System default").tag("")
                ForEach(microphones, id: \.uniqueID) { device in
                    Text(device.localizedName).tag(device.uniqueID)
                }
            }
        } header: {
            Text("Microphone")
        } footer: {
            Text("Device selection is not applied yet. FRIDAY uses the system input device.")
        }

        Section {
            Picker("Voice", selection: $settings.voiceIdentifier) {
                Text("System default").tag("")
                ForEach(englishVoices, id: \.identifier) { voice in
                    Text("\(voice.name) (\(voice.language))").tag(voice.identifier)
                }
            }
            Button("Preview Voice") {
                SpeechPreview.speak(voiceIdentifier: settings.voiceIdentifier)
            }
        } header: {
            Text("Speech Output")
        } footer: {
            Text("FRIDAY speaks task results and refusals with this voice while voice is on.")
        }

        Section {
            LabeledContent("On-device recognition", value: SpeechRecognizer().availability.message)
        } header: {
            Text("Speech Recognition")
        } footer: {
            Text("FRIDAY never uses server-side recognition. If the on-device model is missing, it refuses to listen.")
        }
    }
}

/// Keeps the synthesiser alive while it speaks.
@MainActor
private enum SpeechPreview {
    private static let synthesiser = AVSpeechSynthesizer()

    static func speak(voiceIdentifier: String) {
        let utterance = AVSpeechUtterance(string: "This is FRIDAY's voice.")
        if !voiceIdentifier.isEmpty, let voice = AVSpeechSynthesisVoice(identifier: voiceIdentifier) {
            utterance.voice = voice
        }
        synthesiser.speak(utterance)
    }
}

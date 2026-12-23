// UNVERIFIED: written without a Mac or Xcode. Never compiled or run.
// Microphone capture with a tap on the input node. Delivers native-format PCM buffers to a sink on
// the audio thread, with a 0...1 input level. Recovers after device changes and system wake.
import AppKit
import AVFoundation

enum AudioCaptureError: LocalizedError {
    case noInput
    case engineFailed(String)

    var errorDescription: String? {
        switch self {
        case .noInput: return "No microphone input is available."
        case .engineFailed(let detail): return "The microphone could not start: \(detail)"
        }
    }
}

final class AudioCapture {
    /// Called on the audio thread. Do not touch UI or engine state here.
    typealias Sink = (AVAudioPCMBuffer, Double) -> Void

    private let engine = AVAudioEngine()
    private var sink: Sink?
    private var observers: [NSObjectProtocol] = []
    private(set) var isRunning = false

    func start(sink: @escaping Sink) throws {
        self.sink = sink
        try install()
        if observers.isEmpty {
            observers.append(NotificationCenter.default.addObserver(
                forName: .AVAudioEngineConfigurationChange, object: engine, queue: .main
            ) { [weak self] _ in self?.reinstall() })
            observers.append(NSWorkspace.shared.notificationCenter.addObserver(
                forName: NSWorkspace.didWakeNotification, object: nil, queue: .main
            ) { [weak self] _ in self?.reinstall() })
        }
    }

    func stop() {
        for observer in observers {
            NotificationCenter.default.removeObserver(observer)
            NSWorkspace.shared.notificationCenter.removeObserver(observer)
        }
        observers.removeAll()
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        isRunning = false
        sink = nil
    }

    private func install() throws {
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else { throw AudioCaptureError.noInput }
        input.removeTap(onBus: 0)
        let deliver = sink
        input.installTap(onBus: 0, bufferSize: 2_048, format: format) { buffer, _ in
            deliver?(buffer, Self.level(of: buffer))
        }
        engine.prepare()
        do {
            try engine.start()
            isRunning = true
        } catch {
            isRunning = false
            throw AudioCaptureError.engineFailed(error.localizedDescription)
        }
    }

    /// Restarts capture after a device or sleep change. Failure leaves `isRunning` false, which the
    /// controller reports to the user instead of pretending to listen.
    private func reinstall() {
        guard sink != nil else { return }
        engine.stop()
        isRunning = false
        try? install()
    }

    /// Root-mean-square level, scaled to 0...1. Reads float or int16 channel data.
    static func level(of buffer: AVAudioPCMBuffer) -> Double {
        let frames = Int(buffer.frameLength)
        guard frames > 0 else { return 0 }
        var sum = 0.0
        if let channels = buffer.floatChannelData {
            let samples = channels[0]
            for i in 0..<frames { sum += Double(samples[i] * samples[i]) }
        } else if let channels = buffer.int16ChannelData {
            let samples = channels[0]
            for i in 0..<frames {
                let v = Double(samples[i]) / Double(Int16.max)
                sum += v * v
            }
        } else {
            return 0
        }
        let rms = (sum / Double(frames)).squareRoot()
        return min(1, rms * 4)
    }
}

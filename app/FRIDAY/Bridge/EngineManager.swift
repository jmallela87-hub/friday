import Foundation
import Observation

/// Owns the Python engine child process: start, stdin writes, stdout line splitting,
/// stderr diagnostics, and shutdown. It knows nothing about the protocol meaning.
@MainActor
@Observable
final class EngineManager {
    enum LifeState: Equatable {
        case stopped
        case starting
        case running
        case failed(String)
    }

    private(set) var lifeState: LifeState = .stopped
    /// Last lines of engine stderr, for the About and error screens.
    private(set) var diagnostics: [String] = []

    @ObservationIgnored private var process: Process?
    @ObservationIgnored private var stdin: FileHandle?
    @ObservationIgnored private var outputBuffer = Data()
    @ObservationIgnored private var stopRequested = false

    /// Called on the main actor for each complete stdout line.
    @ObservationIgnored var onLine: ((Data) -> Void)?
    /// Called when the process ends (exit status).
    @ObservationIgnored var onExit: ((Int32) -> Void)?

    /// `arguments` are passed to `python -m friday_engine.bridge` after the module name.
    func start(pythonPath: String, workingDirectory: URL, arguments: [String] = []) {
        guard process == nil else { return }
        guard FileManager.default.isExecutableFile(atPath: pythonPath) else {
            lifeState = .failed("Python not found at \(pythonPath). Set it in Settings › Agent.")
            return
        }
        let packageInit = workingDirectory.appendingPathComponent("friday_engine/__init__.py")
        guard FileManager.default.fileExists(atPath: packageInit.path) else {
            lifeState = .failed("The friday_engine package is missing from \(workingDirectory.path).")
            return
        }

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonPath)
        proc.arguments = ["-m", "friday_engine.bridge"] + arguments
        proc.currentDirectoryURL = workingDirectory
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc.environment = env

        let inPipe = Pipe(), outPipe = Pipe(), errPipe = Pipe()
        proc.standardInput = inPipe
        proc.standardOutput = outPipe
        proc.standardError = errPipe

        outPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let chunk = handle.availableData
            Task { @MainActor [weak self] in self?.receive(chunk) }
        }
        errPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let chunk = handle.availableData
            guard !chunk.isEmpty, let text = String(data: chunk, encoding: .utf8) else { return }
            Task { @MainActor [weak self] in self?.appendDiagnostics(text) }
        }
        proc.terminationHandler = { [weak self] finished in
            let status = finished.terminationStatus
            Task { @MainActor [weak self] in self?.processEnded(status: status) }
        }

        do {
            try proc.run()
        } catch {
            lifeState = .failed("The engine could not start: \(error.localizedDescription)")
            return
        }
        process = proc
        stdin = inPipe.fileHandleForWriting
        stopRequested = false
        lifeState = .starting
    }

    /// Ask the engine to shut down, then terminate it if it does not exit in time.
    func stop() {
        guard let proc = process else { return }
        stopRequested = true
        send(line: #"{"id":"shutdown","type":"shutdown"}"#)
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(2))
            await MainActor.run {
                if let self, self.process === proc, proc.isRunning { proc.terminate() }
            }
        }
    }

    func markRunning() {
        if lifeState == .starting { lifeState = .running }
    }

    func send(_ data: Data) -> Bool {
        guard let stdin else { return false }
        do {
            try stdin.write(contentsOf: data + Data([0x0A]))
            return true
        } catch {
            return false
        }
    }

    func send(line: String) {
        _ = send(Data(line.utf8))
    }

    private func receive(_ chunk: Data) {
        guard !chunk.isEmpty else { return } // EOF; processEnded handles the exit
        outputBuffer.append(chunk)
        while let newline = outputBuffer.firstIndex(of: 0x0A) {
            let line = outputBuffer[outputBuffer.startIndex..<newline]
            outputBuffer.removeSubrange(outputBuffer.startIndex...newline)
            if !line.isEmpty { onLine?(Data(line)) }
        }
    }

    private func appendDiagnostics(_ text: String) {
        for line in text.split(separator: "\n") {
            diagnostics.append(String(line))
        }
        if diagnostics.count > 200 { diagnostics.removeFirst(diagnostics.count - 200) }
    }

    private func processEnded(status: Int32) {
        process?.standardOutput = nil
        process = nil
        stdin = nil
        outputBuffer.removeAll()
        onExit?(status)
        if stopRequested || status == 0 {
            lifeState = .stopped
        } else {
            let last = diagnostics.last.map { " Last message: \($0)" } ?? ""
            lifeState = .failed("The engine exited with status \(status).\(last)")
        }
    }
}

private extension Data {
    static func + (lhs: Data, rhs: Data) -> Data {
        var out = lhs
        out.append(rhs)
        return out
    }
}

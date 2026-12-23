import SwiftUI

struct AboutSettings: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Section {
            LabeledContent("Version", value: appVersion)
            LabeledContent("Engine", value: engineText)
        } header: {
            Text("FRIDAY")
        }

        Section {
            LabeledContent("macOS", value: ProcessInfo.processInfo.operatingSystemVersionString)
            LabeledContent("Memory", value: ByteCountFormatter.string(
                fromByteCount: Int64(ProcessInfo.processInfo.physicalMemory), countStyle: .memory))
        } header: {
            Text("System")
        }

        Section {
            Text("No update channel is configured in this build, so FRIDAY cannot check for updates.")
                .foregroundStyle(.secondary)
        } header: {
            Text("Updates")
        }

        Section {
            if model.engine.diagnostics.isEmpty {
                Text("No engine messages.").foregroundStyle(.secondary)
            } else {
                ForEach(Array(model.engine.diagnostics.suffix(5).enumerated()), id: \.offset) { _, line in
                    Text(line).font(.caption.monospaced()).lineLimit(2)
                }
            }
        } header: {
            Text("Recent Engine Messages")
        }
    }

    private var appVersion: String {
        let short = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
        let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?"
        return "\(short) (\(build))"
    }

    private var engineText: String {
        switch model.engine.lifeState {
        case .stopped: return "Stopped"
        case .starting: return "Starting"
        case .running: return "Running"
        case .failed(let message): return message
        }
    }
}

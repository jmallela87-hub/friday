import SwiftUI

struct ModelSettings: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var settings = model.settings

        Section {
            TextField("Address", text: $settings.ollamaURL)
                .textFieldStyle(.roundedBorder)
                .autocorrectionDisabled()
            LabeledContent("Status") {
                statusText
            }
            Button("Test Connection") {
                Task { await model.ollama.testConnection(baseURL: model.settings.ollamaURL) }
            }
        } header: {
            Text("Ollama")
        } footer: {
            Text("FRIDAY reads the list of installed models from your local Ollama server. No model is sent anything in this version.")
        }

        Section {
            if model.ollama.models.isEmpty {
                Text("No models found. Test the connection, or install a model with Ollama.")
                    .foregroundStyle(.secondary)
            } else {
                Picker("Active model", selection: $settings.selectedModel) {
                    Text("None").tag("")
                    ForEach(model.ollama.models) { m in
                        Text(m.name).tag(m.name)
                    }
                }
                ForEach(model.ollama.models) { m in
                    LabeledContent(m.name) {
                        Text(size(m.size)).foregroundStyle(.secondary)
                    }
                }
            }
        } header: {
            Text("Installed Models")
        } footer: {
            Text("The chosen model is passed to the engine when it starts. Changing it takes effect after the engine restarts.")
        }
        .task { await model.ollama.testConnection(baseURL: model.settings.ollamaURL) }
    }

    @ViewBuilder
    private var statusText: some View {
        switch model.ollama.status {
        case .unknown:
            Text("Not tested").foregroundStyle(.secondary)
        case .checking:
            ProgressView().controlSize(.small)
        case .connected(let count):
            Text("Connected · \(count) model\(count == 1 ? "" : "s")").foregroundStyle(.green)
        case .unreachable(let message):
            Text(message).foregroundStyle(.red).multilineTextAlignment(.trailing)
        }
    }

    private func size(_ bytes: Int64?) -> String {
        guard let bytes else { return "" }
        return ByteCountFormatter.string(fromByteCount: bytes, countStyle: .file)
    }
}

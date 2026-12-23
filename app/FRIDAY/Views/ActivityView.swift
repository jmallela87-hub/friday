import SwiftUI

/// Task history, from the on-disk store. Records appear when the engine reports a task.
struct ActivityView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Group {
            if model.history.records.isEmpty {
                ContentUnavailableView(
                    "No tasks yet",
                    systemImage: "clock",
                    description: Text("Tasks appear here after FRIDAY runs them.")
                )
            } else {
                List(model.history.records) { record in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(record.goal.isEmpty ? "Untitled task" : record.goal)
                                .font(.headline)
                                .lineLimit(2)
                            Spacer()
                            Text(record.status.capitalized)
                                .font(.caption.weight(.medium))
                                .foregroundStyle(.secondary)
                        }
                        Text(detailLine(record))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 3)
                }
            }
        }
        .navigationTitle("Activity")
        .toolbar {
            ToolbarItem {
                Button("Clear History", role: .destructive) {
                    model.history.clear()
                }
                .disabled(model.history.records.isEmpty)
            }
        }
    }

    private func detailLine(_ record: TaskRecord) -> String {
        let date = record.startedAt.formatted(date: .abbreviated, time: .shortened)
        let steps = record.steps == 1 ? "1 step" : "\(record.steps) steps"
        let detail = record.detail.isEmpty ? "" : " · \(record.detail)"
        return "\(date) · \(steps)\(detail)"
    }
}

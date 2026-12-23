import Foundation
import Observation

struct TaskRecord: Codable, Identifiable, Equatable {
    var id: UUID
    var taskID: String
    var goal: String
    var status: String
    var detail: String
    var summary: String
    var steps: Int
    var startedAt: Date
    var endedAt: Date?
}

/// Task history on disk, under Application Support, pruned to the retention setting.
@MainActor
@Observable
final class TaskHistoryStore {
    private(set) var records: [TaskRecord] = []
    private(set) var retentionDays: Int?
    private let fileURL: URL

    init(retentionDays: Int?, fileURL: URL? = nil) {
        self.retentionDays = retentionDays
        self.fileURL = fileURL ?? TaskHistoryStore.defaultFileURL()
        load()
        prune()
    }

    static func defaultFileURL() -> URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/Application Support")
        return base.appendingPathComponent("FRIDAY", isDirectory: true).appendingPathComponent("history.json")
    }

    func setRetention(days: Int?) {
        retentionDays = days
        prune()
    }

    @discardableResult
    func begin(taskID: String, goal: String) -> TaskRecord {
        let record = TaskRecord(id: UUID(), taskID: taskID, goal: goal, status: "running", detail: "",
                                summary: "", steps: 0, startedAt: Date(), endedAt: nil)
        records.insert(record, at: 0)
        save()
        return record
    }

    func record(forTask taskID: String) -> TaskRecord? {
        records.first { $0.taskID == taskID && $0.endedAt == nil }
    }

    func finish(recordID: UUID, status: String, detail: String, summary: String, steps: Int) {
        guard let index = records.firstIndex(where: { $0.id == recordID }) else { return }
        records[index].status = status
        records[index].detail = detail
        records[index].summary = summary
        records[index].steps = steps
        records[index].endedAt = Date()
        save()
    }

    func clear() {
        records.removeAll()
        save()
    }

    func prune() {
        guard let days = retentionDays else { return }
        let cutoff = Date().addingTimeInterval(-Double(days) * 86_400)
        let before = records.count
        records.removeAll { $0.startedAt < cutoff }
        if records.count != before { save() }
    }

    private func load() {
        guard let data = try? Data(contentsOf: fileURL) else { return }
        records = (try? JSONDecoder.iso.decode([TaskRecord].self, from: data)) ?? []
    }

    private func save() {
        do {
            try FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(),
                                                    withIntermediateDirectories: true)
            let data = try JSONEncoder.iso.encode(records)
            try data.write(to: fileURL, options: .atomic)
        } catch {
            // Saving history is best effort. The in-memory list still works.
        }
    }
}

private extension JSONEncoder {
    static let iso: JSONEncoder = {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .iso8601
        return e
    }()
}

private extension JSONDecoder {
    static let iso: JSONDecoder = {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        return d
    }()
}

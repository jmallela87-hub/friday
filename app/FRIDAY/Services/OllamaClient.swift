import Foundation
import Observation

struct OllamaModel: Decodable, Identifiable, Equatable {
    let name: String
    let size: Int64?
    var id: String { name }
}

private struct OllamaTagsResponse: Decodable {
    let models: [OllamaModel]
}

/// Talks to a local Ollama server over its HTTP API. Used for the connection test and model list.
@MainActor
@Observable
final class OllamaClient {
    enum Status: Equatable {
        case unknown
        case checking
        case connected(modelCount: Int)
        case unreachable(String)
    }

    private(set) var status: Status = .unknown
    private(set) var models: [OllamaModel] = []

    private let session: URLSession

    init(session: URLSession = .shared) {
        self.session = session
    }

    /// GET /api/tags. Reports the real result, including failure.
    func testConnection(baseURL: String) async {
        status = .checking
        guard let url = URL(string: baseURL.trimmingCharacters(in: .whitespacesAndNewlines))?
            .appendingPathComponent("api/tags") else {
            status = .unreachable("The Ollama address is not a valid URL.")
            models = []
            return
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 3
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
                status = .unreachable("Ollama answered with an error.")
                models = []
                return
            }
            let decoded = try JSONDecoder().decode(OllamaTagsResponse.self, from: data)
            models = decoded.models.sorted { $0.name < $1.name }
            status = .connected(modelCount: models.count)
        } catch {
            status = .unreachable("Ollama is not running at this address.")
            models = []
        }
    }
}

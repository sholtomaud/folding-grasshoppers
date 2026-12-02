import Foundation
import Observation

// The project list (#36). Project folders are the source of truth; the engine keeps an index built
// from them (rebuilt when a file changes or the index is deleted). The app only reads the list and
// never writes to the index: every change goes to the project's files.

public struct ProjectSummary: Codable, Equatable, Sendable, Identifiable {
    public var name: String
    public var folder: String
    public var status: String
    public var client: String?
    public var total: Double?
    public var currency: String?
    public var savedAt: String?

    public var id: String { folder }

    public init(name: String, folder: String, status: String = "Lead", client: String? = nil, total: Double? = nil,
                currency: String? = nil, savedAt: String? = nil) {
        self.name = name
        self.folder = folder
        self.status = status
        self.client = client
        self.total = total
        self.currency = currency
        self.savedAt = savedAt
    }

    enum CodingKeys: String, CodingKey {
        case name, folder, status, client, total, currency
        case savedAt = "saved_at"
    }

    /// "12,345.00 AUD", or empty without a quote.
    public var totalText: String {
        guard let total else { return "" }
        let plain = String(format: "%.2f", abs(total))
        let whole = Array(plain.prefix(while: { $0 != "." }))
        var grouped = ""
        for (i, ch) in whole.enumerated() {
            if i > 0 && (whole.count - i) % 3 == 0 { grouped.append(",") }
            grouped.append(ch)
        }
        let text = (total < 0 ? "-" : "") + grouped + String(plain.drop(while: { $0 != "." }))
        return text + (currency.map { " " + $0 } ?? "")
    }
}

public protocol ProjectListClient: AnyObject {
    func projectList(status: String?) async throws -> [ProjectSummary]
}

extension EngineClient: ProjectListClient {
    public func projectList(status: String?) async throws -> [ProjectSummary] {
        struct Reply: Decodable { let projects: [ProjectSummary] }
        var path = "/api/projects"
        if let status, let q = status.addingPercentEncoding(withAllowedCharacters: .alphanumerics) {
            path += "?status=" + q
        }
        let reply: Reply = try await getJSON(path)
        return reply.projects
    }
}

/// The Projects window: every saved project with its status, filtered by status.
@MainActor
@Observable
public final class ProjectBrowser {
    public private(set) var projects: [ProjectSummary] = []
    public private(set) var error: String?
    /// nil shows every project.
    public var status: String?
    @ObservationIgnored private var client: ProjectListClient?

    /// The job stages, in order, for the filter (the statuses in the list are added if they differ).
    public static let stages = ["Lead", "Brief", "Concepts", "Pitched", "Approved", "Production files", "Cut",
                                "Assembled", "Delivered", "Invoiced", "Paid"]

    public init() {}

    public func attach(client: ProjectListClient?) {
        self.client = client
        if client == nil { projects = [] }
    }

    public var statuses: [String] {
        let extra = Set(projects.map(\.status)).subtracting(Self.stages).sorted()
        return Self.stages + extra
    }

    public func refresh() async {
        guard let client else {
            error = "The engine is not running."
            return
        }
        do {
            let list = try await client.projectList(status: status)
            if list != projects { projects = list }
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }
}

import Foundation

// The job workflow (#33) and the Workflow tab (#35). The engine keeps the job's stages and ticks and
// works out the status; the Workflow tab (a JSON view) shows the steps and ticks manual ones here.

/// Ticks (or unticks) a manual step of the project's job workflow.
public protocol JobClient: AnyObject {
    func tickJobStep(step: String, done: Bool, by: String) async throws -> JSONValue
}

extension EngineClient: JobClient {
    public func tickJobStep(step: String, done: Bool, by: String) async throws -> JSONValue {
        try await postJSON("/api/job/tick", body: ["step": .string(step), "done": .bool(done), "by": .string(by)],
                           timeout: 10)
    }
}

/// One row of the job.steps binding.
public struct JobStepRow: Equatable, Sendable {
    public var id: String
    public var title: String
    public var kind: String
    /// done, next, blocked or later.
    public var state: String
    public var done: Bool
    public var tickable: Bool
    public var by: String?
    public var at: String?
    public var message: String

    public init?(_ row: JSONValue) {
        guard let id = row["id"]?.stringValue, let title = row["title"]?.stringValue else { return nil }
        self.id = id
        self.title = title
        kind = row["kind"]?.stringValue ?? "manual"
        state = row["state"]?.stringValue ?? "later"
        done = row["done"]?.boolValue ?? false
        tickable = row["tickable"]?.boolValue ?? false
        by = row["by"]?.stringValue
        at = row["at"]?.stringValue
        message = row["message"]?.stringValue ?? ""
    }

    /// "Tobias, 2026-12-01 09:18" for a done step; the gate's reason for a blocked one.
    public var detail: String {
        if done, let by {
            let when = at.map { " " + $0.replacingOccurrences(of: "T", with: " ").prefix(16) } ?? ""
            return by + when
        }
        return state == "blocked" ? message : ""
    }
}

extension ProjectViewsController {
    /// The designer ticked (or unticked) a manual step on the Workflow tab.
    @discardableResult
    public func tickStep(id: String, done: Bool, by: String) async -> Bool {
        guard let client = attachedClient as? JobClient else {
            error = "The engine is not running."
            return false
        }
        do {
            _ = try await client.tickJobStep(step: id, done: done, by: by)
            error = nil
            await refresh()
            return true
        } catch {
            self.error = error.localizedDescription
            return false
        }
    }
}

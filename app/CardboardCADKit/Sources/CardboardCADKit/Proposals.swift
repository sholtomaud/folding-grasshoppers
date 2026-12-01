import Foundation

/// A change Claude proposed with the engine's `propose` tool (#32): a formula, view, setting,
/// workflow, part operation or design change. The chat shows it as a card with Accept, Edit and
/// Reject; nothing changes until the designer accepts.
public struct Proposal: Codable, Equatable, Sendable, Identifiable {
    public struct Check: Codable, Equatable, Sendable {
        public var ok: Bool
        public var message: String

        public init(ok: Bool, message: String) {
            self.ok = ok
            self.message = message
        }
    }

    public var id: String
    public var kind: String
    public var scope: String
    public var why: String
    /// open, accepted or rejected.
    public var status: String
    public var check: Check
    public var change: JSONValue
    public var before: JSONValue?
    public var after: JSONValue?
    public var decidedBy: String?
    public var reason: String?
    public var edited: Bool

    public init(id: String, kind: String, scope: String = "project", why: String, status: String = "open",
                check: Check, change: JSONValue, before: JSONValue? = nil, after: JSONValue? = nil,
                decidedBy: String? = nil, reason: String? = nil, edited: Bool = false) {
        self.id = id
        self.kind = kind
        self.scope = scope
        self.why = why
        self.status = status
        self.check = check
        self.change = change
        self.before = before
        self.after = after
        self.decidedBy = decidedBy
        self.reason = reason
        self.edited = edited
    }

    enum CodingKeys: String, CodingKey {
        case id, kind, scope, why, status, check, change, before, after, reason, edited
        case decidedBy = "decided_by"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = try c.decode(String.self, forKey: .kind)
        scope = try c.decodeIfPresent(String.self, forKey: .scope) ?? "project"
        why = try c.decodeIfPresent(String.self, forKey: .why) ?? ""
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "open"
        check = try c.decode(Check.self, forKey: .check)
        change = try c.decodeIfPresent(JSONValue.self, forKey: .change) ?? .null
        before = try c.decodeIfPresent(JSONValue.self, forKey: .before)
        if before == .null { before = nil }
        after = try c.decodeIfPresent(JSONValue.self, forKey: .after)
        if after == .null { after = nil }
        decidedBy = try c.decodeIfPresent(String.self, forKey: .decidedBy)
        reason = try c.decodeIfPresent(String.self, forKey: .reason)
        edited = try c.decodeIfPresent(Bool.self, forKey: .edited) ?? false
    }

    public var isOpen: Bool { status == "open" }
    /// Accept is offered only for an open proposal whose check passes.
    public var canAccept: Bool { isOpen && check.ok }

    /// What it changes, e.g. "Formula glue" or "Design: waffle_slice".
    public var title: String {
        let name = after?["key"]?.stringValue ?? after?["id"]?.stringValue ?? after?["name"]?.stringValue
            ?? change["tool"]?.stringValue ?? change["key"]?.stringValue ?? ""
        let kindTitle = kind.prefix(1).uppercased() + kind.dropFirst()
        return name.isEmpty ? kindTitle : "\(kindTitle) \(name)"
    }

    /// Pretty JSON for the card's before/after and the Edit box.
    public static func text(_ value: JSONValue?) -> String {
        guard let value else { return "" }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        guard let data = try? encoder.encode(value) else { return "" }
        return String(decoding: data, as: UTF8.self)
    }

    /// The designer's edited change, or nil when it is not JSON.
    public static func parse(_ text: String) -> JSONValue? {
        try? JSONDecoder().decode(JSONValue.self, from: Data(text.utf8))
    }

    /// What Claude is told after the designer decides.
    public var decisionMessage: String {
        switch status {
        case "accepted":
            return "I accepted proposal \(id) (\(title))" + (edited ? " with my edits." : ".")
        case "rejected":
            return "I rejected proposal \(id) (\(title))" + ((reason ?? "").isEmpty ? "." : ": \(reason!)")
        default:
            return ""
        }
    }
}

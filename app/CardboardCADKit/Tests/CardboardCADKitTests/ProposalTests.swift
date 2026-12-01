import XCTest
@testable import CardboardCADKit

// Proposals (#32): Claude proposes a change, the chat shows a card with Accept, Edit and Reject,
// and nothing changes until the designer accepts.

private let proposalJSON = #"""
{"content":"Proposed P-0001 (formula).","is_error":false,"version":2,
 "proposal":{"schema":"foldtheory.proposal/1","id":"P-0001","kind":"formula","scope":"project",
  "change":{"key":"glue","expr":"joints.count * 0.15"},"why":"You added glue by hand three times.",
  "proposed_by":"Claude","status":"open","check":{"ok":true,"message":"Worked example: joints.count 40 gives 6.00 AUD"},
  "before":null,"after":{"key":"glue","expr":"joints.count * 0.15"},"edited":false,
  "decided_by":null,"decided_at":null,"reason":null}}
"""#

private let glue = Proposal(id: "P-0001", kind: "formula", why: "Glue costs.",
                            check: .init(ok: true, message: "Worked example passes"),
                            change: ["key": "glue", "expr": "joints.count * 0.15"],
                            after: ["key": "glue", "expr": "joints.count * 0.15"])

final class ProposalClientTests: XCTestCase {
    var client: EngineClient!

    override func setUp() {
        StubURLProtocol.reset()
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubURLProtocol.self]
        client = EngineClient(port: 5001, session: URLSession(configuration: config))
    }

    func testAToolOutputCarriesTheProposal() async throws {
        StubURLProtocol.stub("POST", "/api/design/tool", json: proposalJSON)
        let out = try await client.runDesignTool(name: "propose", input: [:])
        let p = try XCTUnwrap(out.proposal)
        XCTAssertEqual(p.id, "P-0001")
        XCTAssertTrue(p.canAccept)
        XCTAssertNil(p.before)
        XCTAssertEqual(p.title, "Formula glue")
    }

    func testAcceptPostsWhoAndTheEditedChange() async throws {
        StubURLProtocol.stub("POST", "/api/proposals/P-0001/accept", json: #"""
        {"id":"P-0001","kind":"formula","why":"x","status":"accepted","check":{"ok":true,"message":"ok"},
         "change":{"key":"glue"},"decided_by":"SM","edited":true}
        """#)
        let p = try await client.decideProposal(id: "P-0001", accept: true, by: "SM", reason: "",
                                                change: ["key": "glue"])
        XCTAssertEqual(p.status, "accepted")
        XCTAssertEqual(p.decidedBy, "SM")
        let body = try JSONDecoder().decode(JSONValue.self, from: XCTUnwrap(StubURLProtocol.requests.last?.httpBody))
        XCTAssertEqual(body, ["by": "SM", "change": ["key": "glue"]])
    }

    func testRejectPostsTheReason() async throws {
        StubURLProtocol.stub("POST", "/api/proposals/P-0001/reject", json: #"""
        {"id":"P-0001","kind":"formula","why":"x","status":"rejected","check":{"ok":true,"message":"ok"},
         "change":{},"decided_by":"SM","reason":"We buy glue per job"}
        """#)
        let p = try await client.decideProposal(id: "P-0001", accept: false, by: "SM", reason: "We buy glue per job",
                                                change: nil)
        XCTAssertEqual(p.reason, "We buy glue per job")
        XCTAssertEqual(p.decisionMessage, "I rejected proposal P-0001 (Formula): We buy glue per job")
        let body = try JSONDecoder().decode(JSONValue.self, from: XCTUnwrap(StubURLProtocol.requests.last?.httpBody))
        XCTAssertEqual(body, ["by": "SM", "reason": "We buy glue per job"])
    }

    func testAFailingCheckCannotBeAcceptedAndTheEnginesReasonComesBack() async {
        let bad = Proposal(id: "P-0002", kind: "formula", why: "x", check: .init(ok: false, message: "gives 6"),
                           change: [:])
        XCTAssertFalse(bad.canAccept)
        StubURLProtocol.stub("POST", "/api/proposals/P-0002/accept", status: 422,
                             json: #"{"error":"invalid_input","message":"P-0002 can't be accepted: gives 6"}"#)
        do {
            _ = try await client.decideProposal(id: "P-0002", accept: true, by: "SM", reason: "", change: nil)
            XCTFail("expected an error")
        } catch {
            XCTAssertEqual(error as? EngineClientError, .invalidInput("P-0002 can't be accepted: gives 6"))
        }
    }

    func testEditTextRoundTrips() throws {
        let text = Proposal.text(glue.change)
        XCTAssertTrue(text.contains("\"expr\""))
        XCTAssertEqual(Proposal.parse(text), glue.change)
        XCTAssertNil(Proposal.parse("{not json"))
    }
}

/// A tool runner that proposes and decides, like the engine.
final class ProposalTools: DesignToolRunner {
    var results: [String: DesignToolOutput] = [:]
    private(set) var decisions: [(String, Bool, String, String, JSONValue?)] = []

    func designSetup() async throws -> DesignSetup { DesignSetup(system: "SYSTEM", tools: []) }

    func runDesignTool(name: String, input: JSONValue) async throws -> DesignToolOutput {
        results[name] ?? DesignToolOutput(content: "\(name) done", isError: false, version: 1)
    }

    func resetDesign() async throws {}

    func decideProposal(id: String, accept: Bool, by: String, reason: String, change: JSONValue?) async throws
        -> Proposal {
        decisions.append((id, accept, by, reason, change))
        var p = glue
        p.status = accept ? "accepted" : "rejected"
        p.decidedBy = by
        p.reason = accept ? nil : reason
        p.edited = change != nil
        return p
    }
}

@MainActor
final class ProposalAssistantTests: XCTestCase {
    private func toolUse(_ id: String, _ name: String) -> JSONValue {
        ["type": "tool_use", "id": .string(id), "name": .string(name), "input": [:]]
    }

    private func proposalItem(_ assistant: DesignAssistant) -> (UUID, Proposal)? {
        for item in assistant.items {
            if case .proposal(let p) = item.kind { return (item.id, p) }
        }
        return nil
    }

    func testAProposalBecomesACardAndAcceptingTellsClaude() async throws {
        let model = ScriptedModel([
            .success(ModelResponse(content: [toolUse("t1", "propose")], stopReason: "tool_use", model: nil)),
            .success(ModelResponse(content: [["type": "text", "text": "Shall I add it?"]], stopReason: "end_turn",
                                   model: nil)),
            .success(ModelResponse(content: [["type": "text", "text": "Added."]], stopReason: "end_turn", model: nil)),
        ])
        let tools = ProposalTools()
        tools.results["propose"] = DesignToolOutput(content: "Proposed P-0001", isError: false, version: 1,
                                                    proposal: glue)
        let assistant = DesignAssistant(model: model)
        assistant.attach(tools: tools)
        await assistant.send("Glue is always extra")
        let (itemID, card) = try XCTUnwrap(proposalItem(assistant))
        XCTAssertEqual(card, glue)

        let error = await assistant.decide(itemID: itemID, proposal: card, accept: true, by: "SM")
        XCTAssertNil(error)
        XCTAssertEqual(tools.decisions.first?.0, "P-0001")
        XCTAssertEqual(tools.decisions.first?.1, true)
        XCTAssertEqual(tools.decisions.first?.2, "SM")
        XCTAssertEqual(try XCTUnwrap(proposalItem(assistant)).1.status, "accepted", "the card shows the decision")
        let last = try XCTUnwrap(model.requests.last?.messages.last { $0["role"]?.stringValue == "user" })
        XCTAssertTrue((last["content"]?.stringValue ?? "").contains("accepted proposal P-0001"))
    }

    func testASavedChatKeepsTheProposalAsANote() async throws {
        let assistant = DesignAssistant(model: ScriptedModel([]))
        assistant.replaceConversation(items: [.init(kind: .proposal(glue), text: glue.why)], history: [])
        let shown = try XCTUnwrap(assistant.conversation["items"]?.arrayValue?.first)
        XCTAssertEqual(shown["kind"], "notice")
        XCTAssertTrue((shown["text"]?.stringValue ?? "").contains("P-0001"))
    }
}

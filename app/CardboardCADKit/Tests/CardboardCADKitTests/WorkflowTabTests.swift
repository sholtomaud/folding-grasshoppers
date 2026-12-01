import XCTest
@testable import CardboardCADKit

// The Workflow tab (#35): job steps from the engine, ticked in place with the person's name.

final class FakeJobData: ProjectDataClient, JobClient {
    private(set) var ticks: [(String, Bool, String)] = []
    private(set) var renders = 0

    func settingsList() async throws -> SettingsList { SettingsList(settings: []) }
    func setSetting(key: String, value: JSONValue, scope: String, setBy: String) async throws -> SettingsList {
        SettingsList(settings: [])
    }
    func viewList() async throws -> [ViewSummary] { [ViewSummary(id: "workflow", title: "Workflow")] }
    func renderView(id: String) async throws -> RenderedView {
        renders += 1
        return RenderedView(view: ViewDocument(schema: "cardboardcad.view/1", id: id, title: "Workflow",
                                               description: nil, blocks: [ViewBlock(type: "checklist", bind: "job.steps")]),
                            data: ["job.steps": []])
    }
    func undoView(id: String, scope: String) async throws {}
    func diagnostics(source: String?, level: String?, limit: Int) async throws -> [DiagnosticEntry] { [] }
    func runViewAction(_ action: String) async throws -> DesignToolOutput {
        DesignToolOutput(content: "done", isError: false, version: 1)
    }
    func tickJobStep(step: String, done: Bool, by: String) async throws -> JSONValue {
        ticks.append((step, done, by))
        return ["status": "Approved"]
    }
}

final class JobStepRowTests: XCTestCase {
    func testARowFromTheEngine() throws {
        let row: JSONValue = ["stage": "Approved", "id": "client_approved", "title": "Client approved",
                              "kind": "manual", "done": true, "by": "Tobias", "at": "2026-12-01T09:18:47Z",
                              "message": "", "state": "done", "tickable": true]
        let step = try XCTUnwrap(JobStepRow(row))
        XCTAssertTrue(step.tickable && step.done)
        XCTAssertEqual(step.detail, "Tobias 2026-12-01 09:18")
    }

    func testABlockedGateSaysWhy() throws {
        let row: JSONValue = ["id": "every_brief_check_passes", "title": "Every brief check passes", "kind": "gate",
                              "done": false, "by": nil, "at": nil, "state": "blocked", "tickable": false,
                              "message": "Brief check failed: Height: 1100 mm is over the 1000 mm limit"]
        let step = try XCTUnwrap(JobStepRow(row))
        XCTAssertFalse(step.tickable)
        XCTAssertEqual(step.detail, "Brief check failed: Height: 1100 mm is over the 1000 mm limit")
    }

    func testAWorkflowStepRowWithoutAnIdIsNotAJobStep() {
        XCTAssertNil(JobStepRow(["title": "Nest on sheets", "done": true]))
    }
}

@MainActor
final class WorkflowTabTests: XCTestCase {
    func testTickingSendsTheStepAndThePersonAndRefreshes() async {
        let c = ProjectViewsController()
        let fake = FakeJobData()
        c.attach(client: fake)
        let before = fake.renders
        let ok = await c.tickStep(id: "board_ordered", done: true, by: "Sam")
        XCTAssertTrue(ok)
        XCTAssertEqual(fake.ticks.first?.0, "board_ordered")
        XCTAssertEqual(fake.ticks.first?.1, true)
        XCTAssertEqual(fake.ticks.first?.2, "Sam")
        XCTAssertGreaterThan(fake.renders, before)
    }

    func testTickingWithoutAJobClientShowsAnError() async {
        let c = ProjectViewsController()
        c.attach(client: FakeProjectData())
        let ok = await c.tickStep(id: "board_ordered", done: true, by: "Sam")
        XCTAssertFalse(ok)
        XCTAssertNotNil(c.error)
    }
}

import XCTest
@testable import CardboardCADKit

// The project list (#36): read from the engine's index of the project folders, filtered by status.

final class FakeProjectList: ProjectListClient {
    var all: [ProjectSummary] = [
        ProjectSummary(name: "Early", folder: "/p/Early", status: "Lead"),
        ProjectSummary(name: "Won", folder: "/p/Won", status: "Approved", client: "Acme Events", total: 1234.5,
                       currency: "AUD"),
    ]
    private(set) var asked: [String?] = []

    func projectList(status: String?) async throws -> [ProjectSummary] {
        asked.append(status)
        return all.filter { status == nil || $0.status == status }
    }
}

final class ProjectListClientTests: XCTestCase {
    var client: EngineClient!

    override func setUp() {
        StubURLProtocol.reset()
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubURLProtocol.self]
        client = EngineClient(port: 5001, session: URLSession(configuration: config))
    }

    func testTheListDecodesFromTheEngine() async throws {
        StubURLProtocol.stub("GET", "/api/projects", json: #"""
        {"projects":[{"name":"Won","folder":"/p/Won","status":"Approved","client":"Acme Events","total":1234.5,
          "currency":"AUD","saved_at":"2026-12-01T09:00:00Z"}]}
        """#)
        let list = try await client.projectList(status: nil)
        XCTAssertEqual(list.first?.status, "Approved")
        XCTAssertEqual(list.first?.savedAt, "2026-12-01T09:00:00Z")
        XCTAssertEqual(list.first?.totalText, "1,234.50 AUD")
    }
}

@MainActor
final class ProjectBrowserTests: XCTestCase {
    func testFilteringByStatusAsksTheEngine() async {
        let b = ProjectBrowser()
        let fake = FakeProjectList()
        b.attach(client: fake)
        await b.refresh()
        XCTAssertEqual(b.projects.map(\.name), ["Early", "Won"])
        b.status = "Approved"
        await b.refresh()
        XCTAssertEqual(b.projects.map(\.name), ["Won"])
        XCTAssertEqual(fake.asked, [nil, "Approved"])
    }

    func testAChangedFileShowsOnTheNextRefresh() async {
        let b = ProjectBrowser()
        let fake = FakeProjectList()
        b.attach(client: fake)
        await b.refresh()
        fake.all[0].status = "Brief"  // e.g. job.json or project.json changed on disk
        await b.refresh()
        XCTAssertEqual(b.projects.first?.status, "Brief")
    }

    func testStatusesAreTheStagesInOrderPlusAnyOthers() async {
        let b = ProjectBrowser()
        let fake = FakeProjectList()
        fake.all.append(ProjectSummary(name: "Odd", folder: "/p/Odd", status: "On hold"))
        b.attach(client: fake)
        await b.refresh()
        XCTAssertEqual(b.statuses.first, "Lead")
        XCTAssertEqual(b.statuses.last, "On hold")
    }

    func testWithoutTheEngineThereIsAnError() async {
        let b = ProjectBrowser()
        await b.refresh()
        XCTAssertNotNil(b.error)
    }
}

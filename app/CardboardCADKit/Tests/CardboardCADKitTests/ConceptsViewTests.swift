import XCTest
@testable import CardboardCADKit

// The Concepts view (#46): its Freeze button runs the engine's freeze_concept tool,
// like the other design-tool buttons, instead of going to the app.

@MainActor
final class ConceptsViewTests: XCTestCase {
    func testFreezeConceptIsADesignToolAction() async {
        XCTAssertTrue(ProjectViewsController.designTools.contains("freeze_concept"))
        let c = ProjectViewsController()
        let fake = FakeProjectData()
        c.attach(client: fake)
        await c.run(action: "freeze_concept")
        XCTAssertEqual(fake.actions, ["freeze_concept"])
    }
}

import XCTest

@testable import wavelength_goblin

final class WavelengthGoblinTests: XCTestCase {
    func testContentViewInitialises() throws {
        // Instantiating the view verifies the SwiftUI view type compiles
        // and constructs without error.
        let view = ContentView()
        XCTAssertNotNil(view.body)
    }

    func testGreetingMessageIsAssembledFromProjectName() throws {
        let greeting = Greeting.message(projectName: "wavelength-goblin")
        XCTAssertEqual(greeting, "Hello from wavelength-goblin!")
    }

    func testAppSceneInitialises() throws {
        let app = WavelengthGoblinApp()
        XCTAssertNotNil(app.body)
    }
}

import SwiftUI

// Platform-only process wiring is isolated from testable application logic.
#if os(watchOS)
  @main
  struct WavelengthGoblinEntryPoint: App {
    var body: some Scene {
      WavelengthGoblinApp().body
    }
  }
#endif

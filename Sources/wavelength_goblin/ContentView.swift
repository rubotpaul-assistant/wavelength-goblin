import SwiftUI

enum Greeting {
    static func message(projectName: String) -> String {
        "Hello from \(projectName)!"
    }
}

struct ContentView: View {
    var body: some View {
        Text(Greeting.message(projectName: "wavelength-goblin"))
            .padding()
    }
}

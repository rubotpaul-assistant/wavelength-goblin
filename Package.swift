// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "WavelengthGoblin",
    platforms: [
        .watchOS(.v10),
        // macOS minimum for the host that `swift test` builds for; the
        // SwiftPM default (10.13) predates SwiftUI and fails to compile.
        .macOS(.v14)
    ],
    targets: [
        .target(name: "wavelength_goblin"),
        .testTarget(
            name: "wavelength_goblinTests",
            dependencies: ["wavelength_goblin"],
            path: "swift-tests/wavelength_goblinTests"
        )
    ]
)

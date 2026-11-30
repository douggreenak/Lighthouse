// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "Lighthouse",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Lighthouse", targets: ["Lighthouse"]),
    ],
    targets: [
        // everything that needs no window: the engine connection and the edit mapping
        .target(name: "LighthouseCore"),
        .executableTarget(
            name: "Lighthouse", dependencies: ["LighthouseCore"],
            // SwiftPM links with SDK version = deployment target (14.0), and macOS then
            // keeps the pre-Tahoe look: no Liquid Glass on the sidebar and toolbar.
            // Declare the SDK we build with, keep running on macOS 14.
            linkerSettings: [.unsafeFlags(["-Xlinker", "-platform_version", "-Xlinker", "macos",
                                           "-Xlinker", "14.0", "-Xlinker", "26.0"])]),
        .testTarget(name: "LighthouseCoreTests", dependencies: ["LighthouseCore"]),
    ]
)

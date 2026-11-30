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
        .executableTarget(name: "Lighthouse", dependencies: ["LighthouseCore"]),
        .testTarget(name: "LighthouseCoreTests", dependencies: ["LighthouseCore"]),
    ]
)

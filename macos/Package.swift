// swift-tools-version: 6.0

import PackageDescription

let package = Package(
    name: "GPic",
    platforms: [
        .macOS(.v14),
    ],
    products: [
        .library(
            name: "GPicCore",
            targets: ["GPicCore"]
        ),
        .executable(
            name: "GPic",
            targets: ["GPicApp"]
        ),
    ],
    targets: [
        .target(
            name: "GPicCore",
            path: "Sources/GPicCore"
        ),
        .executableTarget(
            name: "GPicApp",
            dependencies: ["GPicCore"],
            path: "Sources/GPicApp"
        ),
        .testTarget(
            name: "GPicCoreTests",
            dependencies: ["GPicCore"],
            path: "Tests/GPicCoreTests"
        ),
    ]
)

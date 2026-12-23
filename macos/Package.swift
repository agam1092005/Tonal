// swift-tools-version: 5.10
import PackageDescription

let package = Package(
    name: "TonalBar",
    platforms: [
        .macOS(.v13),
    ],
    products: [
        .executable(name: "TonalBar", targets: ["TonalBar"]),
    ],
    targets: [
        .executableTarget(
            name: "TonalBar",
            path: "Sources/TonalBar",
            linkerSettings: [
                .linkedFramework("AVFoundation"),
                .linkedFramework("CoreAudio"),
                .linkedFramework("AudioToolbox"),
                .linkedFramework("ScreenCaptureKit"),
                .linkedFramework("AppKit"),
            ]
        ),
    ]
)

import XCTest
@testable import LighthouseCore

/// Ports of clients/linux/test_export.py plus the launch options.
final class ClientTests: XCTestCase {
    func testExportArgumentsLossyAndResized() {
        let a = exportArguments(imgids: [3, 4], folder: "/out", format: .jpeg, quality: 90, longEdge: 1920)
        XCTAssertEqual(a["imgids"] as? [Int], [3, 4])
        XCTAssertEqual(a["out_dir"] as? String, "/out")
        XCTAssertEqual(a["format"] as? String, "jpeg")
        XCTAssertEqual(a["quality"] as? Int, 90)
        XCTAssertEqual(a["width"] as? Int, 1920)
        XCTAssertEqual(a["height"] as? Int, 1920)
    }

    func testExportArgumentsLosslessOriginalSize() {
        let a = exportArguments(imgids: [1], folder: "/out", format: .png, quality: nil, longEdge: 0)
        XCTAssertEqual(Set(a.keys), ["imgids", "out_dir", "format"])
    }

    func testOnlyJpegAndWebpAreLossy() {
        XCTAssertEqual(ExportFormat.allCases.filter(\.isLossy), [.jpeg, .webp])
    }

    func testLaunchOptions() {
        let o = LaunchOptions.parse(["lighthouse", "--configdir", "/tmp/c", "--import-dir=/tmp/p", "--version"])
        XCTAssertEqual(o.configDir?.path, "/tmp/c")
        XCTAssertEqual(o.importDir, "/tmp/p")
        XCTAssertTrue(o.showVersion)
        XCTAssertEqual(LaunchOptions.parse(["lighthouse"]), LaunchOptions())
    }
}

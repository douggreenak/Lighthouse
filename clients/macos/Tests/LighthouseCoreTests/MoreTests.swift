import XCTest
@testable import LighthouseCore

final class MoreTests: XCTestCase {
    func testTurnedFrameKeepsItsPixels() {
        let t = CropGuides.turned(CropRect(l: 0.25, t: 0.25, r: 0.75, b: 0.75), width: 6000, height: 4000)
        XCTAssertEqual((t.r - t.l) * 6000, 2000, accuracy: 0.5)
        XCTAssertEqual((t.b - t.t) * 4000, 3000, accuracy: 0.5)
    }

    func testPlainNotes() {
        XCTAssertEqual(plainNotes("## What's new\n\n- **Bold** and `code`\n  wrapped\n\n## Install\nsteps"), "\u{2022} Bold and code wrapped")
    }
}

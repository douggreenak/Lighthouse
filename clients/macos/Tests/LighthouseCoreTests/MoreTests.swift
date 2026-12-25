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

    func testPartInView() {
        let r = CGRect(x: -100, y: -50, width: 1000, height: 500), v = CGSize(width: 200, height: 100)
        for (a, b) in zip(ZoomMath.partInView(r, view: v, margin: 0)!, [0.1, 0.1, 0.2, 0.2]) { XCTAssertEqual(a, b, accuracy: 1e-9) }
        XCTAssertEqual(ZoomMath.partInView(CGRect(x: 50, y: 0, width: 100, height: 100), view: v)!, [0, 0, 1, 1])
        XCTAssertNil(ZoomMath.partInView(CGRect(x: 500, y: 0, width: 100, height: 100), view: v))
        XCTAssertNil(ZoomMath.partInView(.zero, view: v))
        XCTAssertTrue(ZoomMath.covers([100, 50, 200, 100, 1000, 500], [0.1, 0.1, 0.2, 0.2]))
        XCTAssertFalse(ZoomMath.covers([100, 50, 200, 100, 1000, 500], [0.12, 0.1, 0.2, 0.2]))
    }
}

import XCTest
@testable import LighthouseCore

final class BasicTests: XCTestCase {
    func testZeroValuesMakeNoStack() {
        XCTAssertTrue(Basic.stack(for: Basic.zeroValues()).isEmpty)
    }

    func testStackSendsWholeModuleParameters() {
        var v = Basic.zeroValues()
        v["exposure.exposure"] = 0.5
        v["shadhi.shadows"] = 30
        let stack = Basic.stack(for: v)
        let ops = Set(stack.compactMap { $0["operation"] as? String })
        XCTAssertEqual(ops, ["exposure", "shadhi"])
        let shadhi = stack.first { $0["operation"] as? String == "shadhi" }!
        let params = shadhi["params"] as! [String: Any]
        XCTAssertEqual(params["highlights"] as? Double, 0)
        XCTAssertEqual(params["shadows"] as? Double, 30)
    }

    func testResetSwitchesModuleOffRatherThanLeavingItApplied() {
        let stack = Basic.stack(for: Basic.zeroValues(), activeOps: ["exposure", "shadhi"])
        XCTAssertEqual(Basic.opsOff(stack), ["exposure", "shadhi"])
        XCTAssertTrue(Basic.opsOn(stack).isEmpty)
    }

    func testHistoryRoundTrip() {
        let history: [[String: Any]] = [
            ["operation": "exposure", "enabled": true, "multi_priority": 0, "fields": ["exposure": 1.25]],
            ["operation": "shadhi", "enabled": false, "multi_priority": 0, "fields": ["shadows": 50.0, "highlights": -50.0]],
            ["operation": "colorbalancergb", "enabled": true, "multi_priority": 1, "fields": ["vibrance": 0.9]],
            ["operation": "exposure", "enabled": true, "multi_priority": 0, "fields": ["exposure": 0.75]],
        ]
        let v = Basic.values(fromHistory: history)
        XCTAssertEqual(v["exposure.exposure"], 0.75, "the last entry wins")
        XCTAssertEqual(v["shadhi.shadows"], 0, "a disabled module reads as zero")
        XCTAssertEqual(v["colorbalancergb.vibrance"], 0, "other instances are ignored")
        XCTAssertEqual(v.count, Basic.sliders.count)
    }

    func testParseResultReadsImageAndFlags() {
        let r = Engine.parseResult([
            "isError": false, "cancelled": true, "cached": true,
            "content": [["type": "image", "mimeType": "image/png", "data": Data([1, 2, 3]).base64EncodedString()]],
        ])
        XCTAssertTrue(r.cancelled)
        XCTAssertEqual(r.cached, true)
        XCTAssertEqual(r.imageData, Data([1, 2, 3]))
    }
}

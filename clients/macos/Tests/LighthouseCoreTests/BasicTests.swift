import XCTest
@testable import LighthouseCore

final class DevelopTests: XCTestCase {
    func testNeutralValuesMakeNoStack() {
        XCTAssertTrue(Develop.stack(for: Develop.neutralValues()).isEmpty)
    }

    func testStackSendsWholeModuleParameters() {
        var v = Develop.neutralValues()
        v["exposure.exposure"] = 0.5
        v["shadhi.shadows"] = 30
        let stack = Develop.stack(for: v)
        XCTAssertEqual(Set(stack.compactMap { $0["operation"] as? String }), ["exposure", "shadhi"])
        let shadhi = stack.first { $0["operation"] as? String == "shadhi" }!["params"] as! [String: Any]
        XCTAssertEqual(shadhi["highlights"] as? Double, 0)
        XCTAssertEqual(shadhi["shadows"] as? Double, 30)
    }

    func testUnitsAreConvertedToEngineFields() {
        var v = Develop.neutralValues()
        v["colorbalancergb.contrast"] = 50       // UI percent -> 0.5
        v["exposure.black"] = 100                // Blacks +100 lifts: black = -0.1
        v["toneequal.whites"] = -50              // 50 -> -1 EV
        let stack = Develop.stack(for: v)
        func params(_ op: String) -> [String: Any] { stack.first { $0["operation"] as? String == op }!["params"] as! [String: Any] }
        XCTAssertEqual(params("colorbalancergb")["contrast"] as! Double, 0.5, accuracy: 1e-9)
        XCTAssertEqual(params("exposure")["black"] as! Double, -0.1, accuracy: 1e-9)
        XCTAssertEqual(params("toneequal")["whites"] as! Double, -1.0, accuracy: 1e-9)
    }

    func testResetSwitchesModuleOffRatherThanLeavingItApplied() {
        let stack = Develop.stack(for: Develop.neutralValues(), activeOps: ["exposure", "shadhi"])
        XCTAssertEqual(Develop.opsOff(stack), ["exposure", "shadhi"])
        XCTAssertTrue(Develop.opsOn(stack).isEmpty)
    }

    func testModuleWithSeveralSlidersStaysOnWhileAnyIsEdited() {
        var v = Develop.neutralValues()
        v["exposure.black"] = 20
        let stack = Develop.stack(for: v, activeOps: ["exposure"])
        XCTAssertEqual(Develop.opsOn(stack), ["exposure"])
    }

    func testWhiteBalanceCarriesItsIlluminantAndIsNeutralAt6500() {
        var v = Develop.neutralValues()
        XCTAssertTrue(Develop.stack(for: v).isEmpty)
        v["channelmixerrgb.temperature"] = 9000
        let p = Develop.stack(for: v)[0]["params"] as! [String: Any]
        XCTAssertEqual(p["illuminant"] as? String, "DT_ILLUMINANT_D")
        XCTAssertEqual(p["temperature"] as? Double, 9000)
    }

    func testCropIsNeutralOnlyWhenItCoversTheImage() {
        var v = Develop.neutralValues()
        XCTAssertNil(Develop.stack(for: v).first { $0["operation"] as? String == "crop" })
        v["crop.cw"] = 50
        let p = Develop.stack(for: v).first { $0["operation"] as? String == "crop" }!["params"] as! [String: Any]
        XCTAssertEqual(p["cw"] as! Double, 0.5, accuracy: 1e-9)
        XCTAssertEqual(p["ch"] as! Double, 1.0, accuracy: 1e-9)
    }

    func testHistoryRoundTrip() {
        let history: [[String: Any]] = [
            ["operation": "exposure", "enabled": true, "multi_priority": 0, "fields": ["exposure": 1.25, "black": -0.05]],
            ["operation": "shadhi", "enabled": false, "multi_priority": 0, "fields": ["shadows": 50.0]],
            ["operation": "colorbalancergb", "enabled": true, "multi_priority": 0, "fields": ["contrast": 0.3]],
            ["operation": "channelmixerrgb", "enabled": true, "multi_priority": 0,
             "fields": ["illuminant": "DT_ILLUMINANT_CAMERA", "temperature": 3000.0]],   // auto-applied, not ours
        ]
        let v = Develop.values(fromHistory: history)
        XCTAssertEqual(v["exposure.exposure"], 1.25)
        XCTAssertEqual(v["exposure.black"]!, 50, accuracy: 1e-6)
        XCTAssertEqual(v["shadhi.shadows"], 0)          // disabled reads as neutral
        XCTAssertEqual(v["colorbalancergb.contrast"]!, 30, accuracy: 1e-6)
        XCTAssertEqual(v["channelmixerrgb.temperature"], 6500)
    }

    func testEveryParameterKeyIsUnique() {
        XCTAssertEqual(Set(Develop.allParams.map(\.key)).count, Develop.allParams.count)
    }

    func testDisplay() {
        XCTAssertEqual(Develop.param("exposure.exposure")!.show(0.5), "+0.50 EV")
        XCTAssertEqual(Develop.param("channelmixerrgb.temperature")!.show(5500), "5500 K")
        XCTAssertEqual(Develop.param("colorbalancergb.shadows_H")!.show(200), "200°")
    }
}

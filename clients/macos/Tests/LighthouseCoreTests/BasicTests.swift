import XCTest
@testable import LighthouseCore

final class DevelopTests: XCTestCase {
    func testCopiesAreBesideTheirOriginals() {
        // photo 5 is a copy of photo 1, made later
        XCTAssertEqual(Stacks.importOrder([(id: 1, stack: 5), (id: 2, stack: 0), (id: 3, stack: 0), (id: 5, stack: 5)]), [5, 1, 2, 3])
    }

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
        v["channelmixerrgb.rel_temperature"] = 9000
        let p = Develop.stack(for: v)[0]["params"] as! [String: Any]
        XCTAssertEqual(p["illuminant"] as? String, "DT_ILLUMINANT_D")
        XCTAssertEqual(p["rel_temperature"] as? Double, 9000)
    }

    func testLightroomsAbsoluteTemperatureIsSetAsGivenAndASliderTakesOverFromIt() {
        var v = Develop.neutralValues()
        v[Develop.absTemperature] = 5200
        var stack = Develop.stack(for: v)
        var p = stack[0]["params"] as! [String: Any]
        XCTAssertEqual(p["temperature"] as? Double, 5200)
        XCTAssertNil(p["rel_temperature"])
        v["channelmixerrgb.rel_temperature"] = 7000
        stack = Develop.stack(for: v)
        XCTAssertEqual(stack.count, 1)
        p = stack[0]["params"] as! [String: Any]
        XCTAssertEqual(p["rel_temperature"] as? Double, 7000)
    }

    func testTheVignetteDoesNotAlsoDrainTheColour() {
        var v = Develop.neutralValues()
        v["vignette.brightness"] = -50
        let p = Develop.stack(for: v)[0]["params"] as! [String: Any]
        XCTAssertEqual(p["saturation"] as? Double, 0)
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
        XCTAssertEqual(v["channelmixerrgb.rel_temperature"], 6500)
    }

    func testEveryParameterKeyIsUnique() {
        XCTAssertEqual(Set(Develop.allParams.map(\.key)).count, Develop.allParams.count)
    }

    func testDisplay() {
        XCTAssertEqual(Develop.param("exposure.exposure")!.show(0.5), "+0.50 EV")
        XCTAssertEqual(Develop.param("channelmixerrgb.rel_temperature")!.show(5500), "5500 K")
        XCTAssertEqual(Develop.param("colorbalancergb.shadows_H")!.show(200), "200°")
    }
}

final class CropMathTests: XCTestCase {
    func testLockedShapeAndWindow() {
        XCTAssertEqual(CropGuides.shape(of: .whole, picture: 1.5).name, "Original")
        XCTAssertEqual(CropGuides.shape(of: CropRect(l: 0, t: 0.078125, r: 1, b: 0.921875), picture: 1.5).name, "16:9")
        XCTAssertEqual(CropGuides.shape(of: CropRect(l: 0, t: 0, r: 0.3, b: 1), picture: 1.5).name, "Custom")
        XCTAssertEqual(CropGuides.window(width: 3000, height: 2000, degrees: 10, shown: 1.5).width, 1)
        let w = CropGuides.window(width: 3000, height: 2000, degrees: 10, shown: 3301.4 / 2490.6)
        XCTAssertEqual(w.x * 2 + w.width, 1, accuracy: 1e-9)
        XCTAssertLessThan(w.width, 1)
    }

    private let frame = CropRect(l: 0.2, t: 0.2, r: 0.8, b: 0.8)

    func testMoveStopsAtTheEdgeAndKeepsItsSize() {
        let f = CropMath.drag(frame, .move, from: (0.5, 0.5), to: (0.9, 0.5), aspect: nil)
        XCTAssertEqual(f.r, 1, accuracy: 1e-9)
        XCTAssertEqual(f.width, 0.6, accuracy: 1e-9)
    }

    func testAnEdgeMovesAloneAndCannotCrossTheOpposite() {
        var f = CropMath.drag(frame, .right, from: (0.8, 0.5), to: (0.95, 0.5), aspect: nil)
        XCTAssertEqual(f.r, 0.95, accuracy: 1e-9)
        XCTAssertEqual(f.l, 0.2, accuracy: 1e-9)
        f = CropMath.drag(frame, .left, from: (0.2, 0.5), to: (0.9, 0.5), aspect: nil)
        XCTAssertGreaterThanOrEqual(f.width, CropMath.minSide - 1e-9)
    }

    func testACornerKeepsItsShapeInsideThePicture() {
        let f = CropMath.drag(frame, .bottomRight, from: (0.8, 0.8), to: (1.5, 1.2), aspect: 1.5)
        XCTAssertEqual(f.width / f.height, 1.5, accuracy: 1e-9)
        XCTAssertLessThanOrEqual(f.r, 1 + 1e-9)
        XCTAssertLessThanOrEqual(f.b, 1 + 1e-9)
    }

    func testFittingAShapeStaysInsideThePicture() {
        let f = CropMath.fit(aspect: 0.5, around: CropRect(l: 0.6, t: 0.1, r: 1, b: 0.5))
        XCTAssertEqual(f.width / f.height, 0.5, accuracy: 1e-9)
        XCTAssertGreaterThanOrEqual(f.l, -1e-9)
        XCTAssertLessThanOrEqual(f.r, 1 + 1e-9)
        XCTAssertLessThanOrEqual(f.b, 1 + 1e-9)
    }

    func testHitTesting() {
        XCTAssertEqual(CropMath.hit(frame, at: (0.21, 0.21), slop: 0.03), .topLeft)
        XCTAssertEqual(CropMath.hit(frame, at: (0.5, 0.5), slop: 0.03), .move)
        XCTAssertEqual(CropMath.hit(frame, at: (0.5, 0.19), slop: 0.03), .top)
        XCTAssertNil(CropMath.hit(frame, at: (0.05, 0.05), slop: 0.03))
    }
}

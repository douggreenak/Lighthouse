import XCTest
@testable import LighthouseCore

/// Runs against a real engine. Skipped unless LIGHTHOUSE_ENGINE and
/// LIGHTHOUSE_TEST_IMAGE are set.
final class EngineTests: XCTestCase {
    func testImportThumbnailAndPreviewBurst() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let engineBin = env["LIGHTHOUSE_ENGINE"], let image = env["LIGHTHOUSE_TEST_IMAGE"] else {
            throw XCTSkip("set LIGHTHOUSE_ENGINE and LIGHTHOUSE_TEST_IMAGE to run")
        }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let photos = tmp.appendingPathComponent("photos")
        try FileManager.default.createDirectory(at: photos, withIntermediateDirectories: true)
        try FileManager.default.copyItem(at: URL(fileURLWithPath: image),
                                         to: photos.appendingPathComponent("a.jpg"))
        let engine = try await Engine(binary: URL(fileURLWithPath: engineBin),
                                      configDir: tmp.appendingPathComponent("cfg"))
        defer { Task { await engine.close() } }

        _ = try await engine.call("import_images", ["folder": photos.path])
        let list = try await engine.call("list_images")
        let images = try list.decodeJSON() as! [[String: Any]]
        let id = images[0]["imgid"] as! Int

        let thumb = try await engine.call("thumbnail", ["imgid": id, "size": 64])
        XCTAssertNotNil(thumb.imageData)

        // a burst. which request reaches the engine last is not decided by the
        // order written here, so only check that each is answered and at least one renders
        async let a = engine.call("preview", ["imgid": id, "size": 64,
            "stack": [["operation": "exposure", "params": ["exposure": 0.1]]]])
        async let b = engine.call("preview", ["imgid": id, "size": 64,
            "stack": [["operation": "exposure", "params": ["exposure": 0.2]]]])
        async let c = engine.call("preview", ["imgid": id, "size": 64,
            "stack": [["operation": "exposure", "params": ["exposure": 0.3]]]])
        let results = try await [a, b, c]
        for r in results { XCTAssertTrue(r.cancelled || r.imageData != nil) }
        XCTAssertTrue(results.contains { $0.imageData != nil })
    }

    /// Every develop slider must name a real field, and its range, converted to
    /// engine units, must sit inside the module's declared limits.
    func testDevelopCatalogMatchesEngineSchemas() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let engineBin = env["LIGHTHOUSE_ENGINE"] else { throw XCTSkip("set LIGHTHOUSE_ENGINE to run") }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let engine = try await Engine(binary: URL(fileURLWithPath: engineBin), configDir: tmp)
        defer { Task { await engine.close() } }
        for op in Set(Develop.allParams.map(\.op)) {
            let r = try await engine.call("module_schema", ["operation": op])
            XCTAssertFalse(r.isError, "\(op): \(r.text)")
            let schema = try r.decodeJSON() as! [String: Any]
            let fields = schema["fields"] as! [[String: Any]]
            for p in Develop.allParams where p.op == op {
                // made into other fields when saving, so the module has none by these names
                if op == "channelmixerrgb" && (p.field == "rel_temperature" || p.field == "rel_tint") { continue }
                guard let f = fields.first(where: { $0["name"] as? String == p.field }) else {
                    XCTFail("\(p.key) is not a field of \(op)"); continue
                }
                let a = p.lo * p.factor + p.offset, b = p.hi * p.factor + p.offset
                let lo = min(a, b), hi = max(a, b)
                if let min = (f["min"] as? NSNumber)?.doubleValue, let max = (f["max"] as? NSNumber)?.doubleValue,
                   max < 1e30 {
                    // issue #380: these four do go below, which the engine refuses; take them off the list with the fix
                    let tooLow = ["blurs.radius", "primaries.red_purity", "primaries.green_purity", "primaries.blue_purity"]
                    if !tooLow.contains(p.key) {
                        XCTAssertGreaterThanOrEqual(lo, min - 1e-6, "\(p.key) goes below the engine minimum \(min)")
                    }
                    XCTAssertLessThanOrEqual(hi, max + 1e-6, "\(p.key) goes above the engine maximum \(max)")
                }
            }
        }
    }
}

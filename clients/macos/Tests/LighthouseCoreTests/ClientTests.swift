import CoreGraphics
import SQLite3
import CryptoKit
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

    func testOnlyJpegWebpAndJpegXLAreLossy() {
        XCTAssertEqual(ExportFormat.allCases.filter(\.isLossy), [.jpeg, .webp, .jxl, .avif])
    }

    func testDrivingOptions() {
        let o = LaunchOptions.parse(["lighthouse", "--open-first", "--zoom", "--undo", "--cull", "3x", "--preset=Warm",
                                     "--set", "exposure=0.5", "--set", "bad", "--import-lightroom", "/tmp/lr"])
        XCTAssertTrue(o.openFirst && o.zoom && o.undo)
        XCTAssertEqual(o.cull, "3x")
        XCTAssertEqual(o.preset, "Warm")
        XCTAssertEqual(o.sets, [SliderSetting(key: "exposure", value: 0.5)])
        XCTAssertEqual(o.importLightroom, "/tmp/lr")
    }

    func testLaunchOptions() {
        let o = LaunchOptions.parse(["lighthouse", "--configdir", "/tmp/c", "--import-dir=/tmp/p", "--version"])
        XCTAssertEqual(o.configDir?.path, "/tmp/c")
        XCTAssertEqual(o.importDir, "/tmp/p")
        XCTAssertTrue(o.showVersion)
        XCTAssertEqual(LaunchOptions.parse(["lighthouse"]), LaunchOptions())
        let shot = LaunchOptions.parse(["lighthouse", "--screenshot", "/tmp/a.png", "--screenshot-delay=2.5"])
        XCTAssertEqual(shot.screenshot, "/tmp/a.png")
        XCTAssertEqual(shot.screenshotDelay, 2.5)
        XCTAssertNil(LaunchOptions.parse(["lighthouse"]).screenshot)
    }
}

final class InfoAndPresetTests: XCTestCase {
    func testPhotoInfoParsesAndHidesUnsetValues() {
        let json: [String: Any] = [
            "camera": ["maker": "Canon", "model": "Canon EOS 5D", "lens": "EF 50mm"],
            "exif": ["iso": 400.0, "exposure": 0.004, "aperture": 2.8, "focal_length": 50.0,
                     "exposure_bias": -3.4028234663852886e+38, "focus_distance": 0.0],
            "dimensions": ["width": 6000, "height": 4000],
        ]
        let i = PhotoInfo.parse(json)
        XCTAssertEqual(i.camera, "Canon EOS 5D")
        XCTAssertEqual(i.shutterText, "1/250 s")
        XCTAssertNil(i.exposureBias)                 // the engine's "unset" sentinel
        XCTAssertEqual(i.summary, "f/2.8  1/250 s  ISO 400  50 mm")
        XCTAssertEqual(PhotoInfo.parse(["exif": ["iso": 0.0]]).summary, "")
    }

    func testPresetNamesAreCleaned() {
        let p = Preset(name: "_l10n_darktable|_l10n_camera styles|Canon|EOS 5D")
        XCTAssertEqual(p.title, "EOS 5D")
        XCTAssertEqual(p.group, "camera styles / Canon")
        XCTAssertTrue(p.isBuiltIn)
        let mine = Preset(name: "Warm portrait")
        XCTAssertEqual(mine.title, "Warm portrait")
        XCTAssertEqual(mine.group, "")
        XCTAssertFalse(mine.isBuiltIn)
    }

    func testHistogramCountsAndClipping() {
        var px: [UInt8] = []
        for (r, g, b) in [(0, 0, 0), (255, 10, 10), (128, 128, 128), (128, 128, 128)] { px += [UInt8(r), UInt8(g), UInt8(b), 255] }
        let ctx = px.withUnsafeMutableBytes {
            CGContext(data: $0.baseAddress, width: 4, height: 1, bitsPerComponent: 8, bytesPerRow: 16,
                      space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        }
        let h = Histogram.from(cgImage: ctx.makeImage()!)!
        XCTAssertEqual(h.pixels, 4)
        XCTAssertEqual(h.red[128], 2)
        XCTAssertEqual(h.clippedShadows, 1)
        XCTAssertEqual(h.clippedHighlights, 1)
    }

    func testRevertCutsHistoryBackOrResets() {
        XCTAssertEqual(Preset.revertCall(nBefore: 0, stack: []).tool, "reset_history")
        let cut = Preset.revertCall(nBefore: 3, stack: [])
        XCTAssertEqual(cut.tool, "render")
        XCTAssertEqual(cut.arguments["history_end"] as? Int, 3)
        XCTAssertEqual((cut.arguments["stack"] as? [[String: Any]])?.count, 1)   // a neutral entry, so it is not a no-op
    }
}

final class LightroomTests: XCTestCase {
    func testCropEdgesBecomeCropPercentages() {
        let (v, un) = Lightroom.toValues(["HasCrop": "True", "CropLeft": "0.1", "CropTop": "0", "CropRight": "0.9",
                                          "CropBottom": "1", "CropAngle": "2.5"])
        XCTAssertEqual(v["crop.cx"]!, 10, accuracy: 1e-9)
        XCTAssertEqual(v["crop.cw"]!, 90, accuracy: 1e-9)
        XCTAssertNil(v["crop.cy"])
        XCTAssertEqual(un, ["CropAngle"])
        XCTAssertNil(Lightroom.toValues(["HasCrop": "False", "CropLeft": "0.1"]).values["crop.cx"])
        let real = Lightroom.parseLua("s = { AILook = {  },\nColorGradeBlending = 50,\nDefringeGreenHueHi = 60,\nEnableDistractionRemoval = true,\nHDRMaxValue = 2.3,\nFilterList = {  },\nSharpenRadius = 1,\nGrainSize = 25,\nMaskGroupBasedCorrections = { { x = 1 } },\nSharpenRadius2 = 3 }")
        XCTAssertEqual(Lightroom.toValues(real).unmapped, ["MaskGroupBasedCorrections", "SharpenRadius2"], "settings nobody touched are not reported")
    }

    func testLightroomPresets() {
        let lrt = "s = {\n\ttitle = \"Warm Pop\",\n\tvalue = {\n\t\tsettings = {\n\t\t\tExposure2012 = 0.5,\n\t\t\tToneCurvePV2012 = {\n\t\t\t\t{ 0, 0 }, { 255, 255 },\n\t\t\t},\n\t\t\tVibrance = 15,\n\t\t},\n\t},\n}\n"
        let (name, crs) = Lightroom.parsePreset(lrt, filename: "x.lrtemplate")
        XCTAssertEqual(name, "Warm Pop")
        XCTAssertEqual(crs["Exposure2012"], "0.5")
        XCTAssertEqual(crs["Vibrance"], "15")
        XCTAssertEqual(Lightroom.toValues(crs).values["exposure.exposure"] ?? 0, 0.5, accuracy: 1e-6)
        let xmp = "<x:xmpmeta><rdf:Description crs:PresetType=\"Normal\" crs:Exposure2012=\"+0.50\" crs:Name=\"Cool Fade\"/></x:xmpmeta>"
        let (n2, c2) = Lightroom.parsePreset(xmp, filename: "p.xmp")
        XCTAssertEqual(n2, "Cool Fade")
        XCTAssertEqual(Lightroom.toValues(c2).values["exposure.exposure"] ?? 0, 0.5, accuracy: 1e-6)
    }

    func testSmallNegativeValuesReadAsZero() {
        let p = try! XCTUnwrap(Develop.param("toneequal.deep_blacks"))
        XCTAssertEqual(p.show(-0.2), "+0" + p.unit)
        XCTAssertEqual(p.show(-3), "-3" + p.unit)
    }

    func testOnlyNonDefaultStepsCountAsEdited() {
        let auto: [[String: Any]] = [["operation": "colorin"], ["operation": "colorout"], ["operation": "gamma"], ["operation": "flip"]]
        XCTAssertFalse(Lightroom.isEdited([]))
        XCTAssertFalse(Lightroom.isEdited(auto))
        XCTAssertTrue(Lightroom.isEdited(auto + [["operation": "bilat"]]))
    }

    let xmp = """
        <x:xmpmeta><rdf:Description crs:Version="15.0" crs:ProcessVersion="11.0"
           crs:Exposure2012="+0.50" crs:Contrast2012="+20" crs:Highlights2012="-35"
           crs:Shadows2012="+15" crs:Whites2012="0" crs:Vibrance="+25" crs:Saturation="-10"
           crs:Sharpness="40" crs:Temperature="5200" crs:Tint="+4" crs:Clarity2012="+12"
           crs:HueAdjustmentRed="+10" crs:GrainAmount="20" crs:GrainSize="50"
           crs:ToneCurvePV2012Red="x"/></x:xmpmeta>
        """
    let lua = """
        s = {
          AutoLateralCA = 0,
          Exposure2012 = -1.25,
          Contrast2012 = 10,
          ProcessVersion = "11.0",
          ToneCurvePV2012 = { 0, 0, 128, 140, 255, 255, },
          Shadows2012 = 40,
          GradientBasedCorrections = { { CorrectionAmount = 1, LocalExposure2012 = 0.3, }, },
          Dehaze = 12,
        }
        """

    func testSidecarSettingsBecomeSliderValues() {
        let x = Lightroom.parseXMP(xmp)
        XCTAssertEqual(x["Exposure2012"], "+0.50")
        let (v, un) = Lightroom.toValues(x)
        XCTAssertEqual(v["exposure.exposure"], 0.5)
        XCTAssertEqual(v["shadhi.highlights"], -35)
        XCTAssertEqual(v["sharpen.amount"], 40)
        XCTAssertEqual(v["channelmixerrgb.temperature"], 5200)
        XCTAssertEqual(v["grain.scale"]!, 15, accuracy: 1e-9)       // 0-100 scaled to 1-30
        XCTAssertNil(v["toneequal.whites"])                          // neutral is no edit
        XCTAssertEqual(v["colorequal.hue_red"], 10)                  // HSL carries over
        XCTAssertEqual(v["channelmixerrgb.rel_tint"], 4)
        XCTAssertTrue(!un.contains("Tint") && un.contains("ToneCurvePV2012Red"))
        XCTAssertFalse(un.contains("ProcessVersion"))
    }

    func testCatalogTableSurvivesNestedTables() {
        let l = Lightroom.parseLua(lua)
        XCTAssertEqual(l["Exposure2012"], "-1.25")
        XCTAssertEqual(l["Shadows2012"], "40")
        XCTAssertEqual(l["Dehaze"], "12")                            // after a nested table
        XCTAssertEqual(l["ProcessVersion"], "11.0")
        XCTAssertEqual(l["ToneCurvePV2012"], "0,0;128,140;255,255")
        XCTAssertEqual(l["GradientBasedCorrections"], "{}")
        XCTAssertNil(l["CorrectionAmount"])
        let (v, un) = Lightroom.toValues(l)
        XCTAssertEqual(v["exposure.exposure"], -1.25)
        XCTAssertEqual(v["hazeremoval.strength"], 12)
        XCTAssertTrue(un.contains("GradientBasedCorrections"))
        XCTAssertFalse(un.contains("ToneCurvePV2012"))                // the curve is carried over
        let cs = Lightroom.toCurves(l)
        XCTAssertEqual(Array(cs.keys), [0])
        XCTAssertEqual(Double(cs[0]![1].y), 140.0 / 255, accuracy: 1e-9)
        XCTAssertEqual(Lightroom.curveStack(l).count, 1)
        XCTAssertEqual(Lightroom.curveStack(l)[0]["operation"] as? String, "rgbcurve")
    }

    func testReadsCurvesFromSidecarElements() {
        let x = Lightroom.parseXMP("<crs:ToneCurvePV2012Blue><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>100, 80</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012Blue>"
            + "<crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012>")
        XCTAssertEqual(x["ToneCurvePV2012Blue"], "0,0;100,80;255,255")
        XCTAssertEqual(Array(Lightroom.toCurves(x).keys), [3])         // a flat curve is no edit
        XCTAssertNil(Lightroom.parseCurve("0,0;0,255"))
        XCTAssertNil(Lightroom.parseCurve("junk"))
    }

    func testValuesAreClamped() {
        let (v, _) = Lightroom.toValues(["Exposure2012": "99", "Temperature": "0"])
        XCTAssertEqual(v["exposure.exposure"], 5)
        XCTAssertNil(v["channelmixerrgb.temperature"])
    }
}

final class IngestTests: XCTestCase {
    func testArguments() {
        var o = IngestOptions()
        o.source = "/card"; o.destination = "/photos"; o.backup = "/bak"; o.style = "Warm"
        o.rename = " {name}.{ext} "; o.keywords = "trip, 2026 ,,"
        let a = o.arguments()
        XCTAssertEqual(a["rename"] as? String, "{name}.{ext}")
        XCTAssertEqual(a["keywords"] as? [String], ["trip", "2026"])
        XCTAssertEqual(a["backup"] as? String, "/bak")
        XCTAssertEqual(a["style"] as? String, "Warm")
        var b = IngestOptions(); b.source = "/c"; b.destination = "/p"; b.rename = ""
        XCTAssertNil(b.arguments()["rename"])
        XCTAssertEqual(IngestOptions.summary(["import": ["imported": 1], "already_in_destination": 2, "backed_up": 3]),
                       "Imported 1 new photo, 2 already there, 3 backed up")
        XCTAssertEqual(IngestOptions.importWords(imported: 16, already: 0, failed: 0), "16 photos imported")
        XCTAssertEqual(IngestOptions.importWords(imported: 1, already: 2, failed: 3), "1 photo imported, 2 already here, 3 could not be read")
        XCTAssertEqual(IngestOptions.importWords(imported: 0, already: 4, failed: 0), "These photos are already here")
        XCTAssertEqual(IngestOptions.importWords(imported: 0, already: 0, failed: 0), "No photos found there")
    }
}

final class LightroomCollectionTests: XCTestCase {
    func testLocalAdjustmentsAreReadFromTheCatalog() {
        let lua = """
        s = { MaskGroupBasedCorrections = { { CorrectionActive = true,
        CorrectionAmount = 1,
        CorrectionMasks = { { MaskInverted = false,
        Masks = { { Dabs = { "d 0.475595 0.143125",
        "d 0.494292 0.154181" },
        Flow = 1,
        Radius = 0.098521,
        What = "Mask/Paint" } },
        What = "Mask/Aggregate" } },
        LocalCurveRefineSaturation = 100,
        LocalExposure2012 = 0.25,
        What = "Correction" },
        { CorrectionActive = true,
        CorrectionAmount = 1,
        CorrectionMasks = { { Angle = 0,
        Bottom = 0.75,
        Feather = 50,
        Flipped = true,
        Left = 0.25,
        MaskInverted = false,
        Right = 0.75,
        Top = 0.25,
        What = "Mask/CircularGradient" } },
        LocalContrast2012 = 0.2,
        What = "Correction" },
        { CorrectionActive = true,
        CorrectionMasks = { { What = "Mask/Image" } },
        LocalExposure2012 = 1,
        What = "Correction" } } }
        """
        let (found, unread) = LightroomLocal.adjustments(lua, aspect: 16.0 / 9)
        XCTAssertEqual(unread, ["Mask/Image"])
        XCTAssertEqual(found.count, 2)
        XCTAssertEqual(found[0].kind, .brush)
        XCTAssertEqual(found[0].points.first ?? [], [0.475595, 0.143125])
        XCTAssertEqual(found[0].brushSize, 0.098521, accuracy: 1e-9)
        XCTAssertEqual(found[0].values, ["exposure.exposure": 1.0])
        XCTAssertEqual(found[1].kind, .ellipse)
        XCTAssertEqual(found[1].x, 0.5, accuracy: 1e-9)
        XCTAssertEqual(found[1].radiusX, 0.25 * 16 / 9, accuracy: 1e-9)
        XCTAssertEqual(found[1].radiusY, 0.25, accuracy: 1e-9)
        XCTAssertFalse(found[1].invert)
        XCTAssertEqual(LocalAdjustment.stack(found).compactMap { $0["multi_priority"] as? Int }, [1, 2])
    }

    func testBlackAndWhiteTakesTheColorOut() {
        let (v, un) = Lightroom.toValues(["ConvertToGrayscale": "True", "GrayMixerRed": "-20"])
        XCTAssertEqual(v["colorbalancergb.saturation_global"], -100)
        XCTAssertEqual(v["colorbalancergb.chroma_global"], -100)
        XCTAssertEqual(un, ["GrayMixer"])
        let (none, noneUn) = Lightroom.toValues(["ConvertToGrayscale": "False"])
        XCTAssertTrue(none.isEmpty && noneUn.isEmpty)
    }

    func testSmartCollectionRulesAreEvaluated() {
        let now = 1_800_000_000.0
        let images = [
            SmartRules.Image(id: 1, rating: 5, label: "Red", pick: 1, capture: now - 86400 * 3, touch: now - 3600, format: "DNG", keywords: 0, path: "/p/a.dng"),
            SmartRules.Image(id: 2, rating: 0, label: "", pick: 0, capture: now - 86400 * 90, touch: now - 86400 * 10, format: "JPG", keywords: 2, path: "/p/b.jpg"),
            SmartRules.Image(id: 3, rating: 3, label: "Blue", pick: -1, capture: nil, touch: nil, format: "MOV", keywords: 1, path: "/p/c.mov"),
        ]
        func rule(_ combine: String = "intersect", _ rules: String...) -> String {
            "s = {\n" + rules.map { "\t{\n\($0)\t},\n" }.joined() + "\tcombine = \"\(combine)\",\n}"
        }
        XCTAssertEqual(SmartRules.members(rule("intersect", "criteria = \"rating\",\noperation = \">=\",\nvalue = 4,\n"), images: images, now: now), [1])
        XCTAssertEqual(SmartRules.members(rule("intersect", "criteria = \"labelColor\",\noperation = \"==\",\nvalue = 1,\n"), images: images, now: now), [1])
        XCTAssertEqual(SmartRules.members(rule("intersect", "criteria = \"keywords\",\noperation = \"empty\",\n"), images: images, now: now), [1])
        XCTAssertEqual(SmartRules.members(rule("intersect", "criteria = \"captureTime\",\noperation = \"inLast\",\nvalue = 1,\nvalue_units = \"months\",\n"),
                                          images: images, now: now), [1])
        XCTAssertEqual(SmartRules.members(rule("intersect", "criteria = \"fileFormat\",\noperation = \"==\",\nvalue = \"VIDEO\",\n"), images: images, now: now), [3])
        let two = ["criteria = \"rating\",\noperation = \">=\",\nvalue = 3,\n", "criteria = \"pick\",\noperation = \"==\",\nvalue = 1,\n"]
        XCTAssertEqual(SmartRules.members(rule("intersect", two[0], two[1]), images: images, now: now), [1])
        XCTAssertEqual(SmartRules.members(rule("union", two[0], two[1]), images: images, now: now), [1, 3])
        XCTAssertNil(SmartRules.members(rule("intersect", "criteria = \"colorProfile\",\noperation = \"==\",\nvalue = \"sRGB\",\n"), images: images, now: now))
        XCTAssertNil(SmartRules.members("s = {}", images: images, now: now))
    }

    func testCollectionsAreReadWithTheirSetsAndSmartOnesListed() throws {
        let path = NSTemporaryDirectory() + "collections-\(UUID().uuidString).lrcat"
        defer { try? FileManager.default.removeItem(atPath: path) }
        var db: OpaquePointer?
        XCTAssertEqual(sqlite3_open(path, &db), SQLITE_OK)
        let sql = """
        CREATE TABLE AgLibraryRootFolder(id_local INTEGER PRIMARY KEY, absolutePath TEXT);
        CREATE TABLE AgLibraryFolder(id_local INTEGER PRIMARY KEY, pathFromRoot TEXT, rootFolder INT);
        CREATE TABLE AgLibraryFile(id_local INTEGER PRIMARY KEY, baseName TEXT, extension TEXT, folder INT);
        CREATE TABLE Adobe_images(id_local INTEGER PRIMARY KEY, rootFile INT);
        CREATE TABLE AgLibraryCollection(id_local INTEGER PRIMARY KEY, name TEXT, creationId TEXT, parent INT);
        CREATE TABLE AgLibraryCollectionImage(id_local INTEGER PRIMARY KEY, collection INT, image INT);
        INSERT INTO AgLibraryRootFolder VALUES (1, '/photos/');
        INSERT INTO AgLibraryFolder VALUES (1, '', 1);
        INSERT INTO AgLibraryFile VALUES (1, 'a', 'jpg', 1);
        INSERT INTO Adobe_images VALUES (1, 1);
        INSERT INTO AgLibraryCollection VALUES (1, 'Trips', 'com.adobe.ag.library.group', NULL);
        INSERT INTO AgLibraryCollection VALUES (2, 'Iceland', 'com.adobe.ag.library.collection', 1);
        INSERT INTO AgLibraryCollection VALUES (3, 'Best', 'com.adobe.ag.library.smart_collection', NULL);
        INSERT INTO AgLibraryCollectionImage VALUES (1, 2, 1);
        INSERT INTO AgLibraryCollectionImage VALUES (2, 3, 1);
        """
        XCTAssertEqual(sqlite3_exec(db, sql, nil, nil, nil), SQLITE_OK)
        sqlite3_close(db)
        let r = Lightroom.collections(inCatalog: path)
        XCTAssertEqual(r.collections, ["Trips|Iceland": ["/photos/a.jpg"]])
        XCTAssertEqual(r.smart, ["Best"])
    }
}

final class LibraryRestoreTests: XCTestCase {
    private func make(_ path: String, _ n: Int) {
        var db: OpaquePointer?
        XCTAssertEqual(sqlite3_open(path, &db), SQLITE_OK)
        var sql = "CREATE TABLE images(id INTEGER);"
        for i in 0..<n { sql += "INSERT INTO images VALUES (\(i));" }
        XCTAssertEqual(sqlite3_exec(db, sql, nil, nil, nil), SQLITE_OK)
        sqlite3_close(db)
    }

    func testARestoreReplacesTheLibraryAndKeepsTheOldOne() throws {
        let dir = NSTemporaryDirectory() + "restore-\(UUID().uuidString)"
        try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(atPath: dir) }
        let lib = dir + "/library.db", bak = dir + "/old.db", bad = dir + "/bad.db"
        make(lib, 5); make(bak, 2)
        try "not a database".write(toFile: bad, atomically: true, encoding: .utf8)
        XCTAssertEqual(try LibraryRestore.check(bak), 2)
        XCTAssertThrowsError(try LibraryRestore.restore(library: lib, backup: bad))
        XCTAssertEqual(try LibraryRestore.check(lib), 5)
        let kept = try LibraryRestore.restore(library: lib, backup: bak)
        XCTAssertEqual(try LibraryRestore.check(lib), 2)
        XCTAssertEqual(try LibraryRestore.check(kept), 5)
    }
}

final class LocalAdjustmentTests: XCTestCase {
    func testEntriesAndHistoryRoundTrip() throws {
        var a = try XCTUnwrap(LocalAdjustment.new(.gradient, among: []))
        a.values["exposure.exposure"] = 1.5
        a.values["shadhi.shadows"] = 25
        a.rotation = 180; a.y = 0.4
        var b = try XCTUnwrap(LocalAdjustment.new(.ellipse, among: [a]))
        b.values["colorbalancergb.saturation_global"] = -40
        b.invert = true
        XCTAssertEqual([a.k, b.k], [1, 2])
        let entries = LocalAdjustment.stack([a, b])
        XCTAssertEqual(Set(entries.compactMap { $0["operation"] as? String }), ["exposure", "colorbalancergb", "shadhi"])
        XCTAssertTrue(entries.allSatisfy { ($0["create"] as? Bool) == true && $0["mask"] != nil })

        // what the engine would report back: params as `fields`, the mask beside them
        let history: [[String: Any]] = entries.map { e in
            var item: [String: Any] = ["operation": e["operation"]!, "multi_priority": e["multi_priority"]!, "enabled": true,
                                       "fields": e["params"]!]
            item["mask"] = e["mask"]
            return item
        }
        let back = LocalAdjustment.from(history: history)
        XCTAssertEqual(back.map(\.k), [1, 2])
        XCTAssertEqual(back[0].value("exposure.exposure"), 1.5, accuracy: 1e-9)
        XCTAssertEqual(back[0].value("shadhi.shadows"), 25, accuracy: 1e-9)
        XCTAssertEqual(back[0].kind, .gradient)
        XCTAssertEqual(back[0].rotation, 180)
        XCTAssertEqual(back[0].y, 0.4, accuracy: 1e-9)
        XCTAssertEqual(back[1].kind, .ellipse)
        XCTAssertTrue(back[1].invert)
        XCTAssertEqual(back[1].radiusX, 0.25, accuracy: 1e-9)

        // putting a module's sliders back to neutral switches its instance off; removing drops the adjustment
        var c = back[0]
        c.values["shadhi.shadows"] = 0
        XCTAssertTrue(c.entries().contains { ($0["operation"] as? String) == "shadhi" && ($0["enabled"] as? Bool) == false })
        c.removed = true
        XCTAssertTrue(c.entries().allSatisfy { ($0["enabled"] as? Bool) == false })
        XCTAssertNil(LocalAdjustment.new(.gradient, among: (1...6).map { LocalAdjustment(k: $0, kind: .gradient) }))
    }
}

final class ToneCurveTests: XCTestCase {
    func testEditingRules() throws {
        var c = ToneCurve()
        XCTAssertTrue(c.isIdentity)
        XCTAssertNil(c.entry())
        c.active = true
        XCTAssertEqual(c.entry()?["enabled"] as? Bool, false)

        let i = try XCTUnwrap(c.add(x: 0.5, y: 0.7))
        XCTAssertEqual(i, 1)
        XCTAssertNil(c.add(x: 0.505, y: 0.2))               // too close to the node at 0.5
        c.move(1, x: 0.99, y: 2)                            // clamped
        XCTAssertEqual(c.nodes[1].x, 0.99, accuracy: 1e-9)
        XCTAssertEqual(c.nodes[1].y, 1)
        c.move(0, x: 0.3, y: 0.1)                           // an end node only moves up and down
        XCTAssertEqual(c.nodes[0], CGPoint(x: 0, y: 0.1))
        c.remove(0); c.remove(2)
        XCTAssertEqual(c.nodes.count, 3)                    // the ends stay
        c.remove(1)
        XCTAssertEqual(c.nodes.count, 2)
        c.remove(0)
        XCTAssertEqual(c.nodes.count, 2)
        XCTAssertEqual(c.nearest(x: 0.01, y: 0.1), 0)
        XCTAssertNil(c.nearest(x: 0.5, y: 0.9))
    }

    func testEntryAndHistoryRoundTrip() throws {
        var c = ToneCurve()
        c.kind = "catmull"
        c.add(x: 0.25, y: 0.4)
        c.add(x: 0.75, y: 0.7)
        let e = try XCTUnwrap(c.entry())
        let curve = try XCTUnwrap(e["curve"] as? [String: Any])
        XCTAssertEqual(curve["type"] as? String, "catmull")
        let nodes = try XCTUnwrap(curve["nodes"] as? [[Double]])
        XCTAssertEqual(nodes.count, 4)
        let history: [[String: Any]] = [["operation": "rgbcurve", "multi_priority": 0, "enabled": true,
                                         "curves": [["channel": 0, "type": "catmull", "nodes": nodes.map { $0.map { NSNumber(value: $0) } }]]]]
        let back = ToneCurve.from(history: history)
        XCTAssertEqual(back.nodes, c.nodes)
        XCTAssertEqual(back.kind, "catmull")
        XCTAssertTrue(back.active)
        XCTAssertTrue(ToneCurve.from(history: [["operation": "rgbcurve", "enabled": false]]).isIdentity)

        // the drawn line passes through the nodes and never leaves the frame
        let pts = c.sample()
        XCTAssertEqual(pts.count, 65)
        XCTAssertEqual(pts[16].y, 0.4, accuracy: 1e-9)
        XCTAssertTrue(pts.allSatisfy { $0.y >= 0 && $0.y <= 1 })
    }
}


final class ProjectTests: XCTestCase {
    private func temp() -> URL {
        let d = FileManager.default.temporaryDirectory.appendingPathComponent("lhproj-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    func testCreateMakesTheFileAndItsLibraryBesideIt() throws {
        let d = temp()
        let p = try Project.create(d.appendingPathComponent("Holiday"))
        XCTAssertTrue(p.path!.lastPathComponent == "Holiday.lighthouse")
        XCTAssertTrue(FileManager.default.fileExists(atPath: p.path!.path))
        XCTAssertTrue(p.configDir.lastPathComponent == "Holiday.library")
        XCTAssertEqual(p.name, "Holiday")
        XCTAssertThrowsError(try Project.create(p.path!))
        XCTAssertEqual(try Project.load(p.path!).configDir, p.configDir)
        XCTAssertEqual(try Project.load(Project.create(d.appendingPathComponent("x"), name: "Wedding, June").path!).name, "Wedding, June")
    }

    func testRejectsWhatIsNotAProject() throws {
        let d = temp()
        for (i, bad) in ["{\"nope\": 1}", "not json", "{\"lighthouse_project\": 99}",
                         "{\"lighthouse_project\": 1, \"library\": \"../elsewhere\"}", "{\"lighthouse_project\": 1, \"library\": \"/etc\"}"].enumerated() {
            let f = d.appendingPathComponent("bad\(i).lighthouse")
            try bad.write(to: f, atomically: true, encoding: .utf8)
            XCTAssertThrowsError(try Project.load(f), bad)
        }
        XCTAssertThrowsError(try Project.load(d.appendingPathComponent("missing.lighthouse")))
    }

    func testRecentsKeepNewestFirstAndDropMissingFiles() throws {
        let d = temp()
        let r = RecentProjects(store: d.appendingPathComponent("cfg/recent.json"))
        XCTAssertTrue(r.items().isEmpty)
        let a = try Project.create(d.appendingPathComponent("a")), b = try Project.create(d.appendingPathComponent("b"))
        r.add(a); r.add(b); r.add(a)
        XCTAssertEqual(r.items().map(\.name), ["a", "b"])
        try FileManager.default.removeItem(at: b.path!)
        XCTAssertEqual(r.items().map(\.name), ["a"])
        r.remove(a.path!.path)
        XCTAssertTrue(r.items().isEmpty)
        try "garbage".write(to: r.store, atomically: true, encoding: .utf8)
        XCTAssertTrue(r.items().isEmpty)
        for i in 0..<(RecentProjects.maxCount + 4) { r.add(try Project.create(d.appendingPathComponent("p\(i)"))) }
        XCTAssertEqual(r.items().count, RecentProjects.maxCount)
    }

    func testAgoReadsNaturally() {
        XCTAssertEqual(RecentProjects.ago(100, now: 130), "just now")
        XCTAssertEqual(RecentProjects.ago(0, now: 300), "5 minutes ago")
        XCTAssertEqual(RecentProjects.ago(0, now: 3600), "1 hour ago")
        XCTAssertEqual(RecentProjects.ago(0, now: 86400), "yesterday")
        XCTAssertEqual(RecentProjects.ago(0, now: 86400 * 3), "3 days ago")
    }
}

final class ZoomMathTests: XCTestCase {
    func testZoomStopsAt1600AndFallsBackToFit() {
        XCTAssertEqual(ZoomMath.next(from: 1, steps: 1, fit: 0.3, limit: 16)!, 1.25, accuracy: 1e-9)
        XCTAssertEqual(ZoomMath.next(from: 12, steps: 5, fit: 0.3, limit: 16)!, 16, accuracy: 1e-9)
        XCTAssertEqual(ZoomMath.next(from: 0.5, steps: -1, fit: 0.3, limit: 16)!, 0.4, accuracy: 1e-9)
        XCTAssertNil(ZoomMath.next(from: 0.32, steps: -1, fit: 0.3, limit: 16), "reaching the fit size ends the zoom")
    }
}

final class MaskGeometryTests: XCTestCase {
    let box = CGRect(x: 0, y: 0, width: 300, height: 200)

    func testFitsAPictureIntoItsView() {
        let r = MaskGeometry.fit(view: CGSize(width: 400, height: 400), image: CGSize(width: 300, height: 200))
        XCTAssertEqual(Double(r.width), 400, accuracy: 1e-6)
        XCTAssertEqual(Double(r.height), 400.0 * 200 / 300, accuracy: 1e-6)
        XCTAssertEqual(MaskGeometry.fit(view: .zero, image: CGSize(width: 3, height: 2)), .zero)
    }

    func testADragDrawsANewMask() {
        func at(_ x: Double, _ y: Double) -> CGPoint { CGPoint(x: x, y: y) }
        let new = LocalAdjustment(k: 1, kind: .gradient)
        XCTAssertTrue(MaskGeometry.unplaced(MaskGeometry.drawOut(new, from: at(50, 50), to: at(53, 50), in: box)))      // a click is not a drag
        let g = MaskGeometry.drawOut(new, from: at(150, 20), to: at(150, 120), in: box)
        XCTAssertFalse(MaskGeometry.unplaced(g))
        XCTAssertEqual([g.x, g.y, g.rotation], [0.5, 0.35, 0])                                    // full at the top, where the drag began
        let e = MaskGeometry.drawOut(LocalAdjustment(k: 1, kind: .ellipse), from: at(150, 100), to: at(210, 140), in: box)
        XCTAssertEqual([e.x, e.y, e.radiusX, e.radiusY], [0.5, 0.5, 0.2, 0.3])
        XCTAssertFalse(MaskGeometry.unplaced(LocalAdjustment(k: 1, kind: .brush)))
    }

    func testGradientHandlesDragAndRotate() {
        var g = LocalAdjustment(k: 1, kind: .gradient)
        let h = MaskGeometry.handles(g, in: box)
        XCTAssertEqual(Double(h["anchor"]!.x), 150, accuracy: 1e-6)
        XCTAssertEqual(Double(h["rotate"]!.y), 100 - MaskGeometry.rotateReach, accuracy: 1e-6)   // rotation 0: full toward the top
        XCTAssertEqual(MaskGeometry.hitTest(g, in: box, at: CGPoint(x: 152, y: 98)), "anchor")
        XCTAssertNil(MaskGeometry.hitTest(g, in: box, at: CGPoint(x: 10, y: 10)))
        g = MaskGeometry.drag(g, handle: "anchor", to: CGPoint(x: 30, y: 50), in: box)
        XCTAssertEqual(g.x, 0.1, accuracy: 1e-6)
        XCTAssertEqual(g.y, 0.25, accuracy: 1e-6)
        g = MaskGeometry.drag(g, handle: "anchor", to: CGPoint(x: -50, y: 900), in: box)
        XCTAssertEqual(g.x, 0)
        XCTAssertEqual(g.y, 1)
        g.x = 0.5; g.y = 0.5
        g = MaskGeometry.drag(g, handle: "rotate", to: CGPoint(x: 100, y: 100), in: box)   // pointer left of the anchor
        XCTAssertEqual(g.rotation, 90, accuracy: 1e-6)
        g = MaskGeometry.drag(g, handle: "rotate", to: CGPoint(x: 150, y: 150), in: box)
        XCTAssertEqual(abs(g.rotation), 180, accuracy: 1e-6)
    }

    func testEllipseHandlesDragAndTilt() {
        var e = LocalAdjustment(k: 1, kind: .ellipse)                                       // radius 0.25 x 0.2, rotation 90
        let h = MaskGeometry.handles(e, in: box)
        XCTAssertEqual(Double(h["rx"]!.x), 150, accuracy: 1e-4)
        XCTAssertEqual(Double(h["rx"]!.y), 100 + 0.25 * 200, accuracy: 1e-4)                // rotation 90: the first radius runs down
        XCTAssertLessThan(Double(h["ry"]!.x), 150)
        e = MaskGeometry.drag(e, handle: "rx", to: CGPoint(x: 150, y: 180), in: box)
        XCTAssertEqual(e.radiusX, 0.4, accuracy: 1e-6)
        XCTAssertEqual(e.rotation, 90, accuracy: 1e-6)
        e = MaskGeometry.drag(e, handle: "rx", to: CGPoint(x: 200, y: 150), in: box)
        XCTAssertEqual(e.rotation, 45, accuracy: 1e-6)
        e = MaskGeometry.drag(e, handle: "ry", to: CGPoint(x: 210, y: 100), in: box)
        XCTAssertEqual(e.radiusY, 60.0 / 200, accuracy: 1e-6)
    }
}

final class ChannelCurveTests: XCTestCase {
    func testChannelCurvesAreTheirOwnInstance() throws {
        let none = [ToneCurve(), ToneCurve(), ToneCurve()]
        XCTAssertNil(ToneCurve.channelsEntry(none, wasActive: false))
        XCTAssertEqual(ToneCurve.channelsEntry(none, wasActive: true)?["enabled"] as? Bool, false)
        var red = ToneCurve()
        red.kind = "cubic"
        _ = red.add(x: 0.5, y: 0.7)
        let e = try XCTUnwrap(ToneCurve.channelsEntry([red, ToneCurve(), ToneCurve()], wasActive: false))
        XCTAssertEqual(e["multi_priority"] as? Int, 7)
        let curves = try XCTUnwrap(e["curve"] as? [[String: Any]])
        XCTAssertEqual(curves.count, 3)
        XCTAssertEqual(curves[0]["mode"] as? String, "independent")
        XCTAssertEqual(curves[0]["type"] as? String, "cubic")
        XCTAssertEqual((curves[2]["nodes"] as? [[Double]])?.count, 2)

        let history: [[String: Any]] = [["operation": "rgbcurve", "multi_priority": 7, "enabled": true,
            "curves": [["channel": 2, "type": "monotone", "nodes": [[NSNumber(value: 0.0), NSNumber(value: 0.0)], [NSNumber(value: 0.5), NSNumber(value: 0.4)], [NSNumber(value: 1.0), NSNumber(value: 1.0)]]]]]]
        let back = ToneCurve.channels(fromHistory: history)
        XCTAssertEqual(Double(back[2].nodes[1].y), 0.4, accuracy: 1e-9)
        XCTAssertTrue(back[0].isIdentity)
        XCTAssertTrue(ToneCurve.from(history: history).isIdentity)   // the linked curve ignores that instance
    }
}

final class UpdaterTests: XCTestCase {
    func testTagsAndOrder() {
        XCTAssertEqual(Updater.parseTag("v0.10.2"), [0, 10, 2])
        XCTAssertEqual(Updater.parseTag("0.5-rc1"), [0, 5, 0])
        XCTAssertNil(Updater.parseTag("nightly"))
        XCTAssertTrue(Updater.isNewer([0, 10, 0], than: [0, 9, 0]))
        XCTAssertFalse(Updater.isNewer([0, 4, 0], than: [0, 4, 0]))
    }

    func testReadsThePackageForThisMac() throws {
        let json = """
        {"tag_name":"v0.5.0","body":"Notes","assets":[
          {"name":"Lighthouse-0.5.0-win64.exe","size":5,"browser_download_url":"https://x/a.exe"},
          {"name":"Lighthouse-0.5.0-arm64.dmg","size":3,"browser_download_url":"https://x/a.dmg","digest":"sha256:ABC"}]}
        """
        let rel = try XCTUnwrap(Updater.parseRelease(Data(json.utf8), suffix: "-arm64.dmg"))
        XCTAssertEqual(rel.version, [0, 5, 0])
        XCTAssertEqual(rel.sha256, "ABC")
        XCTAssertEqual(rel.url.absoluteString, "https://x/a.dmg")
        XCTAssertNil(Updater.parseRelease(Data(json.utf8), suffix: "-x86_64.dmg"))
    }

    func testVerifyChecksSizeAndDigest() throws {
        let f = FileManager.default.temporaryDirectory.appendingPathComponent("upd-\(UUID().uuidString)")
        try Data([1, 2, 3]).write(to: f)
        let good = SHA256.hash(data: Data([1, 2, 3])).map { String(format: "%02x", $0) }.joined()
        func rel(_ size: Int, _ sha: String?) -> ReleaseInfo {
            ReleaseInfo(tag: "v1.0", version: [1, 0, 0], notes: "", name: "a", url: URL(string: "https://x")!, size: size, sha256: sha)
        }
        XCTAssertTrue(try Updater.verify(f, rel(3, good)))
        XCTAssertFalse(try Updater.verify(f, rel(3, "00")))
        XCTAssertFalse(try Updater.verify(f, rel(4, nil)))
    }

    func testTheSwapScriptWaitsThenReplacesAndRestarts() {
        let s = Updater.script(newApp: "/Volumes/x/L.app", bundle: "/Applications/It's.app", mount: "/tmp/m", pid: 42)
        XCTAssertTrue(s.contains("kill -0 42"))
        XCTAssertTrue(s.contains("'/Applications/It'\\''s.app'"))
        XCTAssertTrue(s.contains("open '/Applications/It'\\''s.app'"))
    }
}

final class BrushTests: XCTestCase {
    func testABrushSendsNothingUntilPaintedThenRoundTrips() throws {
        var a = try XCTUnwrap(LocalAdjustment.new(.brush, among: []))
        a.values["exposure.exposure"] = 1.0
        XCTAssertTrue(a.isEmpty)
        XCTAssertTrue(a.entries().isEmpty)

        let rect = CGRect(x: 10, y: 20, width: 400, height: 300)
        XCTAssertTrue(MaskGeometry.paint(&a, at: CGPoint(x: 50, y: 100), in: rect))
        XCTAssertFalse(MaskGeometry.paint(&a, at: CGPoint(x: 50.5, y: 100), in: rect))   // too close to the last point
        XCTAssertTrue(MaskGeometry.paint(&a, at: CGPoint(x: 150, y: 100), in: rect))
        a.brushSize = 0.08; a.hardness = 0.7; a.flow = 0.6
        let entries = a.entries()
        XCTAssertEqual(entries.count, 1)
        let mask = try XCTUnwrap(entries[0]["mask"] as? [String: Any])
        let shape = try XCTUnwrap((mask["shapes"] as? [[String: Any]])?.first)
        XCTAssertEqual(shape["type"] as? String, "brush")
        XCTAssertEqual((shape["points"] as? [[Double]])?.count, 2)
        XCTAssertTrue(MaskGeometry.handles(a, in: rect).isEmpty)

        let history: [[String: Any]] = [["operation": "exposure", "multi_priority": 1, "enabled": true,
                                         "fields": entries[0]["params"] as Any, "mask": mask]]
        let back = LocalAdjustment.from(history: history)
        XCTAssertEqual(back.count, 1)
        XCTAssertEqual(back[0].kind, .brush)
        XCTAssertEqual(back[0].points.count, 2)
        XCTAssertEqual(back[0].points[0][0], 0.1, accuracy: 1e-9)
        XCTAssertEqual(back[0].hardness, 0.7, accuracy: 1e-9)
        XCTAssertEqual(back[0].flow, 0.6, accuracy: 1e-9)
    }
}

final class SpotTests: XCTestCase {
    func testPlacingMovingAndEntries() throws {
        let r = CGRect(x: 10, y: 20, width: 400, height: 300)
        var s = SpotSet()
        XCTAssertTrue(s.entries().isEmpty)
        let a = try XCTUnwrap(s.add(at: CGPoint(x: 110, y: 120), in: r))
        XCTAssertEqual(s.spots[a].tx, 0.25, accuracy: 1e-9)
        XCTAssertGreaterThan(s.spots[a].sx, s.spots[a].tx)
        let edge = try XCTUnwrap(s.add(at: CGPoint(x: 400, y: 120), in: r))
        XCTAssertLessThan(s.spots[edge].sx, s.spots[edge].tx)
        XCTAssertNil(s.add(at: CGPoint(x: 5, y: 5), in: r))
        XCTAssertEqual(s.selected, edge)
        let onSource = try XCTUnwrap(s.hit(at: CGPoint(x: 10 + s.spots[a].sx * 400, y: 20 + s.spots[a].sy * 300), in: r))
        XCTAssertTrue(onSource.index == 0 && onSource.source)
        let onTarget = try XCTUnwrap(s.hit(at: CGPoint(x: 112, y: 121), in: r))
        XCTAssertTrue(onTarget.index == 0 && !onTarget.source)
        XCTAssertNil(s.hit(at: CGPoint(x: 200, y: 250), in: r))
        let was = s.spots[0]
        s.drag(0, source: true, from: was, by: CGSize(width: 40, height: 30), in: r)
        XCTAssertEqual(s.spots[0].tx, was.tx, accuracy: 1e-9)
        XCTAssertEqual(s.spots[0].sx, was.sx + 0.1, accuracy: 1e-9)
        s.drag(0, source: false, from: was, by: CGSize(width: 40, height: -30), in: r)
        XCTAssertEqual(s.spots[0].tx, 0.35, accuracy: 1e-9)
        s.select(0)
        s.change(radius: 0.05)
        XCTAssertEqual(s.spots[0].radius, 0.05, accuracy: 1e-9)
        XCTAssertNotEqual(s.spots[1].radius, 0.05)
        s.add(at: CGPoint(x: 200, y: 250), in: r)
        XCTAssertEqual(s.current?.radius, 0.05)
        s.removeSelected()
        XCTAssertEqual(s.spots.count, 2)
        XCTAssertNil(s.current)

        var sent = s.entries()
        XCTAssertEqual(sent.count, 1)
        XCTAssertEqual((sent[0]["spots"] as? [[String: Any]])?.count, 2)
        s.commit(sent)
        XCTAssertTrue(s.active)
        s.spots = []
        sent = s.entries()
        XCTAssertEqual(sent[0]["enabled"] as? Bool, false)
        s.commit(sent)
        XCTAssertTrue(s.entries().isEmpty)
    }

    func testReadsTheHistoryBack() {
        let history: [[String: Any]] = [["operation": "retouch", "multi_priority": 0, "enabled": true,
            "spots": [["algo": "clone", "target": [0.3, 0.4], "source": [0.6, 0.4], "radius": 0.05],
                      ["algo": "fill", "target": [0.1, 0.1], "radius": 0.02]]]]
        let back = SpotSet.from(history: history)
        XCTAssertTrue(back.active)
        XCTAssertEqual(back.spots.count, 1)
        XCTAssertEqual(back.spots[0].algo, "clone")
        XCTAssertEqual(back.spots[0].radius, 0.05, accuracy: 1e-9)
    }
}


final class IngestPresetTests: XCTestCase {
    func testPresetsAreSavedReplacedRemovedAndRemembered() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("lhp" + UUID().uuidString)
        let file = dir.appendingPathComponent("sub").appendingPathComponent("ingest.json")
        let p = IngestPresets(store: file)
        XCTAssertTrue(p.items().isEmpty)
        XCTAssertEqual(p.last(), "")
        p.save(IngestPreset(name: "Wedding", destination: "/photos/wed", rename: "{date}_{seq}.{ext}", backup: "/bak", style: "Warm", keywords: "wedding, 2026"))
        p.save(IngestPreset(name: "Travel", destination: "/photos/trip"))
        XCTAssertEqual(p.items().map(\.name), ["Wedding", "Travel"])
        XCTAssertEqual(p.get("Wedding")?.backup, "/bak")
        XCTAssertEqual(p.get("Travel")?.rename, "")
        XCTAssertEqual(p.last(), "Travel")
        p.save(IngestPreset(name: "Wedding", destination: "/new"))        // same name replaces and moves to the end
        XCTAssertEqual(p.items().map(\.name), ["Travel", "Wedding"])
        XCTAssertEqual(p.get("Wedding")?.destination, "/new")
        p.save(IngestPreset(name: "  "))
        XCTAssertEqual(p.items().count, 2)
        p.remember("Travel")
        XCTAssertEqual(IngestPresets(store: file).last(), "Travel")
        p.remove("Travel")
        XCTAssertEqual(p.last(), "")
        try "not json".write(to: file, atomically: true, encoding: .utf8)
        XCTAssertTrue(p.items().isEmpty)
    }
}

final class SlideshowTests: XCTestCase {
    func testALoopingShowComesRound() {
        var s = SlideshowState([1, 2, 3], interval: 3)
        XCTAssertEqual(s.current, 1); XCTAssertEqual(s.position, "1 / 3"); XCTAssertEqual(s.interval, 3)
        XCTAssertEqual(s.upcoming, 2)
        s.next(); s.next()
        XCTAssertEqual(s.current, 3); XCTAssertEqual(s.upcoming, 1)
        XCTAssertTrue(s.next()); XCTAssertEqual(s.current, 1)
        XCTAssertTrue(s.prev()); XCTAssertEqual(s.current, 3)
    }

    func testAShowThatDoesNotLoopStopsOnTheLastPhoto() {
        var s = SlideshowState([1, 2], loop: false)
        XCTAssertTrue(s.next()); XCTAssertEqual(s.current, 2); XCTAssertNil(s.upcoming)
        XCTAssertFalse(s.next()); XCTAssertFalse(s.playing)
        XCTAssertTrue(s.prev()); XCTAssertEqual(s.current, 1)
        XCTAssertTrue(s.toggle()); XCTAssertFalse(s.toggle())
    }

    func testShuffleKeepsEveryPhotoAndRepeatsWithTheSameSeed() {
        let a = SlideshowState([1, 2, 3, 4, 5, 6], shuffle: true, seed: 7)
        XCTAssertEqual(a.items.sorted(), [1, 2, 3, 4, 5, 6])
        XCTAssertNotEqual(a.items, [1, 2, 3, 4, 5, 6])
        XCTAssertEqual(a.items, SlideshowState([1, 2, 3, 4, 5, 6], shuffle: true, seed: 7).items)
    }

    func testSpeedStaysWithinTheChoices() {
        var s = SlideshowState([1], interval: 99)
        XCTAssertEqual(s.interval, 5); XCTAssertNil(s.upcoming)
        s.interval = 2; s.faster(); XCTAssertEqual(s.interval, 2); s.slower(); XCTAssertEqual(s.interval, 3)
        s.interval = 12; s.slower(); XCTAssertEqual(s.interval, 12)
        var e = SlideshowState<Int>([])
        XCTAssertFalse(e.next()); XCTAssertFalse(e.prev()); XCTAssertEqual(e.position, "0 / 0")
    }
}


final class LocationTests: XCTestCase {
    func testParsesRowsAndDropsUnusableOnes() {
        let text = """
        [{"imgid":1,"filename":"a.jpg","latitude":64.8,"longitude":-147.7},
         {"imgid":2,"filename":"b.jpg","latitude":95,"longitude":0},
         {"imgid":3,"filename":"c.jpg"}]
        """
        let rows = Location.parse(text)
        XCTAssertEqual(rows, [Location(id: 1, name: "a.jpg", latitude: 64.8, longitude: -147.7)])
    }

    func testNotJsonGivesNothing() {
        XCTAssertEqual(Location.parse("oops"), [])
        XCTAssertEqual(Location.parse("[]"), [])
    }
}


final class MaskNudgeTests: XCTestCase {
    func testMovesAndStaysOnThePicture() {
        let g = LocalAdjustment(k: 0, kind: .gradient)
        let n = MaskGeometry.nudge(g, dx: 1, dy: 0)
        XCTAssertEqual(n.x, g.x + MaskGeometry.nudgeStep, accuracy: 1e-9)
        XCTAssertEqual(n.y, g.y)
        XCTAssertEqual(MaskGeometry.nudge(g, dx: 1, dy: 0, fine: true).x, g.x + MaskGeometry.nudgeStep / 5, accuracy: 1e-9)
        var edge = g; edge.x = 0.999
        XCTAssertEqual(MaskGeometry.nudge(edge, dx: 1, dy: 0).x, 1)
    }

    func testTurnsAndSizes() {
        let g = LocalAdjustment(k: 0, kind: .gradient)
        XCTAssertEqual(MaskGeometry.nudge(g, dx: -1, dy: 0, resize: true).rotation, 355, accuracy: 1e-9)
        let e = LocalAdjustment(k: 0, kind: .ellipse)
        let big = MaskGeometry.nudge(e, dx: 0, dy: -1, resize: true)
        XCTAssertGreaterThan(big.radiusX, e.radiusX)
        XCTAssertLessThan(MaskGeometry.nudge(e, dx: 0, dy: 1, resize: true).radiusY, e.radiusY)
    }

    func testBrushStaysPut() {
        let b = LocalAdjustment(k: 0, kind: .brush)
        XCTAssertEqual(MaskGeometry.nudge(b, dx: 1, dy: 0).x, b.x)
    }
}

final class SubjectTests: XCTestCase {
    private let outline: [String: Any] = ["type": "path", "border": 0.003,
        "nodes": [[0.1, 0.1, 0.1, 0.1, 0.1, 0.1], [0.9, 0.1, 0.9, 0.1, 0.9, 0.1], [0.5, 0.9, 0.5, 0.9, 0.5, 0.9]]]

    func testModelChoice() {
        let list: [[String: Any]] = [["id": "d", "task": "denoise", "default": true], ["id": "a", "task": "mask"],
                                     ["id": "b", "task": "mask", "default": true, "status": "downloaded"]]
        XCTAssertEqual(LocalAdjustment.maskModel(list)?.id, "b")
        XCTAssertEqual(LocalAdjustment.maskModel(list)?.downloaded, true)
        XCTAssertEqual(LocalAdjustment.maskModel(Array(list[..<2]))?.id, "a")
        XCTAssertNil(LocalAdjustment.maskModel([list[0]]))
    }

    func testSelectionMatteRoundTrips() {
        guard var a = LocalAdjustment.subject(["type": "raster", "matte": "abc.png"], among: []) else { return XCTFail("no adjustment") }
        XCTAssertEqual(a.kind, .raster)
        a.values["exposure.exposure"] = 1
        let shapes = a.mask()["shapes"] as? [[String: Any]]
        XCTAssertEqual(shapes?.first?["matte"] as? String, "abc.png")
        XCTAssertTrue(MaskGeometry.handles(a, in: CGRect(x: 0, y: 0, width: 100, height: 100)).isEmpty)
        let back = LocalAdjustment.from(history: [["operation": "exposure", "multi_priority": 1, "enabled": true,
                                                   "fields": ["exposure": 1.0], "mask": a.mask()]])
        XCTAssertEqual(back.first?.matte, "abc.png")
    }

    func testSubjectBecomesAdjustment() {
        guard var a = LocalAdjustment.subject(outline, among: []) else { return XCTFail("no adjustment") }
        XCTAssertEqual(a.kind, .path)
        XCTAssertEqual(a.nodes.count, 3)
        a.values["exposure.exposure"] = 1
        let e = a.entries()
        let shape = ((e.first?["mask"] as? [String: Any])?["shapes"] as? [[String: Any]])?.first
        XCTAssertEqual(shape?["type"] as? String, "path")
        XCTAssertEqual((shape?["nodes"] as? [[Double]])?.count, 3)
        XCTAssertTrue(MaskGeometry.handles(a, in: CGRect(x: 0, y: 0, width: 100, height: 100)).isEmpty)
        let moved = MaskGeometry.nudge(a, dx: 1, dy: 0)
        XCTAssertEqual(moved.nodes, a.nodes)
        XCTAssertNil(LocalAdjustment.subject(["type": "brush"], among: []))
        let six = (1...6).map { LocalAdjustment(k: $0, kind: .gradient) }
        XCTAssertNil(LocalAdjustment.subject(outline, among: six))
    }

    func testFromHistory() {
        let item: [String: Any] = ["operation": "exposure", "multi_priority": 1, "enabled": true, "fields": ["exposure": 1.0],
                                   "mask": ["shapes": [outline], "opacity": 80, "invert": true]]
        let back = LocalAdjustment.from(history: [item])
        XCTAssertEqual(back.count, 1)
        XCTAssertEqual(back[0].kind, .path)
        XCTAssertEqual(back[0].nodes.count, 3)
        XCTAssertEqual(back[0].opacity, 80)
    }
}

final class CardTests: XCTestCase {
    private func touch(_ root: URL, _ path: String) throws {
        let f = root.appendingPathComponent(path)
        try FileManager.default.createDirectory(at: f.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data("x".utf8).write(to: f)
    }

    func testCardFolderAndCount() throws {
        let t = FileManager.default.temporaryDirectory.appendingPathComponent("cards-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: t) }
        let card = t.appendingPathComponent("EOS_DIGITAL")
        for i in 0..<3 { try touch(card, "DCIM/100CANON/IMG_000\(i).CR2") }
        try touch(card, "DCIM/100CANON/IMG_0000.JPG")
        try touch(card, "DCIM/100CANON/._IMG_0001.JPG")      // macOS resource fork debris
        try touch(card, "DCIM/100CANON/MVI_0001.THM")
        try touch(card, "MISC/AUTPRINT.MRK")
        let found = Cards.source(in: card)
        XCTAssertEqual(found?.folder.lastPathComponent, "DCIM")
        XCTAssertEqual(found?.count, 4)

        let lower = t.appendingPathComponent("SD")
        try touch(lower, "dcim/100/a.jpg")                     // FAT cards vary in case
        XCTAssertEqual(Cards.source(in: lower)?.count, 1)

        let empty = t.appendingPathComponent("EMPTY")
        try FileManager.default.createDirectory(at: empty.appendingPathComponent("DCIM/100CANON"), withIntermediateDirectories: true)
        XCTAssertNil(Cards.source(in: empty), "a card with nothing on it is not offered")

        let drive = t.appendingPathComponent("BACKUP")          // an external drive of photos is a library, not a card
        for i in 0..<5 { try touch(drive, "Photos/p\(i).jpg") }
        XCTAssertNil(Cards.source(in: drive))
        XCTAssertNil(Cards.source(in: t.appendingPathComponent("nope")))
    }

    func testMessage() {
        XCTAssertEqual(Cards.message(label: "EOS_DIGITAL", count: 1), "EOS_DIGITAL inserted: 1 photo")
        XCTAssertEqual(Cards.message(label: nil, count: 12), "A camera card inserted: 12 photos")
        XCTAssertEqual(Cards.message(label: "X", count: Cards.maxScan), "X inserted: many photos")
    }
}

/// The tablet companion's saved choices and the engine's status text.
final class CompanionTests: XCTestCase {
    func testNewPinIsSixDigits() {
        for _ in 0..<50 { XCTAssertTrue(CompanionSettings.isValid(pin: CompanionSettings.newPin())); XCTAssertEqual(CompanionSettings.newPin().count, 6) }
    }

    func testDefaultsAreOffWithASteadyPort() {
        let d = UserDefaults(suiteName: "lh-companion-test-1")!
        d.removePersistentDomain(forName: "lh-companion-test-1")
        let s = CompanionSettings.load(d)
        XCTAssertFalse(s.on)
        XCTAssertEqual(s.port, 8765)
        XCTAssertEqual(s.pin.count, 6)
    }

    func testChoicesAreRemembered() {
        let d = UserDefaults(suiteName: "lh-companion-test-2")!
        d.removePersistentDomain(forName: "lh-companion-test-2")
        var s = CompanionSettings()
        s.on = true; s.pin = "123456"; s.port = 9000
        s.save(d)
        XCTAssertEqual(CompanionSettings.load(d), s)
        d.set("12ab", forKey: "companionPin")     // a damaged PIN is replaced
        XCTAssertTrue(CompanionSettings.isValid(pin: CompanionSettings.load(d).pin))
    }

    func testStatusParses() {
        let t = "{\"running\":true,\"port\":8765,\"pin\":\"042042\",\"clients\":2,\"urls\":[\"http://10.0.0.5:8765/\"]}"
        let s = CompanionStatus.parse(t)
        XCTAssertTrue(s.running); XCTAssertEqual(s.port, 8765); XCTAssertEqual(s.pin, "042042"); XCTAssertEqual(s.clients, 2)
        XCTAssertEqual(s.urls, ["http://10.0.0.5:8765/"])
        XCTAssertFalse(CompanionStatus.parse("not json").running)
    }
}

/// The merge window's settings table and the recipe the engine reports.
final class MergeSettingsTests: XCTestCase {
    func testDefaultsMatchTheEngine() {
        XCTAssertEqual(MergeSettings.defaults("hdr"), ["align": 1, "contrast": 1, "saturation": 1, "exposure": 0, "quality": 95])
        XCTAssertEqual(MergeSettings.defaults("panorama"), ["confidence": 0.6, "crop": 1, "scans": 0, "quality": 95])
    }

    func testStoredSettingsStayInRange() {
        let m = MergeSettings.merged("hdr", ["contrast": 9, "quality": 10, "nonsense": 4])
        XCTAssertEqual(m["contrast"], 2)
        XCTAssertEqual(m["quality"], 50)
        XCTAssertNil(m["nonsense"])
        XCTAssertEqual(m["align"], 1)
    }

    func testRecordParsesAndKnowsWhenItCanBeRedone() {
        let t = "{\"mode\":\"panorama\",\"settings\":{\"confidence\":0.3,\"crop\":0},\"hide_sources\":true,\"sources\":[{\"present\":true},{\"present\":true}]}"
        let r = MergeRecord.parse(t)
        XCTAssertEqual(r?.mode, "panorama")
        XCTAssertEqual(r?.settings["confidence"], 0.3)
        XCTAssertEqual(r?.hideSources, true)
        XCTAssertEqual(r?.canRedo, true)
        XCTAssertEqual(MergeRecord.parse("{\"mode\":\"hdr\",\"sources\":[{\"present\":true},{\"present\":false}]}")?.canRedo, false)
        XCTAssertNil(MergeRecord.parse("not json"))
    }
}

/// The photos-not-found window's logic.
final class RelinkTests: XCTestCase {
    func testLastPartReadsAnySystemsPath() {
        XCTAssertEqual(RollInfo.lastPart("/Users/me/Photos/Trip"), "Trip")
        XCTAssertEqual(RollInfo.lastPart("D:\\Photos\\Trip\\"), "Trip")
        XCTAssertEqual(RollInfo.lastPart(""), "")
    }

    func testFolderStatusSentence() {
        let rows = FolderStatus.parse("[{\"film_roll\":1,\"folder\":\"/v/Alaska\",\"state\":\"offline\"},{\"film_roll\":2,\"folder\":\"D:\\\\Utah\",\"state\":\"missing\"}]") ?? []
        XCTAssertEqual(rows.map(\.state), ["offline", "missing"])
        XCTAssertTrue(FolderStatus.summary(rows).hasPrefix("Network share or drive disconnected (Alaska)"))
        XCTAssertEqual(FolderStatus.summary([rows[1]]), "The photos in Utah were moved or deleted.")
        XCTAssertEqual(FolderStatus.summary([FolderStatus(id: 1, folder: "/a", state: "ok")]), "")
    }

    func testCandidatesTryTheFolderOfTheSameNameFirst() {
        let r = RollInfo(id: 1, name: "", folder: "D:\\Photos\\Trip", images: 1, inProject: false)
        XCTAssertEqual(RollInfo.candidates(r, parent: "/Volumes/Photos"), ["/Volumes/Photos/Trip", "/Volumes/Photos"])
    }

    func testParseKeepsTheFields() {
        let r = RollInfo.parse("[{\"film_roll\":7,\"name\":\"Trip\",\"folder\":\"/p/Trip\",\"images\":4,\"in_project\":true}]")
        XCTAssertEqual(r, [RollInfo(id: 7, name: "Trip", folder: "/p/Trip", images: 4, inProject: true)])
    }
}

/// A project on a network share works from a copy on this disk and writes it back.
final class ProjectSyncTests: XCTestCase {
    private func temp() -> URL {
        let d = FileManager.default.temporaryDirectory.appendingPathComponent("lh-sync-" + UUID().uuidString)
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    private func project(_ root: URL) -> Project {
        let share = root.appendingPathComponent("share/P.library"), work = root.appendingPathComponent("work/P.library")
        try? FileManager.default.createDirectory(at: share, withIntermediateDirectories: true)
        write("{}", root.appendingPathComponent("share/P.lighthouse"))     // the write back looks for it
        return Project(path: root.appendingPathComponent("share/P.lighthouse"), name: "P", configDir: work, remote: share)
    }

    private func write(_ text: String, _ url: URL, age: TimeInterval = 0) {
        try? text.write(to: url, atomically: true, encoding: .utf8)
        try? FileManager.default.setAttributes([.modificationDate: Date().addingTimeInterval(age)], ofItemAtPath: url.path)
    }

    private func read(_ url: URL) -> String? { try? String(contentsOf: url, encoding: .utf8) }

    func testNothingIsWrittenIntoAnUnpluggedShare() throws {
        let root = temp(); defer { try? FileManager.default.removeItem(at: root) }
        let p = project(root)
        write("v1", p.remote!.appendingPathComponent("library.db"), age: -100)
        _ = try ProjectSync.prepare(p)
        write("v2", p.configDir.appendingPathComponent("library.db"))
        try FileManager.default.removeItem(at: root.appendingPathComponent("share"))     // an unmounted share leaves
        try FileManager.default.createDirectory(at: p.remote!, withIntermediateDirectories: true)   // an empty folder
        XCTAssertFalse(ProjectSync.push(p))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: p.remote!.path), [])
    }

    func testFirstOpenCopiesTheCatalogAndPushWritesItBack() throws {
        let root = temp(); defer { try? FileManager.default.removeItem(at: root) }
        let p = project(root)
        write("v1", p.remote!.appendingPathComponent("library.db"), age: -100)
        write("keep", p.remote!.appendingPathComponent(".hidden"))
        XCTAssertNil(try ProjectSync.prepare(p))
        XCTAssertEqual(read(p.configDir.appendingPathComponent("library.db")), "v1")
        XCTAssertNil(read(p.configDir.appendingPathComponent(".hidden")))                 // scratch is not state
        write("v2", p.configDir.appendingPathComponent("library.db"))
        XCTAssertTrue(ProjectSync.push(p))
        XCTAssertEqual(read(p.remote!.appendingPathComponent("library.db")), "v2")
    }

    func testChangeOnTheShareAloneIsTaken() throws {
        let root = temp(); defer { try? FileManager.default.removeItem(at: root) }
        let p = project(root)
        write("v1", p.remote!.appendingPathComponent("library.db"), age: -100)
        _ = try ProjectSync.prepare(p)
        write("changed on share", p.remote!.appendingPathComponent("library.db"), age: -10)
        XCTAssertNil(try ProjectSync.prepare(p))
        XCTAssertEqual(read(p.configDir.appendingPathComponent("library.db")), "changed on share")
    }

    func testChangeOnBothSidesKeepsTheLocalVersionBeside() throws {
        let root = temp(); defer { try? FileManager.default.removeItem(at: root) }
        let p = project(root)
        write("v1", p.remote!.appendingPathComponent("library.db"), age: -100)
        _ = try ProjectSync.prepare(p)
        write("local edit!", p.configDir.appendingPathComponent("library.db"), age: -20)
        write("share edit", p.remote!.appendingPathComponent("library.db"), age: -10)
        let note = try ProjectSync.prepare(p)
        XCTAssertNotNil(note)
        XCTAssertEqual(read(p.configDir.appendingPathComponent("library.db")), "share edit")
        let siblings = try FileManager.default.contentsOfDirectory(atPath: p.configDir.deletingLastPathComponent().path)
        XCTAssertTrue(siblings.contains { $0.contains(".conflict-") })
    }

    func testAwayShareFailsPushQuietly() {
        let root = temp(); defer { try? FileManager.default.removeItem(at: root) }
        var p = project(root)
        write("x", p.configDir.deletingLastPathComponent().appendingPathComponent("a"))
        p.remote = URL(fileURLWithPath: "/proc/definitely/not/here")
        XCTAssertFalse(ProjectSync.push(p))
    }

    func testWorkDirIsPerProjectFile() {
        let a = ProjectSync.workDir(for: URL(fileURLWithPath: "/Volumes/s/A.lighthouse"), base: URL(fileURLWithPath: "/w"))
        let b = ProjectSync.workDir(for: URL(fileURLWithPath: "/Volumes/t/A.lighthouse"), base: URL(fileURLWithPath: "/w"))
        XCTAssertNotEqual(a, b)
        XCTAssertTrue(a.lastPathComponent.hasPrefix("A-") && a.lastPathComponent.hasSuffix(".library"))
    }
}

final class EngineDeathTests: XCTestCase {
    func testDeathIsDescribedByStatusAndLastWords() {
        XCTAssertEqual(Engine.describeDeath(status: 3, signalled: false, tail: "\n \n"), "The engine exited with status 3.")
        XCTAssertTrue(Engine.describeDeath(status: SIGSEGV, signalled: true, tail: "boom\n\ntrace").hasPrefix("The engine was ended by signal 11 (SIGSEGV)."))
        XCTAssertTrue(Engine.describeDeath(status: 1, signalled: false, tail: "boom\n\ntrace").hasSuffix("boom\ntrace"))
    }
}

final class DenoiseRunTests: XCTestCase {
    func testWhatTheBarAndTheMessageSay() {
        XCTAssertTrue(DenoiseRun.isRaw("/x/a.CR3") && !DenoiseRun.isRaw("/x/a.jpg"))
        var r = DenoiseRun(total: 1)
        r.fraction = 0.345
        XCTAssertEqual(r.progress.text, "Denoising, 34%")
        r.finished(7)
        XCTAssertTrue(r.isOver)
        XCTAssertEqual(r.summary, "The denoised photo is ready")
        r = DenoiseRun(total: 4)
        r.finished(7)
        r.fraction = 0.5
        XCTAssertEqual(r.progress.text, "Denoising 2 of 4")
        XCTAssertEqual(r.progress.fraction, 0.375, accuracy: 1e-9)
        r.wentWrong("not a raw photo")
        r.cancelled = true
        XCTAssertEqual(r.summary, "Denoise stopped after 1 of 4 photos")
        r = DenoiseRun(total: 2)
        r.finished(7)
        r.wentWrong("not a raw photo")
        XCTAssertEqual(r.summary, "Denoised 1 of 2 photos. The first problem: not a raw photo")
    }
}

final class ExportRunTests: XCTestCase {
    private let folder = URL(fileURLWithPath: "/x/Wedding prints")

    func testOneBadPhotoDoesNotEndTheBatch() {
        var r = ExportRun(total: 5, folder: folder)
        r.exported()
        r.wentWrong("the file is missing")
        XCTAssertFalse(r.isOver)
        XCTAssertEqual(ExportRun.progress([r]).text, "Exporting 3 of 5")
        for _ in 0..<3 { r.exported() }
        XCTAssertTrue(r.isOver)
        XCTAssertEqual(r.summary.text, "Exported 4 of 5 photos to Wedding prints. The first problem: the file is missing")
    }

    func testGivesUpWhenNothingWorks() {
        var r = ExportRun(total: 200, folder: folder)
        for _ in 0..<3 { r.wentWrong("disk full") }
        XCTAssertTrue(r.isOver)
        XCTAssertEqual(r.summary.text, "Export failed: disk full")
        XCTAssertFalse(r.summary.anyDone)
    }

    func testStopped() {
        var r = ExportRun(total: 20, folder: folder)
        r.exported()
        r.cancelled = true
        XCTAssertTrue(r.isOver)
        XCTAssertEqual(r.summary.text, "Export stopped after 1 of 20 photos")
    }
}

final class CullUndoTests: XCTestCase {
    func testStarsComeBackBeforeTheRejectFlag() {
        let old = CullState(rating: 3, rejected: false, labels: [], flagged: false)
        let now = CullState(rating: 3, rejected: true, labels: [], flagged: false)
        let c = CullUndo.calls([(1, old, now)])
        XCTAssertEqual(c.map(\.tool), ["set_rating"])
        XCTAssertEqual(c[0].args["rating"] as? Int, 3)
    }

    func testRejectedPhotosAreRejectedAgainAfterTheirStars() {
        let old = CullState(rating: 2, rejected: true, labels: [], flagged: false)
        let now = CullState(rating: 5, rejected: false, labels: [], flagged: false)
        let c = CullUndo.calls([(7, old, now)])
        XCTAssertEqual(c.count, 2)
        XCTAssertEqual(c[1].args["reject"] as? Bool, true)
    }

    func testFlagsAndLabelsAreRestored() {
        let old = CullState(rating: 0, rejected: false, labels: ["red"], flagged: true)
        let now = CullState(rating: 0, rejected: false, labels: ["blue"], flagged: false)
        let c = CullUndo.calls([(4, old, now)])
        XCTAssertEqual(c.first { $0.tool == "tag_images" }?.args["remove"] as? Bool, false)
        XCTAssertEqual(c.filter { $0.tool == "set_color_label" }.compactMap { $0.args["color"] as? String }, ["blue", "red"])
    }

    func testNothingChangedIsNoCalls() {
        let s = CullState(rating: 1, rejected: false, labels: [], flagged: false)
        XCTAssertTrue(CullUndo.calls([(1, s, s)]).isEmpty)
    }
}

final class AiRemoveTests: XCTestCase {
    func testPaintedStrokesAreCoveredAndNotCopiedFrom() {
        let line = [(x: 0.3, y: 0.5), (x: 0.5, y: 0.5)]
        let spots = AiRemove.plan(painted: [line], radius: 0.02, aspect: 1, pixels: nil)
        XCTAssertGreaterThan(spots.count, 3)
        for x in [0.3, 0.4, 0.5] { XCTAssertTrue(spots.contains { hypot($0.tx - x, $0.ty - 0.5) <= $0.radius }) }
        XCTAssertEqual(AiRemove.plan(painted: [[(x: 0.6, y: 0.6)]], radius: 0.03, aspect: 1.5, pixels: nil).count, 1)
        let all = (0...10).map { y in [(x: 0.0, y: Double(y) / 10), (x: 1.0, y: Double(y) / 10)] }
        XCTAssertTrue(AiRemove.plan(painted: all, radius: 0.1, aspect: 1, pixels: nil).isEmpty)
    }

    /// A square outline around (cx, cy), half-width h, as straight-edged Bezier nodes.
    private func square(_ cx: Double, _ cy: Double, _ h: Double) -> [[Double]] {
        [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h)].map { [$0.0, $0.1, $0.0, $0.1, $0.0, $0.1] }
    }

    func testASmallObjectGetsOneCircleOverIt() {
        let spots = AiRemove.plan(nodes: square(0.5, 0.5, 0.03), aspect: 1.5, pixels: nil)
        XCTAssertEqual(spots.count, 1)
        XCTAssertEqual(spots[0].tx, 0.5, accuracy: 0.01)
        XCTAssertEqual(spots[0].algo, "heal")
        XCTAssertGreaterThan(abs(spots[0].sx - spots[0].tx), 0.01)      // it copies from somewhere else
    }

    func testABigObjectIsTiledAndAHugeOneRefused() {
        let tiled = AiRemove.plan(nodes: square(0.5, 0.5, 0.15), aspect: 1, pixels: nil)
        XCTAssertGreaterThan(tiled.count, 1)
        XCTAssertTrue(tiled.allSatisfy { $0.algo == "clone" })       // overlapping circles copy
        XCTAssertTrue(AiRemove.plan(nodes: square(0.5, 0.5, 0.4), aspect: 1, pixels: nil).isEmpty)
    }

    func testTheSourceIsFoundOutsideTheObjectAndPrefersLikePixels() {
        // left half dark, right half bright; the object sits in the right half, so the source must come from the right
        let w = 60, h = 40
        var rgb = [UInt8](repeating: 0, count: w * h * 3)
        for y in 0..<h { for x in 0..<w { let v: UInt8 = x < w / 2 ? 20 : 220; for c in 0..<3 { rgb[3 * (y * w + x) + c] = v } } }
        let spots = AiRemove.plan(nodes: square(0.75, 0.5, 0.04), aspect: 1.5, pixels: AiRemove.Pixels(width: w, height: h, rgb: rgb))
        XCTAssertEqual(spots.count, 1)
        XCTAssertGreaterThan(spots[0].sx, 0.5)
    }
}

final class BrushStrokeTests: XCTestCase {
    private func stroke(_ a: inout LocalAdjustment, _ pts: [[Double]], subtract: Bool = false) {
        a.beginStroke(subtract: subtract)
        a.points += pts
    }

    func testPressesMakeSeparateStrokesWithTheirOwnBrush() {
        var a = LocalAdjustment(k: 1, kind: .brush)
        a.brushSize = 0.05
        stroke(&a, [[0.1, 0.1], [0.2, 0.1]])
        a.brushSize = 0.1
        stroke(&a, [[0.8, 0.8], [0.9, 0.8]])
        XCTAssertEqual(a.strokes.count, 2)
        XCTAssertEqual(a.strokeBrush(0).size, 0.05)
        XCTAssertEqual(a.strokeBrush(1).size, 0.1)
        let shapes = a.mask()["shapes"] as? [[String: Any]]
        XCTAssertEqual(shapes?.count, 2)
        XCTAssertEqual((shapes?[0]["points"] as? [[Double]])?.count, 2)
    }

    func testErasingIsSentAsSubtractAndAnOnlyErasedBrushHasNoMask() {
        var a = LocalAdjustment(k: 1, kind: .brush)
        stroke(&a, [[0.5, 0.5]], subtract: true)
        XCTAssertTrue(a.isEmpty)
        stroke(&a, [[0.4, 0.4]])
        XCTAssertFalse(a.isEmpty)
        let shapes = a.mask()["shapes"] as? [[String: Any]]
        XCTAssertEqual(shapes?[0]["op"] as? String, "subtract")
        XCTAssertNil(shapes?[1]["op"])
    }

    func testStrengthenAndFeatherAreInTheMaskOnlyWhenSet() {
        var a = LocalAdjustment(k: 1, kind: .brush)
        stroke(&a, [[0.5, 0.5]])
        XCTAssertNil(a.mask()["strengthen"])
        XCTAssertNil(a.mask()["feather"])
        a.strengthen = true; a.feather = 0.3
        XCTAssertEqual(a.mask()["strengthen"] as? Bool, true)
        XCTAssertEqual(a.mask()["feather"] as? Double, 0.3)
        var g = LocalAdjustment(k: 2, kind: .ellipse)
        g.feather = 0.2
        XCTAssertEqual(g.mask()["feather"] as? Double, 0.2)
    }

    func testStrokesComeBackFromHistory() {
        var a = LocalAdjustment(k: 1, kind: .brush)
        stroke(&a, [[0.1, 0.1], [0.2, 0.2]])
        stroke(&a, [[0.7, 0.7]], subtract: true)
        a.strengthen = true; a.feather = 0.1
        a.values["exposure.exposure"] = 1
        let history: [[String: Any]] = [["operation": "exposure", "multi_priority": 1, "enabled": true, "mask": a.mask(),
                                         "fields": ["exposure": 1.0]]]
        let back = LocalAdjustment.from(history: history)
        XCTAssertEqual(back.count, 1)
        XCTAssertEqual(back[0].strokes.count, 2)
        XCTAssertTrue(back[0].strokeBrush(1).subtract)
        XCTAssertTrue(back[0].strengthen)
        XCTAssertEqual(back[0].feather, 0.1, accuracy: 1e-9)
    }

    func testTheFilmstripRunsOldestFirstWithUndatedPhotosLast() {
        let photos = [(taken: 0, name: "a.jpg", id: 1), (taken: 500, name: "b10.jpg", id: 2), (taken: 100, name: "z.jpg", id: 3),
                      (taken: 500, name: "B02.jpg", id: 4)]
        XCTAssertEqual(photos.sorted(by: FilmstripOrder.before).map(\.id), [3, 4, 2, 1])
    }

    func testPaintingPastAFullStrokeCarriesOnInANewOne() {
        var a = LocalAdjustment(k: 1, kind: .brush)
        let r = CGRect(x: 0, y: 0, width: 1000, height: 1000)
        a.beginStroke()
        for i in 0..<2500 {
            XCTAssertTrue(MaskGeometry.paint(&a, at: CGPoint(x: 100 + i % 80 * 10, y: 100 + i / 80 * 25), in: r), "point \(i)")
        }
        XCTAssertEqual(a.strokes.map(\.count), [900, 900, 702])
        XCTAssertEqual(a.strokes[0].last, a.strokes[1].first)
    }

    func testAPaintedPointFollowsAStrokeBreakWithoutTheDistanceCheck() {
        var a = LocalAdjustment(k: 1, kind: .brush)
        let r = CGRect(x: 0, y: 0, width: 100, height: 100)
        a.beginStroke()
        XCTAssertTrue(MaskGeometry.paint(&a, at: CGPoint(x: 50, y: 50), in: r))
        a.beginStroke()
        XCTAssertTrue(MaskGeometry.paint(&a, at: CGPoint(x: 50, y: 50), in: r))     // same place, new stroke
        XCTAssertEqual(a.strokes.count, 2)
    }
}

final class ErrorLogTests: XCTestCase {
    func testAnErrorIsAppendedWithItsDetails() throws {
        let old = ErrorLog.file
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("lh-err-" + UUID().uuidString)
        ErrorLog.file = dir.appendingPathComponent("app-errors.log")
        defer { try? FileManager.default.removeItem(at: dir); ErrorLog.file = old }
        ErrorLog.write("first", "boom\nsecond line")
        ErrorLog.write("again", "x")
        let text = try String(contentsOf: ErrorLog.file, encoding: .utf8)
        XCTAssertTrue(text.contains("first") && text.contains("boom") && text.contains("again"))
    }

    func testCombinedMasksLoadAsTheyWereSaved() throws {
        var a = LocalAdjustment(k: 1, kind: .raster)
        a.matte = "x.png"; a.invert = true
        a.values["exposure.exposure"] = 1
        var radial = LocalAdjustment(k: 1, kind: .ellipse); radial.x = 0.3
        var brush = LocalAdjustment(k: 1, kind: .brush)
        for y in [0.2, 0.3] { brush.beginStroke(); brush.points += [[0.6, y], [0.8, y]] }
        XCTAssertEqual(a.combine(.add, radial), 1)
        XCTAssertEqual(a.combine(.subtract, LocalAdjustment(k: 1, kind: .gradient)), 2)
        XCTAssertEqual(a.combine(.add, brush), 3)
        var eraser = a.erasing
        eraser.beginStroke(); eraser.points.append([0.1, 0.8])
        a.eraser = [eraser]
        a.limit = LocalAdjustment.RangeSpec(.luminance)
        let shapes = try XCTUnwrap(a.mask()["shapes"] as? [[String: Any]])
        XCTAssertEqual(shapes.map { $0["op"] as? String ?? "add" }, ["add", "add", "subtract", "add", "add", "subtract", "intersect"])
        let item: [String: Any] = ["operation": "exposure", "multi_priority": 1, "enabled": true, "fields": ["exposure": 1.0], "mask": a.mask()]
        let sent = try JSONSerialization.jsonObject(with: JSONSerialization.data(withJSONObject: [item])) as? [[String: Any]]
        let back = try XCTUnwrap(LocalAdjustment.from(history: XCTUnwrap(sent)).first)
        XCTAssertEqual(back.parts.map(\.name), ["Plus radial", "Without linear gradient", "Plus brush"])
        XCTAssertEqual(back.parts[0].shape.x, 0.3, accuracy: 1e-9)
        XCTAssertEqual(back.parts[2].shape.strokes.count, 2)
        XCTAssertEqual(back.eraser.first?.strokes.count, 1)
        XCTAssertTrue(back.kind == .raster && back.invert && back.limit?.type == .luminance)
        let twin = try XCTUnwrap(back.duplicate(among: [back]))
        XCTAssertEqual(twin.k, 2)
        XCTAssertEqual(twin.parts.map(\.shape.k), [2, 2, 2])
        XCTAssertTrue(twin.activeOps.isEmpty)
    }
}

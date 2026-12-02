import CoreGraphics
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
        XCTAssertEqual(p.group, "darktable / camera styles / Canon")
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
}

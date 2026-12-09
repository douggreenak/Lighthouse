import Foundation
import XCTest
@testable import LighthouseCore

final class ZipDeltaTests: XCTestCase {
    var root: URL!

    override func setUpWithError() throws {
        root = FileManager.default.temporaryDirectory.appendingPathComponent("lh-zd-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: root) }

    private func text(_ s: String) -> Data { Data(String(repeating: s, count: 300).utf8) }

    private func makeApp(_ name: String, _ files: [String: Data]) throws -> URL {
        let app = root.appendingPathComponent(name).appendingPathComponent("Lighthouse.app")
        for (p, d) in files {
            let u = app.appendingPathComponent(p)
            try FileManager.default.createDirectory(at: u.deletingLastPathComponent(), withIntermediateDirectories: true)
            try d.write(to: u)
        }
        try FileManager.default.createSymbolicLink(atPath: app.appendingPathComponent("Contents/link").path, withDestinationPath: "MacOS/a")
        return app
    }

    private func zip(_ app: URL, _ out: String) throws -> Data {
        let z = root.appendingPathComponent(out)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
        p.arguments = ["-c", "-k", "--norsrc", "--noextattr", "--keepParent", app.path, z.path]
        try p.run(); p.waitUntilExit()
        return try Data(contentsOf: z)
    }

    private func serve(_ zip: Data, log: Log? = nil) -> RangeFetch {
        return { offset, length in
            let n = min(length, zip.count - offset)
            log?.add(n)
            return zip.subdata(in: offset..<(offset + n))
        }
    }

    final class Log: @unchecked Sendable { var total = 0; func add(_ n: Int) { total += n } }

    func testOnlyChangedFilesAreFetched() async throws {
        let old = try makeApp("old", ["Contents/MacOS/a": text("alpha "), "Contents/MacOS/b": text("beta "), "Contents/Resources/c.txt": text("gamma ")])
        let new = try makeApp("new", ["Contents/MacOS/a": text("alpha changed "), "Contents/MacOS/b": text("beta "), "Contents/Resources/c.txt": text("gamma "), "Contents/Resources/d.txt": text("added ")])
        let data = try zip(new, "new.zip")
        let entries = try await ZipDelta.readDirectory(size: data.count, fetch: serve(data))
        let need = try ZipDelta.changed(entries, bundle: old)
        XCTAssertEqual(Set(need.map { $0.name }), ["Lighthouse.app/Contents/MacOS/a", "Lighthouse.app/Contents/Resources/d.txt"])

        let log = Log()
        try await ZipDelta.download(need, fetch: serve(data, log: log), into: old)
        try ZipDelta.removeStale(entries, from: old)
        XCTAssertLessThan(log.total, data.count)
        XCTAssertEqual(try Data(contentsOf: old.appendingPathComponent("Contents/MacOS/a")), text("alpha changed "))
        XCTAssertEqual(try Data(contentsOf: old.appendingPathComponent("Contents/Resources/d.txt")), text("added "))
        XCTAssertEqual(try FileManager.default.destinationOfSymbolicLink(atPath: old.appendingPathComponent("Contents/link").path), "MacOS/a")
        XCTAssertTrue(try ZipDelta.changed(entries, bundle: old).isEmpty)
    }

    func testFilesTheNewVersionDroppedAreRemoved() async throws {
        let old = try makeApp("old", ["Contents/MacOS/a": text("alpha "), "Contents/Resources/gone.txt": text("x ")])
        let new = try makeApp("new", ["Contents/MacOS/a": text("alpha ")])
        let data = try zip(new, "new.zip")
        let entries = try await ZipDelta.readDirectory(size: data.count, fetch: serve(data))
        try ZipDelta.removeStale(entries, from: old)
        XCTAssertFalse(FileManager.default.fileExists(atPath: old.appendingPathComponent("Contents/Resources/gone.txt").path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: old.appendingPathComponent("Contents/MacOS/a").path))
    }

    func testADamagedDownloadIsRefused() async throws {
        let new = try makeApp("new", ["Contents/MacOS/a": text("alpha ")])
        var data = try zip(new, "new.zip")
        let entries = try await ZipDelta.readDirectory(size: data.count, fetch: serve(data))
        let e = try XCTUnwrap(entries.first { $0.name.hasSuffix("MacOS/a") })
        data[e.headerOffset + 30 + e.name.utf8.count + 20 + 3] ^= 0xFF
        let target = root.appendingPathComponent("t/Lighthouse.app")
        try FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
        do { try await ZipDelta.download([e], fetch: serve(data), into: target); XCTFail("accepted a damaged file") }
        catch { }
    }

    func testUnsafePathsAreRefused() {
        XCTAssertThrowsError(try ZipDelta.relativePath("Lighthouse.app/../evil"))
        XCTAssertThrowsError(try ZipDelta.relativePath("/etc/passwd"))
        XCTAssertEqual(try ZipDelta.relativePath("Lighthouse.app/Contents/x"), "Contents/x")
    }

    func testTheUpdaterFindsTheAppZipBesideTheDiskImage() {
        let json = """
        {"tag_name":"v9.0.0","body":"n","assets":[
         {"name":"Lighthouse-9.0.0-arm64.dmg","size":10,"browser_download_url":"https://x/a.dmg"},
         {"name":"Lighthouse-9.0.0-arm64.app.zip","size":7,"browser_download_url":"https://x/a.zip"}]}
        """
        let r = Updater.parseRelease(Data(json.utf8), suffix: "-arm64.dmg")
        XCTAssertEqual(r?.deltaURL?.absoluteString, "https://x/a.zip")
        XCTAssertEqual(r?.deltaSize, 7)
    }
}

import CryptoKit
import Foundation

/// What the newest GitHub release offers this Mac.
public struct ReleaseInfo: Equatable, Identifiable {
    public var id: String { tag }
    public var tag: String
    public var version: [Int]
    public var notes: String
    public var name: String
    public var url: URL
    public var size: Int
    public var sha256: String?
}

/// In-app updates from the project's GitHub releases: check, download (checked against the digest GitHub
/// reports), and swap the app bundle after it has quit. Nothing opens a browser.
public enum Updater {
    public static let api = URL(string: "https://api.github.com/repos/douggreenak/Lighthouse/releases/latest")!

    /// "v0.5.0" or "0.5-rc1" gives [0, 5, 0]; nil when it is not a version.
    public static func parseTag(_ tag: String) -> [Int]? {
        var s = Substring(tag)
        if s.first == "v" || s.first == "V" { s = s.dropFirst() }
        let head = s.prefix { $0.isNumber || $0 == "." }
        let parts = head.split(separator: ".").compactMap { Int($0) }
        guard parts.count >= 2 else { return nil }
        return Array((parts + [0]).prefix(3))
    }

    public static func isNewer(_ a: [Int], than b: [Int]) -> Bool {
        for (x, y) in zip(a, b) where x != y { return x > y }
        return false
    }

    public static var assetSuffix: String {
        #if arch(arm64)
        return "-arm64.dmg"
        #else
        return "-x86_64.dmg"
        #endif
    }

    /// GitHub's latest-release JSON; nil when it has no package for this Mac.
    public static func parseRelease(_ data: Data, suffix: String = assetSuffix) -> ReleaseInfo? {
        guard let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let tag = root["tag_name"] as? String, let version = parseTag(tag),
              let assets = root["assets"] as? [[String: Any]] else { return nil }
        for a in assets {
            guard let name = a["name"] as? String, name.hasSuffix(suffix),
                  let link = a["browser_download_url"] as? String, let url = URL(string: link),
                  let size = a["size"] as? Int else { continue }
            var sha: String?
            if let d = a["digest"] as? String, d.hasPrefix("sha256:") { sha = String(d.dropFirst(7)) }
            return ReleaseInfo(tag: tag, version: version, notes: root["body"] as? String ?? "", name: name,
                               url: url, size: size, sha256: sha)
        }
        return nil
    }

    private static func request(_ url: URL) -> URLRequest {
        var r = URLRequest(url: url)
        r.setValue("Lighthouse-updater", forHTTPHeaderField: "User-Agent")
        r.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        return r
    }

    /// The newer release, or nil when this build is current. `api` can be overridden with LIGHTHOUSE_UPDATE_URL.
    public static func check(current: String = lighthouseVersion, api: URL? = nil) async throws -> ReleaseInfo? {
        let env = ProcessInfo.processInfo.environment["LIGHTHOUSE_UPDATE_URL"].flatMap(URL.init(string:))
        let (data, _) = try await URLSession.shared.data(for: request(api ?? env ?? Updater.api))
        guard let rel = parseRelease(data), let mine = parseTag(current), isNewer(rel.version, than: mine) else { return nil }
        return rel
    }

    public static func verify(_ file: URL, _ rel: ReleaseInfo) throws -> Bool {
        let attrs = try FileManager.default.attributesOfItem(atPath: file.path)
        guard (attrs[.size] as? Int) == rel.size else { return false }
        guard let want = rel.sha256 else { return true }
        let handle = try FileHandle(forReadingFrom: file)
        defer { try? handle.close() }
        var hasher = SHA256()
        while let block = try handle.read(upToCount: 1 << 20), !block.isEmpty { hasher.update(data: block) }
        let got = hasher.finalize().map { String(format: "%02x", $0) }.joined()
        return got.lowercased() == want.lowercased()
    }

    /// Fetch the package into `dir` and check it; `progress` gets the fraction as it arrives.
    public static func download(_ rel: ReleaseInfo, to dir: URL, progress: @escaping @Sendable (Double) -> Void) async throws -> URL {
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let dest = dir.appendingPathComponent(rel.name)
        FileManager.default.createFile(atPath: dest.path, contents: nil)
        let out = try FileHandle(forWritingTo: dest)
        defer { try? out.close() }
        let (bytes, response) = try await URLSession.shared.bytes(for: request(rel.url))
        let total = response.expectedContentLength > 0 ? Int(response.expectedContentLength) : rel.size
        var buf = Data(), done = 0
        for try await byte in bytes {
            try Task.checkCancellation()
            buf.append(byte)
            if buf.count >= 1 << 20 {
                try out.write(contentsOf: buf)
                done += buf.count
                buf.removeAll(keepingCapacity: true)
                progress(Double(done) / Double(max(total, 1)))
            }
        }
        try out.write(contentsOf: buf)
        progress(1)
        guard try verify(dest, rel) else {
            try? FileManager.default.removeItem(at: dest)
            throw UpdateError.badChecksum
        }
        return dest
    }

    public enum UpdateError: LocalizedError {
        case badChecksum, notABundle, wrongApp, mountFailed
        public var errorDescription: String? {
            switch self {
            case .badChecksum: return "The download does not match the checksum GitHub published. It was discarded."
            case .notABundle: return "This copy of Lighthouse is not running from an app bundle, so it cannot replace itself. Update it the way you installed it."
            case .wrongApp: return "The package in this release is not this app, so it was not installed."
            case .mountFailed: return "The downloaded disk image could not be opened."
            }
        }
    }

    /// The shell script that waits for the app to quit, swaps the bundle for the new one and starts it again.
    public static func script(newApp: String, bundle: String, mount: String, pid: Int32) -> String {
        func q(_ s: String) -> String { "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        return """
        #!/bin/sh
        while kill -0 \(pid) 2>/dev/null; do sleep 0.3; done
        rm -rf \(q(bundle)).old
        mv \(q(bundle)) \(q(bundle)).old && ditto \(q(newApp)) \(q(bundle)) || { mv \(q(bundle)).old \(q(bundle)); open \(q(bundle)); exit 1; }
        xattr -dr com.apple.quarantine \(q(bundle)) 2>/dev/null
        rm -rf \(q(bundle)).old
        hdiutil detach \(q(mount)) -quiet
        open \(q(bundle))
        """
    }

    /// Open the disk image, check that the app inside is this one, write the swap script and start it.
    /// The caller quits right after.
    public static func stage(dmg: URL, bundle: URL, workDir: URL) throws {
        guard bundle.pathExtension == "app" else { throw UpdateError.notABundle }
        let mount = workDir.appendingPathComponent("mnt")
        try FileManager.default.createDirectory(at: mount, withIntermediateDirectories: true)
        guard run("/usr/bin/hdiutil", ["attach", dmg.path, "-nobrowse", "-readonly", "-mountpoint", mount.path, "-quiet"]) == 0
        else { throw UpdateError.mountFailed }
        let apps = (try? FileManager.default.contentsOfDirectory(atPath: mount.path))?.filter { $0.hasSuffix(".app") } ?? []
        let id = Bundle(url: bundle)?.bundleIdentifier
        guard let found = apps.first(where: { Bundle(path: mount.appendingPathComponent($0).path)?.bundleIdentifier == id }), id != nil
        else {
            _ = run("/usr/bin/hdiutil", ["detach", mount.path, "-quiet"])
            throw UpdateError.wrongApp
        }
        let sh = workDir.appendingPathComponent("apply-update.sh")
        try script(newApp: mount.appendingPathComponent(found).path, bundle: bundle.path, mount: mount.path,
                   pid: ProcessInfo.processInfo.processIdentifier).write(to: sh, atomically: true, encoding: .utf8)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = [sh.path]
        try p.run()
    }

    @discardableResult
    private static func run(_ tool: String, _ args: [String]) -> Int32 {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = args
        try? p.run()
        p.waitUntilExit()
        return p.terminationStatus
    }
}

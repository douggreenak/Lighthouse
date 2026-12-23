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
    /// The app as a zip, which lets an update fetch only the files that changed (nil when the release has none).
    public var deltaURL: URL? = nil
    public var deltaSize: Int = 0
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

    /// One disk image holds the app for both Apple Silicon and Intel Macs.
    public static var assetSuffix: String { "-macos.dmg" }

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
            var info = ReleaseInfo(tag: tag, version: version, notes: root["body"] as? String ?? "", name: name,
                                   url: url, size: size, sha256: sha)
            let zipName = String(name.dropLast(4)) + ".app.zip"
            if let z = assets.first(where: { $0["name"] as? String == zipName }),
               let zl = z["browser_download_url"] as? String, let zu = URL(string: zl), let zs = z["size"] as? Int {
                info.deltaURL = zu
                info.deltaSize = zs
            }
            return info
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

    /// A range fetcher over the release's zip. Throws when the server answers with the whole file instead of the part.
    public static func httpRange(_ url: URL, size: Int) -> RangeFetch {
        return { offset, length in
            let n = min(length, size - offset)
            var r = request(url)
            r.setValue("bytes=\(offset)-\(offset + n - 1)", forHTTPHeaderField: "Range")
            r.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
            let (data, response) = try await URLSession.shared.data(for: r)
            guard (response as? HTTPURLResponse)?.statusCode == 206 else { throw ZipDeltaError.rangesRefused }
            guard data.count == n else { throw ZipDeltaError.rangesRefused }
            return data
        }
    }

    /// The share of the zip a delta may be before the whole disk image is the better download.
    public static let deltaWorthwhile = 0.6

    /// Fetch only the files of the app that differ from the installed one and lay them over a copy of it in `workDir`.
    /// Returns the new app, ready to swap in, or nil when a delta is not possible or would not save enough; the caller
    /// then downloads the whole disk image. `fetch` is for tests.
    public static func downloadDelta(_ rel: ReleaseInfo, bundle: URL, workDir: URL, fetch: RangeFetch? = nil,
                                     progress: @escaping @Sendable (Double) -> Void) async -> URL? {
        guard bundle.pathExtension == "app", let zip = rel.deltaURL else { return nil }
        let get = fetch ?? httpRange(zip, size: rel.deltaSize)
        do {
            let entries = try await ZipDelta.readDirectory(size: rel.deltaSize, fetch: get)
            let changed = try await Task.detached { try ZipDelta.changed(entries, bundle: bundle) }.value
            if Double(changed.reduce(0) { $0 + $1.compressedSize }) > Double(rel.deltaSize) * deltaWorthwhile { return nil }
            let fm = FileManager.default
            let stage = workDir.appendingPathComponent("delta", isDirectory: true)
            try? fm.removeItem(at: stage)
            try fm.createDirectory(at: stage, withIntermediateDirectories: true)
            let staged = stage.appendingPathComponent(bundle.lastPathComponent, isDirectory: true)
            guard run("/usr/bin/ditto", [bundle.path, staged.path]) == 0 else { return nil }
            try await ZipDelta.download(changed, fetch: get, into: staged, progress: progress)
            try ZipDelta.removeStale(entries, from: staged)
            return staged
        } catch is CancellationError {
            return nil
        } catch {
            return nil      // anything unexpected: the whole disk image is the safe way
        }
    }

    /// Swap in an app that is already unpacked (from `downloadDelta`), then start it.
    public static func stage(app: URL, bundle: URL, workDir: URL) throws {
        guard bundle.pathExtension == "app" else { throw UpdateError.notABundle }
        try checkReplaceable(bundle)
        let id = Bundle(url: bundle)?.bundleIdentifier
        guard id != nil, Bundle(url: app)?.bundleIdentifier == id else { throw UpdateError.wrongApp }
        let sh = workDir.appendingPathComponent("apply-update.sh")
        try script(newApp: app.path, bundle: bundle.path, mount: "", pid: ProcessInfo.processInfo.processIdentifier,
                   cleanup: workDir.appendingPathComponent("delta").path).write(to: sh, atomically: true, encoding: .utf8)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = [sh.path]
        try p.run()
    }

    public enum UpdateError: LocalizedError {
        case badChecksum, notABundle, wrongApp, mountFailed, notReplaceable(String)
        public var errorDescription: String? {
            switch self {
            case .badChecksum: return "The download does not match the checksum GitHub published. It was discarded."
            case .notABundle: return "This copy of Lighthouse is not running from an app bundle, so it cannot replace itself. Update it the way you installed it."
            case .wrongApp: return "This copy of Lighthouse is not a release build (it has no version or app identifier, as a build from the source tree does), so it cannot replace itself. Install the release from the releases page; later updates then work from inside the app."
            case .mountFailed: return "The downloaded disk image could not be opened."
            case .notReplaceable(let why): return why
            }
        }
    }

    /// Whether this copy of the app can swap itself for a new one: it must not run from a read-only place (a disk
    /// image, or the temporary copy macOS makes of an app opened straight from Downloads) and its folder must be writable.
    public static func checkReplaceable(_ bundle: URL, fm: FileManager = .default) throws {
        let path = bundle.path
        if path.contains("/AppTranslocation/") || path.hasPrefix("/Volumes/") {
            throw UpdateError.notReplaceable("Lighthouse is running from a temporary or read-only place (\(path)). Drag it into your Applications folder, open it from there, and update again.")
        }
        let parent = bundle.deletingLastPathComponent().path
        guard fm.isWritableFile(atPath: parent) else {
            throw UpdateError.notReplaceable("Lighthouse cannot replace itself in \(parent) because your account may not change that folder. Move it to your Applications folder (or ~/Applications) and update again.")
        }
    }

    /// The shell script that waits for the app to quit, swaps the bundle for the new one and starts it again.
    public static func script(newApp: String, bundle: String, mount: String, pid: Int32, cleanup: String? = nil) -> String {
        func q(_ s: String) -> String { "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        return """
        #!/bin/sh
        while kill -0 \(pid) 2>/dev/null; do sleep 0.3; done
        export PATH=/usr/bin:/bin:/usr/sbin:/sbin
        rm -rf \(q(bundle)).old
        fail() { osascript -e 'display alert "Lighthouse could not install the update" message "The old version was kept. Download the new one from the releases page and drag it into Applications."' >/dev/null 2>&1; open \(q(bundle)); exit 1; }
        mv \(q(bundle)) \(q(bundle)).old || fail
        ditto \(q(newApp)) \(q(bundle)) || { rm -rf \(q(bundle)); mv \(q(bundle)).old \(q(bundle)); fail; }
        xattr -dr com.apple.quarantine \(q(bundle)) 2>/dev/null
        rm -rf \(q(bundle)).old
        \(mount.isEmpty ? "" : "hdiutil detach \(q(mount)) -quiet")
        \(cleanup.map { "rm -rf \(q($0))" } ?? "")
        open \(q(bundle))
        """
    }

    /// Open the disk image, check that the app inside is this one, write the swap script and start it.
    /// The caller quits right after.
    public static func stage(dmg: URL, bundle: URL, workDir: URL) throws {
        guard bundle.pathExtension == "app" else { throw UpdateError.notABundle }
        try checkReplaceable(bundle)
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

/// Release notes for the update window: markdown made readable, and cut where the install steps start (the user is
/// already running the app).
public func plainNotes(_ text: String, limit: Int = 900) -> String {
    var out: [String] = []
    for line in text.replacingOccurrences(of: "\r", with: "").components(separatedBy: "\n") {
        var s = line.trimmingCharacters(in: .whitespaces)
        if s.range(of: #"^#{1,6}\s*(install|how to install)"#, options: [.regularExpression, .caseInsensitive]) != nil { break }
        s = s.replacingOccurrences(of: #"^#{1,6}\s*"#, with: "", options: .regularExpression)
        if s.lowercased() == "what's new" { continue }
        s = s.replacingOccurrences(of: #"^[-*]\s+"#, with: "\u{2022} ", options: .regularExpression)
        s = s.replacingOccurrences(of: #"\*\*([^*]+)\*\*"#, with: "$1", options: .regularExpression)
        s = s.replacingOccurrences(of: #"`([^`]*)`"#, with: "$1", options: .regularExpression)
        if s.isEmpty && (out.last?.isEmpty ?? true) { continue }
        // an indented line is the rest of the item above
        if !s.isEmpty, line.hasPrefix(" "), let last = out.last, !last.isEmpty, !s.hasPrefix("\u{2022}") { out[out.count - 1] += " " + s; continue }
        out.append(s)
    }
    let joined = out.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
    return joined.count > limit ? String(joined.prefix(limit)) + "…" : joined
}

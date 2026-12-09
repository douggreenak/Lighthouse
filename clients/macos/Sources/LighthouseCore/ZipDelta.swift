import Compression
import Foundation

/// One entry of a zip's central directory.
public struct ZipEntryInfo: Equatable, Sendable {
    public var name: String
    public var method: Int
    public var crc: UInt32
    public var compressedSize: Int
    public var size: Int
    public var headerOffset: Int
    public var attributes: UInt32

    public var isDirectory: Bool { name.hasSuffix("/") }
    public var isSymlink: Bool { (attributes >> 16) & 0xF000 == 0xA000 }
    public var unixMode: Int { Int((attributes >> 16) & 0xFFF) }
}

/// Reads bytes [offset, offset + length) of a remote file.
public typealias RangeFetch = @Sendable (_ offset: Int, _ length: Int) async throws -> Data

public enum ZipDeltaError: LocalizedError {
    case notZip, damaged(String), unsafePath(String), unsupported(String), rangesRefused

    public var errorDescription: String? {
        switch self {
        case .notZip: return "The package is not a zip file."
        case .damaged(let n): return "\(n) did not arrive intact."
        case .unsafePath(let n): return "The package has an unsafe path: \(n)"
        case .unsupported(let n): return "\(n) uses a compression method this updater does not know."
        case .rangesRefused: return "The server does not serve parts of the package."
        }
    }
}

/// An update that downloads only what changed. The release carries the app as a zip; its central directory (a few
/// hundred KB at its end) lists every file with a CRC-32, so the installed files can be compared with it and only the
/// ones that differ are fetched, each by an HTTP range request for its own bytes.
public enum ZipDelta {
    private static let table: [UInt32] = (0..<256).map { n -> UInt32 in
        var c = UInt32(n)
        for _ in 0..<8 { c = c & 1 != 0 ? 0xEDB8_8320 ^ (c >> 1) : c >> 1 }
        return c
    }

    public static func crc32(_ start: UInt32, _ data: Data) -> UInt32 {
        var c = ~start
        data.withUnsafeBytes { (p: UnsafeRawBufferPointer) in
            for b in p { c = table[Int((c ^ UInt32(b)) & 0xFF)] ^ (c >> 8) }
        }
        return ~c
    }

    public static func crc32(ofFile url: URL) -> UInt32? {
        guard let h = try? FileHandle(forReadingFrom: url) else { return nil }
        defer { try? h.close() }
        var crc: UInt32 = 0
        while let block = try? h.read(upToCount: 1 << 16), !block.isEmpty { crc = crc32(crc, block) }
        return crc
    }

    // little-endian reads
    private static func u16(_ d: Data, _ i: Int) -> Int { Int(d[d.startIndex + i]) | Int(d[d.startIndex + i + 1]) << 8 }
    private static func u32(_ d: Data, _ i: Int) -> UInt32 {
        UInt32(d[d.startIndex + i]) | UInt32(d[d.startIndex + i + 1]) << 8 | UInt32(d[d.startIndex + i + 2]) << 16 | UInt32(d[d.startIndex + i + 3]) << 24
    }
    private static func u64(_ d: Data, _ i: Int) -> Int { Int(u32(d, i)) | Int(u32(d, i + 4)) << 32 }

    /// The zip's file list, from the end of the file only.
    public static func readDirectory(size: Int, fetch: RangeFetch) async throws -> [ZipEntryInfo] {
        let tailLen = min(size, 1 << 17)
        let tail = try await fetch(size - tailLen, tailLen)
        var eocd = -1
        var i = tail.count - 22
        while i >= 0 {
            if tail[tail.startIndex + i] == 0x50, tail[tail.startIndex + i + 1] == 0x4b, tail[tail.startIndex + i + 2] == 5, tail[tail.startIndex + i + 3] == 6 { eocd = i; break }
            i -= 1
        }
        guard eocd >= 0 else { throw ZipDeltaError.notZip }
        var count = u16(tail, eocd + 10)
        var cdSize = Int(u32(tail, eocd + 12))
        var cdOffset = Int(u32(tail, eocd + 16))
        if count == 0xFFFF || cdSize == 0xFFFF_FFFF || cdOffset == 0xFFFF_FFFF {
            let loc = eocd - 20      // zip64: the locator before the end record points at the real one
            guard loc >= 0, u32(tail, loc) == 0x0706_4b50 else { throw ZipDeltaError.damaged("The zip's directory") }
            let b = try await fetch(u64(tail, loc + 8), 56)
            guard u32(b, 0) == 0x0606_4b50 else { throw ZipDeltaError.damaged("The zip's directory") }
            count = u64(b, 32); cdSize = u64(b, 40); cdOffset = u64(b, 48)
        }
        let tailStart = size - tailLen
        let cd: Data
        if cdOffset >= tailStart { cd = tail.subdata(in: (tail.startIndex + cdOffset - tailStart)..<(tail.startIndex + cdOffset - tailStart + cdSize)) }
        else { cd = try await fetch(cdOffset, cdSize) }
        return try parseDirectory(cd, count: count)
    }

    public static func parseDirectory(_ cd: Data, count: Int) throws -> [ZipEntryInfo] {
        var list: [ZipEntryInfo] = []
        var p = 0
        for _ in 0..<count {
            guard p + 46 <= cd.count, u32(cd, p) == 0x0201_4b50 else { throw ZipDeltaError.damaged("The zip's directory") }
            let method = u16(cd, p + 10)
            let crc = u32(cd, p + 16)
            var csize = Int(u32(cd, p + 20)), usize = Int(u32(cd, p + 24))
            let nlen = u16(cd, p + 28), elen = u16(cd, p + 30), clen = u16(cd, p + 32)
            let attrs = u32(cd, p + 38)
            var off = Int(u32(cd, p + 42))
            let name = String(decoding: cd.subdata(in: (cd.startIndex + p + 46)..<(cd.startIndex + p + 46 + nlen)), as: UTF8.self)
            var x = p + 46 + nlen
            let end = x + elen
            while x + 4 <= end {
                let id = u16(cd, x), len = u16(cd, x + 2)
                if id == 1 {
                    var q = x + 4
                    if usize == 0xFFFF_FFFF { usize = u64(cd, q); q += 8 }
                    if csize == 0xFFFF_FFFF { csize = u64(cd, q); q += 8 }
                    if off == 0xFFFF_FFFF { off = u64(cd, q) }
                }
                x += 4 + len
            }
            list.append(ZipEntryInfo(name: name, method: method, crc: crc, compressedSize: csize, size: usize, headerOffset: off, attributes: attrs))
            p += 46 + nlen + elen + clen
        }
        return list
    }

    /// The path of an entry below the app: the zip holds "Lighthouse.app/Contents/…", and the installed app may have
    /// another name, so the first component is dropped. Nil for the app folder itself.
    public static func relativePath(_ name: String) throws -> String? {
        let parts = name.split(separator: "/", omittingEmptySubsequences: true)
        if name.hasPrefix("/") || parts.contains("..") { throw ZipDeltaError.unsafePath(name) }
        guard parts.count > 1 else { return nil }
        return parts.dropFirst().joined(separator: "/")
    }

    /// The entries that are not already installed as they are in the zip (missing, another size or another CRC-32).
    public static func changed(_ entries: [ZipEntryInfo], bundle: URL) throws -> [ZipEntryInfo] {
        let fm = FileManager.default
        var need: [ZipEntryInfo] = []
        for e in entries where !e.isDirectory {
            guard let rel = try relativePath(e.name) else { continue }
            let url = bundle.appendingPathComponent(rel)
            if e.isSymlink {
                if let dest = try? fm.destinationOfSymbolicLink(atPath: url.path) {
                    let d = Data(dest.utf8)
                    if d.count == e.size, crc32(0, d) == e.crc { continue }
                }
            } else if let attrs = try? fm.attributesOfItem(atPath: url.path), attrs[.type] as? FileAttributeType == .typeRegular,
                      (attrs[.size] as? Int) == e.size, crc32(ofFile: url) == e.crc { continue }
            need.append(e)
        }
        return need
    }

    /// Fetch just `entries` and write them into `bundle` (a copy of the installed app): each is checked against its
    /// CRC-32, files get the zip's permissions and symlinks are made as symlinks.
    public static func download(_ entries: [ZipEntryInfo], fetch: @escaping RangeFetch, into bundle: URL,
                                progress: @escaping @Sendable (Double) -> Void = { _ in }, parallel: Int = 6) async throws {
        let slack = 256               // room for a local header's extra field, which can differ from the directory's
        let maxGap = 256 * 1024       // neighbours closer than this are fetched in one request
        let maxRun = 24 * 1024 * 1024

        func reach(_ e: ZipEntryInfo) -> Int { e.headerOffset + 30 + e.name.utf8.count + slack + e.compressedSize }
        var runs: [[ZipEntryInfo]] = []
        var curStart = 0, curEnd = 0
        for e in entries.sorted(by: { $0.headerOffset < $1.headerOffset }) {
            if !runs.isEmpty, e.headerOffset - curEnd <= maxGap, reach(e) - curStart <= maxRun {
                runs[runs.count - 1].append(e); curEnd = reach(e)
            } else {
                runs.append([e]); curStart = e.headerOffset; curEnd = reach(e)
            }
        }
        let total = max(1, entries.reduce(0) { $0 + $1.compressedSize })
        let counter = ProgressCounter(total: total, report: progress)

        try await withThrowingTaskGroup(of: Void.self) { group in
            var next = 0
            func launch() {
                guard next < runs.count else { return }
                let run = runs[next]; next += 1
                group.addTask {
                    let start = run[0].headerOffset
                    let block = try await fetch(start, reach(run[run.count - 1]) - start)
                    for e in run {
                        try Task.checkCancellation()
                        let at = e.headerOffset - start
                        guard at + 30 <= block.count, u32(block, at) == 0x0403_4b50 else { throw ZipDeltaError.damaged(e.name) }
                        let nlen = u16(block, at + 26), elen = u16(block, at + 28)
                        let data = at + 30 + nlen + elen
                        let bytes: Data
                        if data + e.compressedSize <= block.count {
                            bytes = block.subdata(in: (block.startIndex + data)..<(block.startIndex + data + e.compressedSize))
                        } else {
                            bytes = try await fetch(e.headerOffset + 30 + nlen + elen, e.compressedSize)
                        }
                        let raw = try unpack(e, bytes)
                        try write(e, raw, into: bundle)
                        await counter.add(e.compressedSize)
                    }
                }
            }
            for _ in 0..<max(1, parallel) { launch() }
            while try await group.next() != nil { launch() }
        }
    }

    private actor ProgressCounter {
        let total: Int
        let report: @Sendable (Double) -> Void
        var done = 0
        init(total: Int, report: @escaping @Sendable (Double) -> Void) { self.total = total; self.report = report }
        func add(_ n: Int) { done += n; report(min(1, Double(done) / Double(total))) }
    }

    private static func unpack(_ e: ZipEntryInfo, _ bytes: Data) throws -> Data {
        var raw: Data
        switch e.method {
        case 0: raw = bytes
        case 8:
            if e.size == 0 { raw = Data() }
            else {
                var out = Data(count: e.size)
                let n = out.withUnsafeMutableBytes { dst in
                    bytes.withUnsafeBytes { src in
                        compression_decode_buffer(dst.bindMemory(to: UInt8.self).baseAddress!, e.size,
                                                  src.bindMemory(to: UInt8.self).baseAddress!, bytes.count, nil, COMPRESSION_ZLIB)
                    }
                }
                guard n == e.size else { throw ZipDeltaError.damaged(e.name) }
                raw = out
            }
        default: throw ZipDeltaError.unsupported(e.name)
        }
        guard raw.count == e.size, crc32(0, raw) == e.crc else { throw ZipDeltaError.damaged(e.name) }
        return raw
    }

    private static func write(_ e: ZipEntryInfo, _ raw: Data, into bundle: URL) throws {
        guard let rel = try relativePath(e.name) else { return }
        let fm = FileManager.default
        let dest = bundle.appendingPathComponent(rel)
        try fm.createDirectory(at: dest.deletingLastPathComponent(), withIntermediateDirectories: true)
        if (try? fm.attributesOfItem(atPath: dest.path)) != nil || (try? fm.destinationOfSymbolicLink(atPath: dest.path)) != nil {
            try fm.removeItem(at: dest)
        }
        if e.isSymlink {
            try fm.createSymbolicLink(atPath: dest.path, withDestinationPath: String(decoding: raw, as: UTF8.self))
        } else {
            try raw.write(to: dest)
            let mode = e.unixMode == 0 ? 0o644 : e.unixMode
            try fm.setAttributes([.posixPermissions: mode], ofItemAtPath: dest.path)
        }
    }

    /// Files and links in `bundle` that the zip does not list (the new version dropped them).
    public static func removeStale(_ entries: [ZipEntryInfo], from bundle: URL) throws {
        let fm = FileManager.default
        var keep = Set<String>()
        for e in entries { if let rel = try relativePath(e.name) { keep.insert(rel.hasSuffix("/") ? String(rel.dropLast()) : rel) } }
        guard let walker = fm.enumerator(at: bundle, includingPropertiesForKeys: [.isDirectoryKey, .isSymbolicLinkKey], options: []) else { return }
        var stale: [URL] = []
        let base = bundle.standardizedFileURL.path
        for case let url as URL in walker {
            let rel = String(url.standardizedFileURL.path.dropFirst(base.count + 1))
            let v = try? url.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey])
            if v?.isDirectory == true, v?.isSymbolicLink != true { continue }
            if !keep.contains(rel) { stale.append(url) }
        }
        for u in stale { try? fm.removeItem(at: u) }
    }
}

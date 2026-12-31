import CryptoKit
import Foundation

/// A project on a network share. The catalog is a database, and a database does not work over SMB or NFS (file locks
/// that do not lock, writes that arrive late), so the engine uses a copy on this computer's disk (`Project.configDir`)
/// and the copy on the share (`Project.remote`) is brought up to date when the project is closed. The same scheme as
/// `clients/linux/lighthouse_gtk/projects.py`.
public enum ProjectSync {
    static let stampName = ".lighthouse-sync.json"
    static let databases = ["data.db", "library.db"]

    /// True when `url` is on a network volume (SMB, NFS, AFP, WebDAV). LIGHTHOUSE_FORCE_NETWORK=1 says yes (for tests).
    public static func isNetworkPath(_ url: URL) -> Bool {
        if ProcessInfo.processInfo.environment["LIGHTHOUSE_FORCE_NETWORK"] == "1" { return true }
        var probe = url.standardizedFileURL
        while !FileManager.default.fileExists(atPath: probe.path), probe.path != "/" { probe.deleteLastPathComponent() }
        if let local = try? probe.resourceValues(forKeys: [.volumeIsLocalKey]).volumeIsLocal { return !local }
        return false
    }

    /// Where the engine keeps the catalog of a project that is on a network share: on this computer's disk.
    public static func workDir(for projectFile: URL, base: URL? = nil) -> URL {
        let root = base ?? ProcessInfo.processInfo.environment["LIGHTHOUSE_DATA_DIR"].map { URL(fileURLWithPath: $0) }
            ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Lighthouse", isDirectory: true)
        let stem = projectFile.deletingPathExtension().lastPathComponent
        let hash = Insecure.SHA1.hash(data: Data(projectFile.standardizedFileURL.path.utf8)).map { String(format: "%02x", $0) }.joined().prefix(10)
        return root.appendingPathComponent("network-libraries", isDirectory: true).appendingPathComponent("\(stem)-\(hash).library", isDirectory: true)
    }

    /// The file's contents, giving up on a share that has stopped answering.
    static func read(_ url: URL) throws -> Data {
        final class Box: @unchecked Sendable { var result: Result<Data, Error>? }
        let box = Box(), done = DispatchSemaphore(value: 0)
        DispatchQueue.global(qos: .userInitiated).async {
            box.result = Result { try Data(contentsOf: url) }
            done.signal()
        }
        guard done.wait(timeout: .now() + 8) == .success, let result = box.result
        else { throw Project.Failure(message: "the share is not answering") }
        return try result.get()
    }

    /// True when this computer keeps a copy of the library of the project at `file`, one on a share.
    public static func hasLocalCopy(_ file: URL) -> Bool {
        FileManager.default.fileExists(atPath: workDir(for: file).appendingPathComponent("library.db").path)
    }

    /// The files that make up a library's state: not caches, backups, locks or the engine's own scratch.
    static func isStateFile(_ name: String) -> Bool {
        !(name.hasPrefix(".") && name != stampName) && !name.lowercased().contains("lock") && !name.hasSuffix(".tmp-lh")
    }

    /// What the catalog databases in `folder` look like now: name, size and whole-second mtime of each.
    static func signature(_ folder: URL) -> [String] {
        databases.compactMap { name in
            guard let a = try? FileManager.default.attributesOfItem(atPath: folder.appendingPathComponent(name).path) else { return nil }
            let size = (a[.size] as? NSNumber)?.int64Value ?? 0
            let mtime = Int((a[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0)
            return "\(name)|\(size)|\(mtime)"
        }
    }

    /// What the engine keeps beside the catalog: merged photos, saved versions, AI masks.
    static let folders = ["merged", "saved-versions", "lighthouse-mattes"]

    /// The files in the folders beside the catalog, as sorted "folder/.../name" paths. A share that stops answering
    /// throws, so that it never looks like a folder emptied on purpose.
    static func folderFiles(_ root: URL) throws -> [String] {
        let fm = FileManager.default
        var found: [String] = []
        for folder in folders {
            var dir: ObjCBool = false
            let top = root.appendingPathComponent(folder).path
            guard fm.fileExists(atPath: top, isDirectory: &dir), dir.boolValue else { continue }
            for sub in try fm.subpathsOfDirectory(atPath: top) {
                var isDir: ObjCBool = false
                if fm.fileExists(atPath: top + "/" + sub, isDirectory: &isDir), !isDir.boolValue,
                   isStateFile((sub as NSString).lastPathComponent) { found.append(folder + "/" + sub) }
            }
        }
        return found.sorted()
    }

    private static func unchanged(_ a: URL, _ b: URL) -> Bool {
        func look(_ u: URL) -> (Int64, Int)? {
            guard let x = try? FileManager.default.attributesOfItem(atPath: u.path) else { return nil }
            return ((x[.size] as? NSNumber)?.int64Value ?? 0, Int((x[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0))
        }
        guard let x = look(a), let y = look(b) else { return false }
        return x == y
    }

    /// Bring `dst` up to date with `src`: the catalog files and the folders beside them. A file is deleted from `dst`
    /// only if it is in `synced`, those both sides had when they last met. Returns the folder files both now have.
    static func sync(from src: URL, to dst: URL, synced: [String], progress: ((String) -> Void)? = nil) throws -> [String] {
        let there = try folderFiles(src)
        // the folders first: a catalog must not name a file that has not arrived
        try copyFiles(from: src, to: dst, extra: there.filter { !unchanged(src.appendingPathComponent($0), dst.appendingPathComponent($0)) }, progress: progress)
        for name in Set(synced).subtracting(there) {
            let parts = name.split(separator: "/").map(String.init)
            let gone = dst.appendingPathComponent(name)
            if let first = parts.first, folders.contains(first), !parts.contains(".."), FileManager.default.fileExists(atPath: gone.path) {
                try FileManager.default.removeItem(at: gone)
            }
        }
        return there
    }

    /// Copy the state files of `src` into `dst`, each written aside and renamed so a broken link leaves the old one.
    /// `progress` hears what is being copied and how much of it is done.
    static func copyFiles(from src: URL, to dst: URL, extra: [String] = [], progress: ((String) -> Void)? = nil) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: dst, withIntermediateDirectories: true)
        let names = try extra + fm.contentsOfDirectory(atPath: src.path).sorted().filter { name in
            var dir: ObjCBool = false
            return name != stampName && fm.fileExists(atPath: src.appendingPathComponent(name).path, isDirectory: &dir) && !dir.boolValue && isStateFile(name)
        }
        let total = max(1, names.reduce(Int64(0)) { $0 + (((try? fm.attributesOfItem(atPath: src.appendingPathComponent($1).path))?[.size] as? NSNumber)?.int64Value ?? 0) })
        var done: Int64 = 0
        for name in names {
            let from = src.appendingPathComponent(name), tmp = dst.appendingPathComponent(name + ".tmp-lh")
            try fm.createDirectory(at: tmp.deletingLastPathComponent(), withIntermediateDirectories: true)
            fm.createFile(atPath: tmp.path, contents: nil)
            let fin = try FileHandle(forReadingFrom: from), fout = try FileHandle(forWritingTo: tmp)
            defer { try? fin.close(); try? fout.close() }
            while let chunk = try fin.read(upToCount: 8 << 20), !chunk.isEmpty {      // big reads: each one is a round trip on a share
                try fout.write(contentsOf: chunk)
                done += Int64(chunk.count)
                progress?("Copying the catalog: \(done >> 20) of \(total >> 20) MB")
            }
            if let when = (try? fm.attributesOfItem(atPath: from.path))?[.modificationDate] as? Date {
                try? fm.setAttributes([.modificationDate: when], ofItemAtPath: tmp.path)
            }
            let dest = dst.appendingPathComponent(name)
            if fm.fileExists(atPath: dest.path) { _ = try fm.replaceItemAt(dest, withItemAt: tmp) } else { try fm.moveItem(at: tmp, to: dest) }
        }
    }

    private struct Stamp: Codable { var remote: [String]; var local: [String]; var synced: Int; var files: [String]? }

    private static func readStamp(_ folder: URL) -> Stamp? {
        (try? Data(contentsOf: folder.appendingPathComponent(stampName))).flatMap { try? JSONDecoder().decode(Stamp.self, from: $0) }
    }

    private static func writeStamp(_ project: Project, files: [String], local: [String]? = nil) throws {
        guard let remote = project.remote else { return }
        let s = Stamp(remote: signature(remote), local: local ?? signature(project.configDir), synced: Int(Date().timeIntervalSince1970), files: files)
        try JSONEncoder().encode(s).write(to: project.configDir.appendingPathComponent(stampName))
    }

    /// Before the engine opens a project that is on a network share: make sure the copy on this computer's disk is the
    /// right one. Returns a sentence for the user when something needed their attention. Projects on a local disk need nothing.
    /// Throws `Project.Failure` when the share cannot be read.
    public static func prepare(_ project: Project, progress: ((String) -> Void)? = nil) throws -> String? {
        guard let remote = project.remote else { return nil }
        let fm = FileManager.default
        if let file = project.path, (try? read(file)) == nil, hasLocalCopy(file) {
            return "The project's share or drive cannot be reached, so the copy on this computer is open. It is written back when the project is closed with the share connected."
        }
        do {
            try fm.createDirectory(at: project.configDir, withIntermediateDirectories: true)
            let remoteSig = signature(remote), localSig = signature(project.configDir)
            let stamp = readStamp(project.configDir)
            if remoteSig.isEmpty { return nil }                  // nothing on the share yet: the local copy is the project
            var synced = stamp?.files ?? []
            if stamp == nil || localSig.isEmpty {
                synced = try sync(from: remote, to: project.configDir, synced: synced, progress: progress)     // first time on this computer
            } else if remoteSig == stamp?.remote {
                return nil                                       // the share is as it was: this computer's copy is current
            } else if localSig == stamp?.local {
                synced = try sync(from: remote, to: project.configDir, synced: synced, progress: progress)     // changed on the share only: take it
            } else if remoteSig.allSatisfy({ stamp?.remote.contains($0) == true || localSig.contains($0) }) {
                // nothing there but what was last synced and what is here: our own write-back, cut off part way. this
                // computer's copy is the whole one, and is written back at the next close
                try writeStamp(project, files: synced, local: stamp?.local)
                return nil
            } else {
                // edited on both sides since they last met: the share's wins, and what was here is kept beside it
                let format = DateFormatter()
                format.dateFormat = "yyyyMMdd-HHmmss"
                let aside = URL(fileURLWithPath: project.configDir.path + ".conflict-" + format.string(from: Date()))
                try fm.copyItem(at: project.configDir, to: aside)
                try? fm.removeItem(at: aside.appendingPathComponent("cache"))
                try? fm.removeItem(at: aside.appendingPathComponent("backups"))
                synced = try sync(from: remote, to: project.configDir, synced: synced, progress: progress)
                try writeStamp(project, files: synced)
                return "This project was changed on the share by someone else while it was edited here. The share's version is open; the version from this computer is kept in \(aside.path)"
            }
            try writeStamp(project, files: synced)
        } catch {
            throw Project.Failure(message: "Could not read the project on the network share: \(error.localizedDescription)")
        }
        return nil
    }

    /// After the engine has closed: write this computer's copy of the library back to the share. True when written.
    @discardableResult
    public static func push(_ project: Project) -> Bool {
        guard let remote = project.remote else { return false }
        // not there: an unmounted share leaves an empty folder, and writing into that would only look like saving
        if let file = project.path, (try? read(file)) == nil { return false }
        // changed there since the two last met: left alone, and prepare sorts it out the next time
        let theirs = signature(remote)
        if !theirs.isEmpty, let met = readStamp(project.configDir), theirs != met.remote { return false }
        do {
            let synced = readStamp(project.configDir)?.files ?? []
            try writeStamp(project, files: try sync(from: project.configDir, to: remote, synced: synced))
            return true
        } catch { return false }       // the share is away: the copy here stays, and the next time the project is opened pushes it
    }
}

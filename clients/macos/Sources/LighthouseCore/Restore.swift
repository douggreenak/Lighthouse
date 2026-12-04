import Foundation
import SQLite3

/// Restore the library database from one of its backups (made by the engine's backup_library).
public enum LibraryRestore {
    public struct Failure: Error, LocalizedError {
        public let errorDescription: String?
    }

    /// The number of photos in a backup; throws when it is not a sound library.
    public static func check(_ path: String) throws -> Int {
        var db: OpaquePointer?
        guard sqlite3_open_v2(path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else {
            sqlite3_close(db); throw Failure(errorDescription: "That is not a Lighthouse library backup.")
        }
        defer { sqlite3_close(db) }
        func scalar(_ sql: String) -> (text: String, int: Int)? {
            var st: OpaquePointer?
            guard sqlite3_prepare_v2(db, sql, -1, &st, nil) == SQLITE_OK, sqlite3_step(st) == SQLITE_ROW else { sqlite3_finalize(st); return nil }
            defer { sqlite3_finalize(st) }
            return (sqlite3_column_text(st, 0).map { String(cString: $0) } ?? "", Int(sqlite3_column_int(st, 0)))
        }
        guard let ok = scalar("PRAGMA quick_check") else { throw Failure(errorDescription: "That is not a Lighthouse library backup.") }
        guard ok.text == "ok" else { throw Failure(errorDescription: "That backup is damaged.") }
        guard let n = scalar("SELECT COUNT(*) FROM images") else { throw Failure(errorDescription: "That is not a Lighthouse library backup.") }
        return n.int
    }

    /// Replace `library` with `backup`, keeping the one it replaces as library-before-restore-*.db beside the
    /// backups. The engine must not be running. Returns the kept copy.
    @discardableResult
    public static func restore(library: String, backup: String) throws -> String {
        _ = try check(backup)
        let fm = FileManager.default
        let folder = (library as NSString).deletingLastPathComponent + "/backups"
        try fm.createDirectory(atPath: folder, withIntermediateDirectories: true)
        let f = DateFormatter(); f.dateFormat = "yyyyMMdd-HHmmss"
        let kept = folder + "/library-before-restore-" + f.string(from: Date()) + ".db"
        if fm.fileExists(atPath: library) { try fm.copyItem(atPath: library, toPath: kept) }
        for ext in ["-wal", "-shm"] where fm.fileExists(atPath: library + ext) { try fm.removeItem(atPath: library + ext) }
        let tmp = library + ".restoring"
        try? fm.removeItem(atPath: tmp)
        try fm.copyItem(atPath: backup, toPath: tmp)
        if fm.fileExists(atPath: library) { try fm.removeItem(atPath: library) }
        try fm.moveItem(atPath: tmp, toPath: library)
        return kept
    }
}

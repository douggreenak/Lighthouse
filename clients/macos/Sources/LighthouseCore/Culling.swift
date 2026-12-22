import Foundation

/// The part of a photo that culling changes, as a value that can be put back (Linux: culling.py `state_of`).
public struct CullState: Equatable, Sendable {
    public var rating: Int
    public var rejected: Bool
    public var labels: [String]
    public var flagged: Bool

    public init(rating: Int, rejected: Bool, labels: [String], flagged: Bool) {
        self.rating = rating; self.rejected = rejected; self.labels = labels; self.flagged = flagged
    }
}

public enum CullUndo {
    public static let flagTag = "Lighthouse|Flagged"

    /// Engine calls that put photos back as they were. `items` are (imgid, before, now). Stars are set first, because
    /// setting stars clears the reject flag, then the flag, then the labels.
    public static func calls(_ items: [(id: Int, old: CullState, now: CullState)]) -> [(tool: String, args: [String: Any])] {
        var calls: [(tool: String, args: [String: Any])] = []
        var groups: [String: (stars: Int, rejected: Bool, ids: [Int])] = [:]
        for i in items where i.old.rating != i.now.rating || i.old.rejected != i.now.rejected {
            let key = "\(max(i.old.rating, 0))|\(i.old.rejected)"
            var g = groups[key] ?? (max(i.old.rating, 0), i.old.rejected, [])
            g.ids.append(i.id)
            groups[key] = g
        }
        for g in groups.values.sorted(by: { ($0.stars, $0.rejected ? 1 : 0) < ($1.stars, $1.rejected ? 1 : 0) }) {
            calls.append(("set_rating", ["imgids": g.ids, "rating": g.stars]))
            if g.rejected { calls.append(("set_rating", ["imgids": g.ids, "reject": true])) }
        }
        for want in [true, false] {
            let ids = items.filter { $0.old.flagged != $0.now.flagged && $0.old.flagged == want }.map(\.id)
            if !ids.isEmpty { calls.append(("tag_images", ["imgids": ids, "tags": [flagTag], "remove": !want])) }
        }
        var colors: [String: [Int]] = [:]
        for i in items { for c in Set(i.old.labels).symmetricDifference(Set(i.now.labels)) { colors[c, default: []].append(i.id) } }
        for c in colors.keys.sorted() { calls.append(("set_color_label", ["imgids": colors[c]!, "color": c, "toggle": true])) }
        return calls
    }
}

/// The app's own error log: what went wrong in the app itself (not the engine, which writes engine-crash.log beside the
/// library), so a report of "it closed" has something to send. Kept small: the oldest half goes when it passes 512 KB.
public enum ErrorLog {
    nonisolated(unsafe) public static var file = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Lighthouse", isDirectory: true).appendingPathComponent("app-errors.log")

    public static func write(_ where_: String, _ details: String) {
        let fm = FileManager.default
        try? fm.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        let entry = "\(f.string(from: Date()))  \(where_)\n    " + details.replacingOccurrences(of: "\n", with: "\n    ") + "\n"
        if let size = (try? fm.attributesOfItem(atPath: file.path))?[.size] as? Int, size > 512 * 1024,
           let old = try? String(contentsOf: file, encoding: .utf8) {
            try? String(old.suffix(old.count / 2)).write(to: file, atomically: true, encoding: .utf8)
        }
        if let h = FileHandle(forWritingAtPath: file.path) ?? { fm.createFile(atPath: file.path, contents: nil); return FileHandle(forWritingAtPath: file.path) }() {
            h.seekToEndOfFile(); h.write(Data(entry.utf8)); try? h.close()
        }
    }
}

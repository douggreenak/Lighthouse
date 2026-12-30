import Foundation

/// A film roll (an imported folder) as list_film_rolls reports it.
public struct RollInfo: Equatable, Sendable, Identifiable {
    public var id: Int
    public var name: String
    public var folder: String
    public var images: Int
    public var inProject: Bool

    /// how many of the listed folders this one is inside
    public var depth: Int = 0

    public init(id: Int, name: String, folder: String, images: Int, inProject: Bool) {
        self.id = id; self.name = name; self.folder = folder; self.images = images; self.inProject = inProject
    }

    public static func parse(_ text: String) -> [RollInfo] {
        guard let arr = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [[String: Any]] else { return [] }
        return arr.map { RollInfo(id: $0["film_roll"] as? Int ?? 0, name: $0["name"] as? String ?? "", folder: $0["folder"] as? String ?? "",
                                  images: $0["images"] as? Int ?? 0, inProject: $0["in_project"] as? Bool ?? false) }
    }

    /// The name of the last folder in a path from any system (a Windows path read on a Mac has backslashes).
    public static func lastPart(_ folder: String) -> String {
        folder.split(whereSeparator: { $0 == "/" || $0 == "\\" }).last.map(String.init) ?? ""
    }

    /// Where a missing folder may be inside `parent`: a folder of its own name there, or `parent` itself.
    public static func candidates(_ roll: RollInfo, parent: String) -> [String] {
        let name = lastPart(roll.folder)
        return name.isEmpty ? [parent] : [(parent as NSString).appendingPathComponent(name), parent]
    }
}

/// How one folder of photos is, as the engine's `folder_status` says.
public struct FolderStatus: Equatable, Sendable {
    public var id: Int
    public var folder: String
    public var state: String    // "ok", "missing" (moved or deleted) or "offline" (its share or drive is away)

    public init(id: Int, folder: String, state: String) { self.id = id; self.folder = folder; self.state = state }

    public static func parse(_ text: String) -> [FolderStatus]? {
        guard let arr = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [[String: Any]] else { return nil }
        return arr.map { FolderStatus(id: $0["film_roll"] as? Int ?? 0, folder: $0["folder"] as? String ?? "",
                                      state: $0["state"] as? String ?? "ok") }
    }

    /// The banner's sentence, or "" when every folder is there.
    public static func summary(_ rows: [FolderStatus]) -> String {
        func name(_ r: FolderStatus) -> String { let n = RollInfo.lastPart(r.folder); return n.isEmpty ? r.folder : n }
        let away = rows.filter { $0.state == "offline" }.map(name)
        let gone = rows.filter { $0.state == "missing" }
        if !away.isEmpty {
            let names = away.prefix(3).joined(separator: ", ") + (away.count > 3 ? " and \(away.count - 3) more" : "")
            return "Network share or drive disconnected (\(names)). Ratings and flags still work, and edits are saved and applied when it is back."
        }
        if gone.count == 1 { return "The photos in \(name(gone[0])) were moved or deleted." }
        return gone.isEmpty ? "" : "\(gone.count) folders of photos were moved or deleted."
    }
}

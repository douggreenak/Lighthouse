import Foundation

/// A film roll (an imported folder) as list_film_rolls reports it.
public struct RollInfo: Equatable, Sendable, Identifiable {
    public var id: Int
    public var name: String
    public var folder: String
    public var images: Int
    public var inProject: Bool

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

    /// The rolls with photos whose folder cannot be found. Looks at the disk: run it off the main thread, a folder on a
    /// share that is away can take a while to answer.
    public static func missing(_ rolls: [RollInfo], isFolder: (String) -> Bool = { p in
        var d: ObjCBool = false
        return FileManager.default.fileExists(atPath: p, isDirectory: &d) && d.boolValue
    }) -> [RollInfo] {
        rolls.filter { $0.images > 0 && !$0.inProject && !isFolder($0.folder) }
    }

    /// Where a missing folder may be inside `parent`: a folder of its own name there, or `parent` itself.
    public static func candidates(_ roll: RollInfo, parent: String) -> [String] {
        let name = lastPart(roll.folder)
        return name.isEmpty ? [parent] : [(parent as NSString).appendingPathComponent(name), parent]
    }
}

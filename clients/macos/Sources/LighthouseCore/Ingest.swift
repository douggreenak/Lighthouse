import Foundation

/// Import with options: copy from a card or folder, rename, keep a second copy, apply a preset and keywords.
/// The same arguments as the Linux client's `ingest.py`; the engine's `ingest_images` does the work.
public struct IngestOptions: Equatable {
    public static let defaultRename = "{date}/{date}_{seq}_{name}.{ext}"
    public var source = ""
    public var destination = ""
    public var backup = ""
    public var rename = IngestOptions.defaultRename
    public var style = ""
    public var keywords = ""
    public var paths: [String]?      // photos picked by hand; nil takes everything in the folder

    public init() {}

    /// The `ingest_images` arguments; keywords are comma separated.
    public func arguments() -> [String: Any] {
        var args: [String: Any] = ["destination": destination]
        if let paths { args["paths"] = paths } else { args["folder"] = source; args["recursive"] = true }
        let r = rename.trimmingCharacters(in: .whitespaces)
        if !r.isEmpty { args["rename"] = r }
        if !backup.isEmpty { args["backup"] = backup }
        if !style.isEmpty { args["style"] = style }
        let words = keywords.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        if !words.isEmpty { args["keywords"] = words }
        return args
    }

    /// One line for the message after an ingest.
    public static func summary(_ result: [String: Any]) -> String {
        let imported = (result["import"] as? [String: Any])?["imported"] as? Int ?? 0
        var text = "Imported \(imported) new photo\(imported == 1 ? "" : "s")"
        if let n = result["already_in_library"] as? Int, n > 0 { text += ", \(n) skipped as already in the library" }
        if let n = result["already_in_destination"] as? Int, n > 0 { text += ", \(n) already there" }
        if let n = result["backed_up"] as? Int, n > 0 { text += ", \(n) backed up" }
        return text
    }
}

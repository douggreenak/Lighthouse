import Foundation

/// One saved set of import options: everything the dialog holds except the source, which is a different card each time.
public struct IngestPreset: Equatable, Sendable, Identifiable, Codable {
    public var name: String
    public var destination = ""
    public var rename = ""
    public var backup = ""
    public var style = ""
    public var keywords = ""
    public var id: String { name }

    public init(name: String, destination: String = "", rename: String = "", backup: String = "", style: String = "", keywords: String = "") {
        self.name = name; self.destination = destination; self.rename = rename
        self.backup = backup; self.style = style; self.keywords = keywords
    }
}

/// Named ingest presets in a JSON file (the same layout as the Linux client's), and the last one used.
public struct IngestPresets: Sendable {
    public let store: URL

    public init(store: URL) { self.store = store }

    private struct File: Codable { var presets: [IngestPreset] = []; var last = "" }

    private func read() -> File {
        guard let data = try? Data(contentsOf: store), let f = try? JSONDecoder().decode(File.self, from: data) else { return File() }
        return File(presets: f.presets.filter { !$0.name.isEmpty }, last: f.last)
    }

    private func write(_ f: File) {
        try? FileManager.default.createDirectory(at: store.deletingLastPathComponent(), withIntermediateDirectories: true)
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        if let data = try? enc.encode(f) { try? data.write(to: store) }      // only costs the shortcut when it fails
    }

    public func items() -> [IngestPreset] { read().presets }

    public func get(_ name: String) -> IngestPreset? { read().presets.first { $0.name == name } }

    /// Add a preset, or replace the one with this name; it becomes the last used.
    public func save(_ preset: IngestPreset) {
        var p = preset
        p.name = preset.name.trimmingCharacters(in: .whitespaces)
        guard !p.name.isEmpty else { return }
        var f = read()
        f.presets.removeAll { $0.name == p.name }
        f.presets.append(p)
        f.last = p.name
        write(f)
    }

    public func remove(_ name: String) {
        var f = read()
        f.presets.removeAll { $0.name == name }
        if f.last == name { f.last = "" }
        write(f)
    }

    /// The preset used most recently, if it still exists.
    public func last() -> String { let f = read(); return f.presets.contains { $0.name == f.last } ? f.last : "" }

    public func remember(_ name: String) { var f = read(); f.last = name; write(f) }
}

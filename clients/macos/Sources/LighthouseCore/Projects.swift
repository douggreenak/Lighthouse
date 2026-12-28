import Foundation

/// A project: a small file the user saves where they like, with its library folder beside it.
/// `Holiday.lighthouse` is JSON (name, created, the library folder's name); the engine's config directory is
/// `Holiday.library/` next to it. The same format as `clients/linux/lighthouse_gtk/projects.py`.
public struct Project: Equatable, Sendable {
    public static let fileExtension = "lighthouse"
    public static let format = 1

    public var path: URL?          // the project file; nil for a library made before projects existed
    public var name: String
    public var configDir: URL
    /// For a project on a network share: the library folder on the share; `configDir` is then this computer's working copy.
    public var remote: URL?

    public init(path: URL?, name: String, configDir: URL, remote: URL? = nil) {
        self.path = path; self.name = name; self.configDir = configDir; self.remote = remote
    }

    /// The project with its library on this computer's disk when the project file is on a network share.
    private static func placed(file: URL, name: String, library: URL) -> Project {
        ProjectSync.isNetworkPath(file) ? Project(path: file, name: name, configDir: ProjectSync.workDir(for: file), remote: library)
                                        : Project(path: file, name: name, configDir: library)
    }

    public struct Failure: Error, LocalizedError, Equatable {
        public let message: String
        public var errorDescription: String? { message }
    }

    /// The project file's URL with the extension on it.
    public static func normalize(_ url: URL) -> URL {
        url.pathExtension.lowercased() == fileExtension ? url : url.appendingPathExtension(fileExtension)
    }

    private static func libraryName(_ url: URL) -> String { url.deletingPathExtension().lastPathComponent + ".library" }

    /// Make a project file and its library folder; throws if one is already there.
    public static func create(_ url: URL, name: String? = nil) throws -> Project {
        let file = normalize(url.standardizedFileURL)
        guard !FileManager.default.fileExists(atPath: file.path) else { throw Failure(message: "\(file.lastPathComponent) already exists") }
        var title = (name ?? file.deletingPathExtension().lastPathComponent).trimmingCharacters(in: .whitespaces)
        if title.isEmpty { title = "Untitled" }
        let library = libraryName(file)
        let dir = file.deletingLastPathComponent()
        do {
            try FileManager.default.createDirectory(at: dir.appendingPathComponent(library), withIntermediateDirectories: true)
            let body: [String: Any] = ["lighthouse_project": format, "name": title,
                                       "created": Int(Date().timeIntervalSince1970), "library": library]
            try JSONSerialization.data(withJSONObject: body, options: [.prettyPrinted, .sortedKeys]).write(to: file)
        } catch {
            throw Failure(message: "Could not create the project: \(error.localizedDescription)")
        }
        return placed(file: file, name: title, library: dir.appendingPathComponent(library))
    }

    /// Read a project file; throws when it is missing or is not one.
    public static func load(_ url: URL) throws -> Project {
        let file = url.standardizedFileURL
        let name = file.lastPathComponent
        let data: Data
        do { data = try ProjectSync.read(file) } catch {
            // its share is away: what was last open here can still be worked on
            if ProjectSync.hasLocalCopy(file) {
                return Project(path: file, name: file.deletingPathExtension().lastPathComponent, configDir: ProjectSync.workDir(for: file),
                               remote: file.deletingLastPathComponent().appendingPathComponent(libraryName(file)))
            }
            throw Failure(message: "Could not open \(name): \(error.localizedDescription)")
        }
        guard let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any], let version = obj["lighthouse_project"] as? Int
        else { throw Failure(message: "\(name) is not a Lighthouse project") }
        if version > format { throw Failure(message: "\(name) was made by a newer Lighthouse") }
        let library = (obj["library"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? libraryName(file)
        if library.hasPrefix("/") || library.replacingOccurrences(of: "\\", with: "/").split(separator: "/").contains("..") {
            throw Failure(message: "\(name) names a library outside its folder")
        }
        let title = (obj["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? file.deletingPathExtension().lastPathComponent
        return placed(file: file, name: title, library: file.deletingLastPathComponent().appendingPathComponent(library))
    }
}

public struct RecentProject: Equatable, Sendable, Identifiable {
    public var path: String
    public var name: String
    public var opened: Int
    public var id: String { path }
}

/// The recent projects, newest first, kept in a JSON file apart from any project.
public struct RecentProjects: Sendable {
    public static let maxCount = 12
    public let store: URL

    public init(store: URL) { self.store = store }

    private func read() -> [RecentProject] {
        guard let data = try? Data(contentsOf: store), let arr = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] else { return [] }
        return arr.compactMap { d in
            guard let p = d["path"] as? String else { return nil }
            return RecentProject(path: p, name: d["name"] as? String ?? URL(fileURLWithPath: p).deletingPathExtension().lastPathComponent,
                                 opened: d["opened"] as? Int ?? 0)
        }
    }

    private func write(_ items: [RecentProject]) {
        let arr = items.map { ["path": $0.path, "name": $0.name, "opened": $0.opened] as [String: Any] }
        try? FileManager.default.createDirectory(at: store.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let data = try? JSONSerialization.data(withJSONObject: arr, options: [.prettyPrinted]) { try? data.write(to: store) }   // a list that cannot be saved only costs the shortcut
    }

    public func add(_ project: Project) {
        guard let path = project.path?.path else { return }
        var items = read().filter { $0.path != path }
        items.insert(RecentProject(path: path, name: project.name, opened: Int(Date().timeIntervalSince1970)), at: 0)
        write(Array(items.prefix(Self.maxCount)))
    }

    public func remove(_ path: String) { write(read().filter { $0.path != path }) }

    /// Recent projects whose file still exists, newest first.
    public func items() -> [RecentProject] { read().filter { ProjectSync.hasLocalCopy(URL(fileURLWithPath: $0.path)) || FileManager.default.fileExists(atPath: $0.path) } }

    /// "just now", "5 minutes ago", "yesterday"...
    public static func ago(_ then: Int, now: Int = Int(Date().timeIntervalSince1970)) -> String {
        let secs = max(0, now - then)
        if secs < 60 { return "just now" }
        for (size, unit) in [(86400 * 365, "year"), (86400 * 30, "month"), (86400 * 7, "week"), (86400, "day"), (3600, "hour"), (60, "minute")] where secs >= size {
            let n = secs / size
            if unit == "day", n == 1 { return "yesterday" }
            return "\(n) \(unit)\(n == 1 ? "" : "s") ago"
        }
        return "just now"
    }
}

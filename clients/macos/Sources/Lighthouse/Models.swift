import AppKit
import LighthouseCore
import Observation

@Observable
final class Photo: Identifiable {
    let id: Int          // the engine's image id
    let path: String
    var rating: Int
    var rejected: Bool
    var labels: [String]
    var thumbnail: NSImage?
    @ObservationIgnored var wanted = false   // a visible cell is waiting for the thumbnail
    @ObservationIgnored var queued = false
    var name: String { (path as NSString).lastPathComponent }

    init(id: Int, path: String, rating: Int, labels: [String], rejected: Bool = false) {
        self.id = id; self.path = path; self.rating = rating; self.labels = labels
        self.rejected = rejected || rating < 0
    }
}

extension Photo: Hashable {
    static func == (a: Photo, b: Photo) -> Bool { a.id == b.id }
    func hash(into hasher: inout Hasher) { hasher.combine(id) }
}

struct FilmRoll: Identifiable, Hashable {
    let id: Int
    let name: String
    let images: Int
}

@MainActor @Observable
final class LibraryModel {
    var engine: Engine?
    var rolls: [FilmRoll] = []
    var selectedRoll: FilmRoll?          // nil means all photos
    var photos: [Photo] = []
    var message: String?                 // a toast
    var alert: String?                   // an error dialog
    var importing = false
    var startupError: String?
    @ObservationIgnored lazy var loader = ThumbnailLoader { [weak self] in self?.engine }

    static let shared = LibraryModel()
    let options = LaunchOptions.parse(CommandLine.arguments)

    var configDir: URL {
        options.configDir ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Lighthouse", isDirectory: true)
    }

    func start() async {
        do {
            engine = try await Engine(configDir: configDir)
            await reload()
            if let dir = options.importDir { await importFolder(URL(fileURLWithPath: dir)) }
        } catch {
            startupError = error.localizedDescription
        }
    }

    func reload() async {
        guard let engine else { return }
        do {
            let r = try await engine.call("list_film_rolls")
            if let arr = try r.decodeJSON() as? [[String: Any]] {
                rolls = arr.map { FilmRoll(id: $0["film_roll"] as? Int ?? 0,
                                           name: $0["name"] as? String ?? "",
                                           images: $0["images"] as? Int ?? 0) }
            }
            var args: [String: Any] = [:]
            if let roll = selectedRoll { args["film_roll"] = roll.id }
            let l = try await engine.call("list_images", args)
            if let arr = try l.decodeJSON() as? [[String: Any]] {
                photos = arr.map { Photo(id: $0["imgid"] as? Int ?? 0, path: $0["path"] as? String ?? "",
                                         rating: $0["rating"] as? Int ?? 0,
                                         labels: $0["color_labels"] as? [String] ?? [],
                                         rejected: $0["rejected"] as? Bool ?? false) }
            }
        } catch {
            alert = error.localizedDescription
        }
    }

    func importFolder(_ url: URL) async {
        guard let engine else { return }
        importing = true
        _ = try? await engine.call("import_images", ["folder": url.path, "recursive": true])
        importing = false
        await reload()
    }

    /// An edit was saved: the cached thumbnail is out of date.
    func photoEdited(_ photo: Photo) {
        photo.thumbnail = nil
        photo.queued = false
        if photo.wanted { loader.want(photo) }
    }

    func export(_ photos: [Photo], options: ExportOptions) async {
        guard let engine else { return }
        let args = exportArguments(imgids: photos.map(\.id), folder: options.folder.path, format: options.format,
                                   quality: options.format.isLossy ? options.quality : nil,
                                   longEdge: options.longEdge)
        do {
            let r = try await engine.call("export_images", args)
            if !r.isError, let info = try r.decodeJSON() as? [String: Any], let n = info["exported"] as? Int {
                message = "Exported \(n) photo\(n == 1 ? "" : "s") to \(options.folder.lastPathComponent)"
            } else {
                message = "Export failed: \(r.text)"
            }
        } catch {
            message = "Export failed: \(error.localizedDescription)"
        }
    }
}

/// Fetches thumbnails one at a time, most recently shown first.
///
/// The engine renders requests in order, so firing one per cell as the grid
/// scrolls would make it render pictures already scrolled past. A cell that is
/// no longer visible is skipped. Same design as ThumbLoader in the Linux client.
@MainActor
final class ThumbnailLoader {
    private var stack: [Photo] = []
    private var worker: Task<Void, Never>?
    private let engine: () -> Engine?

    init(engine: @escaping () -> Engine?) { self.engine = engine }

    func want(_ photo: Photo) {
        photo.wanted = true
        guard photo.thumbnail == nil, !photo.queued else { return }
        photo.queued = true
        stack.append(photo)
        if worker == nil { worker = Task { await run() } }
    }

    func unwant(_ photo: Photo) { photo.wanted = false }

    private func run() async {
        while let photo = stack.popLast() {
            photo.queued = false
            guard photo.wanted, photo.thumbnail == nil, let engine = engine() else { continue }
            if let r = try? await engine.call("thumbnail", ["imgid": photo.id, "size": 256]),
               let data = r.imageData, let image = NSImage(data: data) {
                photo.thumbnail = image
            }
        }
        worker = nil
    }
}

import AppKit
import LighthouseCore
import Observation

@Observable
final class Photo: Identifiable {
    let id: Int          // the engine's image id
    let path: String
    var rating: Int
    var labels: [String]
    var thumbnail: NSImage?
    var name: String { (path as NSString).lastPathComponent }

    init(id: Int, path: String, rating: Int, labels: [String]) {
        self.id = id; self.path = path; self.rating = rating; self.labels = labels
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
    var message: String?
    var startupError: String?

    static var configDir: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Lighthouse", isDirectory: true)
    }

    func start() async {
        do {
            engine = try await Engine(configDir: Self.configDir)
            await reload()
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
                                         labels: $0["color_labels"] as? [String] ?? []) }
            }
        } catch {
            message = error.localizedDescription
        }
    }

    func importFolder(_ url: URL) async {
        guard let engine else { return }
        message = "Importing…"
        _ = try? await engine.call("import_images", ["folder": url.path, "recursive": true])
        message = nil
        await reload()
    }

    /// Fetch a thumbnail unless the cell scrolled away first. The short wait is
    /// what keeps the engine from rendering pictures already scrolled past.
    func loadThumbnail(_ photo: Photo) async {
        guard photo.thumbnail == nil, let engine else { return }
        try? await Task.sleep(for: .milliseconds(60))
        if Task.isCancelled { return }
        if let r = try? await engine.call("thumbnail", ["imgid": photo.id, "size": 256]),
           let data = r.imageData, let image = NSImage(data: data) {
            photo.thumbnail = image
        }
    }

    func export(_ photos: [Photo], options: ExportOptions) async {
        guard let engine else { return }
        var args: [String: Any] = ["imgids": photos.map(\.id), "out_dir": options.folder.path,
                                   "format": options.format.rawValue]
        if options.format.isLossy { args["quality"] = options.quality }
        if options.longEdge > 0 { args["width"] = options.longEdge; args["height"] = options.longEdge }
        message = "Exporting…"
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

enum ExportFormat: String, CaseIterable, Identifiable {
    case jpeg, png, tiff, webp
    var id: String { rawValue }
    var title: String { rawValue == "jpeg" ? "JPEG" : rawValue == "webp" ? "WebP" : rawValue.uppercased() }
    var isLossy: Bool { self == .jpeg || self == .webp }
}

struct ExportOptions {
    var format: ExportFormat = .jpeg
    var quality = 92
    var longEdge = 0      // 0 keeps the original size
    var folder = FileManager.default.urls(for: .picturesDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Lighthouse Exports", isDirectory: true)
}

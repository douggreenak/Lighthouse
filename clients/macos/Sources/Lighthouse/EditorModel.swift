import AppKit
import LighthouseCore
import Observation

/// State of the viewer: slider values, the picture on screen, and saving.
@MainActor @Observable
final class EditorModel {
    let photo: Photo
    private let engine: Engine
    private let library: LibraryModel
    var values = Basic.zeroValues()
    var image: NSImage?
    var busy = false
    var status = ""
    @ObservationIgnored private var activeOps = Set<String>()
    @ObservationIgnored private var loaded = false
    @ObservationIgnored private var seq = 0
    @ObservationIgnored private var shown = 0
    @ObservationIgnored private var commitTask: Task<Void, Never>?

    init(photo: Photo, engine: Engine, library: LibraryModel) {
        self.photo = photo
        self.engine = engine
        self.library = library
        self.image = photo.thumbnail
    }

    func load() async {
        if let r = try? await engine.call("get_history", ["imgid": photo.id]),
           let history = try? r.decodeJSON() as? [[String: Any]] {
            values = Basic.values(fromHistory: history)
            activeOps = Set(history.compactMap {
                ($0["enabled"] as? Bool == true && ($0["multi_priority"] as? Int ?? 0) == 0)
                    ? $0["operation"] as? String : nil })
        }
        loaded = true
        requestPreview()
    }

    func set(_ key: String, to value: Double) {
        values[key] = value
        guard loaded else { return }
        requestPreview()
        scheduleCommit()
    }

    func resetAll() {
        for key in values.keys { values[key] = 0 }
        requestPreview()
        scheduleCommit()
    }

    private func requestPreview() {
        seq += 1
        let mine = seq
        let stack = Basic.stack(for: values, activeOps: activeOps)
        busy = true
        Task {
            let r: ToolResult
            do { r = try await engine.call("preview", ["imgid": photo.id, "size": 1600, "stack": stack]) }
            catch {
                if mine == seq { busy = false }
                status = error.localizedDescription
                return
            }
            if mine == seq { busy = false }
            guard !r.cancelled, mine >= shown else { return }   // a newer one is coming or shown
            if r.isError { status = r.text; return }
            if let data = r.imageData, let img = NSImage(data: data) {
                shown = mine
                image = img
                status = ""
            } else {
                status = "could not show the preview"
            }
        }
    }

    private func scheduleCommit() {
        commitTask?.cancel()
        commitTask = Task {
            try? await Task.sleep(for: .milliseconds(1200))
            if !Task.isCancelled { await commit() }
        }
    }

    /// Write the current sliders into the image's history.
    func commit() async {
        commitTask?.cancel()
        let stack = Basic.stack(for: values, activeOps: activeOps)
        guard !stack.isEmpty else { return }
        activeOps = activeOps.union(Basic.opsOn(stack)).subtracting(Basic.opsOff(stack))
        _ = try? await engine.call("render", ["input": ["imgid": photo.id], "width": 64, "height": 64,
                                              "stack": stack])
        library.photoEdited(photo)   // the cached thumbnail no longer matches
    }
}

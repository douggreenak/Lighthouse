import AppKit
import LighthouseCore
import SwiftUI

/// Turning and mirroring, Previous and Sync, export again, auto advance and lights out.
extension LibraryModel {
    static let transforms: [(title: String, op: String)] = [("Rotate Left", "rotate_left"), ("Rotate Right", "rotate_right"),
                                                            ("Flip Horizontally", "flip_horizontal"), ("Flip Vertically", "flip_vertical")]

    func transform(_ op: String, _ photos: [Photo]) async {
        guard let engine, !photos.isEmpty else { message = "Select photos first"; return }
        await activeEditor?.commit()
        busyCount += 1
        defer { busyCount -= 1 }
        let r = try? await engine.call("transform_images", ["imgids": photos.map(\.id), "op": op])
        if r == nil || r!.isError { message = "Could not turn the photo: \(r?.text ?? "")" }
        await editsChanged(photos)
    }

    /// Edits were changed behind the editor's back: new thumbnails, and the open photo is read again.
    private func editsChanged(_ photos: [Photo]) async {
        for p in photos { photoEdited(p) }
        if let editor = activeEditor, photos.contains(where: { $0.id == editor.photo.id }) { await editor.reloadFromHistory() }
    }

    /// The settings of the last photo edited, onto this one.
    func applyPrevious() async {
        let targets = contextPhotos.filter { $0.id != previousPhoto?.id }
        guard let previous = previousPhoto, !targets.isEmpty else {
            message = "Open another photo first: Previous copies from the last one you edited"
            return
        }
        await copy(from: previous, to: targets, done: "Applied the previous photo's settings")
    }

    /// The open (or first selected) photo's settings onto the rest of the selection.
    func syncSettings() async {
        let source = opened ?? selectedPhotos.first
        let targets = selectedPhotos.filter { $0.id != source?.id }
        guard let source, !targets.isEmpty else { message = "Select the photos to sync to (⌘-click or ⇧-click)"; return }
        await copy(from: source, to: targets, done: "Synced the settings")
    }

    private func copy(from source: Photo, to targets: [Photo], done: String) async {
        guard let engine else { return }
        await activeEditor?.commit()
        let (kept, keptName) = (clipboard, clipboardSource)
        await copySettings(from: source)
        let stack = clipboard ?? []
        (clipboard, clipboardSource) = (kept, keptName)      // what the person copied stays
        guard !stack.isEmpty else { message = "That photo has no edits to copy"; return }
        busyCount += 1
        defer { busyCount -= 1 }
        for p in targets { _ = try? await engine.call("commit_edit", ["imgid": p.id, "stack": stack]) }
        await editsChanged(targets)
        message = "\(done) onto \(targets.count) photo\(targets.count == 1 ? "" : "s")"
    }

    /// Export with the format, size and folder used last time; asks when nothing was exported yet.
    func exportAgain() {
        let d = UserDefaults.standard
        guard !contextPhotos.isEmpty else { message = "Select photos first"; return }
        guard let folder = d.string(forKey: "export.folder"), let format = d.string(forKey: "export.format").flatMap(ExportFormat.init(rawValue:)) else {
            NotificationCenter.default.post(name: .exportSelection, object: nil)
            return
        }
        var o = ExportOptions()
        o.folder = URL(fileURLWithPath: folder, isDirectory: true)
        o.format = format
        o.quality = d.object(forKey: "export.quality") as? Int ?? o.quality
        o.longEdge = d.integer(forKey: "export.size")
        let photos = contextPhotos
        Task {
            await activeEditor?.commit()
            await export(photos, options: o)
        }
    }

    func rememberExport(_ o: ExportOptions) {
        let d = UserDefaults.standard
        d.set(o.folder.path, forKey: "export.folder")
        d.set(o.format.rawValue, forKey: "export.format")
        d.set(o.quality, forKey: "export.quality")
        d.set(o.longEdge, forKey: "export.size")
    }

    var autoAdvance: Bool {
        get { UserDefaults.standard.bool(forKey: "autoAdvance") }
        set {
            UserDefaults.standard.set(newValue, forKey: "autoAdvance")
            message = "Auto advance is \(newValue ? "on" : "off")"
        }
    }

    /// After marking one photo, on to the next (the menu's switch, or Caps Lock).
    func advance(after photos: [Photo]) {
        guard autoAdvance || NSEvent.modifierFlags.contains(.capsLock), photos.count == 1, !filter.undecided else { return }
        if let open = opened {
            let strip = filmstrip
            if let i = strip.firstIndex(of: open), i + 1 < strip.count { opened = strip[i + 1] }
        } else {
            moveSelection(1, extend: false)
        }
    }

    func lightsOut() {
        guard let photo = opened ?? selectedPhotos.first else { message = "Select a photo first"; return }
        LightsOut.show(self, photo)
    }
}

/// Nothing but the photo on black; L, Esc or a click comes back, the arrows go on to the neighbors.
@MainActor
final class LightsOut: NSWindow {
    private static var current: LightsOut?
    private let picture = NSImageView()
    private weak var library: LibraryModel?
    private var photo: Photo

    static func show(_ library: LibraryModel, _ photo: Photo) {
        current?.close()
        let screen = NSApp.keyWindow?.screen ?? NSScreen.main
        let w = LightsOut(library, photo, frame: screen?.frame ?? NSRect(x: 0, y: 0, width: 1280, height: 800))
        current = w
        w.makeKeyAndOrderFront(nil)
    }

    private init(_ library: LibraryModel, _ photo: Photo, frame: NSRect) {
        self.library = library
        self.photo = photo
        super.init(contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
        isReleasedWhenClosed = false
        level = .modalPanel
        backgroundColor = .black
        picture.imageScaling = .scaleProportionallyUpOrDown
        picture.setAccessibilityLabel("The photo on black")
        contentView = picture
        load()
    }

    override var canBecomeKey: Bool { true }

    private func load() {
        guard let engine = library?.engine else { return }
        let wanted = photo.id
        Task { [weak self] in
            guard let r = try? await engine.call("preview", ["imgid": wanted, "size": 2048, "format": "jpeg"]),
                  let data = r.imageData, let self, self.photo.id == wanted else { return }
            self.picture.image = NSImage(data: data)
        }
    }

    override func close() {
        super.close()
        if Self.current === self { Self.current = nil }
    }

    override func mouseDown(with event: NSEvent) { close() }

    override func keyDown(with event: NSEvent) {
        switch event.keyCode {
        case 53: close()                                   // Esc
        case 123, 124:                                     // left, right
            guard let list = library?.filmstrip, let i = list.firstIndex(where: { $0.id == photo.id }) else { return }
            let j = i + (event.keyCode == 123 ? -1 : 1)
            if list.indices.contains(j) { photo = list[j]; load() }
        default:
            if event.charactersIgnoringModifiers?.lowercased() == "l" { close() }
        }
    }
}

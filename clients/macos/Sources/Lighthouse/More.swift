import UniformTypeIdentifiers
import AppKit
import LighthouseCore
import SwiftUI

/// Turning and mirroring, Previous and Sync, export again, auto advance and lights out.
extension LibraryModel {
    static let transforms: [(title: String, op: String)] = [("Rotate Left", "rotate_left"), ("Rotate Right", "rotate_right"),
                                                            ("Flip Horizontally", "flip_horizontal"), ("Flip Vertically", "flip_vertical"),
                                                            ("Correct for the Lens", "lens_on"), ("Remove Lens Correction", "lens_off")]

    /// Choose a GPS track, then place the photos along it by when each was taken.
    func addLocationsFromTrack(_ photos: [Photo]) async {
        guard let engine, !photos.isEmpty else { message = "Select photos first"; return }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [UTType(filenameExtension: "gpx")].compactMap { $0 }
        panel.message = "Choose a GPS track (.gpx)"
        guard panel.runModal() == .OK, let track = panel.url?.path else { return }
        guard let r = try? await engine.call("set_location", ["imgids": photos.map(\.id), "gpx": track]), !r.isError,
              let found = try? r.decodeJSON() as? [String: Any], let placed = found["located"] as? Int else {
            message = "Could not read that GPS track"
            return
        }
        let outside = found["outside"] as? Int ?? 0
        message = "Placed \(placed) photo\(placed == 1 ? "" : "s")" + (outside > 0 ? ", \(outside) taken outside the track" : "")
    }

    func transform(_ op: String, _ photos: [Photo]) async {
        guard let engine, !photos.isEmpty else { message = "Select photos first"; return }
        await activeEditor?.commit()
        activeEditor?.comparing = false      // the unedited picture was framed the old way
        busyCount += 1
        defer { busyCount -= 1 }
        let editor = editorShowing(photos)
        let before = await editor?.snapshot()
        let r = try? await engine.call("transform_images", ["imgids": photos.map(\.id), "op": op])
        if r == nil || r!.isError { message = "Could not change the photo: \(r?.text ?? "")" }
        await editsChanged(photos)
        if r?.isError == false { editor?.addStep(before) }
    }

    /// The editor, when its photo is one of these: a change to them is then a step of its Undo too.
    private func editorShowing(_ photos: [Photo]) -> EditorModel? {
        guard let editor = activeEditor, photos.contains(where: { $0.id == editor.photo.id }) else { return nil }
        return editor
    }

    /// Edits were changed behind the editor's back: new thumbnails, and the open photo is read again.
    func editsChanged(_ photos: [Photo]) async {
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

    /// Make the selected photos as bright as the open (or first selected) one, going by how each was shot.
    func matchExposure() async {
        let source = opened ?? selectedPhotos.first
        let targets = selectedPhotos.filter { $0.id != source?.id }
        guard let engine, let source, !targets.isEmpty else { message = "Select the photos to match (⌘-click or ⇧-click)"; return }
        await activeEditor?.commit()
        busyCount += 1
        defer { busyCount -= 1 }
        let editor = editorShowing(targets)
        let own = await editor?.snapshot()
        let kept = await keepEdits(targets)
        guard let r = try? await engine.call("match_exposures", ["reference": source.id, "imgids": targets.map(\.id)]), !r.isError,
              let d = try? r.decodeJSON() as? [String: Any], let matched = d["matched"] as? Int else {
            message = "That photo does not say its shutter speed, aperture and ISO"
            return
        }
        await editsChanged(targets)
        editor?.addStep(own)
        let skipped = d["skipped"] as? Int ?? 0
        sayUndoable("Matched the exposure of \(matched) photo\(matched == 1 ? "" : "s")"
            + (skipped > 0 ? ", \(skipped) without shooting details left alone" : ""), matched > 0 ? kept : nil)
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
        let editor = editorShowing(targets)
        let own = await editor?.snapshot()
        let before = await keepEdits(targets)
        var refused = 0
        for p in targets {
            let r = try? await engine.call("commit_edit", ["imgid": p.id, "stack": stack])
            if r == nil || r!.isError { refused += 1 }
        }
        await editsChanged(targets)
        editor?.addStep(own)
        if refused > 0 { message = "Could not change \(refused) of \(targets.count) photos"; return }
        sayUndoable("\(done) onto \(targets.count) photo\(targets.count == 1 ? "" : "s")", before)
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
        o.stripMetadata = d.bool(forKey: "export.private")
        o.removeLocation = d.bool(forKey: "export.nolocation")
        o.nameTemplate = d.string(forKey: "export.name") ?? ""
        o.colorSpace = d.string(forKey: "export.space") ?? ""
        o.sharpenFor = d.string(forKey: "export.sharpen") ?? ""
        o.watermark = d.string(forKey: "export.watermark") ?? ""
        o.watermarkPosition = d.object(forKey: "export.position") as? Int ?? 8
        o.maxKB = d.integer(forKey: "export.maxkb")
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
        d.set(o.stripMetadata, forKey: "export.private")
        d.set(o.removeLocation, forKey: "export.nolocation")
        d.set(o.nameTemplate, forKey: "export.name")
        d.set(o.colorSpace, forKey: "export.space")
        d.set(o.sharpenFor, forKey: "export.sharpen")
        d.set(o.watermark, forKey: "export.watermark")
        d.set(o.watermarkPosition, forKey: "export.position")
        d.set(o.maxKB, forKey: "export.maxkb")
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

    private func ask(_ title: String, _ info: String, _ text: String, ok: String) -> String? {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = info
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
        field.stringValue = text
        alert.accessoryView = field
        alert.addButton(withTitle: ok)
        alert.addButton(withTitle: "Cancel")
        alert.window.initialFirstResponder = field
        return alert.runModal() == .alertFirstButtonReturn ? field.stringValue.trimmingCharacters(in: .whitespaces) : nil
    }

    /// Rename or re-date: then the library is read again, names and order included.
    private func changeFiles(_ tool: String, _ photos: [Photo], _ extra: [String: Any]) async {
        guard let engine else { return }
        await activeEditor?.commit()
        opened = nil                       // the viewer holds the old name
        busyCount += 1
        defer { busyCount -= 1 }
        var args = extra
        args["imgids"] = photos.map(\.id)
        let r = try? await engine.call(tool, args)
        if r == nil || r!.isError { alert = r?.text ?? "That did not work" }
        else if tool == "move_images", let j = (try? r!.decodeJSON()) as? [String: Any], let failed = j["failed"] as? Int, failed > 0 {
            alert = "\(failed) could not be moved: a file of that name is already there, or it is missing"
        }
        await reload()
    }

    /// Another version of each photo, with its own edits, starting from the same ones.
    /// A 16-bit copy of the photo as edited joins the library and opens in the image editor of your choice.
    func editInAnotherApp() async {
        guard let engine, let photo = opened ?? contextPhotos.first else { message = "Select a photo first"; return }
        await activeEditor?.commit()
        busyCount += 1
        defer { busyCount -= 1 }
        guard let r = try? await engine.call("edit_copy", ["imgid": photo.id]), !r.isError,
              let d = try? r.decodeJSON() as? [String: Any], let id = d["imgid"] as? Int, let path = d["path"] as? String else {
            message = "Could not make a copy to edit; is the folder read-only?"
            return
        }
        await reload()
        if editedOutside.isEmpty {
            // back in the app: the other program may have saved, so the copies are drawn again
            NotificationCenter.default.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in
                Task { @MainActor in await self?.reload() }
            }
        }
        editedOutside.insert(id)
        let panel = NSOpenPanel()
        panel.message = "Choose the app to edit the copy in"
        panel.directoryURL = URL(fileURLWithPath: "/Applications")
        panel.allowedContentTypes = [.application]
        guard panel.runModal() == .OK, let app = panel.url else { return }
        _ = try? await NSWorkspace.shared.open([URL(fileURLWithPath: path)], withApplicationAt: app,
                                               configuration: NSWorkspace.OpenConfiguration())
    }

    func makeVirtualCopy() async {
        let photos = contextPhotos
        guard let engine, !photos.isEmpty else { message = "Select photos first"; return }
        var made = 0
        for p in photos {
            if let r = try? await engine.call("duplicate_image", ["imgid": p.id, "copy_edits": true]), !r.isError { made += 1 }
        }
        message = "Made \(made) virtual cop\(made == 1 ? "y" : "ies")"
        await reload()
    }

    func askRename() {
        let photos = contextPhotos
        guard let first = photos.first else { message = "Select photos first"; return }
        let start = photos.count > 1 ? "{date}_{seq}" : (first.name as NSString).deletingPathExtension
        guard let pattern = ask("Rename \(photos.count) photo\(photos.count == 1 ? "" : "s")",
                                "The files themselves are renamed, with their sidecars. Use {name} {seq} {date} {year} {month} {day}; the date is the capture date and the extension is kept.",
                                start, ok: "Rename"), !pattern.isEmpty else { return }
        Task { await changeFiles("rename_images", photos, ["pattern": pattern]) }
    }

    /// Move the files themselves into another folder; edits and ratings stay with them.
    func askMove() {
        let photos = contextPhotos
        guard !photos.isEmpty else { message = "Select photos first"; return }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Move Here"
        guard panel.runModal() == .OK, let folder = panel.url else { return }
        Task { await changeFiles("move_images", photos, ["folder": folder.path]) }
    }

    /// A watched folder: what arrives there shows up by itself, until Lighthouse is closed.
    func toggleWatch() {
        if watched != nil {
            watchTask?.cancel()
            watched = nil
            return
        }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.prompt = "Watch"
        guard panel.runModal() == .OK, let folder = panel.url?.path else { return }
        watched = folder
        message = "Watching \(URL(fileURLWithPath: folder).lastPathComponent) for new photos"
        watchTask = Task { @MainActor [weak self] in
            var new = 0
            while !Task.isCancelled {
                if let self, let engine = self.engine, let r = try? await engine.call("watch_folder", ["folder": folder]), !r.isError,
                   let j = (try? r.decodeJSON()) as? [String: Any], let ids = j["imported"] as? [Any] {
                    new += ids.count
                }
                // not under someone's hands: after the viewer is closed
                if let self, new > 0, self.opened == nil {
                    self.message = "Added \(new) new photo\(new == 1 ? "" : "s")"
                    new = 0
                    await self.reload()
                }
                try? await Task.sleep(for: .seconds(4))
            }
        }
    }

    func askCaptureTime() async {
        let photos = contextPhotos
        guard let engine, let first = photos.first else { message = "Select photos first"; return }
        var taken = ""
        if let r = try? await engine.call("get_metadata", ["imgid": first.id]), let json = try? r.decodeJSON() as? [String: Any],
           let exif = json["exif"] as? [String: Any], let t = exif["datetime_taken"] as? String, t.count >= 19 {
            taken = t.prefix(10).replacingOccurrences(of: ":", with: "-") + t.dropFirst(10).prefix(9)
        }
        let others = photos.count > 2 ? "; the other \(photos.count - 1) photos move by the same amount" : photos.count == 2 ? "; the other photo moves by the same amount" : ""
        guard let to = ask("Change capture time", "The new time of \(first.name)\(others).",
                           taken.isEmpty ? "2025-01-01 12:00:00" : taken, ok: "Change") else { return }
        await changeFiles("set_capture_time", photos, ["to": to])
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
            guard let r = try? await engine.call("preview", forScreen(["imgid": wanted, "size": 2048, "format": "jpeg"])),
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

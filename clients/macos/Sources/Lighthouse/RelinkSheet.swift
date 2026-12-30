import AppKit
import LighthouseCore
import SwiftUI

/// Photos whose folder is not where the project says: the project was opened on another computer, a drive has another
/// name, a folder was moved. One window lists every folder that cannot be found and lets the user say where each one is
/// now (or one folder that holds them all).
struct RelinkSheet: View {
    @Environment(LibraryModel.self) private var library
    let rolls: [RollInfo]
    let onClose: () -> Void
    @State private var found: [Int: String] = [:]
    @State private var busy = false

    private var remaining: [RollInfo] { rolls.filter { found[$0.id] == nil } }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Photos not found").font(.title2.weight(.semibold))
            Text("The edits are safe in the project. If these photos are on a network share or a drive, connect it and they come back by themselves. If they have moved (another computer, another name, a new folder), say where they are now; folders that moved together are found together.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            List(rolls) { r in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(r.name.isEmpty ? RollInfo.lastPart(r.folder) : r.name)
                        Text(found[r.id] ?? "\(r.folder)  ·  \(r.images) photo\(r.images == 1 ? "" : "s")")
                            .font(.caption).foregroundStyle(.secondary).lineLimit(2)
                    }
                    Spacer()
                    if found[r.id] != nil { Image(systemName: "checkmark.circle.fill").foregroundStyle(.green) }
                    else { Button("Locate…") { Task { await locate(r) } }.disabled(busy) }
                }
            }
            .frame(minHeight: 180)
            HStack {
                if remaining.count > 1 { Button("They Are All in One Folder…") { Task { await locateAll() } }.disabled(busy) }
                Spacer()
                Button(remaining.isEmpty ? "Done" : "Not Now") { onClose() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 620, height: 460)
    }

    private func pick(_ message: String) -> String? {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.message = message
        return panel.runModal() == .OK ? panel.url?.path : nil
    }

    private func relink(_ r: RollInfo, to folder: String, quiet: Bool) async {
        guard let engine = library.engine else { return }
        busy = true
        defer { busy = false }
        guard let res = try? await engine.call("relink_film_roll", ["film_roll": r.id, "folder": folder]) else { return }
        if res.isError { if !quiet { library.message = res.text }; return }
        let info = (try? res.decodeJSON()) as? [String: Any]
        found[r.id] = "\(info?["found"] as? Int ?? 0) of \(info?["images"] as? Int ?? r.images) photos found in \(folder)"
        for other in info?["also"] as? [Int] ?? [] { found[other] = "found with it" }
        await library.reload()
    }

    private func locate(_ r: RollInfo) async {
        guard let p = pick("Where are the photos of \(r.name.isEmpty ? RollInfo.lastPart(r.folder) : r.name) now?") else { return }
        await relink(r, to: p, quiet: false)
    }

    /// Each missing folder is looked for by its own name inside the folder picked (or the folder itself, for one).
    private func locateAll() async {
        guard let parent = pick("Which folder holds the folders of these photos?") else { return }
        for r in remaining where found[r.id] == nil {
            for c in RollInfo.candidates(r, parent: parent) {
                var d: ObjCBool = false
                if FileManager.default.fileExists(atPath: c, isDirectory: &d), d.boolValue { await relink(r, to: c, quiet: true); break }
            }
        }
    }
}

extension LibraryModel {
    /// Ask about the folders every few seconds, so a share that drops or returns is noticed.
    func watchFolders() {
        folderWatch?.cancel()
        folderStates = nil
        folderBanner = ""
        folderWatch = Task { [weak self] in
            while !Task.isCancelled {
                await self?.checkMissingRolls()
                try? await Task.sleep(for: .seconds(6))
            }
        }
    }

    func checkMissingRolls() async {
        guard let engine, let r = try? await engine.call("folder_status"), !r.isError,
              let rows = FolderStatus.parse(r.text), !Task.isCancelled else { return }
        let states = Dictionary(rows.map { ($0.id, $0.state) }, uniquingKeysWith: { a, _ in a })
        let first = folderStates == nil
        let before = folderStates ?? [:]
        if folderStates != states { folderStates = states }
        let away = Set(states.filter { $0.value != "ok" }.keys)
        if missingRolls != away { missingRolls = away }
        let text = FolderStatus.summary(rows)
        if folderBanner != text { folderBanner = text }
        if states.contains(where: { $0.value == "ok" && (before[$0.key] ?? "ok") != "ok" }) { foldersBack() }
        // asked once: about everything that is not there when the project opens (it may be from another computer), and
        // later only about folders moved or deleted, since a share that drops only needs connecting again
        let ask = Set(states.filter { $0.value == "missing" || (first && $0.value == "offline") }.keys)
        if !ask.isEmpty, !relinkAsked {
            relinkAsked = true
            await showRelink(ids: ask)
        }
    }

    private func foldersBack() {
        message = "The photos are available again"
        for p in allPhotos where p.thumbnailFailed || p.thumbnail == nil {
            p.thumbnailFailed = false
            p.thumbnailTries = 0
            if p.wanted { loader.want(p) }
        }
        editor?.reloadPicture()
    }

    func showRelink(_ only: [RollInfo]? = nil, ids: Set<Int>? = nil) async {
        if let only { relinkRolls = only; return }
        let wanted = ids ?? missingRolls
        guard let engine, let r = try? await engine.call("list_film_rolls"), !r.isError else { return }
        let gone = RollInfo.parse(r.text).filter { wanted.contains($0.id) }
        if gone.isEmpty { message = "No photos are missing" } else { relinkRolls = gone }
    }

    /// Rename a keyword or collection; a name already in use joins the two.
    func renameTag(_ tag: String) {
        // a collection is renamed without the prefix that marks it as one
        let prefix = tag.hasPrefix(LibraryModel.collectionPrefix) ? LibraryModel.collectionPrefix : ""
        let alert = NSAlert()
        alert.messageText = "Rename"
        alert.informativeText = "A name already in use joins the two together."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
        field.stringValue = String(tag.dropFirst(prefix.count))
        alert.accessoryView = field
        alert.addButton(withTitle: "Rename")
        alert.addButton(withTitle: "Cancel")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let typed = field.stringValue.trimmingCharacters(in: CharacterSet(charactersIn: "| "))
        if !typed.isEmpty, prefix + typed != tag { changeTag(tag, to: prefix + typed) }
    }

    func deleteTag(_ tag: String) {
        let alert = NSAlert()
        alert.messageText = "Delete “\(tag.replacingOccurrences(of: LibraryModel.collectionPrefix, with: ""))”?"
        alert.informativeText = "It is taken off every photo, with anything filed under it. The photos stay."
        alert.addButton(withTitle: "Delete")
        alert.addButton(withTitle: "Cancel")
        if alert.runModal() == .alertFirstButtonReturn { changeTag(tag, to: nil) }
    }

    private func changeTag(_ tag: String, to: String?) {
        guard let engine else { return }
        var args: [String: Any] = ["name": tag]
        if let to { args["to"] = to }
        Task {
            if let r = try? await engine.call("change_tag", args), r.isError { message = r.text }
            if selectedTag == tag { selectedTag = nil }
            await reload()
        }
    }

    /// Give a folder a name: the one the sidebar shows (kept in the project), or with the box ticked the folder's own.
    func renameRoll(_ roll: FilmRoll) {
        let alert = NSAlert()
        alert.messageText = "Rename"
        let folder = RollInfo.lastPart(roll.folder)
        alert.informativeText = "This is the name the sidebar shows. Leave it empty to go back to the folder's name (\(folder))."
        let field = NSTextField(frame: NSRect(x: 0, y: 28, width: 300, height: 24))
        field.stringValue = roll.name
        let disk = NSButton(checkboxWithTitle: "Rename the folder on the disk too", target: nil, action: nil)
        disk.frame = NSRect(x: 0, y: 0, width: 300, height: 20)
        disk.isHidden = roll.inProject
        // on the disk it is the folder's own name that is edited, not the longer one the sidebar may show
        let swap = Action { field.stringValue = disk.state == .on ? folder : roll.name }
        disk.target = swap
        disk.action = #selector(Action.run)
        let box = NSView(frame: NSRect(x: 0, y: 0, width: 300, height: 52))
        box.addSubview(field)
        box.addSubview(disk)
        alert.accessoryView = box
        alert.addButton(withTitle: "Rename")
        alert.addButton(withTitle: "Cancel")
        let answer = withExtendedLifetime(swap) { alert.runModal() }
        guard answer == .alertFirstButtonReturn else { return }
        changeFolder(disk.state == .on ? "rename_folder" : "rename_film_roll", ["film_roll": roll.id, "name": field.stringValue])
    }

    func deleteRoll(_ roll: FilmRoll) {
        let alert = NSAlert()
        alert.messageText = "Delete “\(roll.name)” from disk?"
        alert.informativeText = "Its \(roll.images) photos and their sidecar files go to the Trash. Other files in the folder stay, and so do folders inside it."
        alert.addButton(withTitle: "Move to Trash").hasDestructiveAction = true
        alert.addButton(withTitle: "Cancel")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        changeFolder("delete_folder", ["film_roll": roll.id])
    }

    /// Show the folders and photos as they now are, and say what did not work.
    private func changeFolder(_ tool: String, _ args: [String: Any]) {
        guard let engine else { return }
        Task {
            if let r = try? await engine.call(tool, args) {
                if r.isError {
                    message = r.text
                } else if let failed = (try? r.decodeJSON() as? [String: Any])?["failed"] as? [[String: Any]], !failed.isEmpty {
                    message = "\(failed.count) could not be moved to the Trash: \(failed[0]["error"] as? String ?? "")"
                }
            }
            await reload()
        }
    }
}

extension LibraryModel {
    // collections are tags under "Collections|", so they travel with a photo like any keyword
    static let collectionPrefix = "Collections|"
    static let quickCollection = "Collections|Quick Collection"

    func askCollection(for photos: [Photo]) async {
        guard !photos.isEmpty else { message = "Select the photos to add"; return }
        let alert = NSAlert()
        alert.messageText = "Add to collection"
        alert.informativeText = "A new name makes a new collection."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.placeholderString = "Name of the collection"
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        alert.addButton(withTitle: "Add")
        alert.addButton(withTitle: "Cancel")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        // "|" would make it a nested one
        let name = field.stringValue.replacingOccurrences(of: "|", with: "/").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        if !name.isEmpty { await collect(photos, Self.collectionPrefix + name) }
    }

    func collect(_ photos: [Photo], _ tag: String, remove: Bool = false) async {
        guard !photos.isEmpty, let engine else { message = "Select the photos first"; return }
        guard let r = try? await engine.call("tag_images", ["imgids": photos.map(\.id), "tags": [tag], "remove": remove]) else { return }
        if r.isError { message = r.text; return }
        await reload()
        message = "\(remove ? "Removed from" : "Added to") \(tag.dropFirst(Self.collectionPrefix.count))"
    }

    /// Take photos out of the library; their files stay unless the Trash is asked for.
    func removePhotos(_ photos: [Photo]) async {
        guard !photos.isEmpty else { message = "Select the photos to remove"; return }
        let alert = NSAlert()
        alert.messageText = photos.count == 1 ? "Remove this photo?" : "Remove these \(photos.count) photos?"
        alert.informativeText = "Removing from the library forgets the edits, rating and labels and leaves the files where they are. Moving to the Trash also puts the files in the Trash, where they can be got back from."
        alert.addButton(withTitle: "Remove from Library")
        alert.addButton(withTitle: "Move to Trash")
        alert.addButton(withTitle: "Cancel")
        alert.buttons[0].keyEquivalent = ""        // Return must not remove photos by habit; Escape still cancels
        let answer = alert.runModal()
        guard answer != .alertThirdButtonReturn, let engine else { return }
        let trash = answer == .alertSecondButtonReturn
        guard let r = try? await engine.call("remove_images", ["imgids": photos.map(\.id), "trash": trash]) else { return }
        if r.isError { message = r.text; return }
        let obj = (try? r.decodeJSON()) as? [String: Any]
        let removed = Set((obj?["removed"] as? [Int]) ?? [])
        let failed = (obj?["failed"] as? [[String: Any]]) ?? []
        if let o = opened, removed.contains(o.id) { opened = nil }
        selection.subtract(removed)
        await reload()
        if let why = failed.first?["error"] as? String {
            self.alert = "\(failed.count) could not be moved to the Trash and stayed in the library: \(why)\n\nThey can still be removed from the library, which leaves the files where they are."
        } else {
            message = "\(removed.count) photo\(removed.count == 1 ? "" : "s") \(trash ? "moved to the Trash" : "removed from the library")"
        }
    }

    /// The selected photos and their edits into a folder that imports anywhere, to move work to another computer.
    func copyWithEdits() async {
        let photos = contextPhotos
        guard !photos.isEmpty else { message = "Select the photos to copy"; return }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Copy Here"
        guard panel.runModal() == .OK, let folder = panel.url, let engine else { return }
        guard let r = try? await engine.call("copy_with_edits", ["imgids": photos.map(\.id), "destination": folder.path]) else { return }
        if r.isError { alert = r.text; return }
        let j = (try? r.decodeJSON()) as? [String: Any]
        let n = j?["photos"] as? Int ?? 0, missing = j?["missing"] as? Int ?? 0
        message = "Copied \(n) photo\(n == 1 ? "" : "s") with edits. Import that folder to bring them in."
            + (missing > 0 ? " \(missing) could not be found." : "")
    }

    /// Edits live in the project and no .xmp file is made beside the photos unless asked: this asks.
    func writeXmpForSelected() async {
        let photos = contextPhotos
        guard !photos.isEmpty else { message = "Select the photos to write XMP files for"; return }
        let alert = NSAlert()
        alert.messageText = "Write XMP files?"
        alert.informativeText = "This puts a small .xmp file beside each of the \(photos.count) selected photos, holding its edits, rating and labels, for other programs to read. The photos themselves are not changed, and your edits stay in the project either way."
        alert.addButton(withTitle: "Write XMP Files")
        alert.addButton(withTitle: "Cancel")
        guard alert.runModal() == .alertFirstButtonReturn, let engine else { return }
        if let r = try? await engine.call("write_sidecars", ["imgids": photos.map(\.id)]) {
            if r.isError { message = r.text; return }
            let n = (((try? r.decodeJSON()) as? [String: Any])?["written"] as? [Any])?.count ?? 0
            message = "\(n) XMP file\(n == 1 ? "" : "s") written"
        }
    }
}

/// A closure as the target of an AppKit control.
private final class Action: NSObject {
    let body: () -> Void
    init(_ body: @escaping () -> Void) { self.body = body }
    @objc func run() { body() }
}

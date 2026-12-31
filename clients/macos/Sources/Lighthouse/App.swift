import LighthouseCore
import SwiftUI

/// Run from `swift run` there is no app bundle, so macOS starts the process as a
/// background tool: no Dock icon, no menu bar, no focus, and the window is not
/// put on screen. Ask to be a regular app and come to the front.
final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationWillFinishLaunching(_ notification: Notification) {
        if LibraryModel.shared.options.showVersion {
            print("Lighthouse \(lighthouseVersion)")
            exit(0)
        }
        NSApp.setActivationPolicy(.regular)
        NSSetUncaughtExceptionHandler { e in
            ErrorLog.write("Uncaught exception: \(e.name.rawValue)", (e.reason ?? "") + "\n" + e.callStackSymbols.joined(separator: "\n"))
        }
    }

    // AppKit offers each bare command-line word (the value of `--cull 3`) as a file to open; ignoring them keeps the window
    func application(_ sender: NSApplication, openFile filename: String) -> Bool { true }
    func application(_ sender: NSApplication, openFiles filenames: [String]) { sender.reply(toOpenOrPrint: .success) }

    // the Linux client quits with its window, and closes the engine so it lets go of the library
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    // quitting with an edit still waiting for its delay: save it, then go
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let editor = LibraryModel.shared.activeEditor
        let saving = Array(LibraryModel.shared.pushing.values)    // a project still going back to its share
        if editor == nil && saving.isEmpty { return .terminateNow }
        Task { @MainActor in
            await editor?.commit()
            for task in saving { await task.value }
            NSApp.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }
    func applicationWillTerminate(_ notification: Notification) {
        let lib = LibraryModel.shared
        if let engine = lib.engine, let project = lib.project, project.remote != nil {
            engine.closeAndWait()                 // quitting: write the working copy back to the share before going
            ProjectSync.push(project)
        } else {
            lib.engine?.close()
        }
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate(ignoringOtherApps: true)
        let o0 = LibraryModel.shared.options
        if o0.windowWidth > 0 {      // for screenshots: a bigger window shows more of the app, even taller than the screen
            if let a = class_getInstanceMethod(NSWindow.self, #selector(NSWindow.constrainFrameRect(_:to:))),
               let b = class_getInstanceMethod(NSWindow.self, #selector(NSWindow.lh_unconstrained(_:to:))) {
                method_exchangeImplementations(a, b)
            }
            DispatchQueue.main.async {
                if let w = NSApp.windows.first(where: { $0.isVisible }) {
                    w.setFrame(NSRect(x: w.frame.minX, y: w.frame.maxY - CGFloat(o0.windowHeight),
                                      width: CGFloat(o0.windowWidth), height: CGFloat(o0.windowHeight)), display: true)
                }
            }
        }
        if let dir = o0.driveDir { Drive.start(dir) }
        if let path = LibraryModel.shared.options.screenshot {
            let o = LibraryModel.shared.options
            // when driving, the library model takes the picture as soon as it has finished
            if !o.isDriving { DispatchQueue.main.asyncAfter(deadline: .now() + o.screenshotDelay) { Self.saveScreenshot(path) } }
        }
    }

    /// Draw the window's own views into a PNG; this needs no Screen Recording permission.
    @MainActor static func saveScreenshot(_ path: String) {
        let base = SlideshowLauncher.current ?? NSApp.windows.first(where: { $0.isVisible })
        guard let window = base?.attachedSheet ?? base,       // a sheet (the map) is what the picture is of
              let view = window.contentView?.superview else {
            FileHandle.standardError.write(Data("screenshot: no window (\(NSApp.windows.map { "\(type(of: $0)) visible=\($0.isVisible) \($0.frame)" }))\n".utf8)); exit(1)
        }
        // Metal- and layer-backed SwiftUI content is blank in cacheDisplay; the window server's own
        // copy of this window needs no Screen Recording permission, so prefer it.
        var png: Data?
        if let cg = CGWindowListCreateImage(.null, .optionIncludingWindow, CGWindowID(window.windowNumber),
                                            [.boundsIgnoreFraming, .bestResolution]), cg.width > 1 {
            png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:])
        }
        if png == nil, let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) {
            view.cacheDisplay(in: view.bounds, to: rep)
            png = rep.representation(using: .png, properties: [:])
        }
        guard let png,
              (try? png.write(to: URL(fileURLWithPath: path))) != nil else {
            FileHandle.standardError.write(Data("screenshot: cannot write \(path)\n".utf8)); exit(1)
        }
        print("screenshot: \(path)")
        LibraryModel.shared.engine?.close()   // exit() skips applicationWillTerminate; the engine writes styles and settings on shutdown
        exit(0)
    }
}

extension NSWindow {
    /// Stands in for `constrainFrameRect(_:to:)` when a screenshot asks for a window bigger than the screen.
    @objc func lh_unconstrained(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect { frameRect }
}

@main
struct LighthouseApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var library = LibraryModel.shared

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(library)
                .frame(minWidth: 900, minHeight: 600)
                .navigationTitle(library.project?.name ?? "Lighthouse")
                .task {
                    await library.begin()
                    if ProcessInfo.processInfo.environment["LIGHTHOUSE_NO_UPDATE_CHECK"] == nil { await library.checkForUpdates(silent: true) }
                }
        }
        .defaultSize(width: 1280, height: 800)
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(after: .appInfo) {
                Button("Check for Updates…") { Task { await LibraryModel.shared.checkForUpdates(silent: false) } }
            }
            CommandGroup(replacing: .newItem) {
                Button("Close Project") { LibraryModel.shared.closeProject() }
                    .keyboardShortcut("w", modifiers: [.command, .shift])
                Divider()
                Button("Import Folder…") { NotificationCenter.default.post(name: .importFolder, object: nil) }
                    .keyboardShortcut("i", modifiers: [.command, .shift])
            }
            CommandGroup(replacing: .undoRedo) {
                // the menu takes the key before the grid sees it, so it has to serve both
                Button("Undo") {
                    // while typing, undo is the text's: not a rating or an edit behind it
                    if NSApp.keyWindow?.firstResponder is NSText { NSApp.sendAction(Selector(("undo:")), to: nil, from: nil) }
                    else if LibraryModel.shared.opened == nil { LibraryModel.shared.undoCull() }
                    else { NotificationCenter.default.post(name: .undoEdit, object: nil) }
                }
                    .keyboardShortcut("z", modifiers: .command)
                Button("Redo") {
                    if NSApp.keyWindow?.firstResponder is NSText { NSApp.sendAction(Selector(("redo:")), to: nil, from: nil) }
                    else { NotificationCenter.default.post(name: .redoEdit, object: nil) }
                }
                    .keyboardShortcut("z", modifiers: [.command, .shift])
            }
            CommandMenu("Photo") {
                let lib = LibraryModel.shared
                Menu("Rating") {
                    ForEach(0...5, id: \.self) { n in
                        Button(n == 0 ? "No Stars (0)" : "\(n) Star\(n == 1 ? "" : "s") (\(n))") {
                            lib.setRating(n, for: lib.contextPhotos)
                        }
                    }
                }
                Button("Flag as Pick (P)") { lib.toggleFlag(for: lib.contextPhotos) }
                Button("Reject (X)") { lib.toggleReject(for: lib.contextPhotos) }
                Menu("Color Label") {
                    ForEach(Array(labelColors.enumerated()), id: \.element) { i, c in
                        Button(c.capitalized + (i < 4 ? " (\(6 + i))" : "")) { lib.toggleLabel(c, for: lib.contextPhotos) }
                    }
                    Divider()
                    Button("None") { lib.clearLabels(for: lib.contextPhotos) }
                }
                Divider()
                Button("Compare Side by Side") { if lib.selectedPhotos.count > 1 { lib.survey = Array(lib.selectedPhotos.prefix(8)) } }
                Button("Title, Caption and Keywords…") { lib.askInfo() }
                    .keyboardShortcut("k", modifiers: .command)
                Button("Make Virtual Copy") { Task { await lib.makeVirtualCopy() } }
                Button("AI Denoise…") { Task { await lib.askDenoise() } }
                Button("Super Resolution…") { Task { await lib.askEnlarge() } }
                Button("Edit in Another App…") { Task { await lib.editInAnotherApp() } }
                    .keyboardShortcut("'", modifiers: .command)
                Button("Add to Collection…") { Task { await lib.askCollection(for: lib.contextPhotos) } }
                Button("Invert Selection") { lib.invertSelection() }.keyboardShortcut("i", modifiers: .command)
                Button("Undo Last Change") { lib.undoCull() }
                Toggle("Auto Advance After Marking", isOn: Binding(get: { lib.autoAdvance }, set: { lib.autoAdvance = $0 }))
                Divider()
                Menu("Edit Settings") {
                    Button("Copy Settings") { NotificationCenter.default.post(name: .copySettings, object: nil) }
                        .keyboardShortcut("c", modifiers: [.command, .shift])
                    Button("Paste Settings") { NotificationCenter.default.post(name: .pasteSettings, object: nil) }
                        .keyboardShortcut("v", modifiers: [.command, .shift])
                    Menu("Paste Only") {
                        ForEach(Develop.sections) { sec in
                            Button(sec.title) { Task { await lib.pasteSettings(to: lib.contextPhotos, only: sec) } }
                        }
                    }
                    Button("Apply Previous Settings") { Task { await lib.applyPrevious() } }
                        .keyboardShortcut("v", modifiers: [.command, .option])
                    Button("Sync Settings to Selection") { Task { await lib.syncSettings() } }
                    Button("Match Exposure Across the Selection") { Task { await lib.matchExposure() } }
                        .keyboardShortcut("s", modifiers: [.command, .shift])
                    Button(lib.syncGroup.isEmpty ? "Auto Sync Selected Photos" : "Turn Auto Sync Off") { lib.toggleAutoSync() }
                    Button("Apply Preset…") { NotificationCenter.default.post(name: .applyPreset, object: nil) }
                    Button("Apply a Lightroom Preset…") { Task { await lib.applyLightroomPreset(to: lib.contextPhotos) } }
                    Button("Reset Edits") { NotificationCenter.default.post(name: .resetEdits, object: nil) }
                }
                Menu("Rotate and Flip") {
                    Button("Rotate Left") { Task { await lib.transform("rotate_left", lib.contextPhotos) } }
                        .keyboardShortcut("[", modifiers: .command)
                    Button("Rotate Right") { Task { await lib.transform("rotate_right", lib.contextPhotos) } }
                        .keyboardShortcut("]", modifiers: .command)
                    Button("Flip Horizontally") { Task { await lib.transform("flip_horizontal", lib.contextPhotos) } }
                    Button("Flip Vertically") { Task { await lib.transform("flip_vertical", lib.contextPhotos) } }
                    Button("Correct for the Lens") { Task { await lib.transform("lens_on", lib.contextPhotos) } }
                        .help("Undo the lens's distortion, dark corners and color fringes, when the lens is a known one")
                    Button("Remove Lens Correction") { Task { await lib.transform("lens_off", lib.contextPhotos) } }
                }
                Menu("Stacks") {
                    Button("Stack the Selected Photos") { Task { await lib.stack("stack") } }
                    Button("Unstack") { Task { await lib.stack("unstack") } }
                    Button("Stack Bursts (Shots 2 Seconds Apart)") { Task { await lib.stack("bursts") } }
                }
                Button("Merge Settings…") { Task { await lib.mergeSettingsAction() } }
                Menu("Files") {
                    Button("Rename Files…") { lib.askRename() }
                    Button("Move to Another Folder…") { lib.askMove() }
                    Button("Keep on This Computer") { Task { await lib.offlineCopies(keep: true) } }
                    Button("Remove the Kept Copy") { Task { await lib.offlineCopies(keep: false) } }
                    Button("Change Capture Time…") { Task { await lib.askCaptureTime() } }
                    Button("Write XMP Files for Selected Photos…") { Task { await lib.writeXmpForSelected() } }
                    Button("Copy Originals with Edits…") { Task { await lib.copyWithEdits() } }
                    Button("Show in Finder") {
                        NSWorkspace.shared.activateFileViewerSelecting(lib.contextPhotos.map(\.url))
                    }
                    Button("Remove or Move to Trash…") {
                        if let text = NSApp.keyWindow?.firstResponder as? NSText { text.deleteToBeginningOfLine(nil) }
                        else { Task { await lib.removePhotos(lib.contextPhotos) } }
                    }
                        .keyboardShortcut(.delete, modifiers: .command)
                }
                Divider()
                Button("Export Again") { lib.exportAgain() }
                    .keyboardShortcut("e", modifiers: [.command, .option])
                Button("Print…") { lib.printSelected() }
                    .keyboardShortcut("p", modifiers: .command)
                Button("Print Layouts…") { lib.askLayout(web: false) }
                Button("Web Gallery…") { lib.askLayout(web: true) }
                Menu("View") {
                    Button("Slideshow") { lib.startSlideshow(shuffle: false) }
                    Button("Shuffled Slideshow") { lib.startSlideshow(shuffle: true) }
                    Button("Map…") { lib.showMap = true }
                    Button("Add Locations from a GPS Track…") { Task { await lib.addLocationsFromTrack(lib.contextPhotos) } }
                    Button("People…") { lib.showPeople = true }
                    Button("Videos…") { lib.showVideos = true }
                    Button("Second Screen") { SecondScreen.open() }
                    Button("Lights Out (L)") { lib.lightsOut() }
                }
                Divider()
                Menu("Library") {
                    Button("Photos Not Found…") { Task { await lib.showRelink() } }
                    Button("Check Library for Missing Photos…") { Task { await LibraryModel.shared.checkLibrary() } }
                    Button("Restore Library from a Backup…") { Task { await LibraryModel.shared.restoreLibrary() } }
                }
                Button("iPad and Tablet Companion…") { lib.showCompanion = true }
                Button("Keyboard Shortcuts…") { lib.showShortcuts = true }.keyboardShortcut("/", modifiers: .command)
            }
            CommandMenu("Develop") {
                DevelopMenu()
            }
            CommandGroup(replacing: .textEditing) {}
            // the system's group has a Select All of its own, which would win and find nothing to select in the grid
            CommandGroup(replacing: .pasteboard) {
                Button("Cut") { NSApp.sendAction(#selector(NSText.cut(_:)), to: nil, from: nil) }
                    .keyboardShortcut("x", modifiers: .command)
                Button("Copy") { NSApp.sendAction(#selector(NSText.copy(_:)), to: nil, from: nil) }
                    .keyboardShortcut("c", modifiers: .command)
                Button("Paste") { NSApp.sendAction(#selector(NSText.paste(_:)), to: nil, from: nil) }
                    .keyboardShortcut("v", modifiers: .command)
                Button("Select All") {
                    if let text = NSApp.keyWindow?.firstResponder as? NSText { text.selectAll(nil) }
                    else { NotificationCenter.default.post(name: .selectAll, object: nil) }
                }
                .keyboardShortcut("a", modifiers: .command)
            }
            CommandGroup(after: .importExport) {
                ImportWays()
                Divider()
                Button("Export…") { NotificationCenter.default.post(name: .exportSelection, object: nil) }
                    .keyboardShortcut("e", modifiers: [.command, .shift])
            }
        }
    }
}

/// The ways to import besides picking a folder: in the File menu, and under the arrow of the toolbar's Import.
struct ImportWays: View {
    var body: some View {
        Button("Import with Copy, Rename and Preset…") { NotificationCenter.default.post(name: .ingestPhotos, object: nil) }
        Button(LibraryModel.shared.watched == nil ? "Watch a Folder for New Photos…" : "Stop Watching the Folder") {
            LibraryModel.shared.toggleWatch()
        }
        Divider()
        Button("Import Lightroom Edits from Catalog…") { Task { await LibraryModel.shared.importLightroom(catalog: true) } }
        Button("Import Lightroom Edits from Sidecars…") { Task { await LibraryModel.shared.importLightroom(catalog: false) } }
    }
}

/// What the editor's panel and toolbar do, by name. In the library the selected photo opens for it.
private struct DevelopMenu: View {
    private let library = LibraryModel.shared

    private func item(_ title: String, _ what: String) -> some View {
        Button(title) {
            if library.opened != nil { NotificationCenter.default.post(name: .develop, object: what) }
            else if let p = library.selectedPhotos.first { library.developNext = what; library.opened = p }
        }
    }

    var body: some View {
        item("Crop (C)", "crop")
        ForEach(EditorTool.allCases) { t in item(t.title, t.rawValue) }
        Divider()
        item("Auto", "auto").keyboardShortcut("u", modifiers: .command)
        item("Black and White", "bw")
        item("White Balance Eyedropper (W)", "white")
        Divider()
        item("Before (\\)", "before")
        item("Compare Before and After (Y)", "compare")
        item("Show Clipping (J)", "clipping")
        item("Zoom to 100% or Fit (Z)", "zoom")
        Divider()
        item("Show or Hide the Edit Panel", "panel").keyboardShortcut("i", modifiers: [.command, .option])
    }
}

extension Notification.Name {
    static let importFolder = Notification.Name("LighthouseImportFolder")
    static let exportSelection = Notification.Name("LighthouseExportSelection")
    static let ingestPhotos = Notification.Name("LighthouseIngest")
    static let selectAll = Notification.Name("LighthouseSelectAll")
    static let applyPreset = Notification.Name("LighthouseApplyPreset")
}

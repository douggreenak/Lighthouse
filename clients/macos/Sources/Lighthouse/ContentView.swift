import AppKit
import LighthouseCore
import SwiftUI
import UniformTypeIdentifiers

enum SidebarItem: Hashable {
    case all, edited, flagged, rejected, roll(FilmRoll), label(String), stars(Int), tag(String)
}

struct ExportRequest: Identifiable {
    let id = UUID()
    let photos: [Photo]
}

struct PresetRequest: Identifiable {
    let id = UUID()
    let photos: [Photo]
}

struct ContentView: View {
    @Environment(LibraryModel.self) private var library
    @State private var sidebarSelection: SidebarItem? = .all
    @State private var importing = false
    @State private var dropping = false
    /// what the open sheet exports; carried in the item so the sheet cannot show a stale list
    @State private var exportRequest: ExportRequest?
    @State private var ingesting = false
    @State private var ingestSource: String?
    @State private var presetRequest: PresetRequest?
    @State private var gridWidth: CGFloat = 900
    @State private var sidebarShown = NavigationSplitViewVisibility.all
    @State private var foldedForEditor = false
    @FocusState private var gridFocused: Bool

    var body: some View {
        @Bindable var library = library
        Group {
            if library.showWelcome {
                WelcomeView()
            } else if let err = library.startupError {
                ContentUnavailableView {
                    Label("Lighthouse could not start its engine", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(err)
                } actions: {
                    Button("Quit") { NSApp.terminate(nil) }
                }
            } else {
                NavigationSplitView(columnVisibility: $sidebarShown) {
                    sidebar
                } detail: {
                    // the open photo with its filmstrip (inside the editor), or the library grid
                    VStack(spacing: 0) {
                        if let photo = library.opened, let engine = library.engine {
                            EditorView(photo: photo, engine: engine,
                                       onExport: { exportRequest = ExportRequest(photos: [photo]) },
                                       onClose: { library.opened = nil },
                                       onNeighbor: { openNeighbor(of: photo, $0) },
                                       onOpen: { library.opened = $0 })
                        } else {
                            grid
                        }
                        exportBar
                        DenoiseBar()
                    }
                    // over this column only: around the whole window it covered the top of the sidebar
                    .safeAreaInset(edge: .top, spacing: 0) { if !library.folderBanner.isEmpty { folderBanner } }
                }
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.folder]) { result in
            if case .success(let url) = result {
                Task {
                    _ = url.startAccessingSecurityScopedResource()
                    await library.importFolder(url)
                    url.stopAccessingSecurityScopedResource()
                }
            }
        }
        .dropDestination(for: URL.self, action: { urls, _ in
            Task { await library.importItems(urls) }
            return !urls.isEmpty
        }, isTargeted: { dropping = $0 })
        .overlay { if dropping { dropHint } }
        .onChange(of: library.opened == nil, initial: true) { _, inLibrary in
            // in a smaller window the folders step aside while editing: the photo needs the room
            if !inLibrary, sidebarShown != .detailOnly, (NSApp.mainWindow ?? NSApp.windows.first)?.frame.width ?? 2000 < 1500 {
                foldedForEditor = true
                sidebarShown = .detailOnly
            } else if inLibrary, foldedForEditor {
                foldedForEditor = false
                sidebarShown = .all
            }
        }
        .modifier(LibrarySheets(ingesting: $ingesting, ingestSource: $ingestSource, exportRequest: $exportRequest))
        .sheet(item: $presetRequest) { req in
            VStack(spacing: 0) {
                PresetsView(onApply: { await library.apply($0, to: req.photos) }, onSave: nil)
                Divider()
                HStack { Spacer(); Button("Done") { presetRequest = nil }.keyboardShortcut(.defaultAction) }.padding(10)
            }
            .padding(.top, 8)
            .frame(width: 440)
        }
        .alert("Something went wrong", isPresented: Binding(get: { library.alert != nil },
                                                           set: { if !$0 { library.alert = nil } })) {
            Button("OK") { library.alert = nil }
        } message: { Text(library.alert ?? "") }
        .onReceive(NotificationCenter.default.publisher(for: .importFolder)) { _ in importing = true }
        .onReceive(NotificationCenter.default.publisher(for: .exportSelection)) { _ in
            let t = library.opened.map { [$0] } ?? library.exportTargets
            if !t.isEmpty { exportRequest = ExportRequest(photos: t) }
        }
        .onReceive(NotificationCenter.default.publisher(for: .selectAll)) { _ in
            guard library.opened == nil else { return }
            library.selection = Set(library.photos.map(\.id))
        }
        .onReceive(NotificationCenter.default.publisher(for: .applyPreset)) { _ in
            let t = library.opened == nil ? library.contextPhotos : []   // in the viewer, the toolbar's Presets button
            if !t.isEmpty { presetRequest = PresetRequest(photos: t) }
        }
        .onReceive(NotificationCenter.default.publisher(for: .copySettings)) { _ in
            if library.opened == nil, let p = library.contextPhotos.first { Task { await library.copySettings(from: p) } }
        }
        .onReceive(NotificationCenter.default.publisher(for: .pasteSettings)) { _ in
            if library.opened == nil { Task { await library.pasteSettings(to: library.contextPhotos) } }
        }
        .onReceive(NotificationCenter.default.publisher(for: .resetEdits)) { _ in
            if library.opened == nil, !library.contextPhotos.isEmpty { Task { await library.resetEdits(of: library.contextPhotos) } }
        }
        .overlay(alignment: .bottom) { toast }
    }

    private var dropHint: some View {
        RoundedRectangle(cornerRadius: 18).strokeBorder(Color.accentColor, style: StrokeStyle(lineWidth: 3, dash: [10]))
            .background(.ultraThinMaterial.opacity(0.4))
            .overlay { Label("Drop photos or folders to import", systemImage: "square.and.arrow.down")
                .font(.title3.weight(.medium)).padding(18).lighthouseGlass(cornerRadius: 18) }
            .padding(10).allowsHitTesting(false)
    }

    private func openNeighbor(of photo: Photo, _ delta: Int) {
        let shown = library.filmstrip
        guard let i = shown.firstIndex(of: photo), shown.indices.contains(i + delta) else { return }
        library.opened = shown[i + delta]
    }

    private func targets(for photo: Photo) -> [Photo] {
        library.selection.contains(photo.id) ? library.selectedPhotos : [photo]
    }

    /// Said over the photos while a folder of them cannot be reached or found.
    private var folderBanner: some View {
        HStack(spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.yellow)
            Text(library.folderBanner).lineLimit(2).help(library.folderBanner)
            Spacer()
            Button("Locate…") { Task { await library.showRelink() } }
        }
        .padding(.horizontal, 14).padding(.vertical, 8)
        .background(.bar)
    }

    // MARK: - sidebar

    private var sidebar: some View {
        List(selection: $sidebarSelection) {
            Section("Library") {
                Label("All Photos", systemImage: "photo.on.rectangle").badge(library.allPhotos.count).tag(SidebarItem.all)
                Label("Edited", systemImage: "slider.horizontal.3").badge(library.editedCount).tag(SidebarItem.edited)
                Label("Flagged", systemImage: "flag.fill").badge(library.flaggedCount).tag(SidebarItem.flagged)
                Label("Rejected", systemImage: "flag.slash").badge(library.rejectedCount).tag(SidebarItem.rejected)
            }
            if !library.rolls.isEmpty { Section("Folders") {
                ForEach(library.rolls) { roll in
                    Label(roll.name, systemImage: library.missingRolls.contains(roll.id) ? "exclamationmark.triangle" : "folder")
                        .padding(.leading, CGFloat(14 * roll.depth))     // inside the folder above it
                        .badge(roll.images).tag(SidebarItem.roll(roll)).help(roll.folder)
                        .contextMenu {
                            Button("Rename…") { library.renameRoll(roll) }
                            if !roll.inProject && !library.missingRolls.contains(roll.id) {
                                Button("Delete from Disk…") { library.deleteRoll(roll) }
                            }
                            if library.missingRolls.contains(roll.id) {
                                Button("Locate the Folder…") {
                                    Task { await library.showRelink([RollInfo(id: roll.id, name: roll.name, folder: roll.folder, images: roll.images, inProject: false)]) }
                                }
                            }
                        }
                }
            } }
            if !library.tags.isEmpty {
                Section("Collections and keywords") {
                    ForEach(library.tags) { t in
                        Label(t.title, systemImage: "tag").badge(t.count).tag(SidebarItem.tag(t.name))
                            .contextMenu {
                                Button("Rename…") { library.renameTag(t.name) }
                                Button("Delete…") { library.deleteTag(t.name) }
                            }
                    }
                }
            }
            // labels and stars are listed once a photo has them: rows of zeros are only in the way
            let labels = labelColors.filter { library.count(label: $0) > 0 || sidebarSelection == .label($0) }
            if !labels.isEmpty { Section("Color labels") {
                ForEach(labels, id: \.self) { c in
                    Label { Text(c.capitalized) } icon: { Image(systemName: "circle.fill").foregroundStyle(labelColor(c)) }
                        .badge(library.count(label: c)).tag(SidebarItem.label(c))
                }
            } }
            let stars = [5, 4, 3, 2, 1].filter { library.starsListed($0) || sidebarSelection == .stars($0) }
            if !stars.isEmpty { Section("Ratings") {
                ForEach(stars, id: \.self) { n in
                    Label(String(repeating: "★", count: n) + (n < 5 ? " & up" : ""), systemImage: "star")
                        .badge(library.count(rated: n)).tag(SidebarItem.stars(n))
                }
            } }
        }
        .navigationSplitViewColumnWidth(min: 190, ideal: 230)
        .onChange(of: sidebarSelection) { _, item in selectSidebar(item) }
        .onChange(of: library.tabletShowsAll) { _, _ in sidebarSelection = .all }
    }

    private func selectSidebar(_ item: SidebarItem?) {
        var f = LibraryFilter()
        f.text = library.filter.text
        var roll: FilmRoll?
        var tag: String?
        switch item {
        case .roll(let r): roll = r
        case .tag(let t): tag = t
        case .label(let c): f.colors = [c]
        case .stars(let n): f.minRating = n
        case .rejected: f.rejects = .only
        case .edited: f.edited = true
        case .flagged: tag = LibraryModel.flagTag
        default: break
        }
        library.filter = f
        library.selection = []
        if library.selectedRoll != roll || library.selectedTag != tag {
            library.selectedRoll = roll; library.selectedTag = tag; Task { await library.reload() }
        }
    }

    // MARK: - grid

    /// Most photos are 3:2 and fill a cell of that shape, whatever width the columns come out at.
    private var cellHeight: Double {
        let width = (gridWidth - 32 - 12 * Double(columns - 1)) / Double(columns)
        return min(max(width, library.gridSize), library.gridSize * 1.5) * 2 / 3
    }
    private var columns: Int { max(1, Int((gridWidth - 32 + 12) / (library.gridSize + 12))) }

    private var grid: some View {
        @Bindable var library = library
        let shown = library.photos
        let n = shown.count
        return GeometryReader { geo in
            ScrollViewReader { proxy in
                ScrollView {
                    if shown.isEmpty && library.loadingLibrary {
                        ProgressView("Loading your photos…")
                            .frame(width: geo.size.width, height: geo.size.height)
                    } else if shown.isEmpty {
                        ContentUnavailableView {
                            Label(library.allPhotos.isEmpty ? "No photos yet" : "No photos match", systemImage: "photo")
                        } description: {
                            Text(library.allPhotos.isEmpty ? "Import a folder of photos, or drop them here." : "Change or clear the filter.")
                        } actions: {
                            if library.allPhotos.isEmpty {
                                Button("Import Photos…") { importing = true }.buttonStyle(.borderedProminent).controlSize(.large)
                            }
                        }
                            .frame(width: geo.size.width, height: geo.size.height)
                    } else {
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: library.gridSize, maximum: library.gridSize * 1.5),
                                                     spacing: 12)], spacing: 12) {
                            ForEach(shown) { photo in
                                PhotoCell(photo: photo, selected: library.selection.contains(photo.id),
                                          height: cellHeight)
                                    .id(photo.id)
                                    .onMiddleClick { library.toggleFlag(for: [photo]) }
                                    .onTapGesture(count: 2) { library.opened = photo }
                                    .onTapGesture {
                                        let f = NSEvent.modifierFlags
                                        library.click(photo, shift: f.contains(.shift), command: f.contains(.command))
                                        gridFocused = true
                                    }
                                    .contextMenu { photoMenu(photo) }
                            }
                        }
                        .padding(16)
                    }
                }
                .onChange(of: library.anchor) { _, id in if let id { withAnimation { proxy.scrollTo(id) } } }
            }
            .onAppear { gridWidth = geo.size.width; gridFocused = true }
            .onChange(of: geo.size.width) { _, w in gridWidth = w }
        }
        .focusable()
        .focusEffectDisabled()
        .focused($gridFocused)
        .onKeyPress(phases: .down) { press in handleGridKey(press) }
        .safeAreaInset(edge: .top, spacing: 0) { FilterBar() }
        .searchable(text: $library.filter.text, placement: .toolbar, prompt: "Search file names")
        .navigationTitle(title)
        .navigationSubtitle(library.importing ? (library.importFraction > 0 ? "Importing… \(Int((library.importFraction * 100).rounded()))%" : "Importing…") : subtitle(n))
        .toolbar {
            ToolbarItem(placement: .navigation) {
                Button { library.closeProject() } label: { Label("Projects", systemImage: "square.grid.2x2") }
                    .help("Back to your projects")
            }
            ToolbarItemGroup {
                if library.isBusy { ProgressView().controlSize(.small).help(library.importing ? "Importing photos" : "Working…") }
                QRButton()
                Menu { ImportWays() } label: { Text("Import…") } primaryAction: { importing = true }
                    .help("Add photos from a folder (⇧⌘I). The arrow has more ways to import")
                Button { exportRequest = ExportRequest(photos: library.exportTargets) } label: {
                    Text("Export…")
                }
                .help("Export the selected photos, or all shown (⇧⌘E)")
                .disabled(library.photos.isEmpty)
                Menu {
                    Button("Merge Selected to HDR") { Task { await library.mergeSelected(mode: "hdr") } }
                    Button("Stitch Selected into a Panorama") { Task { await library.mergeSelected(mode: "panorama") } }
                } label: { Text("Merge") }
                    .help("Combine the selected photos into an HDR picture or a panorama")
                    .disabled(library.selection.count < 2)
            }
        }
    }

    private var title: String {
        switch sidebarSelection {
        case .roll(let r): return r.name
        case .flagged: return "Flagged"
        case .edited: return "Edited"
        case .rejected: return "Rejected"
        case .tag(let t): return t.replacingOccurrences(of: "|", with: " › ")
        case .label(let c): return c.capitalized + " label"
        case .stars(let n): return String(repeating: "★", count: n) + (n < 5 ? " & up" : "")
        default: return "All Photos"
        }
    }

    private func subtitle(_ n: Int) -> String {
        let total = library.allPhotos.count
        let sel = library.selection.count
        var s = "\(n) photo\(n == 1 ? "" : "s")"
        if n != total { s += " of \(total)" }
        if sel > 0 { s += ", \(sel) selected" }
        return s
    }

    private func handleGridKey(_ press: KeyPress) -> KeyPress.Result {
        let extend = press.modifiers.contains(.shift)
        switch press.key {
        case .leftArrow: library.moveSelection(-1, extend: extend); return .handled
        case .rightArrow: library.moveSelection(1, extend: extend); return .handled
        case .upArrow: library.moveSelection(-columns, extend: extend); return .handled
        case .downArrow: library.moveSelection(columns, extend: extend); return .handled
        case .return:
            if let p = library.selectedPhotos.first { library.opened = p; return .handled }
            return .ignored
        case .escape: library.selection = []; return .handled
        case .delete, .deleteForward:
            guard !library.selectedPhotos.isEmpty else { return .ignored }
            Task { await library.removePhotos(library.selectedPhotos) }
            return .handled
        default: break
        }
        if press.modifiers == .command, press.characters == "z" { library.undoCull(); return .handled }
        if press.modifiers == .command, press.characters == "i" { library.invertSelection(); return .handled }
        guard press.modifiers.subtracting([.capsLock, .numericPad]).isEmpty else { return .ignored }
        if press.characters.lowercased() == "l", !library.selectedPhotos.isEmpty { library.lightsOut(); return .handled }
        if press.characters == "b", !library.selectedPhotos.isEmpty {
            Task { await library.collect(library.selectedPhotos, LibraryModel.quickCollection) }
            return .handled
        }
        if press.characters == "e", let p = library.selectedPhotos.first { library.opened = p; return .handled }
        if press.characters == "n", library.selectedPhotos.count > 1 { library.survey = Array(library.selectedPhotos.prefix(8)); return .handled }
        let marked = library.selectedPhotos
        guard library.handleRatingKey(press.characters, for: marked) else { return .ignored }
        library.advance(after: marked)
        return .handled
    }

    @ViewBuilder private func photoMenu(_ photo: Photo) -> some View {
        let t = targets(for: photo)
        Button("Open") { library.opened = photo }
        Divider()
        Menu("Rating") {
            ForEach(0...5, id: \.self) { n in
                Button(n == 0 ? "No stars" : String(repeating: "★", count: n)) { library.setRating(n, for: t) }
            }
        }
        Menu("Color label") {
            ForEach(labelColors, id: \.self) { c in Button(c.capitalized) { library.toggleLabel(c, for: t) } }
            Divider()
            Button("None") { library.clearLabels(for: t) }
        }
        Button(t.allSatisfy(\.flagged) ? "Remove flag" : "Flag as pick") { library.toggleFlag(for: t) }
        Button(t.allSatisfy(\.rejected) ? "Remove reject" : "Reject") { library.toggleReject(for: t) }
        Divider()
        Button("Copy Settings") { Task { await library.copySettings(from: photo) } }
        Button("Paste Settings") { Task { await library.pasteSettings(to: t) } }.disabled(library.clipboard == nil)
        Button("Apply Preset…") { presetRequest = PresetRequest(photos: t) }
        Button("Reset Edits") { Task { await library.resetEdits(of: t) } }
        Divider()
        organizeMenu(photo, t)
        Divider()
        Button("Export…") { exportRequest = ExportRequest(photos: t) }
        Button("Edit in Another App…") { pick(photo); Task { await library.editInAnotherApp() } }
        Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting(t.map(\.url)) }
        Menu("Files") {
            Button("Rename Files…") { pick(photo); library.askRename() }
            Button("Change Capture Time…") { pick(photo); Task { await library.askCaptureTime() } }
        }
        Divider()
        Button("Remove or Move to Trash…", role: .destructive) { Task { await library.removePhotos(t) } }
    }

    /// A command that goes by the selection: a photo outside it becomes the selection.
    private func pick(_ photo: Photo) {
        if !library.selection.contains(photo.id) { library.selection = [photo.id] }
    }

    @ViewBuilder private func organizeMenu(_ photo: Photo, _ t: [Photo]) -> some View {
        Menu("Rotate and Flip") {
            ForEach(LibraryModel.transforms, id: \.op) { tr in
                Button(tr.title) { Task { await library.transform(tr.op, t) } }
            }
        }
        Menu("Stacks") {
            ForEach([("stack", "Stack the Selected Photos"), ("unstack", "Unstack"), ("bursts", "Stack Bursts (Shots 2 Seconds Apart)")], id: \.0) { how, title in
                Button(title) { pick(photo); Task { await library.stack(how) } }
            }
        }
        Menu("Collections") {
            Button("Add to Collection…") { Task { await library.askCollection(for: t) } }
            Button("Add to Quick Collection") { Task { await library.collect(t, LibraryModel.quickCollection) } }
            if let tag = library.selectedTag, tag.hasPrefix(LibraryModel.collectionPrefix) {
                Button("Remove from This Collection") { Task { await library.collect(t, tag, remove: true) } }
            }
        }
        Button("Make Virtual Copy") { pick(photo); Task { await library.makeVirtualCopy() } }
        Button("AI Denoise…") { pick(photo); Task { await library.askDenoise() } }
        Button("Super Resolution…") { pick(photo); Task { await library.askEnlarge() } }
        Button("Title, Caption and Keywords…") { pick(photo); library.askInfo() }
    }

    /// How far an export is, with a button to stop it, below the photos and the editor alike.
    @ViewBuilder private var exportBar: some View {
        if !library.exports.isEmpty {
            let now = ExportRun.progress(library.exports)
            let stopping = library.exports.contains { $0.cancelled }
            HStack(spacing: 12) {
                Text(stopping ? "Stopping…" : now.text).monospacedDigit()
                ProgressView(value: now.fraction)
                Button("Stop") { library.stopExports() }
                    .disabled(stopping)
                    .help("Stop the export. The photos already exported stay.")
            }
            .padding(.horizontal, 12).padding(.vertical, 6)
            .background(.bar)
        }
    }

    @ViewBuilder private var toast: some View {
        if let card = library.card {
            HStack(spacing: 12) {
                Text(card.message)
                Button("Import…") { ingestSource = card.folder; ingesting = true; library.card = nil }.buttonStyle(.borderless)
                Button("Not now") { library.card = nil }.buttonStyle(.borderless).foregroundStyle(.secondary)
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            .lighthouseToast()
            .padding(.bottom, 20)
            .transition(.move(edge: .bottom).combined(with: .opacity))
        } else if let m = library.message {
            HStack(spacing: 12) {
                Text(m)
                if m.hasPrefix("Export"), let folder = library.lastExportFolder {
                    Button("Show") { NSWorkspace.shared.activateFileViewerSelecting([folder]) }.buttonStyle(.borderless)
                }
                if let done = library.lastDenoised, done.message == m {
                    Button("Open") { library.openDenoised(); library.message = nil }.buttonStyle(.borderless)
                }
                if let change = library.undoable, change.message == m {
                    Button("Undo") { Task { await library.putBack(change.kept) } }.buttonStyle(.borderless)
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            .lighthouseToast()
            .padding(.bottom, 20)
            .task(id: m) {
                try? await Task.sleep(for: .seconds(library.undoable?.message == m ? 10 : 5))
                if !Task.isCancelled, library.message == m { library.message = nil }
            }
            .transition(.move(edge: .bottom).combined(with: .opacity))
        }
    }
}

/// Filter, sort and grid size, under the toolbar.
struct FilterBar: View {
    @Environment(LibraryModel.self) private var library

    /// One thing to narrow the library by: a submenu of its values with how many photos each has.
    private func facet(_ title: String, _ chosen: Binding<String?>, _ found: [(value: String, count: Int)]) -> some View {
        Picker(title, selection: chosen) {
            Text("Any").tag(String?.none)
            ForEach(found, id: \.value) { c in Text("\(c.value) (\(c.count))").tag(String?.some(c.value)) }
        }.pickerStyle(.menu)
    }

    var body: some View {
        @Bindable var library = library
        HStack(spacing: 14) {
            HStack(spacing: 2) {
                ForEach(1...5, id: \.self) { n in
                    Button { library.filter.minRating = library.filter.minRating == n ? 0 : n } label: {
                        Image(systemName: n <= library.filter.minRating ? "star.fill" : "star")
                            .foregroundStyle(n <= library.filter.minRating ? Color.yellow : Color.secondary)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("\(n) star\(n == 1 ? "" : "s") or more")
                }
            }
            .help("Show photos with at least this many stars")
            HStack(spacing: 6) {
                ForEach(labelColors, id: \.self) { c in
                    let on = library.filter.colors.contains(c)
                    Button {
                        if on { library.filter.colors.remove(c) } else { library.filter.colors.insert(c) }
                    } label: {
                        Circle().fill(labelColor(c)).frame(width: 11, height: 11)
                            .overlay(Circle().strokeBorder(.primary, lineWidth: on ? 2 : 0))
                            .opacity(on || library.filter.colors.isEmpty ? 1 : 0.4)
                    }
                    .buttonStyle(.plain).help("\(c.capitalized) label")
                }
            }
            Picker("Rejects", selection: $library.filter.rejects) {
                ForEach(RejectFilter.allCases) { Text($0.rawValue).tag($0) }
            }
            .labelsHidden().fixedSize().controlSize(.small)
            Menu("Saved filters") {
                ForEach(library.savedFilters.compactMap { $0["name"] as? String }, id: \.self) { name in
                    Button(name) {
                        if let f = library.savedFilters.first(where: { $0["name"] as? String == name })?["filter"] as? [String: Any] {
                            library.filter = LibraryFilter(saved: f)
                        }
                    }
                }
                Divider()
                Button("Save This Filter…") { library.saveFilter() }
                Menu("Forget") {
                    ForEach(library.savedFilters.compactMap { $0["name"] as? String }, id: \.self) { name in
                        Button(name) { library.savedFilters.removeAll { $0["name"] as? String == name } }
                    }
                }.disabled(library.savedFilters.isEmpty)
            }.fixedSize().controlSize(.small)
            Menu("Camera and date") {
                facet("Camera", $library.filter.camera, library.choices { $0.camera })
                facet("Lens", $library.filter.lens, library.choices { $0.lens })
                facet("Month taken", $library.filter.month, library.choices({ $0.month }, newestFirst: true))
            }.fixedSize().controlSize(.small)
            Toggle("Cull", isOn: $library.filter.undecided).toggleStyle(.button).controlSize(.small)
                .help("Show only photos with no rating or reject yet; a photo leaves the list once you decide, and the editor moves on to the next one")
            if library.filter.isActive {
                Button("Clear") { library.filter = LibraryFilter() }.buttonStyle(.borderless).font(.caption)
            }
            Spacer()
            Menu {
                Picker("Sort by", selection: $library.sort) {
                    ForEach(SortKey.allCases) { Text($0.rawValue).tag($0) }
                }
                Divider()
                Toggle("Ascending", isOn: $library.ascending)
            } label: { Label("Sort", systemImage: "arrow.up.arrow.down") }
                .menuStyle(.borderlessButton).fixedSize().controlSize(.small)
            HStack(spacing: 4) {
                Image(systemName: "square.grid.3x3").font(.caption).foregroundStyle(.secondary)
                Slider(value: $library.gridSize, in: 110...360).frame(width: 110).controlSize(.small)
                    .accessibilityLabel("Thumbnail size")
            }
            .help("Thumbnail size")
        }
        .padding(.horizontal, 16).padding(.vertical, 7)
        .background(.bar)
    }
}

struct PhotoCell: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo
    let selected: Bool
    let height: Double
    @Environment(\.accessibilityDifferentiateWithoutColor) private var withoutColor

    /// What VoiceOver says for the thumbnail: "name, 3 stars, red label, flagged".
    private var spoken: String {
        let stars = photo.rejected ? "rejected" : photo.rating == 0 ? "no stars" : "\(photo.rating) star\(photo.rating == 1 ? "" : "s")"
        return ([photo.name, stars] + photo.labels.map { "\($0) label" } + (photo.flagged ? ["flagged"] : [])).joined(separator: ", ")
    }

    var body: some View {
        // the picture is centered in its cell (the bar of empty space is split above and below, not all above it); the
        // stars and labels sit over the bottom edge
        ZStack {
            Rectangle().fill(.quaternary)
            if let img = photo.thumbnail {
                Image(nsImage: img).resizable().aspectRatio(contentMode: .fit)
                    .accessibilityLabel(spoken)
            } else if !photo.thumbnailFailed {
                ProgressView().controlSize(.small).frame(maxHeight: .infinity).accessibilityLabel("Loading \(photo.name)")
            }
        }
        .overlay(alignment: .bottom) {
            HStack(spacing: 6) {
                if photo.rejected {
                    Text("rejected").font(.caption2)
                } else {
                    HStack(spacing: 1) {
                        ForEach(1...5, id: \.self) { n in
                            Button { library.setRating(n == photo.rating ? 0 : n, for: [photo]) } label: {
                                Image(systemName: n <= photo.rating ? "star.fill" : "star").font(.system(size: 9))
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel("Rate \(n) star\(n == 1 ? "" : "s")")
                        }
                    }
                }
                Spacer()
                if photo.version > 0 { Text("\u{29c9}\(photo.version)").font(.caption2).accessibilityLabel("virtual copy \(photo.version)") }
                if photo.flagged { Image(systemName: "flag.fill").font(.system(size: 10)).accessibilityLabel("flagged") }
                // with "Differentiate without color" on, each label dot also carries its initial
                ForEach(photo.labels, id: \.self) { c in
                    ZStack {
                        Circle().fill(labelColor(c)).frame(width: withoutColor ? 14 : 9, height: withoutColor ? 14 : 9)
                        if withoutColor { Text(String(c.prefix(1)).uppercased()).font(.system(size: 9, weight: .bold)).foregroundStyle(.black) }
                    }
                    .accessibilityElement(children: .ignore).accessibilityLabel("\(c) label")
                }
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 8).padding(.vertical, 4)
            .background(.black.opacity(0.55))
        }
        .overlay(alignment: .topTrailing) {
            let n = library.stackBadge(photo)
            if n > 0 {
                // its own background: the system's button is nearly clear, and dark on a dark photo
                Button { library.toggleStack(photo) } label: {
                    Label("\(n)", systemImage: "square.on.square").labelStyle(.titleAndIcon)
                        .font(.caption.weight(.semibold)).foregroundStyle(.white)
                        .padding(.horizontal, 7).padding(.vertical, 3).background(.black.opacity(0.6), in: .capsule).contentShape(.capsule)
                }
                    .buttonStyle(.plain).padding(6).help("Open or close this stack")
                    .accessibilityLabel("Stack of \(n) photos")
            }
        }
        .frame(height: height)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.accentColor, lineWidth: selected ? 3 : 0))
        .opacity(photo.rejected ? 0.5 : 1)
        .onAppear { library.loader.appeared(photo) }
        .onDisappear { library.loader.disappeared(photo) }
    }
}


/// The sheets that open over the library; kept apart from `ContentView.body`, which has too many modifiers for the compiler to check at once.
struct LibrarySheets: ViewModifier {
    @Environment(LibraryModel.self) private var libraryEnv
    @Binding var ingesting: Bool
    @Binding var ingestSource: String?
    @Binding var exportRequest: ExportRequest?

    func body(content: Content) -> some View {
        @Bindable var library = libraryEnv
        content
        .sheet(isPresented: Binding(get: { library.survey != nil }, set: { if !$0 { library.survey = nil } })) {
            SurveyView(photos: library.survey ?? [], onClose: { library.survey = nil }).environment(library)
        }
        .sheet(isPresented: $library.showMap) { MapSheet(onClose: { library.showMap = false }).environment(library) }
        .sheet(isPresented: $library.showPeople) { PeopleSheet().environment(library) }
        .sheet(isPresented: $library.showVideos) { VideosSheet().environment(library) }
        .sheet(item: $library.layoutRequest) { LayoutSheet(request: $0).environment(library) }
        .sheet(isPresented: Binding(get: { library.relinkRolls != nil }, set: { if !$0 { library.relinkRolls = nil; Task { await library.checkMissingRolls() } } })) {
            RelinkSheet(rolls: library.relinkRolls ?? [], onClose: { library.relinkRolls = nil; Task { await library.checkMissingRolls() } }).environment(library)
        }
        .sheet(isPresented: $library.showShortcuts) { ShortcutsSheet { library.showShortcuts = false } }
        .sheet(item: $library.mergeRequest) { req in
            MergeSheet(request: req, onGo: { settings, hide in
                Task { if req.redo != nil { await library.remerge(req, settings: settings, hide: hide) } else { await library.startMerge(req, settings: settings, hide: hide) } }
            }, onCancel: { library.mergeRequest = nil })
        }
        .sheet(item: $library.denoiseRequest) { DenoiseSheet(request: $0).environment(library) }
        .sheet(item: $library.infoRequest) { InfoSheet(request: $0).environment(library) }
        .sheet(isPresented: $library.showCompanion) { CompanionSheet(onClose: { library.showCompanion = false }).environment(library) }
        .sheet(item: $library.update) { rel in UpdateSheet(release: rel).environment(library) }
        .sheet(isPresented: $ingesting, onDismiss: { ingestSource = nil }) { IngestSheet(source: ingestSource).environment(library) }
        .onReceive(NotificationCenter.default.publisher(for: .ingestPhotos)) { _ in ingesting = true }
        .sheet(item: $exportRequest) { ExportSheet(photos: $0.photos) }
    }
}

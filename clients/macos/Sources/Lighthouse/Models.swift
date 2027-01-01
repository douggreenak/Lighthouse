import AppKit
import LighthouseCore
import Observation
import UniformTypeIdentifiers

@Observable
final class Photo: Identifiable {
    let id: Int          // the engine's image id
    let path: String
    var rating: Int
    var rejected: Bool
    var flagged: Bool        // the pick flag: tagged Lighthouse|Flagged
    var labels: [String]
    var thumbnail: NSImage?
    var version = 0          // above 0 for a virtual copy
    var stack = 0            // the top photo of the stack it is in, 0 for none
    var edited = false       // it has edits beyond the automatic processing
    var taken = 0            // when it was taken, only for ordering; 0 when the file does not say
    var sharpness = -1.0     // measured only for the Sharpest First order
    var changed = 0          // when it was last edited, only for ordering
    var camera = ""
    var lens = ""
    var month = ""
    @ObservationIgnored var thumbnailStale = false   // the picture on screen is from before the last edit
    @ObservationIgnored var thumbnailTries = 0
    var thumbnailFailed = false   // the engine could not make one, so a cell stops showing its loading wheel
    // cells showing it: the grid and the filmstrip can both, and one goes away after the other has come
    @ObservationIgnored var cells = 0
    var wanted: Bool { cells > 0 }
    @ObservationIgnored var edits = 0
    @ObservationIgnored var queued = false
    let name: String         // kept: a sort by name asks for it many times over
    var url: URL { URL(fileURLWithPath: path) }

    init(id: Int, path: String, rating: Int, labels: [String], rejected: Bool = false, flagged: Bool = false) {
        self.id = id; self.path = path; self.rating = rating; self.labels = labels
        name = (path as NSString).lastPathComponent
        self.rejected = rejected || rating < 0
        self.flagged = flagged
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
    var folder = ""
    var inProject = false
    var depth = 0
}

/// A tag (keyword or Lightroom collection) and how many photos carry it.
struct TagCount: Identifiable, Hashable {
    let name: String
    let count: Int
    var id: String { name }
    var title: String { name.replacingOccurrences(of: "|", with: " › ") }
}

let labelColors = ["red", "yellow", "green", "blue", "purple"]

enum SortKey: String, CaseIterable, Identifiable {
    case imported = "Import order", taken = "Date taken", edited = "Last edited", type = "File type", name = "File name", rating = "Rating", label = "Color label", sharp = "Sharpest first"
    var id: String { rawValue }
}

enum RejectFilter: String, CaseIterable, Identifiable {
    case all = "All photos", hide = "Hide rejected", only = "Rejected only"
    var id: String { rawValue }
}

struct LibraryFilter: Equatable {
    /// What a saved filter keeps: only what differs from no filter at all. The same names as on Linux.
    var snapshot: [String: Any] {
        var o: [String: Any] = [:]
        if !text.isEmpty { o["text"] = text }
        if minRating > 0 { o["rating"] = minRating }
        if !colors.isEmpty { o["colors"] = colors.sorted() }
        if rejects != .all { o["rejects"] = rejects.rawValue }
        if let camera { o["camera"] = camera }
        if let lens { o["lens"] = lens }
        if let month { o["month"] = month }
        return o
    }
    init() {}
    init(saved: [String: Any]) {
        text = saved["text"] as? String ?? ""
        minRating = saved["rating"] as? Int ?? 0
        colors = Set(saved["colors"] as? [String] ?? [])
        rejects = RejectFilter(rawValue: saved["rejects"] as? String ?? "") ?? .all
        camera = saved["camera"] as? String
        lens = saved["lens"] as? String
        month = saved["month"] as? String
    }

    var text = ""
    var minRating = 0
    var colors = Set<String>()
    var rejects = RejectFilter.all
    var edited = false             // the sidebar's Edited quick filter
    var undecided = false          // cull mode: only photos with no stars and no reject
    var camera: String?            // only photos from this camera, lens or month ("2026-12")
    var lens: String?
    var month: String?
    var isActive: Bool { self != LibraryFilter() }
}

@MainActor @Observable
final class LibraryModel {
    /// True until the engine has listed the library, so an empty-looking grid is not taken for an empty library.
    var loadingLibrary = true
    var engine: Engine?
    var rolls: [FilmRoll] = []
    var selectedRoll: FilmRoll?          // nil means all photos
    var tags: [TagCount] = []
    var selectedTag: String?
    var allPhotos: [Photo] = []
    var message: String?                 // a toast
    var watched: String?                 // a folder new photos are picked up from
    @ObservationIgnored var watchTask: Task<Void, Never>?
    var card: CardOffer?                 // a camera card that was just inserted, offered for import
    @ObservationIgnored private var cardObserver: NSObjectProtocol?
    var alert: String? {                 // an error dialog
        didSet { if engineGone, alert != nil, !(alert?.hasPrefix(Self.engineGoneMessage) ?? true) { alert = Self.engineGoneMessage + (crashDetails.isEmpty ? "" : "\n\n" + crashDetails) } }
    }
    private var engineGone = false
    static let engineGoneMessage = "Lighthouse's engine stopped. Ratings and edits made before this are saved in your library (an edit from the last second may not be). Quit Lighthouse and open it again to carry on."
    var importing = false
    /// Slow jobs running (checking, pasting, restoring...): the toolbar spinner shows while this is above zero.
    var busyCount = 0
    var isBusy: Bool { importing || busyCount > 0 }
    var update: ReleaseInfo?             // a newer release GitHub offers, shown in the update sheet
    var updateProgress: Double?          // while it downloads
    private var updateTask: Task<Void, Never>?
    var startupError: String?
    /// The editor on screen, so quitting can save an edit that is still waiting for its delay.
    @ObservationIgnored weak var activeEditor: EditorModel?
    @ObservationIgnored var developNext: String?     // what the Develop menu asked for, once the photo is open
    var opened: Photo? {                 // the photo in the viewer, if any
        didSet {
            if let old = oldValue, old.id != opened?.id { previousPhoto = old }
            if let now = opened, now.id != oldValue?.id, !followingTablet, let engine {
                Task { await engine.live(imgid: now.id, open: true) }     // a tablet goes to the same photo
            }
            // the builder only runs while no photo is open: the engine does one thing at a time, and a slider matters more
            if opened == nil { startViewBuild() } else { buildTask?.cancel() }
        }
    }
    @ObservationIgnored private var followingTablet = false
    /// What a tablet is doing: its sliders, or the photo it works on. The tablet shows no picture, so a photo
    /// picked or changed there is brought up here.
    func tablet(_ change: TabletChange) {
        if change.open, opened?.id != change.imgid, !openForTablet(change.imgid), tabletWants != change.imgid {
            tabletWants = change.imgid           // it is in another folder
            filter = LibraryFilter()
            selectedRoll = nil; selectedTag = nil
            tabletShowsAll += 1                  // the sidebar follows
            Task {
                await reload()
                if let want = tabletWants { tabletWants = nil; _ = openForTablet(want) }
            }
        }
        guard opened?.id == change.imgid, let editor = activeEditor, editor.photo.id == change.imgid else { return }
        if change.reload { editor.tabletReread() }
        else if let kept = change.kept { editor.tabletKept(kept) }
        else if !change.values.isEmpty || !change.mask.isEmpty { editor.applyLive(change) }
    }
    private func openForTablet(_ imgid: Int) -> Bool {
        guard let photo = allPhotos.first(where: { $0.id == imgid }) else { return false }
        if !photos.contains(where: { $0.id == imgid }) {        // searched or filtered away: the filmstrip would be empty
            filter = LibraryFilter()
            tabletShowsAll += 1
        }
        followingTablet = true
        opened = photo
        followingTablet = false
        return true
    }
    @ObservationIgnored private var tabletWants: Int?
    var tabletShowsAll = 0
    /// Auto sync: edits to any photo of this group are applied to the others.
    var syncGroup: [Photo] = []
    var previousPhoto: Photo?            // the photo the viewer showed before this one
    var survey: [Photo]?                 // the photos being compared, if any
    var showMap = false                  // the map sheet
    var showPeople = false               // faces grouped by person
    var showVideos = false               // the videos beside the photos
    var layoutRequest: LayoutSheet.Request?      // photos going to paper or the web
    var showCompanion = false            // the tablet companion sheet
    var companionTurnOn = false          // opened by the QR button: switch the server on
    var mergeRequest: MergeRequest?      // the merge sheet
    var denoiseRequest: DenoiseRequest?  // the AI Denoise sheet
    var denoising: DenoiseRun?           // on its way, for the bar at the bottom of the window
    var lastDenoised: (id: Int, message: String)?      // what that message's Open button opens
    var relinkRolls: [RollInfo]?         // the photos-not-found sheet
    var importFraction = 0.0             // how far the running import has got (0 to 1)
    var relinkAsked = false              // said once per project
    var missingRolls: Set<Int> = []      // folders that cannot be found
    var folderStates: [Int: String]?     // per film roll, as the engine last said
    var folderBanner = ""                // said over the window while a folder is away or gone
    @ObservationIgnored var folderWatch: Task<Void, Never>?
    var isMerging = false
    @ObservationIgnored weak var editor: EditorModel?   // the open viewer's model, for the driving options
    var selection = Set<Int>()
    var anchor: Int?                     // where a shift-click range starts
    var filter = LibraryFilter()
    var stackFaces: [Int: (face: Int, count: Int)] = [:]
    private var importPlace: [Int: Int] = [:]
    var openStacks = Set<Int>()

    /// How many photos the tile of `p` stands for, or heads; 0 when it shows no stack badge.
    func stackBadge(_ p: Photo) -> Int {
        guard !filter.isActive, let s = stackFaces[p.stack], s.face == p.id else { return 0 }
        return s.count
    }

    func toggleStack(_ p: Photo) {
        if openStacks.remove(p.stack) == nil { openStacks.insert(p.stack) }
    }

    /// Stack the photos, take their stacks apart, or stack the bursts among them (or among all in view).
    func stack(_ how: String) async {
        let picked = contextPhotos
        if how == "stack" && picked.count < 2 { message = "Select two or more photos to stack"; return }
        let chosen = how == "bursts" && picked.count < 2 ? allPhotos : picked
        guard let engine, !chosen.isEmpty else { message = "Select photos first"; return }
        var args: [String: Any] = ["imgids": chosen.map(\.id)]
        if how == "unstack" { args["remove"] = true }
        if how == "bursts" { args["burst_seconds"] = 2 }
        do {
            let r = try await engine.call("stack_images", args)
            if r.isError { message = r.text; return }
            if how == "bursts" {
                let n = ((try? r.decodeJSON()) as? [String: Any])?["stacks"] as? Int ?? 0
                message = n > 0 ? "Made \(n) stack\(n == 1 ? "" : "s")" : "No shots within 2 seconds of each other"
            }
        } catch { message = error.localizedDescription }
        await reload()
    }
    @ObservationIgnored private var editedRefresh: Task<Void, Never>?
    var sort: SortKey = .imported { didSet {
        UserDefaults.standard.set(sort.rawValue, forKey: "sort")
        if sort == .sharp { Task { await measureSharpness() } }
    } }
    var ascending = true { didSet { UserDefaults.standard.set(ascending, forKey: "ascending") } }
    var gridSize: Double = 190 { didSet { UserDefaults.standard.set(gridSize, forKey: "gridSize") } }
    var presets: [Preset] = []
    /// Settings copied from a photo, ready to paste (an engine stack).
    var clipboard: [[String: Any]]?
    var clipboardSource: String?
    @ObservationIgnored private var buildTask: Task<Void, Never>?
    @ObservationIgnored private var viewsBuilt = Set<Int>()    // photos whose screen-sized picture is on disk and current

    @ObservationIgnored private var thumbTask: Task<Void, Never>?
    @ObservationIgnored private var thumbsBuilt = Set<Int>()   // photos whose thumbnail is on disk and current

    /// Make the thumbnail of every photo in the library ahead of time, one at a time and only while nothing else is
    /// wanted, so that scrolling anywhere finds them ready. An edited photo's is made again (see `photoEdited`).
    func startThumbBuild() {
        thumbTask?.cancel()
        let waiting = allPhotos.map(\.id).filter { !thumbsBuilt.contains($0) }
        guard !waiting.isEmpty else { return }
        thumbTask = Task { [weak self] in
            for id in waiting {
                while let self, !Task.isCancelled, self.loader.isBusy || self.editor.map({ !$0.isIdle }) == true {
                    try? await Task.sleep(nanoseconds: 400_000_000)
                }
                guard let self, !Task.isCancelled, let engine = self.engine else { return }
                // one that cannot be made is not tried over and over
                if (try? await engine.call("thumbnail", ["imgid": id, "size": 400, "build": true])) != nil, !Task.isCancelled {
                    self.thumbsBuilt.insert(id)
                }
            }
        }
    }

    /// Build the screen-sized picture of every photo in the background, so opening or flipping to any of them, edited
    /// or not, is a file read. A picture is built again after its photo is edited (see `photoEdited`). It runs only
    /// with the grid showing, one photo at a time, and stops the moment a photo is opened.
    func startViewBuild() {
        buildTask?.cancel()
        guard engine != nil, opened == nil else { return }
        buildTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 1_500_000_000)     // let the thumbnails go first
            while let self, !Task.isCancelled, self.opened == nil, let engine = self.engine {
                guard let p = self.photos.first(where: { !self.viewsBuilt.contains($0.id) }) else { return }
                // the visible grid is loading thumbnails through the same engine: wait for a quiet moment
                if self.loader.isBusy { try? await Task.sleep(nanoseconds: 400_000_000); continue }
                if (try? await engine.call("view", ["imgid": p.id, "size": EditorModel.viewSize, "no_image": true])) != nil { self.viewsBuilt.insert(p.id) }
                else { self.viewsBuilt.insert(p.id) }                   // a photo that cannot render is not retried in a loop
                try? await Task.sleep(nanoseconds: 60_000_000)
            }
        }
    }

    @ObservationIgnored private var prefetchTask: Task<Void, Never>?
    @ObservationIgnored private var lastOpenedIndex: Int?

    /// Pictures already shown, so that going back to a photo or a folder does not wait for them again. The system lets
    /// them go when memory runs short.
    @ObservationIgnored let seenThumbnails: NSCache<NSNumber, NSImage> = {
        let c = NSCache<NSNumber, NSImage>(); c.countLimit = 800; return c
    }()
    @ObservationIgnored let seenPictures: NSCache<NSNumber, NSImage> = {
        let c = NSCache<NSNumber, NSImage>(); c.countLimit = 40; return c
    }()

    /// Make the pictures next to the open one ready, so flipping to them is a file read. The one in the direction
    /// of travel goes first. It waits for the engine to be idle first, because the engine does one thing at a time
    /// and a slider in motion matters more.
    func prefetchViews(around photo: Photo) {
        prefetchTask?.cancel()
        let list = photos
        guard let i = list.firstIndex(of: photo) else { return }
        let forward = (lastOpenedIndex.map { i >= $0 } ?? true)
        lastOpenedIndex = i
        var order: [Photo] = []
        for d in 1...3 {
            let a = i + (forward ? d : -d), b = i + (forward ? -d : d)
            if list.indices.contains(a) { order.append(list[a]) }
            if d == 1, list.indices.contains(b) { order.append(list[b]) }
        }
        prefetchTask = Task { [weak self] in
            for p in order {
                try? await Task.sleep(nanoseconds: 700_000_000)
                guard !Task.isCancelled, let self, let engine = self.engine, self.opened == photo else { return }
                // an edit in progress: the engine does one thing at a time and a neighbour takes it a few hundred
                // milliseconds, so wait for the slider to have been still for a moment
                while let e = self.editor, !e.isIdle, !Task.isCancelled, self.opened == photo { try? await Task.sleep(nanoseconds: 300_000_000) }
                guard !Task.isCancelled, self.opened == photo else { return }
                if (try? await engine.call("view", ["imgid": p.id, "size": EditorModel.viewSize, "no_image": true])) != nil { self.viewsBuilt.insert(p.id) }
            }
        }
    }

    @ObservationIgnored lazy var loader = ThumbnailLoader { [weak self] in self?.engine }

    static let shared = LibraryModel()
    let options = LaunchOptions.parse(CommandLine.arguments)

    init() {
        let d = UserDefaults.standard
        if let s = d.string(forKey: "sort"), let k = SortKey(rawValue: s) { sort = k }
        if d.object(forKey: "ascending") != nil { ascending = d.bool(forKey: "ascending") }
        if d.object(forKey: "gridSize") != nil { gridSize = d.double(forKey: "gridSize") }
    }

    /// Where the open project's library lives; the engine runs on it.
    var configDir: URL = LibraryModel.legacyLibrary

    /// The library made before projects existed.
    static var legacyLibrary: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Lighthouse", isDirectory: true)
    }

    // MARK: - projects

    var project: Project?
    var showWelcome = false
    var projectProblem: String?
    @ObservationIgnored lazy var recents = RecentProjects(store: FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("LighthouseApp", isDirectory: true).appendingPathComponent("recent-projects.json"))

    /// The library made before projects existed, if there is one to offer.
    var legacyProject: Project? {
        FileManager.default.fileExists(atPath: Self.legacyLibrary.appendingPathComponent("library.db").path)
            ? Project(path: nil, name: "Previous library", configDir: Self.legacyLibrary) : nil
    }

    /// At launch: a named library or project opens at once; otherwise the welcome screen asks.
    func begin() async {
        if let url = options.project {
            do { await open(try Project.load(url)); return } catch { projectProblem = error.localizedDescription }
        } else if let dir = options.configDir {
            await open(Project(path: nil, name: "Lighthouse", configDir: dir)); return
        }
        showWelcome = true
    }

    func open(_ project: Project) async {
        guard engine == nil else { return }
        self.project = project
        configDir = project.configDir
        recents.add(project)
        showWelcome = false
        if project.remote != nil {       // on a network share: the catalog is worked on from a copy on this disk
            message = "Opening the project from the network share…"
            busyCount += 1
            await pushing.removeValue(forKey: project.configDir.path)?.value     // closed a moment ago
            let result: Result<String?, Error> = await Task.detached {
                Result { try ProjectSync.prepare(project, progress: { text in Task { @MainActor in LibraryModel.shared.message = text } }) }
            }.value
            busyCount -= 1
            switch result {
            case .failure(let e): self.project = nil; projectProblem = e.localizedDescription; showWelcome = true; return
            case .success(let note): if let note { alert = note }
            }
        }
        await start()
    }

    func openFile(_ url: URL) async {
        do { await open(try Project.load(url)) } catch {
            projectProblem = error.localizedDescription
            if !ProjectSync.hasLocalCopy(url), !FileManager.default.fileExists(atPath: url.path) { recents.remove(url.path) }
        }
    }

    /// Close the engine and, for a project on a network share, write the working copy back to the share. The engine is
    /// closed first so the catalog is whole; the copy goes on in the background.
    private(set) var pushing: [String: Task<Void, Never>] = [:]     // write-backs still running, by work folder

    func pushToShare() {
        guard let engine else { return }
        guard let project, project.remote != nil else { engine.close(); return }
        message = "Saving the project to the network share…"
        pushing[project.configDir.path] = Task.detached {
            engine.closeAndWait()
            let ok = ProjectSync.push(project)
            await MainActor.run { LibraryModel.shared.message = ok ? "Project saved to the network share" : "Not saved to the network share: it is away or was changed there. The copy on this computer is kept for next time" }
        }
    }

    /// Back to the welcome screen: the engine stops and the library is emptied from view.
    func closeProject() {
        guard project != nil || engine != nil else { return }
        // an edit still waiting for its delay is saved first, while there is an engine to take it
        if let editor = activeEditor {
            activeEditor = nil
            Task { await editor.commit(); closeProject() }
            return
        }
        opened = nil
        pushToShare()
        engine = nil
        folderWatch?.cancel(); folderStates = nil; folderBanner = ""; missingRolls = []; relinkAsked = false; relinkRolls = nil
        allPhotos = []; rolls = []; tags = []; selection = []; syncGroup = []; survey = nil
        // all that names photos by id, or points into this project, would act on the next one
        undoSteps = []; previousPhoto = nil
        watchTask?.cancel(); watchTask = nil; watched = nil
        selectedRoll = nil; selectedTag = nil; filter = LibraryFilter()
        seenThumbnails.removeAllObjects(); seenPictures.removeAllObjects()      // another project numbers its photos from 1 too
        buildTask?.cancel(); thumbTask?.cancel()
        viewsBuilt = []; thumbsBuilt = []
        project = nil
        projectProblem = nil
        showWelcome = true
    }

    // MARK: - what the grid shows

    /// Copies handed to another app this session.
    var editedOutside = Set<Int>()

    /// Filters kept by name: a name and the filter's snapshot.
    var savedFilters: [[String: Any]] = UserDefaults.standard.array(forKey: "savedFilters") as? [[String: Any]] ?? [] {
        didSet { UserDefaults.standard.set(savedFilters, forKey: "savedFilters") }
    }

    func saveFilter() {
        let kept = filter.snapshot
        guard !kept.isEmpty else { message = "Set a filter first, then save it"; return }
        let ask = NSAlert()
        ask.messageText = "Save this filter"
        ask.informativeText = "Using an existing name replaces it."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 240, height: 24))
        field.placeholderString = "Name of the filter"
        ask.accessoryView = field
        ask.addButton(withTitle: "Save"); ask.addButton(withTitle: "Cancel")
        ask.window.initialFirstResponder = field
        guard ask.runModal() == .alertFirstButtonReturn else { return }
        let title = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !title.isEmpty else { return }
        savedFilters = (savedFilters.filter { $0["name"] as? String != title } + [["name": title, "filter": kept]])
            .sorted { ($0["name"] as? String ?? "").localizedStandardCompare($1["name"] as? String ?? "") == .orderedAscending }
    }

    /// The cameras, lenses or months (newest first) of the photos at hand, with how many each has.
    func choices(_ of: (Photo) -> String, newestFirst: Bool = false) -> [(value: String, count: Int)] {
        var counts: [String: Int] = [:]
        for p in allPhotos where !of(p).isEmpty { counts[of(p), default: 0] += 1 }
        return counts.map { (value: $0.key, count: $0.value) }.sorted { newestFirst ? $0.value > $1.value : $0.value < $1.value }
    }

    /// The photos after the filter and sort.
    var photos: [Photo] {
        let closed = filter.isActive ? [:] : stackFaces.filter { !openStacks.contains($0.key) }   // a filter shows every match
        var list = allPhotos.filter { p in
            if let s = closed[p.stack], s.face != p.id, p.id != opened?.id { return false }
            if !filter.text.isEmpty, !p.name.localizedCaseInsensitiveContains(filter.text) { return false }
            if filter.minRating > 0, p.rating < filter.minRating || p.rejected { return false }
            if !filter.colors.isEmpty, filter.colors.isDisjoint(with: p.labels) { return false }
            if filter.edited, !p.edited, p.id != opened?.id { return false }   // the open one stays while it is open
            if filter.undecided, p.rating > 0 || p.rejected { return false }
            if let c = filter.camera, p.camera != c { return false }
            if let l = filter.lens, p.lens != l { return false }
            if let m = filter.month, p.month != m { return false }
            switch filter.rejects {
            case .all: break
            case .hide: if p.rejected { return false }
            case .only: if !p.rejected { return false }
            }
            return true
        }
        switch sort {
        case .imported:
            // by every photo, as a closed stack stands where one that is not in `list` came in
            list.sort { (importPlace[$0.id] ?? .max, $0.id) < (importPlace[$1.id] ?? .max, $1.id) }
        case .taken: list.sort { ($0.taken > 0 ? $0.taken : Int.max, $0.id) < ($1.taken > 0 ? $1.taken : Int.max, $1.id) }
        case .edited: list.sort { ($1.changed, $0.id) < ($0.changed, $1.id) }
        case .type: list.sort { (($0.name as NSString).pathExtension.lowercased(), $0.name.lowercased(), $0.id) < (($1.name as NSString).pathExtension.lowercased(), $1.name.lowercased(), $1.id) }
        case .name: list.sort { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
        case .rating: list.sort { ($0.rejected ? -1 : $0.rating, $0.id) < ($1.rejected ? -1 : $1.rating, $1.id) }
        case .sharp: list.sort { a, b in a.rejected != b.rejected ? b.rejected : (b.sharpness, a.id) < (a.sharpness, b.id) }
        case .label:
            func rank(_ p: Photo) -> Int { p.labels.compactMap { labelColors.firstIndex(of: $0) }.min() ?? 99 }
            list.sort { (rank($0), $0.id) < (rank($1), $1.id) }
        }
        return ascending ? list : list.reversed()
    }

    /// The same photos for the editor's filmstrip, from the oldest picture to the newest whatever the grid's order is.
    var filmstrip: [Photo] {
        photos.sorted { FilmstripOrder.before(($0.taken, $0.name, $0.id), ($1.taken, $1.name, $1.id)) }
    }

    /// What a rating, label or copy command acts on: the open photo, else the selection.
    var contextPhotos: [Photo] { opened.map { [$0] } ?? selectedPhotos }

    /// The keys of Lightroom's library: 0-5 stars, X reject, 6-9 red to blue.
    func handleRatingKey(_ characters: String, for photos: [Photo]) -> Bool {
        guard !photos.isEmpty else { return false }
        switch characters.lowercased() {
        case "0", "1", "2", "3", "4", "5": setRating(Int(characters)!, for: photos)
        case "x": toggleReject(for: photos)
        case "p": toggleFlag(for: photos)
        case "6": toggleLabel("red", for: photos)
        case "7": toggleLabel("yellow", for: photos)
        case "8": toggleLabel("green", for: photos)
        case "9": toggleLabel("blue", for: photos)
        default: return false
        }
        return true
    }

    var selectedPhotos: [Photo] { photos.filter { selection.contains($0.id) } }

    /// Print the one selected photo.
    func printSelected() {
        guard let photo = selectedPhotos.first, selectedPhotos.count == 1 else { message = "Select the one photo to print"; return }
        busyCount += 1
        Task { let text = await PrintPhoto.run(photo, engine: engine); busyCount -= 1; if !text.isEmpty { message = text } }
    }

    /// Merge the selected photos into one HDR picture ("hdr") or stitch them into a panorama ("panorama"). The open photo
    /// counts as one of them when others are picked. A sheet asks for the settings; the result is a new photo kept in the
    /// project, and it opens.
    func mergeSelected(mode: String) async {
        let what = mode == "hdr" ? "an HDR picture" : "a panorama"
        var ids = Set(selection)
        if let open = opened, !ids.isEmpty { ids.insert(open.id) }
        let picked = photos.filter { ids.contains($0.id) }.map(\.id)
        guard picked.count >= 2 else {
            message = "Select the photos for \(what) first: ⌘-click each one, or ⇧-click a range"
            return
        }
        guard !isMerging else { message = "A merge is already running"; return }
        mergeRequest = MergeRequest(mode: mode, ids: picked)
    }

    /// The sheet's answer for a new merge.
    func startMerge(_ req: MergeRequest, settings: [String: Double], hide: Bool) async {
        mergeRequest = nil
        guard let engine, !isMerging else { return }
        isMerging = true
        busyCount += 1
        defer { busyCount -= 1; isMerging = false }
        message = req.mode == "hdr" ? "Merging \(req.ids.count) photos…" : "Stitching \(req.ids.count) photos…"
        do {
            let r = try await engine.call("merge_images", ["imgids": req.ids, "mode": req.mode, "settings": settings, "hide_sources": hide])
            guard !r.isError, let info = try r.decodeJSON() as? [String: Any], let newId = info["imgid"] as? Int else {
                alert = "Could not merge the photos: \(r.text)"
                return
            }
            message = req.mode == "hdr" ? "Merged \(req.ids.count) photos to HDR" : "Stitched \(req.ids.count) photos into a panorama"
            await reload()
            selection = [newId]
            if let p = photos.first(where: { $0.id == newId }) { opened = p }
        } catch {
            alert = "Could not merge the photos: \(error.localizedDescription)"
        }
    }

    /// Photo > Merge Settings: the open photo, else the one photo selected.
    func mergeSettingsAction() async {
        let photo = opened ?? (selectedPhotos.count == 1 ? selectedPhotos.first : nil)
        guard let photo else { message = "Select the merged photo whose settings you want to change"; return }
        await editMerge(photo)
    }

    /// Open the settings of a merged photo again; making the merge again replaces the picture.
    func editMerge(_ photo: Photo) async {
        guard let engine, let r = try? await engine.call("get_merge", ["imgid": photo.id]) else { return }
        guard !r.isError, let rec = MergeRecord.parse(r.text) else { message = "This photo was not made by a merge"; return }
        guard rec.canRedo else { alert = "Cannot make this merge again: some of the photos it was made from are no longer in the project."; return }
        mergeRequest = MergeRequest(mode: rec.mode, ids: Array(repeating: 0, count: rec.sources), settings: rec.settings, hideSources: rec.hideSources, redo: photo)
    }

    func remerge(_ req: MergeRequest, settings: [String: Double], hide: Bool) async {
        mergeRequest = nil
        guard let engine, let photo = req.redo, !isMerging else { return }
        isMerging = true
        busyCount += 1
        defer { busyCount -= 1; isMerging = false }
        message = "Making the merge again…"
        do {
            let r = try await engine.call("remerge", ["imgid": photo.id, "settings": settings, "hide_sources": hide])
            if r.isError { alert = "Could not make the merge again: \(r.text)"; return }
            message = "Merge made again"
            photoEdited(photo)
            await reload()
            if opened?.id == photo.id { editor?.reloadPicture() }
        } catch {
            alert = "Could not make the merge again: \(error.localizedDescription)"
        }
    }

    /// A full-screen slideshow of the selected photos, or of everything in view when fewer than two are selected.
    func startSlideshow(shuffle: Bool, fullScreen: Bool = true) {
        let chosen = selectedPhotos.count > 1 ? selectedPhotos : photos
        SlideshowLauncher.start(photos: chosen, engine: engine, shuffle: shuffle, fullScreen: fullScreen)
    }

    /// Whole copies of the selected photos on this Mac, for when their drive or share is away.
    func offlineCopies(keep: Bool) async {
        let ids = contextPhotos.map(\.id)
        guard let engine, !ids.isEmpty else { message = "Select photos first"; return }
        message = keep ? "Copying to this Mac…" : "Removing the kept copies…"
        do {
            let r = try await engine.call("offline_copies", ["imgids": ids, "keep": keep])
            guard !r.isError, let d = try r.decodeJSON() as? [String: Any] else { message = "Could not do that: \(r.text)"; return }
            let done = d["done"] as? Int ?? 0, failed = d["failed"] as? Int ?? 0
            message = (keep ? "\(done) kept on this Mac" : "\(done) kept copies removed") + (failed > 0 ? ", \(failed) could not be reached" : "")
        } catch {
            message = "Could not do that: \(error.localizedDescription)"
        }
    }

    func askLayout(web: Bool) {
        let ids = exportTargets.map(\.id)
        if !ids.isEmpty { layoutRequest = LayoutSheet.Request(web: web, imgids: ids) }
    }

    /// The selection, or every photo shown when nothing is selected.
    var exportTargets: [Photo] { selectedPhotos.isEmpty ? photos : selectedPhotos }

    func count(rated atLeast: Int) -> Int { allPhotos.filter { !$0.rejected && $0.rating >= atLeast }.count }
    /// Star rows worth listing: "4 & up" says nothing that "5" does not when every rated photo has 5.
    func starsListed(_ n: Int) -> Bool { count(rated: n) > (n < 5 ? count(rated: n + 1) : 0) }
    func count(label: String) -> Int { allPhotos.filter { $0.labels.contains(label) }.count }
    var rejectedCount: Int { allPhotos.filter(\.rejected).count }
    var editedCount: Int { allPhotos.filter(\.edited).count }

    /// Ask the engine which photos have edits now: after a save, a preset or a reset. Calls close together make one.
    func refreshEditedMarks() {
        editedRefresh?.cancel()
        editedRefresh = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 400_000_000)
            guard !Task.isCancelled, let self, let engine = self.engine,
                  let r = try? await engine.call("list_images"), let rows = LibraryModel.photoRows(r) else { return }
            let edited = Set(rows.filter(\.edited).map(\.id))
            for p in self.allPhotos where p.edited != edited.contains(p.id) { p.edited = edited.contains(p.id) }
        }
    }

    func click(_ photo: Photo, shift: Bool, command: Bool) {
        let shown = photos
        if shift, let anchor, let a = shown.firstIndex(where: { $0.id == anchor }),
           let b = shown.firstIndex(of: photo) {
            selection = Set(shown[min(a, b)...max(a, b)].map(\.id))
        } else if command {
            if selection.contains(photo.id) { selection.remove(photo.id) } else { selection.insert(photo.id) }
            anchor = photo.id
        } else {
            selection = [photo.id]
            anchor = photo.id
        }
    }

    /// Move the selection by `delta` places (arrow keys), extending it when `extend`.
    func moveSelection(_ delta: Int, extend: Bool = false) {
        let shown = photos
        guard !shown.isEmpty else { return }
        let from = (anchor.flatMap { id in shown.firstIndex { $0.id == id } }) ?? (delta > 0 ? -1 : shown.count)
        let to = min(max(from + delta, 0), shown.count - 1)
        if extend, let a = anchor.flatMap({ id in shown.firstIndex { $0.id == id } }) {
            selection = Set(shown[min(a, to)...max(a, to)].map(\.id))
        } else {
            selection = [shown[to].id]
            anchor = shown[to].id
        }
    }

    // MARK: - camera cards

    struct CardOffer: Equatable { var folder: String; var message: String }

    /// Offer to import when a camera card (a disk with a DCIM folder of pictures) is mounted.
    func watchCards() {
        guard cardObserver == nil else { return }
        cardObserver = NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didMountNotification, object: nil, queue: .main) { note in
            guard let path = (note.userInfo?["NSDevicePath"] as? String) ?? (note.userInfo?[NSWorkspace.volumeURLUserInfoKey] as? URL)?.path else { return }
            let root = URL(fileURLWithPath: path)
            Task.detached {
                guard let found = Cards.source(in: root) else { return }
                let label = root.lastPathComponent
                await MainActor.run {
                    LibraryModel.shared.card = CardOffer(folder: found.folder.path, message: Cards.message(label: label, count: found.count))
                }
            }
        }
    }

    // MARK: - engine plumbing

    /// The exit status and last words of the engine that stopped, for the error window.
    var crashDetails = ""
    private var deaths: [Date] = []

    /// The engine stopped: start a new one on the same project and open the photo that was open, with a note saying so.
    /// Not when it keeps happening (three times in ten minutes), or the same crash would go round for ever: then the
    /// window shows the error and its details.
    func tryAutoRestart() async -> Bool {
        let now = Date()
        deaths = deaths.filter { now.timeIntervalSince($0) < 600 } + [now]
        guard deaths.count <= 3, project != nil || options.configDir != nil, ProcessInfo.processInfo.environment["LIGHTHOUSE_NO_AUTO_RESTART"] == nil else { return false }
        let why = (engine?.deathReason ?? "").split(separator: "\n").first.map { String($0).trimmingCharacters(in: CharacterSet(charactersIn: ".")) } ?? "no reason given"
        let resume = opened?.id
        opened = nil
        engine = nil
        await start()
        if engine == nil { return false }
        if let resume, let again = allPhotos.first(where: { $0.id == resume }) { opened = again }
        message = "The engine stopped (\(why)) and was started again. Your ratings and edits are saved; the details are in engine-crash.log in the project's folder."
        return true
    }

    func start() async {
        do {
            engine = try await Engine(configDir: configDir)
            // another program changed the library (a second Lighthouse, a script): show it
            watchCards()
            let thisEngine = engine
            engine?.onStopped = {
                Task { @MainActor in
                    let m = LibraryModel.shared
                    guard m.engine === thisEngine else { return }        // an old engine's end is not news
                    if await m.tryAutoRestart() { return }
                    m.engineGone = true
                    m.crashDetails = thisEngine?.deathReason ?? ""
                    m.alert = Self.engineGoneMessage + (m.crashDetails.isEmpty ? "" : "\n\n" + m.crashDetails)
                }
            }
            engine?.onProgress = { what, fraction in
                if what == "download_ai_model" {
                    Task { @MainActor in
                        if LibraryModel.shared.denoising?.downloading != nil { LibraryModel.shared.denoising?.downloading = fraction }
                    }
                }
                guard what == "import_images" else { return }
                Task { @MainActor in LibraryModel.shared.importFraction = fraction }
            }
            engine?.onTablet = { change in Task { @MainActor in LibraryModel.shared.tablet(change) } }
            engine?.onChange = { what in
                if what.contains("external") { Task { @MainActor in LibraryModel.shared.externalChange() } }
            }
            await reload()
            _ = try? await engine?.call("backup_library", ["if_older_than_hours": 24, "keep": 10])   // a daily copy of the library database
            await loadPresets()
            await startCompanionIfOn()
            watchFolders()
            if let dir = options.importDir { await importFolder(URL(fileURLWithPath: dir)) }
            await drive()
        } catch {
            startupError = error.localizedDescription
        }
    }

    /// For measuring: open each photo in turn, as the arrow keys do, twice around, and report how long each took
    /// to show a picture that is not its thumbnail. `pause` is how long the person looks at each one.
    private func flipThrough() async {
        var rows: [String] = []
        for pause in [1.5, 0.15] {
            for round in 0..<2 {
                var times: [Double] = []
                var details: [String] = []
                for _ in 0..<photos.count {
                    guard let cur = opened, let i = photos.firstIndex(of: cur) else { return }
                    opened = photos[(i + 1) % photos.count]
                    var waited = 0
                    while (editor?.photo.id != opened?.id || editor?.firstPictureMs == nil) && waited < 600 { try? await Task.sleep(nanoseconds: 10_000_000); waited += 1 }
                    times.append(editor?.firstPictureMs ?? -1)
                    details.append("\(Int(editor?.loadStartMs ?? -1))/\(Int(editor?.viewCallMs ?? -1))")
                    try? await Task.sleep(nanoseconds: UInt64(pause * 1_000_000_000))
                }
                rows.append(String(format: "pause %.2fs round %d: ", pause, round + 1) + times.map { String(Int($0)) }.joined(separator: " ") + " ms (load start/view call: " + details.joined(separator: " ") + ")")
            }
        }
        FileHandle.standardError.write(Data(("flip: first picture after opening, per photo\n" + rows.joined(separator: "\n") + "\n").utf8))
    }

    /// The launch options that act for a person: import Lightroom edits, cull, open the first photo, edit, apply a preset, undo.
    private func drive() async {
        await driveSteps()
        if options.slideshow { FileHandle.standardError.write(Data("drive: slideshow steps done\n".utf8)) }
        if let path = options.screenshot, options.isDriving {
            try? await Task.sleep(nanoseconds: UInt64(min(options.screenshotDelay, 3) * 1_000_000_000))
            AppDelegate.saveScreenshot(path)
        }
    }

    private func driveSteps() async {
        if let path = options.importLightroom {
            await importLightroom(path: path, catalog: path.hasSuffix(".lrcat"), report: false)
            await reload()
            FileHandle.standardError.write(Data("drive: \(message ?? "no message")\n".utf8))
        }
        guard let first = photos.first else { return }
        if let pdf = options.printPDF {
            let text = await PrintPhoto.run(first, engine: engine, pdf: URL(fileURLWithPath: pdf))
            FileHandle.standardError.write(Data("drive: print to \(pdf): \(text.isEmpty ? "done" : text)\n".utf8))
            return
        }
        if let at = options.mapAt {         // for screenshots: put the first photo at "lat,lon" and show the map
            let c = at.split(separator: ",").compactMap { Double($0) }
            if c.count == 2 { _ = try? await engine?.call("set_location", ["imgids": [first.id], "latitude": c[0], "longitude": c[1]]) }
            selection = [first.id]
            showMap = true
            try? await Task.sleep(nanoseconds: 6_000_000_000)
            return
        }
        if options.slideshow { startSlideshow(shuffle: false, fullScreen: false); try? await Task.sleep(nanoseconds: 5_000_000_000); return }
        if let keys = options.cull { for c in keys { _ = handleRatingKey(String(c), for: [first]) } }
        guard options.openFirst else { return }
        if let id = options.section {      // the panels remember which are open; show only this one
            for s in Develop.sections { UserDefaults.standard.set(s.id == id, forKey: "section.\(s.id)") }
        }
        selection = [first.id]
        opened = first
        var waited = 0
        while (editor?.photo.id != first.id || !(editor?.isLoaded ?? false)) && waited < 300 { try? await Task.sleep(nanoseconds: 100_000_000); waited += 1 }
        guard let editor else { return }
        try? await Task.sleep(nanoseconds: 1_000_000_000)   // let the viewer finish appearing
        if options.reset { await editor.resetEverything(); await editor.settle() }
        if options.zoom { editor.zoom100 = true }
        if options.crop { editor.cropping = true }
        if let kind = options.addLocal { editor.addForScreenshot(kind) }
        for s in options.sets {
            guard Develop.param(s.key) != nil else { FileHandle.standardError.write(Data("drive: unknown slider \(s.key) (use op.field, as in exposure.exposure)\n".utf8)); continue }
            editor.checkpoint(); editor.set(s.key, to: s.value)
        }
        if let key = options.sweep, Develop.param(key) != nil { await editor.sweep(key) }
        if options.flip { await flipThrough() }
        try? await Task.sleep(nanoseconds: 2_000_000_000)   // the edit reaches the engine before the next step
        if let name = options.savePreset { await editor.settle(); let ok = await editor.saveAsPreset(name); FileHandle.standardError.write(Data("drive: save preset \(name) ok=\(ok) message=\(message ?? "-")\n".utf8)) }
        if let name = options.preset { await editor.apply(Preset(name: name)) }
        if options.undo { try? await Task.sleep(nanoseconds: 2_500_000_000); editor.undo() }
        await editor.settle()
    }

    @ObservationIgnored private var externalTask: Task<Void, Never>?

    /// A burst of outside edits is one refresh.
    func externalChange() {
        externalTask?.cancel()
        externalTask = Task {
            try? await Task.sleep(nanoseconds: 400_000_000)
            if !Task.isCancelled { await reload() }
        }
    }

    /// Measure the photos not measured yet, a few at a time so the engine stays free for thumbnails in between.
    /// The order changes once, when all are in.
    func measureSharpness() async {
        guard let engine else { return }
        let todo = allPhotos.filter { $0.sharpness < 0 }
        var found: [Int: Double] = [:]
        for start in stride(from: 0, to: todo.count, by: 8) {
            if sort != .sharp { return }
            if todo.count > 40 && start % 40 == 0 { message = "Measuring sharpness: \(start) of \(todo.count)" }
            let ids = todo[start..<min(start + 8, todo.count)].map(\.id)
            guard let r = try? await engine.call("score_sharpness", ["imgids": ids]), !r.isError,
                  let rows = (try? r.decodeJSON()) as? [[String: Any]] else { return }
            for row in rows { if let id = row["imgid"] as? Int, let v = (row["sharpness"] as? NSNumber)?.doubleValue { found[id] = v } }
        }
        for p in todo { if let v = found[p.id] { p.sharpness = v } }
    }

    func reload() async {
        guard let engine else { return }
        loadingLibrary = true
        defer { loadingLibrary = false }
        do {
            let r = try await engine.call("list_film_rolls")
            if let arr = try r.decodeJSON() as? [[String: Any]] {
                rolls = arr.map { FilmRoll(id: $0["film_roll"] as? Int ?? 0,
                                           name: $0["name"] as? String ?? "",
                                           images: $0["images"] as? Int ?? 0,
                                           folder: $0["folder"] as? String ?? "",
                                           inProject: $0["in_project"] as? Bool ?? false, depth: $0["depth"] as? Int ?? 0) }
            }
            if let t = try await engine.call("list_tags").decodeJSON() as? [[String: Any]] {
                tags = t.compactMap { d in
                    guard let n = d["name"] as? String, let c = d["count"] as? Int, c > 0 else { return nil }
                    return TagCount(name: n, count: c)
                }
            }
            var args: [String: Any] = [:]
            if let roll = selectedRoll { args["film_roll"] = roll.id }
            if let tag = selectedTag { args["tag"] = tag }
            let l = try await engine.call("list_images", args)
            // a big library is a big JSON document: parse it off the main thread, build the cells here
            let rows = await Task.detached { LibraryModel.photoRows(l) }.value
            defer { startViewBuild(); startThumbBuild() }
            if let rows {
                // thumbnails already seen are shown again at once; marked stale, each is checked against the engine behind it
                for p in allPhotos { if let t = p.thumbnail { seenThumbnails.setObject(t, forKey: p.id as NSNumber) } }
                // a photo already listed keeps its object, so the cells on screen are not rebuilt
                let have = Dictionary(allPhotos.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
                allPhotos = rows.map { row in
                    let old = have[row.id].flatMap { $0.path == row.path ? $0 : nil }
                    let p = old ?? Photo(id: row.id, path: row.path, rating: row.rating, labels: row.labels,
                                         rejected: row.rejected, flagged: row.flagged)
                    p.version = row.version
                    p.stack = row.stack
                    if let old {
                        let rejected = row.rejected || row.rating < 0
                        if old.rating != row.rating { old.rating = row.rating }
                        if old.labels != row.labels { old.labels = row.labels }
                        if old.rejected != rejected { old.rejected = rejected }
                        if old.flagged != row.flagged { old.flagged = row.flagged }
                        old.thumbnailStale = old.thumbnail != nil
                        old.thumbnailFailed = false
                        old.thumbnailTries = 0
                        if old.wanted { loader.want(old) }
                    } else if let t = seenThumbnails.object(forKey: row.id as NSNumber) {
                        p.thumbnail = t
                        p.thumbnailStale = true
                    }
                    p.taken = row.taken
                    p.changed = row.changed
                    p.camera = row.camera; p.lens = row.lens; p.month = row.month
                    if p.edited != row.edited { p.edited = row.edited }
                    return p
                }
                selection.formIntersection(allPhotos.map(\.id))
                let stacked = allPhotos.map { (id: $0.id, stack: $0.stack) }
                stackFaces = Stacks.faces(stacked)
                importPlace = Dictionary(uniqueKeysWithValues: Stacks.importOrder(stacked).enumerated().map { ($1, $0) })
                // a selected photo that is inside a closed stack now, as after a denoise, hands on to the one that shows
                let inside = allPhotos.filter { selection.contains($0.id) && !openStacks.contains($0.stack) }
                for p in inside { if let s = stackFaces[p.stack], s.face != p.id { selection.remove(p.id); selection.insert(s.face) } }
                if sort == .sharp { Task { await measureSharpness() } }
            }
        } catch {
            alert = error.localizedDescription
        }
    }

    struct PhotoRow: Sendable {
        var id: Int, path: String, rating: Int, labels: [String], rejected: Bool, flagged: Bool, taken: Int, edited: Bool, version: Int, changed: Int, camera: String, lens: String, month: String, stack: Int
    }

    nonisolated static func photoRows(_ r: ToolResult) -> [PhotoRow]? {
        guard let arr = (try? r.decodeJSON()) as? [[String: Any]] else { return nil }
        return arr.map { PhotoRow(id: $0["imgid"] as? Int ?? 0, path: $0["path"] as? String ?? "",
                                  rating: $0["rating"] as? Int ?? 0, labels: $0["color_labels"] as? [String] ?? [],
                                  rejected: $0["rejected"] as? Bool ?? false, flagged: $0["flagged"] as? Bool ?? false,
                                  taken: $0["taken"] as? Int ?? 0, edited: $0["edited"] as? Bool ?? false,
                                  version: $0["version"] as? Int ?? 0, changed: $0["changed"] as? Int ?? 0,
                                  camera: $0["camera"] as? String ?? "", lens: $0["lens"] as? String ?? "", month: $0["month"] as? String ?? "",
                                  stack: $0["stack"] as? Int ?? 0) }
    }

    func importFolder(_ url: URL) async { await importItems([url]) }

    /// Folders are imported recursively; loose files by path. Used by the menu and by drag and drop.
    func importItems(_ urls: [URL]) async {
        guard let engine else { return }
        importing = true
        importFraction = 0
        var files: [String] = []
        var imported = 0, already = 0, failed = 0
        func bring(_ arguments: [String: Any]) async {
            do {
                let r = try await engine.call("import_images", arguments)
                if r.isError { alert = r.text; return }
                let j = try r.decodeJSON() as? [String: Any]
                imported += j?["imported"] as? Int ?? 0
                already += j?["already"] as? Int ?? 0
                failed += j?["failed"] as? Int ?? 0
            } catch { alert = error.localizedDescription }
        }
        for url in urls {
            var isDir: ObjCBool = false
            FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir)
            if isDir.boolValue {
                await bring(["folder": url.path, "recursive": true])
            } else {
                files.append(url.path)
            }
        }
        if !files.isEmpty { await bring(["paths": files]) }
        importing = false
        if alert == nil { message = IngestOptions.importWords(imported: imported, already: already, failed: failed) }
        await reload()
    }

    /// Copy a card or folder with the options of the import sheet, then import the copies.
    func ingest(_ options: IngestOptions) async {
        guard let engine else { return }
        importing = true
        defer { importing = false }
        do {
            let r = try await engine.call("ingest_images", options.arguments())
            if r.isError { alert = r.text } else if let j = try r.decodeJSON() as? [String: Any] { message = IngestOptions.summary(j) }
        } catch { alert = error.localizedDescription }
        await reload()
    }

    func toggleAutoSync() {
        if !syncGroup.isEmpty { syncGroup = []; message = "Auto sync is off"; return }
        let picked = selectedPhotos
        guard picked.count > 1 else { message = "Select two or more photos to sync"; return }
        syncGroup = picked
        message = "Auto sync: edits to any of these \(picked.count) photos are applied to the others"
    }

    func syncTargets(for photo: Photo) -> [Photo] {
        syncGroup.contains(where: { $0.id == photo.id }) ? syncGroup.filter { $0.id != photo.id } : []
    }

    /// An edit was saved: the cached thumbnail is out of date.
    func photoEdited(_ photo: Photo, ownPicture: Bool = false) {
        // the viewer saving what it is showing leaves its kept picture right; any other edit makes it old
        if !ownPicture { seenPictures.removeObject(forKey: photo.id as NSNumber) }
        // keep showing the old picture until the new one arrives: a blank cell while an edited
        // photo re-renders looked like a thumbnail that never loads
        viewsBuilt.remove(photo.id)
        thumbsBuilt.remove(photo.id)
        startThumbBuild()                  // it waits for the editing to pause
        photo.thumbnailStale = true
        photo.edits += 1
        photo.thumbnailFailed = false
        photo.thumbnailTries = 0
        photo.queued = false
        if photo.wanted { loader.want(photo) }
        refreshEditedMarks()
    }

    // MARK: - Lightroom

    /// Copy Lightroom's develop settings onto photos already in the library, from a catalog or a folder of sidecars.
    /// Ask GitHub for a newer release; the sheet offers it. Silent checks say nothing when there is none.
    func checkForUpdates(silent: Bool) async {
        if !silent { busyCount += 1 }
        defer { if !silent { busyCount -= 1 } }
        do {
            if let rel = try await Updater.check() {
                update = rel
            } else if !silent {
                message = "Lighthouse \(lighthouseVersion) is the newest version."
            }
        } catch {
            if !silent { alert = "Could not reach GitHub: \(error.localizedDescription)" }
        }
    }

    /// Download the offered release here, swap the app bundle in after quitting, and start the new one.
    func installUpdate() {
        guard let rel = update, updateTask == nil else { return }
        updateProgress = 0
        updateTask = Task {
            defer { updateTask = nil; updateProgress = nil }
            do {
                let work = FileManager.default.temporaryDirectory.appendingPathComponent("lighthouse-update")
                let progress: @Sendable (Double) -> Void = { f in Task { @MainActor in LibraryModel.shared.updateProgress = f } }
                // only the files that changed, when the release allows it; the whole disk image otherwise
                if let app = await Updater.downloadDelta(rel, bundle: Bundle.main.bundleURL, workDir: work, progress: progress) {
                    try Updater.stage(app: app, bundle: Bundle.main.bundleURL, workDir: work)
                } else {
                    updateProgress = 0
                    let dmg = try await Updater.download(rel, to: work, progress: progress)
                    try Updater.stage(dmg: dmg, bundle: Bundle.main.bundleURL, workDir: work)
                }
                update = nil
                NSApp.terminate(nil)
            } catch is CancellationError {
            } catch {
                update = nil
                alert = "Could not update: \(error.localizedDescription)"
            }
        }
    }

    func cancelUpdate() { updateTask?.cancel(); update = nil }

    func importLightroom(catalog: Bool) async {
        guard let engine else { return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = catalog
        panel.canChooseDirectories = !catalog
        panel.allowsMultipleSelection = false
        panel.message = catalog ? "Choose a Lightroom catalog (.lrcat)" : "Choose a folder with Lightroom's XMP sidecars"
        if catalog, let t = UTType(filenameExtension: "lrcat") { panel.allowedContentTypes = [t] }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        await importLightroom(path: url.path, catalog: catalog, report: true)
    }

    func importLightroom(path: String, catalog: Bool, report: Bool) async {
        busyCount += 1
        defer { busyCount -= 1 }
        guard let engine else { return }
        let entries = await Task.detached { catalog ? Lightroom.fromCatalog(path) : Lightroom.fromFolder(path) }.value
        await activeEditor?.commit()      // before, or its old values are saved over what comes in
        var (counts, log) = await Lightroom.apply(entries, using: engine)
        await editsChanged(photos)
        if catalog {
            let found = await Task.detached { Lightroom.collections(inCatalog: path) }.value
            let got = await Lightroom.applyCollections(found.collections, using: engine)
            if got.collections > 0 { counts["collections tagged"] = got.collections }
            if !found.smart.isEmpty { log.append("smart collections are saved searches and were not copied: " + found.smart.joined(separator: ", ")) }
            log += got.log
            await reload()
        }
        let summary = counts.filter { $0.value > 0 }.sorted { $0.key < $1.key }.map { "\($0.value) \($0.key)" }.joined(separator: ", ")
        if !report { for l in log { FileHandle.standardError.write(Data("drive: lightroom: \(l)\n".utf8)) } }
        guard report else { message = "Lightroom: " + (summary.isEmpty ? "nothing to import" : summary); return }
        let alert = NSAlert()
        alert.messageText = "Lightroom import"
        alert.informativeText = (summary.isEmpty ? "Nothing to import" : summary)
            + (log.isEmpty ? "" : "\n\n" + log.prefix(12).joined(separator: "\n") + (log.count > 12 ? "\n… and \(log.count - 12) more" : ""))
        alert.runModal()
    }

    /// Apply a Lightroom preset (.xmp or .lrtemplate) to photos: the settings Lighthouse has sliders for.
    func applyLightroomPreset(to photos: [Photo]) async {
        guard let engine, !photos.isEmpty else { message = "Select the photos to apply the preset to"; return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.message = "Choose a Lightroom preset (.xmp or .lrtemplate)"
        panel.allowedContentTypes = ["xmp", "lrtemplate"].compactMap { UTType(filenameExtension: $0) }
        guard panel.runModal() == .OK, let url = panel.url,
              let text = try? String(contentsOf: url, encoding: .utf8) else { return }
        let (name, crs) = Lightroom.parsePreset(text, filename: url.lastPathComponent)
        let (values, unmapped) = Lightroom.toValues(crs, keepNeutral: true)
        let curves = Lightroom.curveStack(crs)
        guard !values.isEmpty || !curves.isEmpty else { message = "That preset changes nothing Lighthouse has a slider for"; return }
        await activeEditor?.commit()      // before, or its old values are saved over the preset
        let kept = await keepEdits(photos)
        var refused: String?
        for p in photos {
            // each photo keeps what the preset does not mention, so each is read first
            guard let h = try? await engine.call("get_history", ["imgid": p.id]),
                  let history = try? h.decodeJSON() as? [[String: Any]] else { refused = "a photo's edit could not be read"; continue }
            let stack = curves + Lightroom.presetStack(history: history, values: values)
            let r = try? await engine.call("commit_edit", ["imgid": p.id, "stack": stack])
            if r == nil || r!.isError { refused = r?.text ?? "the engine did not answer" }
            await editsChanged([p])
        }
        if let refused { message = "Could not apply the preset: \(refused)"; return }
        sayUndoable("Applied \(name.isEmpty ? url.lastPathComponent : name) to \(photos.count) photo\(photos.count == 1 ? "" : "s")"
            + (unmapped.isEmpty ? "" : " (\(unmapped.count) setting\(unmapped.count == 1 ? " has" : "s have") no slider here)"), kept)
    }

    // MARK: - library health

    /// Report photos whose files are gone, and offer to point their folder at where it moved.
    /// Pick a backup, then replace the library with it and quit; the app is opened again afterwards.
    func restoreLibrary() async {
        busyCount += 1
        defer { busyCount -= 1 }
        guard let engine, let r = try? await engine.call("list_library_backups"),
              let info = try? r.decodeJSON() as? [String: Any], let library = info["library"] as? String,
              let backups = info["backups"] as? [[String: Any]], let newest = backups.first?["path"] as? String else {
            message = "There are no backups yet; one is made each day Lighthouse starts"; return
        }
        let panel = NSOpenPanel()
        panel.message = "Choose a library backup"
        panel.directoryURL = URL(fileURLWithPath: (newest as NSString).deletingLastPathComponent)
        panel.allowedContentTypes = [UTType(filenameExtension: "db")].compactMap { $0 }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let count: Int
        do { count = try LibraryRestore.check(url.path) } catch { alert = error.localizedDescription; return }
        let ask = NSAlert()
        ask.messageText = "Restore this backup?"
        ask.informativeText = "The library will go back to how it was in this backup (\(count) photos). Photos imported and edits made since then disappear from the catalog; the files themselves are not touched. The current library is kept beside the backups, and Lighthouse quits so you can open it again."
        ask.addButton(withTitle: "Restore and Quit")
        ask.addButton(withTitle: "Cancel")
        guard ask.runModal() == .alertFirstButtonReturn else { return }
        engine.close()
        do {
            let kept = try LibraryRestore.restore(library: library, backup: url.path)
            let done = NSAlert()
            done.messageText = "Library restored"
            done.informativeText = "The library you had is kept as \(kept). Open Lighthouse again to use the restored one."
            done.runModal()
            NSApp.terminate(nil)
        } catch { alert = error.localizedDescription }
    }

    func checkLibrary() async {
        busyCount += 1
        defer { busyCount -= 1 }
        guard let engine, let r = try? await engine.call("check_library"),
              let report = try? r.decodeJSON() as? [String: Any] else { message = "Could not check the library"; return }
        let missing = report["missing"] as? [[String: Any]] ?? []
        let database = report["database"] as? String ?? "unknown"
        if database != "ok" { message = "The library database reports a problem: \(database)"; return }
        guard let first = missing.first, let roll = first["film_roll"] as? Int else {
            message = "The library is healthy: \(report["images"] as? Int ?? 0) photos, none missing"; return
        }
        let count = missing.filter { ($0["film_roll"] as? Int) == roll }.count
        let folder = ((first["path"] as? String).map { URL(fileURLWithPath: $0).deletingLastPathComponent().path }) ?? ""
        let alert = NSAlert()
        alert.messageText = "\(missing.count) photo\(missing.count == 1 ? "" : "s") missing"
        alert.informativeText = "\(count) of them were in \(folder), which has moved or been deleted. If the folder moved, point Lighthouse at its new place."
        alert.addButton(withTitle: "Find the Folder…")
        alert.addButton(withTitle: "Close")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.message = "Where is the folder now?"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        if let res = try? await engine.call("relink_film_roll", ["film_roll": roll, "folder": url.path]) {
            if res.isError { message = res.text } else { message = "Relinked"; await reload() }
        }
    }

    // MARK: - rating and labels

    var showShortcuts = false
    private enum UndoStep {
        case marks([(photo: Photo, state: CullState)])
        case edits(KeptEdits)
    }
    private var undoSteps: [UndoStep] = []

    /// What several photos' edits were before a change to all of them.
    struct KeptEdits {
        let id = UUID(); let photos: [Photo]; let edits: [[String: Any]]
        /// What the change left, so that taking it back does not also take back what was done afterwards.
        var marks: Task<[Int: String], Never>? = nil
    }
    /// The change the message on screen offers to take back.
    private(set) var undoable: (message: String, kept: KeptEdits)?

    private func cullState(_ p: Photo) -> CullState { CullState(rating: p.rating, rejected: p.rejected, labels: p.labels, flagged: p.flagged) }

    /// Remember what a change is about to replace, for Ctrl+Z in the grid.
    private func rememberCull(_ photos: [Photo]) {
        remember(.marks(photos.map { ($0, cullState($0)) }))
    }

    private func remember(_ step: UndoStep) {
        undoSteps.append(step)
        if undoSteps.count > 50 { undoSteps.removeFirst(undoSteps.count - 50) }
    }

    /// Ask the engine to remember the edits of photos about to be changed. For `sayUndoable`, once they are.
    func keepEdits(_ photos: [Photo]) async -> KeptEdits? {
        guard let engine, let r = try? await engine.call("keep_history", ["imgids": photos.map(\.id)]), !r.isError,
              let edits = try? r.decodeJSON() as? [[String: Any]] else { return nil }
        return KeptEdits(photos: photos, edits: edits)
    }

    /// Say what was done to several photos at once, with a button that takes it back; ⌘Z in the grid does too.
    func sayUndoable(_ text: String, _ kept: KeptEdits?) {
        if var kept {
            let photos = kept.photos
            kept.marks = Task { await historyMarks(photos) }
            remember(.edits(kept))
            undoable = (text, kept)
        }
        message = text
    }

    /// Give the photos the edits they had before.
    func putBack(_ kept: KeptEdits) async {
        let before = undoSteps.count
        undoSteps.removeAll { if case .edits(let k) = $0 { return k.id == kept.id } else { return false } }
        guard let engine, undoSteps.count < before else { return }      // ⌘Z was quicker
        undoable = nil
        await activeEditor?.commit()
        busyCount += 1
        defer { busyCount -= 1 }
        var failed = false
        let then = await kept.marks?.value ?? [:]
        let now = await historyMarks(kept.photos)
        let since = Set(now.filter { then[$0.key] != nil && then[$0.key] != $0.value }.keys)
        let photos = kept.photos.filter { !since.contains($0.id) }
        let left = since.isEmpty ? "" : "\(since.count) edited since \(since.count == 1 ? "was left as it is" : "were left as they are")"
        for e in kept.edits where !since.contains(e["imgid"] as? Int ?? -1) {
            let r = try? await engine.call("reset_history", e)
            if r == nil || r!.isError { failed = true }
        }
        await editsChanged(photos)
        message = failed ? "Could not undo: the edits from before are gone"
            : photos.isEmpty ? "Nothing undone: \(left)"
            : "Undid the change to \(photos.count) photo\(photos.count == 1 ? "" : "s")\(left.isEmpty ? "" : "; \(left)")"
    }

    private func historyMarks(_ photos: [Photo]) async -> [Int: String] {
        guard let engine, let r = try? await engine.call("history_marks", ["imgids": photos.map(\.id)]), !r.isError,
              let marks = try? r.decodeJSON() as? [[String: Any]] else { return [:] }
        return Dictionary(marks.compactMap { m in (m["imgid"] as? Int).map { ($0, m["mark"] as? String ?? "") } },
                          uniquingKeysWith: { a, _ in a })
    }

    /// ⌘Z in the grid: put back the stars, flag, reject and labels the last change replaced.
    func undoCull() {
        guard let step = undoSteps.last else { message = "Nothing to undo"; return }
        guard case .marks(let entries) = step else {
            if case .edits(let kept) = step { Task { await putBack(kept) } }
            return
        }
        undoSteps.removeLast()
        let items = entries.map { (id: $0.photo.id, old: $0.state, now: cullState($0.photo)) }
        for e in entries { e.photo.rating = e.state.rating; e.photo.rejected = e.state.rejected; e.photo.labels = e.state.labels; e.photo.flagged = e.state.flagged }
        for c in CullUndo.calls(items) { tell(c.tool, c.args) }
    }

    func invertSelection() {
        selection = Set(photos.map(\.id)).subtracting(selection)
    }

    private func tell(_ tool: String, _ args: [String: Any]) {
        guard let engine else { return }
        Task { [weak self] in
            if let r = try? await engine.call(tool, args), r.isError { self?.message = r.text }
        }
    }

    /// Cull mode: the next undecided photo after the open one, worked out before a decision removes it from the list.
    private func cullNext(after decided: [Photo], deciding: Bool) -> Photo? {
        guard filter.undecided, deciding, let open = opened, decided.contains(open) else { return nil }
        let shown = self.photos
        guard let i = shown.firstIndex(of: open) else { return nil }
        return shown.dropFirst(i + 1).first { p in !decided.contains(p) }
    }

    private func advance(to next: Photo?, deciding: Bool) {
        guard filter.undecided, deciding, let open = opened, open.rating > 0 || open.rejected else { return }
        opened = next        // nil closes the editor when nothing is left
    }

    /// 0 to 5 stars. Setting stars also lifts a reject, as the engine does.
    func setRating(_ stars: Int, for photos: [Photo]) {
        guard !photos.isEmpty else { return }
        let next = cullNext(after: photos, deciding: stars > 0)
        rememberCull(photos)
        for p in photos { p.rating = stars; p.rejected = false }
        advance(to: next, deciding: stars > 0)
        tell("set_rating", ["imgids": photos.map(\.id), "rating": stars])
    }

    /// Reject, or give a rejected photo back its stars.
    func toggleReject(for photos: [Photo]) {
        guard !photos.isEmpty else { return }
        rememberCull(photos)
        if photos.allSatisfy(\.rejected) {
            for p in photos { p.rejected = false; tell("set_rating", ["imgids": [p.id], "rating": max(p.rating, 0)]) }
        } else {
            let todo = photos.filter { !$0.rejected }
            let next = cullNext(after: todo, deciding: true)
            for p in todo { p.rejected = true }
            advance(to: next, deciding: true)
            tell("set_rating", ["imgids": todo.map(\.id), "reject": true])
        }
    }

    static let flagTag = "Lighthouse|Flagged"
    var flaggedCount: Int { allPhotos.filter(\.flagged).count }

    /// Flag as a pick, or take the flag off when every one has it.
    func toggleFlag(for photos: [Photo]) {
        guard !photos.isEmpty else { return }
        let off = photos.allSatisfy(\.flagged)
        rememberCull(photos)
        for p in photos { p.flagged = !off }
        tell("tag_images", ["imgids": photos.map(\.id), "tags": [Self.flagTag], "remove": off])
    }

    func toggleLabel(_ color: String, for photos: [Photo]) {
        guard !photos.isEmpty else { return }
        // like Lightroom: if every photo has it, take it off; otherwise put it on the ones without
        let remove = photos.allSatisfy { $0.labels.contains(color) }
        let todo = photos.filter { $0.labels.contains(color) == remove }
        rememberCull(todo)
        for p in todo {
            if remove { p.labels.removeAll { $0 == color } } else { p.labels.append(color) }
        }
        tell("set_color_label", ["imgids": todo.map(\.id), "color": color, "toggle": true])
    }

    func clearLabels(for photos: [Photo]) {
        for color in labelColors { let with = photos.filter { $0.labels.contains(color) }
            if !with.isEmpty { toggleLabel(color, for: with) } }
    }

    // MARK: - presets and copied settings

    func loadPresets() async {
        guard let engine, let r = try? await engine.call("list_styles", ["limit": 2000]),
              let obj = try? r.decodeJSON() as? [String: Any],
              let styles = obj["styles"] as? [[String: Any]] else { return }
        presets = styles.compactMap { ($0["name"] as? String).map(Preset.init(name:)) }
    }

    func apply(_ preset: Preset, to photos: [Photo]) async {
        busyCount += 1
        defer { busyCount -= 1 }
        guard let engine, !photos.isEmpty else { return }
        let kept = await keepEdits(photos)
        let r = try? await engine.call("apply_style", ["name": preset.name, "imgids": photos.map(\.id)])
        if r?.isError == true { message = "Could not apply \(preset.title): \(r?.text ?? "")" }
        else { sayUndoable("Applied \(preset.title) to \(photos.count) photo\(photos.count == 1 ? "" : "s")", kept) }
        for p in photos { photoEdited(p) }
    }

    func savePreset(named name: String, from photo: Photo) async -> Bool {
        guard let engine else { return false }
        let r = try? await engine.call("save_style", ["name": name, "description": "", "imgid": photo.id])
        if r == nil || r!.isError { message = "Could not save the preset: \(r?.text ?? "engine error")"; return false }
        await loadPresets()
        message = "Saved preset \(name)"
        return true
    }

    func importPreset(_ url: URL) async {
        guard let engine else { return }
        _ = url.startAccessingSecurityScopedResource()
        defer { url.stopAccessingSecurityScopedResource() }
        let r = try? await engine.call("import_style", ["path": url.path])
        if r == nil || r!.isError { message = "Could not import \(url.lastPathComponent): \(r?.text ?? "")"; return }
        await loadPresets()
        message = "Imported \(url.lastPathComponent)"
    }

    /// Modules the engine adds on its own, or that belong to one photo; never copied.
    private static let notCopied: Set<String> = ["colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic",
                                                 "highlights", "finalscale", "dither", "temperature", "lens", "mask_manager", "lighthousefill"]

    /// Copy the edits of a photo as a stack, to paste onto others. Only simple
    /// scalar settings are carried over; use a preset for a complete copy.
    func copySettings(from photo: Photo) async {
        guard let engine, let r = try? await engine.call("get_history", ["imgid": photo.id]),
              let history = try? r.decodeJSON() as? [[String: Any]] else { return }
        // the red, green and blue tone curves live in an instance of their own (7)
        var last: [String: [String: Any]] = [:]
        for item in history {
            let instance = item["multi_priority"] as? Int ?? 0
            guard let op = item["operation"] as? String, !Self.notCopied.contains(op),
                  instance == 0 || (op == "rgbcurve" && instance == 7) else { continue }
            if (item["multi_name"] as? String)?.hasPrefix("_builtin") == true { continue }
            last["\(op) \(instance)"] = item
        }
        var stack: [[String: Any]] = []
        for (_, item) in last.sorted(by: { $0.key < $1.key }) {
            guard let op = item["operation"] as? String else { continue }
            var entry: [String: Any] = ["operation": op, "enabled": item["enabled"] as? Bool ?? true]
            // "partial": the module also holds points or shapes the fields do not carry. tone curves come as curves;
            // anything else of the sort (spot removal) is left out
            if item["partial"] as? Bool == true {
                guard let curves = item["curves"] as? [[String: Any]], !curves.isEmpty else { continue }
                entry["params"] = [String: Any]()
                entry["curve"] = curves
            } else {
                guard let fields = item["fields"] as? [String: Any],
                      fields.values.allSatisfy({ $0 is NSNumber || $0 is String }) else { continue }
                entry["params"] = fields
            }
            if let instance = item["multi_priority"] as? Int, instance != 0 {
                entry["multi_priority"] = instance
                entry["create"] = true
            }
            stack.append(entry)
        }
        clipboard = stack
        clipboardSource = photo.name
        message = stack.isEmpty ? "\(photo.name) has no edits to copy"
                                : "Copied \(stack.count) edit\(stack.count == 1 ? "" : "s") from \(photo.name)"
    }

    /// Paste the copied settings; `only` limits it to the modules of one develop section.
    func pasteSettings(to photos: [Photo], only section: DevSection? = nil, reload: Bool = true) async {
        busyCount += 1
        defer { busyCount -= 1 }
        guard let engine, var stack = clipboard, !stack.isEmpty, !photos.isEmpty else { return }
        if let section {
            let ops = Set(section.params.map(\.op))
            stack = stack.filter { ops.contains($0["operation"] as? String ?? "") }
            if stack.isEmpty { message = "The copied settings have nothing in \(section.title)"; return }
        }
        if reload { await activeEditor?.commit() }      // before, or its old values are saved over the paste
        let kept = await keepEdits(photos)
        var refused: String?
        for p in photos {
            let r = try? await engine.call("commit_edit", ["imgid": p.id, "stack": stack])
            if r == nil || r!.isError { refused = r?.text ?? "the engine did not answer" }
            if reload { await editsChanged([p]) } else { photoEdited(p) }
        }
        if let refused { message = "Could not paste: \(refused)"; return }
        sayUndoable("Pasted settings onto \(photos.count) photo\(photos.count == 1 ? "" : "s")", kept)
    }

    func resetEdits(of photos: [Photo]) async {
        busyCount += 1
        defer { busyCount -= 1 }
        guard let engine else { return }
        let kept = await keepEdits(photos)
        for p in photos {
            _ = try? await engine.call("reset_history", ["imgid": p.id])
            photoEdited(p)
        }
        sayUndoable("Reset the edits of \(photos.count) photo\(photos.count == 1 ? "" : "s")", kept)
    }

    // MARK: - export

    /// The exports on their way, for the bar at the bottom of the window.
    var exports: [ExportRun] = []
    /// The photos whose information sheet is up.
    var infoRequest: InfoRequest?

    /// Start an export and return at once: the window stays usable while it runs.
    func startExport(_ photos: [Photo], options: ExportOptions) {
        rememberExport(options)
        Task { await export(photos, options: options) }
    }

    /// One photo per request, so a preview or a list the user asks for in between is answered after
    /// the photo being exported, not after the whole batch.
    func export(_ photos: [Photo], options: ExportOptions) async {
        guard let engine else { return }
        let run = ExportRun(total: photos.count, folder: options.folder)
        exports.append(run)
        for (i, photo) in photos.enumerated() {
            guard let at = exports.firstIndex(where: { $0.id == run.id }), !exports[at].isOver else { break }
            var args = exportArguments(imgids: [photo.id], folder: options.folder.path, format: options.format,
                                       quality: options.format.isLossy ? options.quality : nil,
                                       longEdge: options.longEdge, stripMetadata: options.stripMetadata)
            options.add(to: &args)
            args["sequence"] = i + 1
            var failure: String?
            do {
                let r = try await engine.call("export_images", args)
                let info = r.isError ? nil : try r.decodeJSON() as? [String: Any]
                if info?["exported"] as? Int == nil { failure = r.text }
            } catch {
                failure = error.localizedDescription
            }
            guard let now = exports.firstIndex(where: { $0.id == run.id }) else { return }
            if let failure { exports[now].wentWrong(failure) } else { exports[now].exported() }
        }
        guard let at = exports.firstIndex(where: { $0.id == run.id }) else { return }
        let said = exports.remove(at: at).summary
        lastExportFolder = said.anyDone ? options.folder : nil
        message = said.text
    }

    /// Stop after the photo being exported; the ones already exported stay.
    func stopExports() {
        for i in exports.indices { exports[i].cancelled = true }
    }
    var lastExportFolder: URL?
}

/// Fetches thumbnails a few at a time, most recently shown first.
///
/// The engine makes up to four at once, so four requests are kept outstanding. Firing one per cell as the grid
/// scrolls would make it render pictures already scrolled past, so a cell that is no longer visible is skipped.
/// Same design as ThumbLoader in the Linux client.
@MainActor
final class ThumbnailLoader {
    private var stack: [Photo] = []
    private var running = 0
    private static let workers = 4
    private let engine: () -> Engine?

    init(engine: @escaping () -> Engine?) { self.engine = engine }

    /// Thumbnails are still being fetched.
    var isBusy: Bool { running > 0 }

    /// A cell with this photo has come on screen, or gone from it.
    func appeared(_ photo: Photo) { photo.cells += 1; want(photo) }
    func disappeared(_ photo: Photo) { photo.cells = max(0, photo.cells - 1) }

    func want(_ photo: Photo) {
        guard photo.thumbnail == nil || photo.thumbnailStale, !photo.queued else { return }
        photo.queued = true
        stack.append(photo)
        while running < Self.workers && running < stack.count {
            running += 1
            Task { await run() }
        }
    }

    private func run() async {
        while let photo = stack.popLast() {
            photo.queued = false
            guard photo.wanted, photo.thumbnail == nil || photo.thumbnailStale, let engine = engine() else { continue }
            let edits = photo.edits
            if let r = try? await engine.call("thumbnail", ["imgid": photo.id, "size": 400]),
               let data = r.imageData,
               let image = await Task.detached(operation: { EditorModel.decode(data) }).value {
                photo.thumbnail = image
                photo.thumbnailStale = photo.edits != edits      // edited while this one was made
                if photo.thumbnailStale, !photo.queued { photo.queued = true; stack.append(photo) }
            } else if photo.thumbnailTries < 2 {
                // a render can fail while the engine is busy with an edit: try again before giving up
                photo.thumbnailTries += 1
                photo.queued = true
                stack.insert(photo, at: 0)
            } else if photo.wanted, photo.thumbnail == nil {
                photo.thumbnailFailed = true
            }
        }
        running -= 1
    }
}

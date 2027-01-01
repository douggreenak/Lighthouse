import ImageIO
import AppKit
import LighthouseCore
import Observation
import SwiftUI

/// One slider's value, observable on its own.
@Observable final class ValueCell {
    var value: Double
    init(_ value: Double) { self.value = value }
}

/// State of the viewer: slider values, the picture on screen, and saving.
@MainActor @Observable
final class EditorModel {
    let photo: Photo
    private let engine: Engine
    private let library: LibraryModel

    /// The slider values. They are not observed as one thing: a dictionary that is observed makes every view that read any entry
    /// of it redraw when one entry changes, so dragging a slider redrew all of the panel. Each slider watches its own `cell`.
    @ObservationIgnored var values = Develop.neutralValues() { didSet { publishValues(old: oldValue) } }
    @ObservationIgnored private var cells: [String: ValueCell] = [:]

    /// The observable value of one slider; reading it makes a view depend on that slider alone.
    func cell(_ key: String) -> ValueCell {
        if let c = cells[key] { return c }
        let c = ValueCell(values[key] ?? 0)
        cells[key] = c
        return c
    }

    private func publishValues(old: [String: Double]) {
        for (k, v) in values where old[k] != v {
            let c = cell(k)
            if c.value != v { c.value = v }
        }
    }
    /// For measuring: how long after this viewer opened a picture that is not the thumbnail was first on screen.
    @ObservationIgnored let opened = ContinuousClock.now
    @ObservationIgnored var firstPictureMs: Double?
    @ObservationIgnored var loadStartMs = 0.0
    @ObservationIgnored var viewCallMs = 0.0
    var image: NSImage? {
        didSet {
            pushPicture()
            // LIGHTHOUSE_TRACE_IMAGE=<file>: what the viewer showed and when (for chasing a picture that changes quality)
            guard let path = Self.tracePath, let img = image,
                  let rep = img.representations.first else { return }
            var line = String(format: "%.3f %@ pixels %dx%d points %dx%d\n", Date().timeIntervalSince1970, traceNote, rep.pixelsWide, rep.pixelsHigh, Int(img.size.width), Int(img.size.height))
            if traceNote.isEmpty { line += Thread.callStackSymbols.prefix(7).joined(separator: "\n") + "\n" }
            if let h = FileHandle(forWritingAtPath: path) { h.seekToEndOfFile(); h.write(Data(line.utf8)); try? h.close() }
            else { try? Data(line.utf8).write(to: URL(fileURLWithPath: path)) }
        }
    }
    @ObservationIgnored var traceNote = ""
    private static let tracePath = ProcessInfo.processInfo.environment["LIGHTHOUSE_TRACE_IMAGE"]
    var before: NSImage? { didSet { pushPicture() } }
    /// The photo with the preset under the pointer, while the list of presets is open.
    var tryImage: NSImage? { didSet { if tryImage !== oldValue { pushPicture() } } }
    @ObservationIgnored private var trying: Preset?
    @ObservationIgnored private var tryBusy = false
    var showBefore = false {
        didSet {
            if showBefore { comparing = false; Task { await loadBefore() } } else if !comparing { before = nil }   // the framing may change
            pushPicture()
        }
    }
    /// Before and after side by side: the original left of a line that can be dragged.
    var comparing = false {
        didSet {
            guard comparing != oldValue else { return }
            if comparing { showBefore = false; zoom100 = false; Task { await loadBefore() } } else if !showBefore { before = nil }
        }
    }
    var compareAt = 0.5        // where the line is, as a fraction of the photo's width

    /// The picture on screen goes straight to a layer (see `PictureLayer`), not through SwiftUI: a picture arrives many times a
    /// second while a slider moves, and having SwiftUI diff and redraw its views for each one is what made the interface stutter.
    @ObservationIgnored var pictureSink: ((NSImage?) -> Void)?
    /// The shape of the picture, for laying out what goes over it. It changes only when the shape does, not with each picture.
    var displayedAspect = CGSize.zero
    private func pushPicture() {
        let img = displayed
        if let img, img.size.width > 0, img.size.height > 0 {
            let a = displayedAspect
            if a.width <= 0 || a.height <= 0 || abs(img.size.width / img.size.height - a.width / a.height) > 0.002 { displayedAspect = img.size }
        }
        pictureSink?(img)
    }

    @ObservationIgnored private var lastFitArea: CGSize?
    /// The zoom at which the whole photo fits the area given: screen pixels per photo pixel, so 1 is 100%.
    func updateFit(_ area: CGSize) {
        lastFitArea = area
        let a = displayedAspect
        guard a.width > 0, a.height > 0 else { return }
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        let edge = photoEdge
        let k = edge > 0 ? edge / Double(max(a.width, a.height)) : 1   // from the picture's pixels to the photo's
        fitLevel = min((area.width - 24) / (a.width * k / scale), (area.height - 24) / (a.height * k / scale))
    }
    var histogram: Histogram?
    var clipping: NSImage?
    /// What the engine says the photo has at 100%, turned, cropped and straightened; the file's own size until then.
    private(set) var ownSize: CGSize? { didSet { if ownSize != oldValue, let a = lastFitArea { updateFit(a) } } }
    var photoEdge: Double {
        if let s = ownSize { return Double(max(s.width, s.height)) }
        return Double(max(info?.width ?? 0, info?.height ?? 0))
    }

    // MARK: the part in view, while zoomed

    /// Where the photo lies in the zoomed viewport, for what is drawn over it.
    private(set) var zoomedRect = CGRect.zero
    @ObservationIgnored private var zoomedView = CGSize.zero
    /// Hands the zoomed view the part in view: the picture, its place, and whether single pixels should show.
    @ObservationIgnored var partSink: ((CGImage?, [Int], Bool) -> Void)?
    @ObservationIgnored var panSink: ((CGFloat, CGFloat) -> Void)?
    @ObservationIgnored private var part: (place: [Int], madeFrom: NSArray)?
    @ObservationIgnored private var wholeFrom: NSArray?       // the edits the whole picture on screen shows
    @ObservationIgnored private var partsInFlight = 0
    @ObservationIgnored private var viewCheck: Task<Void, Never>?
    @ObservationIgnored private var wholeTask: Task<Void, Never>?
    @ObservationIgnored private var softParts = false         // this computer is too slow for full-sharpness drafts

    func zoomMoved(_ rect: CGRect, viewport: CGSize) {
        guard zoom100, rect.width > 0 else { return }
        if rect != zoomedRect { zoomedRect = rect }
        zoomedView = viewport
        checkViewSoon()
    }

    /// Scroll the zoomed photo when a tool lies over it; true when it did.
    func panZoomed(_ dx: CGFloat, _ dy: CGFloat) -> Bool {
        guard zoom100, placingSpots || pickingWhite || pickingSubject || pickRange != nil || shownMask?.kind == .brush else { return false }
        panSink?(dx, dy)
        return true
    }

    private var wantsPart: Bool {
        zoom100 && image != nil && zoomedRect.width > 0 && photoEdge * zoomLevel > Double(fitSize) * 1.05
    }

    /// Panned or zoomed: soon after, draw what came into view, one at a time.
    private func checkViewSoon() {
        guard viewCheck == nil else { return }
        viewCheck = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(50))
            guard let self else { return }
            self.viewCheck = nil
            if self.partsInFlight == 0, self.wantsPart, !self.partIsCurrent { self.requestPreview() }
        }
    }

    private var partSize: Int { max(1, Int((photoEdge * min(1, zoomLevel)).rounded())) }

    private var madeFrom: NSArray { [shownStack as NSArray, showClipping, showDust, proofProfile, proofWarn] as NSArray }

    /// All that is in view is drawn, as sharp as this zoom shows it and with the edits as they are now.
    private var partIsCurrent: Bool {
        guard let want = ZoomMath.partInView(zoomedRect, view: zoomedView, margin: 0) else { return true }
        guard let part else { return false }
        return ZoomMath.covers(part.place, want) && Double(max(part.place[4], part.place[5])) >= Double(partSize) * 0.98
            && part.madeFrom.isEqual(madeFrom)
    }

    private func dropPart() {
        part = nil
        partSink?(nil, [], false)
    }

    var showClipping = false { didSet { Task { await updateClipping() }; if showClipping { requestPreview() } } }
    var info: PhotoInfo? { didSet { if let a = lastFitArea { updateFit(a) } } }
    var zoom100 = false { didSet { if zoom100 != oldValue { if zoom100 { zoomLevel = 1; Task { await sharpenBefore() }; if zoomAnchor == nil { zoomAnchor = ZoomAnchor() } } else { zoomAnchor = nil; dropPart(); zoomedRect = .zero; requestPreview() } } } }
    /// While zoomed: screen pixels per photo pixel, 1 is 100%, up to `maxZoom` (1600%).
    var zoomLevel = 1.0
    /// Where the next zoom is aimed (set just before `zoomBy`, used and cleared by the scroll view).
    @ObservationIgnored var zoomAnchor: ZoomAnchor?
    var zoomAimed = 0        // counted up to have the zoomed view drawn again, once it can be aimed
    /// Asks the zoomed scroll view which part of the photo (0...1) lies under a point of the viewport.
    @ObservationIgnored var zoomProbe: ((CGPoint?) -> (Double, Double)?)?

    /// The part of the photo under `p` (from the canvas's top-left corner): from the scroll view when zoomed in, else
    /// from where the fitted picture sits in the canvas (12 points of padding).
    func photoFraction(at p: CGPoint, viewport: CGSize) -> (Double, Double)? {
        if zoom100 { return zoomProbe?(p) }
        let a = displayedAspect
        guard a.width > 0, a.height > 0, viewport.width > 24, viewport.height > 24 else { return nil }
        let room = CGSize(width: viewport.width - 24, height: viewport.height - 24)
        let s = min(room.width / a.width, room.height / a.height)
        let w = a.width * s, h = a.height * s
        let x0 = (viewport.width - w) / 2, y0 = (viewport.height - h) / 2
        return (min(max(Double((p.x - x0) / w), 0), 1), min(max(Double((p.y - y0) / h), 0), 1))
    }
    /// A double click on the fitted photo: 100% with the clicked point in the middle.
    func zoomIn(at p: CGPoint) {
        if let area = lastFitArea, let f = photoFraction(at: p, viewport: area) { zoomAnchor = ZoomAnchor(fx: f.0, fy: f.1) }
        zoom100 = true
    }
    var fitLevel = 1.0            // the zoom at which the whole photo fits the window; set by the view
    static let maxZoom = 16.0
    /// The longest preview the engine makes.
    static let maxPreview = 8192

    /// The size of the picture kept on disk for opening and flipping: one size for every photo, so a neighbour
    /// fetched in the background is the very file the viewer asks for when it gets there.
    static var viewSize: Int {
        let px = (NSScreen.main?.frame.width ?? 1280) * (NSScreen.main?.backingScaleFactor ?? 2)
        return max(1600, min(2560, Int(px)))
    }

    /// The preview's long edge when the whole photo is shown: as many pixels as the screen gives it
    /// (a Retina screen has twice the window's size in points), never more than the photo has.
    private var fitSize: Int {
        let edge = max(info?.width ?? 0, info?.height ?? 0)
        // never fewer pixels than the picture shown first (the screen-size view), or the sharp one would look like a step
        // down. The photo's size is not known until its metadata has arrived, which is after the first preview is asked for
        // (asking for 1600 then made the sharp picture softer than the view it replaced)
        var want = Self.viewSize
        if edge > 0, fitLevel != 1.0 {      // 1.0 is what it is before the view has measured
            want = max(want, Int(fitLevel * Double(edge) * (NSScreen.main?.backingScaleFactor ?? 2)))
        }
        return min(want, edge > 0 ? edge : Self.maxPreview, Self.maxPreview)
    }

    /// Zoom by `steps` notches of 1.25x. Below the fit size it goes back to Fit.
    func zoomBy(_ steps: Double) {
        if zoom100, zoomAnchor == nil, let f = zoomProbe?(nil) { zoomAnchor = ZoomAnchor(fx: f.0, fy: f.1) }     // no pointer: the middle stays
        let target = ZoomMath.next(from: zoom100 ? zoomLevel : fitLevel, steps: steps, fit: fitLevel, limit: Self.maxZoom)
        if target == nil { zoom100 = false; return }
        if !zoom100 {
            guard steps > 0 else { return }
            zoom100 = true
            zoomLevel = fitLevel
        }
        withAnimation(.easeOut(duration: 0.18)) { zoomLevel = target! }
    }
    var busy = false
    /// Slower jobs (auto, presets, the subject model) in flight: the spinner over the picture shows for them too.
    var working = 0
    var status = "" { didSet { fadeStatus() } }

    @ObservationIgnored private var statusFade: Task<Void, Never>?
    /// A message goes away by itself after a while, unless it says what to click and is still waiting for that.
    private func fadeStatus() {
        statusFade?.cancel()
        guard !status.isEmpty else { return }
        statusFade = Task { [weak self] in
            repeat { try? await Task.sleep(for: .seconds(6)) }
            while !Task.isCancelled && self?.waiting == true
            if !Task.isCancelled { self?.status = "" }
        }
    }
    private var waiting: Bool { pickingWhite || pickingSubject || pickRange != nil || busyWithSubject || working > 0 }
    var undoCount = 0
    /// The combined curve, then red, green and blue; `curve` is the one on screen.
    var curves = [ToneCurve(), ToneCurve(), ToneCurve(), ToneCurve()]
    var channel = 0
    private var channelsActive = false
    var curve: ToneCurve {
        get { curves[channel] }
        set { curves[channel] = newValue; if loaded { dirtyOps.insert("rgbcurve") } }
    }
    private func curveEntries() -> [[String: Any]] {
        var list = [[String: Any]]()
        if let linked = curves[0].entry() { list.append(linked) }
        if let chans = ToneCurve.channelsEntry(Array(curves[1...]), wasActive: channelsActive) { list.append(chans) }
        return list
    }
    var locals: [LocalAdjustment] = []     // gradient and radial adjustments
    var spotSet = SpotSet()                // spot removal: heal and clone circles
    var proofProfile = "" { didSet { requestPreview() } }     // soft proofing with this ICC profile; empty is off
    var proofWarn = false { didSet { requestPreview() } }     // gray out what the profile cannot print
    var proofProfiles: [(name: String, path: String)] = []
    func loadProofProfiles() async {
        guard proofProfiles.isEmpty, let r = try? await engine.call("list_proof_profiles"),
              let list = (try? r.decodeJSON()) as? [[String: Any]] else { return }
        proofProfiles = list.compactMap { p in
            guard let name = p["name"] as? String, let path = p["path"] as? String else { return nil }
            return (name, path)
        }
    }
    var showDust = false { didSet { requestPreview() } }     // previews show fine detail alone, so sensor dust stands out
    var healing = false { didSet { if !healing { setRemoving(false) } } }    // the Heal tool is open: its circles are over the photo
    var placingSpots = false { didSet { if placingSpots { comparing = false; setRemoving(false) } } }    // a click or drag on the photo places spots
    var selectedLocal: Int? { didSet { sendMask() } }     // the one whose mask is drawn on the picture (its k)
    var shownMask: LocalAdjustment? {
        if var brush = removalBrush, !cropping {
            brush.brushSize = spotSet.radius          // the spot size is the brush's
            return brush
        }
        guard masking, !cropping, !placingSpots, let k = selectedLocal else { return nil }
        guard let a = locals.first(where: { $0.k == k && !$0.removed && !$0.kind.isRange }) else { return nil }   // a range has no outline to draw
        if erasingLocal == k && a.erasable { return a.erasing }
        return a.parts.first { $0.id == shownPart }?.shape ?? a
    }
    var peekingMask = false                // the red is away while a slider is moved, to show what the slider does
    @ObservationIgnored var maskSliderHeld = false
    @ObservationIgnored private var peek: Task<Void, Never>?
    /// Take the red off the photo until no slider has moved for a moment and none is held.
    func peekMask() {
        peekingMask = true
        peek?.cancel()
        peek = Task { [weak self] in
            repeat {
                try? await Task.sleep(for: .milliseconds(700))
                if Task.isCancelled { return }
            } while self?.maskSliderHeld == true
            self?.peekingMask = false
        }
    }
    var shownPart: Int?                    // the shape combined with the selected mask that is drawn instead (its id)
    var masking = false { didSet { sendMask() } }          // the Masking tool is open
    var erasingLocal: Int?                 // the mask (its k) the brush is taking parts out of
    /// What a drag on the photo made of the shown mask: the mask itself, its eraser, or a shape combined with it.
    func keepShown(_ moved: LocalAdjustment) {
        if removing { removalBrush = moved; return }
        editLocal(moved.k) {
            if erasingLocal == moved.k && $0.erasable { $0.eraser = [moved] }
            else if let i = $0.parts.firstIndex(where: { $0.id == shownPart }) { $0.parts[i].shape = moved }
            else { $0 = moved }
        }
    }
    /// Draw another mask on the photo, or a shape combined with it.
    func show(_ k: Int, part: Int? = nil) {
        guard selectedLocal != k || shownPart != part || erasingLocal != nil else { return }
        selectedLocal = k
        shownPart = part
        erasingLocal = nil
    }
    @ObservationIgnored private var combineInto: (k: Int, op: LocalAdjustment.Op)?     // what the next selection is for
    func combine(_ k: Int, _ op: LocalAdjustment.Op, _ shape: LocalAdjustment) {
        var id: Int?
        editLocal(k) { id = $0.combine(op, shape) }
        if let id { show(k, part: id) }
    }
    func combine(_ k: Int, _ op: LocalAdjustment.Op, find what: String) {
        startSubject(what)
        combineInto = (k, op)
    }
    func duplicateLocal(_ k: Int) {
        guard let made = locals.first(where: { $0.k == k })?.duplicate(among: locals) else { return }
        checkpointExtras()
        locals.put(made)
        show(made.k)
        changed()
    }
    var redoCount = 0

    /// One undo step: the slider values before it and, for a preset, which one and how long the history was.
    /// What the engine needs to bring back the edits a reset took away.
    struct Snapshot { var id: Int, historyEnd: Int }
    /// A move through the history, or back to a saved version: what to send again for redo.
    struct Move { var action: String, end = 0, name: String? = nil }
    struct UndoStep { var values: [String: Double]; var preset: (name: String, nBefore: Int)?; var reset: Snapshot? = nil; var move: Move? = nil; var swap: Snapshot? = nil; var tablet = false; var extras: Extras }
    /// The parts of an edit that are not sliders: curves, masks and spots.
    struct Extras: Equatable { var curves: [ToneCurve], locals: [LocalAdjustment], spots: [Spot], selected: Int? }
    private var extras: Extras { Extras(curves: curves, locals: locals, spots: spotSet.spots, selected: selectedLocal) }

    /// Put back curves, masks and spots. What was added since is kept as removed, so the next save switches it off.
    private func restore(_ e: Extras) {
        let now = Dictionary(locals.map { ($0.k, $0) }, uniquingKeysWith: { _, b in b })
        for i in curves.indices {
            let on = curves[i].active
            curves[i] = e.curves[i]
            curves[i].active = on
        }
        var back = e.locals
        for i in back.indices { if let live = now[back[i].k] { back[i].activeOps = live.activeOps } }
        let kept = Set(back.map(\.k))
        for var gone in locals where !kept.contains(gone.k) { gone.removed = true; back.append(gone) }
        locals = back
        spotSet.spots = e.spots
        spotSet.selected = nil
        selectedLocal = e.selected
        if !locals.contains(where: { $0.k == selectedLocal && $0.parts.contains { $0.id == shownPart } }) { shownPart = nil }
        extrasStep = nil
    }

    @ObservationIgnored private var extrasStep: ContinuousClock.Instant?     // when the open undo step last grew

    /// Before a curve, mask or spot changes: a step for Undo. Changes that follow at once, or in the same drag, join it.
    private func checkpointExtras() {
        let now = ContinuousClock.now
        if let last = extrasStep, maskDragging || now - last < .milliseconds(700) { extrasStep = now; return }
        checkpoint()
        extrasStep = now
    }

    /// The masks when Masking was opened, for its Cancel.
    @ObservationIgnored private var maskStart: (extras: Extras, steps: Int)?
    func beginMasking() { extrasStep = nil; maskStart = (extras, undoStack.count) }
    func cancelMasking() {
        guard let start = maskStart else { return }
        maskStart = nil
        undoStack.removeLast(max(0, undoStack.count - start.steps))
        redoStack.removeAll(); sync()
        restore(start.extras)
        changed()
    }

    @ObservationIgnored private var undoStack: [UndoStep] = []
    @ObservationIgnored private var redoStack: [UndoStep] = []
    @ObservationIgnored private var activeOps = Set<String>()
    @ObservationIgnored private var loaded = false
    @ObservationIgnored private var seq = 0
    @ObservationIgnored private var shown = 0
    @ObservationIgnored private var commitTask: Task<Void, Never>?
    @ObservationIgnored private var dirtyOps: Set<String> = []   // modules changed since the last save, for auto sync
    @ObservationIgnored private var lastData: Data?

    init(photo: Photo, engine: Engine, library: LibraryModel) {
        self.photo = photo
        self.engine = engine
        self.library = library
        if let seen = library.seenPictures.object(forKey: photo.id as NSNumber) {
            self.image = seen
            sharpShown = true
        } else {
            self.image = photo.thumbnail
        }
    }

    /// What the viewer shows: the edit, or the original while comparing.
    var displayed: NSImage? { tryImage ?? (showBefore ? (before ?? image) : image) }

    // MARK: - loading

    var isLoaded: Bool { loaded }

    /// Wait for edits and any preset revert to reach the engine (the driving options screenshot after this).
    func settle() async {
        try? await Task.sleep(nanoseconds: 1_500_000_000)
        await commit()
    }

    /// A photo made by a merge has its settings behind a toolbar button, to change them and make the merge again.
    var isMerged = false

    /// The picture is different on the disk now (a merge made again): draw it again.
    func reloadPicture() { Task { await reloadFromHistory(settle: true) } }

    func load() async {
        library.editor = self
        if sharpShown, let seen = image?.cgImage(forProposedRect: nil, context: nil, hints: nil) {
            firstHistogram { Histogram.from(cgImage: seen) }
        }
        if let r = try? await engine.call("get_merge", ["imgid": photo.id]), !r.isError { isMerged = true }
        // the camera's own stored preview: there at once even for a big raw, until the saved picture or the render arrives
        Task { [weak self] in await self?.quickLook() }
        let t0 = ContinuousClock.now
        func ms(_ d: Duration) -> Double { Double(d.components.seconds) * 1000 + Double(d.components.attoseconds) / 1e15 }
        loadStartMs = ms(t0 - opened)
        defer { _ = t0 }
        // the saved picture first: it is a file read when this photo has been seen (or fetched as a neighbour) before
        let viewStart = ContinuousClock.now
        // (not asked for when this photo's picture is already on screen from the last visit)
        let viewResult = sharpShown ? nil : try? await engine.call("view", ["imgid": photo.id, "size": Self.viewSize])
        viewCallMs = ms(ContinuousClock.now - viewStart)
        if let r = viewResult, let data = r.imageData,
           shown == 0, let img = await Task.detached(operation: { EditorModel.decode(data) }).value, shown == 0 {
            traceNote = "view"
            sharpShown = true
            image = img
            noteFirstPicture()
            firstHistogram { Histogram.from(imageData: data) }
        }
        await reloadFromHistory(settle: true)
        if let r = try? await engine.call("get_metadata", ["imgid": photo.id]),
           let json = try? r.decodeJSON() as? [String: Any] {
            info = PhotoInfo.parse(json)
        }
    }

    /// A sharper picture than the grid's thumbnail is on screen (the saved picture or a render): the stand-in is not wanted.
    @ObservationIgnored private var sharpShown = false

    private func quickLook() async {
        guard let r = try? await engine.call("thumbnail", ["imgid": photo.id, "size": Self.viewSize, "quick": true]),
              !r.isError, !r.cancelled, let data = r.imageData, !sharpShown, shown == 0,
              let img = await Task.detached(operation: { EditorModel.decode(data) }).value, !sharpShown, shown == 0 else { return }
        traceNote = "quick"
        image = img
        noteFirstPicture()
        firstHistogram { Histogram.from(imageData: data) }
    }

    /// The histogram of the picture that is there first, until the one of the render: the box would stay empty for as long.
    private func firstHistogram(_ make: @escaping @Sendable () -> Histogram?) {
        Task { [weak self] in
            let h = await Task.detached(operation: make).value
            if let self, self.shown == 0, let h { self.histogram = h }
        }
    }

    /// Read the sliders back from the image's history (after a preset, a paste or a reset).
    func reloadFromHistory(settle: Bool = false) async {
        if let r = try? await engine.call("get_history", ["imgid": photo.id]),
           let history = try? r.decodeJSON() as? [[String: Any]] {
            values = Develop.values(fromHistory: history)
            liveSent = values
            locals = LocalAdjustment.from(history: history)
            let (algo, radius) = (spotSet.algo, spotSet.radius)
            spotSet = SpotSet.from(history: history)
            spotSet.algo = algo; spotSet.radius = radius
            selectedLocal = locals.first { !$0.removed }?.k
            let chans = ToneCurve.channels(fromHistory: history)
            curves = [ToneCurve.from(history: history), chans[0], chans[1], chans[2]]
            channelsActive = chans.contains { !$0.isIdentity }
            activeOps = Set(history.compactMap {
                ($0["enabled"] as? Bool == true && ($0["multi_priority"] as? Int ?? 0) == 0)
                    ? $0["operation"] as? String : nil })
        }
        loaded = true
        sendMask()
        let waiting = tabletWaiting
        tabletWaiting = []
        for change in waiting { applyLive(change) }
        // building the kept pipeline for a photo takes the engine half a second or more, and it can only do one thing
        // at a time: a person flipping through the photos should not have each one start that and make the next wait.
        // This task ends when the viewer goes away, so a photo flipped past in this time never builds one.
        if settle, firstPictureMs != nil {
            try? await Task.sleep(for: .milliseconds(350))
            if Task.isCancelled { return }
        }
        requestPreview()
        library.prefetchViews(around: photo)
    }

    // MARK: - editing

    // MARK: - how strongly a preset applies

    /// Set after a preset that moved sliders: each one's value without the preset and with all of it.
    private(set) var amountEnds: [String: (without: Double, full: Double)] = [:]
    var presetAmount = 100.0

    private func offerAmount(before: [String: Double]) {
        var ends: [String: (without: Double, full: Double)] = [:]
        for (key, full) in values where before[key] != nil && before[key] != full
            && !["ashift.", "crop.", "clipping.", "flip."].contains(where: { key.hasPrefix($0) }) {
            ends[key] = (before[key]!, full)
        }
        presetAmount = 100
        amountEnds = ends
    }

    func endAmount() { if !amountEnds.isEmpty { amountEnds = [:] } }

    /// The preset's slider changes at `percent` of what it asked for, 0 to 200.
    func setAmount(_ percent: Double) {
        presetAmount = percent
        guard loaded, !amountEnds.isEmpty else { return }
        var next = values
        for (key, end) in amountEnds {
            var v = end.without + (end.full - end.without) * percent / 100
            if let p = Develop.param(key) { v = min(max(v, p.lo), p.hi) }
            next[key] = v
            dirtyOps.insert(String(key.prefix { $0 != "." }))
        }
        values = next
        changed()
    }

    /// Remember the values before a change, so Undo can come back to them.
    func checkpoint() {
        endAmount()
        extrasStep = nil
        let now = extras
        if undoStack.last.map({ $0.preset != nil || $0.reset != nil || $0.swap != nil || $0.values != values || $0.extras != now }) ?? true {
            undoStack.append(UndoStep(values: values, preset: nil, extras: now))
            if undoStack.count > 200 { undoStack.removeFirst() }
        }
        redoStack.removeAll()
        sync()
    }

    private func sync() { undoCount = undoStack.count; redoCount = redoStack.count }

    /// Black and white is all the color taken out; the HSL luminance sliders are then the mix.
    func toggleBlackAndWhite() {
        let key = "colorbalancergb.saturation_global"
        set(key, to: values[key] == -100 ? 0 : -100)
    }

    /// The photo is being turned: the picture shows lines to level the horizon against until the angle is left alone.
    private(set) var straightening = false
    @ObservationIgnored private var straightenTask: Task<Void, Never>?

    private func straighten() {
        straightening = true
        straightenTask?.cancel()
        straightenTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            if !Task.isCancelled { self?.straightening = false }
        }
    }

    func set(_ key: String, to value: Double) {
        let old = values[key] ?? Develop.param(key)?.neutral ?? 0
        if key == "ashift.rotation" && old != value && loaded { straighten() }
        values[key] = value
        if loaded { dirtyOps.insert(String(key.prefix { $0 != "." })) }
        guard loaded else { return }
        changed()
    }

    // a slider in motion changes many times per frame. The first change goes straight in; the rest
    // are held and applied together every 16 ms, so the editor does one round of work per interval
    @ObservationIgnored private var heldValues: [String: Double] = [:]
    @ObservationIgnored private var coolDown: Task<Void, Never>?

    func setWhileDragging(_ key: String, to value: Double) {
        if key == "ashift.rotation" && loaded { straighten() }
        if coolDown == nil { set(key, to: value); startCoolDown() } else { heldValues[key] = value }
    }

    /// The slider was let go: apply what is held now.
    func finishDragging() {
        coolDown?.cancel()
        coolDown = nil
        applyHeld()
    }

    private func startCoolDown() {
        coolDown = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(16))
            guard let self, !Task.isCancelled else { return }
            self.coolDown = nil
            if !self.heldValues.isEmpty { self.applyHeld(); self.startCoolDown() }
        }
    }

    private func applyHeld() {
        let held = heldValues
        heldValues = [:]
        for (k, v) in held { set(k, to: v) }
    }

    func reset(_ section: DevSection) {
        checkpoint()
        for p in section.params { values[p.key] = p.neutral }
        changed()
    }

    /// Set the basic tone sliders to what the engine recommends for this photo (it looks at the picture as imported, so
    /// pressing it again gives the same result). One undo step.
    func autoAdjust() async {
        working += 1
        defer { working -= 1 }
        guard let r = try? await engine.call("auto_settings", ["imgid": photo.id]), !r.isError,
              let json = try? r.decodeJSON() as? [String: Any], let vals = json["values"] as? [String: Double] else {
            status = "Auto could not read this photo"
            return
        }
        if json["good"] as? Bool == true {
            status = "This photo already looks good, so Auto left it alone"
            return
        }
        checkpoint()
        for (k, v) in vals {
            values[k] = v
            dirtyOps.insert(String(k.prefix { $0 != "." }))
        }
        changed()
    }

    // the next click on the photo sets the white balance so that the spot comes out grey
    var pickingWhite = false {
        didSet {
            guard pickingWhite, !oldValue else { return }
            comparing = false
            cropping = false
            zoom100 = false
            status = "Click something in the photo that should be gray or white"
        }
    }

    func pickWhiteBalance(_ x: Double, _ y: Double) async {
        pickingWhite = false
        let stack = curveEntries() + Develop.stack(for: renderValues, activeOps: activeOps) + LocalAdjustment.stack(locals) + spotSet.entries()
        await applyWhiteBalance(["imgid": photo.id, "x": x, "y": y, "stack": stack])
    }

    /// Set Temp and Tint for a light of this color temperature; 0 is the picture as shot.
    func whiteBalancePreset(_ kelvin: Int, _ tint: Int) async {
        await applyWhiteBalance(["imgid": photo.id, "kelvin": kelvin, "tint": tint])
    }

    private func applyWhiteBalance(_ args: [String: Any]) async {
        working += 1
        defer { working -= 1 }
        guard let r = try? await engine.call("pick_white_balance", args) else {
            status = "Could not read the white balance there"
            return
        }
        guard !r.isError, let found = try? r.decodeJSON() as? [String: Any] else {
            status = r.text
            return
        }
        checkpoint()     // one undo step for the two sliders
        for (name, v) in found {
            guard let number = v as? NSNumber else { continue }
            values["channelmixerrgb." + name] = number.doubleValue
            dirtyOps.insert("channelmixerrgb")
        }
        changed()
    }

    func undo() {
        endAmount()
        guard let step = undoStack.popLast() else { return }
        if let kept = step.swap { Task { await swap(kept, step, redoing: false) }; sync(); return }
        redoStack.append(UndoStep(values: values, preset: step.preset, reset: step.reset, move: step.move, tablet: step.tablet, extras: extras))
        take(step); sync()
        if let snapshot = step.reset { Task { await restoreReset(snapshot) } }
        else if let preset = step.preset { Task { await revertPreset(nBefore: preset.nBefore) } } else { changed() }
    }

    func redo() {
        endAmount()
        guard let step = redoStack.popLast() else { return }
        if let kept = step.swap { Task { await swap(kept, step, redoing: true) }; sync(); return }
        if let move = step.move { Task { await changeHistory(move, redoing: true) }; sync(); return }
        if step.reset != nil { Task { await resetEverything(redoing: true) }; sync(); return }
        undoStack.append(UndoStep(values: values, preset: step.preset, tablet: step.tablet, extras: extras))
        take(step); sync()
        if let preset = step.preset { Task { await reapplyPreset(preset.name) } } else { changed() }
    }

    /// What a step of Undo or Redo puts back; a change like any other, so Auto sync carries it along.
    private func take(_ step: UndoStep) {
        for (key, value) in step.values where values[key] != value { dirtyOps.insert(String(key.prefix { $0 != "." })) }
        let before = curves
        values = step.values
        restore(step.extras)
        if curves != before { dirtyOps.insert("rgbcurve") }
    }

    /// Undo a preset by cutting the history back to its length before.
    private func revertPreset(nBefore: Int) async {
        await commit()
        var call = Preset.revertCall(nBefore: nBefore, stack: Develop.stack(for: values, activeOps: activeOps))
        if call.tool == "render" { call.arguments["input"] = ["imgid": photo.id] } else { call.arguments["imgid"] = photo.id }
        _ = try? await engine.call(call.tool, call.arguments)
        library.photoEdited(photo, ownPicture: true)
        await reloadFromHistory()
    }

    /// Redo a preset by applying it again.
    private func reapplyPreset(_ name: String) async {
        await library.apply(Preset(name: name), to: [photo])
        await reloadFromHistory()
    }

    // MARK: - tone curve

    func editCurve(_ change: (inout ToneCurve) -> Void) {
        change(&curve)
        changed()
    }

    // MARK: - local adjustments

    /// Look for sensor dust on the smooth parts of the photo and heal it.
    func findDust() async {
        let stack = curveEntries() + Develop.stack(for: renderValues, activeOps: activeOps) + LocalAdjustment.stack(locals) + spotSet.entries()
        let id = photo.id
        status = "Looking for dust…"
        guard let r = try? await engine.call("find_dust", ["imgid": id, "stack": stack]), photo.id == id else { return }
        guard !r.isError, let found = (try? r.decodeJSON()) as? [[String: Any]] else { status = r.text; return }
        var probe = spotSet
        let n = probe.addFound(found)
        status = n > 0 ? "\(n) dust spot\(n == 1 ? "" : "s") healed" : "No dust found"
        if n > 0 {
            extrasStep = nil
            editSpots { $0 = probe }
            extrasStep = nil
        }
    }

    /// Change the spots (placing one, moving a source, removing them) and preview and save the result.
    func editSpots(_ change: (inout SpotSet) -> Void) {
        checkpointExtras()
        change(&spotSet)
        changed()
    }

    /// Add a brush stroke (exposure +1.5) or a clone spot, for screenshots.
    func addForScreenshot(_ kind: String) {
        if kind == "spot" {
            editSpots { $0.spots.append(Spot(tx: 0.5, ty: 0.8, sx: 0.5, sy: 0.15, radius: 0.18, algo: "clone")) }
        } else if kind == "brush" {
            addLocal(.brush)
            guard let k = selectedLocal else { return }
            editLocal(k) { a in
                a.values["exposure.exposure"] = 1.5
                var pts: [[Double]] = []
                for i in 0...20 {
                    let t = Double(i)
                    let x: Double = 0.15 + 0.7 * t / 20.0
                    let y: Double = 0.2 + 0.05 * sin(t / 3.0)
                    pts.append([x, y])
                }
                a.points = pts
            }
        } else if kind == "combined" {
            addLocal(.gradient)
            guard let k = selectedLocal else { return }
            editLocal(k) { $0.values["exposure.exposure"] = 1.5 }
            var low = LocalAdjustment(k: k, kind: .ellipse)
            low.x = 0.2; low.y = 0.75
            combine(k, .add, low)
            combine(k, .subtract, LocalAdjustment(k: k, kind: .ellipse))
        } else { addLocal(kind == "radial" ? .ellipse : .gradient) }
    }

    func addLocal(_ kind: LocalAdjustment.Kind) {
        comparing = false
        stopPicking()
        guard let a = LocalAdjustment.new(kind, among: locals) else { return }
        checkpointExtras()
        locals.put(a)
        show(a.k)
        changed()
    }

    // MARK: - select subject

    var subjectOffer: String?      // a model that must be downloaded first: the user is asked
    var pickingSubject = false {   // the next click on the photo outlines the subject under it
        didSet { if !pickingSubject { hoverAt = nil; hoverOutline = nil } }
    }

    // what a click there would select, shown as the pointer moves
    var hoverOutline: [[Double]]?
    @ObservationIgnored private var hoverAt: CGPoint?
    @ObservationIgnored private var hoverAsking = false

    /// The pointer is over `point` (fractions of the image) while a subject is being picked; nil when it left the photo.
    func hoverSubject(_ point: CGPoint?) {
        guard pickingSubject, subjectMode != "depth" else { return }
        hoverAt = point
        if point == nil { hoverOutline = nil; return }
        if !hoverAsking { askHover() }
    }

    private func askHover() {
        guard let at = hoverAt else { return }
        hoverAsking = true
        Task {
            // a moment's rest before asking what is under the pointer
            try? await Task.sleep(for: .milliseconds(80))
            guard let now = hoverAt else { hoverAsking = false; return }
            let args: [String: Any] = ["imgid": photo.id, "target": "hover", "points": [["x": Double(now.x), "y": Double(now.y)]]]
            let r = try? await engine.call("segment", args)
            hoverAsking = false
            guard pickingSubject, hoverAt != nil else { return }
            let obj = r.flatMap { $0.isError ? nil : (try? $0.decodeJSON()) as? [String: Any] }
            // most of the frame is not a thing someone is pointing at
            if let obj, (obj["area"] as? Double ?? 1) < 0.5, let shape = obj["shape"] as? [String: Any] {
                hoverOutline = (shape["nodes"] as? [[Any]])?.map { $0.compactMap { ($0 as? NSNumber)?.doubleValue } }
            } else {
                hoverOutline = nil
            }
            if hoverAt != now && hoverAt != at { askHover() }      // the pointer moved on while the engine looked
        }
    }

    /// Forget a click on the photo that a button asked for: another tool, another mask or Esc calls it off. True when there was one.
    @discardableResult
    func stopPicking() -> Bool {
        guard pickingSubject || pickRange != nil || pickingWhite else { return false }
        pickingSubject = false
        pickRange = nil
        pickingWhite = false
        combineInto = nil
        status = ""
        return true
    }

    /// "subject", "sky" (found from the picture, no click) or "background" (the subject's outline, inverted)
    var subjectMode = "subject"

    func startSubject(_ mode: String = "subject", values: [String: Double] = [:]) {
        guard !busyWithSubject else { return }
        subjectMode = mode
        subjectValues = values
        combineInto = nil
        busyWithSubject = true
        Task {
            defer { busyWithSubject = false }
            if mode == "depth" {      // a model of its own: nothing else needs to be there
                let ask: [String: Any] = ["imgid": photo.id, "target": "depth", "prepare": true]
                guard let r = try? await engine.call("segment", ask), !r.isError,
                      let obj = (try? r.decodeJSON()) as? [String: Any], let ready = obj["ready"] as? Bool else {
                    status = "Depth blur is not available in this engine"; return
                }
                if ready { armSubject() } else { subjectOffer = "lighthouse-depth" }
                return
            }
            guard let r = try? await engine.call("list_ai_models"), !r.isError,
                  let list = (try? r.decodeJSON()) as? [[String: Any]] else {
                status = "Subject selection is not available in this engine"; return
            }
            guard let m = LocalAdjustment.maskModel(list) else { status = "This engine has no subject selection model"; return }
            if m.downloaded { armSubject() } else { subjectOffer = m.id }
        }
    }
    private var busyWithSubject = false
    @ObservationIgnored private var subjectValues: [String: Double] = [:]     // what an adaptive preset gives the new mask

    var pickRange: ((Double, Double, Double) -> Void)?     // the next click on the photo gives a range its color

    /// The user clicked at (`fx`, `fy`) while picking a range: hand it the color there.
    @ObservationIgnored private var pickedAt = (x: 0.5, y: 0.5)

    /// The next click on the photo fixes the red or pet eye there.
    func startEyeFix() {
        placingSpots = false
        pickRange = { [weak self] r, g, b in
            guard let self else { return }
            guard let a = LocalAdjustment.eye(among: self.locals, x: self.pickedAt.x, y: self.pickedAt.y,
                                              radius: self.spotSet.radius * 1.2, r, g, b) else {
                self.status = "All the masks are in use; remove one in Masks first"
                return
            }
            self.locals.put(a)
            self.show(a.k)
            self.changed()
            self.status = "Eye fixed. It is in Masks, to adjust or remove"
        }
        status = "Click a spot on the photo"
    }

    func pickedRange(_ fx: Double, _ fy: Double) {
        let take = pickRange
        pickRange = nil
        status = ""
        pickedAt = (fx, fy)
        guard let take, let data = lastData, let src = CGImageSourceCreateWithData(data as CFData, nil),
              let whole = CGImageSourceCreateImageAtIndex(src, 0, nil),
              let spot = whole.cropping(to: CGRect(x: Int(fx * Double(whole.width)) - 1, y: Int(fy * Double(whole.height)) - 1, width: 3, height: 3)),
              let space = CGColorSpace(name: CGColorSpace.sRGB),
              let ctx = CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4, space: space,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return }
        ctx.interpolationQuality = .medium
        ctx.draw(spot, in: CGRect(x: 0, y: 0, width: 1, height: 1))     // the average of the spot
        guard let p = ctx.data?.assumingMemoryBound(to: UInt8.self) else { return }
        take(Double(p[0]) / 255, Double(p[1]) / 255, Double(p[2]) / 255)
    }

    func downloadSubjectModel() {
        guard let id = subjectOffer else { return }
        subjectOffer = nil
        status = "Downloading the model\u{2026} this takes a minute"
        busyWithSubject = true
        working += 1
        Task {
            defer { busyWithSubject = false; working -= 1 }
            let r = try? await engine.call("download_ai_model", ["model": id])
            if let r, !r.isError {
                if id != "lighthouse-inpaint" { armSubject() }
                else if let w = fillWaiting { fillWaiting = nil; status = ""; fill(w.strokes, radius: w.radius) }
            } else { status = "Could not download the model: \(r?.text ?? "the engine stopped")" }
        }
    }

    private func armSubject() {
        if subjectMode == "sky" { pickSubject(0.5, 0); return }       // the engine finds the sky itself
        // the slow part looks at the whole photo: it starts now, not with the click
        if subjectMode != "depth" {
            let ready: [String: Any] = ["imgid": photo.id, "prepare": true]
            Task { [engine] in _ = try? await engine.call("segment", ready) }
        }
        pickingSubject = true
        status = subjectMode == "subject" ? "Click the subject"
            : subjectMode == "depth" ? "Click what should stay sharp" : "Click the subject to keep out of the selection"
    }

    /// The user clicked at (`fx`, `fy`), fractions of the image: outline what is there.
    func pickSubject(_ fx: Double, _ fy: Double) {
        pickingSubject = false
        let mode = subjectMode
        status = mode == "sky" ? "Finding the sky\u{2026}" : mode == "depth" ? "Measuring the depth\u{2026}" : "Finding the subject\u{2026}"
        working += 1
        Task {
            defer { working -= 1 }
            var args: [String: Any] = mode == "sky" ? ["imgid": photo.id, "target": "sky"]
                                                    : ["imgid": photo.id, "points": [["x": fx, "y": fy]]]
            if mode == "depth" { args["target"] = "depth" }
            let r = try? await engine.call("segment", args)
            guard let r, !r.isError, let obj = (try? r.decodeJSON()) as? [String: Any],
                  let shape = (obj["matte"] as? String).map({ ["type": "raster", "matte": $0] }) ?? (obj["shape"] as? [String: Any]) else {
                status = (mode == "depth" ? "Could not blur by depth: " : "Could not select the \(mode): ") + (r?.text ?? "the engine stopped"); return
            }
            if let into = combineInto, locals.contains(where: { $0.k == into.k && !$0.removed }) {
                combineInto = nil
                status = ""
                if let found = LocalAdjustment.subject(shape, among: []) { combine(into.k, into.op, found) }
                return
            }
            guard var a = LocalAdjustment.subject(shape, among: locals) else { status = "All six local adjustments are used; remove one first"; return }
            a.invert = mode == "background"
            for (key, v) in subjectValues { a.set(key, to: v) }
            checkpointExtras()
            locals.put(a)
            // depth blur: what is farther still gets a stronger blur of its own
            if let far = obj["far"] as? String, var b = LocalAdjustment.subject(["type": "raster", "matte": far], among: locals) {
                b.set("blurs.radius", to: LocalAdjustment.depthFarRadius)
                locals.put(b)
            }
            show(a.k)
            status = ""
            changed()
        }
    }

    /// The picture on screen as a small RGB copy, for choosing where AI Remove copies from; nil when it is not shown yet.
    private func photoPixels(longEdge: Int = 320) -> AiRemove.Pixels? {
        guard let cg = image?.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return nil }
        let k = min(1, Double(longEdge) / Double(max(cg.width, cg.height)))
        let w = max(Int(Double(cg.width) * k), 1), h = max(Int(Double(cg.height) * k), 1)
        var rgba = [UInt8](repeating: 0, count: w * h * 4)
        let ok = rgba.withUnsafeMutableBytes { buf -> Bool in
            guard let ctx = CGContext(data: buf.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                      space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            ctx.interpolationQuality = .medium
            ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            return true
        }
        guard ok else { return nil }
        var rgb = [UInt8](repeating: 0, count: w * h * 3)
        for i in 0..<(w * h) { rgb[3 * i] = rgba[4 * i]; rgb[3 * i + 1] = rgba[4 * i + 1]; rgb[3 * i + 2] = rgba[4 * i + 2] }
        return AiRemove.Pixels(width: w, height: h, rgb: rgb)
    }

    /// "Paint to remove" is on: the brush paints a stroke that is turned into heal spots, in place of a mask.
    var removing: Bool { removalBrush != nil }
    var removalBrush: LocalAdjustment?
    /// "Fill with AI": what is painted is filled in with new detail, not healed from elsewhere.
    var fillWithAI = false
    @ObservationIgnored private var filling = false
    @ObservationIgnored private var fillWaiting: (strokes: [[[Double]]], radius: Double)?     // for the model's download

    /// The fill is the engine's own step of history, so Undo puts the edits from before back.
    private func fill(_ strokes: [[[Double]]], radius: Double) {
        guard !filling else { status = "Still filling in the last one"; return }
        filling = true
        working += 1
        status = "Filling in what you painted\u{2026}"
        Task {
            defer { filling = false; working -= 1 }
            let before = await snapshot()
            let r = try? await engine.call("ai_remove", ["imgid": photo.id, "strokes": strokes, "radius": radius])
            guard let r, !r.isError else {
                if r?.text.contains("not downloaded") == true {
                    status = ""
                    fillWaiting = (strokes, radius)
                    subjectOffer = "lighthouse-inpaint"
                } else {
                    status = "Could not fill that in: \(r?.text ?? "the engine stopped")"
                }
                return
            }
            status = ""
            addStep(before)
            library.photoEdited(photo, ownPicture: true)
            await reloadFromHistory()
        }
    }

    func setRemoving(_ on: Bool) {
        if on == removing { return }
        endMaskDrag()
        if !on { removalBrush = nil; return }
        placingSpots = false
        comparing = false
        var brush = LocalAdjustment(k: -1, kind: .brush)
        brush.hardness = 0.8
        removalBrush = brush
    }

    /// The stroke was let go: heal over what it covered. One undo step; the spots stay editable.
    private func removePainted() {
        guard let brush = removalBrush else { return }
        let strokes = brush.strokes
        if strokes.isEmpty { return }
        let lines = strokes.map { $0.map { (x: $0[0], y: $0[1]) } }
        let found = fillWithAI ? [] : AiRemove.plan(painted: lines, radius: brush.strokeBrush(0).size,
                                  aspect: displayedAspect.height > 0 ? Double(displayedAspect.width / displayedAspect.height) : pictureRatio,
                                  pixels: photoPixels())
        var clean = LocalAdjustment(k: -1, kind: .brush)
        clean.hardness = brush.hardness
        removalBrush = clean
        if fillWithAI {
            fill(strokes.map { $0.map { [Double($0[0]), Double($0[1])] } }, radius: Double(brush.strokeBrush(0).size))
            return
        }
        if found.isEmpty || found.count > SpotSet.maxSpots - spotSet.spots.count {
            status = found.isEmpty ? "That is too much to remove at once; paint a smaller area" : "There are too many spots; remove some first"
            return
        }
        extrasStep = nil
        editSpots { $0.spots += found }
        extrasStep = nil
        status = ""
    }

    /// Precise selections as pictures to lay over the photo, each asked of the engine once.
    var mattes: [String: NSImage] = [:]
    @ObservationIgnored private var mattesAsked: Set<String> = []

    /// What the engine is asked for to lay an AI selection over the photo.
    func matteKey(_ a: LocalAdjustment) -> String {
        "\(a.matte)|\(a.invert ? 1 : 0)"
    }

    func loadMatte(_ key: String) async {
        let part = key.split(separator: "|").map(String.init)
        guard part.count == 2, mattes[key] == nil, mattesAsked.insert(key).inserted else { return }
        let r = try? await engine.call("matte_preview", ["imgid": photo.id, "matte": part[0], "invert": part[1] == "1",
                                                        "edge": false, "size": 1600])
        if let r, !r.isError, let data = r.imageData, let img = NSImage(data: data) { mattes[key] = img }
        else { mattesAsked.remove(key) }
    }

    /// The crop may have changed: ask for the selections' pictures again.
    func forgetMattes() { mattes = [:]; mattesAsked = [] }

    /// The shape drawn on the photo goes, or the whole mask when no single shape of it is shown.
    func removeSelectedMask() {
        guard let k = selectedLocal, let a = locals.first(where: { $0.k == k && !$0.removed }) else { return }
        if let id = shownPart, a.parts.contains(where: { $0.id == id }) {
            editLocal(k) { $0.parts.removeAll { $0.id == id } }
        } else { removeLocal(k) }
    }

    func removeLocal(_ k: Int) {
        checkpointExtras()
        if let i = locals.firstIndex(where: { $0.k == k }) { locals[i].removed = true }
        if selectedLocal == k { selectedLocal = locals.first { !$0.removed }?.k }
        changed()
    }

    func editLocal(_ k: Int, _ change: (inout LocalAdjustment) -> Void) {
        guard let i = locals.firstIndex(where: { $0.k == k }) else { return }
        checkpointExtras()
        selectedLocal = k
        change(&locals[i])
        changed()
    }

    @ObservationIgnored private var shownCount = 0

    /// For measuring: drag a slider back and forth for 6 s at 120 Hz while a ticker on this thread notes how late it runs.
    func sweep(_ key: String) async {
        guard let p = Develop.param(key) else { return }
        let lo = p.neutral, hi = p.neutral + (p.hi - p.neutral) * 0.6
        var lates: [Double] = []
        let ticker = Task { @MainActor in
            while !Task.isCancelled {
                let t = ContinuousClock.now
                try? await Task.sleep(for: .milliseconds(10))
                lates.append(Double((ContinuousClock.now - t).components.attoseconds / 1_000_000_000_000_000) - 10)
            }
        }
        checkpoint()
        let start = ContinuousClock.now, shown0 = shownCount
        var n = 0
        while ContinuousClock.now - start < .seconds(6) {
            let t = Double(n) / 120.0
            setWhileDragging(key, to: lo + (hi - lo) * (0.5 + 0.5 * sin(t * 2 * .pi / 2)))
            n += 1
            try? await Task.sleep(for: .milliseconds(8))
        }
        finishDragging()
        ticker.cancel()
        let sorted = lates.sorted()
        let eng = (await engine.replyCount, await engine.replyWaitMs, await engine.lineParseMs)
        let msg = "engine: \(eng.0) replies, avg \(Int(eng.1 / Double(max(eng.0, 1)))) ms from write to reply read, parse \(Int(eng.2 * 10 / Double(max(eng.0, 1))) ) x0.1 ms\n" + "sweep \(key): \(n) moves, \(shownCount - shown0) pictures shown in 6 s, draft \(draftSizeNow) px, sent \(statSent) replies \(statReplies) cancelled \(statCancelled) avg round trip \(Int(statRoundTripMs / Double(max(statReplies, 1)))) ms, main thread lateness avg \(Int(lates.reduce(0, +) / Double(max(lates.count, 1)))) ms, p95 \(Int(sorted.isEmpty ? 0 : sorted[Int(Double(sorted.count) * 0.95)])) ms, max \(Int(sorted.last ?? 0)) ms\n"
        FileHandle.standardError.write(Data(msg.utf8))
    }

    /// When the person last changed something. Background work waits until this is a while ago.
    @ObservationIgnored private(set) var lastEdit = ContinuousClock.now
    var isIdle: Bool { ContinuousClock.now - lastEdit > .milliseconds(1500) && !busy }

    /// A mask is being painted or dragged: small quick pictures until it is let go.
    @ObservationIgnored var maskDragging = false

    func endMaskDrag() {
        guard maskDragging else { return }
        maskDragging = false
        if removing { removePainted(); return }
        extrasStep = nil              // each stroke is a step of its own
        changed()                       // the full-size picture and the save
    }

    // MARK: - the tablet

    @ObservationIgnored private var liveSent: [String: Double] = [:]

    private func sendLive() {
        let moved = values.filter { liveSent[$0.key] != $0.value }
        if moved.isEmpty || !loaded { return }
        liveSent.merge(moved) { _, new in new }
        Task { [engine, id = photo.id] in await engine.live(imgid: id, values: moved) }
    }

    @ObservationIgnored private var tabletWaiting: [TabletChange] = []    // what came while the photo was still being read
    @ObservationIgnored private var maskSent: [String: Double]?
    @ObservationIgnored private var maskTitle: String?

    /// Sliders moved on a tablet, which also does the saving (a mask is saved here).
    func applyLive(_ change: TabletChange) {
        if !loaded { tabletWaiting = Array(tabletWaiting.suffix(50)) + [change]; return }
        if change.undo && undoStack.last?.tablet == true {
            undo()
        } else if let before = change.before {
            // the first values of a change there: a step of its own, from what the sliders were before it
            endAmount()
            extrasStep = nil
            var base = values
            for (key, value) in before where base[key] != nil { base[key] = value }
            undoStack.append(UndoStep(values: base, preset: nil, tablet: true, extras: extras))
            if undoStack.count > 200 { undoStack.removeFirst() }
            redoStack.removeAll()
            sync()
        }
        if !change.mask.isEmpty, masking, let i = locals.firstIndex(where: { $0.k == selectedLocal && !$0.removed }) {
            for (key, value) in change.mask where LocalAdjustment.keys.contains(key) { locals[i].set(key, to: value) }
            peekMask()
            changed()
        }
        let moved = change.values.filter { values[$0.key] != nil && values[$0.key] != $0.value }
        if moved.isEmpty { return }
        if undoStack.last?.tablet != true { checkpoint() }
        var next = values
        for (key, value) in moved {
            next[key] = value
            liveSent[key] = value
            dirtyOps.insert(String(key.prefix { $0 != "." }))
            activeOps.insert(String(key.prefix { $0 != "." }))    // the tablet saves it: taking it back here switches it off
        }
        values = next
        lastEdit = ContinuousClock.now
        requestPreview(draft: true)
        settleSoon()
    }

    /// The photo was reset, or given a preset, from a tablet: read it again, as an undo step of its own.
    func tabletReread() {
        guard loaded else { return }
        checkpoint()
        if !undoStack.isEmpty { undoStack[undoStack.count - 1].tablet = true }
        Task { await reloadFromHistory() }
    }

    /// What the engine kept of the edits before that reset or preset: Undo puts them all back, not the sliders alone.
    func tabletKept(_ kept: TabletChange.Kept) {
        guard undoStack.last?.tablet == true else { return }
        undoStack[undoStack.count - 1].swap = Snapshot(id: kept.snapshot, historyEnd: kept.historyEnd)
    }

    /// The edits as they are, before something outside the editor changes them.
    func snapshot() async -> Snapshot? {
        await commit()
        guard let r = try? await engine.call("keep_history", ["imgids": [photo.id]]), !r.isError,
              let now = (try? r.decodeJSON() as? [[String: Any]])?.first,
              let id = now["snapshot"] as? Int, let end = now["history_end"] as? Int else { return nil }
        return Snapshot(id: id, historyEnd: end)
    }

    /// Such a change is one step of Undo here: it goes back to the snapshot taken before it.
    func addStep(_ before: Snapshot?) {
        guard let before else { return }
        undoStack.append(UndoStep(values: values, preset: nil, swap: before, extras: extras))
        redoStack.removeAll()
        sync()
    }

    /// Exchange the photo's edits for the kept ones, keeping these so that the other direction can come back.
    private func swap(_ kept: Snapshot, _ step: UndoStep, redoing: Bool) async {
        await commit()
        guard let r = try? await engine.call("keep_history", ["imgids": [photo.id]]), !r.isError,
              let now = (try? r.decodeJSON() as? [[String: Any]])?.first,
              let id = now["snapshot"] as? Int, let end = now["history_end"] as? Int,
              let done = try? await engine.call("reset_history", ["imgid": photo.id, "snapshot": kept.id, "history_end": kept.historyEnd]),
              !done.isError else {
            status = "Could not undo that"
            return
        }
        let other = UndoStep(values: values, preset: nil, swap: Snapshot(id: id, historyEnd: end), tablet: step.tablet, extras: extras)
        if redoing { undoStack.append(other) } else { redoStack.append(other) }
        sync()
        library.photoEdited(photo, ownPicture: true)
        await reloadFromHistory()
    }

    /// Tell a watching tablet which mask is being worked on, so that it can show that mask's sliders.
    private func sendMask() {
        guard loaded else { return }
        let a = masking ? locals.first { $0.k == selectedLocal && !$0.removed } : nil
        let values = a.map { a in Dictionary(uniqueKeysWithValues: LocalAdjustment.keys.filter { !LocalAdjustment.partners.contains($0) }.map { ($0, a.value($0)) }) }
        if a?.title == maskTitle && values == maskSent { return }
        maskTitle = a?.title
        maskSent = values
        Task { [engine, id = photo.id, title = a?.title] in await engine.liveMask(imgid: id, title: title, values: values ?? [:]) }
    }

    /// The editor is leaving the screen: a tablet goes back to the photo's own sliders.
    func forgetMask() {
        guard maskTitle != nil else { return }
        maskTitle = nil
        maskSent = nil
        Task { [engine, id = photo.id] in await engine.liveMask(imgid: id, title: nil, values: [:]) }
    }

    private func settleSoon() {
        refine?.cancel()
        refine = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(250))
            if !Task.isCancelled { self?.requestPreview() }
        }
    }

    private func changed() {
        sendLive()
        sendMask()
        lastEdit = ContinuousClock.now
        requestPreview(draft: true)
        if maskDragging {
            // a full render or a save in the middle of a stroke would hold up the pictures that follow it
            commitTask?.cancel()
            refine?.cancel()
            return
        }
        scheduleCommit()
        // a slider in motion shows small, quick previews; the full-size one follows when it has been still for a moment
        settleSoon()
    }

    @ObservationIgnored private var refine: Task<Void, Never>?
    @ObservationIgnored private var draftsInFlight = 0
    @ObservationIgnored var statSent = 0
    @ObservationIgnored var statCancelled = 0
    @ObservationIgnored var statReplies = 0
    @ObservationIgnored var statRoundTripMs = 0.0
    @ObservationIgnored private var draftWanted = false
    /// The long edge of the previews shown while an edit is still changing. It steps between a few sizes by how long
    /// the drafts take, so a slow computer gets smaller ones and a fast one sharper. It must not change often: the
    /// engine keeps the picture scaled for the size it last drew, and a new size costs the next draft about 70 ms.
    static let draftSizes = [512, 800, 1200, 1600]
    @ObservationIgnored private var draftStep = 1
    @ObservationIgnored private var draftAvgMs = 0.0
    @ObservationIgnored private var draftSamples = 0
    private var draftSizeNow: Int { Self.draftSizes[draftStep] }
    static let draftSlowMs = 45.0, draftFastMs = 12.0

    // MARK: - crop tool

    /// The crop tool is open: the whole frame is shown with the crop drawn over it, to be dragged.
    /// The next drag on the crop tool draws a line to level the photo by.
    var leveling = false
    func level(by turn: Double) {
        leveling = false
        set("ashift.rotation", to: min(max((values["ashift.rotation"] ?? 0) + turn, -45), 45))
    }

    /// Straighten from the picture's own lines.
    func autoLevel() async {
        let stack = curveEntries() + Develop.stack(for: renderValues, activeOps: activeOps) + LocalAdjustment.stack(locals) + spotSet.entries()
        let id = photo.id
        guard let r = try? await engine.call("detect_level", ["imgid": id, "stack": stack]), photo.id == id, cropping else { return }
        if !r.isError, let found = (try? r.decodeJSON()) as? [String: Any], found["found"] as? Bool == true,
           let tilt = (found["tilt"] as? NSNumber)?.doubleValue {
            status = ""
            level(by: tilt)
        } else {
            status = r.isError ? r.text : "No clear horizon or upright line; use Level and draw one"
        }
    }

    /// Fit the perspective to the photo's lines; `full` levels the horizontals too.
    func autoPerspective(full: Bool) async {
        let stack = curveEntries() + Develop.stack(for: renderValues, activeOps: activeOps) + LocalAdjustment.stack(locals) + spotSet.entries()
        let id = photo.id
        guard let r = try? await engine.call("auto_perspective", ["imgid": id, "stack": stack, "full": full]), photo.id == id, cropping else { return }
        if !r.isError, let found = (try? r.decodeJSON()) as? [String: Any], found["found"] as? Bool == true {
            status = ""
            setGeometry(rotation: (found["rotation"] as? NSNumber)?.doubleValue ?? 0,
                        vertical: (found["lensshift_v"] as? NSNumber)?.doubleValue ?? 0,
                        horizontal: (found["lensshift_h"] as? NSNumber)?.doubleValue ?? 0)
        } else {
            status = r.isError ? r.text : "Not enough straight lines to correct the perspective"
        }
    }

    /// Angle and both perspective sliders at once, as one undo step; the numbers are the module's own.
    func setGeometry(rotation: Double, vertical: Double, horizontal: Double) {
        checkpoint()
        for (key, param) in [("ashift.rotation", rotation), ("ashift.lensshift_v", vertical), ("ashift.lensshift_h", horizontal)] {
            guard let p = Develop.param(key) else { continue }
            set(key, to: min(max(param / p.factor, p.lo), p.hi))
        }
    }

    var cropping = false {
        didSet {
            guard cropping != oldValue else { return }
            if !cropping { leveling = false }
            if cropping { zoom100 = false; comparing = false; showBefore = false; lockShape() }
            forgetMattes()                 // drawn for the crop as it was
            requestPreview()
        }
    }
    /// The shape the crop keeps, width over height of the picture's pixels; nil is free.
    var cropAspect: Double?
    var cropAspectName = "Free"
    /// Whether the whole photo, turned the right way up, is wider than tall; nil until the crop tool has looked.
    var uprightWide: Bool?

    /// The tool opens holding a shape: the crop's own, or the photo's for a photo not yet cropped.
    private func lockShape() {
        let c = cropRect
        if displayedAspect.height > 0, c.width > 0 {       // still the cropped photo
            uprightWide = Double(displayedAspect.width / displayedAspect.height) * c.height / c.width >= 1
        }
        (cropAspectName, cropAspect) = CropGuides.shape(of: c, picture: pictureRatio)
    }

    /// The angle, when the photo is straightened and not otherwise bent: the turned picture can then be shown whole.
    var turnedOnly: Double {
        let bent = ["ashift.lensshift_v", "ashift.lensshift_h"].contains { (values[$0] ?? 0) != 0 }
        return bent ? 0 : values["ashift.rotation"] ?? 0
    }

    /// The whole photo's size turned upright, before any straightening.
    private var uprightSize: (width: Double, height: Double)? {
        guard let i = info, i.width > 0, i.height > 0 else { return nil }
        let big = Double(max(i.width, i.height)), small = Double(min(i.width, i.height))
        return pictureRatio >= 1 ? (big, small) : (small, big)
    }

    /// Where the crop frame's 0...1 lies in the picture shown while cropping.
    func cropWindow(shown: Double) -> (x: Double, y: Double, width: Double, height: Double) {
        guard let s = uprightSize else { return (0, 0, 1, 1) }
        return CropGuides.window(width: s.width, height: s.height, degrees: turnedOnly, shown: shown)
    }

    var cropRect: CropRect {
        CropRect(l: cell("crop.cx").value / 100, t: cell("crop.cy").value / 100, r: cell("crop.cw").value / 100, b: cell("crop.ch").value / 100)
    }

    /// The crop's shape as the fractions of the picture it is drawn in (the picture is not square).
    var cropShape: Double? {
        guard let a = cropAspect, displayedAspect.height > 0 else { return nil }
        // while the turned photo is shown whole, the frame's own shape is the photo's, not the picture's on screen
        return a / (turnedOnly != 0 ? pictureRatio : Double(displayedAspect.width / displayedAspect.height))
    }

    /// The picture's own width over height, for "Original".
    var pictureRatio: Double {
        if let w = info?.width, let h = info?.height, w > 0, h > 0 {      // a camera held upright stores it lying down
            let big = Double(max(w, h)), small = Double(min(w, h))
            return uprightWide ?? (w >= h) ? big / small : small / big
        }
        return displayedAspect.height > 0 ? Double(displayedAspect.width / displayedAspect.height) : 1.5
    }

    /// Move the frame. The picture shown is the whole frame whatever the crop, so only the saved edit changes, not the preview.
    func setCrop(_ r: CropRect) {
        values["crop.cx"] = r.l * 100; values["crop.cy"] = r.t * 100; values["crop.cw"] = r.r * 100; values["crop.ch"] = r.b * 100
        dirtyOps.insert("crop")
        lastEdit = ContinuousClock.now
        scheduleCommit()
    }

    func chooseAspect(_ name: String, _ ratio: Double?) {
        checkpoint()
        cropAspectName = name
        cropAspect = ratio
        if let n = cropShape { setCrop(CropMath.fit(aspect: n, around: cropRect)) }
    }

    /// Landscape becomes portrait and the other way round.
    func swapCropShape() {
        guard let size = framePixels else { return }
        checkpoint()
        if let a = cropAspect { cropAspect = 1 / a }
        setCrop(CropGuides.turned(cropRect, width: size.width, height: size.height))
    }

    /// The whole picture as the crop tool shows it: turned upright, and trimmed by the angle.
    var framePixels: (width: Double, height: Double)? {
        guard let s = uprightSize else { return nil }
        return CropGuides.trimmed(width: s.width, height: s.height, degrees: cell("ashift.rotation").value)
    }

    var cropSizeText: String {
        guard let s = framePixels else { return "" }
        return "\(Int((s.width * cropRect.width).rounded())) × \(Int((s.height * cropRect.height).rounded()))"
    }

    var cropGuide = UserDefaults.standard.string(forKey: "cropGuide") ?? CropGuides.names[0] {
        didSet { UserDefaults.standard.set(cropGuide, forKey: "cropGuide") }
    }

    func nextCropGuide() {
        let i = CropGuides.names.firstIndex(of: cropGuide) ?? 0
        cropGuide = CropGuides.names[(i + 1) % CropGuides.names.count]
        status = "Crop guide: \(cropGuide)"
    }

    func resetCrop() {
        checkpoint()
        cropAspectName = "Original"; cropAspect = pictureRatio
        setCrop(.whole)
        values["ashift.rotation"] = 0
        dirtyOps.insert("ashift")
        changed()
    }

    static let cropShapes: [(String, Double?)] = [("Original", -1), ("16:9", 16.0 / 9), ("1:1", 1), ("5:4", 5.0 / 4),
                                                  ("4:3", 4.0 / 3), ("3:2", 3.0 / 2), ("2:1", 2), ("4:5", 4.0 / 5),
                                                  ("3:4", 3.0 / 4), ("2:3", 2.0 / 3), ("9:16", 9.0 / 16), ("Free", nil)]

    /// The values the preview is drawn from: while the crop tool is open the crop is left out, so the whole frame shows.
    private var renderValues: [String: Double] {
        guard cropping else { return values }
        var v = values
        for k in ["crop.cx", "crop.cy"] { v[k] = 0 }
        for k in ["crop.cw", "crop.ch"] { v[k] = 100 }
        return v
    }

    /// Crop to an aspect ratio (width / height), centred; nil frees the crop again.
    func crop(toAspect ratio: Double?) {
        checkpoint()
        let full: Double = Double(info?.width ?? 0) / max(Double(info?.height ?? 1), 1)
        let shown: Double = image.map { Double($0.size.width / max($0.size.height, 1)) } ?? 1.5
        let frame: Double = full > 0 ? full : shown
        var l = 0.0, t = 0.0, r = 100.0, b = 100.0
        if let ratio {
            if ratio > frame { let h = frame / ratio * 100; t = (100 - h) / 2; b = t + h }
            else { let w = ratio / frame * 100; l = (100 - w) / 2; r = l + w }
        }
        values["crop.cx"] = l; values["crop.cy"] = t; values["crop.cw"] = r; values["crop.ch"] = b
        changed()
    }

    // MARK: - preview

    private var shownStack: [[String: Any]] {
        var develop = Develop.stack(for: renderValues, activeOps: activeOps)
        if cropping && turnedOnly != 0 {       // no trimming while the crop is being set: show what goes
            for i in develop.indices where develop[i]["operation"] as? String == "ashift" {
                if var params = develop[i]["params"] as? [String: Any] { params["cropmode"] = 0; develop[i]["params"] = params }
            }
        }
        return curveEntries() + develop + LocalAdjustment.stack(locals) + spotSet.entries()
    }

    /// `whole`: the whole picture though the view is zoomed in, for the histogram and for what a pan uncovers.
    private func requestPreview(draft: Bool = false, whole: Bool = false) {
        wholeTask?.cancel()
        let zoomedIn = wantsPart
        if zoomedIn, !draft, !whole, partIsCurrent {
            if wholeFrom?.isEqual(madeFrom) != true { requestPreview(whole: true) }   // the last draft was already the finished part
            return
        }
        let region = zoomedIn && !whole ? ZoomMath.partInView(zoomedRect, view: zoomedView) : nil
        seq += 1
        let mine = seq
        let stack = shownStack
        let from = madeFrom
        var size = region != nil ? partSize : fitSize
        if region != nil { partsInFlight += 1 }
        if draft {
            size = region != nil ? (softParts ? size / 2 : size) : min(size, draftSizeNow)
            // two drafts at a time, so the engine always has the next one queued while the app is still decoding and
            // showing the last (the engine drops a queued one a newer one has replaced); more only changes
            // that a newer picture is wanted
            if draftsInFlight >= 2 { draftWanted = true; if region != nil { partsInFlight -= 1 }; return }
            draftsInFlight += 1
        }
        let depth = max(draftsInFlight, 1)
        let sent = ContinuousClock.now
        if draft { statSent += 1 }
        if busy == draft { busy = !draft }
        Task {
            defer {
                if region != nil { partsInFlight -= 1; if partsInFlight == 0 { checkViewSoon() } }
                if draft {
                    draftsInFlight -= 1
                    if draftWanted { draftWanted = false; requestPreview(draft: true) }
                }
            }
            let r: ToolResult
            var args: [String: Any] = ["imgid": photo.id, "size": size, "format": showClipping ? "png" : "jpeg",
                                       "quality": draft ? 90 : 98, "stack": stack, "show_dust": showDust]
            if let region { args["region"] = region }
            if !proofProfile.isEmpty { args["proof"] = ["profile": proofProfile, "warn": proofWarn] as [String: Any] }
            if proofProfile.isEmpty { args = forScreen(args) }
            do { r = try await engine.call("preview", args) }
            catch {
                if mine == seq { busy = false }
                status = error.localizedDescription
                return
            }
            if mine == seq { busy = false }
            if draft {
                statReplies += 1
                if r.cancelled { statCancelled += 1 }
                let d0 = ContinuousClock.now - sent
                statRoundTripMs += Double(d0.components.seconds) * 1000 + Double(d0.components.attoseconds) / 1e15
            }
            if draft, !r.cancelled, !r.isError, size == draftSizeNow {
                // what this one cost, less the wait behind the other in flight
                let d = ContinuousClock.now - sent
                let each = (Double(d.components.seconds) * 1000 + Double(d.components.attoseconds) / 1e15) / Double(depth)
                draftAvgMs = draftSamples == 0 ? each : draftAvgMs * 0.8 + each * 0.2
                draftSamples += 1
                // a change of size needs a run of drafts to judge the new one, the first of which pays for the change
                if draftSamples >= 8 {
                    if draftAvgMs > Self.draftSlowMs, draftStep > 0 { draftStep -= 1; draftSamples = 0 }
                    else if draftAvgMs < Self.draftFastMs, draftStep < Self.draftSizes.count - 1 { draftStep += 1; draftSamples = 0 }
                }
            }
            guard !r.cancelled, mine >= shown else { return }   // a newer one is coming or shown
            if r.isError { status = r.text; return }
            if let s = r.photoSize, s.count == 2 { ownSize = CGSize(width: s[0], height: s[1]) }
            if region != nil {
                guard zoom100, let place = r.place, let data = r.imageData,
                      let img = await Task.detached(operation: { EditorModel.decode(data) }).value,
                      zoom100, mine >= shown else { return }
                if draft, !softParts {
                    let d = ContinuousClock.now - sent
                    if d > .milliseconds(220 * depth) { softParts = true }
                }
                shown = mine
                part = (place, from)
                partSink?(img.cgImage(forProposedRect: nil, context: nil, hints: nil), place, zoomLevel > 2)
                if !status.isEmpty { status = "" }
                if !draft, mine == seq, wholeFrom?.isEqual(from) != true {
                    // once nothing else is wanted
                    wholeTask = Task { [weak self] in
                        try? await Task.sleep(for: .milliseconds(200))
                        if !Task.isCancelled { self?.requestPreview(whole: true) }
                    }
                }
                return
            }
            // decode off the main thread: a slider in motion asks for a new picture many times a second
            if let data = r.imageData, let img = await Task.detached(operation: { EditorModel.decode(data) }).value {
                guard mine >= shown else { return }
                shown = mine
                shownCount += 1
                traceNote = draft ? "draft size=\(size)" : "preview size=\(size)"
                wholeFrom = from
                if let part, !part.madeFrom.isEqual(from) { dropPart() }      // it shows other edits than the picture now does
                image = img
                if zoom100 { checkViewSoon() }
                noteFirstPicture()
                if !status.isEmpty { status = "" }
                lastData = data
                if draft { return }              // the histogram and clipping wait for the full-size picture
                if !showDust && proofProfile.isEmpty { library.seenPictures.setObject(img, forKey: photo.id as NSNumber) }
                histogram = await Task.detached { Histogram.from(imageData: data) }.value
                if showClipping { await updateClipping() }
            } else {
                status = "could not show the preview"
            }
        }
    }

    private func noteFirstPicture() {
        guard firstPictureMs == nil else { return }
        let d = ContinuousClock.now - opened
        firstPictureMs = Double(d.components.seconds) * 1000 + Double(d.components.attoseconds) / 1e15
    }

    // a picture ready to draw. A CGImage made from JPEG data stays JPEG-backed even when asked to cache, and
    // Core Animation then decodes it again on the main thread when it draws; drawing it into a bitmap here, off
    // the main thread, leaves the main thread nothing to decode
    nonisolated static func decode(_ data: Data) -> NSImage? {
        guard let src = CGImageSourceCreateWithData(data as CFData, nil),
              let cg = CGImageSourceCreateImageAtIndex(src, 0, [kCGImageSourceShouldCacheImmediately: true] as CFDictionary)
        else { return nil }
        let size = NSSize(width: cg.width, height: cg.height)
        let space = cg.colorSpace ?? CGColorSpace(name: CGColorSpace.sRGB)!
        if let ctx = CGContext(data: nil, width: cg.width, height: cg.height, bitsPerComponent: 8, bytesPerRow: 0, space: space,
                               bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue) {
            ctx.draw(cg, in: CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
            if let flat = ctx.makeImage() { return NSImage(cgImage: flat, size: size) }
        }
        return NSImage(cgImage: cg, size: size)
    }

    private func loadBefore() async {
        guard before == nil else { return }
        if let r = try? await engine.call("render", ["input": ["imgid": photo.id], "width": 1600, "height": 1600,
                                                      "unedited": true]),
           let data = r.imageData { before = NSImage(data: data) }
        await sharpenBefore()
    }

    /// Zoomed in, the original is wanted as sharp as the edit it is compared with: that takes longer, so it follows.
    private func sharpenBefore() async {
        let edge = min(Int(photoEdge), Self.maxPreview)
        guard showBefore, zoom100, let first = before, max(first.size.width, first.size.height) * 1.05 < Double(edge) else { return }
        if let r = try? await engine.call("render", ["input": ["imgid": photo.id], "width": edge, "height": edge,
                                                     "unedited": true, "format": "jpeg"]),
           let data = r.imageData, let rep = NSBitmapImageRep(data: data), before === first {
            let full = NSImage(size: NSSize(width: rep.pixelsWide, height: rep.pixelsHigh))
            full.addRepresentation(rep)
            before = full
        }
    }

    private func updateClipping() async {
        guard showClipping, let data = lastData else { clipping = nil; return }
        if let cg = await Task.detached(operation: { Histogram.clippingOverlay(imageData: data) }).value {
            clipping = NSImage(cgImage: cg, size: .zero)
        }
    }

    // MARK: - saving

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
        let stack = Develop.stack(for: values, activeOps: activeOps)
        let localEntries = LocalAdjustment.stack(locals)
        let curveEntries = self.curveEntries()
        let spotEntries = spotSet.entries()
        guard !stack.isEmpty || !localEntries.isEmpty || !curveEntries.isEmpty || !spotEntries.isEmpty else { return }
        if !curveEntries.isEmpty {
            curves[0].active = !curves[0].isIdentity
            channelsActive = curves[1...].contains { !$0.isIdentity }
        }
        activeOps = activeOps.union(Develop.opsOn(stack)).subtracting(Develop.opsOff(stack))
        for i in locals.indices { locals[i].commit(localEntries) }
        spotSet.commit(spotEntries)
        locals.removeAll { $0.removed }
        let saved = try? await engine.call("commit_edit", ["imgid": photo.id, "stack": curveEntries + stack + localEntries + spotEntries])
        // a refused save loses every change since the last one: never in silence
        if saved == nil || saved!.isError { status = "Could not save the edit: \(saved?.text ?? "the engine did not answer")" }
        library.photoEdited(photo, ownPicture: true)   // the cached thumbnail no longer matches
        // auto sync: the modules changed here follow onto the rest of the synced group
        let changed = (curveEntries + stack).filter { dirtyOps.contains($0["operation"] as? String ?? "") }
        dirtyOps = []
        if !changed.isEmpty {
            for other in library.syncTargets(for: photo) {
                _ = try? await engine.call("commit_edit", ["imgid": other.id, "stack": changed])
                library.photoEdited(other)
            }
        }
    }

    // MARK: - presets and copied settings

    /// Show the photo as it would look with this preset, without applying it; nil goes back to the photo as it is.
    func tryPreset(_ preset: Preset?) {
        trying = preset
        Task {
            // a moment's rest, so that crossing the list neither draws every preset nor flickers between them
            try? await Task.sleep(nanoseconds: 120_000_000)
            guard trying == preset else { return }
            guard let preset else { tryImage = nil; return }
            guard !tryBusy else { return }          // the newest one is asked for when the picture under way arrives
            tryBusy = true
            let r = try? await engine.call("preview", forScreen(["imgid": photo.id, "size": 1600, "format": "jpeg", "style": preset.name]))
            var img: NSImage?
            if let data = r?.imageData { img = await Task.detached { Self.decode(data) }.value }
            tryBusy = false
            if trying == preset { tryImage = img } else if let next = trying { tryPreset(next) }
        }
    }

    func apply(_ preset: Preset) async {
        trying = nil            // what was tried stays on screen until the real one replaces it
        defer { if trying == nil { tryImage = nil } }
        working += 1
        defer { working -= 1 }
        await commit()
        // the history length now is what Undo cuts back to; without it Undo can only restore sliders
        var nBefore = -1
        if let r = try? await engine.call("get_history", ["imgid": photo.id]),
           let history = try? r.decodeJSON() as? [Any] { nBefore = history.count }
        undoStack.append(UndoStep(values: values, preset: nBefore >= 0 ? (preset.name, nBefore) : nil, extras: extras))
        redoStack.removeAll(); sync()
        endAmount()
        let before = values
        await library.apply(preset, to: [photo])
        await reloadFromHistory()
        offerAmount(before: before)
    }

    func saveAsPreset(_ name: String) async -> Bool {
        await commit()
        return await library.savePreset(named: name, from: photo)
    }

    func copySettings() async {
        await commit()
        await library.copySettings(from: photo)
    }

    func pasteSettings() async {
        await commit()
        await library.pasteSettings(to: [photo], reload: false)    // reloaded below
        checkpointAfterExternalChange()
        await reloadFromHistory()
    }

    /// Every edit of this photo back to its default: sliders, masks, spots, curve and presets. One undo step.
    func resetEverything(redoing: Bool = false) async {
        let kept = extras
        await commit()
        let before = values
        guard let r = try? await engine.call("reset_history", ["imgid": photo.id]), !r.isError,
              let d = try? r.decodeJSON() as? [String: Any],
              let id = d["snapshot"] as? Int, let end = d["history_end"] as? Int else {
            status = "Could not reset this photo"
            return
        }
        undoStack.append(UndoStep(values: before, preset: nil, reset: Snapshot(id: id, historyEnd: end), extras: kept))
        if !redoing { redoStack.removeAll() }
        sync()
        library.photoEdited(photo, ownPicture: true)
        await reloadFromHistory()
    }

    /// Go to a step of the history ("go") or bring back a saved version ("restore"). One undo step.
    func changeHistory(_ move: Move, redoing: Bool = false) async {
        let kept = extras
        await commit()
        let before = values
        var args: [String: Any] = ["imgid": photo.id, "action": move.action, "end": move.end]
        if let name = move.name { args["name"] = name }
        guard let r = try? await engine.call("change_history", args), !r.isError,
              let d = try? r.decodeJSON() as? [String: Any],
              let id = d["snapshot"] as? Int, let end = d["history_end"] as? Int else {
            status = "Could not change the history"
            return
        }
        // what a reset answers, so undo puts it back the same way
        undoStack.append(UndoStep(values: before, preset: nil, reset: Snapshot(id: id, historyEnd: end), move: move, extras: kept))
        if !redoing { redoStack.removeAll() }
        sync()
        library.photoEdited(photo, ownPicture: true)
        await reloadFromHistory()
    }

    struct HistoryList { var steps: [(name: String, end: Int)] = []; var current = -1; var versions: [String] = [] }

    func history() async -> HistoryList? {
        await commit()
        guard let r = try? await engine.call("list_history", ["imgid": photo.id]), !r.isError,
              let d = try? r.decodeJSON() as? [String: Any] else { return nil }
        var list = HistoryList()
        list.steps = (d["steps"] as? [[String: Any]] ?? []).compactMap { s in
            guard let name = s["name"] as? String, let end = s["end"] as? Int else { return nil }
            return (name, end)
        }
        list.current = d["current"] as? Int ?? -1
        list.versions = d["versions"] as? [String] ?? []
        return list
    }

    /// Save or delete a named version.
    func changeVersion(_ action: String, _ name: String) async {
        guard let r = try? await engine.call("change_history", ["imgid": photo.id, "action": action, "name": name]) else { return }
        if r.isError { status = action == "save" ? "Could not save that version" : "Could not delete that version" }
    }

    private func restoreReset(_ s: Snapshot) async {
        _ = try? await engine.call("reset_history", ["imgid": photo.id, "snapshot": s.id, "history_end": s.historyEnd])
        library.photoEdited(photo, ownPicture: true)
        await reloadFromHistory()
    }

    private func checkpointAfterExternalChange() {
        undoStack.append(UndoStep(values: values, preset: nil, extras: extras)); redoStack.removeAll(); sync()
    }
}

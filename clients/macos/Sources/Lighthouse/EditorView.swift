import AppKit
import Foundation
import LighthouseCore
import SwiftUI

struct EditorView: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo
    let engine: Engine
    let onExport: () -> Void
    let onClose: () -> Void
    let onNeighbor: (Int) -> Void
    let onOpen: (Photo) -> Void
    @State private var model: EditorModel
    @State private var showPanel = ProcessInfo.processInfo.environment["LIGHTHOUSE_NO_PANEL"] == nil
    @State private var tool: EditorTool?
    @FocusState private var focused: Bool

    init(photo: Photo, engine: Engine, onExport: @escaping () -> Void, onClose: @escaping () -> Void,
         onNeighbor: @escaping (Int) -> Void, onOpen: @escaping (Photo) -> Void) {
        self.photo = photo
        self.engine = engine
        self.onExport = onExport
        self.onClose = onClose
        self.onNeighbor = onNeighbor
        self.onOpen = onOpen
        _model = State(initialValue: EditorModel(photo: photo, engine: engine, library: .shared))
        // for screenshots: `--section local|curve|spots|hsl|grading` opens that tool
        let start: EditorTool? = switch LibraryModel.shared.options.section {
        case "local": .masks
        case "curve": .curve
        case "spots": .heal
        case "hsl": .color
        case "grading": .grading
        default: nil
        }
        _tool = State(initialValue: start)
    }

    private var amountBar: some View {
        HStack(spacing: 10) {
            Text("Preset Amount")
            Slider(value: Binding(get: { model.presetAmount }, set: { model.setAmount($0) }), in: 0...200)
                .frame(width: 220).accessibilityLabel("Preset amount")
            Text("\(Int(model.presetAmount.rounded()))%").monospacedDigit().frame(width: 44, alignment: .trailing)
            Button("Done") { model.endAmount() }
        }
        .padding(.horizontal, 14).padding(.vertical, 7)
        .background(.regularMaterial, in: Capsule())
    }

    /// What the app has to say, over the bottom of the photo: in the toolbar it pushed the tools out of sight.
    private var statusNote: some View {
        Text(model.status).font(.callout).multilineTextAlignment(.center).lineLimit(3)
            .padding(.horizontal, 14).padding(.vertical, 7)
            .lighthouseToast(cornerRadius: 14).frame(maxWidth: 480).allowsHitTesting(false)
    }

    var body: some View {
        VStack(spacing: 0) {
            if model.cropping { CropBar(model: model).padding(.vertical, 8) }     // above the photo, not over it
            ZStack(alignment: .bottom) {
                canvas
                if !model.cropping {
                    VStack(spacing: 8) {
                        if !model.status.isEmpty { statusNote }
                        if !model.amountEnds.isEmpty { amountBar }
                        RatingBar(photo: photo)
                    }
                    .padding(.bottom, 14)
                } else if !model.status.isEmpty { statusNote.padding(.bottom, 14) }
            }
            Filmstrip(current: photo, onOpen: onOpen).clipped()      // it would show through the panel beside it
        }
        .navigationTitle(photo.name)
        // keys a slider handles itself never reach these: Escape goes back, arrows move between photos
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onKeyPress(phases: [.down, .repeat]) { press in handleKey(press) }
        .inspector(isPresented: $showPanel) {
            DevelopPanel(model: model, tool: $tool).inspectorColumnWidth(min: 280, ideal: 320, max: 400)
        }
        .toolbar { toolbar }
        .alert(model.subjectOffer == "lighthouse-inpaint" ? "Download the fill model?"
               : model.subjectOffer == "lighthouse-depth" ? "Download the depth model?" : "Download the subject selection model?", isPresented: Binding(get: { model.subjectOffer != nil },
                                                                              set: { if !$0 { model.subjectOffer = nil } })) {
            Button("Download") { model.downloadSubjectModel() }
            Button("Not now", role: .cancel) { model.subjectOffer = nil }
        } message: {
            Text(model.subjectOffer == "lighthouse-inpaint"
                 ? "Lighthouse fills in what you remove on this computer; nothing about your photos is sent anywhere. It needs a model (208 MB) downloaded once, from Hugging Face."
                 : model.subjectOffer == "lighthouse-depth"
                 ? "Lighthouse works out how far away things are on this computer; nothing about your photos is sent anywhere. It needs a model (99 MB) downloaded once, from Hugging Face."
                 : "Lighthouse finds the subject on this computer; nothing about your photos is sent anywhere. It needs model files (about 500 MB) downloaded once, from GitHub and Hugging Face.")
        }
        // The viewer stays on screen while the photos change under it: building its panels and sliders again for each
        // photo cost about half a second of main-thread layout. A new photo gets a new model, the views stay.
        .task(id: photo.id) {
            if model.photo.id != photo.id {
                let old = model
                Task { await old.commit() }   // an edit still waiting is not lost
                let next = EditorModel(photo: photo, engine: engine, library: .shared)
                next.fitLevel = old.fitLevel   // the window is the same size
                model = next
            }
            library.activeEditor = model
            await model.load()
            applyTool()              // a new photo's model knows nothing of the tool that is open
            focused = true
            if let what = library.developNext { library.developNext = nil; develop(what) }
        }
        .onChange(of: tool, initial: true) { _, t in
            applyTool()
            if t != nil { showPanel = true; model.cropping = false }
        }
        .onChange(of: model.cropping) { _, on in if on { tool = nil } }
        .onAppear { library.opened = photo }
        .onDisappear { model.forgetMask(); Task { await model.commit() }; if library.activeEditor === model { library.activeEditor = nil } }   // an edit still waiting is not lost
        .onReceive(NotificationCenter.default.publisher(for: .undoEdit)) { _ in model.undo() }
        .onReceive(NotificationCenter.default.publisher(for: .redoEdit)) { _ in model.redo() }
        .onReceive(NotificationCenter.default.publisher(for: .develop)) { n in if let w = n.object as? String { develop(w) } }
        .onReceive(NotificationCenter.default.publisher(for: .copySettings)) { _ in Task { await model.copySettings() } }
        .onReceive(NotificationCenter.default.publisher(for: .pasteSettings)) { _ in Task { await model.pasteSettings() } }
        .onReceive(NotificationCenter.default.publisher(for: .resetEdits)) { _ in Task { await model.resetEverything() } }
    }

    private func applyTool() {
        model.stopPicking()
        model.healing = tool == .heal
        model.placingSpots = tool == .heal          // opened to place spots: ready for the first click
        model.masking = tool == .masks
        if tool == .masks { model.beginMasking() }
    }

    // MARK: - picture

    private var canvas: some View { EditorCanvas(model: model) }

    // MARK: - keys and toolbar

    /// One photo per key press, and a held key flips through them: a repeat waits until the last photo has begun
    /// to show (and for a short interval), so a held key does not queue up a renders nobody sees.
    @State private var lastStep = Date.distantPast
    private func stepPhoto(_ delta: Int, repeating: Bool) {
        let now = Date()
        if repeating && now.timeIntervalSince(lastStep) < 0.14 { return }
        lastStep = now
        onNeighbor(delta)
    }

    private func handleKey(_ press: KeyPress) -> KeyPress.Result {
        // Option and the arrows move what the open tool has selected (crop frame, spot or mask); with Shift they size it
        // (Command for fine steps). Option-Return places a spot in the middle, for work without a pointer
        if press.modifiers.contains(.option) {
            if press.key == .return && model.placingSpots {
                model.editSpots { $0.addInMiddle(of: model.displayedAspect) }
                return .handled
            }
            let step: (Int, Int)? = switch press.key {
            case .leftArrow: (-1, 0)
            case .rightArrow: (1, 0)
            case .upArrow: (0, -1)
            case .downArrow: (0, 1)
            default: nil
            }
            let resize = press.modifiers.contains(.shift), fine = press.modifiers.contains(.command)
            if let (dx, dy) = step, model.cropping {
                model.checkpoint()
                model.setCrop(CropMath.nudge(model.cropRect, dx: dx, dy: dy, resize: resize, fine: fine))
                return .handled
            }
            if let (dx, dy) = step, model.placingSpots {
                model.editSpots { $0.nudge(dx: dx, dy: dy, resize: resize, fine: fine) }
                return .handled
            }
            if let (dx, dy) = step, let cur = model.shownMask {
                let moved = MaskGeometry.nudge(cur, dx: dx, dy: dy, resize: press.modifiers.contains(.shift), fine: press.modifiers.contains(.command))
                model.editLocal(cur.k) { $0 = moved }
                return .handled
            }
        }
        switch press.key {
        case .delete where model.healing, .deleteForward where model.healing:
            if model.spotSet.current != nil { model.editSpots { $0.removeSelected() } }
            return .handled
        case .delete where model.masking, .deleteForward where model.masking:
            model.removeSelectedMask()
            return .handled
        case .escape:
            if model.stopPicking() {} else if tool != nil { tool = nil } else if model.cropping { model.cropping = false } else { onClose() }
            return .handled
        case .leftArrow, .upArrow: stepPhoto(-1, repeating: press.phase == .repeat); return .handled
        case .rightArrow, .downArrow: stepPhoto(1, repeating: press.phase == .repeat); return .handled
        case .home, .end:
            let strip = library.filmstrip
            if let p = press.key == .home ? strip.first : strip.last { onOpen(p) }
            return .handled
        default: break
        }
        // Caps Lock turns on auto advance, so it must not stop the keys from working
        guard press.modifiers.subtracting([.capsLock, .numericPad]).isEmpty else { return .ignored }
        if model.cropping {          // X is Reject everywhere else
            switch press.characters.lowercased() {
            case "x": model.swapCropShape(); return .handled
            case "o": model.nextCropGuide(); return .handled
            default: break
            }
        }
        switch press.characters {
        case "\\": model.showBefore.toggle(); return .handled
        case "y", "Y": model.comparing.toggle(); return .handled
        case "j", "J": model.showClipping.toggle(); return .handled
        case "z", "Z": model.zoom100.toggle(); return .handled
        case "c", "C", "r", "R": model.cropping.toggle(); return .handled
        case "l", "L": library.lightsOut(); return .handled
        case "w", "W": model.pickingWhite.toggle(); return .handled
        case "+", "=": model.zoomBy(1); return .handled
        case "-": model.zoomBy(-1); return .handled
        default:
            guard library.handleRatingKey(press.characters, for: [photo]) else { return .ignored }
            library.advance(after: [photo])
            return .handled
        }
    }

    @ToolbarContentBuilder private var toolbar: some ToolbarContent {
        ToolbarItem(placement: .navigation) {
            Button { onClose() } label: { Label("Library", systemImage: "chevron.left") }
                .help("Back to the library (Esc)")
        }
        ToolbarItemGroup {
            Button { model.undo() } label: { Label("Undo", systemImage: "arrow.uturn.backward") }
                .disabled(model.undoCount == 0).help("Undo the last edit (⌘Z)")
            Button { model.redo() } label: { Label("Redo", systemImage: "arrow.uturn.forward") }
                .disabled(model.redoCount == 0).help("Redo (⇧⌘Z)")
            HistoryButton(model: model)
        }
        ToolbarItemGroup {
            Toggle(isOn: $model.showBefore) { Text("Before") }
                .help("Show the original (\\)")
            Toggle(isOn: $model.comparing) { Text("Compare") }
                .help("Before and after side by side; drag the line (Y)")
        }
        ToolbarItem {
            Menu(model.proofProfile.isEmpty ? "Proof" : "Proofing") {
                Picker("Profile", selection: $model.proofProfile) {
                    Text("Off").tag("")
                    ForEach(model.proofProfiles, id: \.path) { Text($0.name).tag($0.path) }
                }
                Toggle("Gray Out Colors It Cannot Print", isOn: $model.proofWarn)
                Text("Screen profile: \(NSScreen.main?.colorSpace?.localizedName ?? "sRGB")")
            }
            .help("Soft proof: see how the photo will print")
            .task { await model.loadProofProfiles() }
        }
        ToolbarItem {
            Picker("Zoom", selection: $model.zoom100) {
                Text("Fit").tag(false)
                Text(model.zoom100 ? "\(Int((model.zoomLevel * 100).rounded()))%" : "100%").tag(true)
            }
            .pickerStyle(.segmented).help("Fit or 100% (Z)")
        }
        ToolbarItemGroup {
            Menu {
                ForEach(LibraryModel.transforms, id: \.op) { t in
                    Button(t.title) { Task { await library.transform(t.op, [model.photo]) } }
                }
            } label: { Label("Rotate and Flip", systemImage: "rotate.right") }
                .help("Rotate and flip")
            Menu {
                Button("Copy Settings") { Task { await model.copySettings() } }
                Button("Paste Settings") { Task { await model.pasteSettings() } }
                    .disabled(library.clipboard == nil)
                Button("Previous Settings") { Task { await library.applyPrevious() } }
                Button("Sync to Selection") { Task { await library.syncSettings() } }
                Divider()
                Button("Merge to HDR") { Task { await model.commit(); await library.mergeSelected(mode: "hdr") } }
                Button("Stitch Panorama") { Task { await model.commit(); await library.mergeSelected(mode: "panorama") } }
                if model.isMerged {
                    Button("Merge Settings…") { Task { await library.editMerge(model.photo) } }
                }
                Divider()
                Button("QR Code for Tablet or Phone…") { library.companionTurnOn = true; library.showCompanion = true }
                Divider()
                Button("Reset All Edits", role: .destructive) { Task { await model.resetEverything() } }
            } label: { Label("More", systemImage: "ellipsis.circle") }
                .help("Copy and paste settings, previous, sync, merge, tablet and reset")
        }
        ToolbarItem {
            Button { Task { await model.commit(); onExport() } } label: { Text("Export…") }
                .help("Export this photo (⇧⌘E)")
        }
        ToolbarItem {
            Button { showPanel.toggle() } label: { Label("Edit Panel", systemImage: "sidebar.trailing") }
                .help("Show or hide the edit panel")
        }
    }

    /// The Develop menu asks for a tool or a view by its name.
    private func develop(_ what: String) {
        if let t = EditorTool(rawValue: what) { tool = tool == t ? nil : t; return }
        switch what {
        case "crop": model.cropping.toggle()
        case "auto": Task { await model.autoAdjust() }
        case "bw": model.checkpoint(); model.toggleBlackAndWhite()
        case "white": model.pickingWhite.toggle()
        case "before": model.showBefore.toggle()
        case "compare": model.comparing.toggle()
        case "clipping": model.showClipping.toggle()
        case "zoom": model.zoom100.toggle()
        case "panel": showPanel.toggle()
        default: break
        }
    }
}

extension Notification.Name {
    static let undoEdit = Notification.Name("LighthouseUndoEdit")
    static let redoEdit = Notification.Name("LighthouseRedoEdit")
    static let copySettings = Notification.Name("LighthouseCopySettings")
    static let pasteSettings = Notification.Name("LighthousePasteSettings")
    static let develop = Notification.Name("LighthouseDevelop")
    static let resetEdits = Notification.Name("LighthouseResetEdits")
}

/// The picture and what is drawn on it. It is a view of its own so that a new picture (many a second while a slider moves)
/// redraws this and not the toolbar, the panel and the filmstrip with it.
struct EditorCanvas: View {
    @Bindable var model: EditorModel
    @State private var pinched = 1.0
    @State private var viewport = CGSize.zero

    /// Zoom by `steps` around `point` (the pointer, from the canvas's top-left corner): that part of the photo stays under it.
    private func zoom(_ steps: Double, at point: CGPoint) {
        if let f = model.photoFraction(at: point, viewport: viewport) {
            model.zoomAnchor = ZoomAnchor(fx: f.0, fy: f.1, view: point)
        }
        model.zoomBy(steps)
    }

    var body: some View {
        ZStack {
            Color(white: 0.235)       // neutral: a light or colored surround changes how the photo looks
            if model.displayedAspect.width > 0 {
                if model.zoom100, let img = model.displayed { zoomed(img) } else if !model.zoom100 { fitted }
            }
            if model.busy || model.working > 0 {
                ProgressView().controlSize(.small).padding(10).lighthouseGlass(cornerRadius: 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .padding(16)
            }
            if model.showBefore {
                Text("Before").font(.callout.weight(.semibold)).padding(.horizontal, 12).padding(.vertical, 6)
                    .lighthouseToast(cornerRadius: 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
                    .padding(16)
            }
        }
        // Option or Command and the scroll, and a pinch, zoom in both Fit and 100%
        .task {     // for screenshots: zoom around a point of the canvas, as the wheel would
            let o = LibraryModel.shared.options
            guard o.zoomAtX >= 0, o.zoomSteps != 0 else { return }
            while viewport.width < 50 || model.displayed == nil { try? await Task.sleep(nanoseconds: 200_000_000) }
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            zoom(o.zoomSteps, at: CGPoint(x: o.zoomAtX * viewport.width, y: o.zoomAtY * viewport.height))
        }
        .background(ZoomWheel(onZoom: { steps, at in zoom(steps, at: at) }, onPan: { dx, dy in model.panZoomed(dx, dy) }))
        .background(GeometryReader { geo in Color.clear.onChange(of: geo.size, initial: true) { _, s in viewport = s } })
        .simultaneousGesture(MagnifyGesture()
            .onChanged { g in
                let step = Foundation.log(Double(g.magnification) / pinched) / Foundation.log(1.25)
                pinched = Double(g.magnification)
                zoom(step, at: g.startLocation)
            }
            .onEnded { _ in pinched = 1 })
    }

    private var fitted: some View {
        ZStack {
            PictureLayer(model: model).accessibilityLabel(model.photo.name)
            if model.showClipping, let c = model.clipping, !model.showBefore {
                Image(nsImage: c).resizable().aspectRatio(contentMode: .fit)
            }
        }
        .aspectRatio(model.displayedAspect, contentMode: .fit)
        .overlay {
            if model.cropping { CropOverlay(model: model, imageSize: model.displayedAspect) }
            else { MaskOverlay(model: model, imageSize: model.displayedAspect) }
        }
        .overlay { if model.comparing, let before = model.before { CompareOverlay(model: model, before: before) } }
        .padding(12)
        .background(GeometryReader { geo in
            Color.clear.onChange(of: geo.size, initial: true) { _, size in model.updateFit(size) }
        })
        .onTapGesture(count: 2) { at in model.zoomIn(at: at) }
    }

    /// 1 image pixel to 1 screen pixel, scrollable; a zoom keeps the point under the pointer in place.
    private func zoomed(_ img: NSImage) -> some View {
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        // by the photo's own pixels, not the picture's: a thumbnail stands in until the full size arrives
        let edge = model.photoEdge, shown = Double(max(img.size.width, img.size.height))
        let k = (edge > 0 && shown > 0 ? edge / shown : 1) / scale * model.zoomLevel
        let size = CGSize(width: img.size.width * k, height: img.size.height * k)
        let overlay: NSImage? = (model.showClipping && !model.showBefore) ? model.clipping : nil
        _ = model.zoomAimed
        return ZoomedScroll(model: model, image: img, overlay: overlay, size: size, crisp: model.zoomLevel > 2,
                            onDoubleClick: { model.zoom100 = false })
            .overlay { MaskOverlay(model: model, imageSize: model.displayedAspect).clipped() }
    }
}

/// The picture, drawn by a layer that the model hands each new image to directly. Nothing in SwiftUI changes when a picture
/// arrives, so the interface does not wait on pictures.
struct PictureLayer: NSViewRepresentable {
    let model: EditorModel

    func makeNSView(context: Context) -> PictureNSView {
        let v = PictureNSView()
        model.pictureSink = { [weak v] in v?.show($0) }
        v.show(model.displayed)
        return v
    }

    func updateNSView(_ v: PictureNSView, context: Context) {
        // the viewer stays while the photo changes under it, and each photo has its own model
        model.pictureSink = { [weak v] in v?.show($0) }
        v.show(model.displayed)
    }

    static func dismantleNSView(_ v: PictureNSView, coordinator: ()) {}
}

final class PictureNSView: NSView {
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.contentsGravity = .resizeAspect
        layer?.magnificationFilter = .linear
        layer?.minificationFilter = .trilinear
        layer?.drawsAsynchronously = true
    }
    required init?(coder: NSCoder) { fatalError() }

    override func viewDidChangeBackingProperties() {
        super.viewDidChangeBackingProperties()
        layer?.contentsScale = window?.backingScaleFactor ?? 2
    }

    func show(_ image: NSImage?) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layer?.contents = image?.cgImage(forProposedRect: nil, context: nil, hints: nil)
        CATransaction.commit()
    }
}

/// The original over the edit, left of a line that can be dragged.
struct CompareOverlay: View {
    let model: EditorModel
    let before: NSImage

    var body: some View {
        GeometryReader { geo in
            let line = geo.size.width * model.compareAt
            ZStack(alignment: .topLeading) {
                Image(nsImage: before).resizable().frame(width: geo.size.width, height: geo.size.height)
                    .mask(alignment: .leading) { Rectangle().frame(width: line) }
                Rectangle().fill(.white).frame(width: 2, height: geo.size.height).offset(x: line - 1)
            }
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0).onChanged { g in
                model.compareAt = min(1, max(0, g.location.x / max(1, geo.size.width)))
            })
        }
        .accessibilityLabel("Before and after: drag to move the line")
    }
}

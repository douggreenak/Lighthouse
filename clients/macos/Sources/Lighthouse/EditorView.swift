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
    @State private var showPresets = false
    @State private var confirmReset = false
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
    }

    var body: some View {
        VStack(spacing: 0) {
            ZStack(alignment: .bottom) {
                canvas
                if model.cropping { CropBar(model: model).frame(maxHeight: .infinity, alignment: .top).padding(.top, 12) }
                else { RatingBar(photo: photo).padding(.bottom, 14) }
            }
            Filmstrip(current: photo, onOpen: onOpen)
        }
        .navigationTitle(photo.name)
        // keys a slider handles itself never reach these: Escape goes back, arrows move between photos
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onKeyPress(phases: .down) { press in handleKey(press) }
        .inspector(isPresented: $showPanel) {
            DevelopPanel(model: model).inspectorColumnWidth(min: 280, ideal: 320, max: 400)
        }
        .toolbar { toolbar }
        .confirmationDialog("Reset all edits of \(photo.name)?", isPresented: $confirmReset) {
            Button("Reset edits", role: .destructive) { Task { await model.resetEverything() } }
        } message: { Text("This removes every edit from the photo's history.") }
        .alert("Download the subject selection model?", isPresented: Binding(get: { model.subjectOffer != nil },
                                                                              set: { if !$0 { model.subjectOffer = nil } })) {
            Button("Download") { model.downloadSubjectModel() }
            Button("Not now", role: .cancel) { model.subjectOffer = nil }
        } message: {
            Text("Lighthouse finds the subject on this computer; nothing about your photos is sent anywhere. It needs a model file (a few hundred MB) downloaded once from GitHub.")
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
            await model.load()
            focused = true
        }
        .onAppear { library.opened = photo }
        .onDisappear { Task { await model.commit() } }   // an edit still waiting is not lost
        .onReceive(NotificationCenter.default.publisher(for: .undoEdit)) { _ in model.undo() }
        .onReceive(NotificationCenter.default.publisher(for: .redoEdit)) { _ in model.redo() }
        .onReceive(NotificationCenter.default.publisher(for: .copySettings)) { _ in Task { await model.copySettings() } }
        .onReceive(NotificationCenter.default.publisher(for: .pasteSettings)) { _ in Task { await model.pasteSettings() } }
        .onReceive(NotificationCenter.default.publisher(for: .resetEdits)) { _ in confirmReset = true }
    }

    // MARK: - picture

    private var canvas: some View { EditorCanvas(model: model) }

    // MARK: - keys and toolbar

    private func handleKey(_ press: KeyPress) -> KeyPress.Result {
        // Option and the arrows move the selected local mask; with Shift they turn and size it (Command for fine steps)
        if press.modifiers.contains(.option) {
            let step: (Int, Int)? = switch press.key {
            case .leftArrow: (-1, 0)
            case .rightArrow: (1, 0)
            case .upArrow: (0, -1)
            case .downArrow: (0, 1)
            default: nil
            }
            if let (dx, dy) = step, let cur = model.shownMask {
                let moved = MaskGeometry.nudge(cur, dx: dx, dy: dy, resize: press.modifiers.contains(.shift), fine: press.modifiers.contains(.command))
                model.editLocal(cur.k) { $0 = moved }
                return .handled
            }
        }
        switch press.key {
        case .escape: if model.cropping { model.cropping = false } else { onClose() }; return .handled
        case .leftArrow, .upArrow: onNeighbor(-1); return .handled
        case .rightArrow, .downArrow: onNeighbor(1); return .handled
        default: break
        }
        guard press.modifiers.isEmpty else { return .ignored }
        switch press.characters {
        case "\\": model.showBefore.toggle(); return .handled
        case "j", "J": model.showClipping.toggle(); return .handled
        case "z", "Z": model.zoom100.toggle(); return .handled
        case "c", "C": model.cropping.toggle(); return .handled
        case "+", "=": model.zoomBy(1); return .handled
        case "-": model.zoomBy(-1); return .handled
        default: return library.handleRatingKey(press.characters, for: [photo]) ? .handled : .ignored
        }
    }

    @ToolbarContentBuilder private var toolbar: some ToolbarContent {
        ToolbarItem(placement: .navigation) {
            Button { onClose() } label: { Label("Library", systemImage: "chevron.left") }
                .help("Back to the library (Esc)")
        }
        ToolbarItem {
            Text(model.status).font(.caption).foregroundStyle(.secondary).lineLimit(1)
        }
        ToolbarItemGroup {
            Button { model.undo() } label: { Label("Undo", systemImage: "arrow.uturn.backward") }
                .disabled(model.undoCount == 0).help("Undo the last edit (⌘Z)")
            Button { model.redo() } label: { Label("Redo", systemImage: "arrow.uturn.forward") }
                .disabled(model.redoCount == 0).help("Redo (⇧⌘Z)")
        }
        ToolbarItemGroup {
            Toggle(isOn: $model.showBefore) { Label("Before", systemImage: "rectangle.lefthalf.inset.filled") }
                .help("Show the original (\\)")
            Toggle(isOn: $model.showClipping) { Label("Clipping", systemImage: "exclamationmark.triangle") }
                .help("Show clipped shadows in blue and highlights in red (J)")
            Picker("Zoom", selection: $model.zoom100) {
                Text("Fit").tag(false)
                Text(model.zoom100 ? "\(Int((model.zoomLevel * 100).rounded()))%" : "100%").tag(true)
            }
            .pickerStyle(.segmented).help("Fit or 100% (Z)")
        }
        ToolbarItemGroup {
            Toggle(isOn: $model.cropping) { Label("Crop", systemImage: "crop") }
                .help("Crop and straighten (C)")
            Button { Task { await model.autoAdjust() } } label: { Label("Auto", systemImage: "wand.and.sparkles") }
                .help("Set the tone sliders to recommended values for this photo (⌘U)")
                .keyboardShortcut("u", modifiers: .command)
            Button { showPresets.toggle() } label: { Label("Presets", systemImage: "wand.and.stars") }
                .help("Presets")
                .popover(isPresented: $showPresets, arrowEdge: .bottom) {
                    PresetsView(onApply: { await model.apply($0) }, onSave: { await model.saveAsPreset($0) })
                }
            Menu {
                Button("Copy Settings") { Task { await model.copySettings() } }
                Button("Paste Settings") { Task { await model.pasteSettings() } }
                    .disabled(library.clipboard == nil)
                Divider()
                Button("Reset All Edits…", role: .destructive) { confirmReset = true }
            } label: { Label("Settings", systemImage: "doc.on.clipboard") }
                .help("Copy and paste settings, or reset")
        }
        ToolbarItemGroup {
            Button { Task { await model.commit(); onExport() } } label: {
                Label("Export", systemImage: "square.and.arrow.up")
            }
            .help("Export this photo")
            Button { showPanel.toggle() } label: { Label("Develop Panel", systemImage: "sidebar.trailing") }
                .help("Show or hide the develop panel")
        }
    }
}

extension Notification.Name {
    static let undoEdit = Notification.Name("LighthouseUndoEdit")
    static let redoEdit = Notification.Name("LighthouseRedoEdit")
    static let copySettings = Notification.Name("LighthouseCopySettings")
    static let pasteSettings = Notification.Name("LighthousePasteSettings")
    static let resetEdits = Notification.Name("LighthouseResetEdits")
}

/// The picture and what is drawn on it. It is a view of its own so that a new picture (many a second while a slider moves)
/// redraws this and not the toolbar, the panel and the filmstrip with it.
struct EditorCanvas: View {
    @Bindable var model: EditorModel
    @State private var pinched = 1.0

    var body: some View {
        ZStack {
            Color(nsColor: .underPageBackgroundColor)
            if model.displayedAspect.width > 0 {
                if model.zoom100, let img = model.displayed { zoomed(img) } else if !model.zoom100 { fitted }
            }
            if model.busy {
                ProgressView().controlSize(.small).padding(10).lighthouseGlass(cornerRadius: 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .padding(16)
            }
            if model.showBefore {
                Text("Before").font(.callout.weight(.semibold)).padding(.horizontal, 12).padding(.vertical, 6)
                    .lighthouseGlass(cornerRadius: 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
                    .padding(16)
            }
        }
        // Option or Command and the scroll, and a pinch, zoom in both Fit and 100%
        .background(ZoomWheel { model.zoomBy($0) })
        .simultaneousGesture(MagnifyGesture()
            .onChanged { g in
                let step = Foundation.log(Double(g.magnification) / pinched) / Foundation.log(1.25)
                pinched = Double(g.magnification)
                model.zoomBy(step)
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
        .padding(12)
        .background(GeometryReader { geo in
            Color.clear.onChange(of: geo.size, initial: true) { _, size in model.updateFit(size) }
        })
        .onTapGesture(count: 2) { model.zoom100 = true }
    }

    /// 1 image pixel to 1 screen pixel, scrollable.
    private func zoomed(_ img: NSImage) -> some View {
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        let size = CGSize(width: img.size.width / scale * model.zoomLevel, height: img.size.height / scale * model.zoomLevel)
        return GeometryReader { geo in
            ScrollView([.horizontal, .vertical]) {
                ZStack {
                    Image(nsImage: img).resizable().interpolation(model.zoomLevel > 2 ? .none : .high)
                        .frame(width: size.width, height: size.height)
                    if model.showClipping, let c = model.clipping, !model.showBefore {
                        Image(nsImage: c).resizable().frame(width: size.width, height: size.height)
                    }
                }
                .frame(minWidth: geo.size.width, minHeight: geo.size.height)     // centered while smaller than the window
                .onTapGesture(count: 2) { model.zoom100 = false }
            }
        }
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

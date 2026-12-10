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
                RatingBar(photo: photo).padding(.bottom, 14)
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
        case .escape: onClose(); return .handled
        case .leftArrow, .upArrow: onNeighbor(-1); return .handled
        case .rightArrow, .downArrow: onNeighbor(1); return .handled
        default: break
        }
        guard press.modifiers.isEmpty else { return .ignored }
        switch press.characters {
        case "\\": model.showBefore.toggle(); return .handled
        case "j", "J": model.showClipping.toggle(); return .handled
        case "z", "Z": model.zoom100.toggle(); return .handled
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

    var body: some View {
        ZStack {
            Color(nsColor: .underPageBackgroundColor)
            if let img = model.displayed {
                if model.zoom100 { zoomed(img) } else { fitted(img) }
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
    }

    private func fitted(_ img: NSImage) -> some View {
        ZStack {
            Image(nsImage: img).resizable().aspectRatio(contentMode: .fit)
                .accessibilityLabel(model.photo.name)
            if model.showClipping, let c = model.clipping, !model.showBefore {
                Image(nsImage: c).resizable().aspectRatio(contentMode: .fit)
            }
        }
        .overlay { MaskOverlay(model: model, imageSize: img.size) }
        .padding(12)
        .background(GeometryReader { geo in
            Color.clear.onChange(of: geo.size, initial: true) { _, size in
                let scale = NSScreen.main?.backingScaleFactor ?? 2
                if img.size.width > 0, img.size.height > 0 {
                    model.fitLevel = min((size.width - 24) / (img.size.width / scale), (size.height - 24) / (img.size.height / scale))
                }
            }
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
        .background(ZoomWheel { model.zoomBy($0) })
        .gesture(MagnifyGesture().onEnded { v in model.zoomBy(Foundation.log(Double(v.magnification)) / Foundation.log(1.25)) })
    }
}

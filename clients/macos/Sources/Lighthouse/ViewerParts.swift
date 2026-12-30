import LighthouseCore
import SwiftUI
import UniformTypeIdentifiers

/// Stars, reject and color labels for one photo (used under the picture).
struct RatingBar: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo

    var body: some View {
        HStack(spacing: 14) {
            HStack(spacing: 2) {
                ForEach(1...5, id: \.self) { n in
                    Button {
                        library.setRating(n == photo.rating && !photo.rejected ? 0 : n, for: [photo])
                    } label: {
                        Image(systemName: n <= photo.rating && !photo.rejected ? "star.fill" : "star")
                            .foregroundStyle(photo.rejected ? Color.secondary : Color.yellow)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Rate \(n) star\(n == 1 ? "" : "s")")
                }
            }
            Button { library.toggleFlag(for: [photo]) } label: {
                Image(systemName: photo.flagged ? "flag.fill" : "flag")
                    .foregroundStyle(photo.flagged ? Color.blue : Color.secondary)
            }
            .buttonStyle(.plain).help(photo.flagged ? "Remove the flag (P)" : "Flag as a pick (P)")
            .accessibilityLabel(photo.flagged ? "Remove the flag" : "Flag as a pick")
            Button { library.toggleReject(for: [photo]) } label: {
                Image(systemName: photo.rejected ? "flag.slash.fill" : "flag.slash")
                    .foregroundStyle(photo.rejected ? Color.red : Color.secondary)
            }
            .buttonStyle(.plain).help(photo.rejected ? "Remove the reject (X)" : "Reject (X)")
            .accessibilityLabel(photo.rejected ? "Remove the reject" : "Reject")
            HStack(spacing: 6) {
                ForEach(labelColors, id: \.self) { c in
                    Button { library.toggleLabel(c, for: [photo]) } label: {
                        Circle().fill(labelColor(c)).frame(width: 12, height: 12)
                            .overlay(Circle().strokeBorder(.primary.opacity(photo.labels.contains(c) ? 0.9 : 0), lineWidth: 2))
                            .opacity(photo.labels.contains(c) ? 1 : 0.45)
                    }
                    .buttonStyle(.plain).help("\(c.capitalized) label")
                }
            }
        }
        .padding(.horizontal, 14).padding(.vertical, 7)
        .lighthouseGlass(cornerRadius: 16)
    }
}

func labelColor(_ name: String) -> Color {
    switch name {
    case "red": return .red
    case "yellow": return .yellow
    case "green": return .green
    case "blue": return .blue
    case "purple": return .purple
    default: return .gray
    }
}

/// The photos of the grid as a strip, oldest first, to move between them without leaving the viewer.
struct Filmstrip: View {
    @Environment(LibraryModel.self) private var library
    let current: Photo
    let onOpen: (Photo) -> Void

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                LazyHStack(spacing: 6) {
                    ForEach(library.filmstrip) { photo in
                        FilmstripCell(photo: photo, isCurrent: photo.id == current.id)
                            .onTapGesture { tap(photo) }
                            .onMiddleClick { library.toggleFlag(for: [photo]) }
                            .id(photo.id)
                    }
                }
                .padding(.horizontal, 12).padding(.vertical, 8)
            }
            .onAppear { proxy.scrollTo(current.id, anchor: .center) }
            .onChange(of: current.id) { withAnimation { proxy.scrollTo(current.id, anchor: .center) } }
        }
        .frame(height: 78)
        .background(.bar)
        .background(SidewaysWheel())
    }

    /// A click opens the photo; ⌘-click and ⇧-click pick several (for an HDR merge or a panorama) and leave it open.
    private func tap(_ photo: Photo) {
        let mods = NSEvent.modifierFlags
        if mods.contains(.command) {
            if library.selection.isEmpty { library.selection = [current.id] }
            if library.selection.contains(photo.id) && photo.id != current.id { library.selection.remove(photo.id) }
            else { library.selection.insert(photo.id) }
        } else if mods.contains(.shift), let a = library.filmstrip.firstIndex(where: { $0.id == current.id }),
                  let b = library.filmstrip.firstIndex(where: { $0.id == photo.id }) {
            library.selection = Set(library.filmstrip[min(a, b)...max(a, b)].map(\.id))
        } else {
            library.selection = []
            onOpen(photo)
        }
    }
}

struct FilmstripCell: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo
    let isCurrent: Bool

    var body: some View {
        ZStack {
            Rectangle().fill(.quaternary)
            if let img = photo.thumbnail { Image(nsImage: img).resizable().aspectRatio(contentMode: .fill).accessibilityLabel(photo.name) }
            else if !photo.thumbnailFailed { ProgressView().controlSize(.mini) }
        }
        .frame(width: 78, height: 60)
        .clipShape(RoundedRectangle(cornerRadius: 5))
        .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(Color.accentColor, lineWidth: isCurrent ? 3 : 0))
        .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(Color.accentColor.opacity(0.6), lineWidth: !isCurrent && library.selection.contains(photo.id) ? 2 : 0))
        .opacity(photo.rejected ? 0.4 : 1)
        .onAppear { library.loader.appeared(photo) }
        .onDisappear { library.loader.disappeared(photo) }
        // a cell still blank after it appeared asks again, whatever happened to the first request
        .task(id: photo.thumbnail == nil) { if photo.thumbnail == nil { library.loader.want(photo) } }
    }
}

/// Browse, apply, save and import presets (saved styles).
struct PresetsView: View {
    @Environment(LibraryModel.self) private var library
    let onApply: (Preset) async -> Void
    let onSave: ((String) async -> Bool)?
    var onLook: ((Preset?) -> Void)? = nil          // the preset under the pointer, nil when it leaves
    var onAdaptive: ((String, [String: Double]) -> Void)? = nil     // a preset for the sky or subject, for one open photo
    @State private var query = ""
    @State private var camerasOpen = false
    @State private var naming = false
    @State private var newName = ""
    @State private var importing = false

    private var shown: [Preset] {
        let q = query.trimmingCharacters(in: .whitespaces)
        return library.presets.filter {
            q.isEmpty || $0.title.localizedCaseInsensitiveContains(q) || $0.group.localizedCaseInsensitiveContains(q)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            TextField("Search presets", text: $query).textFieldStyle(.roundedBorder).padding(10)
            List {
                let adaptive = LocalAdjustment.adaptive.filter {
                    query.isEmpty || $0.title.localizedCaseInsensitiveContains(query) || "adaptive".localizedCaseInsensitiveContains(query)
                }
                if let onAdaptive, !adaptive.isEmpty {
                    Section("Adaptive") {
                        ForEach(adaptive, id: \.title) { a in
                            Button { onAdaptive(a.what, a.values) } label: { Text(a.title).frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle()) }
                                .buttonStyle(.plain)
                                .help(a.what == "depth" ? "Blurs more the farther from what you click; change it in Masks"
                                                      : "Finds the \(a.what) in this photo and adjusts only that; change it in Masks")
                        }
                    }
                }
                let mine = shown.filter { !$0.isBuiltIn }
                if !mine.isEmpty {
                    Section("My presets") { ForEach(mine) { row($0) } }
                }
                let groups = Dictionary(grouping: shown.filter { $0.isBuiltIn && !$0.isCamera }, by: \.group)
                ForEach(groups.keys.sorted { a, b in a == "looks" ? b != "looks" : b != "looks" && a < b }, id: \.self) { g in
                    Section(Preset.heading(g)) { ForEach(groups[g]!) { row($0) } }
                }
                // folded, unless something was searched for: they run to hundreds
                let cameras = Dictionary(grouping: shown.filter(\.isCamera), by: \.group)
                if !cameras.isEmpty {
                    DisclosureGroup(isExpanded: Binding(get: { camerasOpen || !query.isEmpty }, set: { camerasOpen = $0 })) {
                        ForEach(cameras.keys.sorted(), id: \.self) { g in
                            Section(Preset.heading(g)) { ForEach(cameras[g]!) { row($0) } }
                        }
                    } label: { Text("Camera styles").font(.headline) }
                }
                if shown.isEmpty { Text(query.isEmpty ? "No presets yet. Save the look of this photo, or import a file." : "No preset has that name.").foregroundStyle(.secondary) }
            }
            .listStyle(.plain)
            Divider()
            HStack {
                if onSave != nil {
                    Button("Save current…") { newName = ""; naming = true }
                }
                Button("Import…") { importing = true }
                Spacer()
                Text("\(library.presets.count) presets").font(.caption).foregroundStyle(.secondary)
            }
            .padding(10)
        }
        .frame(minWidth: 340, idealWidth: 340, maxWidth: .infinity)
        .frame(height: 440)
        .alert("Save preset", isPresented: $naming) {
            TextField("Name", text: $newName)
            Button("Save") {
                let n = newName.trimmingCharacters(in: .whitespaces)
                if !n.isEmpty, let onSave { Task { _ = await onSave(n) } }
            }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Saves the edits of this photo as a preset you can apply to others.") }
        .fileImporter(isPresented: $importing,
                      allowedContentTypes: [UTType(filenameExtension: "dtstyle") ?? .xml, .xml]) { result in
            if case .success(let url) = result { Task { await library.importPreset(url) } }
        }
    }

    private func row(_ p: Preset) -> some View {
        Button { Task { await onApply(p) } } label: {
            Text(p.title).frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { over in onLook?(over ? p : nil) }
    }
}


/// A newer release is available: show what is new, download it here, restart into it.
struct UpdateSheet: View {
    @Environment(LibraryModel.self) private var library
    let release: ReleaseInfo

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Lighthouse \(release.version.map(String.init).joined(separator: ".")) is available").font(.title3.bold())
            Text("You have \(lighthouseVersion). The full package is \(release.size / 1_048_576) MB\(release.deltaURL != nil ? "; Lighthouse downloads only the files that changed when it can, so it is often far less" : ""), and it is checked before it is installed. Your photos and library are not touched.")
                .foregroundStyle(.secondary)
            ScrollView { Text(plainNotes(release.notes)).frame(maxWidth: .infinity, alignment: .leading) }
                .frame(height: 160)
            if let p = library.updateProgress {
                ProgressView(value: p) { Text("Downloading…") }
            }
            HStack {
                Spacer()
                Button(library.updateProgress == nil ? "Later" : "Cancel") { library.cancelUpdate() }
                    .keyboardShortcut(.cancelAction)
                Button("Update and Restart") { library.installUpdate() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(library.updateProgress != nil)
            }
        }
        .padding(20)
        .frame(width: 460)
    }
}

/// The selected local adjustment's mask drawn over the fitted picture, with handles to drag. The geometry is in
/// `MaskGeometry`; a press that misses every handle passes through to the picture.
struct MaskOverlay: View {
    @State private var drawingOut = false   // a new gradient or radial is being drawn
    @State private var painting = false     // a stroke is being painted
    @State private var brushAt: CGPoint?    // where the mouse is over the photo, for the brush's circle
    @State private var pointerHidden = false
    @GestureState private var held = false  // the press is still down; it resets by itself when a drag is cancelled, which `onEnded` never hears of
    @Bindable var model: EditorModel
    let imageSize: CGSize   // only its shape is used

    /// A traced shape's nodes, [x, y, c1x, c1y, c2x, c2y] in fractions of the image, as a closed curve over `rect`.
    static func outlinePath(_ nodes: [[Double]], in rect: CGRect) -> Path {
        func at(_ x: Double, _ y: Double) -> CGPoint { CGPoint(x: rect.minX + x * rect.width, y: rect.minY + y * rect.height) }
        return Path { path in
            path.move(to: at(nodes[0][0], nodes[0][1]))
            for (i, n) in nodes.enumerated() {
                let next = nodes[(i + 1) % nodes.count]
                path.addCurve(to: at(next[0], next[1]), control1: at(n[4], n[5]), control2: at(next[2], next[3]))
            }
            path.closeSubpath()
        }
    }

    var body: some View {
        GeometryReader { geo in
            let rect = model.zoom100 ? model.zoomedRect : MaskGeometry.fit(view: geo.size, image: imageSize)
            if rect.width > 0 {
                SpotLayer(model: model, rect: rect)
            }
            if model.pickingSubject, rect.width > 0 {
                Rectangle().fill(Color.white.opacity(0.001)).frame(width: rect.width, height: rect.height)
                    .position(x: rect.midX, y: rect.midY)
                    .onTapGesture(coordinateSpace: .local) { p in
                        // the tap is in the rectangle's own space
                        model.pickSubject(Double(p.x / rect.width), Double(p.y / rect.height))
                    }
                    .onContinuousHover(coordinateSpace: .local) { phase in
                        switch phase {
                        case .active(let p): model.hoverSubject(CGPoint(x: p.x / rect.width, y: p.y / rect.height))
                        case .ended: model.hoverSubject(nil)
                        }
                    }
                    .accessibilityLabel("Click the subject")
                if let nodes = model.hoverOutline, nodes.count >= 3, nodes.allSatisfy({ $0.count == 6 }) {
                    let outline = Self.outlinePath(nodes, in: rect)
                    ZStack {
                        outline.fill(Color.red.opacity(0.25))
                        outline.stroke(Color.white, lineWidth: 1.5)
                    }
                    .allowsHitTesting(false)
                }
            }
            if model.straightening, rect.width > 0 {      // the panel's Angle, with the crop tool shut
                Canvas { ctx, _ in drawStraightenGuides(ctx, rect) }.allowsHitTesting(false)
            }
            if model.pickingWhite, rect.width > 0 {
                Rectangle().fill(Color.white.opacity(0.001)).frame(width: rect.width, height: rect.height)
                    .position(x: rect.midX, y: rect.midY)
                    .onTapGesture(coordinateSpace: .local) { p in
                        Task { await model.pickWhiteBalance(Double(p.x / rect.width), Double(p.y / rect.height)) }
                    }
                    .accessibilityLabel("Click something gray or white")
            }
            if let a = model.shownMask, rect.width > 0 {
                let hidden = model.peekingMask
                ZStack {
                    // a brush's canvas is nothing but the red. faded, not left undrawn: a canvas does not reliably redraw for a flag
                    Canvas { ctx, _ in var c = ctx; draw(a, rect, &c) }.opacity(hidden && a.kind == .brush ? 0 : 1).allowsHitTesting(false)
                    if a.kind == .raster {
                        let key = model.matteKey(a)
                        Color.clear.frame(width: 1, height: 1).task(id: key) { await model.loadMatte(key) }
                        if let img = model.mattes[key], !hidden {
                            Image(nsImage: img).resizable().frame(width: rect.width, height: rect.height)
                                .position(x: rect.midX, y: rect.midY)
                                .opacity(0.45).allowsHitTesting(false)
                        }
                    }
                    if a.kind == .brush {
                        // a press and drag on the photo paints the stroke
                        Rectangle().fill(Color.white.opacity(0.001)).frame(width: rect.width, height: rect.height)
                            .position(x: rect.midX, y: rect.midY)
                            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .named("mask"))
                                .updating($held) { _, state, _ in state = true }
                                .onChanged { v in
                                    guard let cur = model.shownMask else { return }
                                    var moved = cur
                                    if !painting {          // a press starts a new stroke; Option held takes away from the mask
                                        painting = true
                                        model.maskDragging = true
                                        moved.gap = false
                                        moved.beginStroke(subtract: !model.removing && model.erasingLocal != cur.k && model.shownPart == nil && NSEvent.modifierFlags.contains(.option))
                                    }
                                    MaskGeometry.paint(&moved, at: v.location, in: rect)
                                    brushAt = v.location
                                    if moved != cur { model.keepShown(moved) }
                                }
                                .onEnded { _ in painting = false; model.endMaskDrag() })
                            .onChange(of: held) { _, down in if !down { painting = false; model.endMaskDrag() } }     // a cancelled drag: the next press is a new stroke
                            .accessibilityLabel("Paint the brush stroke on the photo")
                    }
                    if MaskGeometry.unplaced(a) || drawingOut {
                        Rectangle().fill(Color.white.opacity(0.001)).frame(width: rect.width, height: rect.height)
                            .position(x: rect.midX, y: rect.midY)
                            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .named("mask"))
                                .updating($held) { _, state, _ in state = true }
                                .onChanged { v in
                                    guard let cur = model.shownMask else { return }
                                    drawingOut = true
                                    model.maskDragging = true
                                    let drawn = MaskGeometry.drawOut(cur, from: v.startLocation, to: v.location, in: rect)
                                    if drawn != cur { model.keepShown(drawn) }
                                }
                                .onEnded { _ in drawingOut = false; model.endMaskDrag() })
                            .onChange(of: held) { _, down in if !down { drawingOut = false; model.endMaskDrag() } }
                            .accessibilityLabel("Drag across the photo to place the mask")
                    }
                    // one small grabbable disc per handle, so a press anywhere else reaches the picture
                    ForEach(MaskGeometry.handles(a, in: rect).sorted { $0.key < $1.key }, id: \.key) { name, point in
                        Circle().fill(Color.white.opacity(0.001)).frame(width: 28, height: 28)
                            .contentShape(Circle())
                            .position(point)
                            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .named("mask"))
                                .onChanged { v in
                                    guard let cur = model.shownMask else { return }
                                    let moved = MaskGeometry.drag(cur, handle: name, to: v.location, in: rect)
                                    model.maskDragging = true
                                    model.keepShown(moved)
                                }
                                .updating($held) { _, state, _ in state = true }
                                .onEnded { _ in model.endMaskDrag() })
                            .onChange(of: held) { _, down in if !down { model.endMaskDrag() } }
                            .accessibilityLabel(a.kind == .gradient ? (name == "rotate" ? "Gradient angle handle" : "Gradient position handle")
                                                                    : (name == "center" ? "Radial center handle" : "Radial size handle"))
                    }
                    if a.kind == .brush, let at = brushAt {
                        brushRing(a, at: at, in: rect)
                    }
                }
                .coordinateSpace(name: "mask")
                // over the photo the brush's circle stands in for the mouse pointer; off it, the pointer is back
                .onContinuousHover(coordinateSpace: .named("mask")) { phase in
                    switch phase {
                    case .active(let p): brushAt = a.kind == .brush && rect.contains(p) ? p : nil
                    case .ended: if !painting { brushAt = nil }
                    }
                    hidePointer(brushAt != nil)
                }
                .onChange(of: painting) { _, on in if !on, let p = brushAt, !rect.contains(p) { brushAt = nil; hidePointer(false) } }
                .onDisappear { brushAt = nil; hidePointer(false) }
            }
            if model.pickRange != nil, rect.width > 0 {
                Rectangle().fill(Color.white.opacity(0.001)).frame(width: rect.width, height: rect.height)
                    .position(x: rect.midX, y: rect.midY)
                    .onTapGesture(coordinateSpace: .local) { p in model.pickedRange(Double(p.x / rect.width), Double(p.y / rect.height)) }
                    .accessibilityLabel("Click a spot on the photo")
            }
        }
    }

    private func hidePointer(_ hide: Bool) {
        guard hide != pointerHidden else { return }      // AppKit counts hides, so each one needs its own unhide
        pointerHidden = hide
        if hide { NSCursor.hide() } else { NSCursor.unhide() }
    }

    /// The brush's size and feather around the mouse.
    private func brushRing(_ a: LocalAdjustment, at p: CGPoint, in r: CGRect) -> some View {
        let outer = max(a.brushSize * Double(min(r.width, r.height)), 2), inner = outer * a.hardness
        return ZStack {
            Circle().stroke(.black.opacity(0.55), lineWidth: 3.5).frame(width: outer * 2, height: outer * 2)
            Circle().stroke(.white, lineWidth: 1.3).frame(width: outer * 2, height: outer * 2)
            if inner > 1.5 && outer - inner >= 2 {
                Circle().stroke(.white.opacity(0.7), lineWidth: 1).frame(width: inner * 2, height: inner * 2)
            }
            Circle().fill(.white).frame(width: 3, height: 3)
        }
        .position(p)
        .allowsHitTesting(false)
    }

    private func draw(_ a: LocalAdjustment, _ r: CGRect, _ ctx: inout GraphicsContext) {
        let hs = MaskGeometry.handles(a, in: r)
        var path = Path()
        if a.kind == .raster { return }      // drawn as a picture above
        if a.kind == .path {
            guard a.nodes.count >= 3 else { return }
            func at(_ x: Double, _ y: Double) -> CGPoint { CGPoint(x: Double(r.minX) + x * Double(r.width), y: Double(r.minY) + y * Double(r.height)) }
            path.move(to: at(a.nodes[0][0], a.nodes[0][1]))
            for (i, n) in a.nodes.enumerated() {
                let m = a.nodes[(i + 1) % a.nodes.count]
                path.addCurve(to: at(m[0], m[1]), control1: at(n[4], n[5]), control2: at(m[2], m[3]))
            }
            path.closeSubpath()
            ctx.clip(to: Path(r))
            ctx.stroke(path, with: .color(.black.opacity(0.55)), lineWidth: 4)
            ctx.stroke(path, with: .color(.white.opacity(0.95)), lineWidth: 1.5)
            return
        }
        if a.kind == .brush {
            guard !a.points.isEmpty else { return }
            func at(_ q: [Double]) -> CGPoint { CGPoint(x: Double(r.minX) + q[0] * Double(r.width), y: Double(r.minY) + q[1] * Double(r.height)) }
            ctx.clip(to: Path(r))
            // the painted mask as one flat red however often strokes overlap (they are drawn opaque into a layer that is laid
            // over the photo once); a stroke that takes away erases what is under it
            ctx.opacity = 0.35
            ctx.drawLayer { layer in
                for (i, pts) in a.strokes.enumerated() {
                    let b = a.strokeBrush(i)
                    var one = Path()
                    one.move(to: at(pts[0]))
                    if pts.count == 1 { one.addLine(to: CGPoint(x: at(pts[0]).x + 0.01, y: at(pts[0]).y)) }
                    for q in pts.dropFirst() { one.addLine(to: at(q)) }
                    var l = layer
                    l.blendMode = b.subtract ? .destinationOut : .normal
                    l.stroke(one, with: .color(Color(red: 1, green: 0.25, blue: 0.25)),
                             style: StrokeStyle(lineWidth: max(b.size * Double(min(r.width, r.height)) * 2, 2), lineCap: .round, lineJoin: .round))
                }
            }
            return
        }
        if a.kind == .gradient, let c = hs["anchor"], let rot = hs["rotate"] {
            let d = MaskGeometry.gradientDir(a.rotation)
            let len = Double(max(r.width, r.height)) * 2
            path.move(to: CGPoint(x: Double(c.x) - d.y * len, y: Double(c.y) + d.x * len))
            path.addLine(to: CGPoint(x: Double(c.x) + d.y * len, y: Double(c.y) - d.x * len))
            path.move(to: c)
            path.addLine(to: rot)
        } else if let c = hs["center"] {
            let u = MaskGeometry.ellipseAxes(a.rotation).u
            let unit = Double(min(r.width, r.height))
            let rx = max(a.radiusX * unit, 1), ry = max(a.radiusY * unit, 1)
            let oval = Path(ellipseIn: CGRect(x: -rx, y: -ry, width: 2 * rx, height: 2 * ry))
            let t = CGAffineTransform(translationX: c.x, y: c.y).rotated(by: atan2(u.y, u.x))
            path.addPath(oval, transform: t)
        }
        ctx.clip(to: Path(r))
        ctx.stroke(path, with: .color(.black.opacity(0.55)), lineWidth: 4)
        ctx.stroke(path, with: .color(.white), lineWidth: 1.5)
        for (_, h) in hs {
            let dot = Path(ellipseIn: CGRect(x: h.x - 6, y: h.y - 6, width: 12, height: 12))
            ctx.fill(dot, with: .color(.accentColor))
            ctx.stroke(dot, with: .color(.white), lineWidth: 1.5)
        }
    }
}

/// The spots drawn on the picture (a circle on each target, a dashed circle on its source), and the gesture that places them.
struct SpotLayer: View {
    @Bindable var model: EditorModel
    let rect: CGRect
    @State private var grab: (index: Int, source: Bool, start: Spot)?
    @State private var pressed = false

    var body: some View {
        ZStack {
            Canvas { ctx, _ in
                var c = ctx
                c.clip(to: Path(rect))
                let unit = Double(min(rect.width, rect.height))
                for (i, s) in (model.healing && !model.removing ? model.spotSet.spots : []).enumerated() {
                    let t = CGPoint(x: Double(rect.minX) + s.tx * Double(rect.width), y: Double(rect.minY) + s.ty * Double(rect.height))
                    let o = CGPoint(x: Double(rect.minX) + s.sx * Double(rect.width), y: Double(rect.minY) + s.sy * Double(rect.height))
                    let r = max(s.radius * unit, 3)
                    var line = Path(); line.move(to: t); line.addLine(to: o)
                    c.stroke(line, with: .color(.white.opacity(0.6)), lineWidth: 1)
                    for (p, dashed) in [(t, false), (o, true)] {
                        let ring = Path(ellipseIn: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r))
                        c.stroke(ring, with: .color(.black.opacity(0.55)), lineWidth: 4)
                        let chosen = i == model.spotSet.selected && !dashed
                        c.stroke(ring, with: .color(chosen ? .orange : .white), style: StrokeStyle(lineWidth: chosen ? 2.5 : 1.5, dash: dashed ? [5, 4] : []))
                    }
                }
            }
            .allowsHitTesting(false)
            if model.placingSpots {
                Rectangle().fill(Color.white.opacity(0.001)).frame(width: rect.width, height: rect.height)
                    .position(x: rect.midX, y: rect.midY)
                    .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .named("mask"))
                        .onChanged { v in
                            if !pressed {
                                // the press: take hold of a spot or of its source circle, or place a new spot
                                pressed = true
                                if let on = model.spotSet.hit(at: v.startLocation, in: rect) {
                                    model.spotSet.select(on.index)
                                    grab = (on.index, on.source, model.spotSet.spots[on.index])
                                } else { model.editSpots { $0.add(at: v.startLocation, in: rect) } }
                            }
                            if let g = grab, v.translation != .zero {
                                model.editSpots { $0.drag(g.index, source: g.source, from: g.start, by: v.translation, in: rect) }
                            }
                        }
                        .onEnded { _ in grab = nil; pressed = false })
                    .accessibilityLabel("Click to place a spot on the photo")
            }
        }
    }
}

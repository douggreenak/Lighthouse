import LighthouseCore
import SwiftUI

/// The right-hand inspector of the viewer: histogram, photo info, and every develop panel.
private struct InPopoutKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    /// True inside a tool popout, where a section shows its controls and no collapsible header.
    var inPopout: Bool {
        get { self[InPopoutKey.self] }
        set { self[InPopoutKey.self] = newValue }
    }
}

/// The tools that open from the top bar instead of living in the side panel.
enum EditorTool: String, CaseIterable, Identifiable {
    case masks, curve, heal, color, grading
    var id: String { rawValue }
    var title: String {
        switch self {
        case .masks: "Masking"
        case .curve: "Tone Curve"
        case .heal: "Spot Removal"
        case .color: "Color Mixer"
        case .grading: "Color Grading"
        }
    }
    var symbol: String {
        switch self {
        case .masks: "circle.lefthalf.filled"
        case .curve: "point.topleft.down.curvedto.point.bottomright.up"
        case .heal: "bandage"
        case .color: "drop.halffull"
        case .grading: "circle.lefthalf.filled.righthalf.striped.horizontal"
        }
    }
    /// The develop section whose sliders the popout shows, for the tools that are one.
    var sectionID: String? {
        switch self {
        case .color: "hsl"
        case .grading: "grading"
        default: nil
        }
    }
    static let sectionIDs = Set(allCases.compactMap(\.sectionID))
}

/// A tool's controls in a panel over the top right of the photo. It is not modal: the photo stays clickable (masks and
/// spots are placed on it), and the same top-bar button, Escape or the close button put it away.
struct ToolPopout: View {
    let tool: EditorTool
    @Bindable var model: EditorModel
    let onClose: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                Image(systemName: tool.symbol).foregroundStyle(Color.accentColor)
                Text(tool.title).font(.headline)
                Spacer()
                Button { onClose() } label: { Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary) }
                    .buttonStyle(.borderless).help("Close (Esc)").accessibilityLabel("Close \(tool.title)")
            }
            .padding(.horizontal, 14).padding(.vertical, 10)
            Divider()
            ScrollView {
                Group {
                    switch tool {
                    case .masks: LocalSection(model: model)
                    case .curve: CurveSection(model: model)
                    case .heal: SpotSection(model: model)
                    case .color, .grading:
                        if let section = Develop.sections.first(where: { $0.id == tool.sectionID }) {
                            SectionView(section: section, model: model)
                        }
                    }
                }
                .environment(\.inPopout, true)
            }
        }
        .frame(width: 340)
        .frame(maxHeight: 560)
        .fixedSize(horizontal: false, vertical: true)
        .lighthouseGlass(cornerRadius: 14)
        .shadow(color: .black.opacity(0.35), radius: 14, y: 4)
    }
}

struct DevelopPanel: View {
    @Bindable var model: EditorModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HistogramHost(model: model)
                    .frame(height: 96)
                    .contentShape(Rectangle())
                    .onTapGesture { model.showClipping.toggle() }
                    .help("Click to show or hide clipping")
                    .padding(.horizontal, 16).padding(.top, 12)
                InfoHost(model: model)
                    .padding(.horizontal, 16).padding(.top, 8).padding(.bottom, 10)
                Divider()
                ForEach(Develop.sections.filter { !EditorTool.sectionIDs.contains($0.id) }) { section in
                    SectionView(section: section, model: model)
                    Divider()
                }
            }
        }
    }
}

/// Each reads its one value of the model, so a new histogram redraws the histogram and not the whole panel.
struct HistogramHost: View {
    let model: EditorModel
    var body: some View { HistogramView(histogram: model.histogram) }
}

struct InfoHost: View {
    let model: EditorModel
    var body: some View { InfoLine(info: model.info, photo: model.photo) }
}

struct InfoLine: View {
    let info: PhotoInfo?
    let photo: Photo

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            if let info {
                if !info.summary.isEmpty { Text(info.summary).font(.caption.monospacedDigit()) }
                let cam = [info.camera, info.lens].filter { !$0.isEmpty }.joined(separator: " · ")
                if !cam.isEmpty { Text(cam).font(.caption).foregroundStyle(.secondary) }
                if info.width > 0 {
                    Text("\(info.width) × \(info.height)").font(.caption).foregroundStyle(.secondary)
                }
            }
            Text(photo.name).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct SectionView: View {
    let section: DevSection
    @Bindable var model: EditorModel
    @AppStorage private var open: Bool

    init(section: DevSection, model: EditorModel) {
        self.section = section
        self.model = model
        _open = AppStorage(wrappedValue: section.id == "basic", "section.\(section.id)")
    }

    private var edited: Bool { section.params.contains { !$0.isNeutral(model.cell($0.key).value) } }

    @Environment(\.inPopout) private var inPopout
    @State private var mixerColor: String?      // the color mixer narrowed to the color picked on the photo

    /// Click a color on the photo to be shown only that color's sliders.
    private var mixerPicker: some View {
        HStack {
            Button("Pick a color on the photo") {
                model.status = "Click a spot on the photo"
                model.pickRange = { r, g, b in
                    mixerColor = MixerColor.of(r, g, b)
                    if mixerColor == nil { model.status = "That spot is gray; click something with color" }
                }
            }.help("Shows only the sliders of the color you click")
            if mixerColor != nil { Button("All colors") { mixerColor = nil }.buttonStyle(.borderless) }
        }.font(.callout)
    }

    private var content: some View {
            VStack(alignment: .leading, spacing: 12) {
                if section.id == "hsl" { mixerPicker }
                ForEach(section.groups) { group in
                    VStack(alignment: .leading, spacing: 10) {
                        if let t = group.title {
                            Text(t).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                        }
                        if group.title == "Crop" { CropControls(model: model) }
                        if group.title == "White balance" {
                            Menu("Preset…") {
                                ForEach([("As shot", 0, 0), ("Daylight", 5500, 0), ("Cloudy", 6500, 0), ("Shade", 7500, 0),
                                         ("Tungsten", 2850, 0), ("Fluorescent", 3800, 20), ("Flash", 5500, 0)], id: \.0) { name, kelvin, tint in
                                    Button(name) { Task { await model.whiteBalancePreset(kelvin, tint) } }
                                }
                            }.accessibilityLabel("White balance preset")
                        }
                        ForEach(group.params.filter { !Develop.hidden.contains($0.key) && (mixerColor == nil || $0.label == mixerColor) }) { DevSlider(param: $0, model: model) }
                    }
                }
            }
            .padding(.top, 8).padding(.bottom, 14)
    }

    var body: some View {
        if inPopout {
            content.padding(.horizontal, 16).padding(.vertical, 10)
        } else {
        DisclosureGroup(isExpanded: $open) {
            content
        } label: {
            HStack(spacing: 8) {
                Image(systemName: section.symbol).frame(width: 18).foregroundStyle(edited ? Color.accentColor : .secondary)
                Text(section.title).font(.headline)
                Spacer()
                if edited {
                    Button { model.reset(section) } label: { Image(systemName: "arrow.counterclockwise") }
                        .buttonStyle(.borderless).help("Reset \(section.title)")
                        .accessibilityLabel("Reset \(section.title)")
                }
            }
            .contentShape(Rectangle())
            .onTapGesture { withAnimation(.snappy(duration: 0.2)) { open.toggle() } }
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        }
    }
}

struct DevSlider: View {
    let param: DevParam
    @Bindable var model: EditorModel
    /// The value under the thumb while it is being dragged. It lives here, not in the model, so
    /// dragging redraws this one slider and not every slider in the panel.
    @State private var live: Double?
    @State private var dragging = false

    var body: some View {
        let value = live ?? model.cell(param.key).value
        let edited = !param.isNeutral(value)
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 6) {
                Text(param.label)
                    .onTapGesture(count: 2) { reset() }
                    .help(Develop.hint(param))
                Spacer()
                Text(param.show(value))
                    .foregroundStyle(edited ? .primary : .secondary)
                    .monospacedDigit()
                // each control has its own reset; it is there but dim when there is nothing to reset, so rows do not shift
                Button { reset() } label: { Image(systemName: "arrow.counterclockwise").font(.caption) }
                    .buttonStyle(.borderless)
                    .opacity(edited ? 1 : 0.0)
                    .allowsHitTesting(edited)
                    .help("Reset \(param.label) to \(param.show(param.neutral))")
                    .accessibilityLabel("Reset \(param.label)")
                    .accessibilityHidden(!edited)
            }
            .font(.callout)
            CenterSlider(value: value, range: param.lo...param.hi, neutral: param.neutral, step: param.step,
                         onBegin: { dragging = true; model.checkpoint() },
                         onChange: { v in live = v; model.setWhileDragging(param.key, to: v) },
                         onEnd: { dragging = false; model.finishDragging(); live = nil },
                         onStep: { v in model.checkpoint(); model.set(param.key, to: v) },
                         magnet: param.key != "ashift.rotation")     // fine angles near level must stay reachable
                .background { if param.key == "ashift.rotation" { AngleWheel { turn($0) } } }
                .help(Develop.hint(param))
                .accessibilityLabel(param.label)
                .accessibilityValue(param.show(value))
        }
    }

    private func reset() { model.checkpoint(); model.set(param.key, to: param.neutral, reset: true) }

    private func turn(_ degrees: Double) {
        let now = model.cell(param.key).value
        let next = min(max(((now + degrees) * 1000).rounded() / 1000, param.lo), param.hi)
        guard next != now else { return }
        model.checkpoint()
        model.set(param.key, to: next)
    }
}

/// A slider that shows where "no change" is: a tick at the default, a fill that runs from the default to the thumb (so a
/// slider left of the default fills leftwards), and a small magnet that lands the thumb on the default.
struct CenterSlider: View {
    let value: Double
    let range: ClosedRange<Double>
    let neutral: Double
    let step: Double
    let onBegin: () -> Void
    let onChange: (Double) -> Void
    let onEnd: () -> Void
    let onStep: (Double) -> Void
    var magnet = true
    @State private var active = false
    @GestureState private var held = false      // resets by itself when the drag is cancelled, which `onEnded` never hears of

    private let thumb: CGFloat = 18

    var body: some View {
        GeometryReader { geo in
            let w = max(geo.size.width, thumb + 1)
            let span = range.upperBound - range.lowerBound
            let x = { (v: Double) -> CGFloat in CGFloat((v - range.lowerBound) / span) * (w - thumb) + thumb / 2 }
            ZStack(alignment: .leading) {
                Capsule().fill(.quaternary).frame(height: 4)
                Capsule().fill(Color.accentColor).frame(width: abs(x(value) - x(neutral)), height: 4)
                    .offset(x: min(x(value), x(neutral)))
                Capsule().fill(.secondary).frame(width: 2, height: 12).offset(x: x(neutral) - 1)
                Circle().fill(.white).shadow(color: .black.opacity(0.35), radius: 1.5, y: 0.5)
                    .frame(width: thumb, height: thumb).offset(x: x(value) - thumb / 2)
            }
            .frame(height: 22)
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0)
                .updating($held) { _, state, _ in state = true }
                .onChanged { g in
                    if !active { active = true; onBegin() }
                    var v = range.lowerBound + Double((g.location.x - thumb / 2) / (w - thumb)) * span
                    v = min(max(v, range.lowerBound), range.upperBound)
                    if magnet && abs(v - neutral) < span * 0.012 { v = neutral }          // the magnet
                    else if step > 0 { v = (v / step).rounded() * step }
                    if v != value { onChange(min(max(v, range.lowerBound), range.upperBound)) }
                }
                .onEnded { _ in if active { active = false; onEnd() } })
            .onChange(of: held) { _, down in if !down && active { active = false; onEnd() } }     // a cancelled drag ends here
        }
        .frame(height: 22)
        .accessibilityElement()
        .accessibilityAdjustableAction { dir in
            let big = max(step, (range.upperBound - range.lowerBound) / 50)
            let v = value + (dir == .increment ? big : -big)
            onStep(min(max(v, range.lowerBound), range.upperBound))
        }
    }
}

struct CropControls: View {
    @Bindable var model: EditorModel
    private let ratios: [(String, Double?)] = [("Free", nil), ("1:1", 1), ("5:4", 5.0 / 4), ("4:3", 4.0 / 3),
                                               ("3:2", 3.0 / 2), ("16:9", 16.0 / 9), ("2:1", 2),
                                               ("4:5", 4.0 / 5), ("3:4", 3.0 / 4), ("2:3", 2.0 / 3), ("9:16", 9.0 / 16)]
    var body: some View {
        HStack {
            Menu {
                ForEach(ratios, id: \.0) { r in Button(r.0) { model.crop(toAspect: r.1) } }
            } label: { Label("Aspect", systemImage: "aspectratio") }
                .menuStyle(.borderlessButton).fixedSize()
            Spacer()
            Button("Reset crop") { model.crop(toAspect: nil) }.buttonStyle(.borderless)
        }
        .font(.callout)
    }
}

struct HistogramView: View {
    let histogram: Histogram?

    var body: some View {
        ZStack(alignment: .topLeading) {
            RoundedRectangle(cornerRadius: 8).fill(.black.opacity(0.35)).accessibilityHidden(true)
            if let h = histogram {
                Canvas { ctx, size in
                    let top = Double(h.maxCount)
                    func path(_ bins: [Int]) -> Path {
                        var p = Path()
                        p.move(to: CGPoint(x: 0, y: size.height))
                        for i in 0..<256 {
                            let x = size.width * Double(i) / 255
                            // a square root keeps a few tall spikes from flattening the rest
                            let y = size.height * (1 - (Double(bins[i]) / top).squareRoot())
                            p.addLine(to: CGPoint(x: x, y: y))
                        }
                        p.addLine(to: CGPoint(x: size.width, y: size.height))
                        p.closeSubpath()
                        return p
                    }
                    ctx.blendMode = .plusLighter
                    ctx.fill(path(h.red), with: .color(.red.opacity(0.75)))
                    ctx.fill(path(h.green), with: .color(.green.opacity(0.75)))
                    ctx.fill(path(h.blue), with: .color(.blue.opacity(0.75)))
                }
                .clipShape(RoundedRectangle(cornerRadius: 8))
                .accessibilityLabel("Histogram of the photo")
                HStack {
                    Image(systemName: "triangle.fill").rotationEffect(.degrees(180)).font(.system(size: 7))
                        .foregroundStyle(h.shadowFraction > 0.001 ? Color.blue : Color.secondary.opacity(0.4))
                        .help("Shadows clipped: \(percent(h.shadowFraction))")
                    Spacer()
                    Image(systemName: "triangle.fill").rotationEffect(.degrees(180)).font(.system(size: 7))
                        .foregroundStyle(h.highlightFraction > 0.001 ? Color.red : Color.secondary.opacity(0.4))
                        .help("Highlights clipped: \(percent(h.highlightFraction))")
                }
                .padding(6)
            }
        }
    }

    private func percent(_ f: Double) -> String { String(format: "%.1f%%", f * 100) }
}

/// Gradients and radial masks, each with a few sliders that apply inside the mask only.
struct LocalSection: View {
    @Bindable var model: EditorModel
    @AppStorage("section.local") private var open = false

    @Environment(\.inPopout) private var inPopout

    private var content: some View {
            VStack(alignment: .leading, spacing: 12) {
                Grid(alignment: .leading, horizontalSpacing: 8, verticalSpacing: 6) {
                    GridRow {
                        Button("Add linear gradient") { model.addLocal(.gradient) }
                        Button("Add radial") { model.addLocal(.ellipse) }
                    }
                    GridRow {
                        Button("Add luminance range") { model.addLocal(.luminance) }
                        Button("Add color range") { model.addLocal(.color) }
                    }
                    GridRow {
                        Button("Add brush") { model.addLocal(.brush) }
                        Button("Select subject") { model.startSubject() }
                            .help("Click the subject and Lighthouse outlines it (runs on this computer)")
                    }
                    GridRow {
                        Button("Select sky") { model.startSubject("sky") }
                            .help("Lighthouse finds the sky and outlines it (runs on this computer)")
                        Button("Select background") { model.startSubject("background") }
                            .help("Click the subject; the adjustment applies to everything else")
                    }
                }
                .buttonStyle(.bordered).font(.callout)
                ForEach(model.locals.filter { !$0.removed }) { a in LocalCard(k: a.k, model: model) }
            }
            .padding(.top, 8).padding(.bottom, 14)
    }

    var body: some View {
        if inPopout {
            content.padding(.horizontal, 16).padding(.vertical, 10)
        } else {
        DisclosureGroup(isExpanded: $open) {
            content
        } label: {
            HStack(spacing: 8) {
                Image(systemName: "circle.lefthalf.filled").frame(width: 18)
                    .foregroundStyle(model.locals.contains { !$0.removed } ? Color.accentColor : .secondary)
                Text("Local adjustments").font(.headline)
                Spacer()
            }
            .contentShape(Rectangle())
            .onTapGesture { withAnimation(.snappy(duration: 0.2)) { open.toggle() } }
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        }
    }
}

struct LocalCard: View {
    let k: Int
    @Bindable var model: EditorModel

    private var a: LocalAdjustment? { model.locals.first { $0.k == k } }

    private func slider(_ label: String, _ get: @escaping (LocalAdjustment) -> Double,
                        _ set: @escaping (inout LocalAdjustment, Double) -> Void,
                        in range: ClosedRange<Double>, step: Double = 1, unit: String = "", decimals: Int = 0) -> some View {
        let value = a.map(get) ?? 0
        return VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(label)
                Spacer()
                Text(String(format: "%.\(decimals)f", value) + unit).foregroundStyle(.secondary).monospacedDigit()
            }.font(.callout)
            Slider(value: Binding(get: { value }, set: { v in model.editLocal(k) { set(&$0, v) } }), in: range, step: step)
                .accessibilityLabel(label).accessibilityValue(String(format: "%.\(decimals)f", value) + unit)
        }
    }

    private func rangeRow(_ label: String, _ path: WritableKeyPath<LocalAdjustment.RangeSpec, Double>, _ range: ClosedRange<Double>,
                          scale: Double = 1, unit: String,
                          _ get: @escaping (LocalAdjustment) -> LocalAdjustment.RangeSpec,
                          _ set: @escaping (inout LocalAdjustment, LocalAdjustment.RangeSpec) -> Void) -> some View {
        slider(label, { get($0)[keyPath: path] * scale }, { a, v in var r = get(a); r[keyPath: path] = v / scale; set(&a, r) },
               in: range, unit: unit)
    }

    /// The sliders of a luminance or color range.
    @ViewBuilder
    private func rangeRows(_ get: @escaping (LocalAdjustment) -> LocalAdjustment.RangeSpec,
                           _ set: @escaping (inout LocalAdjustment, LocalAdjustment.RangeSpec) -> Void) -> some View {
        Button("Pick from the photo") {
            model.status = "Click a spot on the photo"
            model.pickRange = { r, g, b in model.editLocal(k) { set(&$0, get($0).around(r, g, b)) } }
        }.buttonStyle(.borderless).font(.callout).help("Then click a spot on the photo to take its range")
        if let a, get(a).type == .color {
            rangeRow("Hue (0 red, 120 green, 240 blue)", \.hue, 0...360, unit: "°", get, set)
            rangeRow("Hue width", \.width, 5...180, unit: "°", get, set)
        } else {
            rangeRow("Darkest", \.low, 0...100, scale: 100, unit: "%", get, set)
            rangeRow("Brightest", \.high, 0...100, scale: 100, unit: "%", get, set)
        }
        rangeRow("Range softness", \.feather, 0...50, scale: 100, unit: "%", get, set)
    }

    /// Paint parts of a gradient, radial or outlined mask away with the brush.
    @ViewBuilder
    private func eraseRows(_ a: LocalAdjustment) -> some View {
        Toggle("Erase with brush", isOn: Binding(get: { model.erasingLocal == k }, set: { on in
            model.selectedLocal = k
            model.erasingLocal = on ? k : nil
        })).toggleStyle(.button).font(.callout).help("Paint on the photo to take parts out of this mask")
        if model.erasingLocal == k {
            Text("Red is what is taken out.").font(.callout).foregroundStyle(.secondary)
            slider("Brush size", { $0.erasing.brushSize * 100 }, { a, v in var b = a.erasing; b.brushSize = v / 100; a.eraser = [b] }, in: 1...50, unit: "%")
            slider("Hardness", { $0.erasing.hardness * 100 }, { a, v in var b = a.erasing; b.hardness = v / 100; a.eraser = [b] }, in: 0...100, unit: "%")
            Button("Bring everything back") { model.editLocal(k) { $0.eraser = [] } }.buttonStyle(.borderless).font(.callout)
        }
    }

    /// Limit a drawn or selected mask to a range of brightness or color, or keep that range out of it.
    @ViewBuilder
    private func limitRows(_ a: LocalAdjustment) -> some View {
        Picker("Limit the mask to", selection: Binding(
            get: { a.limit?.type },
            set: { kind in model.editLocal(k) { $0.limit = kind.map { LocalAdjustment.RangeSpec($0) } } })) {
            Text("Everything in the mask").tag(LocalAdjustment.Kind?.none)
            Text("Only a luminance range").tag(LocalAdjustment.Kind?.some(.luminance))
            Text("Only a color range").tag(LocalAdjustment.Kind?.some(.color))
        }.font(.callout)
        if a.limit != nil {
            rangeRows({ $0.limit ?? LocalAdjustment.RangeSpec(.luminance) }, { $0.limit = $1 })
            Toggle("Leave that range out instead", isOn: Binding(get: { a.limit?.subtract ?? false }, set: { v in model.editLocal(k) { $0.limit?.subtract = v } }))
                .font(.callout)
        }
    }

    var body: some View {
        if let a {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(a.kind == .luminance ? "Luminance range \(k)" : a.kind == .color ? "Color range \(k)" : a.kind == .raster ? "Selection \(k)" : a.kind == .path ? "Subject \(k)" : a.kind == .brush ? "Brush \(k)" : a.kind == .gradient ? "Linear gradient \(k)" : "Radial \(k)").font(.subheadline.weight(.semibold))
                    Spacer()
                    Button { model.removeLocal(k) } label: { Image(systemName: "trash") }
                        .buttonStyle(.borderless).help("Remove this adjustment")
                        .accessibilityLabel("Remove \(a.kind == .raster ? "selection" : a.kind == .path ? "subject" : a.kind == .brush ? "brush" : a.kind == .gradient ? "linear gradient" : "radial") \(k)")
                }
                if a.kind.isRange {
                    rangeRows({ $0.range }, { $0.range = $1 })
                } else if a.kind == .raster {
                    Text("What was selected, down to the pixel. Red on the photo until you move a slider, then only a line around it. Invert adjusts everything else.")
                        .font(.callout).foregroundStyle(.secondary)
                } else if a.kind == .path {
                    Text("The outline of the subject you clicked. Mask strength softens it; Invert adjusts everything else.")
                        .font(.callout).foregroundStyle(.secondary)
                } else if a.kind == .brush {
                    Text(a.points.isEmpty ? "Paint on the photo with the mouse. Hold Option to take away from the mask." : "Each press paints a new stroke. Hold Option to take away from the mask.")
                        .font(.callout).foregroundStyle(.secondary)
                    slider("Brush size", { $0.brushSize * 100 }, { $0.brushSize = $1 / 100 }, in: 1...50, unit: "%")
                    slider("Hardness", { $0.hardness * 100 }, { $0.hardness = $1 / 100 }, in: 0...100, unit: "%")
                    slider("Flow", { $0.flow * 100 }, { $0.flow = $1 / 100 }, in: 0...100, unit: "%")
                    Toggle("Strengthen mask by overlapping", isOn: Binding(get: { a.strengthen }, set: { v in model.editLocal(k) { $0.strengthen = v } }))
                        .font(.callout).help("Strokes that overlap add up; off, the strongest one counts")
                    Button("Clear the strokes") { model.editLocal(k) { $0.clearStrokes() } }.buttonStyle(.borderless).font(.callout)
                } else {
                    slider(a.kind == .gradient ? "Position across" : "Center across", { $0.x * 100 }, { $0.x = $1 / 100 }, in: 0...100, unit: "%")
                    slider(a.kind == .gradient ? "Position down" : "Center down", { $0.y * 100 }, { $0.y = $1 / 100 }, in: 0...100, unit: "%")
                    if a.kind == .ellipse {
                        slider("Width", { $0.radiusX * 100 }, { $0.radiusX = $1 / 100 }, in: 1...100, unit: "%")
                        slider("Height", { $0.radiusY * 100 }, { $0.radiusY = $1 / 100 }, in: 1...100, unit: "%")
                    }
                    slider("Angle", { $0.rotation }, { $0.rotation = $1 }, in: a.kind == .gradient ? -180...180 : 0...180, unit: "°")
                    slider(a.kind == .gradient ? "Softness" : "Feather", { $0.softness * 100 }, { $0.softness = $1 / 100 },
                           in: a.kind == .gradient ? 1...100 : 0...100, unit: "%")
                }
                if a.erasable { eraseRows(a) }
                if !a.kind.isRange { limitRows(a) }
                slider("Edge feather", { $0.feather * 100 }, { $0.feather = $1 / 100 }, in: 0...100, unit: "%")
                slider("Mask strength", { $0.opacity }, { $0.opacity = $1 }, in: 0...100, unit: "%")
                Toggle("Invert the mask", isOn: Binding(get: { a.invert }, set: { v in model.editLocal(k) { $0.invert = v } }))
                    .font(.callout)
                Text("Adjust").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                ForEach(LocalAdjustment.sliders.filter { !LocalAdjustment.partners.contains($0.key) }) { p in
                    slider(LocalAdjustment.labels[p.key] ?? p.label, { $0.value(p.key) }, { $0.set(p.key, to: $1) },
                           in: p.lo...p.hi, step: p.step, decimals: p.decimals)
                }
            }
            .padding(10)
            .background(RoundedRectangle(cornerRadius: 8).fill(.quaternary.opacity(0.4)))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.accentColor, lineWidth: model.selectedLocal == k ? 2 : 0))
            .simultaneousGesture(TapGesture().onEnded { model.selectedLocal = k })   // the card you touch is the mask drawn
        }
    }
}

/// The tone curve: drag a point to move it, click to add one, double-click a point to remove it.
struct CurveSection: View {
    @Bindable var model: EditorModel
    @AppStorage("section.curve") private var open = false
    @State private var grab: Int?
    @State private var selected: Int?

    @Environment(\.inPopout) private var inPopout

    private var content: some View {
            VStack(alignment: .leading, spacing: 10) {
                GeometryReader { geo in
                    let w = geo.size.width, h = geo.size.height
                    ZStack {
                        RoundedRectangle(cornerRadius: 8).fill(.black.opacity(0.35))
                        Canvas { ctx, size in
                            var diagonal = Path()
                            diagonal.move(to: CGPoint(x: 0, y: size.height)); diagonal.addLine(to: CGPoint(x: size.width, y: 0))
                            ctx.stroke(diagonal, with: .color(.white.opacity(0.25)), lineWidth: 1)
                            var line = Path()
                            for (k, p) in model.curve.sample().enumerated() {
                                let pt = CGPoint(x: p.x * size.width, y: (1 - p.y) * size.height)
                                if k == 0 { line.move(to: pt) } else { line.addLine(to: pt) }
                            }
                            let tint: Color = [Color.white, Color(red: 1, green: 0.35, blue: 0.35), Color(red: 0.4, green: 0.9, blue: 0.4), Color(red: 0.45, green: 0.6, blue: 1)][model.channel]
                            ctx.stroke(line, with: .color(tint), lineWidth: 2)
                            for (i, p) in model.curve.nodes.enumerated() {
                                let r: CGFloat = i == grab ? 7 : 5
                                let rect = CGRect(x: p.x * size.width - r, y: (1 - p.y) * size.height - r, width: 2 * r, height: 2 * r)
                                ctx.fill(Path(ellipseIn: rect), with: .color(.accentColor))
                                ctx.stroke(Path(ellipseIn: rect), with: .color(.white), lineWidth: 1.5)
                            }
                        }
                    }
                    .contentShape(Rectangle())
                    .gesture(DragGesture(minimumDistance: 0)
                        .onChanged { v in
                            let x: Double = Double(v.location.x / max(w, 1))
                            let y: Double = 1 - Double(v.location.y / max(h, 1))
                            if grab == nil {
                                model.checkpoint()
                                let sx: Double = Double(v.startLocation.x / max(w, 1))
                                let sy: Double = 1 - Double(v.startLocation.y / max(h, 1))
                                let hit = model.curve.nearest(x: sx, y: sy)
                                if let hit { grab = hit; selected = hit }
                                else { model.editCurve { grab = $0.add(x: sx, y: sy) }; selected = grab }
                            }
                            if let g = grab { model.editCurve { $0.move(g, x: x, y: y) } }
                        }
                        .onEnded { _ in grab = nil })
                    .simultaneousGesture(TapGesture(count: 2).onEnded {
                        if let g = selected { model.checkpoint(); model.editCurve { $0.remove(g) }; selected = nil }
                    })
                }
                .aspectRatio(1, contentMode: .fit)
                .accessibilityElement()
                .accessibilityLabel("Tone curve")
                .accessibilityHint("Drag a point to move it, click to add one, double-click a point to remove it")
                Picker("Channel", selection: $model.channel) {
                    Text("RGB").tag(0); Text("Red").tag(1); Text("Green").tag(2); Text("Blue").tag(3)
                }
                .pickerStyle(.segmented).labelsHidden()
                .onChange(of: model.channel) { grab = nil; selected = nil }
                HStack {
                    Picker("Spline", selection: Binding(get: { model.curve.kind }, set: { k in model.editCurve { $0.kind = k } })) {
                        ForEach(ToneCurve.kinds, id: \.key) { Text($0.label).tag($0.key) }
                    }.labelsHidden().fixedSize()
                    Spacer()
                    Button("Reset curve") { model.checkpoint(); model.editCurve { var c = ToneCurve(); c.active = $0.active; $0 = c } }
                        .buttonStyle(.borderless)
                }
                .font(.callout)
            }
            .padding(.top, 8).padding(.bottom, 14)
    }

    var body: some View {
        if inPopout {
            content.padding(.horizontal, 16).padding(.vertical, 10)
        } else {
        DisclosureGroup(isExpanded: $open) {
            content
        } label: {
            HStack(spacing: 8) {
                Image(systemName: "point.topleft.down.curvedto.point.bottomright.up").frame(width: 18)
                    .foregroundStyle(model.curve.isIdentity ? Color.secondary : Color.accentColor)
                Text("Tone curve").font(.headline)
                Spacer()
            }
            .contentShape(Rectangle())
            .onTapGesture { withAnimation(.snappy(duration: 0.2)) { open.toggle() } }
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        }
    }
}

/// Spot removal: click a blemish on the photo to heal or clone it; drag the dashed circle to choose what it copies.
struct SpotSection: View {
    @Bindable var model: EditorModel
    @AppStorage("section.spots") private var open = false

    @Environment(\.inPopout) private var inPopout

    private var content: some View {
            VStack(alignment: .leading, spacing: 12) {
                Toggle("Place spots on the photo", isOn: $model.placingSpots).toggleStyle(.button).font(.callout)
                    .help("Click a blemish to remove it; drag the dashed circle to choose what it copies")
                Button("Fix Red or Pet Eye") { model.startEyeFix() }.help("Click the glowing pupil. Spot size sets how big an area is fixed")
                Toggle("Make dust easy to see", isOn: $model.showDust).font(.callout)
                    .help("Shows edges only, white on black, so faint sensor spots stand out")
                Button("AI Remove…") { model.placingSpots = false; model.startSubject("remove") }
                    .font(.callout).help("Click an object and Lighthouse heals over it (runs on this computer)")
                Picker("Mode", selection: Binding(get: { model.spotSet.algo }, set: { v in model.spotSet.algo = v })) {
                    Text("Heal").tag("heal")
                    Text("Clone").tag("clone")
                }
                .pickerStyle(.segmented).labelsHidden()
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        Text("Spot size")
                        Spacer()
                        Text(String(format: "%.0f", model.spotSet.radius * 100) + "%").foregroundStyle(.secondary).monospacedDigit()
                    }.font(.callout)
                    Slider(value: Binding(get: { model.spotSet.radius * 100 }, set: { v in model.spotSet.radius = v / 100 }), in: 1...20, step: 1)
                        .accessibilityLabel("Spot size")
                }
                Text(model.spotSet.spots.isEmpty ? "No spots yet." : "\(model.spotSet.spots.count) spot\(model.spotSet.spots.count == 1 ? "" : "s")")
                    .font(.callout).foregroundStyle(.secondary)
                Button("Remove all spots") { model.editSpots { $0.spots = [] } }
                    .buttonStyle(.borderless).font(.callout).disabled(model.spotSet.spots.isEmpty)
            }
            .padding(.top, 8).padding(.bottom, 14)
    }

    var body: some View {
        if inPopout {
            content.padding(.horizontal, 16).padding(.vertical, 10)
        } else {
        DisclosureGroup(isExpanded: $open) {
            content
        } label: {
            HStack(spacing: 8) {
                Image(systemName: "bandage").frame(width: 18)
                    .foregroundStyle(model.spotSet.spots.isEmpty ? Color.secondary : Color.accentColor)
                Text("Spot removal").font(.headline)
                Spacer()
            }
            .contentShape(Rectangle())
            .onTapGesture { withAnimation(.snappy(duration: 0.2)) { open.toggle() } }
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        }
    }
}

import LighthouseCore
import SwiftUI

/// The right-hand inspector of the viewer: histogram, photo info, and every develop panel.
private struct InPopoutKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    /// True inside a tool's pane, where a section shows its controls and no collapsible header.
    var inPopout: Bool {
        get { self[InPopoutKey.self] }
        set { self[InPopoutKey.self] = newValue }
    }
}

/// The tools in the row under the histogram, which open in the place of the edit sliders.
enum EditorTool: String, CaseIterable, Identifiable {
    case heal, masks, curve, color, grading
    var id: String { rawValue }
    var title: String {
        switch self {
        case .masks: "Masks"
        case .curve: "Tone Curve"
        case .heal: "Heal"
        case .color: "Color Mixer"
        case .grading: "Color Grading"
        }
    }
    /// The name under its picture, short enough for six in a row.
    var short: String {
        switch self {
        case .masks: "Masks"
        case .curve: "Curve"
        case .heal: "Heal"
        case .color: "Color"
        case .grading: "Grading"
        }
    }
    var symbol: String {
        switch self {
        case .masks: "circle.dashed.inset.filled"
        case .curve: "point.topleft.down.curvedto.point.bottomright.up"
        case .heal: "bandage"
        case .color: "drop.halffull"
        case .grading: "camera.filters"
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

/// A tool's controls, in the place of the edit sliders. The photo stays clickable (masks and spots are placed on it), and
/// the same button, Escape or Done bring the sliders back.
struct ToolPane: View {
    let tool: EditorTool
    @Bindable var model: EditorModel
    let onClose: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                Text(tool.title).font(.headline)
                Spacer()
                if tool == .masks {
                    Button("Cancel") { model.cancelMasking(); onClose() }
                        .help("Throw away the mask changes made since Masks was opened")
                }
                Button("Done") { onClose() }.buttonStyle(.borderedProminent).help("Go back to the edit sliders (Esc)")
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            Divider()
            ScrollViewReader { reader in
                ScrollView {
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
                // a new mask is added below the others, often past the edge of the panel: bring its sliders into view
                .onChange(of: model.locals.filter { !$0.removed }.count) { old, new in
                    guard new > old, let k = model.selectedLocal else { return }
                    withAnimation { reader.scrollTo("mask \(k)", anchor: .top) }
                }
            }
            .environment(\.inPopout, true)
        }
    }
}

/// The tools, each a picture with its name. A dot says that the photo has edits made with it.
struct ToolStrip: View {
    @Bindable var model: EditorModel
    @Binding var tool: EditorTool?

    var body: some View {
        HStack(spacing: 2) {
            ToolButton(title: "Crop", symbol: "crop", hint: "Crop and straighten (C)", on: model.cropping,
                       edited: { Develop.cropEdited(model) }) { model.cropping.toggle() }
            ForEach(EditorTool.allCases) { t in
                ToolButton(title: t.short, symbol: t.symbol, hint: t.title, on: tool == t, edited: { t.edited(model) }) {
                    tool = tool == t ? nil : t
                }
            }
        }
    }
}

private extension Develop {
    @MainActor static func cropEdited(_ model: EditorModel) -> Bool {
        sections.flatMap(\.groups).flatMap { g in g.params.filter { g.title == "Crop" || $0.key == "ashift.rotation" } }
            .contains { !$0.isNeutral(model.cell($0.key).value) }
    }
}

private extension EditorTool {
    @MainActor func edited(_ model: EditorModel) -> Bool {
        switch self {
        case .masks: model.locals.contains { !$0.removed }
        case .heal: !model.spotSet.entries().isEmpty
        case .curve: model.curves.contains { !$0.isIdentity }
        case .color, .grading:
            Develop.sections.first { $0.id == sectionID }?.params.contains { !$0.isNeutral(model.cell($0.key).value) } ?? false
        }
    }
}

private struct ToolButton: View {
    let title: String
    let symbol: String
    let hint: String
    let on: Bool
    let edited: () -> Bool
    let action: () -> Void
    @State private var over = false

    var body: some View {
        let dot = edited()
        Button(action: action) {
            VStack(spacing: 3) {
                Image(systemName: symbol).font(.system(size: 15)).frame(height: 18)
                Text(title).font(.system(size: 10, weight: .medium)).lineLimit(1).fixedSize()
            }
            .frame(maxWidth: .infinity).padding(.vertical, 5)
            .foregroundStyle(on ? Color.white : .primary)
            .background(on ? AnyShapeStyle(Color.accentColor) : AnyShapeStyle(.primary.opacity(over ? 0.08 : 0)), in: .rect(cornerRadius: 7))
            .overlay(alignment: .topTrailing) {
                if dot { Circle().fill(on ? Color.white : .accentColor).frame(width: 5, height: 5).padding(5) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { over = $0 }
        .help(hint)
        .accessibilityLabel(title).accessibilityValue(dot ? "has edits" : "").accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// What changes the whole photo in one click, over the sliders.
private struct QuickRow: View {
    @Bindable var model: EditorModel
    @Binding var tool: EditorTool?
    @State private var showPresets = false

    var body: some View {
        let gray = model.cell("colorbalancergb.saturation_global").value == -100
        HStack(spacing: 8) {
            Button { Task { await model.autoAdjust() } } label: { Text("Auto").frame(maxWidth: .infinity) }
                .help("Set the tone sliders to recommended values for this photo (⌘U)")
            Toggle(isOn: Binding(get: { gray }, set: { _ in model.checkpoint(); model.toggleBlackAndWhite() })) {
                Text("B&W").frame(maxWidth: .infinity)
            }
            .toggleStyle(.button).accessibilityLabel("Black and white")
            .help("Black and white, and back to color. The Luminance sliders in Color then set how light each color comes out")
            Button { showPresets.toggle() } label: { Text("Presets").frame(maxWidth: .infinity) }
                .help("Apply or save a preset")
                .popover(isPresented: $showPresets, arrowEdge: .leading) {      // beside the panel, so the photo's look can be seen
                    PresetsView(onApply: { await model.apply($0) }, onSave: { await model.saveAsPreset($0) }, onLook: { model.tryPreset($0) },
                                onAdaptive: { what, values in showPresets = false; tool = .masks; model.startSubject(what, values: values) })
                        .task { await model.commit() }          // a look goes on top of the saved edits
                        .onDisappear { model.tryPreset(nil) }
                }
        }
    }
}

struct DevelopPanel: View {
    @Bindable var model: EditorModel
    @Binding var tool: EditorTool?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            // the histogram stays in view, whatever is below it
            HistogramHost(model: model)
                .frame(height: 96)
                .contentShape(Rectangle())
                .onTapGesture { model.showClipping.toggle() }
                .help("Click to show clipped shadows in blue and highlights in red (J)")
                .padding(.horizontal, 16).padding(.top, 12).padding(.bottom, 8)
            ToolStrip(model: model, tool: $tool).padding(.horizontal, 12).padding(.bottom, 8)
            Divider()
            if let tool {
                ToolPane(tool: tool, model: model, onClose: { self.tool = nil })
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        InfoHost(model: model)
                            .padding(.horizontal, 16).padding(.vertical, 10)
                        QuickRow(model: model, tool: $tool).padding(.horizontal, 16).padding(.bottom, 12)
                        Divider()
                        ForEach(Develop.sections.filter { !EditorTool.sectionIDs.contains($0.id) }) { section in
                            SectionView(section: section, model: model)
                            Divider()
                        }
                    }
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

/// Always two lines, so that the sliders below stay where they are when a photo's details arrive or it has none.
struct InfoLine: View {
    let info: PhotoInfo?
    let photo: Photo

    var body: some View {
        let shot = info?.summary ?? ""
        let size = (info?.width ?? 0) > 0 ? "\(info!.width) × \(info!.height)" : ""
        let rest = [info?.camera ?? "", info?.lens ?? "", size].filter { !$0.isEmpty }.joined(separator: " · ")
        VStack(alignment: .leading, spacing: 2) {
            Text(shot.isEmpty ? photo.name : shot).font(.caption.monospacedDigit())
            Text(rest.isEmpty ? " " : rest).font(.caption).foregroundStyle(.secondary)
        }
        .lineLimit(1).truncationMode(.middle)
        .frame(maxWidth: .infinity, alignment: .leading)
        .help([photo.name, shot, rest].filter { !$0.isEmpty }.joined(separator: "\n"))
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

    @AppStorage("soloSections") private var solo = false
    @AppStorage("openSolo") private var openSolo = "basic"
    @AppStorage("hiddenSections") private var hidden = ""      // section ids, comma separated

    /// Open or closed; with one section at a time, which one is open is shared by all of them.
    private var expanded: Binding<Bool> {
        Binding(get: { solo ? openSolo == section.id : open },
                set: { now in
                    if solo { openSolo = now ? section.id : "" }
                    open = now
                })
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
                            HStack {
                            Menu("Preset…") {
                                ForEach([("As shot", 0, 0), ("Daylight", 5500, 0), ("Cloudy", 6500, 0), ("Shade", 7500, 0),
                                         ("Tungsten", 2850, 0), ("Fluorescent", 3800, 20), ("Flash", 5500, 0)], id: \.0) { name, kelvin, tint in
                                    Button(name) { Task { await model.whiteBalancePreset(kelvin, tint) } }
                                }
                            }.accessibilityLabel("White balance preset")
                            Toggle(isOn: $model.pickingWhite) { Label("Pick", systemImage: "eyedropper") }
                                .toggleStyle(.button).accessibilityLabel("White balance eyedropper")
                                .help("Click something in the photo that should be gray or white (W)")
                            }
                        }
                        if group.title == "Noise reduction", DenoiseRun.isRaw(model.photo.path) {
                            Button("AI Denoise…") { Task { await LibraryModel.shared.askDenoise() } }
                                .help("Make a clean copy of a grainy photo. Best for photos taken in low light")
                        }
                        ForEach(group.params.filter { (mixerColor == nil || $0.label == mixerColor) }) { DevSlider(param: $0, model: model) }
                    }
                }
            }
            .padding(.top, 8).padding(.bottom, 14)
    }

    var body: some View {
        if inPopout {
            content.padding(.horizontal, 16).padding(.vertical, 10)
        } else if !hidden.split(separator: ",").contains(Substring(section.id)) {
        DisclosureGroup(isExpanded: expanded) {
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
            .onTapGesture { withAnimation(.snappy(duration: 0.2)) { expanded.wrappedValue.toggle() } }
            .contextMenu {
                Toggle("One Section at a Time", isOn: Binding(get: { solo }, set: { on in if on { openSolo = section.id }; solo = on }))
                Button("Hide \(section.title)") { hidden += "\(section.id)," }
                if !hidden.isEmpty { Button("Show Hidden Sections") { hidden = "" } }
            }
            .help("Right-click to show fewer sections")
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
                         magnet: param.key != "ashift.rotation", track: Develop.tracks[param.key])     // fine angles near level must stay reachable
                .background { if param.key == "ashift.rotation" { AngleWheel { turn($0) } } }
                .help(Develop.hint(param))
                .accessibilityLabel(param.label)
                .accessibilityValue(param.show(value))
        }
    }

    private func reset() { model.checkpoint(); model.set(param.key, to: param.neutral) }

    private func turn(_ degrees: Double) {
        let now = model.cell(param.key).value
        let next = min(max(((now + degrees) * 1000).rounded() / 1000, param.lo), param.hi)
        guard next != now else { return }
        model.checkpoint()
        model.set(param.key, to: next)
    }
}

private extension Color {
    init(rgb: UInt32) {
        self.init(.sRGB, red: Double(rgb >> 16 & 255) / 255, green: Double(rgb >> 8 & 255) / 255, blue: Double(rgb & 255) / 255)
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
    var track: [UInt32]?            // a slider about color shows the colors; the fill would hide them
    @State private var active = false
    @GestureState private var held = false      // resets by itself when the drag is cancelled, which `onEnded` never hears of

    private let thumb: CGFloat = 18

    var body: some View {
        GeometryReader { geo in
            let w = max(geo.size.width, thumb + 1)
            let span = range.upperBound - range.lowerBound
            let x = { (v: Double) -> CGFloat in CGFloat((v - range.lowerBound) / span) * (w - thumb) + thumb / 2 }
            ZStack(alignment: .leading) {
                if let track {
                    Capsule().fill(LinearGradient(colors: track.map(Color.init(rgb:)), startPoint: .leading, endPoint: .trailing)).frame(height: 5)
                } else {
                    Capsule().fill(.quaternary).frame(height: 4)
                    Capsule().fill(Color.accentColor).frame(width: abs(x(value) - x(neutral)), height: 4)
                        .offset(x: min(x(value), x(neutral)))
                }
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

    private func group(_ title: String, _ buttons: [(label: String, name: String, tip: String, act: () -> Void)]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.caption).foregroundStyle(.secondary)
            HStack(spacing: 6) {
                ForEach(buttons, id: \.name) { b in
                    Button(action: b.act) { Text(b.label).lineLimit(1).frame(maxWidth: .infinity) }
                        .buttonStyle(.bordered).font(.callout).help(b.tip).accessibilityLabel(b.name)
                }
            }
        }
    }

    private var content: some View {
            VStack(alignment: .leading, spacing: 12) {
                group("Find for me", [
                    ("Subject", "Select subject", "Click the subject and Lighthouse outlines it (runs on this computer)", { model.startSubject() }),
                    ("Sky", "Select sky", "Lighthouse finds the sky and outlines it (runs on this computer)", { model.startSubject("sky") }),
                    ("Background", "Select background", "Click the subject; the adjustment applies to everything else", { model.startSubject("background") }),
                ])
                group("Draw", [
                    ("Linear", "Add linear gradient", "Add a mask: linear gradient", { model.addLocal(.gradient) }),
                    ("Radial", "Add radial", "Add a mask: radial", { model.addLocal(.ellipse) }),
                    ("Brush", "Add brush", "Add a mask: brush", { model.addLocal(.brush) }),
                ])
                group("By range", [
                    ("Luminance", "Add luminance range", "Add a mask: a range of brightness", { model.addLocal(.luminance) }),
                    ("Color", "Add color range", "Add a mask: a range of colors", { model.addLocal(.color) }),
                ])
                ForEach(model.locals.filter { !$0.removed }) { a in LocalCard(k: a.k, model: model).id("mask \(a.k)") }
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
                        in range: ClosedRange<Double>, step: Double = 1, unit: String = "", decimals: Int = 0,
                        neutral: Double? = nil, track: [UInt32]? = nil, hidesRed: Bool = false) -> some View {
        let value = a.map(get) ?? 0
        let change = { (v: Double) in
            if hidesRed { model.peekMask() }
            model.editLocal(k) { set(&$0, v) }
        }
        return VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(label)
                Spacer()
                Text(String(format: "%.\(decimals)f", value) + unit).foregroundStyle(.secondary).monospacedDigit()
            }.font(.callout)
            // the main panel's slider. The system's draws a tick mark for each step, which took a second for a new mask's card
            CenterSlider(value: min(max(value, range.lowerBound), range.upperBound), range: range,
                         neutral: neutral ?? (range.lowerBound < 0 ? 0 : range.lowerBound), step: step,
                         onBegin: { if hidesRed { model.maskSliderHeld = true } }, onChange: change,
                         onEnd: { if hidesRed { model.maskSliderHeld = false } },
                         onStep: change, magnet: neutral != nil, track: track)
                .accessibilityLabel(label).accessibilityValue(String(format: "%.\(decimals)f", value) + unit)
        }
    }

    private func rangeRow(_ label: String, _ path: WritableKeyPath<LocalAdjustment.RangeSpec, Double>, _ range: ClosedRange<Double>,
                          scale: Double = 1, unit: String, track: [UInt32]? = nil,
                          _ get: @escaping (LocalAdjustment) -> LocalAdjustment.RangeSpec,
                          _ set: @escaping (inout LocalAdjustment, LocalAdjustment.RangeSpec) -> Void) -> some View {
        slider(label, { get($0)[keyPath: path] * scale }, { a, v in var r = get(a); r[keyPath: path] = v / scale; set(&a, r) },
               in: range, unit: unit, track: track)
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
            rangeRow("Hue", \.hue, 0...360, unit: "°", track: Develop.tracks["local.hue"], get, set)
            rangeRow("Hue width", \.width, 5...180, unit: "°", get, set)
        } else {
            rangeRow("Darkest", \.low, 0...100, scale: 100, unit: "%", get, set)
            rangeRow("Brightest", \.high, 0...100, scale: 100, unit: "%", get, set)
        }
        rangeRow("Range softness", \.feather, 0...50, scale: 100, unit: "%", get, set)
    }

    /// The shapes combined with the mask, and the menu that adds one.
    @ViewBuilder
    private func combineRows(_ a: LocalAdjustment) -> some View {
        ForEach(a.parts) { part in
            let on = model.selectedLocal == k && model.shownPart == part.id && model.erasingLocal == nil
            HStack {
                Toggle(isOn: Binding(get: { on }, set: { model.show(k, part: $0 ? part.id : nil) })) {
                    Text(part.name).frame(maxWidth: .infinity, alignment: .leading)
                }.toggleStyle(.button).font(.callout).help("Show this shape on the photo to change it")
                Button { model.editLocal(k) { $0.parts.removeAll { $0.id == part.id } } } label: { Image(systemName: "trash") }
                    .buttonStyle(.borderless).help("Remove this shape from the mask").accessibilityLabel("Remove \(part.name)")
            }
            if on {
                let kind = part.shape.kind
                if kind == .brush {
                    Text("Paint on the photo.").font(.callout).foregroundStyle(.secondary)
                    partSlider("Brush size", part.id, \.brushSize, in: 1...50)
                    partSlider("Hardness", part.id, \.hardness, in: 0...100)
                } else if kind == .gradient || kind == .ellipse {
                    partSlider(kind == .gradient ? "Softness" : "Feather", part.id, \.softness, in: kind == .gradient ? 1...100 : 0...100)
                }
            }
        }
        if a.parts.count < LocalAdjustment.maxParts {
            Menu("Combine with another mask") {
                ForEach(LocalAdjustment.Op.allCases, id: \.self) { op in
                    Section(op.title) {
                        Button("Linear gradient") { model.combine(k, op, LocalAdjustment(k: k, kind: .gradient)) }
                        Button("Radial") { model.combine(k, op, LocalAdjustment(k: k, kind: .ellipse)) }
                        // a brush mask is simply painted on
                        if op == .add, a.kind != .brush || !a.parts.isEmpty {
                            Button("Brush") { model.combine(k, op, LocalAdjustment(k: k, kind: .brush)) }
                        }
                        Button("Subject") { model.combine(k, op, find: "subject") }
                        Button("Sky") { model.combine(k, op, find: "sky") }
                    }
                }
            }
            .fixedSize().font(.callout).help("Add a second shape to this mask, take one out of it, or keep only where both are")
        }
    }

    private func partSlider(_ label: String, _ id: Int, _ path: WritableKeyPath<LocalAdjustment, Double>, in range: ClosedRange<Double>) -> some View {
        slider(label, { a in (a.parts.first { $0.id == id }?.shape[keyPath: path] ?? 0) * 100 }, { a, v in
            if let i = a.parts.firstIndex(where: { $0.id == id }) { a.parts[i].shape[keyPath: path] = v / 100 }
        }, in: range, unit: "%")
    }

    /// Paint parts of the mask, with all that is combined with it, away with the brush.
    @ViewBuilder
    private func eraseRows(_ a: LocalAdjustment) -> some View {
        Toggle("Erase with brush", isOn: Binding(get: { model.erasingLocal == k }, set: { on in
            model.show(k)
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
            Text("Everything").tag(LocalAdjustment.Kind?.none)
            Text("A luminance range").tag(LocalAdjustment.Kind?.some(.luminance))
            Text("A color range").tag(LocalAdjustment.Kind?.some(.color))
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
                    Text(a.title).font(.subheadline.weight(.semibold))
                    Spacer()
                    Button { model.duplicateLocal(k) } label: { Image(systemName: "plus.square.on.square") }
                        .buttonStyle(.borderless).help("Duplicate this mask and its sliders").accessibilityLabel("Duplicate mask \(k)")
                        .disabled(model.locals.filter { !$0.removed }.count >= LocalAdjustment.maxCount)
                    Button { model.removeLocal(k) } label: { Image(systemName: "trash") }
                        .buttonStyle(.borderless).help("Remove this adjustment")
                        .accessibilityLabel("Remove \(a.kind == .raster ? "selection" : a.kind == .path ? "subject" : a.kind == .brush ? "brush" : a.kind == .gradient ? "linear gradient" : "radial") \(k)")
                }
                if a.kind.isRange {
                    rangeRows({ $0.range }, { $0.range = $1 })
                } else if a.kind == .raster {
                    Text("What was selected, down to the pixel. Red on the photo, except while you move a slider. Invert adjusts everything else.")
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
                }
                // the adjustments come before the numbers of the shape, which is mostly set on the photo itself; a brush and
                // a range have to be described first
                if MaskGeometry.unplaced(a) { Text("Drag across the photo to place it.").font(.callout).foregroundStyle(.secondary) }
                if a.kind == .brush || a.kind.isRange { Text("Adjust").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary) }
                ForEach(LocalAdjustment.sliders.filter { !LocalAdjustment.partners.contains($0.key) }) { p in
                    slider(LocalAdjustment.labels[p.key] ?? p.label, { $0.value(p.key) }, { $0.set(p.key, to: $1) },
                           in: p.lo...p.hi, step: p.step, unit: p.unit, decimals: p.decimals, neutral: p.neutral, track: Develop.tracks[p.key], hidesRed: true)
                }
                Text("Mask").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                if a.kind == .gradient || a.kind == .ellipse {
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
                if !a.kind.isRange { combineRows(a) }
                if a.erasable { eraseRows(a) }
                if !a.kind.isRange { limitRows(a) }
                slider("Edge feather", { $0.feather * 100 }, { $0.feather = $1 / 100 }, in: 0...100, unit: "%")
                slider("Mask strength", { $0.opacity }, { $0.opacity = $1 }, in: 0...100, unit: "%", hidesRed: true)
                Toggle("Invert the mask", isOn: Binding(get: { a.invert }, set: { v in model.editLocal(k) { $0.invert = v } }))
                    .font(.callout)
            }
            .padding(10)
            .background(RoundedRectangle(cornerRadius: 8).fill(.quaternary.opacity(0.4)))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.accentColor, lineWidth: model.selectedLocal == k ? 2 : 0))
            .simultaneousGesture(TapGesture().onEnded { if model.selectedLocal != k { model.show(k) } })   // the card you touch is the mask drawn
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
                        Canvas { full, whole in         // reaches 8 points past the graph, for the end points on its edge
                            var ctx = full
                            ctx.translateBy(x: 8, y: 8)
                            let size = CGSize(width: whole.width - 16, height: whole.height - 16)
                            if let hist = model.histogram {
                                let all: [(Int, [Int], Color)] = [(1, hist.red, .red), (2, hist.green, .green), (3, hist.blue, .blue)]
                                let shown = all.filter { model.channel == 0 || model.channel == $0.0 }
                                let peak = Double(max(shown.map { $0.1[1..<255].max() ?? 0 }.max() ?? 0, 1))
                                for (_, counts, color) in shown {
                                    var area = Path()
                                    area.move(to: CGPoint(x: 0, y: size.height))
                                    for (i, c) in counts.enumerated() {
                                        area.addLine(to: CGPoint(x: Double(i) * size.width / 255, y: size.height - min(1, Double(c) / peak) * (size.height - 4)))
                                    }
                                    area.addLine(to: CGPoint(x: size.width, y: size.height))
                                    area.closeSubpath()
                                    ctx.fill(area, with: .color(color.opacity(0.25)))
                                }
                            }
                            var quarters = Path()
                            for i in 1..<4 {
                                let x = size.width * CGFloat(i) / 4, y = size.height * CGFloat(i) / 4
                                quarters.move(to: CGPoint(x: x, y: 0)); quarters.addLine(to: CGPoint(x: x, y: size.height))
                                quarters.move(to: CGPoint(x: 0, y: y)); quarters.addLine(to: CGPoint(x: size.width, y: y))
                            }
                            ctx.stroke(quarters, with: .color(.white.opacity(0.12)), lineWidth: 1)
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
                        .padding(-8)
                    }
                    .contentShape(Rectangle().inset(by: -8))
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
                .padding(8)                 // the end points sit on the edge: room for the whole of them
                .background(Color(white: 0.13), in: .rect(cornerRadius: 8))
                .accessibilityElement()
                .accessibilityLabel("Tone curve")
                .accessibilityHint("Drag a point to move it, click to add one, double-click a point to remove it")
                Picker("Channel", selection: $model.channel) {
                    Text("RGB").tag(0); Text("Red").tag(1); Text("Green").tag(2); Text("Blue").tag(3)
                }
                .pickerStyle(.segmented).labelsHidden()
                .onChange(of: model.channel) { grab = nil; selected = nil }
                HStack {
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

    /// Size and kind are for the next spot, and an edit when a placed one is selected.
    private func changeSpot(_ change: (inout SpotSet) -> Void) {
        if model.spotSet.current == nil { change(&model.spotSet) } else { model.editSpots(change) }
    }

    @Environment(\.inPopout) private var inPopout

    private var content: some View {
            VStack(alignment: .leading, spacing: 12) {
                Toggle(isOn: $model.placingSpots) { Text("Place spots on the photo").frame(maxWidth: .infinity) }.toggleStyle(.button).font(.callout)
                    .help("Click a blemish to remove it. Drag a spot to move it, or its dashed circle to choose what it copies")
                Button { model.startEyeFix() } label: { Text("Fix red or pet eye").frame(maxWidth: .infinity) }.font(.callout).help("Click the glowing pupil. Spot size sets how big an area is fixed")
                Toggle("Make dust easy to see", isOn: $model.showDust).font(.callout)
                    .help("Shows edges only, white on black, so faint sensor spots stand out")
                Button { Task { await model.findDust() } } label: { Text("Find Dust").frame(maxWidth: .infinity) }
                    .font(.callout).help("Look for sensor dust on skies and other smooth areas and heal it")
                Toggle(isOn: Binding(get: { model.removing }, set: { model.setRemoving($0) })) { Text("Paint to remove").frame(maxWidth: .infinity) }
                    .toggleStyle(.button).font(.callout)
                    .help("Paint over an object and it is healed away when you let go. Spot size is the brush size")
                Toggle("Fill with AI", isOn: $model.fillWithAI).font(.callout)
                    .help("What you paint is filled in with new detail, made on this computer. For things that cannot be covered by copying another part of the photo")
                Picker("Mode", selection: Binding(get: { model.spotSet.algo }, set: { v in changeSpot { $0.change(algo: v) } })) {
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
                    Slider(value: Binding(get: { model.spotSet.radius * 100 }, set: { v in changeSpot { $0.change(radius: v.rounded() / 100) } }), in: 1...20)
                        .accessibilityLabel("Spot size")
                }
                Text(model.spotSet.spots.isEmpty ? "No spots yet." : "\(model.spotSet.spots.count) spot\(model.spotSet.spots.count == 1 ? "" : "s")")
                    .font(.callout).foregroundStyle(.secondary)
                Button { model.editSpots { $0.removeSelected() } } label: { Text("Remove this spot").frame(maxWidth: .infinity) }
                    .font(.callout).disabled(model.spotSet.current == nil)
                    .help("Remove the orange spot (Delete)")
                Button { model.editSpots { $0.spots = []; $0.selected = nil } } label: { Text("Remove all spots").frame(maxWidth: .infinity) }
                    .font(.callout).disabled(model.spotSet.spots.isEmpty)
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
                Text("Heal").font(.headline)
                Spacer()
            }
            .contentShape(Rectangle())
            .onTapGesture { withAnimation(.snappy(duration: 0.2)) { open.toggle() } }
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        }
    }
}

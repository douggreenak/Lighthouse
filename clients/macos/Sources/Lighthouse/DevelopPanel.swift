import LighthouseCore
import SwiftUI

/// The right-hand inspector of the viewer: histogram, photo info, and every develop panel.
struct DevelopPanel: View {
    @Bindable var model: EditorModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HistogramView(histogram: model.histogram)
                    .frame(height: 96)
                    .padding(.horizontal, 16).padding(.top, 12)
                InfoLine(info: model.info, photo: model.photo)
                    .padding(.horizontal, 16).padding(.top, 8).padding(.bottom, 10)
                Divider()
                ForEach(Develop.sections) { section in
                    SectionView(section: section, model: model)
                    Divider()
                }
                LocalSection(model: model)
                Divider()
            }
        }
    }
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

    private var edited: Bool { Develop.isEdited(section, model.values) }

    var body: some View {
        DisclosureGroup(isExpanded: $open) {
            VStack(alignment: .leading, spacing: 12) {
                ForEach(section.groups) { group in
                    VStack(alignment: .leading, spacing: 10) {
                        if let t = group.title {
                            Text(t).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                        }
                        if group.title == "Crop" { CropControls(model: model) }
                        ForEach(group.params) { DevSlider(param: $0, model: model) }
                    }
                }
            }
            .padding(.top, 8).padding(.bottom, 14)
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

struct DevSlider: View {
    let param: DevParam
    @Bindable var model: EditorModel

    var body: some View {
        let value = model.values[param.key] ?? param.neutral
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(param.label)
                    .onTapGesture(count: 2) { model.checkpoint(); model.set(param.key, to: param.neutral) }
                    .help("Double-click to reset")
                Spacer()
                Text(param.show(value))
                    .foregroundStyle(param.isNeutral(value) ? .secondary : .primary)
                    .monospacedDigit()
            }
            .font(.callout)
            Slider(value: Binding(get: { value }, set: { model.set(param.key, to: $0) }),
                   in: param.lo...param.hi, step: param.step) { editing in
                if editing { model.checkpoint() }
            }
            .accessibilityLabel(param.label)
            .accessibilityValue(param.show(value))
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

    var body: some View {
        DisclosureGroup(isExpanded: $open) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Button("Add linear gradient") { model.addLocal(.gradient) }
                    Button("Add radial") { model.addLocal(.ellipse) }
                }
                .buttonStyle(.borderless).font(.callout)
                ForEach(model.locals.filter { !$0.removed }) { a in LocalCard(k: a.k, model: model) }
            }
            .padding(.top, 8).padding(.bottom, 14)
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

    var body: some View {
        if let a {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(a.kind == .gradient ? "Linear gradient \(k)" : "Radial \(k)").font(.subheadline.weight(.semibold))
                    Spacer()
                    Button { model.removeLocal(k) } label: { Image(systemName: "trash") }
                        .buttonStyle(.borderless).help("Remove this adjustment")
                        .accessibilityLabel("Remove \(a.kind == .gradient ? "linear gradient" : "radial") \(k)")
                }
                slider(a.kind == .gradient ? "Position across" : "Center across", { $0.x * 100 }, { $0.x = $1 / 100 }, in: 0...100, unit: "%")
                slider(a.kind == .gradient ? "Position down" : "Center down", { $0.y * 100 }, { $0.y = $1 / 100 }, in: 0...100, unit: "%")
                if a.kind == .ellipse {
                    slider("Width", { $0.radiusX * 100 }, { $0.radiusX = $1 / 100 }, in: 1...100, unit: "%")
                    slider("Height", { $0.radiusY * 100 }, { $0.radiusY = $1 / 100 }, in: 1...100, unit: "%")
                }
                slider("Angle", { $0.rotation }, { $0.rotation = $1 }, in: a.kind == .gradient ? -180...180 : 0...180, unit: "°")
                slider(a.kind == .gradient ? "Softness" : "Feather", { $0.softness * 100 }, { $0.softness = $1 / 100 },
                       in: a.kind == .gradient ? 1...100 : 0...100, unit: "%")
                slider("Mask strength", { $0.opacity }, { $0.opacity = $1 }, in: 0...100, unit: "%")
                Toggle("Invert the mask", isOn: Binding(get: { a.invert }, set: { v in model.editLocal(k) { $0.invert = v } }))
                    .font(.callout)
                Text("Adjust").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                ForEach(LocalAdjustment.sliders) { p in
                    slider(LocalAdjustment.labels[p.key] ?? p.label, { $0.value(p.key) }, { $0.values[p.key] = $1 },
                           in: p.lo...p.hi, step: p.step, decimals: p.decimals)
                }
            }
            .padding(10)
            .background(RoundedRectangle(cornerRadius: 8).fill(.quaternary.opacity(0.4)))
        }
    }
}

import LighthouseCore
import SwiftUI

/// The crop frame drawn over the picture, to be dragged the way Lightroom's is: pull a corner or an edge, drag inside to move
/// it, or drag outside to draw a new one. The part outside is dimmed and a rule-of-thirds grid shows inside.
struct CropOverlay: View {
    @Bindable var model: EditorModel
    let imageSize: CGSize
    @State private var held: (handle: CropHandle, start: CropRect, from: (x: Double, y: Double))?
    @State private var line: (from: CGPoint, to: CGPoint)?

    var body: some View {
        GeometryReader { geo in
            let shown = MaskGeometry.fit(view: geo.size, image: imageSize)
            if shown.width > 0 {
                // the frame lives in the part of the picture without empty corners
                let w = model.cropWindow(shown: Double(shown.width / shown.height))
                let rect = CGRect(x: shown.minX + w.x * shown.width, y: shown.minY + w.y * shown.height,
                                  width: w.width * shown.width, height: w.height * shown.height)
                let c = model.cropRect
                let f = CGRect(x: rect.minX + c.l * rect.width, y: rect.minY + c.t * rect.height,
                               width: c.width * rect.width, height: c.height * rect.height)
                ZStack {
                    Canvas { ctx, _ in
                        var shade = Path(shown)      // lightly enough to see what is being cut off
                        shade.addRect(f)
                        ctx.fill(shade, with: .color(.black.opacity(0.4)), style: FillStyle(eoFill: true))
                        ctx.stroke(Path(f), with: .color(.white), lineWidth: 1.5)
                        if model.straightening { drawStraightenGuides(ctx, f) }
                        if let line {
                            var level = Path()
                            level.move(to: line.from); level.addLine(to: line.to)
                            ctx.stroke(level, with: .color(.black.opacity(0.5)), lineWidth: 3)
                            ctx.stroke(level, with: .color(.yellow), lineWidth: 1.5)
                        }
                        var grid = Path()
                        for l in CropGuides.lines(model.cropGuide, x: f.minX, y: f.minY, width: f.width, height: f.height) {
                            grid.move(to: CGPoint(x: l.0, y: l.1)); grid.addLine(to: CGPoint(x: l.2, y: l.3))
                        }
                        ctx.stroke(grid, with: .color(.white.opacity(0.45)), lineWidth: 0.75)
                        for (hx, hy, big) in handles(f) {
                            let s: CGFloat = big ? 11 : 8
                            let r = CGRect(x: hx - s / 2, y: hy - s / 2, width: s, height: s)
                            ctx.fill(Path(roundedRect: r, cornerRadius: 2), with: .color(.white))
                            ctx.stroke(Path(roundedRect: r, cornerRadius: 2), with: .color(.black.opacity(0.5)), lineWidth: 0.75)
                        }
                    }
                    .allowsHitTesting(false)
                    Color.clear.contentShape(Rectangle())
                        .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .local)
                            .onChanged { g in
                                if model.leveling { line = (g.startLocation, g.location) } else { drag(g, in: rect) }
                            }
                            .onEnded { _ in
                                held = nil
                                if let l = line, let turn = CropGuides.levelTurn(dx: Double(l.to.x - l.from.x), dy: Double(l.to.y - l.from.y)) {
                                    model.level(by: turn)
                                }
                                line = nil
                            })
                }
            }
        }
        .accessibilityLabel("Crop frame")
    }

    private func handles(_ f: CGRect) -> [(CGFloat, CGFloat, Bool)] {
        [(f.minX, f.minY, true), (f.midX, f.minY, false), (f.maxX, f.minY, true), (f.maxX, f.midY, false),
         (f.maxX, f.maxY, true), (f.midX, f.maxY, false), (f.minX, f.maxY, true), (f.minX, f.midY, false)]
    }

    private func unit(_ p: CGPoint, _ rect: CGRect) -> (x: Double, y: Double) {
        (min(max(Double((p.x - rect.minX) / rect.width), 0), 1), min(max(Double((p.y - rect.minY) / rect.height), 0), 1))
    }

    private func drag(_ g: DragGesture.Value, in rect: CGRect) {
        if held == nil {
            let start = unit(g.startLocation, rect)
            let cur = model.cropRect
            let slop = Double(12 / max(min(rect.width, rect.height), 1))
            if let h = CropMath.hit(cur, at: start, slop: slop) {
                model.checkpoint()
                held = (h, cur, start)
            } else {
                // outside the frame: a new one grows from here
                model.checkpoint()
                let r = CropRect(l: start.x, t: start.y, r: min(start.x + CropMath.minSide, 1), b: min(start.y + CropMath.minSide, 1))
                held = (.bottomRight, r, start)
            }
        }
        guard let h = held else { return }
        let now = unit(g.location, rect)
        model.setCrop(CropMath.drag(h.start, h.handle, from: h.from, to: now, aspect: model.cropShape))
    }
}

/// The crop tool's controls: the shape, the angle, and leaving the tool.
struct CropBar: View {
    @Bindable var model: EditorModel
    private let angle = Develop.param("ashift.rotation")!

    private var shape: some View {
        HStack(spacing: 14) {
            Menu {
                ForEach(EditorModel.cropShapes, id: \.0) { s in
                    Button(s.0) { model.chooseAspect(s.0, s.1 == -1 ? model.pictureRatio : s.1) }
                }
            } label: { Label(model.cropAspectName, systemImage: "aspectratio") }
                .menuStyle(.borderlessButton).fixedSize()
                .help("The shape the crop keeps while you drag it")
            Button { model.swapCropShape() } label: { Image(systemName: "rectangle.portrait.rotate") }
                .buttonStyle(.borderless)
                .help("Turn the crop from landscape to portrait and back (X)")
            Button { model.nextCropGuide() } label: { Image(systemName: "grid") }
                .buttonStyle(.borderless).help("Thirds, golden ratio, diagonals, grid or nothing (O)")
                .accessibilityLabel("Crop guides")
            Toggle("Level", isOn: $model.leveling).toggleStyle(.button).fixedSize()
                .help("Draw a line along the horizon or an upright edge and the photo is straightened to it")
            Button("Auto Level") { Task { await model.autoLevel() } }.fixedSize().help("Straighten the photo from the lines in it")
            Menu("Perspective") {
                Button("Straighten Verticals") { Task { await model.autoPerspective(full: false) } }
                Button("Verticals and Horizontals") { Task { await model.autoPerspective(full: true) } }
                Button("Remove the Correction") { model.setGeometry(rotation: 0, vertical: 0, horizontal: 0) }
            }
            .fixedSize().help("Make converging lines straight again")
        }
    }

    private var ends: some View {
        HStack(spacing: 14) {
            Text(model.cropSizeText).monospacedDigit().foregroundStyle(.secondary).lineLimit(1).fixedSize()
                .help("The size of the cropped photo in pixels")
            Button("Reset") { model.resetCrop() }.buttonStyle(.borderless).fixedSize()
                .help("Put the whole photo back and straighten it")
            Button("Done") { model.cropping = false }.fixedSize()
                .keyboardShortcut(.return, modifiers: [])
                .help("Apply the crop (Return)")
        }
    }

    var body: some View {
        // one row where it fits, else the angle below: a bar wider than the photo pushed the whole window out of shape
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 14) {
                shape
                Divider().frame(height: 22)
                DevSlider(param: angle, model: model).frame(width: 230)
                Divider().frame(height: 22)
                ends
            }
            VStack(spacing: 6) {
                HStack(spacing: 14) { shape; Spacer(minLength: 0); ends }
                DevSlider(param: angle, model: model)
            }
            .frame(minWidth: 480, idealWidth: 560, maxWidth: 640)
        }
        .font(.callout)
        .padding(.horizontal, 16).padding(.vertical, 8)
        .lighthouseGlass(cornerRadius: 14)
    }
}

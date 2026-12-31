import Foundation

/// Local adjustments: a few sliders applied through a gradient or an ellipse, over part of the picture. Each is its
/// own instance (multi_priority 1, 2, ...) of the modules its sliders belong to, all sharing one mask. The same
/// model as `clients/linux/lighthouse_gtk/local.py`; coordinates are fractions of the image.
public struct LocalAdjustment: Identifiable, Equatable {
    /// Depth blur's second mask, on what is farther still, blurs this much.
    public static let depthFarRadius = 30.0
    /// Presets that act on a part of the picture the AI finds: title, what to find, slider values.
    public static let adaptive: [(title: String, what: String, values: [String: Double])] = [
        ("Blur background", "background", ["blurs.radius": 30]),
        ("Depth blur", "depth", ["blurs.radius": 10]),
        ("Deeper sky", "sky", ["exposure.exposure": -0.4, "colorbalancergb.saturation_global": 15, "hazeremoval.strength": 20]),
        ("Brighter subject", "subject", ["exposure.exposure": 0.35, "contrastntexture.gain_coarse": 10]),
        ("Soft background", "background", ["contrastntexture.gain_coarse": -40, "contrastntexture.gain_fine": -40]),
        ("Darker background", "background", ["exposure.exposure": -0.6, "colorbalancergb.saturation_global": -20]),
    ]

    public enum Kind: String { case gradient, ellipse, brush, path, raster, luminance, color
        public var isRange: Bool { self == .luminance || self == .color }
        public var name: String {
            switch self {
            case .gradient: "Linear gradient"
            case .ellipse: "Radial"
            case .brush: "Brush"
            case .path: "Outline"
            case .raster: "Selection"
            case .luminance: "Luminance range"
            case .color: "Color range"
            }
        }
    }

    /// A range of brightness or color: a mask by itself, or a limit on a drawn one (`subtract` keeps it out instead).
    public struct RangeSpec: Equatable {
        public var type: Kind
        public var low = 0.5, high = 1.0, hue = 215.0, width = 60.0, feather = 0.1
        public var subtract = false
        public init(_ type: Kind) { self.type = type; if type == .color { feather = 0.05 } }
        public var json: [String: Any] {
            type == .color ? ["type": "color", "hue": hue, "width": width, "feather": feather]
                           : ["type": "luminance", "range": [low, high], "feather": feather]
        }
        /// The range around one color picked on the photo: its brightness, or its hue.
        public func around(_ r: Double, _ g: Double, _ b: Double) -> RangeSpec {      // 0 to 1
            var out = self
            if type != .color {
                let y = 0.2126 * r + 0.7152 * g + 0.0722 * b
                out.low = (max(y - 0.15, 0) * 100).rounded() / 100
                out.high = (min(y + 0.15, 1) * 100).rounded() / 100
                return out
            }
            let top = max(r, g, b), span = top - min(r, g, b)
            if span == 0 { return out }      // gray has no hue to pick
            let sector = top == r ? (g - b) / span : top == g ? 2 + (b - r) / span : 4 + (r - g) / span
            out.hue = (sector * 60 + 360).truncatingRemainder(dividingBy: 360).rounded()
            return out
        }
        public init?(json s: [String: Any]) {
            guard let t = Kind(rawValue: s["type"] as? String ?? ""), t.isRange else { return nil }
            self.init(t)
            func num(_ v: Any?) -> Double? { (v as? NSNumber)?.doubleValue }
            feather = num(s["feather"]) ?? feather
            hue = num(s["hue"]) ?? hue
            width = num(s["width"]) ?? width
            if let r = s["range"] as? [NSNumber], r.count == 2 { low = r[0].doubleValue; high = r[1].doubleValue }
            subtract = s["op"] as? String == "subtract"
        }
    }
    /// The range a `.luminance` or `.color` mask is made of.
    public var range = RangeSpec(.luminance)
    /// How a shape combines with the mask before it, by the engine's names ("add" is sent as none).
    public enum Op: String, CaseIterable { case add, subtract, intersect
        public var title: String { self == .add ? "Add to the mask" : self == .subtract ? "Take out of the mask" : "Keep only the overlap" }
        public var sign: String { self == .add ? "Plus" : self == .subtract ? "Without" : "Only inside" }
    }
    /// A shape combined with the mask; only the shape of `shape` counts, not its sliders.
    public struct Part: Equatable, Identifiable {
        public var id: Int
        public var op: Op
        public var shape: LocalAdjustment
        public var name: String { "\(op.sign) \(shape.kind.name.lowercased())" }
    }
    /// With erasing and a range that is as many switches as the engine follows.
    public static let maxParts = 4
    public var parts: [Part] = []

    /// Combine another shape with the mask; nil when it has as many as it can.
    public mutating func combine(_ op: Op, _ shape: LocalAdjustment) -> Int? {
        guard parts.count < Self.maxParts else { return nil }
        let id = (parts.map(\.id).max() ?? 0) + 1
        var own = shape
        own.k = k
        parts.append(Part(id: id, op: op, shape: own))
        return id
    }

    /// A brush whose strokes are taken away from the mask and all that is combined with it: none or one.
    public var eraser: [LocalAdjustment] = []
    /// A painted mask erases with its own strokes, until other shapes are combined with it.
    public var erasable: Bool { !kind.isRange && (kind != .brush || !parts.isEmpty) }
    /// The erasing brush, a fresh one when nothing has been erased yet.
    public var erasing: LocalAdjustment { eraser.first ?? LocalAdjustment(k: k, kind: .brush) }

    /// A range that limits a drawn or selected mask.
    public var limit: RangeSpec?

    public static let maxCount = 6
    public static let keys = ["channelmixerrgb.rel_temperature", "channelmixerrgb.rel_tint", "exposure.exposure", "colorbalancergb.contrast", "shadhi.highlights", "toneequal.whites", "shadhi.shadows",
                              "exposure.black", "colorbalancergb.saturation_global", "contrastntexture.gain_coarse", "contrastntexture.gain_fine",
                              "hazeremoval.strength", "soften.amount", "sharpen.amount", "nlmeans.luma", "nlmeans.chroma",
                              "colorbalancergb.vibrance", "blurs.radius"]
    /// Set through another's row (see `Develop.localCombined`).
    public static let partners = Set(Develop.localCombined.values.map(\.partner))
    public static let labels = ["exposure.exposure": "Exposure", "colorbalancergb.contrast": "Contrast", "shadhi.highlights": "Highlights", "toneequal.whites": "Whites",
                                "shadhi.shadows": "Shadows", "exposure.black": "Blacks", "colorbalancergb.saturation_global": "Saturation / Vibrance",
                                "contrastntexture.gain_coarse": "Clarity", "contrastntexture.gain_fine": "Texture",
                                "channelmixerrgb.rel_temperature": "Temp", "channelmixerrgb.rel_tint": "Tint", "hazeremoval.strength": "Dehaze", "soften.amount": "Glow",
                                "sharpen.amount": "Sharpness", "nlmeans.luma": "Noise reduction", "nlmeans.chroma": "Color noise reduction", "blurs.radius": "Blur"]
    public static var sliders: [DevParam] { keys.compactMap(Develop.param) }
    private static var ops: [String] { var seen = Set<String>(); return sliders.compactMap { seen.insert($0.op).inserted ? $0.op : nil } }

    public var k: Int                         // the module instance (multi_priority) it lives in
    public var kind: Kind
    public var x = 0.5, y = 0.5               // gradient anchor, or ellipse center
    public var rotation: Double
    public var softness: Double               // gradient compression, or ellipse border
    public var radiusX = 0.25, radiusY = 0.2  // ellipse only
    public var curvature = 0.0
    /// A brush: the stroke the user painted ([x, y] fractions of the image), the brush radius as a fraction of the width.
    public var points: [[Double]] = []
    public var brushSize = 0.05, hardness = 0.5, flow = 1.0
    /// A brush is several strokes: `breaks` holds the index in `points` where each stroke after the first starts, so two
    /// spots painted apart are not joined by a line, and `cfg` the brush each stroke was painted with (a stroke keeps its
    /// size and hardness when the brush is resized afterwards, and may take away from the mask instead of adding to it).
    public var breaks: [Int] = []
    public var cfg: [BrushStroke] = []
    /// Brush: strokes that overlap add up; off, the strongest one counts.
    public var strengthen = false
    /// Softens the edge of the whole mask, whatever its kind (0 to 1).
    public var feather = 0.0

    public struct BrushStroke: Equatable { public var size: Double, hardness: Double, subtract: Bool
        public init(size: Double, hardness: Double, subtract: Bool) { self.size = size; self.hardness = hardness; self.subtract = subtract } }

    /// The brush's points as separate strokes.
    public var strokes: [[[Double]]] {
        let cuts = Set(breaks.filter { $0 > 0 && $0 < points.count }).sorted()
        var out: [[[Double]]] = [], last = 0
        for c in cuts + [points.count] where c > last { out.append(Array(points[last..<c])); last = c }
        return out
    }

    /// The brush stroke `i` was painted with.
    public func strokeBrush(_ i: Int) -> BrushStroke { i < cfg.count ? cfg[i] : BrushStroke(size: brushSize, hardness: hardness, subtract: false) }

    /// The next painted point starts a new stroke, painted with the brush as it is now (`subtract` takes away from the mask).
    public mutating func beginStroke(subtract: Bool = false) {
        let n = points.count
        if n > 0, !breaks.contains(n) { breaks.append(n) }
        let done = n > 0 ? strokes.count : 0
        while cfg.count < done { cfg.append(BrushStroke(size: brushSize, hardness: hardness, subtract: false)) }
        cfg.removeSubrange(done...)
        cfg.append(BrushStroke(size: brushSize, hardness: hardness, subtract: subtract))
    }

    /// The pointer left the photo while painting: the next point on it starts a new stroke.
    public var gap = false

    /// Take everything painted away.
    public mutating func clearStrokes() { points = []; breaks = []; cfg = [] }
    /// A subject outlined by the AI: closed Bezier nodes [x, y, c1x, c1y, c2x, c2y], fractions of the image.
    public var nodes: [[Double]] = []
    /// A precise selection: the matte the engine keeps, by name.
    public var matte = ""
    public var pathBorder = 0.003
    public var opacity = 100.0
    public var invert = false
    public var values: [String: Double] = [:]
    public var activeOps: Set<String> = []    // modules already switched on in the image's history
    public var removed = false
    public var id: Int { k }

    public init(k: Int, kind: Kind) {
        self.k = k
        self.kind = kind
        rotation = kind == .ellipse ? 90 : 0
        softness = kind == .ellipse ? 0.1 : 0.3
    }

    /// A slider of the masking panel moved: its partner goes with it.
    public mutating func set(_ key: String, to v: Double) {
        let old = value(key)
        guard v != old else { return }
        if let found = Develop.follow(key, from: old, to: v, in: values, table: Develop.localCombined) { values[found.key] = found.value }
        values[key] = v
    }

    /// What the mask's card is headed, also said to a tablet.
    public var title: String {
        let name = switch kind {
        case .gradient: "Linear gradient"
        case .ellipse: "Radial"
        case .brush: "Brush"
        case .path: "Subject"
        case .raster: "Selection"
        case .luminance: "Luminance range"
        case .color: "Color range"
        }
        return "\(name) \(k)"
    }

    public func value(_ key: String) -> Double { values[key] ?? Develop.param(key)?.neutral ?? 0 }

    /// A brush with nothing painted has no mask to send.
    public var isEmpty: Bool { kind == .brush && !strokes.indices.contains { !strokeBrush($0).subtract } }

    public func mask() -> [String: Any] {
        var shapes = drawn()
        for p in parts { shapes += p.shape.drawn(p.op) }
        if erasable, let brush = eraser.first { shapes += brush.drawn(.subtract) }
        if let limit {
            var extra = limit.json
            extra["op"] = limit.subtract ? "subtract" : "intersect"
            shapes.append(extra)
        }
        var out: [String: Any] = ["shapes": shapes, "opacity": opacity, "invert": invert]
        if feather > 0 { out["feather"] = feather }
        if strengthen, kind == .brush { out["strengthen"] = true }
        return out
    }

    /// The shape as the engine takes it, a brush as one shape per stroke. `op` is how it combines with what is before
    /// it; without one, each stroke of a brush adds or erases as it was painted.
    private func drawn(_ op: Op? = nil) -> [[String: Any]] {
        var shape: [String: Any]
        switch kind {
        case .luminance, .color: shape = range.json
        case .raster: shape = ["type": "raster", "matte": matte]
        case .path: shape = ["type": "path", "nodes": nodes, "border": pathBorder]
        case .brush:
            return strokes.enumerated().map { i, pts in
                let b = strokeBrush(i)
                var one: [String: Any] = ["type": "brush", "points": pts, "size": b.size, "hardness": b.hardness, "density": flow]
                let mine = op ?? (b.subtract ? .subtract : .add)
                if mine != .add { one["op"] = mine.rawValue }
                return one
            }
        case .gradient: shape = ["type": "gradient", "anchor": [x, y], "rotation": rotation, "compression": softness, "curvature": curvature]
        case .ellipse: shape = ["type": "ellipse", "center": [x, y], "radius": [radiusX, radiusY], "rotation": rotation, "border": softness]
        }
        if let op, op != .add { shape["op"] = op.rawValue }
        return [shape]
    }

    /// Take the shape from what the engine keeps: one shape, or a brush's strokes. `ops`: the strokes add or erase as saved.
    private mutating func read(_ shapes: [[String: Any]], ops: Bool) {
        guard let s = shapes.first else { return }
        func num(_ v: Any?) -> Double? { (v as? NSNumber)?.doubleValue }
        kind = Kind(rawValue: s["type"] as? String ?? "") ?? .gradient
        if let own = RangeSpec(json: s) { range = own }
        if kind == .raster { matte = s["matte"] as? String ?? "" }
        if kind == .path {
            nodes = (s["nodes"] as? [[NSNumber]])?.filter { $0.count == 6 }.map { $0.map(\.doubleValue) } ?? []
            pathBorder = num(s["border"]) ?? pathBorder
        }
        if kind == .brush {
            clearStrokes()
            for sh in shapes {
                if !points.isEmpty { breaks.append(points.count) }
                points += (sh["points"] as? [[NSNumber]])?.filter { $0.count == 2 }.map { [$0[0].doubleValue, $0[1].doubleValue] } ?? []
                cfg.append(BrushStroke(size: num(sh["size"]) ?? 0.05, hardness: num(sh["hardness"]) ?? 0.5,
                                       subtract: ops && sh["op"] as? String == "subtract"))
            }
            if let last = cfg.last { brushSize = last.size; hardness = last.hardness }
            flow = num(s["density"]) ?? flow
        }
        func pair(_ name: String) -> (Double, Double)? {
            guard let p = s[name] as? [NSNumber], p.count == 2 else { return nil }
            return (p[0].doubleValue, p[1].doubleValue)
        }
        if let p = pair(kind == .gradient ? "anchor" : "center") { (x, y) = p }
        if let r = pair("radius") { (radiusX, radiusY) = r }
        rotation = num(s["rotation"]) ?? rotation
        softness = num(s[kind == .gradient ? "compression" : "border"]) ?? softness
        curvature = num(s["curvature"]) ?? 0
    }

    /// The mask's shape, the parts combined with it, the eraser and the limit from a saved mask: the reverse of `mask()`.
    private mutating func read(mask m: [String: Any]) {
        var rest = m["shapes"] as? [[String: Any]] ?? []
        guard !rest.isEmpty else { return }
        func op(_ s: [String: Any]) -> Op { Op(rawValue: s["op"] as? String ?? "") ?? .add }
        func isBrush(_ s: [String: Any]) -> Bool { s["type"] as? String == "brush" }
        limit = nil; eraser = []; parts = []
        // a range at the end limits the mask; it is not another part of it
        if rest.count > 1, let last = rest.last, op(last) != .add, let found = RangeSpec(json: last) { limit = found; rest.removeLast() }
        let own = isBrush(rest[0]) ? Array(rest.prefix(while: isBrush)) : [rest[0]]
        read(own, ops: true)
        rest.removeFirst(own.count)
        var taken: [[String: Any]] = []
        while let last = rest.last, isBrush(last), op(last) == .subtract { taken.insert(last, at: 0); rest.removeLast() }
        if !taken.isEmpty { var brush = LocalAdjustment(k: k, kind: .brush); brush.read(taken, ops: false); eraser = [brush] }
        while let next = rest.first {
            let how = op(next)
            let run = isBrush(next) ? Array(rest.prefix { isBrush($0) && op($0) == how }) : [next]
            var shape = LocalAdjustment(k: k, kind: .gradient)
            shape.read(run, ops: false)
            parts.append(Part(id: parts.count + 1, op: how, shape: shape))
            rest.removeFirst(run.count)
        }
        opacity = (m["opacity"] as? NSNumber)?.doubleValue ?? 100
        invert = m["invert"] as? Bool ?? false
        feather = (m["feather"] as? NSNumber)?.doubleValue ?? 0
        strengthen = m["strengthen"] as? Bool ?? false
    }

    /// The stack entries that make the image match this adjustment.
    public func entries() -> [[String: Any]] {
        var out: [[String: Any]] = []
        for op in Self.ops {
            let mine = Self.sliders.filter { $0.op == op }
            let on = !removed && !isEmpty && mine.contains { !$0.isNeutral(value($0.key)) }
            if on {
                var params: [String: Any] = [:]
                for (k, v) in Develop.fixed[op] ?? [:] { params[k] = v }
                for (k, v) in Develop.extra[op] ?? [:] { params[k] = v }
                for p in mine { params[p.field] = p.engine(value(p.key)) }
                out.append(["operation": op, "multi_priority": k, "create": true, "params": params, "mask": mask()])
            } else if activeOps.contains(op) {
                out.append(["operation": op, "multi_priority": k, "enabled": false])
            }
        }
        return out
    }

    /// Remember which modules this adjustment has switched on, after its entries were sent.
    public mutating func commit(_ sent: [[String: Any]]) {
        for e in sent where e["multi_priority"] as? Int == k {
            guard let op = e["operation"] as? String else { continue }
            if e["enabled"] as? Bool ?? true { activeOps.insert(op) } else { activeOps.remove(op) }
        }
    }

    public static func stack(_ adjustments: [LocalAdjustment]) -> [[String: Any]] { adjustments.flatMap { $0.entries() } }

    /// A fresh adjustment in the lowest free instance, or nil when all are used.
    /// Red or pet eye: a round mask over the pupil clicked at (x, y), limited to the color there so the skin or fur
    /// around it is left alone, darkening and graying it. A white glow has no color to limit it to.
    public static func eye(among existing: [LocalAdjustment], x: Double, y: Double, radius: Double,
                           _ r: Double, _ g: Double, _ b: Double) -> LocalAdjustment? {      // colors 0 to 1
        guard var a = new(.ellipse, among: existing) else { return nil }
        a.x = x; a.y = y; a.radiusX = radius; a.radiusY = radius; a.rotation = 90; a.softness = radius * 0.3
        if max(r, g, b) - min(r, g, b) > 0.15 {
            var limit = RangeSpec(.color)
            limit.width = 32; limit.feather = 0.01
            a.limit = limit.around(r, g, b)
        }
        a.values["colorbalancergb.saturation_global"] = -100
        a.values["exposure.exposure"] = -1.5
        return a
    }

    public static func new(_ kind: Kind, among existing: [LocalAdjustment]) -> LocalAdjustment? {
        let used = Set(existing.filter { !$0.removed }.map(\.k))
        guard let k = (1...maxCount).first(where: { !used.contains($0) }) else { return nil }
        return LocalAdjustment(k: k, kind: kind)
    }

    /// A copy of this one with the same mask and sliders in a free instance, or nil when all are used.
    public func duplicate(among existing: [LocalAdjustment]) -> LocalAdjustment? {
        guard let free = Self.new(kind, among: existing) else { return nil }
        var made = self
        made.k = free.k
        made.activeOps = []
        for i in made.parts.indices { made.parts[i].shape.k = free.k }
        for i in made.eraser.indices { made.eraser[i].k = free.k }
        return made
    }

    /// A subject: the matte or the outline a `segment` answer carries, as a new adjustment. Nil when all are used or it is neither.
    public static func subject(_ shape: [String: Any], among existing: [LocalAdjustment]) -> LocalAdjustment? {
        if shape["type"] as? String == "raster" {
            guard let name = shape["matte"] as? String, !name.isEmpty, var a = new(.raster, among: existing) else { return nil }
            a.matte = name
            return a
        }
        guard shape["type"] as? String == "path",
              let raw = shape["nodes"] as? [[NSNumber]], raw.count >= 3, raw.allSatisfy({ $0.count == 6 }),
              var a = new(.path, among: existing) else { return nil }
        a.nodes = raw.map { $0.map(\.doubleValue) }
        a.pathBorder = (shape["border"] as? NSNumber)?.doubleValue ?? a.pathBorder
        return a
    }

    /// The model to use for subject selection from a `list_ai_models` answer: the default mask model, else the first.
    public static func maskModel(_ json: [[String: Any]]) -> (id: String, downloaded: Bool)? {
        let ours = json.filter { $0["task"] as? String == "mask" }
        guard let m = ours.first(where: { $0["default"] as? Bool == true }) ?? ours.first, let id = m["id"] as? String else { return nil }
        return (id, m["status"] as? String == "downloaded")
    }

    /// The adjustments saved in a get_history result: enabled instances above 0 that carry a mask.
    public static func from(history: [[String: Any]]) -> [LocalAdjustment] {
        var latest: [String: [String: Any]] = [:]
        for item in history {
            let k = item["multi_priority"] as? Int ?? 0
            if k > 0, let op = item["operation"] as? String, ops.contains(op) { latest["\(k)|\(op)"] = item }
        }
        var found: [Int: LocalAdjustment] = [:]
        for key in latest.keys.sorted() {
            guard let item = latest[key], let k = item["multi_priority"] as? Int, let op = item["operation"] as? String else { continue }
            var a = found[k] ?? LocalAdjustment(k: k, kind: .gradient)
            if item["enabled"] as? Bool == true {
                if let m = item["mask"] as? [String: Any] { a.read(mask: m) }
                a.activeOps.insert(op)
                let fields = item["fields"] as? [String: Any] ?? [:]
                for p in sliders where p.op == op {
                    if let v = (fields[p.field] as? NSNumber)?.doubleValue { a.values[p.key] = (v - p.offset) / p.factor }
                }
            }
            found[k] = a
        }
        return found.keys.sorted().compactMap { found[$0] }.filter { !$0.activeOps.isEmpty }
    }
}

extension [LocalAdjustment] {
    /// Add a mask. One removed a moment ago, and not yet saved as gone, gives its number to the new one, which takes
    /// over what that one had switched on: the next save then changes or switches off each of those.
    public mutating func put(_ a: LocalAdjustment) {
        var a = a
        for old in self where old.removed && old.k == a.k { a.activeOps.formUnion(old.activeOps) }
        removeAll { $0.removed && $0.k == a.k }
        append(a)
    }
}

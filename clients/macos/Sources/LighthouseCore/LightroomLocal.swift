import Foundation

/// Lightroom's local adjustments (the masks under MaskGroupBasedCorrections in a catalog) as local adjustments.
/// Brushes and radial gradients are read; other mask kinds are reported by name. The same mapping as
/// `clients/linux/lighthouse_gtk/lr_local.py`, checked against a real Lightroom Classic 15 catalog. The brush
/// radius and the radial feather are Lightroom-internal scales and are mapped approximately.
public enum LightroomLocal {
    /// A Lua-style table value: a string, or a table with named fields and positional items.
    indirect enum Node {
        case text(String)
        case table(named: [String: Node], items: [Node])

        var string: String? { if case .text(let s) = self { return s } else { return nil } }
        var named: [String: Node] { if case .table(let n, _) = self { return n } else { return [:] } }
        var items: [Node] { if case .table(_, let i) = self { return i } else { return [] } }
        func number(_ key: String) -> Double? { named[key]?.string.flatMap { Double($0.replacingOccurrences(of: "+", with: "")) } }
        func flag(_ key: String, _ fallback: Bool = false) -> Bool { named[key]?.string.map { $0.lowercased() == "true" } ?? fallback }
    }

    static func parse(_ text: String, from start: String.Index) -> Node {
        let c = Array(text[start...])
        var i = 0
        func skip() { while i < c.count, c[i].isWhitespace || c[i] == "," { i += 1 } }
        func isName(_ ch: Character) -> Bool { ch.isLetter || ch.isNumber || ch == "_" }
        func value() -> Node {
            skip()
            guard i < c.count else { return .text("") }
            if c[i] == "{" { return table() }
            if c[i] == "\"" {
                i += 1
                var s = ""
                while i < c.count, c[i] != "\"" { if c[i] == "\\", i + 1 < c.count { i += 1 }; s.append(c[i]); i += 1 }
                i += 1
                return .text(s)
            }
            var s = ""
            while i < c.count, !(c[i].isWhitespace || c[i] == "," || c[i] == "{" || c[i] == "}") { s.append(c[i]); i += 1 }
            return .text(s)
        }
        func table() -> Node {
            i += 1
            var named: [String: Node] = [:], items: [Node] = []
            while true {
                skip()
                guard i < c.count else { break }
                if c[i] == "}" { i += 1; break }
                var j = i
                while j < c.count, isName(c[j]) { j += 1 }
                var k = j
                while k < c.count, c[k] == " " { k += 1 }
                if j > i, k < c.count, c[k] == "=", !(c[i].isNumber) {
                    let name = String(c[i..<j])
                    i = k + 1
                    named[name] = value()
                } else {
                    items.append(value())
                }
            }
            return .table(named: named, items: items)
        }
        return table()
    }

    /// The corrections in a develop-settings text.
    static func corrections(_ lua: String) -> [Node] {
        guard let r = lua.range(of: "MaskGroupBasedCorrections"), let open = lua[r.upperBound...].firstIndex(of: "{") else { return [] }
        return parse(lua, from: open).items
    }

    static let local: [String: (key: String, scale: Double)] = {
        var out: [String: (key: String, scale: Double)] = [:]
        for (name, target) in Lightroom.map { out["Local" + name] = target }
        return out
    }()

    /// A mask's settings are stored as fractions: -1..1 for -100..100, and exposure in quarters of its -4..4 stops.
    static func localScale(_ name: String) -> Double { name.hasPrefix("LocalExposure") ? 4 : 100 }

    /// Adjustments from a settings text: one per mask shape, from instance 1, and the mask kinds that were not read.
    /// `aspect` is the picture's width over its height.
    public static func adjustments(_ lua: String, aspect: Double) -> (found: [LocalAdjustment], unread: [String]) {
        var found: [LocalAdjustment] = []
        var unread = Set<String>()
        for c in corrections(lua) where c.flag("CorrectionActive", true) {
            var values: [String: Double] = [:]
            for key in c.named.keys {
                guard let target = local[key], let n = c.number(key), n != 0, let slider = Develop.param(target.key) else { continue }
                values[target.key] = max(slider.lo, min(slider.hi, n * target.scale * localScale(key) * (c.number("CorrectionAmount") ?? 1)))
            }
            var shapes: [LocalAdjustment] = []
            var invert = false
            for group in c.named["CorrectionMasks"]?.items ?? [] {
                if group.flag("MaskInverted") { invert = true }
                switch group.named["What"]?.string ?? "" {
                case "Mask/Aggregate":
                    for sub in group.named["Masks"]?.items ?? [] {
                        guard sub.named["What"]?.string == "Mask/Paint" else { unread.insert(sub.named["What"]?.string ?? "mask"); continue }
                        var a = LocalAdjustment(k: 0, kind: .brush)
                        a.points = (sub.named["Dabs"]?.items ?? []).compactMap { d in
                            let p = (d.string ?? "").split(separator: " ")
                            guard p.count == 3, p[0] == "d", let x = Double(p[1]), let y = Double(p[2]) else { return nil }
                            return [min(1, max(0, x)), min(1, max(0, y))]
                        }
                        a.brushSize = max(0.002, min(0.5, sub.number("Radius") ?? 0.05))
                        a.flow = max(0, min(1, sub.number("Flow") ?? 1))
                        if !a.points.isEmpty { shapes.append(a) }
                    }
                case "Mask/CircularGradient":
                    guard let l = group.number("Left"), let r = group.number("Right"), let t = group.number("Top"), let b = group.number("Bottom") else { continue }
                    let (w, h) = aspect >= 1 ? (aspect, 1.0) : (1.0, 1 / aspect)     // picture size in units of its shorter side
                    var a = LocalAdjustment(k: 0, kind: .ellipse)
                    a.x = (l + r) / 2; a.y = (t + b) / 2
                    a.radiusX = max(0.005, abs(r - l) / 2 * w); a.radiusY = max(0.005, abs(b - t) / 2 * h)
                    a.rotation = group.number("Angle") ?? 0
                    a.softness = max(0.005, (group.number("Feather") ?? 0) / 100 * 0.25)
                    if !group.flag("Flipped") { invert.toggle() }      // Lightroom's "flipped" is the usual inside-the-oval case
                    shapes.append(a)
                case let other:
                    unread.insert(other.isEmpty ? "mask" : other)
                }
            }
            if shapes.isEmpty || values.isEmpty { continue }
            for var a in shapes {
                guard found.count < LocalAdjustment.maxCount else { break }
                a.k = found.count + 1
                a.invert = invert
                a.values = values
                found.append(a)
            }
        }
        return (found, unread.sorted())
    }
}

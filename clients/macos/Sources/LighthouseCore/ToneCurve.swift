import Foundation

/// The tone curve: its nodes and the stack entry that applies it. A curve is a list of (x, y) points in 0...1, x
/// strictly rising, 2 to 20 of them. The same rules as `clients/linux/lighthouse_gtk/curve.py`.
public struct ToneCurve: Equatable {
    public static let minNodes = 2, maxNodes = 20
    public static let gap = 0.01          // the closest two nodes may sit, so x keeps rising
    public static let kinds: [(key: String, label: String)] = [("monotone", "Smooth (monotone)"), ("cubic", "Cubic spline"),
                                                                ("catmull", "Catmull-Rom")]

    public var nodes: [CGPoint] = [CGPoint(x: 0, y: 0), CGPoint(x: 1, y: 1)]
    public var kind = "monotone"
    public var active = false             // the module is on in the image's history

    public init() {}

    public var isIdentity: Bool { nodes.count == 2 && nodes.allSatisfy { abs($0.x - $0.y) < 1e-6 } }

    /// Add a node at (x, y); returns its index, or nil when the list is full or the spot is too near another node.
    @discardableResult
    public mutating func add(x: Double, y: Double) -> Int? {
        let x = min(max(x, 0), 1), y = min(max(y, 0), 1)
        guard nodes.count < Self.maxNodes, !nodes.contains(where: { abs($0.x - x) < Self.gap }) else { return nil }
        nodes.append(CGPoint(x: x, y: y))
        nodes.sort { $0.x < $1.x }
        return nodes.firstIndex { $0.x == x && $0.y == y }
    }

    /// Node i moved to (x, y); it stays between its neighbours, and the end nodes keep their x.
    public mutating func move(_ i: Int, x: Double, y: Double) {
        guard nodes.indices.contains(i) else { return }
        let y = min(max(y, 0), 1)
        var x = x
        if i == 0 { x = nodes[0].x }
        else if i == nodes.count - 1 { x = nodes[i].x }
        else { x = min(max(x, nodes[i - 1].x + Self.gap), nodes[i + 1].x - Self.gap) }
        nodes[i] = CGPoint(x: x, y: y)
    }

    /// Node i removed; the two end nodes cannot be.
    public mutating func remove(_ i: Int) {
        guard i > 0, i < nodes.count - 1, nodes.count > Self.minNodes else { return }
        nodes.remove(at: i)
    }

    public func nearest(x: Double, y: Double, reach: Double = 0.04) -> Int? {
        var best: Int?, bestD = reach * reach
        for (i, p) in nodes.enumerated() {
            let d = (p.x - x) * (p.x - x) + (p.y - y) * (p.y - y)
            if d <= bestD { best = i; bestD = d }
        }
        return best
    }

    /// The stack entry for this curve: nil when it is the identity and was never applied.
    public func entry() -> [String: Any]? {
        if isIdentity { return active ? ["operation": "rgbcurve", "enabled": false] : nil }
        let pts: [[Double]] = nodes.map { p in
            let x = Double(p.x), y = Double(p.y)
            return [(x * 1e5).rounded() / 1e5, (y * 1e5).rounded() / 1e5]
        }
        return ["operation": "rgbcurve", "params": [String: Any](),
                "curve": ["channel": 0, "type": kind, "nodes": pts] as [String: Any]]
    }

    /// The rgbcurve instance that holds the red, green and blue curves, apart from the linked one (0) and the locals (1-6).
    public static let channelInstance = 7

    /// The stack entry for the red, green and blue curves (independent channels): nil when all are the identity and never applied.
    public static func channelsEntry(_ rgb: [ToneCurve], wasActive: Bool) -> [String: Any]? {
        if rgb.allSatisfy({ $0.isIdentity }) {
            return wasActive ? ["operation": "rgbcurve", "multi_priority": channelInstance, "enabled": false] : nil
        }
        var curves = [[String: Any]]()
        for (i, c) in rgb.enumerated() {
            let pts: [[Double]] = c.nodes.map { p in
                let x = Double(p.x), y = Double(p.y)
                return [(x * 1e5).rounded() / 1e5, (y * 1e5).rounded() / 1e5]
            }
            curves.append(["channel": i, "mode": "independent", "type": c.kind, "nodes": pts])
        }
        return ["operation": "rgbcurve", "multi_priority": channelInstance, "create": true,
                "params": [String: Any](), "curve": curves]
    }

    /// The red, green and blue curves from the per-channel instance in a get_history result; identities when there is none.
    public static func channels(fromHistory history: [[String: Any]]) -> [ToneCurve] {
        var rgb = [ToneCurve(), ToneCurve(), ToneCurve()]
        guard let item = history.last(where: { $0["operation"] as? String == "rgbcurve" && ($0["multi_priority"] as? Int ?? 0) == channelInstance }),
              item["enabled"] as? Bool == true, let curves = item["curves"] as? [[String: Any]] else { return rgb }
        for cv in curves {
            guard let ch = cv["channel"] as? Int, (0...2).contains(ch),
                  let pts = cv["nodes"] as? [[NSNumber]], pts.count >= minNodes else { continue }
            rgb[ch].nodes = pts.map { CGPoint(x: $0[0].doubleValue, y: $0[1].doubleValue) }
            rgb[ch].kind = cv["type"] as? String ?? "monotone"
        }
        return rgb
    }

    /// The last enabled rgbcurve's first channel in a get_history result, or the identity.
    public static func from(history: [[String: Any]]) -> ToneCurve {
        var c = ToneCurve()
        guard let item = history.last(where: { $0["operation"] as? String == "rgbcurve" && ($0["multi_priority"] as? Int ?? 0) == 0 }),
              item["enabled"] as? Bool == true,
              let curves = item["curves"] as? [[String: Any]],
              let first = curves.first(where: { ($0["channel"] as? Int) == 0 }),
              let pts = first["nodes"] as? [[NSNumber]], pts.count >= minNodes else { return c }
        c.nodes = pts.map { CGPoint(x: $0[0].doubleValue, y: $0[1].doubleValue) }
        c.kind = first["type"] as? String ?? "monotone"
        c.active = !c.isIdentity
        return c
    }

    /// Points along a smooth monotone curve through the nodes, for drawing it (Fritsch-Carlson).
    public func sample(_ count: Int = 64) -> [CGPoint] {
        let n = nodes.count
        var xs = [Double](), ys = [Double]()
        for p in nodes { xs.append(Double(p.x)); ys.append(Double(p.y)) }
        var d = [Double]()
        for i in 0..<(n - 1) { d.append((ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i])) }
        var m = [Double](repeating: 0, count: n)
        m[0] = d[0]
        m[n - 1] = d[n - 2]
        if n > 2 {
            for i in 1..<(n - 1) {
                let both: Double = d[i - 1] * d[i]
                m[i] = both <= 0 ? 0 : (d[i - 1] + d[i]) / 2
            }
        }
        for i in 0..<(n - 1) {
            if d[i] == 0 { m[i] = 0; m[i + 1] = 0; continue }
            let a: Double = m[i] / d[i]
            let b: Double = m[i + 1] / d[i]
            let s: Double = a * a + b * b
            if s > 9 {
                let t: Double = 3 / s.squareRoot()
                m[i] = t * a * d[i]
                m[i + 1] = t * b * d[i]
            }
        }
        var out = [CGPoint]()
        var seg = 0
        for k in 0...count {
            let x = Double(k) / Double(count)
            while seg < n - 2 && x > xs[seg + 1] { seg += 1 }
            let h: Double = xs[seg + 1] - xs[seg]
            let t: Double = min(max((x - xs[seg]) / h, 0), 1)
            let t2: Double = t * t
            let t3: Double = t2 * t
            let h00: Double = 2 * t3 - 3 * t2 + 1
            let h10: Double = t3 - 2 * t2 + t
            let h01: Double = -2 * t3 + 3 * t2
            let h11: Double = t3 - t2
            var y: Double = h00 * ys[seg]
            y += h10 * h * m[seg]
            y += h01 * ys[seg + 1]
            y += h11 * h * m[seg + 1]
            out.append(CGPoint(x: x, y: min(max(y, 0), 1)))
        }
        return out
    }
}

import CoreGraphics
import Foundation

/// One spot: a circle the engine's retouch module fills from another part of the picture. Fractions of the image;
/// the radius is a fraction of the shorter side.
public struct Spot: Equatable {
    public var tx: Double, ty: Double, sx: Double, sy: Double
    public var radius = SpotSet.defaultRadius
    public var algo = "heal"

    public init(tx: Double, ty: Double, sx: Double, sy: Double, radius: Double = SpotSet.defaultRadius, algo: String = "heal") {
        self.tx = tx; self.ty = ty; self.sx = sx; self.sy = sy; self.radius = radius; self.algo = algo
    }

    public func json() -> [String: Any] {
        ["target": [tx, ty], "source": [sx, sy], "radius": radius, "feather": 0.02, "algo": algo]
    }
}

/// Spot removal: heal or clone circles. The same model as `clients/linux/lighthouse_gtk/spots.py`.
public struct SpotSet: Equatable {
    public static let maxSpots = 100
    public static let defaultRadius = 0.03
    public var spots: [Spot] = []
    public var algo = "heal"                  // what a new spot does
    public var radius = defaultRadius         // how big a new spot is
    public var active = false                 // retouch is switched on in the image's history

    public init() {}

    /// Where to copy from when a spot is placed: beside it, on the side with more room.
    public static func autoSource(tx: Double, ty: Double, radius: Double, in r: CGRect) -> (Double, Double) {
        let w = max(Double(r.width), 1), h = max(Double(r.height), 1)
        let dx = 2.5 * radius * min(w, h) / w
        let sx = tx + dx <= 1 ? tx + dx : tx - dx
        return (min(max(sx, 0), 1), ty)
    }

    /// Place a spot under `p`, a point in the view. Returns its index, or nil when it would fall outside the picture.
    @discardableResult
    public mutating func add(at p: CGPoint, in r: CGRect) -> Int? {
        guard r.width > 0, r.height > 0, spots.count < Self.maxSpots else { return nil }
        let fx = Double(p.x - r.minX) / Double(r.width), fy = Double(p.y - r.minY) / Double(r.height)
        guard (0...1).contains(fx), (0...1).contains(fy) else { return nil }
        let (sx, sy) = Self.autoSource(tx: fx, ty: fy, radius: radius, in: r)
        spots.append(Spot(tx: fx, ty: fy, sx: sx, sy: sy, radius: radius, algo: algo))
        return spots.count - 1
    }

    /// The index of the spot whose source handle is within `reach` points of `p`, or nil.
    public func hitSource(at p: CGPoint, in r: CGRect, reach: Double = MaskGeometry.hit) -> Int? {
        for i in spots.indices.reversed() {
            let hx = Double(r.minX) + spots[i].sx * Double(r.width), hy = Double(r.minY) + spots[i].sy * Double(r.height)
            let dx = hx - Double(p.x), dy = hy - Double(p.y)
            if (dx * dx + dy * dy).squareRoot() <= reach { return i }
        }
        return nil
    }

    public mutating func moveSource(_ i: Int, to p: CGPoint, in r: CGRect) {
        guard r.width > 0, r.height > 0, spots.indices.contains(i) else { return }
        spots[i].sx = min(max(Double(p.x - r.minX) / Double(r.width), 0), 1)
        spots[i].sy = min(max(Double(p.y - r.minY) / Double(r.height), 0), 1)
    }

    /// The stack entry for the engine: the spots, or retouch switched off once they are all gone.
    public func entries() -> [[String: Any]] {
        if !spots.isEmpty { return [["operation": "retouch", "spots": spots.map { $0.json() }]] }
        return active ? [["operation": "retouch", "enabled": false]] : []
    }

    public mutating func commit(_ sent: [[String: Any]]) {
        if sent.contains(where: { $0["operation"] as? String == "retouch" }) { active = !spots.isEmpty }
    }

    /// The spots saved in a get_history result: the last retouch step that carries spots.
    public static func from(history: [[String: Any]]) -> SpotSet {
        var out = SpotSet()
        for item in history where item["operation"] as? String == "retouch" && (item["multi_priority"] as? Int ?? 0) == 0 {
            out.active = item["enabled"] as? Bool ?? false
            out.spots = []
            guard out.active else { continue }
            for s in item["spots"] as? [[String: Any]] ?? [] {
                guard let algo = s["algo"] as? String, algo == "heal" || algo == "clone",
                      let t = s["target"] as? [NSNumber], t.count == 2, let src = s["source"] as? [NSNumber], src.count == 2
                else { continue }
                out.spots.append(Spot(tx: t[0].doubleValue, ty: t[1].doubleValue, sx: src[0].doubleValue, sy: src[1].doubleValue,
                                      radius: (s["radius"] as? NSNumber)?.doubleValue ?? defaultRadius, algo: algo))
            }
        }
        return out
    }
}

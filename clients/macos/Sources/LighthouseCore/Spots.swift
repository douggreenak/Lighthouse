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
        ["target": [tx, ty], "source": [sx, sy], "radius": radius, "feather": min(0.02, 0.4 * radius), "algo": algo]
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
    public var selected: Int?                 // the one that size, kind and Delete act on

    /// The selected spot, or nil.
    public var current: Spot? { selected.flatMap { spots.indices.contains($0) ? spots[$0] : nil } }

    public init() {}

    /// Add what find_dust returned, leaving out those already under a spot. Returns how many were added.
    public mutating func addFound(_ found: [[String: Any]]) -> Int {
        var added = 0
        for f in found {
            guard let t = f["target"] as? [Double], let s = f["source"] as? [Double], t.count == 2, s.count == 2,
                  let r = (f["radius"] as? NSNumber)?.doubleValue else { continue }
            if spots.count >= Self.maxSpots || spots.contains(where: { hypot($0.tx - t[0], $0.ty - t[1]) < $0.radius }) { continue }
            spots.append(Spot(tx: t[0], ty: t[1], sx: s[0], sy: s[1], radius: r, algo: "heal"))
            added += 1
        }
        if added > 0 { selected = nil }
        return added
    }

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
        selected = spots.count - 1
        return spots.count - 1
    }

    /// The circle to take hold of at `p`, its target or its source, or nil. The nearest center wins: circles overlap.
    public func hit(at p: CGPoint, in r: CGRect) -> (index: Int, source: Bool)? {
        var best = Double.infinity, found: (Int, Bool)?
        for i in spots.indices.reversed() {
            let s = spots[i]
            let own = max(s.radius * Double(min(r.width, r.height)), MaskGeometry.hit)
            for (source, x, y, reach) in [(true, s.sx, s.sy, MaskGeometry.hit), (false, s.tx, s.ty, own)] {
                let dx = Double(r.minX) + x * Double(r.width) - Double(p.x), dy = Double(r.minY) + y * Double(r.height) - Double(p.y)
                let d = (dx * dx + dy * dy).squareRoot()
                if d <= reach && d < best { best = d; found = (i, source) }
            }
        }
        return found
    }

    /// Move spot `i` by (dx, dy) points from `start`, its copy at the press: where it copies from, or the whole of it.
    public mutating func drag(_ i: Int, source: Bool, from start: Spot, by d: CGSize, in r: CGRect) {
        guard r.width > 0, r.height > 0, spots.indices.contains(i) else { return }
        let dx = Double(d.width / r.width), dy = Double(d.height / r.height)
        spots[i].sx = min(max(start.sx + dx, 0), 1)
        spots[i].sy = min(max(start.sy + dy, 0), 1)
        guard !source else { return }
        spots[i].tx = min(max(start.tx + dx, 0), 1)
        spots[i].ty = min(max(start.ty + dy, 0), 1)
    }

    /// Set the size or kind for new spots and for the selected one.
    public mutating func change(radius: Double? = nil, algo: String? = nil) {
        if let radius { self.radius = radius }
        if let algo { self.algo = algo }
        guard let i = selected, spots.indices.contains(i) else { return }
        if let radius { spots[i].radius = radius }
        if let algo { spots[i].algo = algo }
    }

    /// Move the selected spot by an arrow key, or with `resize` make it larger (right, up) or smaller.
    public mutating func nudge(dx: Int, dy: Int, resize: Bool, fine: Bool) {
        guard let i = selected, spots.indices.contains(i) else { return }
        if resize {
            spots[i].radius = min(max(spots[i].radius * (1 + (fine ? 0.03 : 0.1) * Double(dx - dy)), 0.005), 0.2)
            radius = spots[i].radius
        } else {
            let step = fine ? 0.002 : 0.01
            spots[i].tx = min(max(spots[i].tx + Double(dx) * step, 0), 1)
            spots[i].ty = min(max(spots[i].ty + Double(dy) * step, 0), 1)
        }
    }

    /// A spot in the middle of the picture, for work without a pointer. The picture's size only places its source.
    public mutating func addInMiddle(of size: CGSize) {
        add(at: CGPoint(x: size.width / 2, y: size.height / 2), in: CGRect(origin: .zero, size: size))
    }

    public mutating func removeSelected() {
        guard let i = selected, spots.indices.contains(i) else { return }
        spots.remove(at: i)
        selected = nil
    }

    /// Select a spot; the size and kind for the next one follow it.
    public mutating func select(_ i: Int) {
        guard spots.indices.contains(i) else { return }
        selected = i
        radius = spots[i].radius
        algo = spots[i].algo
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

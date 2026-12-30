import Foundation

/// Paint to remove: take out what was painted over by healing it from the best-matching nearby patches. The painted
/// area is covered with heal circles and, for each circle, this looks around it for the patch whose surroundings look
/// most like the circle's own, so the fill blends in. A patch-based heal, not a generative fill: it removes what can be
/// rebuilt from the rest of the picture and cannot invent what is not there.
/// The same method as `clients/linux/lighthouse_gtk/ai_remove.py`. Coordinates are fractions of the image; `aspect` is
/// width / height, since a spot's radius is a fraction of the shorter side.
public enum AiRemove {
    public static let maxRadius = 0.09        // the biggest circle, as a fraction of the shorter side; a larger object is tiled
    public static let maxSpots = 40
    public static let grow = 1.12             // circles reach a little past the outline so the edge is healed too
    public static let maxArea = 0.12          // an outline bigger than this is background, not an object

    public typealias Point = (x: Double, y: Double)

    /// A small copy of the picture: `rgb` holds R, G, B per pixel, row after row.
    public struct Pixels {
        public var width: Int, height: Int, rgb: [UInt8]
        public init(width: Int, height: Int, rgb: [UInt8]) { self.width = width; self.height = height; self.rgb = rgb }
        func at(_ fx: Double, _ fy: Double) -> (Int, Int, Int) {
            let x = min(max(Int(fx * Double(width)), 0), width - 1), y = min(max(Int(fy * Double(height)), 0), height - 1)
            let i = 3 * (y * width + x)
            return (Int(rgb[i]), Int(rgb[i + 1]), Int(rgb[i + 2]))
        }
    }

    /// The outline of a `path` shape as fractions, flattening its Bezier curves. Nodes are [x, y, c1x, c1y, c2x, c2y].
    public static func polygon(_ nodes: [[Double]], steps: Int = 6) -> [Point] {
        var pts: [Point] = []
        for (i, nd) in nodes.enumerated() {
            let nx = nodes[(i + 1) % nodes.count]
            let p0 = (nd[0], nd[1]), p1 = (nd[4], nd[5]), p2 = (nx[2], nx[3]), p3 = (nx[0], nx[1])
            for k in 0..<steps {
                let t = Double(k) / Double(steps), u = 1 - t
                pts.append((u * u * u * p0.0 + 3 * u * u * t * p1.0 + 3 * u * t * t * p2.0 + t * t * t * p3.0,
                            u * u * u * p0.1 + 3 * u * u * t * p1.1 + 3 * u * t * t * p2.1 + t * t * t * p3.1))
            }
        }
        return pts
    }

    static func inside(_ poly: [Point], _ x: Double, _ y: Double) -> Bool {
        var c = false
        var j = poly.count - 1
        for i in poly.indices {
            let (xi, yi) = poly[i], (xj, yj) = poly[j]
            if (yi > y) != (yj > y), x < (xj - xi) * (y - yi) / ((yj - yi) == 0 ? 1e-12 : (yj - yi)) + xi { c.toggle() }
            j = i
        }
        return c
    }

    static func edgeDist(_ poly: [Point], _ x: Double, _ y: Double) -> Double {
        var best = 1e9
        for i in poly.indices {
            let (ax, ay) = poly[i], (bx, by) = poly[(i + 1) % poly.count]
            let dx = bx - ax, dy = by - ay
            let t = (dx == 0 && dy == 0) ? 0 : max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
            best = min(best, hypot(x - ax - t * dx, y - ay - t * dy))
        }
        return best
    }

    static func scale(_ aspect: Double) -> (Double, Double) { aspect >= 1 ? (aspect, 1) : (1, 1 / aspect) }

    /// Circles (cx, cy, r) in fractions (r of the shorter side) that together cover the outline.
    public static func cover(_ poly: [Point], aspect: Double) -> [(Double, Double, Double)] {
        let (sx, sy) = scale(aspect)       // work in units of the shorter side so a circle is round
        let q = poly.map { (x: $0.x * sx, y: $0.y * sy) }
        let xs = q.map(\.x), ys = q.map(\.y)
        let x0 = xs.min()!, x1 = xs.max()!, y0 = ys.min()!, y1 = ys.max()!
        let cx = (x0 + x1) / 2, cy = (y0 + y1) / 2
        let need = q.map { hypot($0.x - cx, $0.y - cy) }.max()! * grow
        if need <= maxRadius { return [(cx / sx, cy / sy, max(need, 0.006))] }
        let r = maxRadius * 0.9, step = r * 1.35
        var out: [(Double, Double, Double)] = []
        var y = y0, row = 0
        while y <= y1 + step * 0.5 && out.count < maxSpots {
            var x = x0 + (row % 2 == 1 ? step / 2 : 0)
            while x <= x1 + step * 0.5 && out.count < maxSpots {
                if inside(q, x, y) || edgeDist(q, x, y) < r * 0.6 { out.append((x / sx, y / sy, r)) }
                x += step
            }
            y += step * 0.87
            row += 1
        }
        return out
    }

    static func ring(_ cx: Double, _ cy: Double, _ r: Double, _ aspect: Double, n: Int = 24, out: Double = 1.3) -> [Point] {
        let (sx, sy) = scale(aspect)
        return (0..<n).map { k in
            let a = 2 * Double.pi * Double(k) / Double(n)
            return (cx + out * r * cos(a) / sx, cy + out * r * sin(a) / sy)
        }
    }

    /// Where a circle at `target` (radius r) should copy from: the nearby patch, clear of the object, whose surroundings
    /// differ least from the target's.
    public static func pickSource(_ px: Pixels, inside: (Double, Double) -> Bool, edge: (Double, Double) -> Double,
                                  target: Point, r: Double, aspect: Double) -> Point? {
        let (sx, sy) = scale(aspect)
        let rg = ring(target.x, target.y, r, aspect)
        let known = rg.enumerated().filter { (0...1).contains($0.element.x) && (0...1).contains($0.element.y) && !inside($0.element.x, $0.element.y) }
        var best: Point?, bestScore = 1e18
        for dist in [2.3, 3.2, 4.6, 6.5, 9.0] {
            for a in 0..<20 {
                let ang = 2 * Double.pi * Double(a) / 20 + dist
                let cx = target.x + dist * r * cos(ang) / sx, cy = target.y + dist * r * sin(ang) / sy
                let sring = ring(cx, cy, r, aspect)
                if !sring.allSatisfy({ (0...1).contains($0.x) && (0...1).contains($0.y) }) { continue }
                // the patch must not take any of the object, and a margin around it
                if (sring + [(cx, cy)]).contains(where: { inside($0.x, $0.y) || edge($0.x, $0.y) < 0.2 * r / max(sx, sy) }) { continue }
                var score: Double
                if !known.isEmpty {
                    score = 0
                    for (k, p) in known {
                        let a1 = px.at(p.x, p.y), b1 = px.at(sring[k].x, sring[k].y)
                        score += Double(abs(a1.0 - b1.0) + abs(a1.1 - b1.1) + abs(a1.2 - b1.2))
                    }
                    score = score / Double(known.count) + 6.0 * dist       // a nearer patch matches the light and texture better
                } else { score = dist }
                if score < bestScore { best = (cx, cy); bestScore = score }
            }
        }
        return best
    }

    /// The outline's area as a fraction of the picture.
    public static func area(_ poly: [Point]) -> Double {
        abs(poly.indices.reduce(0.0) { $0 + poly[$1].x * poly[($1 + 1) % poly.count].y - poly[($1 + 1) % poly.count].x * poly[$1].y }) / 2
    }

    static func differ(_ px: Pixels, _ a: Point, _ b: Point) -> Double {
        let p = px.at(a.x, a.y), q = px.at(b.x, b.y)
        return Double(abs(p.0 - q.0) + abs(p.1 - q.1) + abs(p.2 - q.2))
    }

    static func inPicture(_ p: Point) -> Bool { (0...1).contains(p.x) && (0...1).contains(p.y) }

    /// One shift that moves all the circles onto clean picture, so that a large object is covered by one piece of its
    /// surroundings, texture and all, and not by a patchwork.
    static func commonShift(_ px: Pixels, inside: (Double, Double) -> Bool, circles: [(Double, Double, Double)],
                            aspect: Double) -> (dx: Double, dy: Double, mismatch: Double)? {
        let (sx, sy) = scale(aspect)
        // where the object meets what is left of the picture: what the shifted piece has to agree with
        let border = circles.flatMap { ring($0.0, $0.1, $0.2, aspect, n: 12) }.filter { inPicture($0) && !inside($0.x, $0.y) }
        if border.count < 6 { return nil }
        let wide = circles.map { ($0.0 + $0.2 / sx) * sx }.max()! - circles.map { ($0.0 - $0.2 / sx) * sx }.min()!
        let high = circles.map { ($0.1 + $0.2 / sy) * sy }.max()! - circles.map { ($0.1 - $0.2 / sy) * sy }.min()!
        let patches = circles.flatMap { ring($0.0, $0.1, $0.2, aspect, n: 8, out: 1.0) + [(x: $0.0, y: $0.1)] }
        var best: (dx: Double, dy: Double, mismatch: Double)?
        var bestScore = 1e18
        for k in [0.7, 0.8, 0.9, 1.0, 1.15, 1.35, 1.7, 2.2] {      // of the circles' width: what is in reach of clean
            for a in 0..<32 {
                let ang = 2 * Double.pi * Double(a) / 32
                let far = k * (abs(cos(ang)) * wide + abs(sin(ang)) * high)
                let dx = far * cos(ang) / sx, dy = far * sin(ang) / sy
                if !patches.allSatisfy({ inPicture(($0.x + dx, $0.y + dy)) && !inside($0.x + dx, $0.y + dy) }) { continue }
                let seen = border.filter { inPicture(($0.x + dx, $0.y + dy)) && !inside($0.x + dx, $0.y + dy) }
                    .map { differ(px, $0, ($0.x + dx, $0.y + dy)) }
                if seen.count * 4 < border.count * 3 { continue }
                let mismatch = seen.reduce(0, +) / Double(seen.count)
                let score = mismatch + 12.0 * k          // nearer matches the light better
                if score < bestScore { best = (dx, dy, mismatch); bestScore = score }
            }
        }
        return best
    }

    /// Sources that agree with each other: one shift for all when that fits the surroundings about as well as each
    /// circle does on its own, and otherwise each circle's own, with those deep in the object following a neighbor.
    private static func together(_ px: Pixels, inside: (Double, Double) -> Bool, circles: [(Double, Double, Double)],
                                 alone: [Point?], aspect: Double) -> [Point?] {
        var each: [Double] = [], judged: [Int] = []
        for (i, ((cx, cy, r), src)) in zip(circles, alone).enumerated() {
            guard let src else { continue }
            let seen = zip(ring(cx, cy, r, aspect), ring(src.x, src.y, r, aspect))
                .filter { inPicture($0.0) && !inside($0.0.x, $0.0.y) }.map { differ(px, $0.0, $0.1) }
            if !seen.isEmpty {
                each.append(seen.reduce(0, +) / Double(seen.count))
                judged.append(i)
            }
        }
        if let shift = commonShift(px, inside: inside, circles: circles, aspect: aspect),
           each.isEmpty || shift.mismatch <= 1.5 * each.reduce(0, +) / Double(each.count) + 8 {
            return circles.map { (x: $0.0 + shift.dx, y: $0.1 + shift.dy) }
        }
        var out = alone
        for (i, (cx, cy, r)) in circles.enumerated() where !judged.contains(i) {
            func away(_ k: Int) -> Double { hypot((circles[k].0 - cx) * aspect, circles[k].1 - cy) }
            guard let j = judged.min(by: { away($0) < away($1) }), let from = alone[j] else { continue }
            let at: Point = (cx + from.x - circles[j].0, cy + from.y - circles[j].1)
            if (ring(at.x, at.y, r, aspect, n: 8, out: 1.0) + [at]).allSatisfy({ inPicture($0) && !inside($0.x, $0.y) }) { out[i] = at }
        }
        return out
    }

    /// A spot for each circle, with where it copies from.
    private static func spots(_ circles: [(Double, Double, Double)], inside: (Double, Double) -> Bool,
                              edge: (Double, Double) -> Double, aspect: Double, pixels: Pixels?) -> [Spot] {
        var sources: [Point?] = circles.map { cx, cy, r in
            pixels.flatMap { pickSource($0, inside: inside, edge: edge, target: (cx, cy), r: r, aspect: aspect) }
        }
        // circles that overlap are copied, not healed: healing fits each to its rim, and a rim that lies on the object,
        // which is not gone yet, pulls the object's own color into the fill
        let many = circles.count > 1
        if many, let pixels { sources = together(pixels, inside: inside, circles: circles, alone: sources, aspect: aspect) }
        return zip(circles, sources).map { circle, found in
            let (cx, cy, r) = circle
            var src = found
            if src == nil {
                let dx = 2.6 * r / (aspect >= 1 ? aspect : 1)
                src = (min(max(cx + dx <= 1 ? cx + dx : cx - dx, 0), 1), cy)
            }
            return Spot(tx: cx, ty: cy, sx: src!.x, sy: src!.y, radius: min(r, 0.5), algo: many ? "clone" : "heal")
        }
    }

    /// The heal spots that remove the outlined object. Empty when the outline is too big to heal.
    public static func plan(nodes: [[Double]], aspect: Double, pixels: Pixels?) -> [Spot] {
        let poly = polygon(nodes)
        guard poly.count >= 3, area(poly) <= maxArea else { return [] }
        return spots(cover(poly, aspect: aspect), inside: { inside(poly, $0, $1) }, edge: { edgeDist(poly, $0, $1) },
                     aspect: aspect, pixels: pixels)
    }

    /// How far (x, y) is from the nearest of the painted lines.
    static func wayDist(_ lines: [[Point]], _ x: Double, _ y: Double) -> Double {
        var best = 1e9
        for line in lines {
            for i in 0..<max(line.count - 1, 1) {
                let (ax, ay) = line[i], (bx, by) = line[min(i + 1, line.count - 1)]
                let dx = bx - ax, dy = by - ay
                let t = (dx == 0 && dy == 0) ? 0 : max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
                best = min(best, hypot(x - ax - t * dx, y - ay - t * dy))
            }
        }
        return best
    }

    /// Points `gap` apart along the lines, their ends included, without crowding where the paint went over itself.
    static func along(_ lines: [[Point]], _ gap: Double) -> [Point] {
        var out: [Point] = []
        func put(_ x: Double, _ y: Double) {
            if out.allSatisfy({ hypot(x - $0.x, y - $0.y) >= gap * 0.6 }) { out.append((x, y)) }
        }
        for line in lines {
            put(line[0].x, line[0].y)
            var walked = 0.0
            for i in 1..<max(line.count, 1) {
                var (ax, ay) = line[i - 1]
                let (bx, by) = line[i]
                var length = hypot(bx - ax, by - ay)
                while walked + length >= gap {
                    let k = (gap - walked) / length
                    ax += (bx - ax) * k; ay += (by - ay) * k
                    length = hypot(bx - ax, by - ay)
                    walked = 0
                    put(ax, ay)
                }
                walked += length
            }
            put(line[line.count - 1].x, line[line.count - 1].y)
        }
        return out
    }

    /// The heal spots that remove what was painted over: `strokes` are lists of points and `radius` is the brush's, as a
    /// fraction of the shorter side. Empty when more was painted than can be healed.
    public static func plan(painted strokes: [[Point]], radius: Double, aspect: Double, pixels: Pixels?) -> [Spot] {
        let (sx, sy) = scale(aspect)
        let lines = strokes.filter { !$0.isEmpty }.map { $0.map { (x: $0.x * sx, y: $0.y * sy) } }      // in units of the shorter side
        if lines.isEmpty { return [] }
        let reach = radius * grow
        var circles: [(Double, Double, Double)] = []
        if reach <= maxRadius {
            // circles along the way painted; a long stroke of a fine brush gets wider ones rather than gaps
            var r = max(reach, 0.006)
            while r <= maxRadius {
                let at = along(lines, r * 1.2)
                if at.count <= maxSpots { circles = at.map { ($0.x / sx, $0.y / sy, r) }; break }
                r *= 1.25
            }
        } else {
            let r = maxRadius * 0.9, step = r * 1.35
            let xs = lines.flatMap { $0.map(\.x) }, ys = lines.flatMap { $0.map(\.y) }
            var y = ys.min()! - reach + r, row = 0
            while y <= ys.max()! + reach && circles.count <= maxSpots {
                var x = xs.min()! - reach + r + (row % 2 == 1 ? step / 2 : 0)
                while x <= xs.max()! + reach {
                    if wayDist(lines, x, y) < reach - r * 0.4 { circles.append((x / sx, y / sy, r)) }
                    x += step
                }
                y += step * 0.87
                row += 1
            }
            if circles.count > maxSpots { circles = [] }
        }
        return spots(circles, inside: { wayDist(lines, $0 * sx, $1 * sy) < reach },
                     edge: { abs(wayDist(lines, $0 * sx, $1 * sy) - reach) / max(sx, sy) }, aspect: aspect, pixels: pixels)
    }
}

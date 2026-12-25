import CoreGraphics
import Foundation

/// Dragging a local adjustment's mask on the picture. The picture is drawn fitted into its view, so a point is a
/// fraction of the image and `rect` is where the image sits in the view, in points. The same geometry as
/// clients/linux/lighthouse_gtk/local_overlay.py, calibrated against the engine's masks: a gradient with rotation r
/// is full toward (-sin r, -cos r) (y down), an ellipse's first radius runs along (cos r, sin r), its second across
/// that, and both radii are fractions of the image's shorter side.
public enum MaskGeometry {
    public static let rotateReach = 70.0    // points from a gradient's anchor to its rotate handle
    public static let hit = 12.0            // points within which a press grabs a handle

    /// Where an image of `image` size sits when fitted into `view`.
    public static func fit(view: CGSize, image: CGSize) -> CGRect {
        guard min(view.width, view.height, image.width, image.height) > 0 else { return .zero }
        let s = min(view.width / image.width, view.height / image.height)
        let w = image.width * s, h = image.height * s
        return CGRect(x: (view.width - w) / 2, y: (view.height - h) / 2, width: w, height: h)
    }

    private static func unit(_ r: CGRect) -> Double { Double(min(r.width, r.height)) }
    private static func px(_ r: CGRect, _ fx: Double, _ fy: Double) -> CGPoint {
        CGPoint(x: Double(r.minX) + fx * Double(r.width), y: Double(r.minY) + fy * Double(r.height))
    }

    public static func gradientDir(_ rotation: Double) -> (x: Double, y: Double) {
        let r = rotation * .pi / 180
        return (-sin(r), -cos(r))
    }

    public static func ellipseAxes(_ rotation: Double) -> (u: (x: Double, y: Double), v: (x: Double, y: Double)) {
        let r = rotation * .pi / 180
        return ((cos(r), sin(r)), (-sin(r), cos(r)))
    }

    /// The points a user can grab, by name.
    public static func handles(_ a: LocalAdjustment, in r: CGRect) -> [String: CGPoint] {
        if a.kind == .brush || a.kind == .path || a.kind == .raster { return [:] }
        let c = px(r, a.x, a.y)
        if a.kind == .gradient {
            let d = gradientDir(a.rotation)
            return ["anchor": c,
                    "rotate": CGPoint(x: Double(c.x) + d.x * rotateReach, y: Double(c.y) + d.y * rotateReach)]
        }
        let ax = ellipseAxes(a.rotation)
        let rx = a.radiusX * unit(r), ry = a.radiusY * unit(r)
        return ["center": c,
                "rx": CGPoint(x: Double(c.x) + ax.u.x * rx, y: Double(c.y) + ax.u.y * rx),
                "ry": CGPoint(x: Double(c.x) + ax.v.x * ry, y: Double(c.y) + ax.v.y * ry)]
    }

    public static let brushStep = 0.006     // a painted point is kept when it is this far (fraction of the shorter side) from the last
    public static let brushMax = 900        // points in one stroke before the next carries on (the engine accepts 1000)

    /// Add the point under `p` to a brush's stroke unless it is too close to the last one. True when added.
    @discardableResult
    public static func paint(_ a: inout LocalAdjustment, at p: CGPoint, in r: CGRect) -> Bool {
        guard a.kind == .brush, r.width > 0, r.height > 0 else { return false }
        // well off the photo nothing is painted: clamping such points to the edge would draw a line along it
        let outX = max(Double(r.minX - p.x), 0, Double(p.x - r.maxX)), outY = max(Double(r.minY - p.y), 0, Double(p.y - r.maxY))
        if (outX * outX + outY * outY).squareRoot() > a.brushSize * unit(r) {
            a.gap = !a.points.isEmpty
            return false
        }
        if a.gap {
            a.gap = false
            a.beginStroke(subtract: a.strokeBrush(a.strokes.count - 1).subtract)
        }
        let fx = min(max(Double(p.x - r.minX) / Double(r.width), 0), 1)
        let fy = min(max(Double(p.y - r.minY) / Double(r.height), 0), 1)
        if let last = a.points.last, !(a.breaks.contains(a.points.count)) {
            let dx = (fx - last[0]) * Double(r.width), dy = (fy - last[1]) * Double(r.height)
            if (dx * dx + dy * dy).squareRoot() < brushStep * unit(r) { return false }
        }
        if a.points.count - (a.breaks.last ?? 0) >= brushMax, let last = a.points.last {
            a.beginStroke(subtract: a.strokeBrush(a.strokes.count - 1).subtract)
            a.points.append(last)       // starting where the last one ended: no gap at the join
        }
        a.points.append([fx, fy])
        return true
    }

    /// The handle nearest to `p` within `reach` points, or nil.
    public static func hitTest(_ a: LocalAdjustment, in r: CGRect, at p: CGPoint, reach: Double = hit) -> String? {
        var best: String?
        var bestD = reach * reach
        for (name, h) in handles(a, in: r) {
            let dx = Double(h.x - p.x), dy = Double(h.y - p.y)
            if dx * dx + dy * dy <= bestD { best = name; bestD = dx * dx + dy * dy }
        }
        return best
    }

    /// `a` with `handle` moved to `p`.
    public static func drag(_ a: LocalAdjustment, handle: String, to p: CGPoint, in r: CGRect) -> LocalAdjustment {
        var out = a
        guard r.width > 0, r.height > 0 else { return out }
        let fx = min(max(Double(p.x - r.minX) / Double(r.width), 0), 1)
        let fy = min(max(Double(p.y - r.minY) / Double(r.height), 0), 1)
        let c = px(r, a.x, a.y)
        let vx = Double(p.x - c.x), vy = Double(p.y - c.y)
        let dist = (vx * vx + vy * vy).squareRoot()
        switch handle {
        case "anchor", "center":
            out.x = fx; out.y = fy
        case "rotate":
            if dist > 1 { out.rotation = atan2(-vx, -vy) * 180 / .pi }
        case "rx", "ry":
            let radius = min(max(dist / unit(r), 0.01), 1.0)
            if handle == "rx" { out.radiusX = radius } else { out.radiusY = radius }
            if dist > 1 {
                let angle = atan2(vy, vx) * 180 / .pi
                var rot = (handle == "rx" ? angle : angle - 90).truncatingRemainder(dividingBy: 180)
                if rot < 0 { rot += 180 }
                out.rotation = rot
            }
        default: break
        }
        return out
    }

    /// Points a press has to move before it draws a mask.
    public static let drawFrom = 6.0

    /// A gradient or radial still where it was put when it was added: a drag across the photo draws it.
    public static func unplaced(_ a: LocalAdjustment) -> Bool {
        guard a.kind == .gradient || a.kind == .ellipse else { return false }
        let new = LocalAdjustment(k: a.k, kind: a.kind)
        return a.x == new.x && a.y == new.y && a.rotation == new.rotation && a.radiusX == new.radiusX && a.radiusY == new.radiusY
    }

    /// `a` drawn by a drag: a gradient is full where the drag begins and fades out by its end, a radial grows from its center.
    public static func drawOut(_ a: LocalAdjustment, from p: CGPoint, to q: CGPoint, in r: CGRect) -> LocalAdjustment {
        var out = a
        let dx = Double(q.x - p.x), dy = Double(q.y - p.y), length = (dx * dx + dy * dy).squareRoot()
        guard r.width > 0, r.height > 0, length >= drawFrom else { return out }
        func part(_ v: Double, _ from: Double, _ size: Double) -> Double { min(max((v - from) / size, 0), 1) }
        let w = Double(r.width), h = Double(r.height)
        if a.kind == .gradient {
            out.x = part(Double(p.x + q.x) / 2, Double(r.minX), w); out.y = part(Double(p.y + q.y) / 2, Double(r.minY), h)
            out.rotation = atan2(dx, dy) * 180 / .pi
            out.softness = min(max(length / (w * w + h * h).squareRoot() / 2, 0.01), 1)
        } else {
            out.x = part(Double(p.x), Double(r.minX), w); out.y = part(Double(p.y), Double(r.minY), h)
            out.rotation = 90             // the first radius runs up and down
            out.radiusX = min(max(abs(dy) / unit(r), 0.01), 1); out.radiusY = min(max(abs(dx) / unit(r), 0.01), 1)
        }
        return out
    }

    /// A keyboard step moves a mask this far (a fraction of the image); a fine step a fifth of it.
    public static let nudgeStep = 0.01
    /// Degrees a keyboard step turns a mask.
    public static let turnStep = 5.0

    /// The mask moved one keyboard step: `dx`, `dy` are -1, 0 or 1. With `resize`, left and right turn the mask and up
    /// and down grow or shrink a radial one (a gradient has no size). A brush stroke does not move.
    public static func nudge(_ a: LocalAdjustment, dx: Int, dy: Int, resize: Bool = false, fine: Bool = false) -> LocalAdjustment {
        var out = a
        if a.kind == .brush || a.kind == .path || a.kind == .raster { return out }
        let k = fine ? 0.2 : 1.0
        if resize {
            let wrap = a.kind == .gradient ? 360.0 : 180.0
            var rot = (a.rotation + Double(dx) * turnStep * k).truncatingRemainder(dividingBy: wrap)
            if rot < 0 { rot += wrap }
            out.rotation = rot
            if a.kind == .ellipse, dy != 0 {
                let f = 1 - Double(dy) * 0.05 * k       // up grows
                out.radiusX = min(max(a.radiusX * f, 0.01), 1)
                out.radiusY = min(max(a.radiusY * f, 0.01), 1)
            }
            return out
        }
        out.x = min(max(a.x + Double(dx) * nudgeStep * k, 0), 1)
        out.y = min(max(a.y + Double(dy) * nudgeStep * k, 0), 1)
        return out
    }
}

import Foundation

/// A crop frame as fractions of the picture: left, top, right and bottom edges, each 0...1.
public struct CropRect: Equatable, Sendable {
    public var l: Double, t: Double, r: Double, b: Double
    public init(l: Double, t: Double, r: Double, b: Double) { self.l = l; self.t = t; self.r = r; self.b = b }
    public static let whole = CropRect(l: 0, t: 0, r: 1, b: 1)
    public var width: Double { r - l }
    public var height: Double { b - t }
    public var midX: Double { (l + r) / 2 }
    public var midY: Double { (t + b) / 2 }
}

public enum CropHandle: Sendable {
    case topLeft, top, topRight, right, bottomRight, bottom, bottomLeft, left, move
}

/// What dragging a crop frame does, the way Lightroom does it: a corner or an edge pulls the frame's own edges, the inside
/// carries the whole frame, and with an aspect ratio set the frame keeps its shape. Everything is in fractions of the picture.
/// `aspect` is the frame's width over its height *in those fractions* (so a 3:2 crop of a 3:2 photo is 1).
public enum CropMath {
    public static let minSide = 0.03

    private static func clamp(_ v: Double, _ lo: Double, _ hi: Double) -> Double { min(max(v, lo), hi) }

    /// The frame after the pointer, which went down at `from` while the frame was `start`, is at `to`.
    public static func drag(_ start: CropRect, _ handle: CropHandle, from: (x: Double, y: Double), to p: (x: Double, y: Double),
                            aspect: Double?) -> CropRect {
        if handle == .move {
            let dx = clamp(p.x - from.x, -start.l, 1 - start.r)
            let dy = clamp(p.y - from.y, -start.t, 1 - start.b)
            return CropRect(l: start.l + dx, t: start.t + dy, r: start.r + dx, b: start.b + dy)
        }
        let x = clamp(p.x, 0, 1), y = clamp(p.y, 0, 1)
        var f = start
        switch handle {
        case .left, .topLeft, .bottomLeft: f.l = min(x, start.r - minSide)
        case .right, .topRight, .bottomRight: f.r = max(x, start.l + minSide)
        default: break
        }
        switch handle {
        case .top, .topLeft, .topRight: f.t = min(y, start.b - minSide)
        case .bottom, .bottomLeft, .bottomRight: f.b = max(y, start.t + minSide)
        default: break
        }
        guard let a = aspect, a > 0 else { return f }
        return keepShape(f, start: start, handle: handle, aspect: a)
    }

    private static func keepShape(_ f: CropRect, start: CropRect, handle: CropHandle, aspect a: Double) -> CropRect {
        switch handle {
        case .topLeft, .topRight, .bottomLeft, .bottomRight:
            // the corner opposite the one held stays; the frame grows from it to the pointer, as large as the shape allows
            let ax = (handle == .topLeft || handle == .bottomLeft) ? start.r : start.l
            let ay = (handle == .topLeft || handle == .topRight) ? start.b : start.t
            let dirX: Double = (handle == .topLeft || handle == .bottomLeft) ? -1 : 1
            let dirY: Double = (handle == .topLeft || handle == .topRight) ? -1 : 1
            let px = dirX > 0 ? f.r : f.l, py = dirY > 0 ? f.b : f.t
            var w = abs(px - ax), h = abs(py - ay)
            if w / max(h, 1e-9) > a { h = w / a } else { w = h * a }
            let room = (dirX > 0 ? 1 - ax : ax, dirY > 0 ? 1 - ay : ay)
            let s = min(1, room.0 / max(w, 1e-9), room.1 / max(h, 1e-9))
            w *= s; h *= s
            if w < minSide { w = minSide; h = w / a }
            if h < minSide { h = minSide; w = h * a }
            let x2 = ax + dirX * w, y2 = ay + dirY * h
            return CropRect(l: min(ax, x2), t: min(ay, y2), r: max(ax, x2), b: max(ay, y2))
        case .left, .right:
            // the dragged edge sets the width; the height follows about the frame's middle
            var w = f.width
            var h = w / a
            let maxH = 2 * min(start.midY, 1 - start.midY)
            if h > maxH { h = maxH; w = h * a }
            let l = handle == .left ? start.r - w : start.l
            let r = handle == .left ? start.r : start.l + w
            return CropRect(l: l, t: start.midY - h / 2, r: r, b: start.midY + h / 2)
        case .top, .bottom:
            var h = f.height
            var w = h * a
            let maxW = 2 * min(start.midX, 1 - start.midX)
            if w > maxW { w = maxW; h = w / a }
            let t = handle == .top ? start.b - h : start.t
            let b = handle == .top ? start.b : start.t + h
            return CropRect(l: start.midX - w / 2, t: t, r: start.midX + w / 2, b: b)
        case .move:
            return f
        }
    }

    /// The largest frame of this shape that fits the picture, centered where the old frame was (as far as it can be).
    /// The frame after an arrow key: moved, or with `resize` grown (right, up) or shrunk about its center, shape kept.
    public static func nudge(_ c: CropRect, dx: Int, dy: Int, resize: Bool, fine: Bool) -> CropRect {
        let step = fine ? 0.002 : 0.01
        var w = c.width, h = c.height, l = c.l + Double(dx) * step, t = c.t + Double(dy) * step
        if resize {
            var k = 1 + 2 * step * Double(dx - dy)
            k = max(min(k, 1 / w, 1 / h), 0.03 / min(w, h))
            w *= k; h *= k
            l = c.midX - w / 2; t = c.midY - h / 2
        }
        l = min(max(l, 0), 1 - w); t = min(max(t, 0), 1 - h)
        return CropRect(l: l, t: t, r: l + w, b: t + h)
    }

    public static func fit(aspect a: Double, around old: CropRect) -> CropRect {
        guard a > 0 else { return old }
        var w = 1.0, h = 1.0 / a
        if h > 1 { h = 1; w = a }
        // as large as the old frame was, no larger than the picture allows
        let scale = min(1, max(old.width / w, old.height / h) )
        w *= scale; h *= scale
        let cx = clamp(old.midX, w / 2, 1 - w / 2), cy = clamp(old.midY, h / 2, 1 - h / 2)
        return CropRect(l: cx - w / 2, t: cy - h / 2, r: cx + w / 2, b: cy + h / 2)
    }

    /// Which part of the frame is under a point, within `slop` (a fraction of the picture, about a finger's width), if any.
    public static func hit(_ f: CropRect, at p: (x: Double, y: Double), slop: Double) -> CropHandle? {
        let nearL = abs(p.x - f.l) <= slop, nearR = abs(p.x - f.r) <= slop
        let nearT = abs(p.y - f.t) <= slop, nearB = abs(p.y - f.b) <= slop
        let inX = p.x >= f.l - slop && p.x <= f.r + slop, inY = p.y >= f.t - slop && p.y <= f.b + slop
        if nearL && nearT { return .topLeft }
        if nearR && nearT { return .topRight }
        if nearL && nearB { return .bottomLeft }
        if nearR && nearB { return .bottomRight }
        if nearT && inX { return .top }
        if nearB && inX { return .bottom }
        if nearL && inY { return .left }
        if nearR && inY { return .right }
        if p.x > f.l && p.x < f.r && p.y > f.t && p.y < f.b { return .move }
        return nil
    }
}

/// The guides inside the crop frame (O goes round them), and the frame turned from landscape to portrait.
public enum CropGuides {
    public static let names = ["thirds", "golden", "diagonal", "grid", "none"]

    /// The change of angle that levels a line drawn this many screen points long, to the horizontal or, when it is mostly
    /// upright, to the vertical; nil for a line too short to mean anything.
    public static func levelTurn(dx: Double, dy: Double) -> Double? {
        guard (dx * dx + dy * dy).squareRoot() >= 20 else { return nil }
        let turned = (atan2(dy, dx) * 180 / .pi + 45).truncatingRemainder(dividingBy: 90)
        return (turned < 0 ? turned + 90 : turned) - 45
    }

    /// The lines of a guide inside a box, as (x1, y1, x2, y2).
    public static func lines(_ kind: String, x: Double, y: Double, width w: Double, height h: Double) -> [(Double, Double, Double, Double)] {
        switch kind {
        case "thirds", "golden":
            let cuts = kind == "thirds" ? [1.0 / 3, 2.0 / 3] : [0.382, 0.618]
            return cuts.map { (x + w * $0, y, x + w * $0, y + h) } + cuts.map { (x, y + h * $0, x + w, y + h * $0) }
        case "diagonal":
            let d = min(w, h)
            return [(x, y, x + d, y + d), (x + w, y, x + w - d, y + d), (x, y + h, x + d, y + h - d), (x + w, y + h, x + w - d, y + h - d)]
        case "grid":
            let cell = max(w, h) / 8
            var out: [(Double, Double, Double, Double)] = []
            for i in 1..<8 where Double(i) * cell < w - 0.5 { out.append((x + Double(i) * cell, y, x + Double(i) * cell, y + h)) }
            for i in 1..<8 where Double(i) * cell < h - 0.5 { out.append((x, y + Double(i) * cell, x + w, y + Double(i) * cell)) }
            return out
        default:
            return []
        }
    }

    /// The frame turned about its middle, as large as still fits a picture of `width` x `height` pixels.
    public static func turned(_ c: CropRect, width: Double, height: Double) -> CropRect {
        var w = (c.b - c.t) * height, h = (c.r - c.l) * width
        guard w > 0, h > 0 else { return c }
        let scale = min(1, width / w, height / h)
        w = w * scale / width
        h = h * scale / height
        let cx = min(max((c.l + c.r) / 2, w / 2), 1 - w / 2), cy = min(max((c.t + c.b) / 2, h / 2), 1 - h / 2)
        return CropRect(l: cx - w / 2, t: cy - h / 2, r: cx + w / 2, b: cy + h / 2)
    }

    /// The size left of a picture turned by `degrees` and trimmed to its own shape (what the engine does).
    public static func trimmed(width: Double, height: Double, degrees: Double) -> (width: Double, height: Double) {
        let c = abs(cos(degrees * .pi / 180)), s = abs(sin(degrees * .pi / 180))
        let k = min(width / (width * c + height * s), height / (width * s + height * c))
        return (width * k, height * k)
    }

    /// The name and width over height of the shape a crop is locked to when the tool opens: a crop with a shape of its own
    /// is held to that, a new one keeps the photo's (`picture`, width over height).
    public static func shape(of c: CropRect, picture: Double) -> (name: String, ratio: Double) {
        if (c.width > 0.999 && c.height > 0.999) || c.width <= 0 || c.height <= 0 { return ("Original", picture) }
        let shown = c.width * picture / c.height
        let named: [(String, Double)] = [("Original", picture), ("1:1", 1), ("5:4", 5.0 / 4), ("4:3", 4.0 / 3), ("3:2", 3.0 / 2),
                                         ("16:9", 16.0 / 9), ("2:1", 2), ("4:5", 4.0 / 5), ("3:4", 3.0 / 4), ("2:3", 2.0 / 3),
                                         ("9:16", 9.0 / 16), ("Original", 1 / picture)]
        for (name, ratio) in named where abs(shown / ratio - 1) < 0.01 { return (name, ratio) }
        return ("Custom", shown)
    }

    /// Where the trimmed frame lies in the picture on screen, in fractions of it. While straightening, the crop tool shows
    /// the whole turned photo (`shown` is its width over height), so that what is being cut off can be seen; the frame
    /// still lives inside the trimmed part, so nothing empty is ever kept.
    public static func window(width: Double, height: Double, degrees: Double, shown: Double) -> (x: Double, y: Double, width: Double, height: Double) {
        let c = abs(cos(degrees * .pi / 180)), s = abs(sin(degrees * .pi / 180))
        let bw = width * c + height * s, bh = width * s + height * c
        if degrees == 0 || abs(shown - width / height) < abs(shown - bw / bh) { return (0, 0, 1, 1) }    // not drawn turned yet
        let t = trimmed(width: width, height: height, degrees: degrees)
        return ((1 - t.width / bw) / 2, (1 - t.height / bh) / 2, t.width / bw, t.height / bh)
    }
}

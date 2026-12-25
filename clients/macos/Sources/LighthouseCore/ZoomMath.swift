import CoreGraphics
import Foundation

/// The zoom steps: 1.25x a notch, never past `limit` (1600%), and nil when zooming out reaches the fit size.
public enum ZoomMath {
    public static func next(from level: Double, steps: Double, fit: Double, limit: Double) -> Double? {
        let target = min(level * pow(1.25, steps), limit)
        if steps < 0, target <= min(fit, 1) * 1.001 || target <= fit * 1.001 { return nil }
        return max(target, 0.01)
    }

    /// [x, y, width, height] of the photo that shows in a view of `view` size when the photo lies at `rect` in it, as
    /// fractions of the photo and with a margin around it, so that a small pan shows no soft edge. Nil when none does.
    public static func partInView(_ rect: CGRect, view: CGSize, margin: Double = 0.08) -> [Double]? {
        let w = Double(rect.width), h = Double(rect.height)
        guard w > 0, h > 0, view.width > 0, view.height > 0 else { return nil }
        var x0 = max(0, -Double(rect.minX) / w), x1 = min(1, (Double(view.width) - Double(rect.minX)) / w)
        var y0 = max(0, -Double(rect.minY) / h), y1 = min(1, (Double(view.height) - Double(rect.minY)) / h)
        guard x1 > x0, y1 > y0 else { return nil }
        let mx = (x1 - x0) * margin, my = (y1 - y0) * margin
        x0 = max(0, x0 - mx); x1 = min(1, x1 + mx); y0 = max(0, y0 - my); y1 = min(1, y1 + my)
        return [x0, y0, x1 - x0, y1 - y0]
    }

    /// Whether the pixels drawn at `place` (x, y, width, height, whole width, whole height) hold all of `part`.
    public static func covers(_ place: [Int], _ part: [Double]) -> Bool {
        guard place.count == 6, part.count == 4 else { return false }
        let p = place.map(Double.init), slack = 2.0
        return p[0] <= part[0] * p[4] + slack && p[1] <= part[1] * p[5] + slack
            && p[0] + p[2] >= (part[0] + part[2]) * p[4] - slack && p[1] + p[3] >= (part[1] + part[3]) * p[5] - slack
    }
}

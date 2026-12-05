import Foundation

/// The zoom steps: 1.25x a notch, never past `limit` (1600%), and nil when zooming out reaches the fit size.
public enum ZoomMath {
    public static func next(from level: Double, steps: Double, fit: Double, limit: Double) -> Double? {
        let target = min(level * pow(1.25, steps), limit)
        if steps < 0, target <= min(fit, 1) * 1.001 || target <= fit * 1.001 { return nil }
        return max(target, 0.01)
    }
}

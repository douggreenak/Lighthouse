/// Which of the color mixer's eight colors a spot on the photo belongs to.
public enum MixerColor {
    private static let hues: [(String, Double)] = [("Red", 0), ("Orange", 30), ("Yellow", 55), ("Green", 115), ("Aqua", 180),
                                                   ("Blue", 222), ("Purple", 270), ("Magenta", 315)]

    /// The mixer's name for a color (0 to 1 each), or nil for a gray.
    public static func of(_ r: Double, _ g: Double, _ b: Double) -> String? {
        let top = max(r, g, b), span = top - min(r, g, b)
        guard top > 0, span / top >= 0.08 else { return nil }
        let sector = top == r ? (g - b) / span : top == g ? 2 + (b - r) / span : 4 + (r - g) / span
        let hue = (sector * 60 + 360).truncatingRemainder(dividingBy: 360)
        func away(_ h: Double) -> Double { min(abs(h - hue), 360 - abs(h - hue)) }
        return hues.min { away($0.1) < away($1.1) }?.0
    }
}

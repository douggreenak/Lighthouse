import Foundation

/// One develop slider and the engine module parameter it drives.
///
/// `value` (what the slider shows and holds) is in UI units; the engine field is
/// `value * factor`. `neutral` is the UI value that means "no edit": a module
/// whose sliders all sit at neutral is left out of the stack, or switched off if
/// it was on before, so putting a slider back really removes its effect.
public struct DevParam: Identifiable, Sendable {
    public let label: String
    public let op: String
    public let field: String
    public let lo: Double
    public let hi: Double
    public let step: Double
    public let neutral: Double
    public let factor: Double
    public let unit: String
    public let decimals: Int
    public let signed: Bool
    public let offset: Double          // engine value = value * factor + offset
    public let minimum: Double         // the least the module takes; it refuses the whole save for less

    public var id: String { key }
    public var key: String { "\(op).\(field)" }

    public init(_ label: String, _ op: String, _ field: String, _ lo: Double, _ hi: Double,
                step: Double = 1, neutral: Double = 0, factor: Double = 1,
                unit: String = "", decimals: Int = 0, signed: Bool = true, offset: Double = 0, minimum: Double = -.infinity) {
        self.label = label; self.op = op; self.field = field; self.lo = lo; self.hi = hi
        self.step = step; self.neutral = neutral; self.factor = factor
        self.unit = unit; self.decimals = decimals; self.signed = signed; self.offset = offset; self.minimum = minimum
    }

    public func engine(_ value: Double) -> Double { Swift.max(minimum, value * factor + offset) }

    public func show(_ value: Double) -> String {
        // round first so a small negative value reads "+0", not "-0"
        let scale = pow(10.0, Double(decimals))
        let v = (value * scale).rounded() / scale + 0.0
        return String(format: signed ? "%+.\(decimals)f" : "%.\(decimals)f", v) + unit
    }

    public func isNeutral(_ value: Double) -> Bool { abs(value - neutral) <= (hi - lo) * 1e-6 }
}

public struct DevSection: Identifiable, Sendable {
    public let id: String
    public let title: String
    public let symbol: String          // SF Symbol
    public let groups: [DevGroup]
    public var params: [DevParam] { groups.flatMap(\.params) }
}

/// A labelled run of sliders inside a section (e.g. Shadows / Midtones / Highlights).
public struct DevGroup: Identifiable, Sendable {
    public let title: String?
    public let params: [DevParam]
    public var id: String { (title ?? "") + (params.first?.key ?? "") }
    public init(_ title: String? = nil, _ params: [DevParam]) { self.title = title; self.params = params }
}

public enum Develop {
    private typealias P = DevParam

    /// The masking panel has one row for saturation and vibrance: moving saturation carries vibrance along by this share of
    /// the movement, and putting it back to the middle puts vibrance back too. Vibrance's value is its own, so an edit or an
    /// import that sets the two differently keeps both until the slider is moved.
    public static let localCombined: [String: (partner: String, share: Double)] = [
        "colorbalancergb.saturation_global": ("colorbalancergb.vibrance", 0.5),
    ]

    /// The partner of slider `key` and its new value when the slider goes from `old` to `new`, or nil.
    public static func follow(_ key: String, from old: Double, to new: Double, in values: [String: Double],
                              table: [String: (partner: String, share: Double)] = localCombined) -> (key: String, value: Double)? {
        guard let pair = table[key], let mine = param(key), let other = param(pair.partner) else { return nil }
        if mine.isNeutral(new) { return (pair.partner, other.neutral) }
        return (pair.partner, min(max((values[pair.partner] ?? other.neutral) + (new - old) * pair.share, other.lo), other.hi))
    }

    /// What a slider does, in a sentence: the tool-tip, and what a screen reader says.
    public static func hint(_ p: DevParam) -> String {
        let name = hints["\(p.op).\(p.field)"] ?? ""
        let about = name.isEmpty ? p.label : name
        return "\(about). Double-click the name to reset it to \(p.show(p.neutral))."
    }

    private static let hints: [String: String] = [
        "sharpen.threshold": "Keeps sharpening off flat areas: higher values sharpen only the stronger edges",
        "nlmeans.radius": "The size of the detail noise reduction compares: larger smooths coarser noise",
        "cacorrectrgb.strength": "Removes the colored fringes a lens leaves along high-contrast edges",
        "cacorrectrgb.radius": "How wide a fringe to look for",
        "primaries.red_hue": "Turns what the camera records as red towards its neighbors, throughout the picture",
        "primaries.red_purity": "How strong the camera's red primary is: changes every color that contains red",
        "primaries.green_hue": "Turns what the camera records as green towards its neighbors, throughout the picture",
        "primaries.green_purity": "How strong the camera's green primary is: changes every color that contains green",
        "primaries.blue_hue": "Turns what the camera records as blue towards its neighbors, throughout the picture",
        "primaries.blue_purity": "How strong the camera's blue primary is: changes every color that contains blue",
        "channelmixerrgb.rel_tint": "Takes out a green or magenta cast: positive turns the picture towards magenta, negative towards green",
        "channelmixerrgb.rel_temperature": "Warms or cools the whole picture: lower is cooler (bluer), higher is warmer (more orange). 6500 K is the picture as it was shot",
        "exposure.exposure": "The overall brightness, in stops: +1 makes everything twice as bright",
        "colorbalancergb.contrast": "Pushes darks darker and lights lighter around middle gray; negative flattens the picture",
        "shadhi.highlights": "The bright parts: negative recovers detail, positive brightens",
        "shadhi.shadows": "The dark parts: positive opens them up, negative deepens them",
        "toneequal.whites": "The very brightest tones: positive lifts them toward white, negative pulls them down",
        "exposure.black": "The darkest tones: positive lifts them and fades the black, negative deepens the black point",
        "contrastntexture.gain_fine": "Fine detail and surface texture: positive sharpens it, negative smooths it",
        "blurs.radius": "Blurs the masked area like an out-of-focus lens: for a background behind a subject",
        "contrastntexture.gain_coarse": "Mid-size local contrast, the punch of an edge or a cloud: negative softens it",
        "hazeremoval.strength": "Positive cuts through haze and fog, negative adds a soft haze",
        "colorbalancergb.vibrance": "Saturation that favors dull colors and leaves strong ones alone, so skin stays natural",
        "colorbalancergb.saturation_global": "How colorful everything is: -100 is black and white, +100 is double",
    ]

    public static let sections: [DevSection] = [
        DevSection(id: "basic", title: "Basic", symbol: "slider.horizontal.3", groups: [
            DevGroup("White balance", [
                P("Temp", "channelmixerrgb", "rel_temperature", 2000, 11000, step: 50, neutral: 6500,
                  unit: " K", signed: false),
                P("Tint", "channelmixerrgb", "rel_tint", -150, 150),
            ]),
            DevGroup("Tone", [
                P("Exposure", "exposure", "exposure", -5, 5, step: 0.05, unit: " EV", decimals: 2),
                P("Contrast", "colorbalancergb", "contrast", -100, 100, factor: 0.01),
                P("Highlights", "shadhi", "highlights", -100, 100),
                P("Whites", "toneequal", "whites", -100, 100, factor: 0.02),
                P("Shadows", "shadhi", "shadows", -100, 100),
                P("Blacks", "exposure", "black", -100, 100, factor: -0.001),
            ]),
            DevGroup("Presence", [
                P("Texture", "contrastntexture", "gain_fine", -100, 100, factor: 0.01),
                P("Clarity", "contrastntexture", "gain_coarse", -100, 100, factor: 0.01),
                P("Dehaze", "hazeremoval", "strength", -100, 100, factor: 0.01),
                P("Vibrance", "colorbalancergb", "vibrance", -100, 100, factor: 0.01),
                P("Saturation", "colorbalancergb", "saturation_global", -100, 100, factor: 0.01),
            ]),
        ]),
        DevSection(id: "tone", title: "Tone Equalizer", symbol: "waveform", groups: [
            DevGroup(nil, [
                P("Deep blacks", "toneequal", "ultra_deep_blacks", -100, 100, factor: 0.02),
                P("Blacks", "toneequal", "deep_blacks", -100, 100, factor: 0.02),
                P("Dark", "toneequal", "blacks", -100, 100, factor: 0.02),
                P("Shadows", "toneequal", "shadows", -100, 100, factor: 0.02),
                P("Midtones", "toneequal", "midtones", -100, 100, factor: 0.02),
                P("Highlights", "toneequal", "highlights", -100, 100, factor: 0.02),
                P("Speculars", "toneequal", "speculars", -100, 100, factor: 0.02),
            ]),
        ]),
        DevSection(id: "hsl", title: "HSL", symbol: "paintpalette", groups: [
            DevGroup("Hue", [
                P("Red", "colorequal", "hue_red", -100, 100, factor: 0.5),
                P("Orange", "colorequal", "hue_orange", -100, 100, factor: 0.5),
                P("Yellow", "colorequal", "hue_yellow", -100, 100, factor: 0.5),
                P("Green", "colorequal", "hue_green", -100, 100, factor: 0.5),
                P("Aqua", "colorequal", "hue_cyan", -100, 100, factor: 0.5),
                P("Blue", "colorequal", "hue_blue", -100, 100, factor: 0.5),
                P("Purple", "colorequal", "hue_lavender", -100, 100, factor: 0.5),
                P("Magenta", "colorequal", "hue_magenta", -100, 100, factor: 0.5),
            ]),
            DevGroup("Saturation", [
                P("Red", "colorequal", "sat_red", -100, 100, factor: 0.01, offset: 1),
                P("Orange", "colorequal", "sat_orange", -100, 100, factor: 0.01, offset: 1),
                P("Yellow", "colorequal", "sat_yellow", -100, 100, factor: 0.01, offset: 1),
                P("Green", "colorequal", "sat_green", -100, 100, factor: 0.01, offset: 1),
                P("Aqua", "colorequal", "sat_cyan", -100, 100, factor: 0.01, offset: 1),
                P("Blue", "colorequal", "sat_blue", -100, 100, factor: 0.01, offset: 1),
                P("Purple", "colorequal", "sat_lavender", -100, 100, factor: 0.01, offset: 1),
                P("Magenta", "colorequal", "sat_magenta", -100, 100, factor: 0.01, offset: 1),
            ]),
            DevGroup("Luminance", [
                P("Red", "colorequal", "bright_red", -100, 100, factor: 0.01, offset: 1),
                P("Orange", "colorequal", "bright_orange", -100, 100, factor: 0.01, offset: 1),
                P("Yellow", "colorequal", "bright_yellow", -100, 100, factor: 0.01, offset: 1),
                P("Green", "colorequal", "bright_green", -100, 100, factor: 0.01, offset: 1),
                P("Aqua", "colorequal", "bright_cyan", -100, 100, factor: 0.01, offset: 1),
                P("Blue", "colorequal", "bright_blue", -100, 100, factor: 0.01, offset: 1),
                P("Purple", "colorequal", "bright_lavender", -100, 100, factor: 0.01, offset: 1),
                P("Magenta", "colorequal", "bright_magenta", -100, 100, factor: 0.01, offset: 1),
            ]),
        ]),
        DevSection(id: "grading", title: "Color Grading", symbol: "circle.lefthalf.filled.righthalf.striped.horizontal", groups: [
            DevGroup("Global", [
                P("Hue", "colorbalancergb", "global_H", 0, 360, unit: "°", signed: false),
                P("Amount", "colorbalancergb", "global_C", 0, 100, factor: 0.01, signed: false),
            ]),
            DevGroup("Shadows", [
                P("Hue", "colorbalancergb", "shadows_H", 0, 360, unit: "°", signed: false),
                P("Amount", "colorbalancergb", "shadows_C", 0, 100, factor: 0.01, signed: false),
                P("Luminance", "colorbalancergb", "shadows_Y", -100, 100, factor: 0.01),
            ]),
            DevGroup("Midtones", [
                P("Hue", "colorbalancergb", "midtones_H", 0, 360, unit: "°", signed: false),
                P("Amount", "colorbalancergb", "midtones_C", 0, 100, factor: 0.01, signed: false),
            ]),
            DevGroup("Highlights", [
                P("Hue", "colorbalancergb", "highlights_H", 0, 360, unit: "°", signed: false),
                P("Amount", "colorbalancergb", "highlights_C", 0, 100, factor: 0.01, signed: false),
            ]),
            DevGroup("Overall", [
                P("Hue shift", "colorbalancergb", "hue_angle", -180, 180, unit: "°"),
                P("Chroma", "colorbalancergb", "chroma_global", -100, 100, factor: 0.01),
                P("Brilliance", "colorbalancergb", "brilliance_global", -100, 100, factor: 0.01),
            ]),
        ]),
        DevSection(id: "detail", title: "Detail", symbol: "scope", groups: [
            DevGroup("Sharpening", [
                P("Amount", "sharpen", "amount", 0, 150, factor: 0.01, signed: false),
                P("Radius", "sharpen", "radius", 0.5, 10, step: 0.1, neutral: 2, decimals: 1, signed: false),
                P("Masking", "sharpen", "threshold", 0, 20, step: 0.1, neutral: 0.5, decimals: 1, signed: false),
            ]),
            DevGroup("Noise reduction", [
                P("Luminance", "nlmeans", "luma", 0, 100, factor: 0.01, signed: false),
                P("Color", "nlmeans", "chroma", 0, 100, factor: 0.01, signed: false),
                P("Detail size", "nlmeans", "radius", 1, 8, step: 0.5, neutral: 2, decimals: 1, signed: false),
            ]),
            DevGroup("Defringe", [
                P("Amount", "cacorrectrgb", "strength", 0, 100, factor: 0.04, signed: false),
                P("Radius", "cacorrectrgb", "radius", 1, 50, neutral: 5, signed: false),
            ]),
        ]),
        DevSection(id: "effects", title: "Effects", symbol: "sparkles", groups: [
            DevGroup("Vignette", [
                P("Amount", "vignette", "brightness", -100, 100, factor: 0.01),
                P("Midpoint", "vignette", "scale", 0, 100, neutral: 80, signed: false),
                P("Feather", "vignette", "falloff_scale", 0, 100, neutral: 50, signed: false),
            ]),
            DevGroup("Grain", [
                P("Amount", "grain", "strength", 0, 100, signed: false),
                P("Size", "grain", "scale", 1, 30, step: 0.5, neutral: 7.5, decimals: 1, signed: false),
            ]),
            DevGroup("Glow", [
                P("Amount", "soften", "amount", 0, 100, signed: false),
            ]),
            DevGroup("Graduated filter", [
                P("Density", "graduatednd", "density", -8, 8, step: 0.1, unit: " EV", decimals: 1),
                P("Rotation", "graduatednd", "rotation", -180, 180, unit: "°"),
                P("Position", "graduatednd", "offset", 0, 100, neutral: 50, signed: false),
                P("Feather", "graduatednd", "hardness", 0, 100, signed: false),
            ]),
            DevGroup("Split toning", [
                P("Shadow hue", "splittoning", "shadow_hue", 0, 100, factor: 0.01, signed: false),
                P("Shadow saturation", "splittoning", "shadow_saturation", 0, 100, factor: 0.01, signed: false),
                P("Highlight hue", "splittoning", "highlight_hue", 0, 100, neutral: 20, factor: 0.01, signed: false),
                P("Highlight saturation", "splittoning", "highlight_saturation", 0, 100, factor: 0.01, signed: false),
                P("Balance", "splittoning", "balance", 0, 100, neutral: 50, factor: 0.01, signed: false),
            ]),
            DevGroup("Calibration", [
                P("Red hue", "primaries", "red_hue", -100, 100, factor: 0.0052359878),
                P("Red saturation", "primaries", "red_purity", -100, 100, factor: 0.01, offset: 1, minimum: 0.01),
                P("Green hue", "primaries", "green_hue", -100, 100, factor: 0.0052359878),
                P("Green saturation", "primaries", "green_purity", -100, 100, factor: 0.01, offset: 1, minimum: 0.01),
                P("Blue hue", "primaries", "blue_hue", -100, 100, factor: 0.0052359878),
                P("Blue saturation", "primaries", "blue_purity", -100, 100, factor: 0.01, offset: 1, minimum: 0.01),
            ]),
        ]),
        DevSection(id: "geometry", title: "Geometry", symbol: "crop.rotate", groups: [
            DevGroup("Crop", [
                P("Left", "crop", "cx", 0, 100, factor: 0.01, signed: false),
                P("Top", "crop", "cy", 0, 100, factor: 0.01, signed: false),
                P("Right", "crop", "cw", 0, 100, neutral: 100, factor: 0.01, signed: false),
                P("Bottom", "crop", "ch", 0, 100, neutral: 100, factor: 0.01, signed: false),
            ]),
            DevGroup("Straighten", [
                P("Angle", "ashift", "rotation", -45, 45, step: 0.05, unit: "°", decimals: 2),
                P("Vertical", "ashift", "lensshift_v", -100, 100, factor: 0.01),
                P("Horizontal", "ashift", "lensshift_h", -100, 100, factor: 0.01),
            ]),
        ]),
    ]

    /// Fields the engine needs besides the sliders, and that mark a module as ours
    /// when reading history back (an auto-applied color calibration is not).
    public static let fixed: [String: [String: String]] = [
        "channelmixerrgb": ["illuminant": "DT_ILLUMINANT_D"],
    ]

    /// Lightroom's Temperature is a white balance in absolute Kelvin, not a shift from the picture as shot like the Temp
    /// slider: an import carries it under this key (no slider has it) and `stack(for:)` sets the daylight temperature as given.
    public static let absTemperature = "channelmixerrgb.temperature"

    /// Fields written with the sliders but not checked when reading history back (an older edit has the module's own value there).
    public static let extra: [String: [String: Double]] = [
        "vignette": ["saturation": 0],
        "toneequal": ["smoothing": 0.6],
    ]

    /// Sliders only masks offer: blurring the whole photo is of no use.
    public static let localOnly: [DevParam] = [P("Blur", "blurs", "radius", 0, 100, factor: 0.64, signed: false, minimum: 4)]

    public static let allParams: [DevParam] = sections.flatMap(\.params) + localOnly
    private static let byKey: [String: DevParam] = Dictionary(uniqueKeysWithValues: allParams.map { ($0.key, $0) })
    private static let ops: [String] = {
        var seen = Set<String>(); return sections.flatMap(\.params).compactMap { seen.insert($0.op).inserted ? $0.op : nil }
    }()

    public static func param(_ key: String) -> DevParam? { byKey[key] }

    public static func neutralValues() -> [String: Double] {
        Dictionary(uniqueKeysWithValues: allParams.map { ($0.key, $0.neutral) })
    }

    /// Slider values from the engine's get_history output. The last entry of a
    /// module wins; a module that is absent, disabled or not ours reads as neutral.
    public static func values(fromHistory history: [[String: Any]]) -> [String: Double] {
        var values = neutralValues()
        var state: [String: [String: Any]] = [:]
        for item in history where (item["multi_priority"] as? Int ?? 0) == 0 {
            if let op = item["operation"] as? String { state[op] = item }
        }
        for p in allParams {
            guard let item = state[p.op], item["enabled"] as? Bool == true,
                  let fields = item["fields"] as? [String: Any] else { continue }
            if let want = fixed[p.op], want.contains(where: { fields[$0.key] as? String != $0.value }) { continue }
            guard let v = (fields[p.field] as? NSNumber)?.doubleValue else { continue }
            values[p.key] = (v - p.offset) / p.factor
        }
        return values
    }

    /// The stack that makes the image match `values`. A module with every slider
    /// at neutral is left out, or switched off if it was on before (`activeOps`).
    public static func stack(for values: [String: Double], activeOps: Set<String> = []) -> [[String: Any]] {
        var stack: [[String: Any]] = []
        for op in ops {
            let mine = allParams.filter { $0.op == op }
            let edited = mine.contains { !$0.isNeutral(values[$0.key] ?? $0.neutral) }
            if edited {
                var params: [String: Any] = [:]
                for (k, v) in fixed[op] ?? [:] { params[k] = v }
                for (k, v) in extra[op] ?? [:] { params[k] = v }
                for p in mine { params[p.field] = p.engine(values[p.key] ?? p.neutral) }
                stack.append(["operation": op, "params": params])
            } else if activeOps.contains(op) {
                stack.append(["operation": op, "enabled": false])
            }
        }
        if let t = values[absTemperature], (values["channelmixerrgb.rel_temperature"] ?? 6500) == 6500 {
            stack.removeAll { $0["operation"] as? String == "channelmixerrgb" }
            var params: [String: Any] = [:]
            for (k, v) in fixed["channelmixerrgb"] ?? [:] { params[k] = v }
            params["temperature"] = t
            if let tint = values["channelmixerrgb.rel_tint"], tint != 0 { params["rel_tint"] = tint }
            stack.append(["operation": "channelmixerrgb", "params": params])
        }
        return stack
    }

    public static func isEdited(_ section: DevSection, _ values: [String: Double]) -> Bool {
        // reads other than its neutral: a raw file starts with a hair of black offset of its own
        section.params.contains { abs((values[$0.key] ?? $0.neutral) - $0.neutral) >= 0.5 * pow(10, -Double($0.decimals)) }
    }

    /// Modules a stack leaves switched on / off.
    public static func opsOn(_ stack: [[String: Any]]) -> Set<String> {
        Set(stack.compactMap { ($0["enabled"] as? Bool ?? true) ? $0["operation"] as? String : nil })
    }
    public static func opsOff(_ stack: [[String: Any]]) -> Set<String> {
        Set(stack.compactMap { ($0["enabled"] as? Bool ?? true) ? nil : $0["operation"] as? String })
    }
}

import Foundation

/// One Basic-panel slider and the engine module parameter it drives.
/// Mirrors clients/linux/lighthouse_gtk/basic.py; keep the two in step.
public struct BasicSlider: Identifiable, Sendable {
    public let label: String
    public let op: String
    public let field: String
    public let lo: Double
    public let hi: Double
    public let step: Double
    public let scale: Double      // shown value = parameter * scale
    public let unit: String

    public var id: String { key }
    public var key: String { "\(op).\(field)" }

    public func show(_ value: Double) -> String {
        let shown = value * scale
        let text = (scale == 1.0 && step < 0.1) ? String(format: "%+.2f", shown)
                                                : String(format: "%+.0f", shown)
        return text + unit
    }
}

public enum Basic {
    public static let sliders: [BasicSlider] = [
        .init(label: "Exposure", op: "exposure", field: "exposure", lo: -5, hi: 5, step: 0.05, scale: 1, unit: " EV"),
        .init(label: "Contrast", op: "colorbalancergb", field: "contrast", lo: -1, hi: 1, step: 0.01, scale: 100, unit: ""),
        .init(label: "Highlights", op: "shadhi", field: "highlights", lo: -100, hi: 100, step: 1, scale: 1, unit: ""),
        .init(label: "Shadows", op: "shadhi", field: "shadows", lo: -100, hi: 100, step: 1, scale: 1, unit: ""),
        .init(label: "Texture", op: "contrastntexture", field: "gain_fine", lo: -1, hi: 1, step: 0.01, scale: 100, unit: ""),
        .init(label: "Clarity", op: "contrastntexture", field: "gain_coarse", lo: -1, hi: 1, step: 0.01, scale: 100, unit: ""),
        .init(label: "Dehaze", op: "hazeremoval", field: "strength", lo: -1, hi: 1, step: 0.01, scale: 100, unit: ""),
        .init(label: "Vibrance", op: "colorbalancergb", field: "vibrance", lo: -1, hi: 1, step: 0.01, scale: 100, unit: ""),
        .init(label: "Saturation", op: "colorbalancergb", field: "saturation_global", lo: -1, hi: 1, step: 0.01, scale: 100, unit: ""),
    ]

    public static func zeroValues() -> [String: Double] {
        Dictionary(uniqueKeysWithValues: sliders.map { ($0.key, 0.0) })
    }

    /// Slider values from the engine's get_history output. The last enabled
    /// entry of a module wins; a module that is absent or disabled reads as zero.
    public static func values(fromHistory history: [[String: Any]]) -> [String: Double] {
        var values = zeroValues()
        var state: [String: [String: Any]] = [:]
        for item in history where (item["multi_priority"] as? Int ?? 0) == 0 {
            if let op = item["operation"] as? String { state[op] = item }
        }
        for s in sliders {
            guard let item = state[s.op], item["enabled"] as? Bool == true,
                  let fields = item["fields"] as? [String: Any],
                  let v = (fields[s.field] as? NSNumber)?.doubleValue else { continue }
            values[s.key] = v
        }
        return values
    }

    /// The stack that makes the image match `values`. A module with every slider
    /// at zero is left out, or switched off if it was on before (`activeOps`).
    public static func stack(for values: [String: Double], activeOps: Set<String> = []) -> [[String: Any]] {
        var stack: [[String: Any]] = []
        var seen = Set<String>()
        for s in sliders where seen.insert(s.op).inserted {
            var params: [String: Any] = [:]
            var any = false
            for t in sliders where t.op == s.op {
                let v = values[t.key] ?? 0
                params[t.field] = v
                if abs(v) > 1e-9 { any = true }
            }
            if any { stack.append(["operation": s.op, "params": params]) }
            else if activeOps.contains(s.op) { stack.append(["operation": s.op, "enabled": false]) }
        }
        return stack
    }

    /// Modules a stack leaves switched on / off.
    public static func opsOn(_ stack: [[String: Any]]) -> Set<String> {
        Set(stack.compactMap { ($0["enabled"] as? Bool ?? true) ? $0["operation"] as? String : nil })
    }
    public static func opsOff(_ stack: [[String: Any]]) -> Set<String> {
        Set(stack.compactMap { ($0["enabled"] as? Bool ?? true) ? nil : $0["operation"] as? String })
    }
}

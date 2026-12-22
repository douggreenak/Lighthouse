import Foundation

/// The settings of an HDR merge or a panorama, as the engine's merge_images takes them (the same table as the Linux window).
public struct MergeField: Equatable, Sendable, Identifiable {
    public var id: String { key }
    public var key: String
    public var label: String
    public var help: String
    public var low: Double
    public var high: Double
    public var step: Double
    public var initial: Double
    public var isSwitch: Bool
}

public enum MergeSettings {
    public static func fields(_ mode: String) -> [MergeField] {
        if mode == "hdr" {
            return [
                MergeField(key: "align", label: "Line the photos up", help: "Corrects the small shifts of shots taken without a tripod", low: 0, high: 1, step: 1, initial: 1, isSwitch: true),
                MergeField(key: "contrast", label: "Detail", help: "How much sharp, detailed areas count when choosing between the exposures", low: 0, high: 2, step: 0.1, initial: 1, isSwitch: false),
                MergeField(key: "saturation", label: "Color", help: "How much rich colors count", low: 0, high: 2, step: 0.1, initial: 1, isSwitch: false),
                MergeField(key: "exposure", label: "Well exposed", help: "How much areas that are neither too dark nor too bright count", low: 0, high: 2, step: 0.1, initial: 0, isSwitch: false),
                quality,
            ]
        }
        return [
            MergeField(key: "confidence", label: "Join eagerness", help: "Lower joins photos even when they have little in common; higher is stricter", low: 0.1, high: 1, step: 0.05, initial: 0.6, isSwitch: false),
            MergeField(key: "crop", label: "Crop the ragged edge", help: "Cuts away the empty corners the stitching leaves", low: 0, high: 1, step: 1, initial: 1, isSwitch: true),
            MergeField(key: "scans", label: "Flat subject", help: "For a map, a document or a wall photographed in pieces, rather than a view seen by turning around", low: 0, high: 1, step: 1, initial: 0, isSwitch: true),
            quality,
        ]
    }

    static let quality = MergeField(key: "quality", label: "JPEG quality", help: "Higher is a bigger file", low: 50, high: 100, step: 1, initial: 95, isSwitch: false)

    public static func defaults(_ mode: String) -> [String: Double] {
        Dictionary(uniqueKeysWithValues: fields(mode).map { ($0.key, $0.initial) })
    }

    /// The settings to send: the defaults with `stored` over them, kept inside each field's range.
    public static func merged(_ mode: String, _ stored: [String: Double]) -> [String: Double] {
        var out = defaults(mode)
        for f in fields(mode) {
            if let v = stored[f.key] { out[f.key] = min(f.high, max(f.low, v)) }
        }
        return out
    }
}

/// The engine's get_merge: how a merged photo was made.
public struct MergeRecord: Equatable, Sendable {
    public var mode: String
    public var settings: [String: Double]
    public var hideSources: Bool
    public var sources: Int
    public var present: Int

    public var canRedo: Bool { sources > 0 && present == sources }

    public static func parse(_ text: String) -> MergeRecord? {
        guard let o = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [String: Any], let mode = o["mode"] as? String else { return nil }
        var settings: [String: Double] = [:]
        for (k, v) in (o["settings"] as? [String: Any]) ?? [:] {
            if let n = v as? NSNumber { settings[k] = n.doubleValue }
        }
        let src = (o["sources"] as? [[String: Any]]) ?? []
        return MergeRecord(mode: mode, settings: settings, hideSources: o["hide_sources"] as? Bool ?? false, sources: src.count,
                           present: src.filter { $0["present"] as? Bool ?? false }.count)
    }
}

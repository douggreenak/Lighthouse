import Foundation

/// Camera and exposure data from the engine's get_metadata.
public struct PhotoInfo: Equatable, Sendable {
    public var camera = ""
    public var lens = ""
    public var iso: Double?
    public var shutter: Double?       // seconds
    public var aperture: Double?
    public var focalLength: Double?
    public var exposureBias: Double?
    public var width = 0
    public var height = 0

    public init() {}

    public static func parse(_ json: [String: Any]) -> PhotoInfo {
        var i = PhotoInfo()
        func num(_ v: Any?) -> Double? {
            guard let d = (v as? NSNumber)?.doubleValue, d > 0, d < 1e30 else { return nil }
            return d
        }
        if let cam = json["camera"] as? [String: Any] {
            let maker = cam["maker"] as? String ?? "", model = cam["model"] as? String ?? ""
            i.camera = model.hasPrefix(maker) ? model : [maker, model].filter { !$0.isEmpty }.joined(separator: " ")
            i.lens = cam["lens"] as? String ?? ""
        }
        if let e = json["exif"] as? [String: Any] {
            i.iso = num(e["iso"]); i.shutter = num(e["exposure"]); i.aperture = num(e["aperture"])
            i.focalLength = num(e["focal_length"])
            if let b = (e["exposure_bias"] as? NSNumber)?.doubleValue, abs(b) < 1e6 { i.exposureBias = b }
        }
        if let d = json["dimensions"] as? [String: Any] {
            i.width = d["width"] as? Int ?? 0; i.height = d["height"] as? Int ?? 0
        }
        return i
    }

    /// "1/250 s", "0.5 s", "2 s"
    public var shutterText: String? {
        guard let s = shutter else { return nil }
        return s >= 1 ? String(format: "%g s", s) : "1/\(Int((1 / s).rounded())) s"
    }
    public var summary: String {
        [aperture.map { String(format: "f/%g", $0) }, shutterText, iso.map { "ISO \(Int($0))" },
         focalLength.map { String(format: "%g mm", $0) }].compactMap { $0 }.joined(separator: "  ")
    }
}

import Foundation

public enum ExportFormat: String, CaseIterable, Identifiable, Sendable, Codable {
    case jpeg, png, tiff, webp, jxl, avif
    public var id: String { rawValue }
    public var title: String { rawValue == "jpeg" ? "JPEG" : rawValue == "webp" ? "WebP" : rawValue == "jxl" ? "JPEG XL" : rawValue.uppercased() }
    public var isLossy: Bool { self == .jpeg || self == .webp || self == .jxl || self == .avif }
    public var canBeHDR: Bool { self == .jxl || self == .avif }
}

public struct ExportOptions: Sendable, Codable {
    public var format: ExportFormat = .jpeg
    public var quality = 92
    public var longEdge = 0      // 0 keeps the original size
    public var stripMetadata = false   // leave out location, camera, dates and keywords
    public var removeLocation = false  // leave out only where it was taken
    // "More options": empty or zero leaves each off
    public var nameTemplate = ""
    public var colorSpace = ""
    public var sharpenFor = ""
    public var watermark = ""
    public var watermarkPosition = 8   // 0-8, row by row from the top left
    public var maxKB = 0
    public var hdr: Bool?      // optional, so that settings saved before there was one still load

    public static let colorSpaces: [(title: String, value: String)] =
        [("sRGB", ""), ("Adobe RGB", "adobe_rgb"), ("Display P3", "p3"), ("ProPhoto RGB", "prophoto")]
    public static let sharpening: [(title: String, value: String)] =
        [("Off", ""), ("Screen", "screen"), ("Matte paper", "matte"), ("Glossy paper", "glossy")]
    public static let positions: [(title: String, value: Int)] =
        [("Bottom right", 8), ("Bottom left", 6), ("Center", 4), ("Top right", 2), ("Top left", 0)]

    /// Put the choices under "More options" into a request.
    public func add(to args: inout [String: Any]) {
        if removeLocation && !stripMetadata { args["remove_location"] = true }
        if !nameTemplate.isEmpty { args["name_template"] = nameTemplate }
        if !colorSpace.isEmpty { args["color_space"] = colorSpace }
        if !sharpenFor.isEmpty { args["sharpen_for"] = sharpenFor }
        if !watermark.isEmpty { args["watermark"] = watermark; args["watermark_position"] = watermarkPosition }
        if maxKB > 0 { args["max_kb"] = maxKB }
        if hdr == true && format.canBeHDR { args["hdr"] = true }
    }
    public var folder = FileManager.default.urls(for: .picturesDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Lighthouse Exports", isDirectory: true)
    public init() {}

    public static let sizes: [(title: String, longEdge: Int)] =
        [("Original size", 0), ("3840 px", 3840), ("2560 px", 2560), ("1920 px", 1920), ("1080 px", 1080)]
}

/// The export_images arguments for the chosen options.
/// Mirrors export_arguments() in clients/linux/lighthouse_gtk/export.py.
public func exportArguments(imgids: [Int], folder: String, format: ExportFormat,
                            quality: Int?, longEdge: Int, stripMetadata: Bool = false) -> [String: Any] {
    var args: [String: Any] = ["imgids": imgids, "out_dir": folder, "format": format.rawValue]
    if let quality { args["quality"] = quality }
    if longEdge > 0 { args["width"] = longEdge; args["height"] = longEdge }   // a bounding box, so the long edge
    if stripMetadata { args["strip_metadata"] = true }
    return args
}

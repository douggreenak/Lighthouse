import Foundation

public enum ExportFormat: String, CaseIterable, Identifiable, Sendable {
    case jpeg, png, tiff, webp, jxl
    public var id: String { rawValue }
    public var title: String { rawValue == "jpeg" ? "JPEG" : rawValue == "webp" ? "WebP" : rawValue == "jxl" ? "JPEG XL" : rawValue.uppercased() }
    public var isLossy: Bool { self == .jpeg || self == .webp || self == .jxl }
}

public struct ExportOptions: Sendable {
    public var format: ExportFormat = .jpeg
    public var quality = 92
    public var longEdge = 0      // 0 keeps the original size
    public var stripMetadata = false   // leave out location, camera, dates and keywords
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

import AppKit
import LighthouseCore

/// Print one photo: the engine develops it at print size, AppKit lays it on the page and shows the print panel.
@MainActor
enum PrintPhoto {
    /// With `pdf` the photo is written to that file instead of going to a printer (what the tests use).
    static func run(_ photo: Photo, engine: Engine?, pdf: URL? = nil) async -> String {
        guard let engine else { return "The engine is not running" }
        let info = NSPrintInfo.shared.copy() as! NSPrintInfo
        info.topMargin = 36; info.bottomMargin = 36; info.leftMargin = 36; info.rightMargin = 36
        info.isHorizontallyCentered = true; info.isVerticallyCentered = true
        info.horizontalPagination = .fit; info.verticalPagination = .fit
        let page = info.paperSize
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("lighthouse-print-\(UUID().uuidString).jpg")
        defer { try? FileManager.default.removeItem(at: tmp) }
        let longest = Int(max(page.width, page.height) / 72 * 300)          // 300 dpi at the longest side of the paper
        do {
            let r = try await engine.call("export_images", ["input": ["imgid": photo.id], "out_path": tmp.path, "format": "jpeg",
                                                           "quality": 95, "width": longest, "height": longest, "high_quality": true])
            if r.isError { return "Could not prepare the print: \(r.text)" }
        } catch { return "Could not prepare the print: \(error.localizedDescription)" }
        guard let image = NSImage(contentsOf: tmp) else { return "Could not read the developed photo" }

        // the printable area, in points, minus the margins
        let w = page.width - info.leftMargin - info.rightMargin, h = page.height - info.topMargin - info.bottomMargin
        let view = NSImageView(frame: NSRect(x: 0, y: 0, width: w, height: h))
        view.image = image
        view.imageScaling = .scaleProportionallyUpOrDown
        if let pdf {
            info.jobDisposition = .save
            info.dictionary()[NSPrintInfo.AttributeKey.jobSavingURL] = pdf
        }
        let op = NSPrintOperation(view: view, printInfo: info)
        op.showsPrintPanel = pdf == nil
        op.showsProgressPanel = pdf == nil
        op.jobTitle = photo.name
        return op.run() ? (pdf == nil ? "Sent to the printer" : "") : ""
    }
}

import Foundation

/// Noticing a camera card: which folder to import from and how many pictures it holds. The same rules as the Linux
/// client's `cards.py` (and the Windows client's `Cards.cs`).
public enum Cards {
    public static let pictureExtensions: Set<String> = [
        "jpg", "jpeg", "png", "tif", "tiff", "heic", "heif", "avif", "jxl", "webp",
        "cr2", "cr3", "crw", "nef", "nrw", "arw", "srf", "sr2", "dng", "raf", "orf", "rw2", "pef",
        "srw", "x3f", "3fr", "erf", "kdc", "mrw", "raw", "iiq", "rwl",
    ]
    public static let maxScan = 20000       // a card holds a few thousand pictures; stop counting well past that

    public static func isPicture(_ name: String) -> Bool {
        !name.hasPrefix(".") && pictureExtensions.contains((name as NSString).pathExtension.lowercased())
    }

    /// Pictures under `folder` (a card has them one or two levels down, in DCIM/100CANON), up to `limit`.
    public static func countPictures(in folder: URL, limit: Int = maxScan) -> Int {
        guard let walk = FileManager.default.enumerator(at: folder, includingPropertiesForKeys: nil) else { return 0 }
        var n = 0
        for case let url as URL in walk where isPicture(url.lastPathComponent) {
            n += 1
            if n >= limit { return limit }
        }
        return n
    }

    /// The folder to import from when something is mounted at `root`, and its picture count; nil when it is not a
    /// camera card. A card has a DCIM folder (any case); an external drive full of pictures is a library, not a card.
    public static func source(in root: URL) -> (folder: URL, count: Int)? {
        let fm = FileManager.default
        guard let names = try? fm.contentsOfDirectory(atPath: root.path) else { return nil }
        for name in names where name.uppercased() == "DCIM" {
            let folder = root.appendingPathComponent(name)
            var isDir: ObjCBool = false
            guard fm.fileExists(atPath: folder.path, isDirectory: &isDir), isDir.boolValue else { continue }
            let n = countPictures(in: folder)
            return n > 0 ? (folder, n) : nil
        }
        return nil
    }

    public static func message(label: String?, count: Int) -> String {
        let what = count >= maxScan ? "many photos" : "\(count) photo\(count == 1 ? "" : "s")"
        return "\(label ?? "A camera card") inserted: \(what)"
    }
}

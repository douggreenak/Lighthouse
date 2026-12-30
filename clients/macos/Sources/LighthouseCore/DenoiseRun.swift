import Foundation

/// An AI Denoise of one or more photos on its way: how far it is and what to say at the end.
public struct DenoiseRun {
    public static let model = "rawdenoise-nind"
    public static let enlargeModel = "upscale-realplksr"     // Super Resolution runs the same way, one bar for both
    static let rawExtensions: Set<String> = [
        "cr2", "cr3", "crw", "nef", "nrw", "arw", "srf", "sr2", "dng", "raf", "orf", "rw2", "pef",
        "srw", "x3f", "3fr", "erf", "kdc", "mrw", "raw", "iiq", "rwl",
    ]

    public static func isRaw(_ path: String) -> Bool { rawExtensions.contains((path as NSString).pathExtension.lowercased()) }

    public let total: Int
    /// The new photos.
    public private(set) var made: [Int] = []
    public private(set) var failed = 0
    public private(set) var reason = ""
    /// Of the photo being worked on.
    public var fraction = 0.0
    public var cancelled = false
    /// Of the model's download, while that is going on.
    public var downloading: Double?

    public let enlarge: Bool
    public init(total: Int, enlarge: Bool = false) { self.total = total; self.enlarge = enlarge }

    public var tried: Int { made.count + failed }
    public var isOver: Bool { cancelled || tried >= total }

    public mutating func finished(_ id: Int) { made.append(id); fraction = 0 }

    public mutating func wentWrong(_ why: String) {
        failed += 1
        fraction = 0
        if reason.isEmpty { reason = why }
    }

    /// For the bar.
    public var progress: (text: String, fraction: Double) {
        if let downloading { return ("Downloading the model, \(Int(downloading * 100))%", downloading) }
        let part = total > 0 ? min(Double(tried) + fraction, Double(total)) / Double(total) : 0
        let doing = enlarge ? "Enlarging" : "Denoising"
        return (total == 1 ? "\(doing), \(Int(part * 100))%" : "\(doing) \(min(tried + 1, total)) of \(total)", part)
    }

    public var summary: String {
        let n = made.count
        let (verb, done, noun) = enlarge ? ("enlarge", "enlarged", "Enlarging") : ("denoise", "denoised", "Denoise")
        if n == 0 && failed > 0 { return "Could not \(verb): \(reason)" }
        if cancelled && tried < total { return total == 1 ? "\(noun) stopped" : "\(noun) stopped after \(n) of \(total) photos" }
        if failed > 0 { return "\(done.capitalized) \(n) of \(total) photos. The first problem: \(reason)" }
        return n == 1 ? "The \(done) photo is ready" : "\(n) \(done) photos are ready"
    }
}

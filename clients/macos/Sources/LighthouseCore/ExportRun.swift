import Foundation

/// An export on its way: which photos went wrong, when to give up, and what to say at the end.
public struct ExportRun: Identifiable {
    /// This many failures one after the other: a full disk or a folder that is gone, not a bad photo.
    static let giveUp = 3

    public let id = UUID()
    public let total: Int
    public let folder: URL
    public private(set) var done = 0
    public private(set) var failed = 0
    public private(set) var reason = ""
    private var inARow = 0
    /// By the person; the photo being exported is finished.
    public var cancelled = false

    public init(total: Int, folder: URL) { self.total = total; self.folder = folder }

    public var tried: Int { done + failed }
    public var isOver: Bool { cancelled || inARow >= Self.giveUp || tried >= total }

    public mutating func exported() { done += 1; inARow = 0 }

    public mutating func wentWrong(_ why: String) {
        failed += 1
        inARow += 1
        if reason.isEmpty { reason = why }
    }

    /// What to say, and whether there is anything in the folder to show.
    public var summary: (text: String, anyDone: Bool) {
        let name = folder.lastPathComponent
        if done == 0 && failed > 0 { return ("Export failed: \(reason)", false) }
        if cancelled && tried < total { return ("Export stopped after \(done) of \(total) photos", done > 0) }
        if failed > 0 { return ("Exported \(done) of \(total) photos to \(name). The first problem: \(reason)", true) }
        return ("Exported \(done) photo\(done == 1 ? "" : "s") to \(name)", true)
    }

    /// For the bar, over all the exports that are running.
    public static func progress(_ runs: [ExportRun]) -> (text: String, fraction: Double) {
        let total = runs.reduce(0) { $0 + $1.total }, tried = runs.reduce(0) { $0 + $1.tried }
        return ("Exporting \(min(tried + 1, total)) of \(total)", total > 0 ? Double(tried) / Double(total) : 0)
    }
}

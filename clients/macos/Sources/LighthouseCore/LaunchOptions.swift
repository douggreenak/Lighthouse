import Foundation

public let lighthouseVersion = "0.1.0"

/// Command-line options, the same as `lighthouse-gtk`:
/// `--configdir DIR`, `--import-dir FOLDER`, `--version`, and
/// `--screenshot FILE.png [--screenshot-delay SECONDS]`.
public struct LaunchOptions: Equatable, Sendable {
    public var configDir: URL?
    public var importDir: String?
    public var showVersion = false
    /// Save a picture of the window to this file and quit (for checking the UI without
    /// Screen Recording permission, which macOS will not give to a process started over SSH).
    public var screenshot: String?
    public var screenshotDelay = 6.0

    public init() {}

    public static func parse(_ arguments: [String]) -> LaunchOptions {
        var o = LaunchOptions()
        var i = 1   // [0] is the program
        func value(_ a: String, _ name: String) -> String? {
            if a == name, i + 1 < arguments.count { i += 1; return arguments[i] }
            if a.hasPrefix(name + "=") { return String(a.dropFirst(name.count + 1)) }
            return nil
        }
        while i < arguments.count {
            let a = arguments[i]
            if let v = value(a, "--configdir") { o.configDir = URL(fileURLWithPath: (v as NSString).expandingTildeInPath) }
            else if let v = value(a, "--import-dir") { o.importDir = (v as NSString).expandingTildeInPath }
            else if let v = value(a, "--screenshot") { o.screenshot = (v as NSString).expandingTildeInPath }
            else if let v = value(a, "--screenshot-delay") { o.screenshotDelay = Double(v) ?? o.screenshotDelay }
            else if a == "--version" { o.showVersion = true }
            i += 1
        }
        return o
    }
}

import Foundation

public let lighthouseVersion = "0.1.0"

/// Command-line options, the same as `lighthouse-gtk`:
/// `--configdir DIR`, `--import-dir FOLDER`, `--version`.
public struct LaunchOptions: Equatable, Sendable {
    public var configDir: URL?
    public var importDir: String?
    public var showVersion = false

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
            else if a == "--version" { o.showVersion = true }
            i += 1
        }
        return o
    }
}

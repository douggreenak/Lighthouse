import Foundation

/// What the app remembers about the tablet companion (the engine's web server): whether it is on, its PIN and its port.
/// The PIN is kept so a tablet that has the page bookmarked needs it once; it opens only the pictures and edits of the
/// open library, on this network.
public struct CompanionSettings: Equatable, Sendable {
    public static let defaultPort = 8765
    public var on = false
    public var pin = CompanionSettings.newPin()
    public var port = CompanionSettings.defaultPort

    public init() {}

    public static func newPin() -> String {
        String(format: "%06d", Int.random(in: 0..<1_000_000))
    }

    public static func isValid(pin: String) -> Bool {
        pin.count >= 4 && pin.count <= 12 && pin.allSatisfy(\.isNumber)
    }

    public static func load(_ d: UserDefaults = .standard) -> CompanionSettings {
        var s = CompanionSettings()
        s.on = d.bool(forKey: "companionOn")
        if let p = d.string(forKey: "companionPin"), isValid(pin: p) { s.pin = p }
        let port = d.integer(forKey: "companionPort")
        if port > 0 && port < 65536 { s.port = port }
        return s
    }

    public func save(_ d: UserDefaults = .standard) {
        d.set(on, forKey: "companionOn")
        d.set(pin, forKey: "companionPin")
        d.set(port, forKey: "companionPort")
    }

    /// The arguments of the engine's `remote_start`.
    public var startArguments: [String: Any] { ["port": port, "pin": pin] }
}

/// The engine's answer to remote_start, remote_stop and remote_status.
/// The filmstrip's order: by the date taken, undated photos last; a burst within one tick by file name.
public enum FilmstripOrder {
    public static func before(_ a: (taken: Int, name: String, id: Int), _ b: (taken: Int, name: String, id: Int)) -> Bool {
        let x = (a.taken > 0 ? a.taken : Int.max, a.name.lowercased(), a.id)
        let y = (b.taken > 0 ? b.taken : Int.max, b.name.lowercased(), b.id)
        return x < y
    }
}

public struct CompanionStatus: Equatable, Sendable {
    public var running = false
    public var port = 0
    public var pin = ""
    public var urls: [String] = []
    public var clients = 0
    /// The address with the PIN, and its QR code: a row of "0"/"1" per line of modules.
    public var link = ""
    public var qr: [String] = []

    public init() {}

    public static func parse(_ text: String) -> CompanionStatus {
        var s = CompanionStatus()
        guard let o = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [String: Any] else { return s }
        s.running = o["running"] as? Bool ?? false
        s.port = o["port"] as? Int ?? 0
        s.pin = o["pin"] as? String ?? ""
        s.urls = o["urls"] as? [String] ?? []
        s.clients = o["clients"] as? Int ?? 0
        s.link = o["link"] as? String ?? ""
        s.qr = o["qr"] as? [String] ?? []
        return s
    }
}

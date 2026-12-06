import Foundation

/// A photo with a position, from the engine's `list_locations`.
public struct Location: Equatable, Sendable, Identifiable {
    public var id: Int
    public var name: String
    public var latitude: Double
    public var longitude: Double

    public init(id: Int, name: String, latitude: Double, longitude: Double) {
        self.id = id; self.name = name; self.latitude = latitude; self.longitude = longitude
    }

    /// The rows of a `list_locations` answer; rows without a usable position are dropped.
    public static func parse(_ text: String) -> [Location] {
        guard let rows = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [[String: Any]] else { return [] }
        return rows.compactMap { r in
            guard let id = r["imgid"] as? Int, let la = r["latitude"] as? Double, let lo = r["longitude"] as? Double,
                  la.isFinite, lo.isFinite, abs(la) <= 90, abs(lo) <= 180 else { return nil }
            return Location(id: id, name: r["filename"] as? String ?? "", latitude: la, longitude: lo)
        }
    }
}

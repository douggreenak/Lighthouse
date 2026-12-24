import Foundation

/// A name for a position, to give other photos the same one without finding it on the map again.
public struct Place: Codable, Equatable, Identifiable {
    public var name: String
    public var latitude: Double
    public var longitude: Double
    public var id: String { name }
    public init(name: String, latitude: Double, longitude: Double) { self.name = name; self.latitude = latitude; self.longitude = longitude }
}

/// Saved places, sorted by name.
public struct PlaceStore {
    private let defaults: UserDefaults
    private let key = "savedPlaces"
    public init(_ defaults: UserDefaults = .standard) { self.defaults = defaults }

    public func items() -> [Place] {
        let rows = defaults.data(forKey: key).flatMap { try? JSONDecoder().decode([Place].self, from: $0) } ?? []
        return rows.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    /// Add a place, or move the one with this name.
    public func save(_ place: Place) {
        let name = place.name.trimmingCharacters(in: .whitespaces)
        guard !name.isEmpty else { return }
        write(items().filter { $0.name != name } + [Place(name: name, latitude: place.latitude, longitude: place.longitude)])
    }

    public func remove(_ name: String) { write(items().filter { $0.name != name }) }

    private func write(_ places: [Place]) { defaults.set(try? JSONEncoder().encode(places), forKey: key) }
}

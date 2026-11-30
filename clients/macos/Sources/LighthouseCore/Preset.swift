import Foundation

/// A saved darktable style, shown as a preset. The engine's names are paths
/// ("_l10n_darktable|_l10n_camera styles|Canon|EOS 5D") whose parts may carry a
/// translation marker.
public struct Preset: Identifiable, Hashable, Sendable {
    public let name: String            // what apply_style takes
    public let title: String           // last path part
    public let group: String           // the parts before it, joined with " / "
    public let isBuiltIn: Bool
    public var id: String { name }

    public init(name: String) {
        self.name = name
        var parts = name.split(separator: "|").map { String($0) }
        isBuiltIn = parts.first?.hasPrefix("_l10n_") == true
        parts = parts.map { $0.hasPrefix("_l10n_") ? String($0.dropFirst(6)) : $0 }
        title = parts.last ?? name
        group = parts.dropLast().joined(separator: " / ")
    }
}

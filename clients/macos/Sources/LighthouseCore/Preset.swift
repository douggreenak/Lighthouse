import Foundation

/// A saved style, shown as a preset. The engine's names are paths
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
        if isBuiltIn, parts.count > 1, parts[0].lowercased() == "darktable" { parts.removeFirst() }   // the engine's own top-level group
        let last = parts.last ?? name
        title = isBuiltIn ? last.prefix(1).uppercased() + last.dropFirst() : last
        group = parts.dropLast().joined(separator: " / ")
    }

    /// The styles that copy a camera maker's look: hundreds, so a list folds them away.
    public var isCamera: Bool { isBuiltIn && group.lowercased().hasPrefix("camera styles") }

    /// A built-in group's name as shown: "examples / spot color" is "Spot color", "camera styles / Canon" is "Canon".
    public static func heading(_ group: String) -> String {
        var name = group
        for lead in ["examples / ", "camera styles / "] where name.hasPrefix(lead) { name = String(name.dropFirst(lead.count)) }
        return name.isEmpty ? "Built in" : name.prefix(1).uppercased() + name.dropFirst()
    }
}

extension Preset {
    /// The engine call that drops what a preset added, as (tool, arguments).
    ///
    /// History before the preset had `nBefore` entries. `render` with `history_end` and a stack cuts the
    /// history back to that length; with an empty stack it changes nothing, so an image that had no edits is
    /// reset instead, and one with edits but nothing for the stack to say gets a neutral exposure entry.
    public static func revertCall(nBefore: Int, stack: [[String: Any]]) -> (tool: String, arguments: [String: Any]) {
        if nBefore <= 0 { return ("reset_history", [:]) }
        let entries = stack.isEmpty
            ? [["operation": "exposure", "enabled": true, "fields": ["exposure": 0.0]] as [String: Any]]
            : stack
        return ("render", ["width": 64, "height": 64, "history_end": nBefore, "stack": entries])
    }
}

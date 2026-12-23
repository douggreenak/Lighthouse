import SwiftUI

/// The keys of the library and the editor, in one window.
struct ShortcutsSheet: View {
    let onClose: () -> Void

    static let sections: [(String, [(String, String)])] = [
        ("Rating and culling", [("0 to 5", "Set the stars"), ("X", "Reject"), ("P", "Flag as a pick"),
                                ("6  7  8  9", "Red, yellow, green, blue label"), ("⌘Z", "Undo the last rating change")]),
        ("Library", [("⌘A", "Select all"), ("⇧⌘A", "Select none"), ("⌘I", "Invert the selection"), ("⌫", "Remove, or move to the Trash"), ("B", "Add to the Quick Collection"),
                     ("N", "Survey the selected photos"), ("⇧⌘C / ⇧⌘V", "Copy / paste settings"), ("⌃⌘F", "Full screen")]),
        ("Editor", [("Esc", "Back to the library"), ("← →", "Previous / next photo"), ("Scroll", "Zoom in and out"),
                    ("⌘Z / ⇧⌘Z", "Undo / redo"), ("Z", "Fit or 100%"), ("C", "Crop"), ("W", "White balance eyedropper"), ("J", "Show clipping"),
                    ("\\", "Before and after"), ("I", "Photo information"), ("⌘U", "Auto tone")]),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Keyboard shortcuts").font(.title2.weight(.semibold))
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    ForEach(Self.sections, id: \.0) { section in
                        VStack(alignment: .leading, spacing: 6) {
                            Text(section.0).font(.headline)
                            ForEach(section.1, id: \.1) { row in
                                HStack { Text(row.1); Spacer(); Text(row.0).font(.system(.body, design: .monospaced)).foregroundStyle(.secondary) }
                            }
                        }
                    }
                }
            }
            HStack { Spacer(); Button("Done") { onClose() }.keyboardShortcut(.defaultAction) }
        }
        .padding(20)
        .frame(width: 460, height: 520)
    }
}

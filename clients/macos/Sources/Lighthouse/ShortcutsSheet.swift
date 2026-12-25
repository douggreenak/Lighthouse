import SwiftUI

/// The keys of the library and the editor, in one window.
struct ShortcutsSheet: View {
    let onClose: () -> Void

    static let sections: [(String, [(String, String)])] = [
        ("Rating and culling", [("0 to 5", "Set the stars"), ("X", "Reject"), ("P", "Flag as a pick"),
                                ("6  7  8  9", "Red, yellow, green, blue label"), ("Caps Lock", "Go to the next photo after marking"), ("⌘Z", "Undo the last change to the marks or to several photos")]),
        ("Library", [("⌘A", "Select all"), ("⇧⌘A", "Select none"), ("⌘I", "Invert the selection"), ("⌫", "Remove, or move to the Trash"), ("B", "Add to the Quick Collection"),
                     ("N", "Compare the selected photos side by side"), ("⌘[ / ⌘]", "Rotate left / right"), ("⇧⌘S", "Sync settings to the selection"), ("⌥⌘E", "Export again"), ("L", "Lights out"), ("⇧⌘C / ⇧⌘V", "Copy / paste settings"), ("⌃⌘F", "Full screen")]),
        ("Editor", [("Esc", "Back to the library"), ("← →", "Previous / next photo"), ("Scroll", "Zoom in and out"),
                    ("⌘Z / ⇧⌘Z", "Undo / redo"), ("Z", "Fit or 100%"), ("C or R", "Crop"), ("X while cropping", "Turn the crop"), ("O while cropping", "Change the guides"), ("⌥⌘V", "Previous photo's settings"), ("Home / End", "First / last photo"), ("W", "White balance eyedropper"), ("J", "Show clipping"), ("⌥⌘I", "Show or hide the edit panel"),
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

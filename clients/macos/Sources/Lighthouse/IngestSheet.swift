import LighthouseCore
import SwiftUI

/// Import with options: where to copy from and to, how to rename, a second copy, a preset and keywords.
struct IngestSheet: View {
    @Environment(LibraryModel.self) private var library
    @Environment(\.dismiss) private var dismiss
    @State private var options = IngestOptions()
    @State private var choosing: WritableKeyPath<IngestOptions, String>?
    @State private var working = false

    var body: some View {
        Form {
            folderRow("Copy from", \.source)
            folderRow("Copy to", \.destination)
            folderRow("Second copy (optional)", \.backup)
            TextField("Rename as", text: $options.rename, prompt: Text(IngestOptions.defaultRename))
            Text("{name} {ext} {seq} {date} {year} {month} {day}; folders are allowed").font(.caption).foregroundStyle(.secondary)
            TextField("Keywords", text: $options.keywords, prompt: Text("comma separated"))
            Picker("Develop preset", selection: $options.style) {
                Text("None").tag("")
                ForEach(library.presets) { Text($0.name).tag($0.name) }
            }
        }
        .formStyle(.grouped)
        .frame(width: 520)
        .task { await library.loadPresets() }
        .fileImporter(isPresented: Binding(get: { choosing != nil }, set: { if !$0 { choosing = nil } }),
                      allowedContentTypes: [.folder]) { r in
            if case .success(let url) = r, let key = choosing { options[keyPath: key] = url.path }
            choosing = nil
        }
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.disabled(working) }
            ToolbarItem(placement: .confirmationAction) {
                Button(working ? "Importing…" : "Import") {
                    working = true
                    Task { await library.ingest(options); dismiss() }
                }.disabled(working || options.source.isEmpty || options.destination.isEmpty)
            }
        }
    }

    private func folderRow(_ title: String, _ key: WritableKeyPath<IngestOptions, String>) -> some View {
        LabeledContent(title) {
            HStack {
                Text(options[keyPath: key].isEmpty ? "None" : options[keyPath: key])
                    .lineLimit(1).truncationMode(.head).foregroundStyle(.secondary)
                Button("Choose…") { choosing = key }
            }
        }
    }
}

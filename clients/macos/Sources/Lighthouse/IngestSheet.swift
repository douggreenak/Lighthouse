import LighthouseCore
import SwiftUI

/// Import with options: where to copy from and to, how to rename, a second copy, a preset and keywords.
struct IngestSheet: View {
    @Environment(LibraryModel.self) private var library
    @Environment(\.dismiss) private var dismiss
    /// The folder to copy from, filled in when a card was just inserted.
    var source: String?
    @State private var options = IngestOptions()
    @State private var choosing: WritableKeyPath<IngestOptions, String>?
    @State private var working = false
    @State private var presets = IngestPresetStore.shared.items()
    @State private var chosen = ""                  // the preset in use, "" for none
    @State private var naming = false
    @State private var newName = ""

    var body: some View {
        Form {
            HStack {
                Picker("Preset", selection: $chosen) {
                    Text("None").tag("")
                    ForEach(presets) { Text($0.name).tag($0.name) }
                }
                Button("Save…") { if chosen.isEmpty { newName = ""; naming = true } else { save(chosen) } }
                    .help(chosen.isEmpty ? "Save these settings as a preset" : "Update this preset with the settings below")
                Button("Delete") {
                    IngestPresetStore.shared.remove(chosen); presets = IngestPresetStore.shared.items(); chosen = ""
                }.disabled(chosen.isEmpty)
            }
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
        .task {
            if let source, options.source.isEmpty { options.source = source }
            await library.loadPresets()
            let last = IngestPresetStore.shared.last()
            if !last.isEmpty { chosen = last }
        }
        .onChange(of: chosen) { _, name in
            guard let p = IngestPresetStore.shared.get(name) else { return }
            options.destination = p.destination; options.backup = p.backup; options.keywords = p.keywords
            options.rename = p.rename.isEmpty ? IngestOptions.defaultRename : p.rename
            options.style = p.style
        }
        .alert("Save preset", isPresented: $naming) {
            TextField("Name", text: $newName)
            Button("Save") { save(newName) }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Name this set of import options") }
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
                    IngestPresetStore.shared.remember(chosen)
                    Task { await library.ingest(options); dismiss() }
                }.disabled(working || options.source.isEmpty || options.destination.isEmpty)
            }
        }
    }

    private func save(_ name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespaces)
        guard !trimmed.isEmpty else { return }
        IngestPresetStore.shared.save(IngestPreset(name: trimmed, destination: options.destination, rename: options.rename,
                                                   backup: options.backup, style: options.style, keywords: options.keywords))
        presets = IngestPresetStore.shared.items()
        chosen = trimmed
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

/// Where the app keeps its ingest presets.
enum IngestPresetStore {
    static let shared = IngestPresets(store: FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("LighthouseApp", isDirectory: true).appendingPathComponent("ingest-presets.json"))
}

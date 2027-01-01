import LighthouseCore
import SwiftUI

struct ExportSheet: View {
    @Environment(LibraryModel.self) private var library
    @Environment(\.dismiss) private var dismiss
    let photos: [Photo]
    @State private var options = ExportOptions()
    @State private var choosing = false
    // settings kept under a name, so "for the web" is one choice the next time
    @AppStorage("export.saved") private var savedData = Data()
    @State private var chosen = ""
    @State private var naming = false
    @State private var newName = ""

    private var saved: [String: ExportOptions] { (try? JSONDecoder().decode([String: ExportOptions].self, from: savedData)) ?? [:] }

    private func keep(_ all: [String: ExportOptions]) { savedData = (try? JSONEncoder().encode(all)) ?? Data() }

    private var savedRow: some View {
        HStack {
            Picker("Saved settings", selection: Binding(get: { chosen }, set: { name in
                chosen = name
                if let found = saved[name] { options = found }
            })) {
                Text("Choose…").tag("")
                ForEach(saved.keys.sorted(), id: \.self) { Text($0).tag($0) }
            }
            Button("Save…") { newName = chosen; naming = true }
            if !chosen.isEmpty {
                Button("Forget") { var all = saved; all[chosen] = nil; keep(all); chosen = "" }
            }
        }
    }

    var body: some View {
        Form {
            Text("\(photos.count) photo\(photos.count == 1 ? "" : "s") will be exported with \(photos.count == 1 ? "its" : "their") edits.")
                .foregroundStyle(.secondary)
            savedRow
            Picker("Format", selection: $options.format) {
                ForEach(ExportFormat.allCases) { Text($0.title).tag($0) }
            }
            if options.format.isLossy {
                LabeledContent("Quality") {
                    HStack {
                        Slider(value: Binding(get: { Double(options.quality) }, set: { options.quality = Int($0.rounded()) }), in: 1...100)
                            .labelsHidden().frame(width: 160).accessibilityLabel("Quality")
                        Text("\(options.quality)").monospacedDigit().foregroundStyle(.secondary).frame(width: 28, alignment: .trailing)
                    }
                }
            }
            if options.format.canBeHDR {
                Toggle("HDR: highlights brighter than white, for HDR screens",
                       isOn: Binding(get: { options.hdr == true }, set: { options.hdr = $0 }))
            }
            Picker("Longest side", selection: $options.longEdge) {
                ForEach(ExportOptions.sizes, id: \.longEdge) { Text($0.title).tag($0.longEdge) }
            }
            Toggle("Remove location", isOn: $options.removeLocation)
            Toggle("Remove all information: location, camera, dates, keywords", isOn: $options.stripMetadata)
            DisclosureGroup("More options") {
                TextField("File names", text: $options.nameTemplate, prompt: Text("{date}_{seq}"))
                Picker("Color space", selection: $options.colorSpace) {
                    ForEach(ExportOptions.colorSpaces, id: \.value) { Text($0.title).tag($0.value) }
                }
                Picker("Sharpen for", selection: $options.sharpenFor) {
                    ForEach(ExportOptions.sharpening, id: \.value) { Text($0.title).tag($0.value) }
                }
                TextField("Watermark text", text: $options.watermark)
                Picker("Watermark position", selection: $options.watermarkPosition) {
                    ForEach(ExportOptions.positions, id: \.value) { Text($0.title).tag($0.value) }
                }
                TextField("Size limit in KB (0: none)", value: $options.maxKB, format: .number)
            }
            LabeledContent("Folder") {
                HStack {
                    Text(options.folder.path).lineLimit(1).truncationMode(.head).foregroundStyle(.secondary)
                    Button("Choose…") { choosing = true }
                }
            }
        }
        .formStyle(.grouped)
        .alert("Save export settings", isPresented: $naming) {
            TextField("Name, such as Web or Print", text: $newName)
            Button("Save") {
                let name = newName.trimmingCharacters(in: .whitespaces)
                guard !name.isEmpty else { return }
                var all = saved; all[name] = options; keep(all); chosen = name
            }
            Button("Cancel", role: .cancel) {}
        }
        .frame(width: 460)
        .fileImporter(isPresented: $choosing, allowedContentTypes: [.folder]) { r in
            if case .success(let url) = r { options.folder = url }
        }
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }}
            ToolbarItem(placement: .confirmationAction) {
                Button("Export") {
                    library.startExport(photos, options: options)   // runs in the background; the sheet closes at once
                    dismiss()
                }
            }
        }
        .padding(.bottom, 8)
    }
}

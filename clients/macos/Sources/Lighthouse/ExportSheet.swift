import LighthouseCore
import SwiftUI

struct ExportSheet: View {
    @Environment(LibraryModel.self) private var library
    @Environment(\.dismiss) private var dismiss
    let photos: [Photo]
    @State private var options = ExportOptions()
    @State private var choosing = false

    var body: some View {
        Form {
            Text("\(photos.count) photo\(photos.count == 1 ? "" : "s") will be exported with their edits.")
                .foregroundStyle(.secondary)
            Picker("Format", selection: $options.format) {
                ForEach(ExportFormat.allCases) { Text($0.title).tag($0) }
            }
            if options.format.isLossy {
                Stepper("Quality: \(options.quality)", value: $options.quality, in: 1...100)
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

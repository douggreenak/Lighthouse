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
                Text("Original size").tag(0)
                ForEach([3840, 2560, 1920, 1080], id: \.self) { Text("\($0) px").tag($0) }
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
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button("Export") {
                    Task { await library.export(photos, options: options) }
                    dismiss()
                }
            }
        }
        .padding(.bottom, 8)
    }
}

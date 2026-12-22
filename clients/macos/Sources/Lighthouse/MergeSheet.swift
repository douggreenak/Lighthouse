import LighthouseCore
import SwiftUI

/// What the merge sheet was opened for: a new merge of some photos, or the settings of a merged photo to change.
struct MergeRequest: Identifiable {
    let id = UUID()
    var mode: String
    var ids: [Int]
    var settings: [String: Double] = [:]
    var hideSources = false
    var redo: Photo?         // set: make this merged photo again
}

/// Every setting of an HDR merge or a panorama in one place, and the choice of what happens to the source photos.
struct MergeSheet: View {
    let request: MergeRequest
    let onGo: ([String: Double], Bool) -> Void
    let onCancel: () -> Void
    @State private var values: [String: Double] = [:]
    @State private var hide = false

    private var title: String { (request.mode == "hdr" ? "HDR merge" : "Panorama") + (request.redo != nil ? " settings" : "") }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(title).font(.title2.weight(.semibold))
            Text(request.redo != nil
                 ? "The merge is made again from the same \(request.ids.count) photos with these settings; the picture is replaced."
                 : "\(request.ids.count) photos will be combined into one. The photos themselves are never changed; the result is kept in the project.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Form {
                ForEach(MergeSettings.fields(request.mode)) { f in
                    if f.isSwitch {
                        Toggle(isOn: Binding(get: { (values[f.key] ?? f.initial) != 0 }, set: { values[f.key] = $0 ? 1 : 0 })) {
                            VStack(alignment: .leading) { Text(f.label); Text(f.help).font(.caption).foregroundStyle(.secondary) }
                        }
                    } else {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(f.label)
                                Spacer()
                                Text(f.step >= 1 ? String(Int(values[f.key] ?? f.initial)) : String(format: "%.2f", values[f.key] ?? f.initial))
                                    .monospacedDigit().foregroundStyle(.secondary)
                            }
                            Slider(value: Binding(get: { values[f.key] ?? f.initial }, set: { values[f.key] = $0 }), in: f.low...f.high, step: f.step)
                                .accessibilityLabel(f.label)
                            Text(f.help).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                Picker("After merging", selection: $hide) {
                    Text("Keep the photos in the filmstrip").tag(false)
                    Text("Hide them (they stay in the project)").tag(true)
                }
            }
            .formStyle(.grouped)
            HStack {
                Button("Reset Settings") { values = MergeSettings.defaults(request.mode) }
                Spacer()
                Button("Cancel", action: onCancel).keyboardShortcut(.cancelAction)
                Button(request.redo != nil ? "Make the Merge Again" : (request.mode == "hdr" ? "Merge" : "Stitch")) {
                    UserDefaults.standard.set(hide, forKey: "mergeHideSources")
                    onGo(MergeSettings.merged(request.mode, values), hide)
                }
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 520)
        .onAppear {
            values = MergeSettings.merged(request.mode, request.settings)
            hide = request.redo != nil ? request.hideSources : UserDefaults.standard.bool(forKey: "mergeHideSources")
        }
    }
}

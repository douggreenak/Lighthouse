import LighthouseCore
import SwiftUI

struct EditorView: View {
    let photo: Photo
    let onExport: () -> Void
    @State private var model: EditorModel
    @State private var showPanel = true

    init(photo: Photo, engine: Engine, onExport: @escaping () -> Void) {
        self.photo = photo
        self.onExport = onExport
        _model = State(initialValue: EditorModel(photo: photo, engine: engine))
    }

    var body: some View {
        ZStack {
            Color(nsColor: .underPageBackgroundColor)
            if let img = model.image {
                Image(nsImage: img).resizable().aspectRatio(contentMode: .fit).padding(12)
            }
            if model.busy {
                ProgressView().controlSize(.small).padding(10).lighthouseGlass(cornerRadius: 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .padding(16)
            }
        }
        .navigationTitle(photo.name)
        .inspector(isPresented: $showPanel) {
            BasicPanel(model: model).inspectorColumnWidth(min: 260, ideal: 300, max: 380)
        }
        .toolbar {
            ToolbarItemGroup {
                Button { Task { await model.commit(); onExport() } } label: {
                    Label("Export", systemImage: "square.and.arrow.up")
                }
                Button { showPanel.toggle() } label: { Label("Edit Panel", systemImage: "sidebar.trailing") }
            }
        }
        .task { await model.load() }
        .onDisappear { Task { await model.commit() } }   // an edit still waiting is not lost
    }
}

struct BasicPanel: View {
    @Bindable var model: EditorModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Text("Basic").font(.headline)
                    Spacer()
                    Button("Reset") { model.resetAll() }.buttonStyle(.borderless)
                }
                ForEach(Basic.sliders) { s in
                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text(s.label)
                                .onTapGesture(count: 2) { model.set(s.key, to: 0) }   // double-click resets
                            Spacer()
                            Text(s.show(model.values[s.key] ?? 0))
                                .foregroundStyle(.secondary).monospacedDigit()
                        }
                        Slider(value: Binding(get: { model.values[s.key] ?? 0 },
                                              set: { model.set(s.key, to: $0) }),
                               in: s.lo...s.hi)
                    }
                }
                if !model.status.isEmpty {
                    Text(model.status).font(.caption).foregroundStyle(.red)
                }
            }
            .padding(16)
        }
    }
}

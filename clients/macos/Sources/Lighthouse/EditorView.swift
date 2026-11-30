import LighthouseCore
import SwiftUI

struct EditorView: View {
    let photo: Photo
    let onExport: () -> Void
    let onClose: () -> Void
    let onNeighbor: (Int) -> Void
    @State private var model: EditorModel
    @State private var showPanel = true
    @FocusState private var focused: Bool

    init(photo: Photo, engine: Engine, onExport: @escaping () -> Void,
         onClose: @escaping () -> Void, onNeighbor: @escaping (Int) -> Void) {
        self.photo = photo
        self.onExport = onExport
        self.onClose = onClose
        self.onNeighbor = onNeighbor
        _model = State(initialValue: EditorModel(photo: photo, engine: engine, library: .shared))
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
        // keys a slider handles itself never reach these: Escape goes back, arrows move between photos
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onKeyPress(.escape) { onClose(); return .handled }
        .onKeyPress(.leftArrow) { onNeighbor(-1); return .handled }
        .onKeyPress(.rightArrow) { onNeighbor(1); return .handled }
        .inspector(isPresented: $showPanel) {
            BasicPanel(model: model).inspectorColumnWidth(min: 260, ideal: 300, max: 380)
        }
        .toolbar {
            ToolbarItem {
                Text(model.status).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            ToolbarItemGroup {
                Button { Task { await model.commit(); onExport() } } label: {
                    Label("Export", systemImage: "square.and.arrow.up")
                }
                .help("Export this photo")
                Button { showPanel.toggle() } label: { Label("Edit Panel", systemImage: "sidebar.trailing") }
                    .help("Show or hide the edit panel")
            }
        }
        .task { await model.load(); focused = true }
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
                    .help("Set every slider back to zero")
                }
                ForEach(Basic.sliders) { s in
                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text(s.label)
                                .onTapGesture(count: 2) { model.set(s.key, to: 0) }   // double-click resets
                                .help("Double-click to reset")
                            Spacer()
                            Text(s.show(model.values[s.key] ?? 0))
                                .foregroundStyle(.secondary).monospacedDigit()
                        }
                        Slider(value: Binding(get: { model.values[s.key] ?? 0 },
                                              set: { model.set(s.key, to: $0) }),
                               in: s.lo...s.hi, step: s.step)
                    }
                }
            }
            .padding(16)
        }
    }
}

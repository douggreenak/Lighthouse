import SwiftUI

/// Every step of the photo's edit, to go back to, and versions saved by name.
struct HistoryList: View {
    var model: EditorModel
    var close: () -> Void
    @State private var list = EditorModel.HistoryList()
    @State private var name = ""

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 2) {
                Text("Saved versions").font(.headline)
                ForEach(list.versions, id: \.self) { version in
                    HStack {
                        row(version) { await model.changeHistory(.init(action: "restore", name: version)) }
                        Button { Task { await model.changeVersion("delete", version); await load() } } label: {
                            Label("Delete \(version)", systemImage: "trash").labelStyle(.iconOnly)
                        }.buttonStyle(.borderless).help("Delete this saved version")
                    }
                }
                TextField("Name this version, then Return", text: $name)
                    .onSubmit {
                        let kept = name.trimmingCharacters(in: .whitespacesAndNewlines)
                        guard !kept.isEmpty else { return }
                        name = ""
                        Task { await model.changeVersion("save", kept); await load() }
                    }
                Text("History").font(.headline).padding(.top, 8)
                // newest first; steps that were stepped back over stay, dimmed, to return to
                ForEach(Array(list.steps.enumerated()).reversed(), id: \.offset) { i, step in
                    row(step.name, current: i == list.current) { await model.changeHistory(.init(action: "go", end: step.end)) }
                        .opacity(i > list.current ? 0.5 : 1)
                }
                row("As imported") { await model.resetEverything() }
            }
            .padding(10)
        }
        // a popover takes its size before the list is here and keeps it, unless the height itself changes
        .frame(width: 280, height: min(480, 116 + 20 * CGFloat(list.steps.count + list.versions.count)))
        .task { await load() }
    }

    private func row(_ text: String, current: Bool = false, action: @escaping () async -> Void) -> some View {
        Button { close(); Task { await action() } } label: {
            HStack {
                Text(text)
                Spacer()
                if current { Image(systemName: "checkmark") }
            }.contentShape(Rectangle())
        }
        .buttonStyle(.borderless)
    }

    private func load() async { if let fresh = await model.history() { list = fresh } }
}

struct HistoryButton: View {
    var model: EditorModel
    @State private var shown = false

    var body: some View {
        Button { shown.toggle() } label: { Label("History", systemImage: "clock.arrow.circlepath") }
            .help("History and saved versions")
            .popover(isPresented: $shown) { HistoryList(model: model) { shown = false } }
    }
}

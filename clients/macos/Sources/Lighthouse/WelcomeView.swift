import AppKit
import LighthouseCore
import SwiftUI
import UniformTypeIdentifiers

/// The welcome screen: recent projects, a new project, or an existing one.
struct WelcomeView: View {
    @Environment(LibraryModel.self) private var library
    @State private var recent: [RecentProject] = []

    private var projectType: UTType { UTType(filenameExtension: Project.fileExtension) ?? .json }

    var body: some View {
        ScrollView {
            VStack(spacing: 24) {
                VStack(spacing: 8) {
                    Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 96, height: 96)
                    Text("Lighthouse").font(.largeTitle.weight(.semibold))
                    Text("Open a project or start a new one").foregroundStyle(.secondary)
                }
                HStack(spacing: 12) {
                    Button { newProject() } label: { Text("New Project…").frame(maxWidth: .infinity).padding(.vertical, 6) }
                        .buttonStyle(.borderedProminent).controlSize(.large)
                    Button { openProject() } label: { Text("Open Project…").frame(maxWidth: .infinity).padding(.vertical, 6) }
                        .controlSize(.large)
                }
                if let problem = library.projectProblem {
                    Label(problem, systemImage: "exclamationmark.triangle").foregroundStyle(.red).font(.callout)
                }
                let legacy = library.legacyProject
                if !recent.isEmpty || legacy != nil {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Recent projects").font(.headline)
                        if let legacy {
                            row(title: legacy.name, subtitle: legacy.configDir.path, remove: nil) { Task { await library.open(legacy) } }
                        }
                        ForEach(recent) { item in
                            row(title: item.name, subtitle: "\(item.path) · \(RecentProjects.ago(item.opened))", remove: item.path) {
                                Task { await library.openFile(URL(fileURLWithPath: item.path)); refresh() }
                            }
                        }
                    }
                }
            }
            .frame(maxWidth: 560)
            .padding(.horizontal, 24).padding(.vertical, 40)
            .frame(maxWidth: .infinity)
        }
        .onAppear(perform: refresh)
    }

    private func row(title: String, subtitle: String, remove: String?, open: @escaping () -> Void) -> some View {
        HStack(spacing: 8) {
            Button(action: open) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).fontWeight(.semibold)
                    Text(subtitle).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                }
                .frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Open \(title)")
            if let remove {
                Button { library.recents.remove(remove); refresh() } label: { Image(systemName: "trash") }
                    .buttonStyle(.borderless).help("Remove from this list (the project stays on disk)")
                    .accessibilityLabel("Remove \(title) from recent projects")
            }
        }
        .padding(.horizontal, 14).padding(.vertical, 10)
        .background(RoundedRectangle(cornerRadius: 10).fill(.quaternary.opacity(0.5)))
    }

    private func refresh() { recent = library.recents.items() }

    private func newProject() {
        let panel = NSSavePanel()
        panel.title = "Where should the project be saved?"
        panel.prompt = "Create"
        panel.nameFieldStringValue = "Untitled"
        panel.allowedContentTypes = [projectType]
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            // the panel has confirmed an overwrite when the file is there; a new project replaces an empty one only
            if FileManager.default.fileExists(atPath: url.path), (try? FileManager.default.attributesOfItem(atPath: url.path)[.size] as? Int) == 0 {
                try? FileManager.default.removeItem(at: url)
            }
            let project = try Project.create(url)
            Task { await library.open(project) }
        } catch { library.projectProblem = error.localizedDescription }
    }

    private func openProject() {
        let panel = NSOpenPanel()
        panel.title = "Open a project"
        panel.allowedContentTypes = [projectType]
        panel.allowsMultipleSelection = false
        guard panel.runModal() == .OK, let url = panel.url else { return }
        Task { await library.openFile(url); refresh() }
    }
}

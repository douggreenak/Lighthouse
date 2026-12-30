import LighthouseCore
import SwiftUI
import UniformTypeIdentifiers

/// Photos on paper and on the web: a PDF of print layouts, which Preview prints, or a folder holding a web gallery.
struct LayoutSheet: View {
    @Environment(LibraryModel.self) private var library
    let request: Request
    @State private var layout = "full"
    @State private var paper = "letter"
    @State private var title = ""
    @State private var captions = false
    @State private var making = false

    struct Request: Identifiable {
        let id = UUID()
        var web: Bool
        var imgids: [Int]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(request.web ? "Web gallery" : "Print layouts").font(.title2.weight(.semibold))
            Text("\(request.imgids.count) photo\(request.imgids.count == 1 ? "" : "s")").foregroundStyle(.secondary)
            if request.web {
                TextField("Title", text: $title)
                Toggle("Show file names", isOn: $captions)
            } else {
                Picker("Layout", selection: $layout) {
                    Text("One a page").tag("full")
                    Text("Two a page").tag("two")
                    Text("Four a page").tag("four")
                    Text("Nine a page").tag("nine")
                    Text("Contact sheet (20 a page)").tag("contact")
                    Text("Picture package (nine of each)").tag("package")
                }
                Picker("Paper", selection: $paper) {
                    Text("Letter").tag("letter")
                    Text("A4").tag("a4")
                    Text("4 × 6 in").tag("4x6")
                    Text("5 × 7 in").tag("5x7")
                    Text("8 × 10 in").tag("8x10")
                    Text("11 × 17 in").tag("11x17")
                }
                Toggle("File names under the photos", isOn: $captions)
            }
            HStack {
                if making { ProgressView().controlSize(.small) }
                Spacer()
                Button("Cancel") { library.layoutRequest = nil }.keyboardShortcut(.cancelAction)
                Button(request.web ? "Choose a Folder…" : "Save as PDF…") { choose() }
                    .keyboardShortcut(.defaultAction).disabled(making)
            }
        }
        .padding(20)
        .frame(width: 400)
    }

    private func choose() {
        if request.web {
            let panel = NSOpenPanel()
            panel.canChooseDirectories = true
            panel.canChooseFiles = false
            panel.canCreateDirectories = true
            panel.message = "An empty folder for the gallery"
            guard panel.runModal() == .OK, let folder = panel.url else { return }
            make("make_gallery", ["imgids": request.imgids, "folder": folder.path, "title": title, "captions": captions],
                 result: folder.appendingPathComponent("index.html"))
        } else {
            let panel = NSSavePanel()
            panel.allowedContentTypes = [.pdf]
            panel.nameFieldStringValue = "Photos.pdf"
            guard panel.runModal() == .OK, let file = panel.url else { return }
            make("make_pages", ["imgids": request.imgids, "path": file.path, "layout": layout, "paper": paper, "captions": captions],
                 result: file)
        }
    }

    private func make(_ tool: String, _ args: [String: Any], result: URL) {
        guard let engine = library.engine else { return }
        making = true
        Task {
            do {
                let r = try await engine.call(tool, args)
                if r.isError { library.message = "Could not make it: \(r.text)" } else { NSWorkspace.shared.open(result) }
            } catch {
                library.message = "Could not make it: \(error.localizedDescription)"
            }
            library.layoutRequest = nil
        }
    }
}

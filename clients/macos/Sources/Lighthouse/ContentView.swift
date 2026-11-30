import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @Environment(LibraryModel.self) private var library
    @State private var opened: Photo?
    @State private var selection = Set<Int>()
    @State private var anchor: Int?          // where a shift-click range starts
    @State private var importing = false
    /// what the open sheet exports; carried in the item so the sheet cannot show a stale list
    @State private var exportRequest: ExportRequest?

    var body: some View {
        @Bindable var library = library
        Group {
            if let err = library.startupError {
                ContentUnavailableView {
                    Label("Lighthouse could not start its engine", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(err)
                } actions: {
                    Button("Quit") { NSApp.terminate(nil) }
                }
            } else {
                NavigationSplitView {
                    sidebar
                } detail: {
                    NavigationStack {
                        grid
                            .navigationDestination(item: $opened) { photo in
                                if let engine = library.engine {
                                    EditorView(photo: photo, engine: engine,
                                               onExport: { exportRequest = ExportRequest(photos: [photo]) },
                                               onClose: { opened = nil },
                                               onNeighbor: { openNeighbor(of: photo, $0) })
                                        .id(photo.id)   // a new photo is a new editor
                                }
                            }
                    }
                }
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.folder]) { result in
            if case .success(let url) = result {
                Task {
                    _ = url.startAccessingSecurityScopedResource()
                    await library.importFolder(url)
                    url.stopAccessingSecurityScopedResource()
                }
            }
        }
        .sheet(item: $exportRequest) { ExportSheet(photos: $0.photos) }
        .alert("Something went wrong", isPresented: Binding(get: { library.alert != nil },
                                                           set: { if !$0 { library.alert = nil } })) {
            Button("OK") { library.alert = nil }
        } message: { Text(library.alert ?? "") }
        .onReceive(NotificationCenter.default.publisher(for: .importFolder)) { _ in importing = true }
        .onReceive(NotificationCenter.default.publisher(for: .exportSelection)) { _ in
            if library.photos.isEmpty == false { exportRequest = ExportRequest(photos: exportTargets) }
        }
        .onReceive(NotificationCenter.default.publisher(for: .selectAll)) { _ in
            guard opened == nil else { return }
            selection = Set(library.photos.map(\.id))
        }
        .overlay(alignment: .bottom) { toast }
    }

    /// The selection, or every photo when nothing is selected.
    private var exportTargets: [Photo] {
        if let opened { return [opened] }
        let picked = library.photos.filter { selection.contains($0.id) }
        return picked.isEmpty ? library.photos : picked
    }

    private func openNeighbor(of photo: Photo, _ delta: Int) {
        guard let i = library.photos.firstIndex(of: photo) else { return }
        let j = i + delta
        if library.photos.indices.contains(j) { opened = library.photos[j] }
    }

    private func click(_ photo: Photo) {
        let flags = NSEvent.modifierFlags
        if flags.contains(.shift), let anchor,
           let a = library.photos.firstIndex(where: { $0.id == anchor }),
           let b = library.photos.firstIndex(of: photo) {
            selection = Set(library.photos[min(a, b)...max(a, b)].map(\.id))
        } else if flags.contains(.command) {
            if selection.contains(photo.id) { selection.remove(photo.id) } else { selection.insert(photo.id) }
            anchor = photo.id
        } else {
            selection = [photo.id]
            anchor = photo.id
        }
    }

    private var sidebar: some View {
        @Bindable var library = library
        return List(selection: $library.selectedRoll) {
            Label("All Photos", systemImage: "photo.on.rectangle")
                .tag(FilmRoll?.none)
            Section("Folders") {
                ForEach(library.rolls) { roll in
                    Label(roll.name, systemImage: "folder").badge(roll.images)
                        .tag(Optional(roll))
                }
            }
        }
        .navigationSplitViewColumnWidth(min: 180, ideal: 220)
        .onChange(of: library.selectedRoll) { Task { await library.reload() } }
    }

    private var grid: some View {
        let n = library.photos.count
        return ScrollView {
            if library.photos.isEmpty {
                ContentUnavailableView("No photos yet", systemImage: "photo",
                                       description: Text("Import a folder of photos to get started."))
                    .padding(.top, 80)
            } else {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 170, maximum: 260), spacing: 12)], spacing: 12) {
                    ForEach(library.photos) { photo in
                        PhotoCell(photo: photo, selected: selection.contains(photo.id))
                            .onTapGesture(count: 2) { opened = photo }
                            .onTapGesture { click(photo) }
                    }
                }
                .padding(16)
            }
        }
        .navigationTitle(library.selectedRoll?.name ?? "All Photos")
        .navigationSubtitle(library.importing ? "Importing…" : "\(n) photo\(n == 1 ? "" : "s")")
        .toolbar {
            ToolbarItemGroup {
                Button { importing = true } label: { Label("Import", systemImage: "square.and.arrow.down") }
                    .help("Add photos from a folder")
                Button { exportRequest = ExportRequest(photos: exportTargets) } label: { Label("Export", systemImage: "square.and.arrow.up") }
                    .help("Export the selected photos (or all)")
                    .disabled(library.photos.isEmpty)
            }
        }
    }

    @ViewBuilder private var toast: some View {
        if let m = library.message {
            Text(m).padding(.horizontal, 16).padding(.vertical, 10)
                .lighthouseGlass(cornerRadius: 20)
                .padding(.bottom, 20)
                .task(id: m) {
                    try? await Task.sleep(for: .seconds(4))
                    if library.message == m { library.message = nil }
                }
                .transition(.move(edge: .bottom).combined(with: .opacity))
        }
    }
}

struct ExportRequest: Identifiable {
    let id = UUID()
    let photos: [Photo]
}

struct PhotoCell: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo
    let selected: Bool

    var body: some View {
        ZStack(alignment: .bottom) {
            Rectangle().fill(.quaternary)
            if let img = photo.thumbnail {
                Image(nsImage: img).resizable().aspectRatio(contentMode: .fit)
            }
            HStack(spacing: 6) {
                Text(ratingText)
                    .font(.caption2)
                Spacer()
                ForEach(photo.labels, id: \.self) { Circle().fill(labelColor($0)).frame(width: 9, height: 9) }
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 8).padding(.vertical, 4)
            .background(.black.opacity(0.55))
        }
        .frame(height: 150)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.accentColor, lineWidth: selected ? 3 : 0))
        .onAppear { library.loader.want(photo) }
        .onDisappear { library.loader.unwant(photo) }
    }

    private var ratingText: String {
        photo.rejected ? "rejected"
            : String(repeating: "★", count: min(photo.rating, 5)) + String(repeating: "☆", count: 5 - min(photo.rating, 5))
    }

    private func labelColor(_ name: String) -> Color {
        switch name {
        case "red": return .red
        case "yellow": return .yellow
        case "green": return .green
        case "blue": return .blue
        case "purple": return .purple
        default: return .gray
        }
    }
}

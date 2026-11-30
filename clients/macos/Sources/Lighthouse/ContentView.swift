import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @Environment(LibraryModel.self) private var library
    @State private var opened: Photo?
    @State private var selection = Set<Int>()
    @State private var importing = false
    @State private var exporting = false

    var body: some View {
        @Bindable var library = library
        Group {
            if let err = library.startupError {
                ContentUnavailableView("Lighthouse could not start its engine",
                                       systemImage: "exclamationmark.triangle",
                                       description: Text(err))
            } else {
                NavigationSplitView {
                    sidebar
                } detail: {
                    NavigationStack {
                        grid
                            .navigationDestination(item: $opened) { photo in
                                if let engine = library.engine {
                                    EditorView(photo: photo, engine: engine, onExport: { exporting = true })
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
        .sheet(isPresented: $exporting) { ExportSheet(photos: exportTargets) }
        .onReceive(NotificationCenter.default.publisher(for: .importFolder)) { _ in importing = true }
        .onReceive(NotificationCenter.default.publisher(for: .exportSelection)) { _ in exporting = true }
        .overlay(alignment: .bottom) { toast }
    }

    private var exportTargets: [Photo] {
        if let opened { return [opened] }
        let picked = library.photos.filter { selection.contains($0.id) }
        return picked.isEmpty ? library.photos : picked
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
        ScrollView {
            if library.photos.isEmpty {
                ContentUnavailableView("No photos yet", systemImage: "photo",
                                       description: Text("Import a folder of photos to get started."))
                    .padding(.top, 80)
            } else {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 170, maximum: 260), spacing: 12)], spacing: 12) {
                    ForEach(library.photos) { photo in
                        PhotoCell(photo: photo, selected: selection.contains(photo.id))
                            .onTapGesture(count: 2) { opened = photo }
                            .onTapGesture {
                                if NSEvent.modifierFlags.contains(.command) {
                                    if selection.contains(photo.id) { selection.remove(photo.id) }
                                    else { selection.insert(photo.id) }
                                } else { selection = [photo.id] }
                            }
                    }
                }
                .padding(16)
            }
        }
        .navigationTitle(library.selectedRoll?.name ?? "All Photos")
        .navigationSubtitle("\(library.photos.count) photos")
        .toolbar {
            ToolbarItemGroup {
                Button { importing = true } label: { Label("Import", systemImage: "square.and.arrow.down") }
                Button { exporting = true } label: { Label("Export", systemImage: "square.and.arrow.up") }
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
                Text(String(repeating: "★", count: max(photo.rating, 0))
                     + String(repeating: "☆", count: 5 - max(photo.rating, 0)))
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
        .task(id: photo.id) { await library.loadThumbnail(photo) }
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

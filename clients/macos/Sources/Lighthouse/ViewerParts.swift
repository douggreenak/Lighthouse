import LighthouseCore
import SwiftUI
import UniformTypeIdentifiers

/// Stars, reject and color labels for one photo (used under the picture).
struct RatingBar: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo

    var body: some View {
        HStack(spacing: 14) {
            HStack(spacing: 2) {
                ForEach(1...5, id: \.self) { n in
                    Button {
                        library.setRating(n == photo.rating && !photo.rejected ? 0 : n, for: [photo])
                    } label: {
                        Image(systemName: n <= photo.rating && !photo.rejected ? "star.fill" : "star")
                            .foregroundStyle(photo.rejected ? Color.secondary : Color.yellow)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Rate \(n) star\(n == 1 ? "" : "s")")
                }
            }
            Button { library.toggleReject(for: [photo]) } label: {
                Image(systemName: photo.rejected ? "flag.slash.fill" : "flag.slash")
                    .foregroundStyle(photo.rejected ? Color.red : Color.secondary)
            }
            .buttonStyle(.plain).help(photo.rejected ? "Remove the reject (X)" : "Reject (X)")
            .accessibilityLabel(photo.rejected ? "Remove the reject" : "Reject")
            HStack(spacing: 6) {
                ForEach(labelColors, id: \.self) { c in
                    Button { library.toggleLabel(c, for: [photo]) } label: {
                        Circle().fill(labelColor(c)).frame(width: 12, height: 12)
                            .overlay(Circle().strokeBorder(.primary.opacity(photo.labels.contains(c) ? 0.9 : 0), lineWidth: 2))
                            .opacity(photo.labels.contains(c) ? 1 : 0.45)
                    }
                    .buttonStyle(.plain).help("\(c.capitalized) label")
                }
            }
        }
        .padding(.horizontal, 14).padding(.vertical, 7)
        .lighthouseGlass(cornerRadius: 16)
    }
}

func labelColor(_ name: String) -> Color {
    switch name {
    case "red": return .red
    case "yellow": return .yellow
    case "green": return .green
    case "blue": return .blue
    case "purple": return .purple
    default: return .gray
    }
}

/// The photos of the grid as a strip, to move between them without leaving the viewer.
struct Filmstrip: View {
    @Environment(LibraryModel.self) private var library
    let current: Photo
    let onOpen: (Photo) -> Void

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                LazyHStack(spacing: 6) {
                    ForEach(library.photos) { photo in
                        FilmstripCell(photo: photo, isCurrent: photo.id == current.id)
                            .onTapGesture { onOpen(photo) }
                            .id(photo.id)
                    }
                }
                .padding(.horizontal, 12).padding(.vertical, 8)
            }
            .onAppear { proxy.scrollTo(current.id, anchor: .center) }
            .onChange(of: current.id) { withAnimation { proxy.scrollTo(current.id, anchor: .center) } }
        }
        .frame(height: 78)
        .background(.bar)
    }
}

struct FilmstripCell: View {
    @Environment(LibraryModel.self) private var library
    let photo: Photo
    let isCurrent: Bool

    var body: some View {
        ZStack {
            Rectangle().fill(.quaternary)
            if let img = photo.thumbnail { Image(nsImage: img).resizable().aspectRatio(contentMode: .fill).accessibilityLabel(photo.name) }
        }
        .frame(width: 78, height: 60)
        .clipShape(RoundedRectangle(cornerRadius: 5))
        .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(Color.accentColor, lineWidth: isCurrent ? 3 : 0))
        .opacity(photo.rejected ? 0.4 : 1)
        .onAppear { library.loader.want(photo) }
        .onDisappear { library.loader.unwant(photo) }
    }
}

/// Browse, apply, save and import presets (darktable styles).
struct PresetsView: View {
    @Environment(LibraryModel.self) private var library
    let onApply: (Preset) async -> Void
    let onSave: ((String) async -> Bool)?
    @State private var query = ""
    @State private var naming = false
    @State private var newName = ""
    @State private var importing = false

    private var shown: [Preset] {
        let q = query.trimmingCharacters(in: .whitespaces)
        return library.presets.filter {
            q.isEmpty || $0.title.localizedCaseInsensitiveContains(q) || $0.group.localizedCaseInsensitiveContains(q)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            TextField("Search presets", text: $query).textFieldStyle(.roundedBorder).padding(10)
            List {
                let mine = shown.filter { !$0.isBuiltIn }
                if !mine.isEmpty {
                    Section("My presets") { ForEach(mine) { row($0) } }
                }
                let builtIn = shown.filter(\.isBuiltIn)
                let groups = Dictionary(grouping: builtIn, by: \.group)
                ForEach(groups.keys.sorted(), id: \.self) { g in
                    Section(g.isEmpty ? "Built in" : g) {
                        // the built-in camera styles run to hundreds; show the first few until searched
                        ForEach(Array(groups[g]!.prefix(query.isEmpty ? 40 : 400))) { row($0) }
                    }
                }
                if shown.isEmpty { Text("No presets").foregroundStyle(.secondary) }
            }
            .listStyle(.plain)
            Divider()
            HStack {
                if onSave != nil {
                    Button("Save current…") { newName = ""; naming = true }
                }
                Button("Import…") { importing = true }
                Spacer()
                Text("\(library.presets.count) presets").font(.caption).foregroundStyle(.secondary)
            }
            .padding(10)
        }
        .frame(width: 340, height: 440)
        .alert("Save preset", isPresented: $naming) {
            TextField("Name", text: $newName)
            Button("Save") {
                let n = newName.trimmingCharacters(in: .whitespaces)
                if !n.isEmpty, let onSave { Task { _ = await onSave(n) } }
            }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Saves the edits of this photo as a preset you can apply to others.") }
        .fileImporter(isPresented: $importing,
                      allowedContentTypes: [UTType(filenameExtension: "dtstyle") ?? .xml, .xml]) { result in
            if case .success(let url) = result { Task { await library.importPreset(url) } }
        }
    }

    private func row(_ p: Preset) -> some View {
        Button { Task { await onApply(p) } } label: {
            Text(p.title).frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

extension ReleaseInfo: Identifiable { var id: String { tag } }

/// A newer release is available: show what is new, download it here, restart into it.
struct UpdateSheet: View {
    @Environment(LibraryModel.self) private var library
    let release: ReleaseInfo

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Lighthouse \(release.version.map(String.init).joined(separator: ".")) is available").font(.title3.bold())
            Text("You have \(lighthouseVersion). The update is \(release.size / 1_048_576) MB and is checked against GitHub's checksum before it is installed. Your photos and library are not touched.")
                .foregroundStyle(.secondary)
            ScrollView { Text(release.notes).frame(maxWidth: .infinity, alignment: .leading) }
                .frame(height: 160)
            if let p = library.updateProgress {
                ProgressView(value: p) { Text("Downloading…") }
            }
            HStack {
                Spacer()
                Button(library.updateProgress == nil ? "Later" : "Cancel") { library.cancelUpdate() }
                    .keyboardShortcut(.cancelAction)
                Button("Update and Restart") { library.installUpdate() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(library.updateProgress != nil)
            }
        }
        .padding(20)
        .frame(width: 460)
    }
}

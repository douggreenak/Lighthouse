import LighthouseCore
import SwiftUI

/// Faces found on this computer, grouped by who they look like. A name given to a group becomes the keyword
/// people|name on its photos, so a person's photos are found the same way as anything else.
struct PeopleSheet: View {
    @Environment(LibraryModel.self) private var library
    @State private var groups: [Person]?
    @State private var said = "Looking for faces…"
    @State private var progress: Double?
    @State private var offer = false      // the models have to be downloaded first

    struct Person: Identifiable {
        var id: Int { faces.first ?? 0 }
        var name: String
        var faces: [Int]
        var photos: Int
        var thumbs: [Data]
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("People").font(.title2.weight(.semibold))
                Spacer()
                Button("Done") { library.showPeople = false }.keyboardShortcut(.cancelAction)
            }
            .padding(16)
            if let groups, !groups.isEmpty {
                List(groups.prefix(200)) { person in
                    PersonRow(person: person, onName: { name in Task { await setName(person, name) } }, onShow: { show(person) })
                }
            } else {
                VStack(spacing: 14) {
                    Text(groups == nil ? said : "No faces were found in these photos.").multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    if let progress { ProgressView(value: progress) }
                    if offer { Button("Download") { offer = false; Task { await look(download: true) } }.buttonStyle(.borderedProminent) }
                }
                .padding(32)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .frame(width: 540, height: 580)
        .task { await look() }      // cancelled when the sheet closes, which ends the looking
    }

    private func ask(_ args: [String: Any]) async throws -> Any {
        guard let engine = library.engine else { throw Problem(text: "no project is open") }
        let r = try await engine.call("faces", args)
        guard !r.isError else { throw Problem(text: r.text) }
        return try r.decodeJSON()
    }

    private func look(download: Bool = false) async {
        said = download ? "Downloading the face models…" : "Looking for faces…"
        progress = nil
        do {
            if download {
                _ = try await ask(["action": "download"])
                said = "Looking for faces…"
            } else if (try await ask(["action": "status"]) as? [String: Any])?["ready"] as? Bool != true {
                said = "Lighthouse can find the faces in your photos and group them by person. This happens on this computer: nothing is sent anywhere. It needs two small models (37 MB), downloaded once."
                offer = true
                return
            }
            guard let engine = library.engine else { return }
            let all = try await engine.call("list_images")
            let ids = ((try all.decodeJSON()) as? [[String: Any]] ?? []).compactMap { $0["imgid"] as? Int }
            for start in stride(from: 0, to: ids.count, by: 4) {        // a few at a time: thumbnails are served in between
                if Task.isCancelled { return }
                said = "Looking for faces: \(start) of \(ids.count) photos"
                progress = Double(start) / Double(ids.count)
                _ = try await ask(["action": "scan", "imgids": Array(ids[start..<min(start + 4, ids.count)])])
            }
            try await read()
        } catch {
            progress = nil
            said = "Could not look for faces: \((error as? Problem)?.text ?? error.localizedDescription)"
        }
    }

    private func read() async throws {
        let found = try await ask(["action": "groups"]) as? [[String: Any]] ?? []
        groups = found.map { g in
            let faces = g["faces"] as? [[String: Any]] ?? []
            return Person(name: g["name"] as? String ?? "", faces: faces.compactMap { $0["face"] as? Int },
                          photos: Set(faces.compactMap { $0["imgid"] as? Int }).count,
                          thumbs: faces.compactMap { ($0["thumb"] as? String).flatMap { Data(base64Encoded: $0) } })
        }
    }

    private func setName(_ person: Person, _ name: String) async {
        do {
            _ = try await ask(["action": "name", "faces": person.faces, "name": name.trimmingCharacters(in: .whitespaces)])
            try await read()
            await library.reload()
        } catch {
            library.message = "Could not save the name: \((error as? Problem)?.text ?? error.localizedDescription)"
        }
    }

    private func show(_ person: Person) {
        library.showPeople = false
        library.selectedRoll = nil
        library.selectedTag = "people|" + person.name
        Task { await library.reload() }
    }

    private struct Problem: Error { let text: String }

    private struct PersonRow: View {
        let person: Person
        var onName: (String) -> Void
        var onShow: () -> Void
        @State private var name = ""

        var body: some View {
            HStack(spacing: 10) {
                HStack(spacing: 4) {
                    ForEach(Array(person.thumbs.prefix(3).enumerated()), id: \.offset) { _, data in
                        if let image = NSImage(data: data) { Image(nsImage: image).resizable().frame(width: 52, height: 52).clipShape(.rect(cornerRadius: 6)) }
                    }
                }
                .frame(width: 168, alignment: .leading)
                VStack(alignment: .leading, spacing: 3) {
                    TextField("Who is this?", text: $name).textFieldStyle(.roundedBorder).onSubmit { onName(name) }
                        .accessibilityLabel("Name of this person")
                    Text("\(person.photos) photo\(person.photos == 1 ? "" : "s")").font(.caption).foregroundStyle(.secondary)
                }
                Button("Show", action: onShow).disabled(person.name.isEmpty)
                    .help(person.name.isEmpty ? "Give a name first" : "Show this person's photos")
            }
            .padding(.vertical, 4)
            .onAppear { name = person.name }
            .onChange(of: person.name) { name = person.name }
        }
    }
}

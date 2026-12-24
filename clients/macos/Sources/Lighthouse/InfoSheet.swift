import SwiftUI

/// The photos and what they share, as get_info gave it.
struct InfoRequest: Identifiable {
    let id = UUID()
    let ids: [Int]
    let fields: [String: String]
    let keywords: [String]
    let mixed: [String]
}

extension LibraryModel {
    func askInfo() {
        let ids = contextPhotos.map(\.id)
        guard let engine, !ids.isEmpty else { message = "Select photos first"; return }
        Task {
            guard let r = try? await engine.call("get_info", ["imgids": ids]), !r.isError,
                  let json = try? r.decodeJSON() as? [String: Any] else { message = "Could not read the information"; return }
            var fields: [String: String] = [:]
            for key in ["title", "caption", "creator", "copyright"] { fields[key] = json[key] as? String ?? "" }
            infoRequest = InfoRequest(ids: ids, fields: fields, keywords: json["keywords"] as? [String] ?? [],
                                      mixed: json["mixed"] as? [String] ?? [])
        }
    }

    func saveInfo(_ request: InfoRequest, fields: [String: String], keywords: [String]) async {
        guard let engine else { return }
        let changed = fields.filter { $0.value != request.fields[$0.key] }
        let add = keywords.filter { !request.keywords.contains($0) }
        let remove = request.keywords.filter { !keywords.contains($0) }
        if changed.isEmpty && add.isEmpty && remove.isEmpty { return }
        for key in ["creator", "copyright"] {      // remembered, so they are typed once
            if let own = changed[key], !own.isEmpty { UserDefaults.standard.set(own, forKey: "owner." + key) }
        }
        var failed: String?
        if !changed.isEmpty {
            var args: [String: Any] = changed
            args["imgids"] = request.ids
            if let r = try? await engine.call("set_info", args), r.isError { failed = r.text }
        }
        for (tags, off) in [(add, false), (remove, true)] where !tags.isEmpty {
            if let r = try? await engine.call("tag_images", ["imgids": request.ids, "tags": tags, "remove": off]), r.isError { failed = r.text }
        }
        message = failed ?? "Saved"
        await reload()
    }
}

struct InfoSheet: View {
    @Environment(LibraryModel.self) private var library
    @Environment(\.dismiss) private var dismiss
    let request: InfoRequest
    @State private var fields: [String: String] = [:]
    @State private var keywords = ""

    var body: some View {
        Form {
            if request.ids.count > 1 {
                Text("\(request.ids.count) photos: a field you leave alone stays as each photo has it, and only the keywords they all share are listed.")
                    .foregroundStyle(.secondary)
            }
            ForEach([("title", "Title"), ("caption", "Caption"), ("creator", "Creator"), ("copyright", "Copyright")], id: \.0) { key, title in
                TextField(title, text: Binding(get: { fields[key] ?? "" }, set: { fields[key] = $0 }),
                          prompt: Text(request.mixed.contains(key) ? "differs between photos" : ""))
            }
            if ["creator", "copyright"].contains(where: { UserDefaults.standard.string(forKey: "owner." + $0) != nil }) {
                Button("Fill in my creator and copyright") {
                    for key in ["creator", "copyright"] { if let own = UserDefaults.standard.string(forKey: "owner." + key) { fields[key] = own } }
                }.buttonStyle(.link)
            }
            TextField("Keywords", text: $keywords, prompt: Text("separated by commas"))
        }
        .formStyle(.grouped)
        .frame(width: 460)
        .onAppear { fields = request.fields; keywords = request.keywords.joined(separator: ", ") }
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button("Save") {
                    let words = keywords.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
                    let values = fields.mapValues { $0.trimmingCharacters(in: .whitespaces) }
                    Task { await library.saveInfo(request, fields: values, keywords: Array(NSOrderedSet(array: words)) as? [String] ?? words) }
                    dismiss()
                }
            }
        }
        .padding(.bottom, 8)
    }
}

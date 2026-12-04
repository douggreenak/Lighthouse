import LighthouseCore
import SwiftUI

/// A few photos side by side, to choose between them. Click one (or use the arrow keys) to make it
/// current, then rate, reject or label it as in the grid; Delete drops it from the survey.
struct SurveyView: View {
    @Environment(LibraryModel.self) private var library
    @State var photos: [Photo]
    @State private var current = 0
    @State private var images: [Int: NSImage] = [:]
    @FocusState private var focused: Bool
    let onClose: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Click a photo, then 1–5 rate, X reject, 6–9 label, Delete drops it, Esc closes")
                    .font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Done", action: onClose).keyboardShortcut(.cancelAction)
            }.padding(8)
            HStack(spacing: 8) {
                ForEach(Array(photos.enumerated()), id: \.element.id) { i, photo in
                    VStack(alignment: .leading, spacing: 4) {
                        ZStack {
                            Color.black.opacity(0.15)
                            if let img = images[photo.id] {
                                Image(nsImage: img).resizable().scaledToFit()
                            } else { ProgressView() }
                        }
                        Text("\(photo.name)   \(caption(photo))").font(.callout).lineLimit(1)
                    }
                    .padding(6)
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(i == current ? Color.accentColor : .clear, lineWidth: 3))
                    .contentShape(Rectangle())
                    .onTapGesture { current = i }
                    .task(id: photo.id) { await load(photo) }
                }
            }.padding([.horizontal, .bottom], 8)
        }
        .frame(minWidth: 900, minHeight: 520)
        .focusable()
        .focused($focused)
        .onAppear { focused = true }
        .onKeyPress(phases: .down) { press in handle(press) }
    }

    private func caption(_ p: Photo) -> String {
        p.rejected ? "rejected" : String(repeating: "★", count: max(p.rating, 0)) + String(repeating: "☆", count: 5 - max(p.rating, 0))
    }

    private func load(_ photo: Photo) async {
        guard images[photo.id] == nil, let engine = library.engine,
              let r = try? await engine.call("preview", ["imgid": photo.id, "size": 900]),
              let data = r.imageData, let img = NSImage(data: data) else { return }
        images[photo.id] = img
    }

    private func handle(_ press: KeyPress) -> KeyPress.Result {
        switch press.key {
        case .leftArrow: current = max(current - 1, 0); return .handled
        case .rightArrow: current = min(current + 1, photos.count - 1); return .handled
        case .escape: onClose(); return .handled
        case .delete, .deleteForward:
            if photos.count > 1 { photos.remove(at: current); current = min(current, photos.count - 1) } else { onClose() }
            return .handled
        default: break
        }
        guard press.modifiers.isEmpty, photos.indices.contains(current) else { return .ignored }
        return library.handleRatingKey(press.characters, for: [photos[current]]) ? .handled : .ignored
    }
}

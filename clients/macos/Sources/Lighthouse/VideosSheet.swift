import LighthouseCore
import QuickLookThumbnailing
import SwiftUI

/// The video files beside the project's photos, played by the Mac's own player. They are never developed.
struct VideosSheet: View {
    @Environment(LibraryModel.self) private var library
    @State private var videos: [Video]?
    @State private var said = "Looking for videos…"

    struct Video: Identifiable {
        var id: String { path }
        var path: String
        var size: Int
        var modified: Date
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Videos").font(.title2.weight(.semibold))
                Spacer()
                Button("Done") { library.showVideos = false }.keyboardShortcut(.cancelAction)
            }
            .padding(16)
            if let videos, !videos.isEmpty {
                List(videos.prefix(500)) { VideoRow(video: $0) }
            } else {
                Text(videos == nil ? said : "No videos were found. Videos in the folders of your photos are listed here, and \u{201c}Import with copy\u{201d} brings them over from a card.")
                    .multilineTextAlignment(.center).padding(32).frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .frame(width: 560, height: 560)
        .task { await look() }
    }

    private func look() async {
        guard let engine = library.engine else { return }
        do {
            let r = try await engine.call("list_videos")
            guard !r.isError, let found = try r.decodeJSON() as? [[String: Any]] else { said = "Could not look for videos: \(r.text)"; return }
            videos = found.compactMap { v in
                guard let path = v["path"] as? String else { return nil }
                return Video(path: path, size: v["size"] as? Int ?? 0,
                             modified: Date(timeIntervalSince1970: (v["modified"] as? Double) ?? 0))
            }.sorted { $0.modified > $1.modified }
        } catch {
            said = "Could not look for videos: \(error.localizedDescription)"
        }
    }

    private struct VideoRow: View {
        let video: Video
        @State private var picture: NSImage?

        var body: some View {
            let url = URL(fileURLWithPath: video.path)
            HStack(spacing: 10) {
                Group {
                    if let picture { Image(nsImage: picture).resizable().scaledToFit() }
                    else { Image(systemName: "film").font(.title2).foregroundStyle(.secondary) }
                }
                .frame(width: 80, height: 48)
                VStack(alignment: .leading, spacing: 2) {
                    Text(url.lastPathComponent).lineLimit(1)
                    Text("\(video.modified.formatted(date: .abbreviated, time: .omitted)) · \(ByteCountFormatter.string(fromByteCount: Int64(video.size), countStyle: .file)) · \(url.deletingLastPathComponent().lastPathComponent)")
                        .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([url]) }
                Button("Play") { NSWorkspace.shared.open(url) }
            }
            .task {
                let request = QLThumbnailGenerator.Request(fileAt: url, size: CGSize(width: 160, height: 96), scale: 2, representationTypes: .thumbnail)
                picture = try? await QLThumbnailGenerator.shared.generateBestRepresentation(for: request).nsImage
            }
        }
    }
}

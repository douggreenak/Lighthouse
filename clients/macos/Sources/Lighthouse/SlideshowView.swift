import LighthouseCore
import SwiftUI

/// The chosen photos full screen, one after another. Space plays and pauses, the arrow keys move,
/// + and - change the speed, Escape leaves.
struct SlideshowView: View {
    let engine: Engine?
    @State var show: SlideshowState<Photo>
    @State private var images: [Int: NSImage] = [:]
    @FocusState private var focused: Bool
    let onClose: () -> Void

    var body: some View {
        ZStack(alignment: .bottom) {
            Color.black
            if let photo = show.current, let img = images[photo.id] {
                Image(nsImage: img).resizable().scaledToFit().accessibilityLabel(photo.name)
            } else {
                ProgressView().controlSize(.large)
            }
            HStack {
                Text("\(show.current?.name ?? "")   \(show.position)" + (show.playing ? "" : "   (paused)"))
                Spacer()
                Text("Space play/pause   ← → move   + − speed   Esc leave")
            }
            .font(.callout).foregroundStyle(.white.opacity(0.85))
            .padding(.horizontal, 14).padding(.vertical, 6)
            .background(.black.opacity(0.45), in: Capsule())
            .padding(16)
        }
        .ignoresSafeArea()
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onAppear { focused = true }
        .onKeyPress(phases: .down) { handle($0) }
        .onTapGesture { advance() }
        .task(id: show.index) { await fetch() }
        // restarts whenever the photo, the speed or play/pause changes
        .task(id: "\(show.index)-\(show.playing)-\(show.interval)") {
            guard show.playing else { return }
            try? await Task.sleep(nanoseconds: UInt64(show.interval) * 1_000_000_000)
            if !Task.isCancelled { advance() }
        }
    }

    private func advance() { show.next() }

    private func fetch() async {
        for photo in [show.current, show.upcoming].compactMap({ $0 }) where images[photo.id] == nil {
            guard let engine, let r = try? await engine.call("preview", forScreen(["imgid": photo.id, "size": 2000, "format": "jpeg"])),
                  let data = r.imageData, let img = NSImage(data: data) else { continue }
            images[photo.id] = img
        }
        let keep = Set([show.current?.id, show.upcoming?.id].compactMap { $0 })
        images = images.filter { keep.contains($0.key) }      // only what is on screen and about to be
    }

    private func handle(_ press: KeyPress) -> KeyPress.Result {
        switch press.key {
        case .escape: onClose()
        case .space: show.toggle()
        case .rightArrow, .downArrow, .pageDown: show.next()
        case .leftArrow, .upArrow, .pageUp: show.prev()
        case "+", "=": show.faster()
        case "-": show.slower()
        default: return .ignored
        }
        return .handled
    }
}

/// Opens the slideshow in its own full-screen window.
@MainActor
enum SlideshowLauncher {
    private static var window: NSWindow?
    /// The slideshow window while one is open (a screenshot of the app takes this one).
    static var current: NSWindow? { window?.isVisible == true ? window : nil }

    static func start(photos: [Photo], engine: Engine?, shuffle: Bool, fullScreen: Bool = true) {
        guard !photos.isEmpty else { return }
        window?.close()
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1100, height: 720),
                         styleMask: [.titled, .closable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        w.title = "Slideshow"
        w.titlebarAppearsTransparent = true
        w.backgroundColor = .black
        w.isReleasedWhenClosed = false
        w.contentView = NSHostingView(rootView: SlideshowView(engine: engine, show: SlideshowState(photos, shuffle: shuffle),
                                                               onClose: { w.close() }))
        w.center()
        w.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        if fullScreen { w.toggleFullScreen(nil) }
        window = w
    }
}

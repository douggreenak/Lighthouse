import AppKit
import LighthouseCore
import SwiftUI

/// A second window with nothing but the photo being worked on, for another display. It follows the open or selected
/// photo and its edits.
struct SecondScreenView: View {
    @Environment(LibraryModel.self) private var library
    @State private var image: NSImage?
    @State private var shown = ""

    var body: some View {
        ZStack {
            Color.black
            if let image { Image(nsImage: image).resizable().scaledToFit().accessibilityLabel("The photo, large") }
        }
        .ignoresSafeArea()
        .task {
            while !Task.isCancelled {
                await look()
                try? await Task.sleep(for: .milliseconds(1200))
            }
        }
    }

    private func look() async {
        guard SecondScreen.isOpen, let engine = library.engine, let photo = library.contextPhotos.first else { return }
        guard let history = try? await engine.call("get_history", ["imgid": photo.id]) else { return }
        let state = "\(photo.id) " + history.text
        guard state != shown,
              let r = try? await engine.call("preview", forScreen(["imgid": photo.id, "size": 2560, "format": "jpeg"])),
              let data = r.imageData, let picture = NSImage(data: data) else { return }
        image = picture
        shown = state
    }
}

@MainActor
enum SecondScreen {
    private static var window: NSWindow?
    static var isOpen: Bool { window?.isVisible == true }

    static func open() {
        if let window, window.isVisible { window.makeKeyAndOrderFront(nil); return }
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 960, height: 640),
                         styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        w.title = "Lighthouse: Second Screen"
        w.isReleasedWhenClosed = false
        w.collectionBehavior = [.fullScreenPrimary]
        w.contentView = NSHostingView(rootView: SecondScreenView().environment(LibraryModel.shared))
        w.center()
        if let other = NSScreen.screens.first(where: { $0 != NSScreen.main }) { w.setFrame(other.visibleFrame, display: false) }
        window = w
        w.makeKeyAndOrderFront(nil)
    }
}

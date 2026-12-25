import AppKit
import SwiftUI

/// Where a zoom is aimed: the part of the photo (0...1 across and down) that stays under `view`, a point of the viewport
/// measured from its top-left corner, or under the middle of the viewport.
struct ZoomAnchor {
    var fx = 0.5
    var fy = 0.5
    var view: CGPoint?
}

/// The photo at its real size in a scroll view. A zoom keeps the point under the pointer where it is, so the picture
/// grows around the cursor and not from its top-left corner; dragging pans it like a hand tool.
struct ZoomedScroll: NSViewRepresentable {
    let model: EditorModel
    let image: NSImage
    let overlay: NSImage?
    let size: CGSize
    let crisp: Bool
    let onDoubleClick: () -> Void

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = true
        scroll.autohidesScrollers = true
        scroll.drawsBackground = false
        scroll.scrollerStyle = .overlay
        let doc = ZoomDoc()
        scroll.documentView = doc
        context.coordinator.scroll = scroll
        context.coordinator.doc = doc
        context.coordinator.watch(scroll, model)
        model.zoomProbe = { [weak coordinator = context.coordinator] p in coordinator?.fraction(at: p) }
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let doc = context.coordinator.doc else { return }
        model.zoomProbe = { [weak coordinator = context.coordinator] p in coordinator?.fraction(at: p) }
        doc.onDoubleClick = onDoubleClick
        let clip = scroll.contentView.bounds.size
        // the photo's own size can become known after the zoom: the middle of the view stays where it was aimed
        if model.zoomAnchor == nil, doc.photoSize != .zero, doc.photoSize != size, let f = context.coordinator.fraction(at: nil) {
            model.zoomAnchor = ZoomAnchor(fx: f.0, fy: f.1)
        }
        doc.photoSize = size
        doc.setImages(image, overlay, crisp: crisp)
        doc.partHidden = model.showBefore || model.tryImage != nil
        doc.frame = NSRect(origin: .zero, size: CGSize(width: max(size.width, clip.width), height: max(size.height, clip.height)))
        doc.needsLayout = true
        if let a = model.zoomAnchor, clip.width > 0, clip.height > 0 {      // a new view is updated once before it has a size
            model.zoomAnchor = nil
            let off = doc.photoOrigin
            let x = off.x + a.fx * size.width - (a.view?.x ?? clip.width / 2)
            let y = off.y + a.fy * size.height - (a.view?.y ?? clip.height / 2)
            let maxX = max(0, doc.frame.width - clip.width), maxY = max(0, doc.frame.height - clip.height)
            scroll.contentView.scroll(to: NSPoint(x: min(max(x, 0), maxX), y: min(max(y, 0), maxY)))
            scroll.reflectScrolledClipView(scroll.contentView)
        }
        context.coordinator.moved()
    }

    static func dismantleNSView(_ scroll: NSScrollView, coordinator: Coordinator) { coordinator.stop() }

    func makeCoordinator() -> Coordinator { Coordinator() }

    final class Coordinator {
        weak var scroll: NSScrollView?
        weak var doc: ZoomDoc?
        private weak var model: EditorModel?
        private var watching: [NSObjectProtocol] = []

        @MainActor func watch(_ scroll: NSScrollView, _ model: EditorModel) {
            self.model = model
            scroll.contentView.postsBoundsChangedNotifications = true
            scroll.contentView.postsFrameChangedNotifications = true
            for name in [NSView.boundsDidChangeNotification, NSView.frameDidChangeNotification] {
                watching.append(NotificationCenter.default.addObserver(forName: name, object: scroll.contentView, queue: .main) { [weak self] _ in
                    MainActor.assumeIsolated { self?.moved() }
                })
            }
            model.partSink = { [weak self] image, place, crisp in self?.doc?.setPart(image, place, crisp: crisp) }
            model.panSink = { [weak self] dx, dy in self?.doc?.pan(dx, dy) }
        }

        func stop() {
            watching.forEach { NotificationCenter.default.removeObserver($0) }
            watching = []
        }

        /// Tell the model where the photo lies in the viewport now. Not at once: a view may be in the middle of its update.
        func moved() {
            DispatchQueue.main.async { [weak self] in
                guard let self, let scroll = self.scroll, let doc = self.doc, let model = self.model else { return }
                if model.zoomAnchor != nil, scroll.contentView.bounds.width > 0, scroll.contentView.bounds.height > 0 { model.zoomAimed += 1; return }      // it has a size now, and is still to be aimed
                let o = scroll.contentView.bounds, off = doc.photoOrigin
                model.zoomMoved(CGRect(x: off.x - o.minX, y: off.y - o.minY, width: doc.photoSize.width, height: doc.photoSize.height),
                                viewport: o.size)
            }
        }

        /// The part of the photo under a point of the viewport (from its top-left corner; none: its middle), 0...1 each way.
        func fraction(at point: CGPoint?) -> (Double, Double)? {
            guard let scroll, let doc, doc.photoSize.width > 0, doc.photoSize.height > 0 else { return nil }
            let o = scroll.contentView.bounds.origin, size = scroll.contentView.bounds.size
            let p = point ?? CGPoint(x: size.width / 2, y: size.height / 2)
            let off = doc.photoOrigin
            let fx = (Double(o.x + p.x) - Double(off.x)) / Double(doc.photoSize.width)
            let fy = (Double(o.y + p.y) - Double(off.y)) / Double(doc.photoSize.height)
            return (min(max(fx, 0), 1), min(max(fy, 0), 1))
        }
    }
}

/// The scrolled content: the photo (and the clipping overlay) drawn by layers, centered while smaller than the window.
final class ZoomDoc: NSView {
    var photoSize = CGSize.zero
    var onDoubleClick: () -> Void = {}
    private let photo = CALayer()
    private let clipping = CALayer()
    private let part = CALayer()            // the part in view at full sharpness, over the picture made for the window
    private var place: [Int] = []
    var partHidden = false { didSet { part.isHidden = partHidden || part.contents == nil } }

    override var isFlipped: Bool { true }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.addSublayer(photo)
        layer?.addSublayer(part)
        part.minificationFilter = .trilinear
        part.isHidden = true
        layer?.addSublayer(clipping)
        photo.magnificationFilter = .linear
        photo.minificationFilter = .trilinear
    }
    required init?(coder: NSCoder) { fatalError() }

    /// Top-left corner of the photo inside the document (it is centered when the document is bigger than it).
    var photoOrigin: CGPoint {
        CGPoint(x: max(0, (bounds.width - photoSize.width) / 2), y: max(0, (bounds.height - photoSize.height) / 2))
    }

    func setImages(_ image: NSImage, _ overlay: NSImage?, crisp: Bool) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        photo.contents = image.cgImage(forProposedRect: nil, context: nil, hints: nil)
        photo.magnificationFilter = crisp ? .nearest : .linear
        clipping.contents = overlay?.cgImage(forProposedRect: nil, context: nil, hints: nil)
        clipping.isHidden = overlay == nil
        CATransaction.commit()
    }

    func setPart(_ image: CGImage?, _ at: [Int], crisp: Bool) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        place = at
        part.contents = image
        part.magnificationFilter = crisp ? .nearest : .linear
        part.isHidden = partHidden || image == nil || at.count != 6
        placePart()
        CATransaction.commit()
    }

    private func placePart() {
        guard place.count == 6, place[4] > 0, place[5] > 0 else { return }
        let o = photoOrigin, screen = window?.backingScaleFactor ?? 2
        var kx = photoSize.width / CGFloat(place[4]), ky = photoSize.height / CGFloat(place[5])
        // at 100% one pixel of the photo lies on one of the screen, or everything is a little soft
        if abs(kx * screen - 1) < 0.004, abs(ky * screen - 1) < 0.004 { kx = 1 / screen; ky = 1 / screen }
        part.frame = CGRect(x: o.x + CGFloat(place[0]) * kx, y: o.y + CGFloat(place[1]) * ky,
                            width: CGFloat(place[2]) * kx, height: CGFloat(place[3]) * ky)
    }

    func pan(_ dx: CGFloat, _ dy: CGFloat) {
        guard let clip = enclosingScrollView?.contentView else { return }
        let maxX = max(0, frame.width - clip.bounds.width), maxY = max(0, frame.height - clip.bounds.height)
        clip.scroll(to: NSPoint(x: min(max(clip.bounds.minX - dx, 0), maxX), y: min(max(clip.bounds.minY - dy, 0), maxY)))
        enclosingScrollView?.reflectScrolledClipView(clip)
    }

    override func layout() {
        super.layout()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        let r = CGRect(origin: photoOrigin, size: photoSize)
        photo.frame = r
        clipping.frame = r
        placePart()
        CATransaction.commit()
    }

    override func mouseDown(with event: NSEvent) {
        if event.clickCount == 2 { onDoubleClick() }
    }

    override func mouseDragged(with event: NSEvent) {
        pan(event.deltaX, event.deltaY)
    }

    override func resetCursorRects() { addCursorRect(bounds, cursor: .openHand) }
}

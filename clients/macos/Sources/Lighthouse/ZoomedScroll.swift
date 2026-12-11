import AppKit
import SwiftUI

/// Where a zoom is aimed: the part of the photo (0...1 across and down) that stays under `view`, a point of the viewport
/// measured from its top-left corner.
struct ZoomAnchor {
    var fx: Double
    var fy: Double
    var vx: Double
    var vy: Double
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
        model.zoomProbe = { [weak coordinator = context.coordinator] p in coordinator?.fraction(at: p) }
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let doc = context.coordinator.doc else { return }
        model.zoomProbe = { [weak coordinator = context.coordinator] p in coordinator?.fraction(at: p) }
        doc.onDoubleClick = onDoubleClick
        let clip = scroll.contentView.bounds.size
        doc.photoSize = size
        doc.setImages(image, overlay, crisp: crisp)
        doc.frame = NSRect(origin: .zero, size: CGSize(width: max(size.width, clip.width), height: max(size.height, clip.height)))
        doc.needsLayout = true
        if let a = model.zoomAnchor {
            model.zoomAnchor = nil
            let off = doc.photoOrigin
            let x = off.x + a.fx * size.width - a.vx
            let y = off.y + a.fy * size.height - a.vy
            let maxX = max(0, doc.frame.width - clip.width), maxY = max(0, doc.frame.height - clip.height)
            scroll.contentView.scroll(to: NSPoint(x: min(max(x, 0), maxX), y: min(max(y, 0), maxY)))
            scroll.reflectScrolledClipView(scroll.contentView)
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    final class Coordinator {
        weak var scroll: NSScrollView?
        weak var doc: ZoomDoc?
        /// The part of the photo under a point of the viewport (from its top-left corner), 0...1 each way.
        func fraction(at p: CGPoint) -> (Double, Double)? {
            guard let scroll, let doc, doc.photoSize.width > 0, doc.photoSize.height > 0 else { return nil }
            let o = scroll.contentView.bounds.origin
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

    override var isFlipped: Bool { true }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.addSublayer(photo)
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

    override func layout() {
        super.layout()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        let r = CGRect(origin: photoOrigin, size: photoSize)
        photo.frame = r
        clipping.frame = r
        CATransaction.commit()
    }

    override func mouseDown(with event: NSEvent) {
        if event.clickCount == 2 { onDoubleClick() }
    }

    override func mouseDragged(with event: NSEvent) {
        guard let clip = enclosingScrollView?.contentView else { return }
        var o = clip.bounds.origin
        o.x -= event.deltaX
        o.y -= event.deltaY
        let maxX = max(0, frame.width - clip.bounds.width), maxY = max(0, frame.height - clip.bounds.height)
        clip.scroll(to: NSPoint(x: min(max(o.x, 0), maxX), y: min(max(o.y, 0), maxY)))
        enclosingScrollView?.reflectScrolledClipView(clip)
    }

    override func resetCursorRects() { addCursorRect(bounds, cursor: .openHand) }
}

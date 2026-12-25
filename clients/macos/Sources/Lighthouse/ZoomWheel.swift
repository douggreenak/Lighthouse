import AppKit
import SwiftUI

/// Scrolling with Option or Command held zooms the picture, with a mouse wheel or a trackpad (a plain scroll pans, and a
/// pinch zooms, see the canvas). `onZoom` gets the number of 1.25x steps, positive to zoom in.
struct ZoomWheel: NSViewRepresentable {
    let onZoom: (Double, CGPoint) -> Void
    /// A plain scroll: true when it moved the photo (a tool that lies over the photo keeps it from the scroll view).
    var onPan: (CGFloat, CGFloat) -> Bool = { _, _ in false }

    func makeNSView(context: Context) -> NSView {
        let v = NSView()
        context.coordinator.view = v
        context.coordinator.monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak v] event in
            guard let v, let window = v.window, event.window === window else { return event }
            if event.modifierFlags.intersection([.option, .command]).isEmpty, v.bounds.contains(v.convert(event.locationInWindow, from: nil)) {
                let k: CGFloat = event.hasPreciseScrollingDeltas ? 1 : 12
                return context.coordinator.onPan(event.scrollingDeltaX * k, event.scrollingDeltaY * k) ? nil : event
            }
            guard !event.modifierFlags.intersection([.option, .command]).isEmpty else { return event }
            let p = v.convert(event.locationInWindow, from: nil)
            // with a modifier held some mice turn the wheel into a sideways scroll, so take whichever moved
            let d = abs(event.scrollingDeltaY) >= abs(event.scrollingDeltaX) ? event.scrollingDeltaY : event.scrollingDeltaX
            guard v.bounds.contains(p), d != 0 else { return event }
            // a wheel moves in notches, a trackpad in many small steps
            let at = CGPoint(x: p.x, y: v.bounds.height - p.y)      // from the top-left corner
            context.coordinator.onZoom(event.hasPreciseScrollingDeltas ? Double(d) * 0.04 : (d > 0 ? 1 : -1), at)
            return nil
        }
        return v
    }

    func updateNSView(_ view: NSView, context: Context) { context.coordinator.onZoom = onZoom; context.coordinator.onPan = onPan }
    func makeCoordinator() -> Coordinator { Coordinator(onZoom) }
    static func dismantleNSView(_ view: NSView, coordinator: Coordinator) {
        if let m = coordinator.monitor { NSEvent.removeMonitor(m) }
    }

    final class Coordinator {
        var onZoom: (Double, CGPoint) -> Void
        var onPan: (CGFloat, CGFloat) -> Bool = { _, _ in false }
        var monitor: Any?
        weak var view: NSView?
        init(_ onZoom: @escaping (Double, CGPoint) -> Void) { self.onZoom = onZoom }
    }
}

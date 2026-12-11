import AppKit
import SwiftUI

/// Scrolling with Option or Command held zooms the picture, with a mouse wheel or a trackpad (a plain scroll pans, and a
/// pinch zooms, see the canvas). `onZoom` gets the number of 1.25x steps, positive to zoom in.
struct ZoomWheel: NSViewRepresentable {
    let onZoom: (Double, CGPoint) -> Void

    func makeNSView(context: Context) -> NSView {
        let v = NSView()
        context.coordinator.view = v
        context.coordinator.monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak v] event in
            guard let v, let window = v.window, event.window === window,
                  !event.modifierFlags.intersection([.option, .command]).isEmpty else { return event }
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

    func updateNSView(_ view: NSView, context: Context) { context.coordinator.onZoom = onZoom }
    func makeCoordinator() -> Coordinator { Coordinator(onZoom) }
    static func dismantleNSView(_ view: NSView, coordinator: Coordinator) {
        if let m = coordinator.monitor { NSEvent.removeMonitor(m) }
    }

    final class Coordinator {
        var onZoom: (Double, CGPoint) -> Void
        var monitor: Any?
        weak var view: NSView?
        init(_ onZoom: @escaping (Double, CGPoint) -> Void) { self.onZoom = onZoom }
    }
}

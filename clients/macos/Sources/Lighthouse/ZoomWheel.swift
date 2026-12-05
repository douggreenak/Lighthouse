import AppKit
import SwiftUI

/// A mouse wheel over the picture zooms (a trackpad's two-finger scroll still pans, and pinch zooms).
/// `onZoom` gets the number of notches, positive to zoom in.
struct ZoomWheel: NSViewRepresentable {
    let onZoom: (Double) -> Void

    func makeNSView(context: Context) -> NSView {
        let v = NSView()
        context.coordinator.view = v
        context.coordinator.monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak v] event in
            guard let v, let window = v.window, event.window === window, !event.hasPreciseScrollingDeltas else { return event }
            let p = v.convert(event.locationInWindow, from: nil)
            guard v.bounds.contains(p), event.scrollingDeltaY != 0 else { return event }
            context.coordinator.onZoom(event.scrollingDeltaY > 0 ? 1 : -1)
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
        var onZoom: (Double) -> Void
        var monitor: Any?
        weak var view: NSView?
        init(_ onZoom: @escaping (Double) -> Void) { self.onZoom = onZoom }
    }
}

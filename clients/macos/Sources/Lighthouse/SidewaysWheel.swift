import AppKit
import SwiftUI

/// A mouse wheel over a strip that scrolls sideways moves it sideways. The wheel of a mouse only scrolls up and down,
/// which a one-row strip ignores; a trackpad's two-finger scroll already moves it either way and is left as it is.
/// The wheel's event is turned into a horizontal one, and the strip's own scroll view does the rest.
struct SidewaysWheel: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let v = NSView()
        context.coordinator.monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak v] event in
            guard let v, let window = v.window, event.window === window, !event.hasPreciseScrollingDeltas,
                  event.scrollingDeltaY != 0, event.scrollingDeltaX == 0,
                  v.bounds.contains(v.convert(event.locationInWindow, from: nil)),
                  let cg = event.cgEvent?.copy() else { return event }
            let lines = cg.getIntegerValueField(.scrollWheelEventDeltaAxis1)
            let points = cg.getIntegerValueField(.scrollWheelEventPointDeltaAxis1)
            let fixed = cg.getDoubleValueField(.scrollWheelEventFixedPtDeltaAxis1)
            cg.setIntegerValueField(.scrollWheelEventDeltaAxis1, value: 0)
            cg.setIntegerValueField(.scrollWheelEventPointDeltaAxis1, value: 0)
            cg.setDoubleValueField(.scrollWheelEventFixedPtDeltaAxis1, value: 0)
            cg.setIntegerValueField(.scrollWheelEventDeltaAxis2, value: lines)
            cg.setIntegerValueField(.scrollWheelEventPointDeltaAxis2, value: points)
            cg.setDoubleValueField(.scrollWheelEventFixedPtDeltaAxis2, value: fixed)
            return NSEvent(cgEvent: cg) ?? event
        }
        return v
    }

    func updateNSView(_ view: NSView, context: Context) {}
    func makeCoordinator() -> Coordinator { Coordinator() }
    static func dismantleNSView(_ view: NSView, coordinator: Coordinator) {
        if let m = coordinator.monitor { NSEvent.removeMonitor(m) }
    }

    final class Coordinator { var monitor: Any? }
}

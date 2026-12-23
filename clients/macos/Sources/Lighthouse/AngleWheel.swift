import AppKit
import SwiftUI

/// The mouse wheel over the Angle slider turns the photo finely: up raises the angle, a notch is 0.05 degrees (0.5 with
/// Shift). No other slider takes the wheel. `onTurn` gets the degrees to add.
struct AngleWheel: NSViewRepresentable {
    let onTurn: (Double) -> Void

    func makeNSView(context: Context) -> NSView {
        let v = NSView()
        context.coordinator.monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak v] event in
            guard let v, let window = v.window, event.window === window,
                  event.modifierFlags.intersection([.option, .command]).isEmpty,
                  v.bounds.contains(v.convert(event.locationInWindow, from: nil)) else { return event }
            // Shift turns some wheels sideways, so take whichever moved
            let d = abs(event.scrollingDeltaY) >= abs(event.scrollingDeltaX) ? event.scrollingDeltaY : event.scrollingDeltaX
            if d != 0 {
                let notches = event.hasPreciseScrollingDeltas ? Double(d) / 10 : (d > 0 ? 1.0 : -1.0)
                context.coordinator.onTurn(notches * (event.modifierFlags.contains(.shift) ? 0.5 : 0.05))
            }
            return nil      // the panel must not scroll as well
        }
        return v
    }

    func updateNSView(_ view: NSView, context: Context) { context.coordinator.onTurn = onTurn }
    func makeCoordinator() -> Coordinator { Coordinator(onTurn) }
    static func dismantleNSView(_ view: NSView, coordinator: Coordinator) {
        if let m = coordinator.monitor { NSEvent.removeMonitor(m) }
    }

    final class Coordinator {
        var onTurn: (Double) -> Void
        var monitor: Any?
        init(_ onTurn: @escaping (Double) -> Void) { self.onTurn = onTurn }
    }
}

/// Square cells across the area, centred, to level the horizon against while the photo turns. Each line is light on dark
/// so that it shows on any sky.
func drawStraightenGuides(_ ctx: GraphicsContext, _ box: CGRect) {
    let cell = max(box.width, box.height) / 14
    guard cell > 1 else { return }
    var lines = Path()
    for i in -14...14 {
        let x = box.midX + CGFloat(i) * cell, y = box.midY + CGFloat(i) * cell
        if x > box.minX && x < box.maxX { lines.move(to: CGPoint(x: x, y: box.minY)); lines.addLine(to: CGPoint(x: x, y: box.maxY)) }
        if y > box.minY && y < box.maxY { lines.move(to: CGPoint(x: box.minX, y: y)); lines.addLine(to: CGPoint(x: box.maxX, y: y)) }
    }
    ctx.stroke(lines, with: .color(.black.opacity(0.35)), lineWidth: 2)
    ctx.stroke(lines, with: .color(.white.opacity(0.75)), lineWidth: 0.8)
}

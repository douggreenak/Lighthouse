import AppKit
import SwiftUI

/// A middle click on the view it lies over (SwiftUI has no gesture for it). Every other click passes through: the
/// view only says it is there while the event being delivered is a press of the middle button.
struct MiddleClick: NSViewRepresentable {
    let action: () -> Void

    final class Catcher: NSView {
        var action: () -> Void = {}
        override func hitTest(_ point: NSPoint) -> NSView? {
            guard let e = NSApp.currentEvent, e.type == .otherMouseDown, e.buttonNumber == 2 else { return nil }
            return super.hitTest(point)
        }
        override func otherMouseDown(with event: NSEvent) {
            if event.buttonNumber == 2 { action() } else { super.otherMouseDown(with: event) }
        }
    }

    func makeNSView(context: Context) -> Catcher { Catcher() }
    func updateNSView(_ view: Catcher, context: Context) { view.action = action }
}

extension View {
    func onMiddleClick(_ action: @escaping () -> Void) -> some View { overlay(MiddleClick(action: action)) }
}

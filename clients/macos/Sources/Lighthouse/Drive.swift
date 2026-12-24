import AppKit

/// For UI tests: with `--drive DIR`, the lines of DIR/ask are carried out one by one, then the file is removed.
///   snap NAME        a picture of every window, DIR/NAME.png, NAME-1.png ...
///   tree NAME        role, label and frame of what is on screen, DIR/NAME.txt
///   press LABEL      a button, wherever it is
///   click X Y        a mouse click in the front window (or its sheet), from its top left corner
///   menu TITLE       a menu bar item, by its title
///   close            sheets and panels
@MainActor enum Drive {
    static var timer: Timer?

    static func start(_ dir: String) {
        let t = Timer(timeInterval: 0.2, repeats: true) { _ in MainActor.assumeIsolated { step(dir) } }
        RunLoop.main.add(t, forMode: .common)      // also while a panel is up
        timer = t
        NSApp.accessibilitySetValue(true, forAttribute: NSAccessibility.Attribute(rawValue: "AXEnhancedUserInterface"))
    }

    private static func step(_ dir: String) {
        let ask = dir + "/ask"
        guard let text = try? String(contentsOfFile: ask, encoding: .utf8) else { return }
        try? FileManager.default.removeItem(atPath: ask)
        var out = ""
        for line in text.split(separator: "\n") {
            let bits = line.split(separator: " ", maxSplits: 1).map(String.init)
            let arg = bits.count > 1 ? bits[1] : ""
            switch bits[0] {
            case "snap": snap(dir + "/" + arg)
            case "tree":
                var s = ""
                for w in windows() { s += "WINDOW \(w.title) \(w.frame)\n"; walk(w, 0) { e, d in s += describe(e, d) } }
                try? s.write(toFile: dir + "/" + arg + ".txt", atomically: true, encoding: .utf8)
            case "press": out += press(arg) ? "" : "not found: \(arg)\n"
            case "click":
                let p = arg.split(separator: " ").compactMap { Double($0) }
                if p.count == 2 { click(p[0], p[1]) }
            case "menu": out += menu(arg, NSApp.mainMenu) ? "" : "no menu: \(arg)\n"
            case "close":
                for w in NSApp.windows { if let s = w.attachedSheet { w.endSheet(s) } }
                if NSApp.modalWindow != nil { NSApp.abortModal() }
            default: break
            }
        }
        try? out.write(toFile: dir + "/done", atomically: true, encoding: .utf8)
    }

    private static func windows() -> [NSWindow] { NSApp.windows.filter { $0.isVisible && $0.frame.width > 40 } }

    private static func click(_ x: Double, _ y: Double) {
        guard let base = NSApp.modalWindow ?? windows().first(where: { $0.isKeyWindow }) ?? windows().first else { return }
        let w = base.attachedSheet ?? base
        let at = NSPoint(x: x, y: w.frame.height - y)
        for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            if let e = NSEvent.mouseEvent(with: kind, location: at, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                          windowNumber: w.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1) {
                NSApp.postEvent(e, atStart: false)
            }
        }
    }

    private static func snap(_ path: String) {
        for (i, w) in windows().enumerated() {
            guard let cg = CGWindowListCreateImage(.null, .optionIncludingWindow, CGWindowID(w.windowNumber), [.boundsIgnoreFraming, .nominalResolution]),
                  let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else { continue }
            try? png.write(to: URL(fileURLWithPath: i == 0 ? path + ".png" : "\(path)-\(i).png"))
        }
    }

    private static func walk(_ e: Any, _ depth: Int, _ visit: (NSAccessibilityProtocol, Int) -> Void) {
        guard depth < 40, let a = e as? NSAccessibilityProtocol else { return }
        visit(a, depth)
        for c in a.accessibilityChildren() ?? [] { walk(c, depth + 1, visit) }
    }

    private static func name(_ e: NSAccessibilityProtocol) -> String {
        for s in [e.accessibilityLabel(), e.accessibilityTitle(), e.accessibilityValue() as? String] { if let s, !s.isEmpty { return s } }
        return ""
    }

    private static func describe(_ e: NSAccessibilityProtocol, _ depth: Int) -> String {
        let f = e.accessibilityFrame()
        return "\(depth)\t\(e.accessibilityRole()?.rawValue ?? "?")\t\(name(e).prefix(60))\t\(Int(f.minX)),\(Int(f.minY)),\(Int(f.width)),\(Int(f.height))\n"
    }

    private static func press(_ label: String) -> Bool {
        var hit: NSAccessibilityProtocol?
        for w in windows() { walk(w, 0) { e, _ in
            if hit == nil, name(e) == label, [.button, .menuButton, .checkBox, .popUpButton, .radioButton, .disclosureTriangle].contains(e.accessibilityRole()) { hit = e }
        } }
        guard let hit else { return false }
        DispatchQueue.main.async { _ = hit.accessibilityPerformPress() }      // a panel it opens would hold this up
        return true
    }

    private static func menu(_ title: String, _ menu: NSMenu?) -> Bool {
        guard let menu else { return false }
        menu.update()
        for (i, item) in menu.items.enumerated() {
            if item.title == title, item.submenu == nil {
                DispatchQueue.main.async { menu.performActionForItem(at: i) }
                return true
            }
            if Drive.menu(title, item.submenu) { return true }
        }
        return false
    }
}

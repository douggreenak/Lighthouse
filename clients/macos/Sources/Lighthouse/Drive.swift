import AppKit
import LighthouseCore

/// For UI tests: with `--drive DIR`, the lines of DIR/ask are carried out one by one, then the file is removed.
///   snap NAME        a picture of every window, DIR/NAME.png, NAME-1.png ...
///   tree NAME        role, label and frame of what is on screen, DIR/NAME.txt
///   press LABEL      a button, wherever it is
///   scroll X Y N     the panel under the point, down by N points
///   click X Y        a mouse click in the front window (or its sheet), from its top left corner
///   drag X Y X2 Y2   the left button held from the first point to the second
///   rclick X Y       a click with the right button
///   esc              the Escape key, for a sheet
///   openmenu TITLE   a whole menu of the menu bar, over the window
///   merge hdr|panorama   the settings asked before merging the selected photos
///   menu TITLE       a menu bar item, by its title
///   close            sheets and panels
///   theme light|dark whatever the system is set to
///   shot NAME        one picture of the front window with the menus and popovers over it, DIR/NAME.png
///   select NAME ...  the photos whose file names start so; `open NAME` opens one, `library` goes back to the grid
///   rate KEYS        rating, flag and label keys for the selected photos
///   set KEY VALUE    a slider of the open photo, as in exposure.exposure 0.5; `mset` is one of the selected mask
///   add KIND         gradient, radial, brush, luminance, combined or spot
///   crop SHAPE       opens the crop tool with that shape; `angle N` turns the photo
///   curve            a gentle S; `reset` takes every edit of the open photo away
///   random SEED N    N random presses, slider moves and menu picks; DIR/random.txt has each one and every hold-up
@MainActor enum Drive {
    static var timer: Timer?

    static func start(_ dir: String) {
        let t = Timer(timeInterval: 0.2, repeats: true) { _ in MainActor.assumeIsolated { step(dir) } }
        RunLoop.main.add(t, forMode: .common)      // also while a panel is up
        timer = t
        NotificationCenter.default.addObserver(forName: NSMenu.didBeginTrackingNotification, object: nil, queue: nil) { n in
            MainActor.assumeIsolated { seen = n.object as? NSMenu }
        }
        NotificationCenter.default.addObserver(forName: NSMenu.didEndTrackingNotification, object: nil, queue: nil) { _ in
            MainActor.assumeIsolated { seen = nil }
        }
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
            case "drag":
                let p = arg.split(separator: " ").compactMap { Double($0) }
                if p.count == 4, let w = windows().first(where: { $0.isKeyWindow }) ?? windows().first {
                    mouse(w, (0...12).map { k in
                        let t = Double(k) / 12
                        return NSPoint(x: p[0] + (p[2] - p[0]) * t, y: w.frame.height - (p[1] + (p[3] - p[1]) * t))
                    })
                }
            case "rclick":
                let p = arg.split(separator: " ").compactMap { Double($0) }
                if p.count == 2 { click(p[0], p[1], [.rightMouseDown, .rightMouseUp]) }
            case "esc", "enter":        // to the sheet that is up, which clicks do not reach
                let (key, code) = bits[0] == "esc" ? ("\u{1b}", UInt16(53)) : ("\r", UInt16(36))
                if let w = NSApp.modalWindow ?? NSApp.windows.compactMap(\.attachedSheet).first,
                   let e = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                            windowNumber: w.windowNumber, context: nil, characters: key, charactersIgnoringModifiers: key,
                                            isARepeat: false, keyCode: code) { NSApp.postEvent(e, atStart: false) }
            case "openmenu":
                // a copy: the menu bar's own menus look as the system does, whatever the app is set to
                if let m = NSApp.mainMenu?.items.first(where: { $0.title == arg })?.submenu?.copy() as? NSMenu, let v = windows().first?.contentView {
                    m.appearance = NSApp.appearance
                    DispatchQueue.main.async { m.popUp(positioning: nil, at: NSPoint(x: 400, y: v.isFlipped ? 60 : v.frame.height - 60), in: v) }
                }
            case "merge": Task { await LibraryModel.shared.mergeSelected(mode: arg) }
            case "scroll":
                let p = arg.split(separator: " ").compactMap { Double($0) }
                if p.count == 3 { scroll(p[0], p[1], p[2]) }
            case "menu": out += menu(arg, NSApp.mainMenu) ? "" : "no menu, or it is grayed out: \(arg)\n"
            case "theme": NSApp.appearance = NSAppearance(named: arg == "dark" ? .darkAqua : .aqua)
            case "shot": shot(dir + "/" + arg)
            case "select", "open", "library", "rate", "set", "mset", "add", "crop", "angle", "curve", "reset", "before": out += edit(bits[0], arg)
            case "close":
                seen?.cancelTracking()
                for w in NSApp.windows { if let s = w.attachedSheet { w.endSheet(s) } }
                if NSApp.modalWindow != nil { NSApp.abortModal() }
            case "random":
                let p = arg.split(separator: " ").compactMap { UInt64($0) }
                if p.count == 2 { random(dir + "/random.txt", seed: p[0], count: Int(p[1])) }
            default: break
            }
        }
        try? out.write(toFile: dir + "/done", atomically: true, encoding: .utf8)
    }

    private static func windows() -> [NSWindow] { NSApp.windows.filter { $0.isVisible && $0.frame.width > 40 } }

    private static func click(_ x: Double, _ y: Double, _ kinds: [NSEvent.EventType] = [.leftMouseDown, .leftMouseUp]) {
        guard let base = NSApp.modalWindow ?? windows().first(where: { $0.isKeyWindow }) ?? windows().first else { return }
        let w = base.attachedSheet ?? base
        let at = NSPoint(x: x, y: w.frame.height - y)
        for kind in kinds {
            if let e = NSEvent.mouseEvent(with: kind, location: at, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                          windowNumber: w.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1) {
                NSApp.postEvent(e, atStart: false)
            }
        }
    }

    /// The scroll view under a point, moved down by `by` points.
    private static func scroll(_ x: Double, _ y: Double, _ by: Double) {
        guard let w = windows().first(where: { $0.isKeyWindow }) ?? windows().first, let all = w.contentView else { return }
        let at = NSPoint(x: x, y: w.frame.height - y)
        var v = all.hitTest(all.superview?.convert(at, from: nil) ?? at)
        while let here = v, !(here is NSScrollView) { v = here.superview }
        guard let view = v as? NSScrollView, let doc = view.documentView else { return }
        var to = view.contentView.bounds.origin
        to.y += doc.isFlipped ? by : -by
        view.contentView.scroll(to: view.contentView.constrainBoundsRect(NSRect(origin: to, size: view.contentView.bounds.size)).origin)
        view.reflectScrolledClipView(view.contentView)
    }

    private static func snap(_ path: String) {
        for (i, w) in windows().enumerated() {
            guard let cg = CGWindowListCreateImage(.null, .optionIncludingWindow, CGWindowID(w.windowNumber), [.boundsIgnoreFraming, .nominalResolution]),
                  let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else { continue }
            try? png.write(to: URL(fileURLWithPath: i == 0 ? path + ".png" : "\(path)-\(i).png"))
        }
    }

    private static func shot(_ path: String) {
        guard let main = NSApp.windows.filter({ $0.isVisible }).max(by: { $0.frame.width < $1.frame.width }) else { return }
        let ids = NSApp.windows.filter { $0.isVisible && $0.windowNumber > 0 && $0.frame.intersects(main.frame) }.map(\.windowNumber)
        // menus are not in NSApp.windows, so this asks the window server for everything of this app, front to back
        let all = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
        let own = all.filter { ($0[kCGWindowOwnerPID as String] as? Int32) == getpid() }.compactMap { $0[kCGWindowNumber as String] as? Int }
        let top = own.filter { n in ids.contains(n) || !NSApp.windows.contains { $0.windowNumber == n } }
        var list = top.map { UnsafeRawPointer(bitPattern: UInt($0)) }
        // a popover near the edge reaches past the window
        let f = NSApp.windows.filter { $0.isVisible && "\(type(of: $0))".contains("Popover") }.reduce(main.frame) { $0.union($1.frame) }
        let h = NSScreen.screens.first?.frame.height ?? 0
        guard let array = CFArrayCreate(nil, &list, list.count, nil),
              let cg = CGImage(windowListFromArrayScreenBounds: CGRect(x: f.minX, y: h - f.maxY, width: f.width, height: f.height),
                               windowArray: array, imageOption: [.nominalResolution]),
              let png = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else { return }
        try? png.write(to: URL(fileURLWithPath: path + ".png"))
    }

    private static func edit(_ what: String, _ arg: String) -> String {
        let lib = LibraryModel.shared, words = arg.split(separator: " ").map(String.init)
        func photo(_ name: String) -> Photo? { lib.photos.first { $0.url.lastPathComponent.hasPrefix(name) } }
        switch what {
        case "select": lib.selection = Set(words.compactMap { photo($0)?.id }); return ""
        case "open":
            guard let p = photo(arg) else { return "no photo: \(arg)\n" }
            lib.selection = [p.id]; lib.opened = p
            return ""
        case "library": lib.opened = nil; return ""
        case "rate": for c in arg { _ = lib.handleRatingKey(String(c), for: lib.selectedPhotos) }; return ""
        default: break
        }
        guard let ed = lib.editor else { return "no photo open: \(what)\n" }
        switch what {
        case "set":
            guard words.count == 2, let v = Double(words[1]), Develop.param(words[0]) != nil else { return "no slider: \(arg)\n" }
            ed.checkpoint(); ed.set(words[0], to: v)
        case "mset":
            guard words.count == 2, let v = Double(words[1]), let k = ed.selectedLocal else { return "no mask: \(arg)\n" }
            ed.editLocal(k) { $0.values[words[0]] = v }
        case "add": if arg == "luminance" { ed.addLocal(.luminance) } else { ed.addForScreenshot(arg) }
        case "crop":
            ed.cropping = true
            let p = arg.split(separator: ":").compactMap { Double($0) }
            if p.count == 2 { ed.chooseAspect(arg, p[0] / p[1]) }
        case "angle": ed.setWhileDragging("ashift.rotation", to: Double(arg) ?? 0)
        case "reset": Task { await ed.resetEverything() }
        case "before": ed.showBefore.toggle()
        case "curve": ed.checkpoint(); ed.editCurve { $0.active = true; $0.nodes = [CGPoint(x: 0, y: 0), CGPoint(x: 0.25, y: 0.18), CGPoint(x: 0.75, y: 0.84), CGPoint(x: 1, y: 1)] }
        default: break
        }
        return ""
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
            if name(e) == label, [.button, .menuButton, .checkBox, .popUpButton, .radioButton, .disclosureTriangle].contains(e.accessibilityRole()) { hit = e }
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
                guard item.isEnabled else { return false }      // nor could it be chosen
                DispatchQueue.main.async { menu.performActionForItem(at: i) }
                return true
            }
            if Drive.menu(title, item.submenu) { return true }
        }
        return false
    }

    // -- random use -------------------------------------------------------
    /// What would leave the test photos, the app or the machine's own state.
    private static let left = try! NSRegularExpression(pattern: "library$|develop panel|^close|^minimize|^zoom$|full screen|quit|hide|remove|trash|delete|move to|choose|browse|folder|import|export|lightroom|update|another app|print|copy originals|gps|project|subject|sky|background|restore|watch|finder|rename|save|merge|hdr|panorama|map|qr|companion|clear filter|settings|services|minimise|help|website|github|share",
                                                       options: .caseInsensitive)
    private static var seen: NSMenu?

    private static func random(_ path: String, seed: UInt64, count: Int) {
        FileManager.default.createFile(atPath: path, contents: nil)
        guard let log = FileHandle(forWritingAtPath: path) else { return }
        @Sendable func say(_ s: String) { log.write((s + "\n").data(using: .utf8)!) }
        // a thread that asks the main one for a sign of life
        let over = DispatchSemaphore(value: 0)
        Thread.detachNewThread {
            while over.wait(timeout: .now() + 0.05) == .timedOut {
                let t0 = Date(), back = DispatchSemaphore(value: 0)
                RunLoop.main.perform(inModes: [.common]) { back.signal() }
                CFRunLoopWakeUp(CFRunLoopGetMain())
                back.wait()
                let s = Date().timeIntervalSince(t0)
                if s > 0.25 { say("HELD \(Int(s * 1000)) ms") }
            }
        }
        var state = seed &* 0x9E37_79B9_7F4A_7C15 | 1
        func next(_ n: Int) -> Int { state ^= state << 13; state ^= state >> 7; state ^= state << 17; return Int(state % UInt64(n)) }
        var done = 0, empty = 0
        let t = Timer(timeInterval: 0.3, repeats: true) { t in MainActor.assumeIsolated {
            if done >= count || empty > 60 {
                t.invalidate()
                over.signal()
                say("END \(done) steps, \(windows().count) windows")
                return
            }
            if let m = seen {
                let items = m.items.indices.filter { m.items[$0].isEnabled && !m.items[$0].isSeparatorItem && m.items[$0].submenu == nil && allowed(m.items[$0].title) }
                m.cancelTracking()
                if !items.isEmpty {
                    let i = items[next(items.count)]
                    say("\(done) item \(m.items[i].title)")
                    DispatchQueue.main.async { m.performActionForItem(at: i) }
                }
                return
            }
            // an open panel or alert of the system is not ours to press
            if let w = NSApp.modalWindow { say("\(done) modal \(w.title)"); NSApp.abortModal(); return }
            // most controls are drawn by SwiftUI, which shows them to a screen reader only: use the mouse and the keys
            let pick = next(10)
            if pick < 7, let base = NSApp.keyWindow ?? windows().first {
                let w = base.attachedSheet ?? base
                let size = w.frame.size
                // two of three in the edit panel, where the controls are; never the sidebar or the way back to the library
                let panel = size.width > 700 && next(3) > 0
                let x = panel ? Double(size.width) - 8 - Double(next(300))
                    : size.width > 700 ? 280 + Double(next(Int(size.width) - 290)) : 8 + Double(next(max(Int(size.width) - 16, 1)))
                let y = 6 + Double(next(max(Int(size.height) - (size.width > 700 ? 60 : 12), 1)))
                done += 1
                empty = 0
                if pick < 4 {
                    say("\(done) click \(Int(x)) \(Int(y)) in \(w.title)")
                    mouse(w, [NSPoint(x: x, y: y)])
                } else if pick < 6 {
                    let to = NSPoint(x: x + Double(next(240)) - 120, y: y + (panel ? 0 : Double(next(160)) - 80))
                    say("\(done) drag \(Int(x)) \(Int(y)) to \(Int(to.x)) \(Int(to.y))")
                    mouse(w, (0...8).map { NSPoint(x: x + (to.x - x) * Double($0) / 8, y: y + (to.y - y) * Double($0) / 8) })
                } else {
                    let keys: [(String, UInt16)] = [("\u{F702}", 123), ("\u{F703}", 124), ("[", 33), ("]", 30)]
                    let k = keys[next(keys.count)]
                    say("\(done) key \(k.1)")
                    for kind in [NSEvent.EventType.keyDown, .keyUp] {
                        if let e = NSEvent.keyEvent(with: kind, location: .zero, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                                    windowNumber: w.windowNumber, context: nil, characters: k.0, charactersIgnoringModifiers: k.0,
                                                    isARepeat: false, keyCode: k.1) { NSApp.postEvent(e, atStart: false) }
                    }
                }
                return
            }
            var found: [NSAccessibilityProtocol] = []
            for w in windows() { walk(w, 0) { e, _ in
                guard let role = e.accessibilityRole(), e.isAccessibilityEnabled(), e.accessibilityFrame().width > 1 else { return }
                if [.button, .menuButton, .checkBox, .popUpButton, .radioButton, .disclosureTriangle, .slider].contains(role), allowed(name(e)) { found.append(e) }
            } }
            guard !found.isEmpty else { empty += 1; for w in NSApp.windows { if let s = w.attachedSheet { w.endSheet(s) } }; return }
            empty = 0
            let e = found[next(found.count)]
            done += 1
            say("\(done) \(e.accessibilityRole()?.rawValue ?? "") \(name(e).prefix(70))")
            if e.accessibilityRole() == .slider {
                let up = next(2) == 0
                for _ in 0..<(1 + next(6)) { _ = up ? e.accessibilityPerformIncrement() : e.accessibilityPerformDecrement() }
            } else {
                DispatchQueue.main.async { _ = e.accessibilityPerformPress() }
            }
        } }
        RunLoop.main.add(t, forMode: .common)
    }

    /// Down at the first point, through the others, up at the last. All are queued at once: a control that follows the
    /// mouse takes them from the queue itself.
    private static func mouse(_ w: NSWindow, _ path: [NSPoint]) {
        func post(_ kind: NSEvent.EventType, _ at: NSPoint) {
            if let e = NSEvent.mouseEvent(with: kind, location: at, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                          windowNumber: w.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1) {
                NSApp.postEvent(e, atStart: false)
            }
        }
        post(.leftMouseDown, path[0])
        for p in path.dropFirst() { post(.leftMouseDragged, p) }
        post(.leftMouseUp, path[path.count - 1])
    }

    private static func allowed(_ s: String) -> Bool {
        !s.isEmpty && left.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)) == nil
    }
}

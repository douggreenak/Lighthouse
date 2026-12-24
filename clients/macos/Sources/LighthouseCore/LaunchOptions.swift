import Foundation

/// The version of this build. A packaged app carries it in its Info.plist, which the packaging script takes from the
/// newest release tag, so it cannot fall behind the release the way a number typed here did (0.8.0 was shown as out of
/// date by the update check on 0.9.x). The fallback is for a build run from the source tree.
public let lighthouseVersion: String = {
    if let v = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String, !v.isEmpty { return v }
    return "0.0.0"
}()

/// Command-line options, the same as `lighthouse-gtk`:
/// `--configdir DIR`, `--import-dir FOLDER`, `--version`, and
/// `--screenshot FILE.png [--screenshot-delay SECONDS]`, and the driving options
/// `--import-lightroom PATH --cull KEYS --open-first --zoom --set KEY=VALUE --section ID --save-preset NAME --reset --preset NAME --undo`.
public struct SliderSetting: Equatable, Sendable { public var key: String; public var value: Double }

public struct LaunchOptions: Equatable, Sendable {
    public var configDir: URL?
    public var project: URL?             // a .lighthouse file to open at once
    public var importDir: String?
    public var showVersion = false
    /// Save a picture of the window to this file and quit (for checking the UI without
    /// Screen Recording permission, which macOS will not give to a process started over SSH).
    public var screenshot: String?
    public var screenshotDelay = 6.0
    public var driveDir: String?         // for UI tests, see Drive.swift
    /// Driving, for screenshots and tests of a real engine without a person at the keyboard; each runs in this order.
    public var importLightroom: String?     // a folder of XMP sidecars, or a .lrcat catalog
    public var cull: String?                // rating keys typed on the first photo, such as "3x7"
    public var openFirst = false
    public var zoom = false
    public var crop = false                 // for screenshots: open the crop tool
    public var zoomAtX = -1.0               // for screenshots: `--zoom-at 0.8,0.3 --zoom-steps 6` zooms in around that part of the canvas
    public var zoomAtY = -1.0
    public var zoomSteps = 0.0
    public var windowWidth = 0              // for screenshots: `--window 1800x1100`, the window's size in points
    public var windowHeight = 0
    public var sets: [SliderSetting] = []
    public var preset: String?
    public var undo = false
    public var printPDF: String?            // for testing: print the first photo into this PDF file
    public var slideshow = false            // for testing: start the slideshow over the whole library
    public var mapAt: String?               // for screenshots: "lat,lon" gives the first photo that position and opens the map
    public var addLocal: String?            // for screenshots: "brush" paints a stroke with exposure +1.5, "spot" clones one area onto another
    public var reset = false
    public var flip = false                 // for measuring: open the next photo again and again and report how long each took to show
    public var sweep: String?               // for measuring: drag this slider (op.field) back and forth for a few seconds and report stalls
    public var section: String?             // the develop panel to open (basic, tone, hsl, ...)
    public var savePreset: String?

    /// Any of the options that act for a person; the screenshot then waits for them instead of a fixed time.
    public var isDriving: Bool { importLightroom != nil || cull != nil || openFirst || zoom || crop || !sets.isEmpty || preset != nil || savePreset != nil || undo || reset || sweep != nil || flip || section != nil || slideshow || mapAt != nil || printPDF != nil }

    public init() {}

    public static func parse(_ arguments: [String]) -> LaunchOptions {
        var o = LaunchOptions()
        var i = 1   // [0] is the program
        func value(_ a: String, _ name: String) -> String? {
            if a == name, i + 1 < arguments.count { i += 1; return arguments[i] }
            if a.hasPrefix(name + "=") { return String(a.dropFirst(name.count + 1)) }
            return nil
        }
        while i < arguments.count {
            let a = arguments[i]
            if let v = value(a, "--configdir") { o.configDir = URL(fileURLWithPath: (v as NSString).expandingTildeInPath) }
            else if let v = value(a, "--project") { o.project = URL(fileURLWithPath: (v as NSString).expandingTildeInPath) }
            else if let v = value(a, "--import-dir") { o.importDir = (v as NSString).expandingTildeInPath }
            else if let v = value(a, "--screenshot") { o.screenshot = (v as NSString).expandingTildeInPath }
            else if let v = value(a, "--drive") { o.driveDir = v }
            else if let v = value(a, "--screenshot-delay") { o.screenshotDelay = Double(v) ?? o.screenshotDelay }
            else if let v = value(a, "--import-lightroom") { o.importLightroom = (v as NSString).expandingTildeInPath }
            else if let v = value(a, "--cull") { o.cull = v }
            else if let v = value(a, "--set") {
                let kv = v.split(separator: "=", maxSplits: 1).map(String.init)
                if kv.count == 2, let d = Double(kv[1]) { o.sets.append(SliderSetting(key: kv[0], value: d)) }
            }
            else if let v = value(a, "--preset") { o.preset = v }
            else if let v = value(a, "--sweep") { o.sweep = v }
            else if a == "--flip" { o.flip = true }
            else if a == "--open-first" { o.openFirst = true }
            else if a == "--zoom" { o.zoom = true }
            else if a == "--crop" { o.crop = true }
            else if let v = value(a, "--zoom-at") {
                let parts = v.split(separator: ",").compactMap { Double($0) }
                if parts.count == 2 { o.zoomAtX = parts[0]; o.zoomAtY = parts[1] }
            }
            else if let v = value(a, "--zoom-steps") { o.zoomSteps = Double(v) ?? 0 }
            else if let v = value(a, "--window") {
                let parts = v.lowercased().split(separator: "x").compactMap { Int($0) }
                if parts.count == 2 { o.windowWidth = parts[0]; o.windowHeight = parts[1] }
            }
            else if a == "--reset" { o.reset = true }
            else if let v = value(a, "--section") { o.section = v }
            else if let v = value(a, "--save-preset") { o.savePreset = v }
            else if a == "--undo" { o.undo = true }
            else if a == "--slideshow" { o.slideshow = true }
            else if let v = value(a, "--print-pdf") { o.printPDF = (v as NSString).expandingTildeInPath }
            else if let v = value(a, "--map") { o.mapAt = v }
            else if let v = value(a, "--add-local") { o.addLocal = v }
            else if a == "--version" { o.showVersion = true }
            i += 1
        }
        return o
    }
}

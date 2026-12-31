import Foundation
import SQLite3

/// Lightroom develop settings as slider values. Lightroom stores a photo's edits as "crs" settings:
/// attributes in an XMP sidecar (`crs:Exposure2012="+0.50"`) or a Lua-style table in the catalog. The same
/// mapping as `clients/linux/lighthouse_gtk/lightroom.py`; what has no counterpart is reported by name.
public enum Lightroom {
    /// Lightroom setting -> (slider key, scale). Same units on both sides unless scaled.
    public static let map: [String: (key: String, scale: Double)] = [
        "Exposure2012": ("exposure.exposure", 1),
        "Contrast2012": ("colorbalancergb.contrast", 1),
        "Highlights2012": ("shadhi.highlights", 1),
        "Shadows2012": ("shadhi.shadows", 1),
        "Whites2012": ("toneequal.whites", 1),
        "Blacks2012": ("exposure.black", 1),
        "Texture": ("contrastntexture.gain_fine", 1),
        "Clarity2012": ("contrastntexture.gain_coarse", 1),
        "Dehaze": ("hazeremoval.strength", 1),
        "Vibrance": ("colorbalancergb.vibrance", 1),
        "ColorGradeGlobalHue": ("colorbalancergb.global_H", 1),
        "ColorGradeGlobalSat": ("colorbalancergb.global_C", 1),
        "SplitToningShadowHue": ("colorbalancergb.shadows_H", 1),
        "SplitToningShadowSaturation": ("colorbalancergb.shadows_C", 1),
        "ColorGradeShadowLum": ("colorbalancergb.shadows_Y", 1),
        "ColorGradeMidtoneHue": ("colorbalancergb.midtones_H", 1),
        "ColorGradeMidtoneSat": ("colorbalancergb.midtones_C", 1),
        "SplitToningHighlightHue": ("colorbalancergb.highlights_H", 1),
        "SplitToningHighlightSaturation": ("colorbalancergb.highlights_C", 1),
        "Saturation": ("colorbalancergb.saturation_global", 1),
        "Sharpness": ("sharpen.amount", 1),
        "SharpenRadius": ("sharpen.radius", 1),
        "LuminanceSmoothing": ("nlmeans.luma", 1),
        "ColorNoiseReduction": ("nlmeans.chroma", 1),
        "PostCropVignetteAmount": ("vignette.brightness", 1),
        "PostCropVignetteMidpoint": ("vignette.scale", 1),
        "PostCropVignetteFeather": ("vignette.falloff_scale", 1),
        "GrainAmount": ("grain.strength", 1),
        "GrainSize": ("grain.scale", 0.3),          // Lightroom 0-100, here 1-30
        "HueAdjustmentRed": ("colorequal.hue_red", 1),
        "HueAdjustmentOrange": ("colorequal.hue_orange", 1),
        "HueAdjustmentYellow": ("colorequal.hue_yellow", 1),
        "HueAdjustmentGreen": ("colorequal.hue_green", 1),
        "HueAdjustmentAqua": ("colorequal.hue_cyan", 1),
        "HueAdjustmentBlue": ("colorequal.hue_blue", 1),
        "HueAdjustmentPurple": ("colorequal.hue_lavender", 1),
        "HueAdjustmentMagenta": ("colorequal.hue_magenta", 1),
        "SaturationAdjustmentRed": ("colorequal.sat_red", 1),
        "SaturationAdjustmentOrange": ("colorequal.sat_orange", 1),
        "SaturationAdjustmentYellow": ("colorequal.sat_yellow", 1),
        "SaturationAdjustmentGreen": ("colorequal.sat_green", 1),
        "SaturationAdjustmentAqua": ("colorequal.sat_cyan", 1),
        "SaturationAdjustmentBlue": ("colorequal.sat_blue", 1),
        "SaturationAdjustmentPurple": ("colorequal.sat_lavender", 1),
        "SaturationAdjustmentMagenta": ("colorequal.sat_magenta", 1),
        "LuminanceAdjustmentRed": ("colorequal.bright_red", 1),
        "LuminanceAdjustmentOrange": ("colorequal.bright_orange", 1),
        "LuminanceAdjustmentYellow": ("colorequal.bright_yellow", 1),
        "LuminanceAdjustmentGreen": ("colorequal.bright_green", 1),
        "LuminanceAdjustmentAqua": ("colorequal.bright_cyan", 1),
        "LuminanceAdjustmentBlue": ("colorequal.bright_blue", 1),
        "LuminanceAdjustmentPurple": ("colorequal.bright_lavender", 1),
        "LuminanceAdjustmentMagenta": ("colorequal.bright_magenta", 1),
    ]

    /// What a setting is when nobody touched it, where that is not zero: not worth reporting as lost.
    private static let untouched: [String: Double] = [
        "ColorGradeBlending": 50,
        "CurveRefineSaturation": 100,
        "DefringeGreenHueHi": 60,
        "DefringeGreenHueLo": 40,
        "DefringePurpleHueHi": 70,
        "DefringePurpleHueLo": 30,
        "GrainSize": 25,
        "GrainFrequency": 50,
        "PerspectiveScale": 100,
        "SharpenDetail": 25,
        "SharpenRadius": 1,
        "Sharpness": 40,
        "UprightCenterNormX": 0.5,
        "UprightCenterNormY": 0.5,
        "UprightFocalLength35mm": 35,
        "ColorNoiseReduction": 25,
        "ColorNoiseReductionDetail": 50,
        "ColorNoiseReductionSmoothness": 50,
        "PostCropVignetteMidpoint": 50,
        "PostCropVignetteFeather": 50,
        "PostCropVignetteStyle": 1,
        "SharpenEdgeMasking": 0
    ]

    /// Settings present in every Lightroom edit that say nothing about it.
    private static let bookkeeping: Set<String> = [
        "HDRMaxValue", "HDREditMode", "UprightTransformCount", "EnableDistractionRemoval", "EnhanceDetailsVersion",
        "ProcessVersion", "Version", "CameraProfile", "CameraProfileDigest", "HasSettings",
        "AlreadyApplied", "HasCrop", "CropConstrainToWarp", "WhiteBalance", "ToneCurveName2012",
        "LensProfileEnable", "LensManualDistortionAmount", "PerspectiveUpright",
        "UprightVersion", "UprightCenterMode", "AutoLateralCA", "OverrideLookVignette",
        "ConvertToGrayscale", "GrayMixerRed", "GrayMixerOrange", "GrayMixerYellow", "GrayMixerGreen", "GrayMixerAqua", "GrayMixerBlue", "GrayMixerPurple", "GrayMixerMagenta", "Look", "RawFileName", "SidecarForExtension",
    ]

    public static let curveNames = ["ToneCurvePV2012", "ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue"]

    /// crs settings from an XMP sidecar. A tone curve is a list of points in an rdf:Seq element; it comes back
    /// as "x,y;x,y" with Lightroom's 0-255 values.
    public static func parseXMP(_ text: String) -> [String: String] {
        var out: [String: String] = [:]
        // attributes in either kind of quote (single quotes are valid XML), and plain elements, which some tools write
        guard let re = try? NSRegularExpression(pattern: #"\bcrs:([A-Za-z0-9]+)\s*=\s*(?:"([^"]*)"|'([^']*)')"#),
              let element = try? NSRegularExpression(pattern: #"<crs:([A-Za-z0-9]+)>\s*([^<>\s][^<>]*?)\s*</crs:\1>"#)
        else { return out }
        let ns = text as NSString
        for m in re.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            let value = m.range(at: 2).location != NSNotFound ? m.range(at: 2) : m.range(at: 3)
            out[ns.substring(with: m.range(at: 1))] = ns.substring(with: value)
        }
        for m in element.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            let name = ns.substring(with: m.range(at: 1))
            if out[name] == nil { out[name] = ns.substring(with: m.range(at: 2)) }
        }
        if let seq = try? NSRegularExpression(pattern: #"<crs:(ToneCurvePV2012(?:Red|Green|Blue)?)>\s*<rdf:Seq>(.*?)</rdf:Seq>"#,
                                              options: [.dotMatchesLineSeparators]),
           let li = try? NSRegularExpression(pattern: #"<rdf:li>\s*([-\d.]+)\s*,\s*([-\d.]+)\s*</rdf:li>"#) {
            for m in seq.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
                let body = ns.substring(with: m.range(at: 2)) as NSString
                let pts = li.matches(in: body as String, range: NSRange(location: 0, length: body.length)).map {
                    body.substring(with: $0.range(at: 1)) + "," + body.substring(with: $0.range(at: 2))
                }
                if !pts.isEmpty { out[ns.substring(with: m.range(at: 1))] = pts.joined(separator: ";") }
            }
        }
        return out
    }

    /// The stack that lays a preset's `values` over a photo with this history. Only the modules the preset sets are
    /// written, with their other sliders as they are; the rest of the edit is left alone.
    public static func presetStack(history: [[String: Any]], values: [String: Double]) -> [[String: Any]] {
        var now = Develop.values(fromHistory: history)
        now.merge(values) { _, new in new }
        let ops = Set(values.keys.map { String($0.prefix { $0 != "." }) })
        let on = Set(history.compactMap {
            ($0["enabled"] as? Bool == true && ($0["multi_priority"] as? Int ?? 0) == 0) ? $0["operation"] as? String : nil })
        return Develop.stack(for: now, activeOps: on).filter { ops.contains($0["operation"] as? String ?? "") }
    }

    /// Nodes in 0..1 from a "x,y;x,y" string (Lightroom's 0-255), or nil when it is not a usable curve.
    public static func parseCurve(_ raw: String?) -> [CGPoint]? {
        guard let raw, !raw.isEmpty else { return nil }
        var pts: [CGPoint] = []
        for pair in raw.split(separator: ";", omittingEmptySubsequences: false) {
            let xy = pair.split(separator: ",", omittingEmptySubsequences: false)
            guard xy.count == 2, let x = number(String(xy[0])), let y = number(String(xy[1])) else { return nil }
            pts.append(CGPoint(x: min(max(x / 255, 0), 1), y: min(max(y / 255, 0), 1)))
        }
        guard pts.count >= 2, pts.count <= 20 else { return nil }
        for i in 1..<pts.count where pts[i].x <= pts[i - 1].x { return nil }
        return pts
    }

    /// The tone curves in a Lightroom edit that do something, by channel (0 combined, 1-3 red, green, blue).
    public static func toCurves(_ crs: [String: String]) -> [Int: [CGPoint]] {
        var out: [Int: [CGPoint]] = [:]
        for (i, name) in curveNames.enumerated() {
            guard let nodes = parseCurve(crs[name]) else { continue }
            if nodes.count == 2, nodes.allSatisfy({ abs($0.x - $0.y) < 1e-6 }) { continue }
            out[i] = nodes
        }
        return out
    }

    /// Stack entries for the tone curves in a Lightroom edit (none for a flat curve).
    public static func curveStack(_ crs: [String: String]) -> [[String: Any]] {
        let cs = toCurves(crs)
        var all = [ToneCurve(), ToneCurve(), ToneCurve(), ToneCurve()]
        for (i, nodes) in cs { all[i].nodes = nodes }
        var list: [[String: Any]] = []
        if let linked = all[0].entry() { list.append(linked) }
        if let chans = ToneCurve.channelsEntry(Array(all[1...]), wasActive: false) { list.append(chans) }
        return list
    }

    /// The name and crs settings of a Lightroom preset: an .xmp preset (crs attributes, as in a sidecar) or an
    /// .lrtemplate (a Lua table with the settings under value.settings).
    public static func parsePreset(_ text: String, filename: String = "") -> (name: String, crs: [String: String]) {
        let ns = text as NSString
        func first(_ pattern: String) -> String? {
            guard let re = try? NSRegularExpression(pattern: pattern),
                  let m = re.firstMatch(in: text, range: NSRange(location: 0, length: ns.length)), m.numberOfRanges > 1 else { return nil }
            return ns.substring(with: m.range(at: 1))
        }
        if filename.lowercased().hasSuffix(".lrtemplate") || first(#"^\s*(s)\s*=\s*\{"#) != nil {
            let name = first(#"\btitle\s*=\s*"((?:[^"\\]|\\.)*)""#) ?? ""
            guard let settings = text.range(of: "settings"), let open = text[settings.upperBound...].firstIndex(of: "{") else { return (name, [:]) }
            var depth = 0
            var end = text.endIndex
            var i = open
            while i < text.endIndex {
                if text[i] == "{" { depth += 1 } else if text[i] == "}" { depth -= 1; if depth == 0 { end = text.index(after: i); break } }
                i = text.index(after: i)
            }
            return (name, parseLua(String(text[open..<end])))
        }
        let name = first(#"crs:Name="([^"]*)""#) ?? first(#"<crs:Name>\s*<rdf:Alt>\s*<rdf:li[^>]*>([^<]*)</rdf:li>"#) ?? ""
        return (name, parseXMP(text))
    }

    /// Top-level settings from the catalog's Lua-style table. Nested tables (curves, masks) are reported as "{}".
    public static func parseLua(_ text: String) -> [String: String] {
        var out: [String: String] = [:]
        guard let open = text.firstIndex(of: "{") else { return out }
        let chars = Array(text[text.index(after: open)...])
        var i = 0, depth = 0
        var name: String?
        func skipSeparators() { while i < chars.count, chars[i].isWhitespace || chars[i] == "," { i += 1 } }
        func isAtomEnd(_ c: Character) -> Bool { c.isWhitespace || c == "," || c == "{" || c == "}" }
        while true {
            skipSeparators()
            guard i < chars.count else { break }
            let c = chars[i]
            if c == "{" {
                if depth == 0, let n = name {
                    // an empty table says nothing
                    let rest = chars[(i + 1)...].first { !$0.isWhitespace }
                    out[n] = rest == "}" ? "" : "{}"; name = nil
                }
                depth += 1; i += 1
            } else if c == "}" {
                depth -= 1; i += 1
                if depth < 0 { break }
            } else if c == "\"" {
                var s = ""
                i += 1
                while i < chars.count, chars[i] != "\"" {
                    if chars[i] == "\\", i + 1 < chars.count { i += 1 }
                    s.append(chars[i]); i += 1
                }
                i += 1
                if depth == 0, let n = name { out[n] = s; name = nil }
            } else {
                var word = ""
                while i < chars.count, !isAtomEnd(chars[i]), chars[i] != "=" { word.append(chars[i]); i += 1 }
                var j = i
                while j < chars.count, chars[j].isWhitespace { j += 1 }
                let isKey = j < chars.count && chars[j] == "=" && !word.isEmpty
                    && (word.first!.isLetter || word.first == "_")
                if isKey {
                    i = j + 1
                    if depth == 0 { name = word }
                } else {
                    if word.isEmpty { i += 1; continue }       // a stray "=": step over it
                    if depth == 0, let n = name { out[n] = word; name = nil }
                }
            }
        }
        // a tone curve is a flat list of numbers: x, y, x, y, ...
        if let re = try? NSRegularExpression(pattern: #"\b(ToneCurvePV2012(?:Red|Green|Blue)?)\s*=\s*\{([^{}]*)\}"#),
           let num = try? NSRegularExpression(pattern: #"-?\d+(?:\.\d+)?"#) {
            let ns = text as NSString
            for m in re.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
                let body = ns.substring(with: m.range(at: 2)) as NSString
                let nums = num.matches(in: body as String, range: NSRange(location: 0, length: body.length)).map { body.substring(with: $0.range) }
                if nums.count >= 4, nums.count % 2 == 0 {
                    out[ns.substring(with: m.range(at: 1))] = stride(from: 0, to: nums.count, by: 2).map { nums[$0] + "," + nums[$0 + 1] }.joined(separator: ";")
                }
            }
        }
        return out
    }

    private static func number(_ s: String) -> Double? { Double(s.replacingOccurrences(of: "+", with: "")) }

    static let crop = ["CropLeft": "crop.cx", "CropTop": "crop.cy", "CropRight": "crop.cw", "CropBottom": "crop.ch"]

    /// Slider values (only those that differ from neutral) and the settings with no slider here.
    /// Values are clamped to each slider's range.
    /// A preset keeps a setting at its neutral (`keepNeutral`): there it says to put that slider back.
    public static func toValues(_ crs: [String: String], keepNeutral: Bool = false) -> (values: [String: Double], unmapped: [String]) {
        var values: [String: Double] = [:]
        var unmapped = Set<String>()
        if crs["HasCrop"]?.lowercased() == "true" {
            // Lightroom's crop edges are fractions of the frame; the crop sliders are percentages
            for (name, key) in crop {
                if let n = crs[name].flatMap(number), let slider = Develop.param(key) {
                    let v = max(slider.lo, min(slider.hi, n * 100))
                    if v != slider.neutral { values[key] = v }
                }
            }
            if let a = crs["CropAngle"].flatMap(number), a != 0 { unmapped.insert("CropAngle") }
        }
        for (name, raw) in crs {
            if bookkeeping.contains(name) || ["Camera", "Lens", "Crop", "Orientation"].contains(where: name.hasPrefix) { continue }
            if curveNames.contains(name), parseCurve(raw) != nil { continue }   // carried over by toCurves
            let n = number(raw)
            if name == "Temperature" {
                if let num = n, num >= 2000 { values[Develop.absTemperature] = max(2000, min(11000, num)) }   // absolute Kelvin, on a raw photo
                else if n != nil { unmapped.insert(name) }                                                    // a relative value on a non-raw photo
                continue
            }
            if name == "Tint", let tint = n, let temperature = crs["Temperature"], (number(temperature) ?? 0) >= 2000 {
                values["channelmixerrgb.rel_tint"] = max(-150, min(150, tint))   // goes with the absolute Kelvin
                continue
            }
            if let target = map[name], let num = n {
                guard let slider = Develop.param(target.key) else { unmapped.insert(name); continue }
                let v = max(slider.lo, min(slider.hi, num * target.scale))
                if v != slider.neutral || keepNeutral { values[target.key] = v }
            } else if raw == "false" || (n != nil && n == (untouched[name] ?? 0)) {
                continue   // an off switch or an untouched setting
            } else if !["0", "0.0", "+0", ""].contains(raw) {
                unmapped.insert(name)
            }
        }
        if (crs["ConvertToGrayscale"] ?? "").lowercased() == "true" {
            // a black and white photo: no color left. The channel mixer behind Lightroom's B&W look has no counterpart
            for key in ["colorbalancergb.saturation_global", "colorbalancergb.chroma_global"] {
                if let slider = Develop.param(key) { values[key] = slider.lo }
            }
            if grayMixer.contains(where: { (number(crs[$0] ?? "") ?? 0) != 0 }) { unmapped.insert("GrayMixer") }
        }
        return (values, unmapped.sorted())
    }

    static let grayMixer = ["Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"].map { "GrayMixer" + $0 }

    /// One photo's settings. `copy` is nil for the photo itself, and a virtual copy's name for a virtual copy.
    public struct Entry: Sendable {
        public let path: String
        public let crs: [String: String]
        public let copy: String?
        public init(path: String, crs: [String: String], copy: String? = nil) { self.path = path; self.crs = crs; self.copy = copy }
    }

    /// Each Lightroom sidecar in a folder, with the photo it belongs to.
    public static func fromFolder(_ folder: String) -> [Entry] {
        let fm = FileManager.default
        let names = ((try? fm.contentsOfDirectory(atPath: folder)) ?? []).sorted()
        var out: [Entry] = []
        for name in names where name.lowercased().hasSuffix(".xmp") {
            let stem = (name as NSString).deletingPathExtension
            if !(stem as NSString).pathExtension.isEmpty { continue }     // name.jpg.xmp is Lighthouse's own sidecar
            let url = URL(fileURLWithPath: folder).appendingPathComponent(name)
            guard let text = try? String(contentsOf: url, encoding: .utf8) else { continue }
            let crs = parseXMP(text)
            if crs.isEmpty { continue }
            if let photo = names.first(where: { ($0 as NSString).deletingPathExtension == stem && !$0.lowercased().hasSuffix(".xmp") }) {
                out.append(Entry(path: (folder as NSString).appendingPathComponent(photo), crs: crs))
            }
        }
        return out
    }

    /// Where a catalog entry carries the raw settings text (for the masks) and the picture's aspect, beside the plain settings.
    static let localKey = "_local", aspectKey = "_aspect"

    private static let catalogQuery = """
        SELECT rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension, d.text, %@, %@
        FROM Adobe_imageDevelopSettings d
        JOIN Adobe_images i ON i.id_local = d.image
        JOIN AgLibraryFile f ON f.id_local = i.rootFile
        JOIN AgLibraryFolder fo ON fo.id_local = f.folder
        JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
        """

    /// Each photo's settings from a Lightroom catalog; `pathMap` rewrites a moved folder prefix.
    public static func fromCatalog(_ catalog: String, pathMap: (old: String, new: String)? = nil) -> [Entry] {
        var db: OpaquePointer?
        guard sqlite3_open_v2(catalog, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { sqlite3_close(db); return [] }
        defer { sqlite3_close(db) }
        var cols = Set<String>()
        var info: OpaquePointer?
        if sqlite3_prepare_v2(db, "PRAGMA table_info(Adobe_images)", -1, &info, nil) == SQLITE_OK {
            while sqlite3_step(info) == SQLITE_ROW { if let n = sqlite3_column_text(info, 1) { cols.insert(String(cString: n)) } }
        }
        sqlite3_finalize(info)
        let copyColumn = cols.isSuperset(of: ["masterImage", "copyName"])
            ? "CASE WHEN i.masterImage IS NOT NULL AND i.masterImage != i.id_local THEN COALESCE(i.copyName, '') END" : "NULL"
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, String(format: catalogQuery, copyColumn,
                                                                   cols.isSuperset(of: ["fileWidth", "fileHeight"]) ? "i.fileWidth, i.fileHeight" : "NULL, NULL"), -1, &stmt, nil) == SQLITE_OK else { return [] }
        defer { sqlite3_finalize(stmt) }
        func text(_ col: Int32) -> String { sqlite3_column_text(stmt, col).map { String(cString: $0) } ?? "" }
        var out: [Entry] = []
        while sqlite3_step(stmt) == SQLITE_ROW {
            var folder = text(0) + text(1)
            if let map = pathMap, folder.hasPrefix(map.old) { folder = map.new + folder.dropFirst(map.old.count) }
            let copy: String? = sqlite3_column_type(stmt, 5) == SQLITE_NULL ? nil : text(5)
            var crs = parseLua(text(4))
            if text(4).contains("MaskGroupBasedCorrections") {
                let w = sqlite3_column_double(stmt, 6), h = sqlite3_column_double(stmt, 7)
                crs[localKey] = text(4)
                crs[aspectKey] = String(w > 0 && h > 0 ? w / h : 1.5)
            }
            out.append(Entry(path: folder + text(2) + "." + text(3), crs: crs, copy: copy))
        }
        return out
    }

    /// What the engine puts in a history by itself the first time it opens a picture (a thumbnail is enough).
    static let autoApplied: Set<String> = ["colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic", "highlights",
                                           "temperature", "channelmixerrgb", "filmicrgb", "sigmoid"]

    /// True when the history holds a step beyond the modules the engine applies on its own.
    public static func isEdited(_ history: [[String: Any]]) -> Bool {
        history.contains { !autoApplied.contains($0["operation"] as? String ?? "") }
    }

    /// Apply each entry to its library photo. Returns a count by outcome, and the lines worth showing.
    public static func apply(_ entries: [Entry], using engine: Engine, dryRun: Bool = false, force: Bool = false)
        async -> (counts: [String: Int], log: [String]) {
        var counts = ["applied": 0, "skipped": 0, "not in library": 0, "nothing to apply": 0, "virtual copies": 0]
        var log: [String] = []
        var ids: [String: Int] = [:]
        var hasCopies = Set<String>()
        if let r = try? await engine.call("list_images", [:]), let list = try? r.decodeJSON() as? [[String: Any]] {
            for im in list {
                guard let p = im["path"] as? String, let id = im["imgid"] as? Int else { continue }
                let key = URL(fileURLWithPath: p).standardizedFileURL.path
                if (im["version"] as? Int ?? 0) > 0 { hasCopies.insert(key) } else { ids[key] = id }
            }
        }
        for e in entries {
            let file = (e.path as NSString).lastPathComponent
            let key = URL(fileURLWithPath: e.path).standardizedFileURL.path
            guard var id = ids[key] else {
                counts["not in library"]! += 1; log.append("not in library: " + e.path); continue
            }
            var crs = e.crs
            let lua = crs.removeValue(forKey: localKey)
            let aspect = crs.removeValue(forKey: aspectKey).flatMap(Double.init) ?? 1.5
            crs.removeValue(forKey: "MaskGroupBasedCorrections")
            let (locals, unread) = lua.map { LightroomLocal.adjustments($0, aspect: aspect) } ?? ([], [])
            let (values, plain) = toValues(crs)
            let unmapped = plain + unread.map { "local mask " + $0 }
            if !unmapped.isEmpty { log.append("\(file): no equivalent for \(unmapped.joined(separator: ", "))") }
            let curves = curveStack(crs)
            if values.isEmpty && curves.isEmpty && locals.isEmpty { counts["nothing to apply"]! += 1; continue }
            if e.copy != nil {
                if hasCopies.contains(key) { counts["skipped"]! += 1; log.append("already has virtual copies, left alone: " + file); continue }
                if dryRun { counts["virtual copies"]! += 1; continue }
                guard let made = try? await engine.call("duplicate_image", ["imgid": id]), !made.isError,
                      let info = try? made.decodeJSON() as? [String: Any], let copyId = info["imgid"] as? Int else {
                    log.append("could not make a virtual copy of \(file)"); continue
                }
                id = copyId
                counts["virtual copies"]! += 1
            }
            if !force, e.copy == nil, let r = try? await engine.call("get_history", ["imgid": id]),
               let h = try? r.decodeJSON() as? [[String: Any]], isEdited(h) {
                counts["skipped"]! += 1; log.append("already edited, left alone: " + file); continue
            }
            if !dryRun {
                var all = Develop.neutralValues()
                for (k, v) in values { all[k] = v }
                let r = try? await engine.call("render", ["input": ["imgid": id], "width": 64, "height": 64,
                                                          "stack": curves + Develop.stack(for: all) + LocalAdjustment.stack(locals)])
                if r == nil || r!.isError { log.append("could not apply to \(file): \(r?.text ?? "engine error")"); continue }
            }
            counts["applied"]! += 1
        }
        return (counts, log)
    }

    // MARK: - collections

    public static let collectionTag = "Lightroom|Collections|"

    /// The catalog's collections as collection path -> photo paths, and the names of its smart collections (saved
    /// searches Lightroom evaluates itself, so they cannot be copied). A collection inside a set is "Set|Collection".
    public static func collections(inCatalog catalog: String, pathMap: (old: String, new: String)? = nil)
        -> (collections: [String: [String]], smart: [String]) {
        var db: OpaquePointer?
        guard sqlite3_open_v2(catalog, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { sqlite3_close(db); return ([:], []) }
        defer { sqlite3_close(db) }
        func rows(_ sql: String, _ read: (OpaquePointer) -> Void) -> Bool {
            var st: OpaquePointer?
            guard sqlite3_prepare_v2(db, sql, -1, &st, nil) == SQLITE_OK, let stmt = st else { sqlite3_finalize(st); return false }
            defer { sqlite3_finalize(stmt) }
            while sqlite3_step(stmt) == SQLITE_ROW { read(stmt) }
            return true
        }
        func text(_ st: OpaquePointer, _ c: Int32) -> String { sqlite3_column_text(st, c).map { String(cString: $0) } ?? "" }
        var info: [Int: (name: String, kind: String, parent: Int?)] = [:]
        guard rows("SELECT id_local, name, creationId, parent FROM AgLibraryCollection", { st in
            info[Int(sqlite3_column_int(st, 0))] = (text(st, 1), text(st, 2),
                                                    sqlite3_column_type(st, 3) == SQLITE_NULL ? nil : Int(sqlite3_column_int(st, 3)))
        }) else { return ([:], []) }
        func path(_ id: Int) -> String {
            var names: [String] = [], seen = Set<Int>(), cur: Int? = id
            while let c = cur, let r = info[c], !seen.contains(c) { seen.insert(c); names.append(r.name.replacingOccurrences(of: "|", with: "/")); cur = r.parent }
            return names.reversed().joined(separator: "|")
        }
        var out: [String: [String]] = [:]
        _ = rows("""
            SELECT ci.collection, rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension FROM AgLibraryCollectionImage ci
            JOIN Adobe_images i ON i.id_local = ci.image JOIN AgLibraryFile f ON f.id_local = i.rootFile
            JOIN AgLibraryFolder fo ON fo.id_local = f.folder JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
            """, { st in
            let id = Int(sqlite3_column_int(st, 0))
            guard info[id]?.kind == "com.adobe.ag.library.collection" else { return }
            var folder = text(st, 1) + text(st, 2)
            if let map = pathMap, folder.hasPrefix(map.old) { folder = map.new + folder.dropFirst(map.old.count) }
            out[path(id), default: []].append(folder + text(st, 3) + "." + text(st, 4))
        })
        // smart collections whose rules are understood are evaluated now and kept as ordinary collections
        var contents: [Int: String] = [:]
        _ = rows("SELECT collection, content FROM AgLibraryCollectionContent", { st in contents[Int(sqlite3_column_int(st, 0))] = text(st, 1) })
        var images: [SmartRules.Image] = []
        _ = rows("""
            SELECT i.id_local, i.rating, i.colorLabels, i.pick, i.captureTime, i.touchTime, i.fileFormat,
                   (SELECT COUNT(*) FROM AgLibraryKeywordImage k WHERE k.image = i.id_local),
                   rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension
            FROM Adobe_images i JOIN AgLibraryFile f ON f.id_local = i.rootFile
            JOIN AgLibraryFolder fo ON fo.id_local = f.folder JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
            """, { st in
            var folder = text(st, 8) + text(st, 9)
            if let map = pathMap, folder.hasPrefix(map.old) { folder = map.new + folder.dropFirst(map.old.count) }
            images.append(SmartRules.Image(
                id: Int(sqlite3_column_int(st, 0)), rating: sqlite3_column_double(st, 1), label: text(st, 2),
                pick: sqlite3_column_double(st, 3), capture: SmartRules.seconds(text(st, 4)),
                touch: sqlite3_column_type(st, 5) == SQLITE_NULL ? nil : sqlite3_column_double(st, 5) + SmartRules.lightroomEpoch,
                format: text(st, 6), keywords: Int(sqlite3_column_int(st, 7)),
                path: folder + text(st, 10) + "." + text(st, 11)))
        })
        var smart: [String] = []
        for (id, rec) in info.sorted(by: { $0.value.name < $1.value.name }) where rec.kind.contains("smart_collection") {
            if let ids = SmartRules.members(contents[id] ?? "", images: images, now: Date().timeIntervalSince1970) {
                let byID = Dictionary(images.map { ($0.id, $0.path) }, uniquingKeysWith: { a, _ in a })
                out[path(id)] = ids.compactMap { byID[$0] }
            } else {
                smart.append(rec.name)
            }
        }
        return (out, smart.sorted())
    }

    /// Tag each collection's photos "Lightroom|Collections|<path>". Returns how many collections and photos were tagged.
    public static func applyCollections(_ collections: [String: [String]], using engine: Engine)
        async -> (collections: Int, photos: Int, log: [String]) {
        var ids: [String: Int] = [:]
        if let r = try? await engine.call("list_images", [:]), let list = try? r.decodeJSON() as? [[String: Any]] {
            for im in list where (im["version"] as? Int ?? 0) == 0 {
                if let p = im["path"] as? String, let id = im["imgid"] as? Int { ids[URL(fileURLWithPath: p).standardizedFileURL.path] = id }
            }
        }
        var done = 0, tagged = 0
        var log: [String] = []
        for (name, paths) in collections.sorted(by: { $0.key < $1.key }) {
            let found = Set(paths.compactMap { ids[URL(fileURLWithPath: $0).standardizedFileURL.path] }).sorted()
            if found.isEmpty { log.append("collection \(name): none of its photos are in the library"); continue }
            guard let r = try? await engine.call("tag_images", ["imgids": found, "tags": [collectionTag + name]]), !r.isError else {
                log.append("could not tag \(name)"); continue
            }
            done += 1; tagged += found.count
        }
        return (done, tagged, log)
    }
}

/// Lightroom's smart collections are saved searches. The ones with simple rules are evaluated when a catalog is
/// imported; anything else is left out and named in the import summary.
public enum SmartRules {
    public struct Image {
        public var id: Int
        public var rating: Double
        public var label: String
        public var pick: Double
        public var capture: Double?
        public var touch: Double?
        public var format: String
        public var keywords: Int
        public var path: String
        public init(id: Int, rating: Double, label: String, pick: Double, capture: Double?, touch: Double?,
                    format: String, keywords: Int, path: String) {
            self.id = id; self.rating = rating; self.label = label; self.pick = pick; self.capture = capture
            self.touch = touch; self.format = format; self.keywords = keywords; self.path = path
        }
    }

    public static let lightroomEpoch = 978307200.0     // 2001-01-01 in Unix time; touchTime counts seconds from it
    static let labels = [1: "Red", 2: "Yellow", 3: "Green", 4: "Blue", 5: "Purple"]
    static let video: Set<String> = ["MOV", "MP4", "M4V", "AVI", "MTS", "MPG", "MPEG", "3GP", "VIDEO"]
    static let unitDays: [String: Double] = ["days": 1, "weeks": 7, "months": 30.44, "years": 365.25]

    private static let dateFormats: [DateFormatter] = ["yyyy-MM-dd'T'HH:mm:ss.SSS", "yyyy-MM-dd'T'HH:mm:ss"].map {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = $0
        return f
    }

    /// A catalog's local ISO capture time as Unix seconds.
    public static func seconds(_ text: String) -> Double? {
        for f in dateFormats { if let d = f.date(from: text) { return d.timeIntervalSince1970 } }
        return nil
    }

    /// The rules and how they combine from a smart collection's Lua table, or nil when it holds anything but a flat list.
    public static func parse(_ text: String) -> (rules: [[String: String]], combine: String)? {
        let body = text.firstIndex(of: "=").map { String(text[text.index(after: $0)...]) } ?? text
        let ns = body as NSString
        let whole = NSRange(location: 0, length: ns.length)
        guard let blocks = try? NSRegularExpression(pattern: "\\{([^{}]*)\\}"),
              let fields = try? NSRegularExpression(pattern: "(\\w+)\\s*=\\s*(\"[^\"]*\"|[-\\d.]+)"),
              let combineRe = try? NSRegularExpression(pattern: "combine\\s*=\\s*\"(\\w+)\"") else { return nil }
        var rules: [[String: String]] = []
        for m in blocks.matches(in: body, range: whole) {
            let block = ns.substring(with: m.range(at: 1)) as NSString
            var rule: [String: String] = [:]
            for f in fields.matches(in: block as String, range: NSRange(location: 0, length: block.length)) {
                var value = block.substring(with: f.range(at: 2))
                if value.hasPrefix("\"") { value = String(value.dropFirst().dropLast()) }
                rule[block.substring(with: f.range(at: 1))] = value
            }
            if rule["criteria"] != nil { rules.append(rule) }
        }
        if body.filter({ $0 == "{" }).count > 1 + rules.count { return nil }      // a group inside a group
        var combine = "intersect"
        if let m = combineRe.firstMatch(in: body, range: whole) { combine = ns.substring(with: m.range(at: 1)) }
        return (rules, combine)
    }

    static func compare(_ have: Double, _ op: String, _ want: Double) -> Bool? {
        switch op {
        case "==": return have == want
        case "!=": return have != want
        case ">": return have > want
        case ">=": return have >= want
        case "<": return have < want
        case "<=": return have <= want
        default: return nil
        }
    }

    /// True or false for one rule on one photo, or nil when the rule is not understood.
    static func matches(_ rule: [String: String], _ img: Image, now: Double) -> Bool? {
        let op = rule["operation"] ?? "", value = rule["value"].flatMap { Double($0) }
        switch rule["criteria"] ?? "" {
        case "rating": return value.flatMap { compare(img.rating, op, $0) }
        case "pick": return value.flatMap { compare(img.pick, op, $0) }
        case "labelColor":
            guard let v = value, op == "==" || op == "!=" else { return nil }
            return op == "==" ? img.label == (labels[Int(v)] ?? "") : img.label != (labels[Int(v)] ?? "")
        case "keywords":
            switch op { case "empty": return img.keywords == 0; case "notEmpty": return img.keywords > 0; default: return nil }
        case "fileFormat":
            guard let v = rule["value"], op == "==" || op == "!=" else { return nil }
            let fmt = img.format.uppercased()
            let same = v.uppercased() == "VIDEO" ? video.contains(fmt) : fmt == v.uppercased()
            return op == "==" ? same : !same
        case let crit where crit == "captureTime" || crit == "touchTime":
            guard op == "inLast", let v = value, let days = unitDays[rule["value_units"] ?? ""] else { return nil }
            guard let when = crit == "captureTime" ? img.capture : img.touch else { return false }
            return now - days * 86400 * v <= when && when <= now
        default: return nil
        }
    }

    /// The ids of the photos a smart collection holds, or nil when its rules are beyond this evaluator.
    public static func members(_ text: String, images: [Image], now: Double) -> [Int]? {
        guard let parsed = parse(text), !parsed.rules.isEmpty else { return nil }
        var found: [Int] = []
        for img in images {
            var verdicts: [Bool] = []
            for r in parsed.rules {
                guard let v = matches(r, img, now: now) else { return nil }
                verdicts.append(v)
            }
            if parsed.combine == "union" ? verdicts.contains(true) : !verdicts.contains(false) { found.append(img.id) }
        }
        return found
    }
}

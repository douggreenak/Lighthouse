import CoreGraphics
import Foundation
import ImageIO

/// RGB histogram of a rendered preview, plus how much of it is clipped.
public struct Histogram: Sendable {
    public var red = [Int](repeating: 0, count: 256)
    public var green = [Int](repeating: 0, count: 256)
    public var blue = [Int](repeating: 0, count: 256)
    public var pixels = 0
    public var clippedShadows = 0       // pixels with every channel at 0
    public var clippedHighlights = 0    // pixels with any channel at 255

    public var maxCount: Int { max(red.max() ?? 0, green.max() ?? 0, blue.max() ?? 0, 1) }
    public var shadowFraction: Double { pixels == 0 ? 0 : Double(clippedShadows) / Double(pixels) }
    public var highlightFraction: Double { pixels == 0 ? 0 : Double(clippedHighlights) / Double(pixels) }

    /// From encoded image data (the engine's PNG). Reads at most ~512 px across.
    public static func from(imageData data: Data) -> Histogram? {
        guard let src = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        let opts: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                     kCGImageSourceThumbnailMaxPixelSize: 512,
                                     kCGImageSourceCreateThumbnailWithTransform: true]
        guard let img = CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary) else { return nil }
        return from(cgImage: img)
    }

    public static func from(cgImage img: CGImage) -> Histogram? {
        let w = img.width, h = img.height
        guard w > 0, h > 0 else { return nil }
        var buf = [UInt8](repeating: 0, count: w * h * 4)
        let ok = buf.withUnsafeMutableBytes { raw -> Bool in
            guard let ctx = CGContext(data: raw.baseAddress, width: w, height: h, bitsPerComponent: 8,
                                      bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            ctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
            return true
        }
        guard ok else { return nil }
        var hist = Histogram()
        hist.pixels = w * h
        var i = 0
        while i < buf.count {
            let r = Int(buf[i]), g = Int(buf[i + 1]), b = Int(buf[i + 2])
            hist.red[r] += 1; hist.green[g] += 1; hist.blue[b] += 1
            if r == 255 || g == 255 || b == 255 { hist.clippedHighlights += 1 }
            if r == 0 && g == 0 && b == 0 { hist.clippedShadows += 1 }
            i += 4
        }
        return hist
    }

    /// A copy of the picture with clipped areas painted: highlights red, shadows blue
    /// (what Lightroom's J key shows). nil when the data cannot be read.
    public static func clippingOverlay(imageData data: Data) -> CGImage? {
        guard let src = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        let opts: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                     kCGImageSourceThumbnailMaxPixelSize: 1600,
                                     kCGImageSourceCreateThumbnailWithTransform: true]
        guard let img = CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary) else { return nil }
        let w = img.width, h = img.height
        var buf = [UInt8](repeating: 0, count: w * h * 4)
        let drawn = buf.withUnsafeMutableBytes { raw -> Bool in
            guard let ctx = CGContext(data: raw.baseAddress, width: w, height: h, bitsPerComponent: 8,
                                      bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            ctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
            return true
        }
        guard drawn else { return nil }
        var out = [UInt8](repeating: 0, count: w * h * 4)
        var i = 0
        while i < buf.count {
            let r = buf[i], g = buf[i + 1], b = buf[i + 2]
            if r == 255 || g == 255 || b == 255 { out[i] = 255; out[i + 3] = 255 }
            else if r == 0 && g == 0 && b == 0 { out[i + 2] = 255; out[i + 3] = 255 }
            i += 4
        }
        return out.withUnsafeMutableBytes { raw -> CGImage? in
            CGContext(data: raw.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                      space: CGColorSpaceCreateDeviceRGB(),
                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)?.makeImage()
        }
    }
}

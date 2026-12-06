import Foundation

/// Which photo a slideshow shows and when it moves on. The same rules as the Linux client's `slideshow_state.py`.
public struct SlideshowState<Item> {
    public static var intervals: [Int] { [2, 3, 5, 8, 12] }      // seconds a photo stays up

    public private(set) var items: [Item]
    public private(set) var index = 0
    public let loop: Bool
    public private(set) var playing = true
    public var interval: Int

    public init(_ items: [Item], interval: Int = 5, shuffle: Bool = false, loop: Bool = true, seed: UInt64? = nil) {
        if shuffle {
            var rng: any RandomNumberGenerator = seed.map { SeededGenerator(seed: $0) as any RandomNumberGenerator } ?? SystemRandomNumberGenerator()
            self.items = items.shuffled(using: &rng)
        } else {
            self.items = items
        }
        self.loop = loop
        self.interval = Self.intervals.contains(interval) ? interval : 5
    }

    public var current: Item? { items.isEmpty ? nil : items[index] }
    public var position: String { items.isEmpty ? "0 / 0" : "\(index + 1) / \(items.count)" }

    /// Move on one photo; false when a show that does not loop was already on its last.
    @discardableResult public mutating func next() -> Bool {
        if items.isEmpty { return false }
        if index + 1 < items.count { index += 1; return true }
        if loop { index = 0; return true }
        playing = false
        return false
    }

    @discardableResult public mutating func prev() -> Bool {
        if items.isEmpty { return false }
        if index > 0 { index -= 1 } else if loop { index = items.count - 1 }
        return true
    }

    @discardableResult public mutating func toggle() -> Bool { playing.toggle(); return playing }

    public mutating func faster() { let i = Self.intervals.firstIndex(of: interval) ?? 2; interval = Self.intervals[max(i - 1, 0)] }
    public mutating func slower() { let i = Self.intervals.firstIndex(of: interval) ?? 2; interval = Self.intervals[min(i + 1, Self.intervals.count - 1)] }

    /// The photo after this one, to fetch ahead of time; nil at the end of a show that does not loop.
    public var upcoming: Item? {
        if items.isEmpty { return nil }
        if index + 1 < items.count { return items[index + 1] }
        return loop && items.count > 1 ? items[0] : nil
    }
}

/// A small deterministic generator so a shuffle can be repeated in tests.
struct SeededGenerator: RandomNumberGenerator {
    var state: UInt64
    init(seed: UInt64) { state = seed &+ 0x9E3779B97F4A7C15 }
    mutating func next() -> UInt64 {
        state &+= 0x9E3779B97F4A7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9
        z = (z ^ (z >> 27)) &* 0x94D049BB133111EB
        return z ^ (z >> 31)
    }
}

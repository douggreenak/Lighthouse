/// Stacks: photos shown as one in the grid until the stack is opened.
public enum Stacks {
    /// For each stack with two or more of the listed photos: the photo that stands for it and how many it holds. `photos`
    /// are (id, top of its stack or 0) in the order listed; the top stands for its stack, else the first one listed.
    public static func faces(_ photos: [(id: Int, stack: Int)]) -> [Int: (face: Int, count: Int)] {
        var members: [Int: [Int]] = [:]
        for p in photos where p.stack > 0 { members[p.stack, default: []].append(p.id) }
        var out: [Int: (face: Int, count: Int)] = [:]
        for (top, ids) in members where ids.count > 1 { out[top] = (ids.contains(top) ? top : ids[0], ids.count) }
        return out
    }

    /// The ids of the photos as they came in, a stack where its first photo did: a copy made later is beside its original.
    public static func importOrder(_ photos: [(id: Int, stack: Int)]) -> [Int] {
        var first: [Int: Int] = [:]
        for p in photos where p.stack > 0 { first[p.stack] = min(p.id, first[p.stack] ?? p.id) }
        func key(_ p: (id: Int, stack: Int)) -> (Int, Int, Int) { (first[p.stack] ?? p.id, p.stack == p.id ? 0 : 1, p.id) }
        return photos.sorted { key($0) < key($1) }.map(\.id)
    }
}

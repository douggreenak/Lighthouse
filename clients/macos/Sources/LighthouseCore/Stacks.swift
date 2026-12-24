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
}

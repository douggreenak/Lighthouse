import Foundation
import os

public enum EngineError: Error, LocalizedError {
    case notFound
    case stopped
    case failed(String)

    public var errorDescription: String? {
        switch self {
        case .notFound: return "lighthouse-engine was not found. Set LIGHTHOUSE_ENGINE to its path."
        case .stopped: return "The engine stopped."
        case .failed(let message): return message
        }
    }
}

/// One tool result: JSON text, or an image.
public struct ToolResult: Sendable {
    public var isError = false
    public var cancelled = false
    public var cached: Bool?
    public var text = ""
    public var imageData: Data?
    /// For a preview of a part: x, y, width, height of the part and the whole's size, in the drawing's pixels.
    public var place: [Int]?
    /// The size the photo has at 100%, turned and cropped as it was drawn.
    public var photoSize: [Int]?

    public func decodeJSON() throws -> Any {
        try JSONSerialization.jsonObject(with: Data(text.utf8))
    }
}

/// What a tablet did (see data/remote).
public struct TabletChange: Sendable {
    public let imgid: Int
    public let values: [String: Double]
    public let open: Bool
    public let reload: Bool
    public var before: [String: Double]? = nil      // what the sliders were before this change: one undo step
    public var undo = false                         // the tablet is taking its last change back
    public var mask: [String: Double] = [:]         // sliders of the mask being worked on
    public var kept: Kept? = nil                    // the edits a reset or preset there replaced
    public struct Kept: Sendable { public let snapshot: Int, historyEnd: Int }
}

/// Connection to the Lighthouse engine process (JSON-RPC 2.0 over stdio).
///
/// The engine answers one request at a time but a client may queue several, so
/// `call` is async and many calls can be outstanding. A reader task matches
/// replies to waiting callers by id.
public actor Engine {
    nonisolated(unsafe) private let process = Process()
    nonisolated(unsafe) private let input: FileHandle
    private var nextID = 0
    private var waiting: [Int: CheckedContinuation<ToolResult, Error>] = [:]
    private var stopped = false
    private var sentAt: [Int: ContinuousClock.Instant] = [:]
    /// For measuring: total time between writing a request and reading its reply, and how many were answered.
    public private(set) var replyWaitMs = 0.0
    public private(set) var replyCount = 0
    public private(set) var lineParseMs = 0.0

    /// Looks for the engine: $LIGHTHOUSE_ENGINE, inside the app bundle, next to
    /// the executable, then a build tree.
    public static func locate() -> URL? {
        let fm = FileManager.default
        var candidates: [String] = []
        if let env = ProcessInfo.processInfo.environment["LIGHTHOUSE_ENGINE"] { candidates.append(env) }
        if let aux = Bundle.main.url(forAuxiliaryExecutable: "lighthouse-engine") { candidates.append(aux.path) }
        let exeDir = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent()
        candidates.append(exeDir.appendingPathComponent("lighthouse-engine").path)
        candidates.append("/Applications/Lighthouse.app/Contents/MacOS/lighthouse-engine")
        var dir = URL(fileURLWithPath: fm.currentDirectoryPath)
        for _ in 0..<5 {   // walk up looking for a build tree
            candidates.append(dir.appendingPathComponent("build/bin/lighthouse-engine").path)
            dir.deleteLastPathComponent()
        }
        return candidates.first { fm.isExecutableFile(atPath: $0) }.map { URL(fileURLWithPath: $0) }
    }

    public init(binary: URL? = nil, configDir: URL) async throws {
        guard let exe = binary ?? Engine.locate() else { throw EngineError.notFound }
        try FileManager.default.createDirectory(at: configDir, withIntermediateDirectories: true)

        // a write to an engine that has just died would otherwise kill the whole app with SIGPIPE instead of throwing
        signal(SIGPIPE, SIG_IGN)
        let stdin = Pipe(), stdout = Pipe()
        process.executableURL = exe
        process.arguments = ["--core", "--configdir", configDir.path,
                             "--cachedir", configDir.appendingPathComponent("cache").path]
        // OpenCL compiles every GPU program on the first start of a library (94 s measured on a Windows PC),
        // and the previews are not GPU bound, so it stays off unless asked for.
        if ProcessInfo.processInfo.environment["LIGHTHOUSE_OPENCL"] != "1" { process.arguments! += ["--disable-opencl"] }
        // OpenMP threads that finish early spin, waiting for the next job. Measured on an Intel Mac: a thumbnail cost
        // 223 ms of CPU and 56 ms on the clock; with the threads asleep 64 ms and 45 ms.
        var env = ProcessInfo.processInfo.environment
        if env["OMP_WAIT_POLICY"] == nil { env["OMP_WAIT_POLICY"] = "passive" }
        process.environment = env
        process.standardInput = stdin
        process.standardOutput = stdout
        // what the engine says as it dies (a crash's trace) is kept for the error window and the log beside the library
        let stderr = Pipe()
        process.standardError = stderr
        errorLog = configDir.appendingPathComponent("engine-crash.log")
        let tail = errorTail
        stderr.fileHandleForReading.readabilityHandler = { h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            tail.withLock { $0 = String(($0 + String(decoding: d, as: UTF8.self)).suffix(6000)) }
        }
        input = stdin.fileHandleForWriting
        try process.run()

        let reader = stdout.fileHandleForReading
        Task { [weak self] in
            do {
                // split at newlines only: `lines` also splits at U+2028, U+2029 and U+0085, which may be in a keyword
                var line = [UInt8]()
                for try await byte in reader.bytes {
                    if byte != 0x0A { line.append(byte); continue }
                    await self?.handle(line: String(decoding: line, as: UTF8.self))
                    line.removeAll(keepingCapacity: true)
                }
            } catch {}
            await self?.finish()
        }
        _ = try await request(method: "initialize", params: ["capabilities": ["lighthouse": ["changes": true, "progress": true]]])
    }

    /// Run a tool. A tool that fails is a result with `isError` set; this throws
    /// only when the engine itself is gone or the reply is malformed.
    public func call(_ tool: String, _ arguments: [String: Any] = [:]) async throws -> ToolResult {
        try await request(method: "tools/call", params: ["name": tool, "arguments": arguments])
    }

    /// Safe from any thread; the app calls it as it quits so no engine is left holding the library.
    public nonisolated func close() {
        closing.withLock { $0 = true }
        try? input.close()
        if process.isRunning { process.terminate() }
    }

    /// Close and wait for the process to be gone, so the library is not in use when a copy of it is made.
    public nonisolated func closeAndWait() {
        close()
        let deadline = Date().addingTimeInterval(15)
        while process.isRunning && Date() < deadline { usleep(50_000) }
    }

    // MARK: - plumbing

    private func request(method: String, params: [String: Any]) async throws -> ToolResult {
        if stopped { throw EngineError.stopped }
        nextID += 1
        let id = nextID
        let message: [String: Any] = ["jsonrpc": "2.0", "id": id, "method": method, "params": params]
        var data = try JSONSerialization.data(withJSONObject: message, options: .withoutEscapingSlashes)
        data.append(0x0A)
        return try await withCheckedThrowingContinuation { cont in
            waiting[id] = cont
            sentAt[id] = ContinuousClock.now
            if let f = Engine.ipcLog, method == "tools/call", (params["name"] as? String) == "preview" { Engine.note(f, "C write \(id)") }
            do { try input.write(contentsOf: data) } catch {
                waiting[id] = nil
                cont.resume(throwing: EngineError.stopped)
            }
        }
    }

    /// Say what the open photo's sliders are at, for a tablet that is watching. Nothing comes back.
    public func live(imgid: Int, values: [String: Double] = [:], open: Bool = false) {
        if stopped { return }
        var params: [String: Any] = ["imgid": imgid, "values": values]
        if open { params["open"] = true }
        let message: [String: Any] = ["jsonrpc": "2.0", "method": "lighthouse/live", "params": params]
        guard var data = try? JSONSerialization.data(withJSONObject: message, options: .withoutEscapingSlashes) else { return }
        data.append(0x0A)
        try? input.write(contentsOf: data)
    }

    /// Say which mask is being worked on (nil: none), so that a tablet can show that mask's sliders.
    public func liveMask(imgid: Int, title: String?, values: [String: Double]) {
        if stopped { return }
        let mask: Any = title.map { ["title": $0, "values": values] as [String: Any] } ?? NSNull()
        let message: [String: Any] = ["jsonrpc": "2.0", "method": "lighthouse/live", "params": ["imgid": imgid, "state": ["mask": mask]]]
        guard var data = try? JSONSerialization.data(withJSONObject: message, options: .withoutEscapingSlashes) else { return }
        data.append(0x0A)
        try? input.write(contentsOf: data)
    }

    /// A tablet is moving the sliders or has opened a photo. Called on a background thread.
    public nonisolated(unsafe) var onTablet: (@Sendable (TabletChange) -> Void)?

    /// Called when the library changes, with the kinds of state ("images", "ratings", "labels", "tags", "rolls",
    /// "styles", "history", or "external" for another process's edit).
    public nonisolated(unsafe) var onChange: (@Sendable ([String]) -> Void)?

    /// How far a long job has got: its name (`import_images`) and a fraction from 0 to 1. Called on a background thread.
    public nonisolated(unsafe) var onProgress: (@Sendable (String, Double) -> Void)?

    private func handle(line: String) {
        if let note = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
           note["method"] as? String == "notifications/lighthouse/live" {
            let p = note["params"] as? [String: Any] ?? [:]
            let numbers = { (v: Any?) in (v as? [String: Any])?.compactMapValues { ($0 as? NSNumber)?.doubleValue } }
            var change = TabletChange(imgid: (p["imgid"] as? NSNumber)?.intValue ?? 0, values: numbers(p["values"]) ?? [:],
                                      open: p["open"] as? Bool ?? false, reload: p["reload"] as? Bool ?? false)
            change.before = numbers(p["before"])
            change.undo = p["undo"] as? Bool ?? false
            change.mask = numbers(p["mask"]) ?? [:]
            if let k = p["kept"] as? [String: Any], let id = k["snapshot"] as? Int, let end = k["history_end"] as? Int {
                change.kept = TabletChange.Kept(snapshot: id, historyEnd: end)
            }
            onTablet?(change)
            return
        }
        if let note = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
           note["method"] as? String == "notifications/lighthouse/progress" {
            let p = note["params"] as? [String: Any]
            onProgress?(p?["what"] as? String ?? "", (p?["progress"] as? NSNumber)?.doubleValue ?? 0)
            return
        }
        if let note = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
           note["method"] as? String == "notifications/lighthouse/changed" {
            let what = ((note["params"] as? [String: Any])?["what"] as? [String]) ?? []
            onChange?(what)
            return
        }
        let parseStart = ContinuousClock.now
        if let f = Engine.ipcLog, let r = line.range(of: "\"id\":") { Engine.note(f, "C read \(Int(line[r.upperBound...].prefix(while: { $0.isNumber })) ?? -1)") }
        guard let obj = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
              let id = obj["id"] as? Int, let cont = waiting.removeValue(forKey: id) else { return }
        if let t = sentAt.removeValue(forKey: id) {
            let d = ContinuousClock.now - t, p = ContinuousClock.now - parseStart
            replyWaitMs += Double(d.components.seconds) * 1000 + Double(d.components.attoseconds) / 1e15
            lineParseMs += Double(p.components.seconds) * 1000 + Double(p.components.attoseconds) / 1e15
            replyCount += 1
        }
        if let err = obj["error"] as? [String: Any] {
            cont.resume(throwing: EngineError.failed(err["message"] as? String ?? "error"))
            return
        }
        cont.resume(returning: Engine.parseResult(obj["result"] as? [String: Any] ?? [:]))
    }

    /// Called once when the engine ends without `close()` having been asked for (a crash).
    public nonisolated(unsafe) var onStopped: (@Sendable () -> Void)?
    private nonisolated let closing = OSAllocatedUnfairLock(initialState: false)
    private nonisolated let errorTail = OSAllocatedUnfairLock(initialState: "")
    nonisolated(unsafe) private var errorLog: URL?
    /// How the engine ended, once `onStopped` has been called: its exit status and last words.
    public nonisolated(unsafe) private(set) var deathReason = ""

    /// The sentence for an engine that ended: the exit status or signal, then what it wrote on its error stream.
    nonisolated static func describeDeath(status: Int32, signalled: Bool, tail: String) -> String {
        let how: String
        if signalled { how = "The engine was ended by signal \(status) (\(signalName(status)))." }
        else { how = "The engine exited with status \(status)." }
        let rest = tail.split(separator: "\n").map(String.init).filter { !$0.trimmingCharacters(in: .whitespaces).isEmpty }.joined(separator: "\n")
        return rest.isEmpty ? how : how + "\n\n" + rest
    }

    nonisolated static func signalName(_ n: Int32) -> String {
        [SIGSEGV: "SIGSEGV", SIGABRT: "SIGABRT", SIGKILL: "SIGKILL", SIGBUS: "SIGBUS", SIGILL: "SIGILL", SIGFPE: "SIGFPE", SIGTERM: "SIGTERM", SIGPIPE: "SIGPIPE"][n] ?? "signal"
    }

    private nonisolated func recordDeath() {
        let deadline = Date().addingTimeInterval(3)
        while process.isRunning && Date() < deadline { usleep(50_000) }
        guard !process.isRunning else { deathReason = "The engine stopped answering."; return }
        Thread.sleep(forTimeInterval: 0.1)         // the last lines on stderr are still arriving
        deathReason = Engine.describeDeath(status: process.terminationStatus, signalled: process.terminationReason == .uncaughtSignal,
                                           tail: errorTail.withLock { $0 })
        if let log = errorLog {
            let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
            let entry = "\(f.string(from: Date()))  " + deathReason.replacingOccurrences(of: "\n", with: "\n    ") + "\n"
            if let h = FileHandle(forWritingAtPath: log.path) ?? { FileManager.default.createFile(atPath: log.path, contents: nil); return FileHandle(forWritingAtPath: log.path) }() {
                h.seekToEndOfFile(); h.write(Data(entry.utf8)); try? h.close()
            }
        }
    }

    private func finish() {
        stopped = true
        if !closing.withLock({ $0 }) { recordDeath(); onStopped?() }
        let all = waiting
        waiting = [:]
        for (_, cont) in all { cont.resume(throwing: EngineError.stopped) }
    }

    static let ipcLog = ProcessInfo.processInfo.environment["LIGHTHOUSE_TIMING_IPC"]
    static func note(_ file: String, _ text: String) {
        let us = Int(Date().timeIntervalSince1970 * 1_000_000)
        if let h = FileHandle(forWritingAtPath: file) ?? { FileManager.default.createFile(atPath: file, contents: nil); return FileHandle(forWritingAtPath: file) }() {
            h.seekToEndOfFile(); h.write(Data("\(text) \(us)\n".utf8)); try? h.close()
        }
    }

    static func parseResult(_ result: [String: Any]) -> ToolResult {
        var r = ToolResult()
        r.isError = result["isError"] as? Bool ?? false
        r.cancelled = result["cancelled"] as? Bool ?? false
        r.cached = result["cached"] as? Bool
        r.place = (result["place"] as? [NSNumber])?.map(\.intValue)
        r.photoSize = (result["photo"] as? [NSNumber])?.map(\.intValue)
        if let block = (result["content"] as? [[String: Any]])?.first {
            r.text = block["text"] as? String ?? ""
            if block["type"] as? String == "image", let b64 = block["data"] as? String {
                r.imageData = Data(base64Encoded: b64)
            }
        }
        return r
    }
}

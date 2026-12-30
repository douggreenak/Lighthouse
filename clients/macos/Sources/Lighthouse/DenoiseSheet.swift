import LighthouseCore
import SwiftUI

/// What the AI Denoise sheet was opened for.
struct DenoiseRequest: Identifiable {
    let id = UUID()
    var ids: [Int]
    var skipped: Int         // picked photos that are not raw
    var haveModel: Bool
    var enlarge = false      // Super Resolution, in the same sheet
}

struct DenoiseSheet: View {
    @Environment(LibraryModel.self) private var library
    let request: DenoiseRequest
    @AppStorage("denoiseAmount") private var amount = 100.0

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(request.enlarge ? "Super Resolution" : "AI Denoise").font(.title2.weight(.semibold))
            Group {
                if request.enlarge {
                    Text("Makes a copy of \(request.ids.count == 1 ? "this photo" : "each of the \(request.ids.count) photos") twice as wide and twice as high, edits included, and stacks it with the original. This can take several minutes for each photo; you can go on working.")
                } else {
                    Text("Makes a clean copy of \(request.ids.count == 1 ? "this photo" : "each of the \(request.ids.count) photos"), with the same edits, and stacks it with the original. This takes from half a minute to a few minutes for each photo; you can go on working.")
                }
                if request.skipped > 0 {
                    Text("\(request.skipped) of the photos you picked \(request.skipped == 1 ? "is" : "are") not raw and will be left out.")
                }
                if !request.haveModel {
                    Text("The first time, a 55 MB model is downloaded from GitHub. It runs on this computer: your photos are not sent anywhere.")
                }
            }
            .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if !request.enlarge {
                HStack(spacing: 12) {
                    Text("Amount")
                    Slider(value: $amount, in: 10...100).accessibilityLabel("Amount")
                    Text("\(Int(amount))%").monospacedDigit().frame(width: 44, alignment: .trailing)
                }
            }
            HStack {
                Spacer()
                Button("Cancel") { library.denoiseRequest = nil }.keyboardShortcut(.cancelAction)
                Button(request.haveModel ? (request.enlarge ? "Enlarge" : "Denoise") : (request.enlarge ? "Download and Enlarge" : "Download and Denoise")) {
                    library.denoiseRequest = nil
                    Task { await library.denoise(request, amount: amount) }
                }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 460)
    }
}

/// How far it is, with a button to stop it, below the photos and the editor alike.
struct DenoiseBar: View {
    @Environment(LibraryModel.self) private var library

    var body: some View {
        if let run = library.denoising {
            let now = run.progress
            HStack(spacing: 12) {
                Text(run.cancelled ? "Stopping…" : now.text).monospacedDigit()
                ProgressView(value: now.fraction)
                Button("Stop") { library.denoising?.cancelled = true }
                    .disabled(run.cancelled || run.downloading != nil)
                    .help("Stop. The photos already done stay.")
            }
            .padding(.horizontal, 12).padding(.vertical, 6)
            .background(.bar)
        }
    }
}

extension LibraryModel {
    /// For the photo in the editor, or the picked ones.
    func askDenoise() async {
        guard denoising == nil else { message = "Photos are already being denoised"; return }
        let photos = opened.map { [$0] } ?? selectedPhotos
        let raws = photos.filter { DenoiseRun.isRaw($0.path) }
        guard !raws.isEmpty else {
            message = photos.isEmpty ? "Select the photos to denoise" : "AI Denoise works on raw photos"
            return
        }
        guard let engine, let r = try? await engine.call("list_ai_models"), !r.isError,
              let models = (try? r.decodeJSON()) as? [[String: Any]] else {
            message = "AI Denoise is not available in this engine"
            return
        }
        let have = models.contains { $0["id"] as? String == DenoiseRun.model && $0["status"] as? String == "downloaded" }
        denoiseRequest = DenoiseRequest(ids: raws.map(\.id), skipped: photos.count - raws.count, haveModel: have)
    }

    /// Super Resolution for the photo in the editor, or the picked ones.
    func askEnlarge() async {
        guard denoising == nil else { message = "Photos are already being worked on"; return }
        let photos = opened.map { [$0] } ?? selectedPhotos
        guard !photos.isEmpty else { message = "Select the photos to enlarge"; return }
        guard let engine, let r = try? await engine.call("list_ai_models"), !r.isError,
              let models = (try? r.decodeJSON()) as? [[String: Any]] else {
            message = "Super Resolution is not available in this engine"
            return
        }
        let have = models.contains { $0["id"] as? String == DenoiseRun.enlargeModel && $0["status"] as? String == "downloaded" }
        denoiseRequest = DenoiseRequest(ids: photos.map(\.id), skipped: 0, haveModel: have, enlarge: true)
    }

    func denoise(_ request: DenoiseRequest, amount: Double) async {
        guard let engine, denoising == nil else { return }
        denoising = DenoiseRun(total: request.ids.count, enlarge: request.enlarge)
        let tool = request.enlarge ? "enlarge_photo" : "denoise_photo"
        let model = request.enlarge ? DenoiseRun.enlargeModel : DenoiseRun.model
        defer { denoising = nil }

        func ask(_ args: [String: Any]) async throws -> [String: Any] {
            let r = try await engine.call(tool, args)
            guard !r.isError, let now = try r.decodeJSON() as? [String: Any] else { throw DenoiseProblem(text: r.text) }
            return now
        }

        if !request.haveModel {
            denoising?.downloading = 0
            let r = try? await engine.call("download_ai_model", ["model": model])
            denoising?.downloading = nil
            guard let r, !r.isError else {
                message = "Could not download the model: \(r?.text ?? "the engine stopped")"
                return
            }
        }
        for id in request.ids {
            guard denoising?.isOver == false else { break }
            do {
                var now = try await ask(request.enlarge ? ["imgid": id] : ["imgid": id, "amount": amount])
                while now["state"] as? String == "running" {
                    try? await Task.sleep(for: .milliseconds(500))
                    now = try await ask(["action": denoising?.cancelled == true ? "stop" : "status"])
                    denoising?.fraction = (now["progress"] as? NSNumber)?.doubleValue ?? 1
                }
                if now["state"] as? String == "done", let made = now["imgid"] as? Int {
                    denoising?.finished(made)
                    await reload()
                }
            } catch {
                denoising?.wentWrong((error as? DenoiseProblem)?.text ?? error.localizedDescription)
                if self.engine !== engine { return }        // the project was closed, or its engine is gone
            }
        }
        guard let run = denoising else { return }
        lastDenoised = run.made.last.map { ($0, run.summary) }
        message = run.summary
    }

    /// The message's button: open the newest clean copy.
    func openDenoised() {
        guard let id = lastDenoised?.id, let p = photos.first(where: { $0.id == id }) else { return }
        selection = [id]
        opened = p
    }
}

private struct DenoiseProblem: Error { let text: String }

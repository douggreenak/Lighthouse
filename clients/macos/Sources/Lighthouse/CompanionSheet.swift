import AppKit
import LighthouseCore
import SwiftUI

/// The tablet companion: switches the engine's web server on and shows where to point the tablet's browser.
struct CompanionSheet: View {
    @Environment(LibraryModel.self) private var library
    @State private var on = false
    @State private var status = CompanionStatus()
    @State private var message = ""
    @State private var ready = false
    let onClose: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("iPad and tablet companion").font(.title2.weight(.semibold))
            Text("Use a tablet's browser as a box of sliders: move them, rate, and go back and forward, and watch the photo on this Mac. It works on an iPad Air from 2013 on. The tablet must be on the same network as this Mac. Only a browser that has the PIN can connect.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Toggle("Allow a tablet to connect", isOn: Binding(get: { on }, set: { set($0) }))
                .toggleStyle(.switch)
            if on {
                if !status.qr.isEmpty {
                    VStack(spacing: 6) {
                        QRCodeView(rows: status.qr).frame(width: 200, height: 200)
                        Text("Scan it with the camera: it opens the sliders and signs in.").font(.caption).foregroundStyle(.secondary)
                        if let url = URL(string: status.link) { Link(status.link, destination: url).font(.body.monospaced()) }
                        Button("Copy Link") {
                            NSPasteboard.general.clearContents()
                            NSPasteboard.general.setString(status.link, forType: .string)
                        }
                    }.frame(maxWidth: .infinity)
                }
                GroupBox("On the tablet") {
                    VStack(alignment: .leading, spacing: 10) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Open this address in Safari").font(.caption).foregroundStyle(.secondary)
                            if status.urls.isEmpty {
                                Text(status.running ? "This Mac has no network address" : "Starting…")
                            } else {
                                ForEach(status.urls, id: \.self) { Text($0).textSelection(.enabled).font(.body.monospaced()) }
                            }
                        }
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("PIN").font(.caption).foregroundStyle(.secondary)
                                Text(status.pin).textSelection(.enabled).font(.title2.monospaced())
                            }
                            Spacer()
                            Button("New PIN") { newPin() }
                        }
                        Text("Tablets connected: \(status.clients)").font(.caption).foregroundStyle(.secondary)
                    }.frame(maxWidth: .infinity, alignment: .leading).padding(6)
                }
                HStack {
                    Button("Copy Address") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(status.urls.first ?? "", forType: .string)
                    }.disabled(status.urls.isEmpty)
                    Spacer()
                }
            }
            if !message.isEmpty { Text(message).foregroundStyle(.red).font(.caption) }
            Text("The connection is not encrypted, as on any home network page: use it on a network you trust. macOS may ask to allow Lighthouse to accept connections the first time.")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack { Spacer(); Button("Done", action: onClose).keyboardShortcut(.defaultAction) }
        }
        .padding(20)
        .frame(width: 480)
        .task {
            await refresh()
            ready = true
            if library.companionTurnOn {        // opened by the QR button
                library.companionTurnOn = false
                if !on { set(true) }
            }
            while !Task.isCancelled {       // tablets come and go while the sheet is open
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                if on { await refresh() }
            }
        }
    }

    private func refresh() async {
        guard let engine = library.engine, let r = try? await engine.call("remote_status"), !r.isError else { return }
        status = CompanionStatus.parse(r.text)
        on = status.running
    }

    private func set(_ want: Bool) {
        guard ready else { return }
        var s = CompanionSettings.load()
        s.on = want
        s.save()
        on = want
        message = ""
        Task {
            guard let engine = library.engine else { return }
            let r = want ? try? await engine.call("remote_start", s.startArguments) : try? await engine.call("remote_stop")
            if let r, r.isError { message = "The companion could not start: \(r.text)"; on = false; var t = s; t.on = false; t.save() }
            else if let r { status = CompanionStatus.parse(r.text); on = status.running }
        }
    }

    private func newPin() {
        var s = CompanionSettings.load()
        s.pin = CompanionSettings.newPin()
        s.save()
        Task {
            guard let engine = library.engine else { return }
            _ = try? await engine.call("remote_stop")
            if let r = try? await engine.call("remote_start", s.startArguments), !r.isError { status = CompanionStatus.parse(r.text) }
        }
    }
}

extension LibraryModel {
    /// When the engine is up: start the web server if it was left on. If the saved port is taken (another Lighthouse is
    /// running) any free one will do.
    func startCompanionIfOn() async {
        let s = CompanionSettings.load()
        guard s.on, let engine else { return }
        if let r = try? await engine.call("remote_start", s.startArguments), !r.isError { return }
        _ = try? await engine.call("remote_start", ["port": 0, "pin": s.pin])
    }
}

/// A QR code from the engine's rows of "0" and "1", with the white margin cameras need.
struct QRCodeView: View {
    let rows: [String]

    var body: some View {
        Canvas { ctx, size in
            let n = rows.count + 8
            let cell = max(1, (min(size.width, size.height) / CGFloat(n)).rounded(.down))
            ctx.fill(Path(CGRect(x: 0, y: 0, width: cell * CGFloat(n), height: cell * CGFloat(n))), with: .color(.white))
            var dark = Path()
            for (y, row) in rows.enumerated() {
                for (x, c) in row.enumerated() where c == "1" {
                    dark.addRect(CGRect(x: CGFloat(x + 4) * cell, y: CGFloat(y + 4) * cell, width: cell, height: cell))
                }
            }
            ctx.fill(dark, with: .color(.black))
        }
        .accessibilityLabel("QR code of the web sliders link")
    }
}

/// The top bars' button.
struct QRButton: View {
    @Environment(LibraryModel.self) private var library

    var body: some View {
        Button { library.companionTurnOn = true; library.showCompanion = true } label: { Label("QR Code", systemImage: "qrcode") }
            .help("Show a QR code and link for the sliders on a tablet or phone")
    }
}

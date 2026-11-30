import LighthouseCore
import SwiftUI

/// Run from `swift run` there is no app bundle, so macOS starts the process as a
/// background tool: no Dock icon, no menu bar, no focus, and the window is not
/// put on screen. Ask to be a regular app and come to the front.
final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationWillFinishLaunching(_ notification: Notification) {
        if LibraryModel.shared.options.showVersion {
            print("Lighthouse \(lighthouseVersion)")
            exit(0)
        }
        NSApp.setActivationPolicy(.regular)
    }

    // the Linux client quits with its window, and closes the engine so it lets go of the library
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        LibraryModel.shared.engine?.close()
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate(ignoringOtherApps: true)
    }
}

@main
struct LighthouseApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var library = LibraryModel.shared

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(library)
                .frame(minWidth: 900, minHeight: 600)
                .task { await library.start() }
        }
        .defaultSize(width: 1280, height: 800)
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Import Folder…") { NotificationCenter.default.post(name: .importFolder, object: nil) }
                    .keyboardShortcut("i", modifiers: [.command, .shift])
            }
            CommandGroup(replacing: .textEditing) {
                Button("Select All") { NotificationCenter.default.post(name: .selectAll, object: nil) }
                    .keyboardShortcut("a", modifiers: .command)
            }
            CommandGroup(after: .importExport) {
                Button("Export…") { NotificationCenter.default.post(name: .exportSelection, object: nil) }
                    .keyboardShortcut("e", modifiers: [.command, .shift])
            }
        }
    }
}

extension Notification.Name {
    static let importFolder = Notification.Name("LighthouseImportFolder")
    static let exportSelection = Notification.Name("LighthouseExportSelection")
    static let selectAll = Notification.Name("LighthouseSelectAll")
}

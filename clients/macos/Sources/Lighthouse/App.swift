import SwiftUI

@main
struct LighthouseApp: App {
    @State private var library = LibraryModel()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(library)
                .frame(minWidth: 900, minHeight: 600)
                .task { await library.start() }
        }
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Import Folder…") { NotificationCenter.default.post(name: .importFolder, object: nil) }
                    .keyboardShortcut("i", modifiers: [.command, .shift])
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
}

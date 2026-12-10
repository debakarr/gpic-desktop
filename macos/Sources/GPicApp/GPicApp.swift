import AppKit
import Foundation
import GPicCore
import SwiftUI

enum GPicWindowID {
    static let main = "gpic-main-window"
}

// MARK: - Process Entrypoint (Handles Headless --export-screenshots Cleanly)

@main
@MainActor
enum GPicLauncher {
    static func main() {
        if let exportDir = parseExportScreenshotsArgument(CommandLine.arguments) {
            let app = NSApplication.shared
            app.setActivationPolicy(.prohibited)
            do {
                try ScreenshotExporter.exportAll(to: URL(fileURLWithPath: exportDir))
                exit(0)
            } catch {
                fputs("GPic screenshot export failed: \(error.localizedDescription)\n", stderr)
                exit(1)
            }
        }

        GPicApp.main()
    }

    static func parseExportScreenshotsArgument(_ args: [String]) -> String? {
        guard let flagIndex = args.firstIndex(of: "--export-screenshots"),
              args.indices.contains(flagIndex + 1) else {
            return nil
        }
        let candidate = args[flagIndex + 1].trimmingCharacters(in: .whitespacesAndNewlines)
        return candidate.isEmpty ? nil : candidate
    }
}

// MARK: - AppDelegate (Dock / Finder File Drops)

@MainActor
final class GPicAppDelegate: NSObject, NSApplicationDelegate {
    weak var appState: AppState?
    private var pendingDropURLs: [URL] = []

    func bind(appState: AppState) {
        self.appState = appState
        if !pendingDropURLs.isEmpty {
            let urls = pendingDropURLs
            pendingDropURLs.removeAll()
            appState.addURLs(urls)
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        let fileURLs = urls.filter(\.isFileURL)
        guard !fileURLs.isEmpty else { return }
        if let appState {
            appState.addURLs(fileURLs)
            NSApp.activate()
        } else {
            pendingDropURLs.append(contentsOf: fileURLs)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }
}

// MARK: - SwiftUI Application Scene

struct GPicApp: App {
    @NSApplicationDelegateAdaptor(GPicAppDelegate.self) private var appDelegate
    @State private var appState = AppState()

    var body: some Scene {
        WindowGroup("GPic", id: GPicWindowID.main) {
            ContentView()
                .environment(appState)
                .frame(minWidth: 920, minHeight: 600)
                .onOpenURL { url in
                    if url.isFileURL {
                        appState.addURLs([url])
                    }
                }
                .task {
                    appDelegate.bind(appState: appState)
                    let launchURLs = Self.launchFileArguments(CommandLine.arguments)
                    await appState.refreshAll()
                    if !launchURLs.isEmpty {
                        appState.addURLs(launchURLs)
                    }
                }
        }
        .windowStyle(.titleBar)
        .windowToolbarStyle(.unified)
        .defaultSize(width: 1160, height: 740)
        .commands {
            GPicCommands(appState: appState)
        }

        Settings {
            SettingsView()
                .environment(appState)
        }

        MenuBarExtra {
            MenuBarView()
                .environment(appState)
        } label: {
            if appState.isUploading {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.up.circle.fill")
                    Text("\(appState.overallProgressPercentInt)%")
                        .monospacedDigit()
                }
            } else {
                Image(systemName: "photo.on.rectangle.angled")
                    .accessibilityLabel("GPic")
            }
        }
        .menuBarExtraStyle(.window)
    }

    private static func launchFileArguments(_ args: [String]) -> [URL] {
        var result: [URL] = []
        var skipNext = false
        for arg in args.dropFirst() {
            if skipNext {
                skipNext = false
                continue
            }
            if arg.hasPrefix("-") {
                if arg == "--export-screenshots" {
                    skipNext = true
                }
                continue
            }
            let expanded = (arg as NSString).expandingTildeInPath
            if FileManager.default.fileExists(atPath: expanded) {
                result.append(URL(fileURLWithPath: expanded))
            }
        }
        return result
    }
}

// MARK: - Native Menu Bar Commands & Keyboard Shortcuts

struct GPicCommands: Commands {
    let appState: AppState

    var body: some Commands {
        CommandGroup(after: .newItem) {
            Button("Add Files…") {
                appState.presentAddFilesPanel()
            }
            .keyboardShortcut("o", modifiers: [.command])

            Button("Add Folder…") {
                appState.presentAddFolderPanel()
            }
            .keyboardShortcut("o", modifiers: [.command, .shift])

            Divider()

            Button("Quick Look Preview") {
                appState.quickLookSelected()
            }
            .keyboardShortcut(.space, modifiers: [])
            .disabled(appState.selectedSection != .queue && appState.selectedSection != .transfers)
        }

        CommandMenu("Upload") {
            Button("Start Upload") {
                appState.startUploadRequested()
            }
            .keyboardShortcut(.return, modifiers: [.command])
            .disabled(!appState.canStartUpload)

            Button("Cancel Upload") {
                appState.requestCancelUpload()
            }
            .keyboardShortcut(".", modifiers: [.command])
            .disabled(!appState.isUploading || appState.isCancelling)

            Divider()

            Button("Refresh / Rescan") {
                appState.refreshCurrentSection()
            }
            .keyboardShortcut("r", modifiers: [.command])

            Button("Toggle Plan Inspector") {
                appState.showInspector.toggle()
            }
            .keyboardShortcut("i", modifiers: [.option, .command])
        }

        CommandMenu("Navigate") {
            Button("Queue") {
                appState.selectedSection = .queue
            }
            .keyboardShortcut("1", modifiers: [.command])

            Button("Transfers") {
                appState.selectedSection = .transfers
            }
            .keyboardShortcut("2", modifiers: [.command])

            Button("History") {
                appState.selectedSection = .history
            }
            .keyboardShortcut("3", modifiers: [.command])

            Button("Accounts") {
                appState.selectedSection = .accounts
            }
            .keyboardShortcut("4", modifiers: [.command])

            Button("Diagnostics") {
                appState.selectedSection = .diagnostics
            }
            .keyboardShortcut("5", modifiers: [.command])
        }
    }
}

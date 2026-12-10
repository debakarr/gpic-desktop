import AppKit
import GPicCore
import SwiftUI

struct MenuBarView: View {
    @Environment(AppState.self) private var appState
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.md) {
            // Header + Account
            HStack(spacing: DesignSpacing.sm) {
                Image(systemName: appState.isUploading ? "arrow.up.circle.fill" : "photo.on.rectangle.angled")
                    .font(.title3)
                    .foregroundStyle(appState.isUploading ? Color.accentColor : Color.primary)

                VStack(alignment: .leading, spacing: 2) {
                    Text("GPic")
                        .font(DesignFont.headline)
                    Text(appState.activeCredential?.email ?? "No active account")
                        .font(DesignFont.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                Spacer()

                if let acct = appState.activeCredential {
                    StatusBadge(
                        label: acct.isPhotosNativeValid ? "Ready" : "Scope",
                        tone: acct.isPhotosNativeValid ? .success : .error
                    )
                }
            }

            Divider()

            if appState.isUploading {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(appState.runPhaseLabel)
                            .font(DesignFont.subheadline)
                        Spacer()
                        Text("\(appState.overallProgressPercentInt)%")
                            .font(DesignFont.subheadline)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }

                    ProgressView(value: appState.overallProgressFraction, total: 1.0)
                        .progressViewStyle(.linear)

                    HStack {
                        Text(ByteFormat.speed(appState.currentSpeedBytesPerSecond))
                            .monospacedDigit()
                        Spacer()
                        Text("ETA \(ByteFormat.eta(appState.estimatedEtaSeconds))")
                            .monospacedDigit()
                    }
                    .font(DesignFont.caption)
                    .foregroundStyle(.secondary)
                }
            } else {
                HStack {
                    Text("Queue")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                    Spacer()
                    Text("\(appState.queuedFileCount) item\(appState.queuedFileCount == 1 ? "" : "s") · \(ByteFormat.bytes(appState.queuedTotalBytes))")
                        .font(DesignFont.callout)
                        .monospacedDigit()
                }
            }

            Divider()

            VStack(spacing: DesignSpacing.xs) {
                Button {
                    bringMainWindowToFront()
                } label: {
                    Label("Open GPic", systemImage: "macwindow")
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .buttonStyle(.borderless)

                Button {
                    bringMainWindowToFront()
                    appState.presentAddFilesPanel()
                } label: {
                    Label("Add Files…", systemImage: "plus")
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .buttonStyle(.borderless)

                if appState.isUploading {
                    Button(role: .destructive) {
                        appState.confirmCancelUpload()
                    } label: {
                        Label("Cancel Upload", systemImage: "stop.circle.fill")
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .buttonStyle(.borderless)
                    .disabled(appState.isCancelling)
                }

                Divider()

                Button {
                    NSApp.terminate(nil)
                } label: {
                    Label("Quit GPic", systemImage: "power")
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .buttonStyle(.borderless)
            }
        }
        .padding(DesignSpacing.md)
        .frame(width: 280)
    }

    private func bringMainWindowToFront() {
        NSApp.activate()
        if let existing = NSApp.windows.first(where: { $0.title == "GPic" && $0.canBecomeKey }) {
            existing.makeKeyAndOrderFront(nil)
        } else {
            openWindow(id: GPicWindowID.main)
        }
    }
}

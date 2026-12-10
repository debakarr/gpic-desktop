import GPicCore
import SwiftUI

struct ContentView: View {
    @Environment(AppState.self) private var appState
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        ZStack(alignment: .bottom) {
            NavigationSplitView {
                sidebarView
                    .navigationSplitViewColumnWidth(min: 210, ideal: 230, max: 260)
            } detail: {
                detailView
            }
            .inspector(isPresented: inspectorPresentedBinding) {
                PlanInspectorView()
                    .environment(appState)
                    .inspectorColumnWidth(min: 280, ideal: 304, max: 340)
            }
            .searchable(
                text: Bindable(appState).searchText,
                placement: .toolbar,
                prompt: searchPrompt
            )
            .toolbar {
                toolbarContent
            }

            if let toast = appState.toast {
                toastOverlay(toast)
                    .padding(.bottom, DesignSpacing.lg)
                    .transition(reduceMotion ? .opacity : .move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.18), value: appState.toast?.id)
        .alert(
            "Cancel Running Upload?",
            isPresented: Bindable(appState).showCancelConfirmation
        ) {
            Button("Keep Uploading", role: .cancel) {
                appState.showCancelConfirmation = false
            }
            .keyboardShortcut(.defaultAction)

            Button("Cancel Upload", role: .destructive) {
                appState.confirmCancelUpload()
            }
        } message: {
            Text("GPic sends SIGINT so in-progress upload resume tokens are flushed to disk. Retrying later continues without re-uploading completed chunks.")
        }
        .sheet(isPresented: Bindable(appState).showDeleteConfirmation) {
            SafeDeleteConfirmationSheet()
                .environment(appState)
        }
    }

    private var inspectorPresentedBinding: Binding<Bool> {
        Binding(
            get: { appState.selectedSection == .queue && appState.showInspector },
            set: { newValue in
                if appState.selectedSection == .queue {
                    appState.showInspector = newValue
                }
            }
        )
    }

    private var searchPrompt: String {
        switch appState.selectedSection {
        case .queue: return "Filter queued files or albums"
        case .transfers: return "Filter transfers or error codes"
        case .history: return "Filter past runs"
        case .accounts: return "Search accounts"
        case .diagnostics: return "Search diagnostics"
        }
    }

    // MARK: - Translucent Native Sidebar

    private var sidebarView: some View {
        VStack(spacing: 0) {
            List(selection: Bindable(appState).selectedSection) {
                Section(SidebarGroup.workspace.rawValue) {
                    ForEach([SidebarSection.queue, .transfers, .history]) { section in
                        sidebarRow(for: section)
                            .tag(section)
                    }
                }

                Section(SidebarGroup.system.rawValue) {
                    ForEach([SidebarSection.accounts, .diagnostics]) { section in
                        sidebarRow(for: section)
                            .tag(section)
                    }
                }
            }
            .listStyle(.sidebar)

            sidebarAccountFooter
        }
    }

    private func sidebarRow(for section: SidebarSection) -> some View {
        HStack(spacing: DesignSpacing.sm) {
            Label(section.title, systemImage: section.sfSymbol)
            Spacer()
            sidebarBadge(for: section)
        }
    }

    @ViewBuilder
    private func sidebarBadge(for section: SidebarSection) -> some View {
        switch section {
        case .queue:
            if appState.queuedFileCount > 0 {
                Text("\(appState.queuedFileCount)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 1)
                    .background(DesignColors.controlFill, in: Capsule())
            }
        case .transfers:
            if appState.isUploading {
                Text("\(appState.overallProgressPercentInt)%")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.blue)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 1)
                    .background(Color.blue.opacity(0.12), in: Capsule())
            } else if appState.failedTransferCount > 0 {
                Text("\(appState.failedTransferCount)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.red)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 1)
                    .background(Color.red.opacity(0.14), in: Capsule())
            }
        case .history:
            if !appState.historyEntries.isEmpty {
                Text("\(appState.historyEntries.count)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }
        case .accounts:
            if appState.hasAnyAccountWarning {
                Circle()
                    .fill(Color.orange)
                    .frame(width: 8, height: 8)
                    .accessibilityLabel("Account attention required")
            }
        case .diagnostics:
            if let tone = appState.doctorStatusTone, tone != .success {
                Circle()
                    .fill(tone.tintColor)
                    .frame(width: 8, height: 8)
                    .accessibilityLabel("Diagnostics status warning")
            }
        }
    }

    private var sidebarAccountFooter: some View {
        SidebarAccountPill(
            email: appState.activeCredential?.email ?? "No Account",
            serviceLabel: appState.activeCredential?.shortService ?? "Add photos.native",
            isValid: appState.hasValidSelectedAccount
        ) {
            appState.selectedSection = .accounts
        }
        .padding(.horizontal, DesignSpacing.sm + 2)
        .padding(.bottom, DesignSpacing.sm + 2)
        .padding(.top, DesignSpacing.xs)
    }

    // MARK: - Detail Switcher

    @ViewBuilder
    private var detailView: some View {
        switch appState.selectedSection {
        case .queue:
            QueueView()
        case .transfers:
            TransfersView()
        case .history:
            HistoryView()
        case .accounts:
            AccountsView()
        case .diagnostics:
            DiagnosticsView()
        }
    }

    // MARK: - Unified macOS Toolbar

    @ToolbarContentBuilder
    private var toolbarContent: some ToolbarContent {
        ToolbarItemGroup(placement: .primaryAction) {
            Button {
                appState.presentAddFilesPanel()
            } label: {
                Label("Add Files", systemImage: "plus")
            }
            .help("Add photos or videos (⌘O)")

            Button {
                appState.presentAddFolderPanel()
            } label: {
                Label("Add Folder", systemImage: "folder.badge.plus")
            }
            .help("Add folder (⌘⇧O)")

            Button {
                appState.refreshCurrentSection()
            } label: {
                Label("Refresh", systemImage: "arrow.clockwise")
            }
            .help("Refresh current view (⌘R)")

            if appState.isUploading {
                Button(role: .destructive) {
                    appState.requestCancelUpload()
                } label: {
                    Label("Cancel Upload", systemImage: "stop.circle.fill")
                }
                .disabled(appState.isCancelling)
                .help("Cancel running upload (⌘.)")
            } else {
                Button {
                    appState.startUploadRequested()
                } label: {
                    Label("Start Upload", systemImage: "arrow.up.circle.fill")
                }
                .buttonStyle(.borderedProminent)
                .tint(DesignColors.brandSapphire)
                .disabled(!appState.canStartUpload)
                .help("Start upload (⌘⏎)")
            }

            if appState.selectedSection == .queue {
                Button {
                    appState.showInspector.toggle()
                } label: {
                    Label("Toggle Inspector", systemImage: "sidebar.trailing")
                }
                .help("Toggle Plan Inspector (⌥⌘I)")
            }
        }
    }

    // MARK: - Non-blocking Toast Pill

    private func toastOverlay(_ toast: ToastMessage) -> some View {
        HStack(spacing: DesignSpacing.sm) {
            Image(systemName: toast.icon)
                .foregroundStyle(toast.tone.tintColor)
            Text(toast.text)
                .font(DesignFont.callout.weight(.medium))
                .foregroundStyle(.primary)
                .lineLimit(2)
        }
        .padding(.horizontal, DesignSpacing.md)
        .padding(.vertical, DesignSpacing.sm)
        .background(.regularMaterial, in: Capsule())
        .overlay(
            Capsule()
                .strokeBorder(DesignColors.hairline, lineWidth: 1)
        )
        .shadow(color: .black.opacity(0.12), radius: 8, y: 3)
        .allowsHitTesting(false)
    }
}

// MARK: - Elevated Sidebar Floating Account Pill

private struct SidebarAccountPill: View {
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    let email: String
    let serviceLabel: String
    let isValid: Bool
    let action: () -> Void

    @State private var isHovered = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: DesignSpacing.sm) {
                ZStack {
                    Circle()
                        .fill((isValid ? DesignColors.brandEmerald : Color.orange).opacity(0.24))
                        .frame(width: 14, height: 14)
                    Circle()
                        .fill(isValid ? DesignColors.brandEmerald : Color.orange)
                        .frame(width: 8, height: 8)
                }

                VStack(alignment: .leading, spacing: 1) {
                    Text(email)
                        .font(DesignFont.footnote.weight(.semibold))
                        .foregroundStyle(.primary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                    Text(serviceLabel)
                        .font(DesignFont.caption)
                        .foregroundStyle(isValid ? Color.secondary : Color.orange)
                        .lineLimit(1)
                }

                Spacer(minLength: 4)

                Image(systemName: "chevron.right")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(isHovered ? Color.secondary : DesignColors.tertiaryLabel)
            }
            .padding(.horizontal, 11)
            .padding(.vertical, 9)
            .background {
                if reduceTransparency {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(isHovered ? DesignColors.controlFill : DesignColors.windowBackground)
                } else {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(.regularMaterial)
                        .overlay(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(Color.primary.opacity(isHovered ? 0.04 : 0))
                        )
                }
            }
            .overlay(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .strokeBorder(
                        isHovered ? DesignColors.brandSapphire.opacity(0.35) : DesignColors.hairline.opacity(0.9),
                        lineWidth: 1
                    )
            )
            .shadow(
                color: Color.black.opacity(isHovered ? 0.12 : 0.07),
                radius: isHovered ? 7 : 4,
                y: isHovered ? 3 : 1.5
            )
            .scaleEffect(isHovered && !reduceMotion ? 1.01 : 1.0)
            .animation(reduceMotion ? nil : .easeOut(duration: 0.14), value: isHovered)
        }
        .buttonStyle(.plain)
        .onHover { hovering in
            isHovered = hovering
        }
        .accessibilityLabel("Active account \(email)")
    }
}

// MARK: - Safe Delete Confirmation Sheet

struct SafeDeleteConfirmationSheet: View {
    @Environment(AppState.self) private var appState
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.lg) {
            HStack(alignment: .top, spacing: DesignSpacing.md) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.system(size: 32))
                    .foregroundStyle(.red)

                VStack(alignment: .leading, spacing: 4) {
                    Text("Upload & Delete Local Originals?")
                        .font(DesignFont.title2)
                    Text("You enabled Safe Delete for this run. Original files on your Mac or external drive will be permanently deleted once verified.")
                        .font(DesignFont.body)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            DangerBanner(
                title: "Verification Guarantee",
                message: "Each file is deleted ONLY after Google Photos returns a verified media key (or exact SHA-1 deduplication match) AND the local file's size and modification timestamp remain unchanged."
            )

            VStack(alignment: .leading, spacing: 6) {
                confirmRow("Target Account", value: appState.activeCredential?.email ?? "—")
                confirmRow("Files to Process", value: "\(appState.queuedFileCount)")
                confirmRow("Total Volume", value: ByteFormat.bytes(appState.queuedTotalBytes))
                confirmRow("Quality", value: appState.quality.displayName)
            }
            .gpicCard(radius: DesignRadius.card, prominent: false, padding: DesignSpacing.md)

            Divider()

            HStack {
                Button("Upload & Delete Originals", role: .destructive) {
                    appState.confirmAndStartUpload()
                }
                .buttonStyle(.borderedProminent)
                .tint(.red)

                Spacer()

                // Safe default action is ALWAYS Keep Files / Cancel — NEVER destructive!
                Button("Keep Files") {
                    appState.showDeleteConfirmation = false
                    dismiss()
                }
                .buttonStyle(.bordered)
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(DesignSpacing.xl)
        .frame(width: 480)
    }

    private func confirmRow(_ label: String, value: String) -> some View {
        HStack {
            Text(label)
                .font(DesignFont.callout)
                .foregroundStyle(.secondary)
            Spacer()
            Text(value)
                .font(DesignFont.callout.weight(.semibold))
                .monospacedDigit()
        }
    }
}

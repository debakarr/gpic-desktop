import GPicCore
import SwiftUI

struct PlanInspectorView: View {
    @Environment(AppState.self) private var appState

    private var autoThreadsBinding: Binding<Bool> {
        Binding(
            get: { appState.threads == 0 },
            set: { isAuto in
                appState.threads = isAuto ? 0 : max(1, appState.threads == 0 ? 4 : appState.threads)
                appState.refreshPlan()
            }
        )
    }

    private var safeDeleteBinding: Binding<Bool> {
        Binding(
            get: { appState.deletePolicy == .deleteVerified },
            set: { enabled in
                appState.deletePolicy = enabled ? .deleteVerified : .keep
                appState.refreshPlan()
            }
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: DesignSpacing.lg) {
                preflightSummarySection
                Divider()
                targetAccountSection
                Divider()
                uploadOptionsSection
                Divider()
                albumOptionsSection
                Divider()
                safeDeleteSection
                Divider()
                actionFooterSection
            }
            .padding(DesignSpacing.lg)
        }
        .background(DesignColors.windowBackground.opacity(0.45))
    }

    // MARK: - Preflight Summary

    private var preflightSummarySection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            HStack {
                Text("Upload Plan")
                    .font(DesignFont.headline)
                Spacer()
                if appState.isScanningPlan {
                    ProgressView()
                        .controlSize(.small)
                } else if appState.dryRunPlan != nil {
                    StatusBadge(label: "Dry-Run Ready", tone: .success, icon: "checkmark.circle.fill")
                }
            }

            HStack(spacing: DesignSpacing.md) {
                MetricTile(
                    title: "Files",
                    value: "\(appState.queuedFileCount)",
                    icon: "photo.stack"
                )
                MetricTile(
                    title: "Total Size",
                    value: ByteFormat.bytes(appState.queuedTotalBytes),
                    icon: "internaldrive"
                )
            }
            .gpicCard(radius: DesignRadius.card, prominent: false, padding: DesignSpacing.md)

            VStack(alignment: .leading, spacing: 4) {
                summaryMetaRow(label: "Roots", value: "\(appState.queuedRoots.count)")
                if let resolvedThreads = appState.dryRunPlan?.threads {
                    summaryMetaRow(
                        label: "Resolved Threads",
                        value: appState.threads == 0 ? "Auto (\(resolvedThreads))" : "\(resolvedThreads)"
                    )
                }
                if !appState.proxy.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    summaryMetaRow(label: "Proxy", value: appState.redactedProxyDisplay)
                }
            }
            .padding(.top, 2)
        }
    }

    private func summaryMetaRow(label: String, value: String) -> some View {
        HStack {
            Text(label)
                .font(DesignFont.footnote)
                .foregroundStyle(.secondary)
            Spacer()
            Text(value)
                .font(DesignFont.footnote.weight(.medium))
                .monospacedDigit()
                .foregroundStyle(.primary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
    }

    // MARK: - Account Picker

    private var targetAccountSection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            Text("Target Account")
                .font(DesignFont.headline)

            if appState.accounts.isEmpty {
                HStack(spacing: DesignSpacing.sm) {
                    Image(systemName: "person.crop.circle.badge.exclamationmark")
                        .foregroundStyle(.orange)
                    Text("No accounts configured")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Add") {
                        appState.selectedSection = .accounts
                        appState.showAddAccountSheet = true
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                .padding(DesignSpacing.sm)
                .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
            } else {
                Picker("Account", selection: Bindable(appState).selectedAccount) {
                    ForEach(appState.accounts) { account in
                        HStack {
                            Text(account.email)
                            if !account.isPhotosNativeValid {
                                Text("(\(account.shortService))")
                            }
                        }
                        .tag(account.email)
                    }
                }
                .labelsHidden()
                .onChange(of: appState.selectedAccount) { _, _ in
                    appState.refreshPlan()
                }

                if let active = appState.activeCredential {
                    if active.isPhotosNativeValid {
                        HStack(spacing: DesignSpacing.xs) {
                            StatusBadge(label: active.shortService, tone: .success, icon: "checkmark.seal.fill")
                            Spacer()
                            if active.active {
                                Text("Default")
                                    .font(DesignFont.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                    } else {
                        HStack(spacing: DesignSpacing.sm) {
                            Image(systemName: "exclamationmark.shield.fill")
                                .foregroundStyle(.red)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Invalid scope: \(active.shortService)")
                                    .font(DesignFont.footnote.weight(.semibold))
                                    .foregroundStyle(.red)
                                Text("Uploads require a 'photos.native' credential.")
                                    .font(DesignFont.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            Button("Fix") {
                                appState.selectedSection = .accounts
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }
                        .padding(DesignSpacing.sm)
                        .background(DesignColors.dangerFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                        .overlay(
                            RoundedRectangle(cornerRadius: DesignRadius.control)
                                .strokeBorder(DesignColors.dangerBorder, lineWidth: 1)
                        )
                    }
                }
            }
        }
    }

    // MARK: - Quality, Concurrency & Scan Flags

    private var uploadOptionsSection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.md) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Quality")
                    .font(DesignFont.headline)

                Picker("Quality", selection: Bindable(appState).quality) {
                    Text("Original").tag(UploadQuality.original)
                    Text("Saver").tag(UploadQuality.saver)
                    Text("Quota").tag(UploadQuality.quota)
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .onChange(of: appState.quality) { _, _ in
                    appState.refreshPlan()
                }

                Text(appState.quality.displayName)
                    .font(DesignFont.caption)
                    .foregroundStyle(.secondary)
            }

            VStack(alignment: .leading, spacing: DesignSpacing.xs) {
                HStack {
                    Text("Concurrency")
                        .font(DesignFont.headline)
                    Spacer()
                    Text(appState.threads == 0 ? "Auto" : "\(appState.threads) threads")
                        .font(DesignFont.footnote.weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }

                Toggle("Auto threads", isOn: autoThreadsBinding)
                    .toggleStyle(.checkbox)
                    .font(DesignFont.callout)

                if appState.threads > 0 {
                    Stepper(value: Bindable(appState).threads, in: 1...32) {
                        Text("Threads: \(appState.threads)")
                            .font(DesignFont.callout)
                            .monospacedDigit()
                    }
                    .onChange(of: appState.threads) { _, _ in
                        appState.refreshPlan()
                    }
                }
            }

            VStack(alignment: .leading, spacing: DesignSpacing.xs) {
                Text("Scan & Transfer")
                    .font(DesignFont.headline)

                Toggle("Include subfolders (-r)", isOn: Bindable(appState).recursive)
                    .toggleStyle(.checkbox)
                    .font(DesignFont.callout)
                    .onChange(of: appState.recursive) { _, _ in
                        appState.refreshPlan()
                    }

                Toggle("Largest files first", isOn: Bindable(appState).sortSize)
                    .toggleStyle(.checkbox)
                    .font(DesignFont.callout)
                    .onChange(of: appState.sortSize) { _, _ in
                        appState.refreshPlan()
                    }

                Toggle("Force re-upload (skip dedup)", isOn: Bindable(appState).force)
                    .toggleStyle(.checkbox)
                    .font(DesignFont.callout)
                    .onChange(of: appState.force) { _, _ in
                        appState.refreshPlan()
                    }
            }
        }
    }

    // MARK: - Albums

    private var albumOptionsSection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            Text("Albums")
                .font(DesignFont.headline)

            Picker("Album Mode", selection: Bindable(appState).albumMode) {
                Text("None").tag(AlbumMode.none)
                Text("AUTO").tag(AlbumMode.auto)
                Text("Custom").tag(AlbumMode.custom)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .onChange(of: appState.albumMode) { _, _ in
                appState.refreshPlan()
            }

            if appState.albumMode == .custom {
                TextField("Album name", text: Bindable(appState).customAlbumName)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit {
                        appState.refreshPlan()
                    }
                    .onChange(of: appState.customAlbumName) { _, _ in
                        appState.refreshPlan()
                    }
            } else if appState.albumMode == .auto {
                if appState.albumGroupings.isEmpty {
                    Text("Each source folder becomes its own Google Photos album.")
                        .font(DesignFont.footnote)
                        .foregroundStyle(.secondary)
                } else {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Detected folder albums")
                            .font(DesignFont.caption)
                            .foregroundStyle(.secondary)

                        ForEach(appState.albumGroupings.prefix(5)) { group in
                            HStack(spacing: DesignSpacing.xs) {
                                Image(systemName: "rectangle.stack.fill")
                                    .font(.caption2)
                                    .foregroundStyle(.blue)
                                Text(group.name)
                                    .font(DesignFont.footnote.weight(.medium))
                                    .lineLimit(1)
                                    .truncationMode(.middle)
                                Spacer()
                                Text("\(group.count) · \(ByteFormat.bytes(group.bytes))")
                                    .font(DesignFont.caption)
                                    .monospacedDigit()
                                    .foregroundStyle(.secondary)
                            }
                        }

                        if appState.albumGroupings.count > 5 {
                            Text("+\(appState.albumGroupings.count - 5) more album(s)")
                                .font(DesignFont.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .padding(DesignSpacing.sm)
                    .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                }
            }
        }
    }

    // MARK: - Safe Delete

    private var safeDeleteSection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            Text("Local Cleanup")
                .font(DesignFont.headline)

            Toggle("Delete local files after verification", isOn: safeDeleteBinding)
                .toggleStyle(.checkbox)
                .font(DesignFont.callout)

            if appState.deletePolicy == .deleteVerified {
                DangerBanner(
                    title: "Safe Delete Enabled",
                    message: "Originals are permanently removed only after a verified commit or exact SHA-1 library match with unchanged file size and modification time. Confirmation is required before starting."
                )
            }
        }
    }

    // MARK: - Primary CTA

    private var actionFooterSection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            Button {
                appState.startUploadRequested()
            } label: {
                HStack {
                    Image(systemName: "arrow.up.circle.fill")
                    Text(appState.deletePolicy == .deleteVerified ? "Review & Upload…" : "Start Upload")
                        .fontWeight(.semibold)
                }
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(appState.deletePolicy == .deleteVerified ? .red : .accentColor)
            .controlSize(.large)
            .disabled(!appState.canStartUpload)
            .help("Start upload (⌘⏎)")

            if !appState.hasValidSelectedAccount {
                Text("Select a valid 'photos.native' account to upload.")
                    .font(DesignFont.caption)
                    .foregroundStyle(.red)
            } else if appState.queuedRoots.isEmpty {
                Text("Add photos or folders to enable upload.")
                    .font(DesignFont.caption)
                    .foregroundStyle(.secondary)
            }
        }
    }
}

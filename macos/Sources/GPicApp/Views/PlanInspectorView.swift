import GPicCore
import SwiftUI

struct PlanInspectorView: View {
    @Environment(AppState.self) private var appState
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    @State private var isCtaHovered = false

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

    private var resolvedThreadsSummary: String {
        if appState.threads > 0 {
            return "\(appState.threads)"
        }
        if let resolved = appState.dryRunPlan?.threads {
            return "Auto (\(resolved))"
        }
        return "Auto"
    }

    private var threadBadgeLabel: String {
        if appState.threads == 0 {
            if let resolved = appState.dryRunPlan?.threads {
                return "Auto (\(resolved))"
            }
            return "Auto"
        }
        return "\(appState.threads)"
    }

    private var primaryButtonTitle: String {
        if appState.deletePolicy == .deleteVerified {
            return "Review & Upload…"
        }
        if appState.queuedFileCount > 0 {
            return "Start Upload (\(appState.queuedFileCount) · \(ByteFormat.bytes(appState.queuedTotalBytes)))"
        }
        return "Start Upload"
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: DesignSpacing.md) {
                preflightSummarySection
                Divider()
                targetAccountSection
                Divider()
                uploadOptionsSection
                Divider()
                albumOptionsSection
                Divider()
                safeDeleteSection
            }
            .padding(DesignSpacing.lg)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            VStack(spacing: 0) {
                Divider()
                actionFooterSection
                    .padding(.horizontal, DesignSpacing.lg)
                    .padding(.vertical, DesignSpacing.md)
            }
            .background {
                if reduceTransparency {
                    DesignColors.windowBackground
                } else {
                    Rectangle().fill(.regularMaterial)
                }
            }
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

            HStack(alignment: .top, spacing: DesignSpacing.sm) {
                planMetricColumn(
                    title: "Files",
                    value: "\(appState.queuedFileCount)"
                )
                .frame(minWidth: 38, maxWidth: 50, alignment: .leading)

                Divider()
                    .frame(height: 32)

                planMetricColumn(
                    title: "Total Size",
                    value: ByteFormat.bytes(appState.queuedTotalBytes)
                )
                .frame(maxWidth: .infinity, alignment: .leading)
                .layoutPriority(1)

                Divider()
                    .frame(height: 32)

                planMetricColumn(
                    title: "Threads",
                    value: resolvedThreadsSummary
                )
                .frame(minWidth: 64, alignment: .leading)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .gpicCard(radius: DesignRadius.card, prominent: false, padding: DesignSpacing.md)

            if !appState.proxy.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                summaryMetaRow(label: "Proxy", value: appState.redactedProxyDisplay)
                    .padding(.top, 2)
            }
        }
    }

    private func planMetricColumn(title: String, value: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title)
                .font(DesignFont.caption)
                .foregroundStyle(.secondary)
                .lineLimit(1)
            Text(value)
                .font(.system(size: 15, weight: .semibold))
                .monospacedDigit()
                .foregroundStyle(.primary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(title): \(value)")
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
                Picker("Target Account", selection: Bindable(appState).selectedAccount) {
                    ForEach(appState.accounts) { account in
                        Text(account.isPhotosNativeValid ? account.email : "\(account.email) (\(account.shortService))")
                            .tag(account.email)
                    }
                }
                .pickerStyle(.menu)
                .labelsHidden()
                .frame(maxWidth: .infinity)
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
            VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                Text("Quality & Concurrency")
                    .font(DesignFont.headline)

                Picker("Quality", selection: Bindable(appState).quality) {
                    Text("Original").tag(UploadQuality.original)
                    Text("Saver").tag(UploadQuality.saver)
                    Text("Quota").tag(UploadQuality.quota)
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(maxWidth: .infinity)
                .onChange(of: appState.quality) { _, _ in
                    appState.refreshPlan()
                }

                Text(appState.quality.displayName)
                    .font(DesignFont.caption)
                    .foregroundStyle(.secondary)

                HStack(spacing: DesignSpacing.sm) {
                    Text("Auto threads")
                        .font(DesignFont.callout)
                        .accessibilityHidden(true)

                    Spacer(minLength: DesignSpacing.xs)

                    Toggle("Auto threads", isOn: autoThreadsBinding)
                        .toggleStyle(.switch)
                        .labelsHidden()
                        .controlSize(.small)
                        .accessibilityLabel("Auto threads")

                    Text(threadBadgeLabel)
                        .font(DesignFont.caption)
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(DesignColors.controlFill, in: Capsule())
                        .overlay(
                            Capsule()
                                .strokeBorder(DesignColors.hairline, lineWidth: 0.75)
                        )
                }
                .padding(.top, 2)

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

                Toggle("Stage locally (copy + hash once)", isOn: Bindable(appState).stageLocally)
                    .toggleStyle(.checkbox)
                    .font(DesignFont.callout)
                    .help("Sequentially copies files to local SSD while hashing, avoiding double USB reads on external drives and cameras.")

                if appState.hasExternalVolumeQueued && !appState.stageLocally {
                    HStack(spacing: 5) {
                        Image(systemName: "externaldrive.connected.to.line.below")
                            .font(.caption2)
                        Text("External drive detected — staging speeds up USB/SD transfers")
                            .font(DesignFont.caption)
                    }
                    .foregroundStyle(DesignColors.brandSapphire)
                    .padding(.leading, 20)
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
            .frame(maxWidth: .infinity)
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

    // MARK: - Sticky Primary CTA Footer

    private var actionFooterSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button {
                appState.startUploadRequested()
            } label: {
                HStack(spacing: 6) {
                    Image(
                        systemName: appState.deletePolicy == .deleteVerified
                            ? "exclamationmark.shield.fill"
                            : "icloud.and.arrow.up.fill"
                    )
                    .font(.callout.weight(.semibold))
                    Text(primaryButtonTitle)
                        .font(DesignFont.callout.weight(.semibold))
                        .monospacedDigit()
                        .lineLimit(1)
                        .minimumScaleFactor(0.85)
                }
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity)
                .padding(.horizontal, DesignSpacing.md)
                .padding(.vertical, 9.5)
                .background {
                    if appState.deletePolicy == .deleteVerified {
                        Capsule()
                            .fill(
                                LinearGradient(
                                    colors: [Color.red, Color(red: 0.80, green: 0.14, blue: 0.18)],
                                    startPoint: .leading,
                                    endPoint: .trailing
                                )
                            )
                    } else {
                        Capsule()
                            .fill(DesignColors.brandProgressGradient)
                    }
                }
                .overlay(
                    Capsule()
                        .strokeBorder(
                            Color.white.opacity(isCtaHovered && appState.canStartUpload ? 0.30 : 0.14),
                            lineWidth: 1
                        )
                )
                .shadow(
                    color: (appState.deletePolicy == .deleteVerified ? Color.red : DesignColors.brandSapphire)
                        .opacity(appState.canStartUpload ? (isCtaHovered ? 0.32 : 0.20) : 0),
                    radius: isCtaHovered ? 8 : 5,
                    y: 2
                )
                .opacity(appState.canStartUpload ? 1.0 : 0.45)
            }
            .buttonStyle(.plain)
            .disabled(!appState.canStartUpload)
            .onHover { hovering in
                isCtaHovered = hovering
            }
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

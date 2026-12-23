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

    // MARK: - Preflight Summary (Mintday Sage-Mint Hero + Warm-Peach External Volume Bento)

    private var preflightSummarySection: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            // Sage-Mint Hero Bento Card
            VStack(alignment: .leading, spacing: DesignSpacing.md) {
                HStack(alignment: .top, spacing: DesignSpacing.sm) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("UPLOAD PLAN")
                            .font(.system(size: 10.5, weight: .bold))
                            .tracking(0.8)
                            .foregroundStyle(DesignColors.bentoMintSubtleInk)

                        Text(ByteFormat.bytes(appState.queuedTotalBytes))
                            .font(.system(size: 24, weight: .bold, design: .rounded))
                            .monospacedDigit()
                            .foregroundStyle(DesignColors.bentoMintInk)
                            .contentTransition(.numericText())
                            .animation(.spring(response: 0.35, dampingFraction: 0.82), value: appState.queuedTotalBytes)
                            .lineLimit(1)
                            .minimumScaleFactor(0.75)

                        if appState.isScanningPlan {
                            HStack(spacing: 5) {
                                ProgressView()
                                    .controlSize(.mini)
                                Text("Scanning…")
                                    .font(DesignFont.caption)
                                    .foregroundStyle(DesignColors.bentoMintSubtleInk)
                            }
                            .padding(.top, 2)
                        } else if appState.dryRunPlan != nil {
                            HStack(spacing: 4) {
                                Image(systemName: "checkmark.circle.fill")
                                    .font(.system(size: 10.5, weight: .semibold))
                                Text("Dry-Run Ready")
                                    .font(.system(size: 11, weight: .semibold))
                            }
                            .foregroundStyle(DesignColors.bentoMintAccent)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(DesignColors.bentoMintChipFill, in: Capsule())
                            .padding(.top, 2)
                        }
                    }

                    Spacer(minLength: 4)

                    SpotArtView(
                        name: "spot_vault",
                        size: 62,
                        fallbackSymbol: "photo.stack.fill",
                        fallbackTint: DesignColors.bentoMintAccent
                    )
                }

                Rectangle()
                    .fill(DesignColors.bentoMintDivider)
                    .frame(height: 1)

                HStack(alignment: .top, spacing: DesignSpacing.sm) {
                    planMetricColumn(
                        title: "Files",
                        value: "\(appState.queuedFileCount)"
                    )
                    .frame(minWidth: 38, maxWidth: 52, alignment: .leading)
                    .animation(.spring(response: 0.35, dampingFraction: 0.82), value: appState.queuedFileCount)

                    Rectangle()
                        .fill(DesignColors.bentoMintDivider)
                        .frame(width: 1, height: 30)

                    planMetricColumn(
                        title: "Total Size",
                        value: ByteFormat.bytes(appState.queuedTotalBytes)
                    )
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .layoutPriority(1)
                    .animation(.spring(response: 0.35, dampingFraction: 0.82), value: appState.queuedTotalBytes)

                    Rectangle()
                        .fill(DesignColors.bentoMintDivider)
                        .frame(width: 1, height: 30)

                    planMetricColumn(
                        title: "Threads",
                        value: resolvedThreadsSummary
                    )
                    .frame(minWidth: 62, alignment: .leading)
                    .animation(.spring(response: 0.35, dampingFraction: 0.82), value: resolvedThreadsSummary)
                }
            }
            .padding(DesignSpacing.lg)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                    .fill(DesignColors.bentoMintGradient)
            )
            .overlay(
                RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                    .strokeBorder(DesignColors.bentoMintBorder, lineWidth: 1)
            )
            .shadow(color: Color.black.opacity(0.06), radius: 8, y: 3)

            // Warm-Peach External Drive Callout Bento Card
            if appState.hasExternalVolumeQueued {
                externalVolumeBentoCard
                    .transition(.move(edge: .top).combined(with: .opacity))
            }

            if !appState.proxy.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                summaryMetaRow(label: "Proxy", value: appState.redactedProxyDisplay)
                    .padding(.top, 2)
            }
        }
        .animation(.spring(response: 0.38, dampingFraction: 0.82), value: appState.hasExternalVolumeQueued)
    }

    private var externalVolumeBentoCard: some View {
        HStack(alignment: .center, spacing: DesignSpacing.sm) {
            VStack(alignment: .leading, spacing: 4) {
                Text("EXTERNAL DRIVE")
                    .font(.system(size: 10, weight: .bold))
                    .tracking(0.75)
                    .foregroundStyle(DesignColors.bentoPeachSubtleInk)

                Text("Camera / SD Detected")
                    .font(.system(size: 13.5, weight: .semibold))
                    .foregroundStyle(DesignColors.bentoPeachInk)
                    .lineLimit(1)

                Text("Local staging copies & hashes once to avoid double USB reads.")
                    .font(.system(size: 11))
                    .foregroundStyle(DesignColors.bentoPeachSubtleInk)
                    .fixedSize(horizontal: false, vertical: true)

                if appState.stageLocally {
                    HStack(spacing: 4) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 10, weight: .semibold))
                        Text("Local Staging On")
                            .font(.system(size: 10.5, weight: .semibold))
                    }
                    .foregroundStyle(DesignColors.bentoPeachAccent)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(DesignColors.bentoPeachChipFill, in: Capsule())
                    .padding(.top, 2)
                } else {
                    Button {
                        withAnimation(.spring(response: 0.32, dampingFraction: 0.8)) {
                            appState.stageLocally = true
                        }
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "bolt.fill")
                                .font(.system(size: 9.5, weight: .semibold))
                            Text("Enable Local Staging")
                                .font(.system(size: 10.5, weight: .semibold))
                        }
                        .foregroundStyle(DesignColors.bentoPeachInk)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 3.5)
                        .background(DesignColors.bentoPeachChipFill, in: Capsule())
                        .overlay(
                            Capsule()
                                .strokeBorder(DesignColors.bentoPeachBorder, lineWidth: 0.75)
                        )
                    }
                    .buttonStyle(.plain)
                    .padding(.top, 2)
                }
            }

            Spacer(minLength: 4)

            SpotArtView(
                name: "spot_camera",
                size: 54,
                fallbackSymbol: "camera.fill",
                fallbackTint: DesignColors.bentoPeachAccent
            )
        }
        .padding(DesignSpacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                .fill(DesignColors.bentoPeachGradient)
        )
        .overlay(
            RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                .strokeBorder(DesignColors.bentoPeachBorder, lineWidth: 1)
        )
    }

    private func planMetricColumn(title: String, value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title)
                .font(DesignFont.caption)
                .foregroundStyle(DesignColors.bentoMintSubtleInk)
                .lineLimit(1)
            Text(value)
                .font(.system(size: 14, weight: .semibold))
                .monospacedDigit()
                .foregroundStyle(DesignColors.bentoMintInk)
                .contentTransition(.numericText())
                .lineLimit(1)
                .minimumScaleFactor(0.78)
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
                        .contentTransition(.numericText())
                        .lineLimit(1)
                        .minimumScaleFactor(0.85)
                }
                .foregroundStyle(
                    appState.deletePolicy == .deleteVerified
                        ? Color.white
                        : DesignColors.bentoCtaForeground
                )
                .frame(maxWidth: .infinity)
                .padding(.horizontal, DesignSpacing.md)
                .padding(.vertical, 10)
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
                            .fill(DesignColors.bentoCtaFill)
                    }
                }
                .overlay(
                    Capsule()
                        .strokeBorder(
                            Color.white.opacity(isCtaHovered && appState.canStartUpload ? 0.28 : 0.12),
                            lineWidth: 1
                        )
                )
                .shadow(
                    color: (appState.deletePolicy == .deleteVerified ? Color.red.opacity(0.32) : DesignColors.bentoCtaShadow)
                        .opacity(appState.canStartUpload ? (isCtaHovered ? 1.0 : 0.72) : 0),
                    radius: isCtaHovered ? 9 : 5,
                    y: 2
                )
                .scaleEffect(isCtaHovered && appState.canStartUpload ? 1.012 : 1.0)
                .animation(.spring(response: 0.28, dampingFraction: 0.78), value: isCtaHovered)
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

import GPicCore
import SwiftUI

struct TransfersView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(spacing: 0) {
            if appState.transferItems.isEmpty && !appState.isUploading && appState.lastRunEnd == nil {
                emptyTransfersView
            } else {
                telemetryHeader
                Divider()
                filterBar
                Divider()

                if let banner = appState.runErrorBanner {
                    errorBanner(banner)
                    Divider()
                }

                transferList
                if let selected = appState.selectedTransferItem {
                    Divider()
                    selectedDetailPane(for: selected)
                }
            }
        }
        .background(DesignColors.contentCanvas)
    }

    // MARK: - Empty State

    private var emptyTransfersView: some View {
        ContentUnavailableView {
            Label("No Active Transfers", systemImage: "arrow.up.circle")
                .font(DesignFont.title2)
        } description: {
            Text("Add media in the Queue and click Start Upload to monitor live byte-weighted progress, throughput, and verification status.")
                .font(DesignFont.callout)
                .foregroundStyle(.secondary)
                .frame(maxWidth: 420)
        } actions: {
            Button {
                appState.selectedSection = .queue
            } label: {
                Label("Open Queue", systemImage: "photo.on.rectangle.angled")
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: - Telemetry Hero Header (Mintday Sage-Mint / Forest Bento)

    private var telemetryHeader: some View {
        ZStack {
            if appState.isUploading {
                FlyingTransferParticles(isActive: appState.isUploading)
                    .padding(.horizontal, DesignSpacing.lg)
                    .padding(.vertical, DesignSpacing.xs)
            }

            VStack(alignment: .leading, spacing: DesignSpacing.md) {
                HStack(alignment: .center, spacing: DesignSpacing.md) {
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(spacing: DesignSpacing.sm) {
                            Text(appState.isUploading ? "Uploading to Google Photos" : "Transfer Run Summary")
                                .font(DesignFont.title3)
                                .foregroundStyle(DesignColors.bentoMintInk)

                            StatusBadge(
                                label: appState.runPhaseLabel,
                                tone: phaseTone,
                                icon: phaseIcon
                            )
                        }

                        if let acct = appState.runAccount, !acct.isEmpty {
                            Text("Account: \(acct)")
                                .font(DesignFont.footnote)
                                .foregroundStyle(DesignColors.bentoMintSubtleInk)
                        }
                    }

                    Spacer()

                    if appState.isUploading {
                        Button(role: .destructive) {
                            appState.requestCancelUpload()
                        } label: {
                            Label(
                                appState.isCancelling ? "Cancelling…" : "Cancel",
                                systemImage: "stop.circle.fill"
                            )
                        }
                        .buttonStyle(.bordered)
                        .disabled(appState.isCancelling)
                        .help("Gracefully cancel upload and flush resume cache (⌘.)")
                    } else if appState.retryableTransferCount > 0 {
                        Button {
                            appState.retryFailed()
                        } label: {
                            Label("Retry Failed (\(appState.retryableTransferCount))", systemImage: "arrow.clockwise")
                                .monospacedDigit()
                        }
                        .buttonStyle(.borderedProminent)
                        .help("Queue failed and cancelled items for retry (⌘R)")
                    }

                    SpotArtView(
                        name: "spot_vault",
                        size: 58,
                        fallbackSymbol: "icloud.and.arrow.up.fill",
                        fallbackTint: DesignColors.bentoMintAccent
                    )
                }

                VStack(alignment: .leading, spacing: DesignSpacing.md) {
                    HStack(alignment: .center, spacing: DesignSpacing.md) {
                        SegmentedPillMeter(
                            progress: appState.overallProgressFraction,
                            segments: 10,
                            activeColor: appState.isCancelling ? .orange : DesignColors.bentoMintAccent,
                            inactiveColor: DesignColors.bentoMintDivider,
                            height: 22,
                            spacing: 5
                        )
                        .accessibilityLabel("Overall upload progress")

                        Text(String(format: "%.1f%%", appState.overallProgressFraction * 100.0))
                            .font(.system(size: 20, weight: .bold, design: .rounded))
                            .monospacedDigit()
                            .foregroundStyle(DesignColors.bentoMintInk)
                            .contentTransition(.numericText())
                            .animation(.spring(response: 0.35, dampingFraction: 0.84), value: appState.overallProgressPercentInt)
                            .frame(width: 68, alignment: .trailing)
                    }

                    Rectangle()
                        .fill(DesignColors.bentoMintDivider)
                        .frame(height: 1)

                    HStack(spacing: DesignSpacing.lg) {
                        bentoTelemetryMetric(
                            title: "Speed",
                            value: appState.isUploading
                                ? ByteFormat.speed(appState.currentSpeedBytesPerSecond)
                                : "—",
                            icon: "speedometer",
                            tint: appState.isUploading ? DesignColors.bentoMintAccent : DesignColors.bentoMintSubtleInk
                        )
                        .animation(.spring(response: 0.35, dampingFraction: 0.84), value: Int(appState.currentSpeedBytesPerSecond / 100_000))

                        bentoTelemetryMetric(
                            title: "ETA",
                            value: appState.isUploading
                                ? ByteFormat.eta(appState.estimatedEtaSeconds)
                                : "—",
                            icon: "hourglass"
                        )
                        .animation(.spring(response: 0.35, dampingFraction: 0.84), value: Int(appState.estimatedEtaSeconds ?? -1))

                        bentoTelemetryMetric(
                            title: "Elapsed",
                            value: ByteFormat.duration(appState.elapsedSeconds),
                            icon: "timer"
                        )
                        .animation(.spring(response: 0.35, dampingFraction: 0.84), value: Int(appState.elapsedSeconds))

                        bentoTelemetryMetric(
                            title: "Progress",
                            value: "\(appState.completedFilesCount) / \(max(appState.totalRunFiles, appState.transferItems.count))",
                            subtitle: "\(ByteFormat.bytes(appState.completedAndActiveBytes)) / \(ByteFormat.bytes(max(appState.totalRunBytes, appState.completedAndActiveBytes)))",
                            icon: "arrow.up.doc"
                        )
                        .animation(.spring(response: 0.35, dampingFraction: 0.84), value: appState.completedFilesCount)
                    }
                }
            }
            .padding(DesignSpacing.lg)
        }
        .background(
            RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                .fill(DesignColors.bentoMintGradient)
        )
        .overlay(
            RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                .strokeBorder(DesignColors.bentoMintBorder, lineWidth: 1)
        )
        .shadow(color: Color.black.opacity(0.06), radius: 8, y: 3)
        .padding(DesignSpacing.lg)
        .background(DesignColors.windowBackground.opacity(0.65))
    }

    private func bentoTelemetryMetric(
        title: String,
        value: String,
        subtitle: String? = nil,
        icon: String,
        tint: Color = DesignColors.bentoMintInk
    ) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: DesignSpacing.xs) {
                Image(systemName: icon)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(DesignColors.bentoMintSubtleInk)
                Text(title)
                    .font(DesignFont.subheadline)
                    .foregroundStyle(DesignColors.bentoMintSubtleInk)
                    .lineLimit(1)
            }
            Text(value)
                .font(.system(.title3, design: .rounded).weight(.semibold))
                .monospacedDigit()
                .foregroundStyle(tint)
                .contentTransition(.numericText())
                .lineLimit(1)
            if let subtitle, !subtitle.isEmpty {
                Text(subtitle)
                    .font(DesignFont.footnote)
                    .monospacedDigit()
                    .foregroundStyle(DesignColors.bentoMintSubtleInk)
                    .contentTransition(.numericText())
                    .lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(title): \(value)")
    }

    private var phaseTone: StatusTone {
        if appState.isCancelling { return .warning }
        if appState.isUploading { return .info }
        if appState.failedTransferCount > 0 { return .error }
        if let end = appState.lastRunEnd, end.totals.cancelled > 0 { return .warning }
        return .success
    }

    private var phaseIcon: String {
        if appState.isCancelling { return "slash.circle" }
        if appState.isUploading { return "arrow.up.circle.fill" }
        if appState.failedTransferCount > 0 { return "exclamationmark.triangle.fill" }
        return "checkmark.circle.fill"
    }

    // MARK: - Filter Bar

    private var filterBar: some View {
        HStack(spacing: DesignSpacing.sm) {
            ForEach(TransferFilter.allCases) { filter in
                let count = appState.transferCount(for: filter)
                let isSelected = appState.transferFilter == filter
                Button {
                    appState.transferFilter = filter
                } label: {
                    HStack(spacing: 5) {
                        Text(filter.title)
                            .font(DesignFont.subheadline)
                        Text("\(count)")
                            .font(DesignFont.caption)
                            .monospacedDigit()
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(
                                isSelected
                                    ? Color.white.opacity(0.22)
                                    : DesignColors.hairline.opacity(0.6),
                                in: Capsule()
                            )
                    }
                    .foregroundStyle(isSelected ? Color.white : Color.primary)
                    .padding(.horizontal, DesignSpacing.sm + 2)
                    .padding(.vertical, 5)
                    .background(
                        isSelected ? Color.accentColor : DesignColors.controlFill,
                        in: Capsule()
                    )
                    .overlay(
                        Capsule()
                            .strokeBorder(
                                isSelected ? Color.clear : DesignColors.hairline,
                                lineWidth: 1
                            )
                    )
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(filter.title): \(count)")
            }

            Spacer()

            if let deletedCount = deletedItemsCount, deletedCount > 0 {
                StatusBadge(
                    label: "\(deletedCount) Verified & Deleted",
                    tone: .neutral,
                    icon: "checkmark.seal.fill",
                    monospacedDigits: true
                )
            }
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, DesignSpacing.sm)
        .background(DesignColors.windowBackground.opacity(0.45))
    }

    private var deletedItemsCount: Int? {
        let count = appState.transferItems.filter(\.deleted).count
        return count > 0 ? count : nil
    }

    private func errorBanner(_ message: String) -> some View {
        HStack(spacing: DesignSpacing.sm) {
            Image(systemName: "xmark.octagon.fill")
                .foregroundStyle(.red)
            Text(message)
                .font(DesignFont.callout)
                .foregroundStyle(.primary)
                .lineLimit(2)
            Spacer()
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, DesignSpacing.sm)
        .background(DesignColors.dangerFill)
    }

    // MARK: - Transfer File List

    private var transferList: some View {
        ScrollView {
            LazyVStack(spacing: 0) {
                ForEach(appState.filteredTransferItems) { item in
                    TransferRowView(
                        item: item,
                        isSelected: appState.selectedTransferItem?.id == item.id
                    )
                    .onTapGesture {
                        appState.selectedTransferID = item.id
                    }
                    .onTapGesture(count: 2) {
                        appState.selectedTransferID = item.id
                        QuickLookCoordinator.shared.openPreview(for: [item.url])
                    }
                    .contextMenu {
                        Button("Quick Look") {
                            QuickLookCoordinator.shared.openPreview(for: [item.url])
                        }
                        Button("Reveal in Finder") {
                            appState.revealInFinder(path: item.path)
                        }
                        if let code = item.errorCode, let msg = item.errorMessage {
                            Button("Copy Error") {
                                appState.copyToPasteboard("[\(code)] \(msg)", toastMessage: "Copied error details")
                            }
                        }
                        if let key = item.mediaKey, !key.isEmpty {
                            Button("Copy Media Key") {
                                appState.copyToPasteboard(key, toastMessage: "Copied media key")
                            }
                        }
                    }

                    Divider()
                        .padding(.leading, 56)
                }
            }
        }
    }

    // MARK: - Selected File Detail Pane

    private func selectedDetailPane(for item: TransferItem) -> some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            HStack(alignment: .center, spacing: DesignSpacing.sm) {
                Text(item.fileName)
                    .font(DesignFont.headline)
                    .lineLimit(1)

                StatusBadge(label: item.status.label, tone: item.status.tone, icon: item.status.sfSymbol)

                if item.deleted {
                    StatusBadge(label: "Deleted Locally", tone: .neutral, icon: "checkmark.seal.fill")
                }

                Spacer()

                if item.errorMessage != nil || item.errorCode != nil {
                    Button {
                        let summary = [
                            item.errorCode.map { "[\($0)]" },
                            item.errorMessage,
                            item.recoveryHint.map { "Hint: \($0)" },
                        ]
                        .compactMap { $0 }
                        .joined(separator: " ")
                        appState.copyToPasteboard(summary, toastMessage: "Copied error details")
                    } label: {
                        Label("Copy Error", systemImage: "doc.on.doc")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }

                Button {
                    appState.revealInFinder(path: item.path)
                } label: {
                    Label("Reveal in Finder", systemImage: "folder")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }

            Text(item.path)
                .font(DesignFont.monoDetail)
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .truncationMode(.middle)
                .textSelection(.enabled)

            if let mediaKey = item.mediaKey, !mediaKey.isEmpty {
                HStack(spacing: DesignSpacing.xs) {
                    Text("Media Key:")
                        .font(DesignFont.footnote.weight(.medium))
                        .foregroundStyle(.secondary)
                    Text(mediaKey)
                        .font(DesignFont.monoDetail)
                        .foregroundStyle(.primary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .textSelection(.enabled)
                }
            }

            if let reason = item.reason, !reason.isEmpty {
                Text("Reason: \(reason)")
                    .font(DesignFont.callout)
                    .foregroundStyle(.secondary)
            }

            if item.status == .failed || item.errorCode != nil || item.errorMessage != nil {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: DesignSpacing.xs) {
                        if let code = item.errorCode, !code.isEmpty {
                            Text("[\(code)]")
                                .font(DesignFont.monoDetail.weight(.semibold))
                                .foregroundStyle(.red)
                        }
                        if let err = item.errorMessage, !err.isEmpty {
                            Text(err)
                                .font(DesignFont.callout)
                                .foregroundStyle(.primary)
                        }
                    }

                    if let hint = item.recoveryHint ?? RecoveryHints.hint(for: item.errorCode) {
                        HStack(alignment: .top, spacing: 6) {
                            Image(systemName: "lightbulb.fill")
                                .font(.caption)
                                .foregroundStyle(.orange)
                                .padding(.top, 2)
                            Text(hint)
                                .font(DesignFont.footnote)
                                .foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .padding(DesignSpacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(DesignColors.dangerFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                .overlay(
                    RoundedRectangle(cornerRadius: DesignRadius.control)
                        .strokeBorder(DesignColors.dangerBorder, lineWidth: 1)
                )
            }
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, DesignSpacing.md)
        .background(DesignColors.windowBackground.opacity(0.7))
    }
}

// MARK: - Transfer Row View

struct TransferRowView: View {
    let item: TransferItem
    let isSelected: Bool

    var body: some View {
        HStack(spacing: DesignSpacing.md) {
            MediaThumbnailView(
                path: item.path,
                maxPixelSize: 72,
                cornerRadius: DesignRadius.control,
                showBadges: false
            )
            .frame(width: 34, height: 34)

            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: DesignSpacing.xs) {
                    Text(item.fileName)
                        .font(DesignFont.headline)
                        .lineLimit(1)
                        .truncationMode(.middle)

                    if item.attempt > 1 {
                        Text("Attempt \(item.attempt)")
                            .font(DesignFont.caption)
                            .monospacedDigit()
                            .foregroundStyle(.orange)
                    }
                }

                if item.status.isInFlight && item.totalBytes > 0 {
                    HStack(spacing: DesignSpacing.sm) {
                        GPicLinearProgressBar(
                            value: item.progressFraction,
                            tint: item.status == .staging ? .cyan : nil,
                            height: 5
                        )
                            .frame(maxWidth: 220)

                        Text(
                            item.status == .staging
                                ? "Staging · \(ByteFormat.bytes(item.bytesUploaded)) / \(ByteFormat.bytes(item.totalBytes))"
                                : "\(ByteFormat.bytes(item.bytesUploaded)) / \(ByteFormat.bytes(item.totalBytes))"
                        )
                            .font(DesignFont.footnote)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                } else {
                    HStack(spacing: DesignSpacing.xs) {
                        Text(item.parentFolderName)
                            .font(DesignFont.footnote)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)

                        if item.totalBytes > 0 {
                            Text("·")
                                .foregroundStyle(.tertiary)
                            Text(ByteFormat.bytes(item.totalBytes))
                                .font(DesignFont.footnote)
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }

                        if let code = item.errorCode, !code.isEmpty {
                            Text("·")
                                .foregroundStyle(.tertiary)
                            Text("[\(code)]")
                                .font(DesignFont.monoCaption)
                                .foregroundStyle(.red)
                        } else if let reason = item.reason, !reason.isEmpty {
                            Text("·")
                                .foregroundStyle(.tertiary)
                            Text(reason)
                                .font(DesignFont.footnote)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                        }
                    }
                }
            }

            Spacer(minLength: DesignSpacing.sm)

            if item.deleted {
                Image(systemName: "checkmark.seal.fill")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .help("Original deleted after verification")
            }

            if let key = item.mediaKey, !key.isEmpty, item.status == .uploaded {
                Text(String(key.prefix(12)) + (key.count > 12 ? "…" : ""))
                    .font(DesignFont.monoCaption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: 4))
            }

            StatusBadge(
                label: item.status.label,
                tone: item.status.tone,
                icon: item.status.sfSymbol
            )
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, 9)
        .background(isSelected ? Color.accentColor.opacity(0.11) : Color.clear)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilitySummary)
    }

    private var accessibilitySummary: String {
        var parts = [item.fileName, ByteFormat.bytes(item.totalBytes), item.status.label]
        if item.status.isInFlight, item.totalBytes > 0 {
            let pct = Int((item.progressFraction * 100.0).rounded())
            parts.append("\(pct) percent")
        }
        if let code = item.errorCode {
            parts.append("error \(code)")
        }
        return parts.joined(separator: ", ")
    }
}

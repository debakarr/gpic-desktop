import AppKit
import CoreGraphics
import Foundation
import GPicCore
import SwiftUI

enum ScreenshotExportError: Error, LocalizedError {
    case renderFailed(String)
    case pngEncodingFailed(String)

    var errorDescription: String? {
        switch self {
        case .renderFailed(let name): return "ImageRenderer produced no CGImage for \(name)"
        case .pngEncodingFailed(let name): return "Failed to encode PNG data for \(name)"
        }
    }
}

@MainActor
enum ScreenshotExporter {
    static func exportAll(to outputDirectory: URL) throws {
        try FileManager.default.createDirectory(at: outputDirectory, withIntermediateDirectories: true)

        let thumbs = DemoThumbnailArt.generateAll()

        // 1. mac-hero.png — Light mode, 1280×800 logical (2560×1600 @2x)
        let heroState = makeHeroDemoState(thumbnails: thumbs)
        let heroView = ScreenshotWindowShell(
            appState: heroState,
            selectedSection: .queue,
            showInspector: true,
            searchPlaceholder: "Filter queued files or albums",
            colorScheme: .light
        ) {
            HStack(spacing: 0) {
                SnapshotQueuePane()
                    .environment(heroState)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                Divider()
                SnapshotPlanInspectorPane()
                    .environment(heroState)
                    .frame(width: 304)
            }
        }
        try render(
            view: heroView,
            size: CGSize(width: 1280, height: 800),
            colorScheme: .light,
            to: outputDirectory.appendingPathComponent("mac-hero.png")
        )

        // 2. mac-transfers.png — Dark mode, 1280×780 logical (2560×1560 @2x)
        let transfersState = makeTransfersDemoState(thumbnails: thumbs)
        let transfersView = ScreenshotWindowShell(
            appState: transfersState,
            selectedSection: .transfers,
            showInspector: false,
            searchPlaceholder: "Filter transfers or error codes",
            colorScheme: .dark
        ) {
            SnapshotTransfersPane()
                .environment(transfersState)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        try render(
            view: transfersView,
            size: CGSize(width: 1280, height: 830),
            colorScheme: .dark,
            to: outputDirectory.appendingPathComponent("mac-transfers.png")
        )

        // 3. mac-accounts-doctor.png — Light mode, 1280×740 logical (2560×1480 @2x)
        let accountsDoctorState = makeAccountsDoctorDemoState()
        let accountsDoctorView = ScreenshotWindowShell(
            appState: accountsDoctorState,
            selectedSection: .accounts,
            showInspector: false,
            searchPlaceholder: "Search accounts or checks",
            colorScheme: .light
        ) {
            AccountsAndDiagnosticsCompositeView()
                .environment(accountsDoctorState)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        try render(
            view: accountsDoctorView,
            size: CGSize(width: 1280, height: 740),
            colorScheme: .light,
            to: outputDirectory.appendingPathComponent("mac-accounts-doctor.png")
        )

        // 4. mac-history.png — Light mode, 1280×760 logical (2560×1520 @2x)
        let historyState = makeHistoryDemoState()
        let historyView = ScreenshotWindowShell(
            appState: historyState,
            selectedSection: .history,
            showInspector: false,
            searchPlaceholder: "Filter history by account or folder",
            colorScheme: .light
        ) {
            SnapshotHistoryPane()
                .environment(historyState)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        try render(
            view: historyView,
            size: CGSize(width: 1280, height: 760),
            colorScheme: .light,
            to: outputDirectory.appendingPathComponent("mac-history.png")
        )
    }

    private static func render<V: View>(
        view: V,
        size: CGSize,
        colorScheme: ColorScheme,
        to url: URL
    ) throws {
        let appearanceName: NSAppearance.Name = colorScheme == .dark ? .darkAqua : .aqua
        let appearance = NSAppearance(named: appearanceName) ?? NSAppearance.currentDrawing()

        let framedView = view
            .frame(width: size.width, height: size.height)
            .environment(\.colorScheme, colorScheme)
            .preferredColorScheme(colorScheme)

        var renderedCGImage: CGImage?
        appearance.performAsCurrentDrawingAppearance {
            let renderer = ImageRenderer(content: framedView)
            renderer.proposedSize = ProposedViewSize(size)
            renderer.scale = 2.0
            renderedCGImage = renderer.cgImage
        }

        guard let cgImage = renderedCGImage else {
            throw ScreenshotExportError.renderFailed(url.lastPathComponent)
        }

        let rep = NSBitmapImageRep(cgImage: cgImage)
        rep.size = size
        guard let pngData = rep.representation(using: .png, properties: [:]) else {
            throw ScreenshotExportError.pngEncodingFailed(url.lastPathComponent)
        }
        try pngData.write(to: url, options: .atomic)
    }

    // MARK: - Synthetic Demo States (Zero Real Secrets or User Paths)

    private static func makeHeroDemoState(thumbnails: [String: NSImage]) -> AppState {
        let state = AppState(isPreviewMode: true)
        state.selectedSection = .queue
        state.queueViewMode = .grid
        state.showInspector = true
        state.albumMode = .auto
        state.quality = .original
        state.recursive = true
        state.threads = 0
        state.deletePolicy = .keep

        state.accounts = demoAccounts()
        state.activeAccountEmail = "alex@example.com"
        state.selectedAccount = "alex@example.com"
        state.doctorResponse = demoDoctorResponse()
        state.historyEntries = demoHistoryEntries()

        let root1 = "/Volumes/DJI_Action4/DCIM/100_BIGSUR"
        let root2 = "/Volumes/DJI_Action4/DCIM/101_YOSEMITE"
        state.queuedRoots = [root1, root2]

        let files: [(String, Int64, String, String?)] = [
            ("\(root1)/DJI_20260412_064812.JPG", 8_420_112, "100_BIGSUR", "mountain_sunset"),
            ("\(root1)/DJI_20260412_071405.JPG", 9_184_510, "100_BIGSUR", "ocean_waves"),
            ("\(root1)/DJI_20260412_083219.MP4", 184_620_400, "100_BIGSUR", "coastal_cliffs"),
            ("\(root1)/DJI_20260412_112044.JPG", 7_851_290, "100_BIGSUR", "golden_hour"),
            ("\(root2)/DJI_20260413_091522.JPG", 11_340_820, "101_YOSEMITE", "forest_trail"),
            ("\(root2)/DJI_20260413_145109.JPG", 10_219_640, "101_YOSEMITE", "alpine_lake"),
            ("\(root2)/DJI_20260413_194833.JPG", 8_910_420, "101_YOSEMITE", "city_skyline"),
            ("\(root2)/DJI_20260413_221640.JPG", 12_480_190, "101_YOSEMITE", "night_stars"),
            ("\(root2)/DJI_20260413_221804.DNG", 46_280_000, "101_YOSEMITE", "yosemite_valley"),
        ]

        var planned: [PlannedFileItem] = []
        var demoMap: [String: NSImage] = [:]
        var totalBytes: Int64 = 0
        for (path, size, album, artKey) in files {
            planned.append(PlannedFileItem(path: path, sizeBytes: size, albumName: album, deletePolicy: "keep"))
            totalBytes += size
            if let artKey, let image = thumbnails[artKey] {
                demoMap[path] = image
            }
        }
        state.demoThumbnails = demoMap
        state.selectedQueueFilePath = planned.first?.path

        let roots = [
            ScanRootItem(root: root1, exists: true, isDir: true, fileCount: 4, totalBytes: 210_076_312),
            ScanRootItem(root: root2, exists: true, isDir: true, fileCount: 5, totalBytes: 89_231_070),
        ]
        state.dryRunPlan = UploadPlanData(
            dryRun: true,
            accountEmail: "alex@example.com",
            totalFiles: planned.count,
            totalBytes: totalBytes,
            threads: 6,
            quality: "Original (Pixel XL)",
            albumMode: "auto",
            albumName: "",
            deletePolicy: "keep",
            roots: roots,
            issues: [],
            files: planned
        )

        return state
    }

    private static func makeTransfersDemoState(thumbnails: [String: NSImage]) -> AppState {
        let state = AppState(isPreviewMode: true)
        state.selectedSection = .transfers
        state.accounts = demoAccounts()
        state.activeAccountEmail = "alex@example.com"
        state.selectedAccount = "alex@example.com"
        state.doctorResponse = demoDoctorResponse()
        state.historyEntries = demoHistoryEntries()

        let base = "/Volumes/DJI_Action4/DCIM/100_BIGSUR"
        let items: [(TransferItem, String?)] = [
            (
                TransferItem(
                    path: "\(base)/DJI_20260412_083219.MP4",
                    fileName: "DJI_20260412_083219.MP4",
                    status: .uploading,
                    bytesUploaded: 132_926_688,
                    totalBytes: 184_620_400,
                    attempt: 1,
                    message: "Streaming chunk 512/720",
                    mediaKey: nil,
                    deleted: false,
                    reason: nil,
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                ),
                "coastal_cliffs"
            ),
            (
                TransferItem(
                    path: "\(base)/DJI_20260412_091145.MP4",
                    fileName: "DJI_20260412_091145.MP4",
                    status: .staging,
                    bytesUploaded: 64_180_224,
                    totalBytes: 142_600_000,
                    attempt: 1,
                    message: "Staging locally while hashing",
                    mediaKey: nil,
                    deleted: false,
                    reason: nil,
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                ),
                "ocean_waves"
            ),
            (
                TransferItem(
                    path: "\(base)/DJI_20260413_145109.JPG",
                    fileName: "DJI_20260413_145109.JPG",
                    status: .committing,
                    bytesUploaded: 10_219_640,
                    totalBytes: 10_219_640,
                    attempt: 1,
                    message: "Committing media token",
                    mediaKey: nil,
                    deleted: false,
                    reason: nil,
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                ),
                "alpine_lake"
            ),
            (
                TransferItem(
                    path: "\(base)/DJI_20260412_064812.JPG",
                    fileName: "DJI_20260412_064812.JPG",
                    status: .uploaded,
                    bytesUploaded: 8_420_112,
                    totalBytes: 8_420_112,
                    attempt: 1,
                    message: "",
                    mediaKey: "AF1QipN8k2xR9vLmQ4pW",
                    deleted: false,
                    reason: nil,
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                ),
                "mountain_sunset"
            ),
            (
                TransferItem(
                    path: "\(base)/DJI_20260412_071405.JPG",
                    fileName: "DJI_20260412_071405.JPG",
                    status: .uploaded,
                    bytesUploaded: 9_184_510,
                    totalBytes: 9_184_510,
                    attempt: 1,
                    message: "",
                    mediaKey: "AF1QipP3m9Tz1cVbH7nE",
                    deleted: false,
                    reason: nil,
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                ),
                "golden_hour"
            ),
            (
                TransferItem(
                    path: "\(base)/DJI_20260412_112044.JPG",
                    fileName: "DJI_20260412_112044.JPG",
                    status: .skipped,
                    bytesUploaded: 7_851_290,
                    totalBytes: 7_851_290,
                    attempt: 1,
                    message: "",
                    mediaKey: "AF1QipK7q4Ws8dFgY2jA",
                    deleted: false,
                    reason: "Exact SHA-1 already in library",
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                ),
                "forest_trail"
            ),
            (
                TransferItem(
                    path: "\(base)/DJI_20260412_221640.JPG",
                    fileName: "DJI_20260412_221640.JPG",
                    status: .failed,
                    bytesUploaded: 0,
                    totalBytes: 12_480_190,
                    attempt: 3,
                    message: "",
                    mediaKey: nil,
                    deleted: false,
                    reason: nil,
                    errorCode: "rate_limited",
                    errorMessage: "HTTP 429 Too Many Requests from PhotosFeService (retry budget exhausted).",
                    recoveryHint: RecoveryHints.hint(for: "rate_limited")
                ),
                "night_stars"
            ),
        ]

        var demoMap: [String: NSImage] = [:]
        for (item, key) in items {
            if let key, let img = thumbnails[key] {
                demoMap[item.path] = img
            }
        }
        state.demoThumbnails = demoMap
        state.transferItems = items.map(\.0)
        state.selectedTransferID = items[6].0.id
        state.isUploading = true
        state.runPhaseLabel = "Uploading (6 threads)"
        state.runAccount = "alex@example.com"
        state.totalRunFiles = items.count
        state.totalRunBytes = items.reduce(Int64(0)) { $0 + $1.0.totalBytes }
        state.elapsedSeconds = 42
        state.currentSpeedBytesPerSecond = 28_400_000
        state.estimatedEtaSeconds = 18

        return state
    }

    private static func makeAccountsDoctorDemoState() -> AppState {
        let state = AppState(isPreviewMode: true)
        state.selectedSection = .accounts
        state.accounts = demoAccounts()
        state.activeAccountEmail = "alex@example.com"
        state.selectedAccount = "alex@example.com"
        state.doctorResponse = demoDoctorResponse()
        state.historyEntries = demoHistoryEntries()
        return state
    }

    private static func makeHistoryDemoState() -> AppState {
        let state = AppState(isPreviewMode: true)
        state.selectedSection = .history
        state.accounts = demoAccounts()
        state.activeAccountEmail = "alex@example.com"
        state.selectedAccount = "alex@example.com"
        state.doctorResponse = demoDoctorResponse()
        state.historyEntries = demoHistoryEntries()
        state.selectedHistoryEntryID = state.historyEntries.first?.id
        return state
    }

    private static func demoAccounts() -> [CredentialSummary] {
        [
            CredentialSummary(
                email: "alex@example.com",
                active: true,
                tokenPresent: true,
                service: "oauth2:https://www.googleapis.com/auth/photos.native",
                lastUsed: "2026-04-14T18:24:00Z"
            ),
            CredentialSummary(
                email: "backup@example.com",
                active: false,
                tokenPresent: true,
                service: "oauth2:https://www.googleapis.com/auth/photos.native",
                lastUsed: "2026-04-10T09:12:00Z"
            ),
        ]
    }

    private static func demoDoctorResponse() -> DoctorResponse {
        DoctorResponse(
            schemaVersion: 1,
            command: "doctor",
            ok: true,
            online: true,
            checks: [
                DoctorCheck(
                    name: "config_file",
                    status: "ok",
                    message: "Config loaded from ~/.config/gpic/config.json (schema valid)."
                ),
                DoctorCheck(
                    name: "config_permissions",
                    status: "ok",
                    message: "Credential storage permissions are 0600 (owner read/write only)."
                ),
                DoctorCheck(
                    name: "accounts",
                    status: "ok",
                    message: "2 stored accounts verified with 'photos.native' service scope; active: alex@example.com."
                ),
                DoctorCheck(
                    name: "resume_cache",
                    status: "ok",
                    message: "Resume cache healthy at upload_cache.json (0 active sessions, 12 KB)."
                ),
                DoctorCheck(
                    name: "online_auth",
                    status: "ok",
                    message: "Token exchange succeeded for alex@example.com (photos.native bearer verified)."
                ),
            ],
            summary: DoctorSummary(ok: 5, warn: 0, error: 0)
        )
    }

    private static func demoHistoryEntries() -> [HistoryEntry] {
        [
            HistoryEntry(
                timestamp: "2026-04-16T18:20:00Z",
                accountEmail: "alex@example.com",
                totalFiles: 64,
                uploaded: 58,
                skipped: 6,
                failed: 0,
                cancelled: 0,
                deleted: 0,
                totalBytes: 2_480_000_000,
                elapsedSeconds: 94.2,
                status: "completed",
                roots: ["/Volumes/DJI_Action4/DCIM/100_BIGSUR"]
            ),
            HistoryEntry(
                timestamp: "2026-04-15T19:40:00Z",
                accountEmail: "alex@example.com",
                totalFiles: 92,
                uploaded: 88,
                skipped: 4,
                failed: 0,
                cancelled: 0,
                deleted: 0,
                totalBytes: 3_620_000_000,
                elapsedSeconds: 132.5,
                status: "completed",
                roots: ["/Volumes/DJI_Action4/DCIM/101_YOSEMITE"]
            ),
            HistoryEntry(
                timestamp: "2026-04-14T11:15:00Z",
                accountEmail: "alex@example.com",
                totalFiles: 28,
                uploaded: 26,
                skipped: 2,
                failed: 0,
                cancelled: 0,
                deleted: 0,
                totalBytes: 940_000_000,
                elapsedSeconds: 38.0,
                status: "completed",
                roots: ["/Volumes/SD_CARD/DCIM/103_SUNSET"]
            ),
            HistoryEntry(
                timestamp: "2026-04-13T15:05:00Z",
                accountEmail: "backup@example.com",
                totalFiles: 120,
                uploaded: 118,
                skipped: 2,
                failed: 0,
                cancelled: 0,
                deleted: 0,
                totalBytes: 4_120_000_000,
                elapsedSeconds: 158.0,
                status: "completed",
                roots: ["/Volumes/SD_CARD/DCIM/102_COAST"]
            ),
            HistoryEntry(
                timestamp: "2026-04-11T09:50:00Z",
                accountEmail: "alex@example.com",
                totalFiles: 45,
                uploaded: 41,
                skipped: 4,
                failed: 0,
                cancelled: 0,
                deleted: 0,
                totalBytes: 1_780_000_000,
                elapsedSeconds: 67.4,
                status: "completed",
                roots: ["/Volumes/DJI_Action4/DCIM/099_TRAIL"]
            ),
            HistoryEntry(
                timestamp: "2026-04-10T17:12:00Z",
                accountEmail: "alex@example.com",
                totalFiles: 74,
                uploaded: 70,
                skipped: 3,
                failed: 1,
                cancelled: 0,
                deleted: 0,
                totalBytes: 2_890_000_000,
                elapsedSeconds: 112.1,
                status: "completed_with_errors",
                roots: ["/Volumes/SD_CARD/DCIM/098_NIGHT"],
                failedPaths: ["/Volumes/SD_CARD/DCIM/098_NIGHT/DJI_0042.MP4"]
            ),
        ]
    }
}

// MARK: - ImageRenderer-Safe Native Control Helpers
// (SwiftUI ImageRenderer renders AppKit NSViewRepresentable controls like NSScrollView,
// NSButton, NSSegmentedControl, and NSProgressIndicator as empty/placeholders; these pure
// SwiftUI primitives render identical macOS visuals cleanly at 2x Retina.)

private struct SnapshotButtonPill: View {
    let title: String
    var icon: String? = nil
    var prominent: Bool = false
    var destructive: Bool = false
    var compact: Bool = false
    var capsule: Bool = false

    var body: some View {
        HStack(spacing: 5) {
            if let icon {
                Image(systemName: icon)
                    .font(.system(size: compact ? 11 : 12, weight: .semibold))
            }
            Text(title)
                .font(.system(size: compact ? 11.5 : 12.5, weight: prominent ? .semibold : .medium))
                .lineLimit(1)
        }
        .foregroundStyle(foregroundColor)
        .padding(.horizontal, compact ? 10 : 12)
        .padding(.vertical, compact ? 4.5 : 6)
        .background {
            if capsule {
                Capsule().fill(backgroundStyle)
            } else {
                RoundedRectangle(cornerRadius: DesignRadius.control, style: .continuous)
                    .fill(backgroundStyle)
            }
        }
        .overlay {
            if capsule {
                Capsule()
                    .strokeBorder(borderColor, lineWidth: prominent ? 0 : 1)
            } else {
                RoundedRectangle(cornerRadius: DesignRadius.control, style: .continuous)
                    .strokeBorder(borderColor, lineWidth: prominent ? 0 : 1)
            }
        }
    }

    private var foregroundColor: Color {
        if prominent { return .white }
        if destructive { return .red }
        return .primary
    }

    private var backgroundStyle: AnyShapeStyle {
        if prominent {
            return destructive ? AnyShapeStyle(Color.red) : AnyShapeStyle(DesignColors.brandProgressGradient)
        }
        if destructive { return AnyShapeStyle(DesignColors.dangerFill) }
        return AnyShapeStyle(DesignColors.controlFill)
    }

    private var borderColor: Color {
        if destructive { return DesignColors.dangerBorder }
        return DesignColors.hairline
    }
}

private struct SnapshotSwitchControl: View {
    let isOn: Bool

    var body: some View {
        ZStack(alignment: isOn ? .trailing : .leading) {
            Capsule()
                .fill(isOn ? Color.accentColor : DesignColors.hairline)
                .frame(width: 28, height: 16)
            Circle()
                .fill(Color.white)
                .frame(width: 12, height: 12)
                .shadow(color: .black.opacity(0.18), radius: 1, y: 0.5)
                .padding(2)
        }
    }
}

private struct SnapshotSegmentedControl: View {
    let labels: [String]
    let selectedIndex: Int

    var body: some View {
        HStack(spacing: 2) {
            ForEach(Array(labels.enumerated()), id: \.offset) { idx, label in
                let isSelected = idx == selectedIndex
                Text(label)
                    .font(.system(size: 11.5, weight: isSelected ? .semibold : .regular))
                    .foregroundStyle(isSelected ? Color.primary : Color.secondary)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 4)
                    .background(
                        isSelected ? DesignColors.contentCanvas : Color.clear,
                        in: RoundedRectangle(cornerRadius: 5, style: .continuous)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: 5, style: .continuous)
                            .strokeBorder(isSelected ? DesignColors.hairline : Color.clear, lineWidth: 0.75)
                    )
            }
        }
        .padding(2)
        .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: 7, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 7, style: .continuous)
                .strokeBorder(DesignColors.hairline, lineWidth: 0.75)
        )
    }
}

private struct SnapshotCheckboxRow: View {
    let title: String
    let checked: Bool

    var body: some View {
        HStack(spacing: 7) {
            ZStack {
                RoundedRectangle(cornerRadius: 4, style: .continuous)
                    .fill(checked ? Color.accentColor : DesignColors.contentCanvas)
                    .frame(width: 14, height: 14)
                    .overlay(
                        RoundedRectangle(cornerRadius: 4, style: .continuous)
                            .strokeBorder(checked ? Color.accentColor : DesignColors.hairline, lineWidth: 1)
                    )
                if checked {
                    Image(systemName: "checkmark")
                        .font(.system(size: 9, weight: .bold))
                        .foregroundStyle(.white)
                }
            }
            Text(title)
                .font(DesignFont.callout)
                .foregroundStyle(.primary)
            Spacer(minLength: 0)
        }
    }
}

// MARK: - Snapshot 1: Queue Grid + Plan Inspector

private struct SnapshotQueuePane: View {
    @Environment(AppState.self) private var appState

    private let columns = [
        GridItem(.flexible(), spacing: DesignSpacing.md),
        GridItem(.flexible(), spacing: DesignSpacing.md),
        GridItem(.flexible(), spacing: DesignSpacing.md),
    ]

    var body: some View {
        VStack(spacing: 0) {
            // Queue Header Bar
            VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                HStack(spacing: DesignSpacing.sm) {
                    ForEach(appState.dryRunPlan?.roots ?? []) { root in
                        HStack(spacing: 6) {
                            Image(systemName: "folder.fill")
                                .font(.caption)
                                .foregroundStyle(Color.accentColor)
                            Text(URL(fileURLWithPath: root.root).lastPathComponent)
                                .font(DesignFont.subheadline)
                            Text("\(root.fileCount)")
                                .font(DesignFont.caption)
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                            Image(systemName: "xmark.circle.fill")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        .padding(.horizontal, DesignSpacing.sm)
                        .padding(.vertical, 5)
                        .background(DesignColors.controlFill, in: Capsule())
                        .overlay(Capsule().strokeBorder(DesignColors.hairline, lineWidth: 1))
                    }

                    Spacer()

                    // Grid / List segmented pill
                    HStack(spacing: 2) {
                        Image(systemName: "square.grid.2x2")
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(.primary)
                            .frame(width: 30, height: 22)
                            .background(DesignColors.contentCanvas, in: RoundedRectangle(cornerRadius: 5))
                            .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(DesignColors.hairline, lineWidth: 0.75))
                        Image(systemName: "list.bullet")
                            .font(.system(size: 11.5, weight: .regular))
                            .foregroundStyle(.secondary)
                            .frame(width: 30, height: 22)
                    }
                    .padding(2)
                    .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: 7))
                    .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(DesignColors.hairline, lineWidth: 0.75))

                    SnapshotButtonPill(title: "Quick Look", icon: "eye", compact: true)
                    SnapshotButtonPill(title: "Clear", compact: true)
                }

                // Media-Type Filter Pills & Summary Sub-Bar
                HStack(spacing: DesignSpacing.sm) {
                    HStack(spacing: 6) {
                        ForEach(QueueMediaFilter.allCases) { filter in
                            let count = appState.queueMediaCount(for: filter)
                            let isSelected = appState.queueMediaFilter == filter
                            HStack(spacing: 5) {
                                Text(filter.title)
                                    .font(.system(size: 12, weight: isSelected ? .semibold : .medium))
                                Text("\(count)")
                                    .font(.system(size: 10.5, weight: .medium))
                                    .monospacedDigit()
                                    .foregroundStyle(isSelected ? Color.white.opacity(0.88) : Color.secondary)
                            }
                            .foregroundStyle(isSelected ? Color.white : Color.primary)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 4)
                            .background {
                                if isSelected {
                                    Capsule().fill(DesignColors.brandProgressGradient)
                                } else {
                                    Capsule().fill(DesignColors.controlFill.opacity(0.85))
                                }
                            }
                            .overlay(
                                Capsule().strokeBorder(
                                    isSelected ? Color.clear : DesignColors.hairline.opacity(0.9),
                                    lineWidth: 0.75
                                )
                            )
                        }
                    }

                    Spacer()

                    HStack(spacing: DesignSpacing.xs) {
                        Text("\(appState.queuedFileCount) items").monospacedDigit()
                        Text("·").foregroundStyle(.tertiary)
                        Text(ByteFormat.bytes(appState.queuedTotalBytes)).monospacedDigit()
                        Text("·").foregroundStyle(.tertiary)
                        Text("\(appState.albumGroupings.count) albums").monospacedDigit()
                    }
                    .font(DesignFont.footnote)
                    .foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, DesignSpacing.lg)
            .padding(.vertical, DesignSpacing.md)
            .background(DesignColors.windowBackground.opacity(0.65))

            Divider()

            // Photographic 3x3 Grid reusing real QueueGridTile + MediaThumbnailView
            LazyVGrid(columns: columns, spacing: DesignSpacing.md) {
                ForEach(appState.plannedFiles) { file in
                    QueueGridTile(
                        file: file,
                        isSelected: appState.selectedQueueFilePath == file.path
                    )
                }
            }
            .padding(DesignSpacing.lg)

            Spacer(minLength: 0)
        }
        .background(DesignColors.contentCanvas)
    }
}

private struct SnapshotPlanInspectorPane: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 10) {
                // Mintday Sage-Mint Hero Bento Card
                VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                    HStack(alignment: .top, spacing: DesignSpacing.sm) {
                        VStack(alignment: .leading, spacing: 3) {
                            Text("UPLOAD PLAN")
                                .font(.system(size: 10, weight: .bold))
                                .tracking(0.8)
                                .foregroundStyle(DesignColors.bentoMintSubtleInk)

                            Text(ByteFormat.bytes(appState.queuedTotalBytes))
                                .font(.system(size: 22, weight: .bold, design: .rounded))
                                .monospacedDigit()
                                .foregroundStyle(DesignColors.bentoMintInk)
                                .lineLimit(1)

                            HStack(spacing: 4) {
                                Image(systemName: "checkmark.circle.fill")
                                    .font(.system(size: 10, weight: .semibold))
                                Text("Dry-Run Ready")
                                    .font(.system(size: 10.5, weight: .semibold))
                            }
                            .foregroundStyle(DesignColors.bentoMintAccent)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2.5)
                            .background(DesignColors.bentoMintChipFill, in: Capsule())
                        }

                        Spacer(minLength: 4)

                        SpotArtView(name: "spot_vault", size: 54)
                    }

                    Rectangle()
                        .fill(DesignColors.bentoMintDivider)
                        .frame(height: 1)

                    HStack(alignment: .top, spacing: DesignSpacing.sm) {
                        snapshotMetricColumn(title: "Files", value: "\(appState.queuedFileCount)")
                            .frame(minWidth: 36, maxWidth: 48, alignment: .leading)

                        Rectangle()
                            .fill(DesignColors.bentoMintDivider)
                            .frame(width: 1, height: 28)

                        snapshotMetricColumn(title: "Total Size", value: ByteFormat.bytes(appState.queuedTotalBytes))
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .layoutPriority(1)

                        Rectangle()
                            .fill(DesignColors.bentoMintDivider)
                            .frame(width: 1, height: 28)

                        snapshotMetricColumn(title: "Threads", value: "Auto (\(appState.dryRunPlan?.threads ?? 6))")
                            .frame(minWidth: 60, alignment: .leading)
                    }
                }
                .padding(DesignSpacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                        .fill(DesignColors.bentoMintGradient)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                        .strokeBorder(DesignColors.bentoMintBorder, lineWidth: 1)
                )
                .shadow(color: Color.black.opacity(0.05), radius: 6, y: 2)

                // Mintday Warm-Peach External Drive Bento Callout
                if appState.hasExternalVolumeQueued {
                    HStack(alignment: .center, spacing: DesignSpacing.sm) {
                        VStack(alignment: .leading, spacing: 3) {
                            Text("EXTERNAL DRIVE")
                                .font(.system(size: 9.5, weight: .bold))
                                .tracking(0.75)
                                .foregroundStyle(DesignColors.bentoPeachSubtleInk)
                            Text("Camera / SD Detected")
                                .font(.system(size: 13, weight: .semibold))
                                .foregroundStyle(DesignColors.bentoPeachInk)
                            Text("Stage locally to copy & hash once.")
                                .font(.system(size: 10.5))
                                .foregroundStyle(DesignColors.bentoPeachSubtleInk)
                                .lineLimit(2)
                        }
                        Spacer(minLength: 4)
                        SpotArtView(name: "spot_camera", size: 46)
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

                Divider()

                // Target Account
                VStack(alignment: .leading, spacing: 6) {
                    Text("Target Account")
                        .font(DesignFont.headline)

                    HStack {
                        Text(appState.activeCredential?.email ?? "alex@example.com")
                            .font(DesignFont.callout)
                            .lineLimit(1)
                        Spacer()
                        Image(systemName: "chevron.up.chevron.down")
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .background(DesignColors.contentCanvas, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                    .overlay(RoundedRectangle(cornerRadius: DesignRadius.control).strokeBorder(DesignColors.hairline, lineWidth: 1))

                    HStack {
                        StatusBadge(label: "photos.native", tone: .success, icon: "checkmark.seal.fill")
                        Spacer()
                        Text("Default")
                            .font(DesignFont.caption)
                            .foregroundStyle(.secondary)
                    }
                }

                Divider()

                // Quality & Concurrency
                VStack(alignment: .leading, spacing: 8) {
                    Text("Quality & Concurrency")
                        .font(DesignFont.headline)

                    SnapshotSegmentedControl(labels: ["Original", "Saver", "Quota"], selectedIndex: 0)
                        .frame(maxWidth: .infinity)

                    Text("Original (Pixel XL)")
                        .font(DesignFont.caption)
                        .foregroundStyle(.secondary)

                    HStack(spacing: DesignSpacing.sm) {
                        Text("Auto threads")
                            .font(DesignFont.callout)
                        Spacer()
                        SnapshotSwitchControl(isOn: true)
                        Text("Auto (\(appState.dryRunPlan?.threads ?? 6))")
                            .font(DesignFont.caption)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(DesignColors.controlFill, in: Capsule())
                            .overlay(Capsule().strokeBorder(DesignColors.hairline, lineWidth: 0.75))
                    }
                    .padding(.top, 2)
                }

                Divider()

                // Scan & Transfer
                VStack(alignment: .leading, spacing: 5) {
                    Text("Scan & Transfer")
                        .font(DesignFont.headline)
                    SnapshotCheckboxRow(title: "Include subfolders (-r)", checked: true)
                    SnapshotCheckboxRow(title: "Largest files first", checked: false)
                    SnapshotCheckboxRow(title: "Force re-upload (skip dedup)", checked: false)
                }

                Divider()

                // AUTO Album Preview
                VStack(alignment: .leading, spacing: 6) {
                    Text("Albums")
                        .font(DesignFont.headline)

                    SnapshotSegmentedControl(labels: ["None", "AUTO", "Custom"], selectedIndex: 1)
                        .frame(maxWidth: .infinity)

                    VStack(alignment: .leading, spacing: 5) {
                        Text("Detected folder albums")
                            .font(DesignFont.caption)
                            .foregroundStyle(.secondary)

                        ForEach(appState.albumGroupings) { group in
                            HStack(spacing: DesignSpacing.xs) {
                                Image(systemName: "rectangle.stack.fill")
                                    .font(.caption2)
                                    .foregroundStyle(DesignColors.brandSapphire)
                                Text(group.name)
                                    .font(DesignFont.footnote.weight(.medium))
                                    .lineLimit(1)
                                Spacer()
                                Text("\(group.count) · \(ByteFormat.bytes(group.bytes))")
                                    .font(DesignFont.caption)
                                    .monospacedDigit()
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                    .padding(DesignSpacing.sm)
                    .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                }

                Spacer(minLength: 0)
            }
            .padding(DesignSpacing.lg)

            // Sticky Frosted Bottom CTA Footer (Mintday Deep Forest Charcoal Pill)
            VStack(spacing: 0) {
                Divider()
                HStack(spacing: 6) {
                    Image(systemName: "icloud.and.arrow.up.fill")
                        .font(.callout.weight(.semibold))
                    Text("Start Upload (\(appState.queuedFileCount) · \(ByteFormat.bytes(appState.queuedTotalBytes)))")
                        .font(DesignFont.callout.weight(.semibold))
                        .monospacedDigit()
                        .lineLimit(1)
                }
                .foregroundStyle(DesignColors.bentoCtaForeground)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 10)
                .background(DesignColors.bentoCtaFill, in: Capsule())
                .overlay(Capsule().strokeBorder(Color.white.opacity(0.16), lineWidth: 1))
                .shadow(color: DesignColors.bentoCtaShadow.opacity(0.75), radius: 6, y: 2)
                .padding(.horizontal, DesignSpacing.lg)
                .padding(.vertical, DesignSpacing.md)
            }
            .background(DesignColors.windowBackground.opacity(0.92))
        }
        .background(DesignColors.windowBackground.opacity(0.65))
    }

    private func snapshotMetricColumn(title: String, value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title)
                .font(DesignFont.caption)
                .foregroundStyle(DesignColors.bentoMintSubtleInk)
                .lineLimit(1)
            Text(value)
                .font(.system(size: 13.5, weight: .semibold))
                .monospacedDigit()
                .foregroundStyle(DesignColors.bentoMintInk)
                .lineLimit(1)
                .minimumScaleFactor(0.78)
        }
    }
}

// MARK: - Snapshot 2: Live Dark Mode Transfers

private struct SnapshotTransfersPane: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(spacing: 0) {
            // Mintday Sage-Mint / Forest Telemetry Hero Bento Card
            ZStack {
                FlyingTransferParticles(isActive: true, staticPhase: 0.42)
                    .padding(.horizontal, DesignSpacing.lg)
                    .padding(.vertical, DesignSpacing.xs)

                VStack(alignment: .leading, spacing: DesignSpacing.md) {
                    HStack(alignment: .center, spacing: DesignSpacing.md) {
                        VStack(alignment: .leading, spacing: 3) {
                            HStack(spacing: DesignSpacing.sm) {
                                Text("Uploading to Google Photos")
                                    .font(DesignFont.title3)
                                    .foregroundStyle(DesignColors.bentoMintInk)
                                StatusBadge(
                                    label: appState.runPhaseLabel,
                                    tone: .info,
                                    icon: "arrow.up.circle.fill"
                                )
                            }
                            Text("Account: \(appState.runAccount ?? "alex@example.com")")
                                .font(DesignFont.footnote)
                                .foregroundStyle(DesignColors.bentoMintSubtleInk)
                        }

                        Spacer()

                        SnapshotButtonPill(title: "Cancel", icon: "stop.circle.fill", destructive: true)

                        SpotArtView(name: "spot_vault", size: 56)
                    }

                    VStack(alignment: .leading, spacing: DesignSpacing.md) {
                        HStack(alignment: .center, spacing: DesignSpacing.md) {
                            SegmentedPillMeter(
                                progress: appState.overallProgressFraction,
                                segments: 10,
                                activeColor: DesignColors.bentoMintAccent,
                                inactiveColor: DesignColors.bentoMintDivider,
                                height: 22,
                                spacing: 5
                            )
                            Text(String(format: "%.1f%%", appState.overallProgressFraction * 100.0))
                                .font(.system(size: 20, weight: .bold, design: .rounded))
                                .monospacedDigit()
                                .foregroundStyle(DesignColors.bentoMintInk)
                                .frame(width: 66, alignment: .trailing)
                        }

                        Rectangle()
                            .fill(DesignColors.bentoMintDivider)
                            .frame(height: 1)

                        HStack(spacing: DesignSpacing.lg) {
                            snapshotBentoMetric(
                                title: "Speed",
                                value: ByteFormat.speed(appState.currentSpeedBytesPerSecond),
                                icon: "speedometer",
                                tint: DesignColors.bentoMintAccent
                            )
                            snapshotBentoMetric(
                                title: "ETA",
                                value: ByteFormat.eta(appState.estimatedEtaSeconds),
                                icon: "hourglass"
                            )
                            snapshotBentoMetric(
                                title: "Elapsed",
                                value: ByteFormat.duration(appState.elapsedSeconds),
                                icon: "timer"
                            )
                            snapshotBentoMetric(
                                title: "Progress",
                                value: "\(appState.completedFilesCount) / \(appState.totalRunFiles)",
                                subtitle: "\(ByteFormat.bytes(appState.completedAndActiveBytes)) / \(ByteFormat.bytes(appState.totalRunBytes))",
                                icon: "arrow.up.doc"
                            )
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
            .shadow(color: Color.black.opacity(0.18), radius: 8, y: 3)
            .padding(DesignSpacing.lg)
            .background(DesignColors.windowBackground.opacity(0.65))

            Divider()

            // Filter Pills Bar
            HStack(spacing: DesignSpacing.sm) {
                ForEach(TransferFilter.allCases) { filter in
                    let count = appState.transferCount(for: filter)
                    let isSelected = appState.transferFilter == filter
                    HStack(spacing: 5) {
                        Text(filter.title)
                            .font(DesignFont.subheadline)
                        Text("\(count)")
                            .font(DesignFont.caption)
                            .monospacedDigit()
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(
                                isSelected ? Color.white.opacity(0.22) : DesignColors.hairline.opacity(0.6),
                                in: Capsule()
                            )
                    }
                    .foregroundStyle(isSelected ? Color.white : Color.primary)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(isSelected ? Color.accentColor : DesignColors.controlFill, in: Capsule())
                    .overlay(
                        Capsule().strokeBorder(isSelected ? Color.clear : DesignColors.hairline, lineWidth: 1)
                    )
                }
                Spacer()
            }
            .padding(.horizontal, DesignSpacing.lg)
            .padding(.vertical, DesignSpacing.sm)
            .background(DesignColors.windowBackground.opacity(0.45))

            Divider()

            // Transfer Rows reusing real TransferRowView
            VStack(spacing: 0) {
                ForEach(appState.transferItems) { item in
                    TransferRowView(
                        item: item,
                        isSelected: appState.selectedTransferItem?.id == item.id
                    )
                    Divider()
                        .padding(.leading, 56)
                }
            }

            Spacer(minLength: 0)

            // Selected Error Detail Pane
            if let selected = appState.selectedTransferItem {
                Divider()
                VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                    HStack(spacing: DesignSpacing.sm) {
                        Text(selected.fileName)
                            .font(DesignFont.headline)
                        StatusBadge(label: selected.status.label, tone: selected.status.tone, icon: selected.status.sfSymbol)
                        Spacer()
                        SnapshotButtonPill(title: "Copy Error", icon: "doc.on.doc", compact: true)
                        SnapshotButtonPill(title: "Reveal in Finder", icon: "folder", compact: true)
                    }

                    Text(selected.path)
                        .font(DesignFont.monoDetail)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)

                    if let code = selected.errorCode, let err = selected.errorMessage {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(spacing: DesignSpacing.xs) {
                                Text("[\(code)]")
                                    .font(DesignFont.monoDetail.weight(.semibold))
                                    .foregroundStyle(.red)
                                Text(err)
                                    .font(DesignFont.callout)
                                    .foregroundStyle(.primary)
                            }
                            if let hint = selected.recoveryHint {
                                HStack(alignment: .top, spacing: 6) {
                                    Image(systemName: "lightbulb.fill")
                                        .font(.caption)
                                        .foregroundStyle(.orange)
                                        .padding(.top, 2)
                                    Text(hint)
                                        .font(DesignFont.footnote)
                                        .foregroundStyle(.secondary)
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
        .background(DesignColors.contentCanvas)
    }

    private func snapshotBentoMetric(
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
                .lineLimit(1)
            if let subtitle, !subtitle.isEmpty {
                Text(subtitle)
                    .font(DesignFont.footnote)
                    .monospacedDigit()
                    .foregroundStyle(DesignColors.bentoMintSubtleInk)
                    .lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - Snapshot 4: History & Mintday Sky-Blue Backup Rhythm

private struct SnapshotHistoryPane: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        let days = BackupRhythmBuilder.buildLast7Days(from: appState.historyEntries)
        // Highlight the latest active day so the Mintday cobalt day halo shows live telemetry in any timezone
        let selectedDay = days.reversed().first(where: { $0.totalBytes > 0 })?.date ?? days.last?.date
        let selectedEntry = appState.historyEntries.dropFirst().first ?? appState.historyEntries.first

        VStack(spacing: 0) {
            BackupRhythmBentoCard(
                days: days,
                selectedDay: selectedDay,
                onSelectDay: { _ in },
                onClearSelection: {}
            )
            .padding(.horizontal, DesignSpacing.lg)
            .padding(.vertical, DesignSpacing.md)
            .background(DesignColors.windowBackground.opacity(0.55))

            Divider()

            HStack(spacing: 0) {
                // Left Run List
                VStack(spacing: 0) {
                    HStack {
                        Text("Recent Runs")
                            .font(DesignFont.headline)
                        Spacer()
                        Text("\(appState.historyEntries.count)")
                            .font(DesignFont.caption)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, DesignSpacing.lg)
                    .padding(.vertical, DesignSpacing.md)
                    .background(DesignColors.windowBackground.opacity(0.6))

                    Divider()

                    VStack(spacing: 0) {
                        ForEach(appState.historyEntries.prefix(5)) { entry in
                            let isSelected = entry.id == selectedEntry?.id
                            VStack(alignment: .leading, spacing: 5) {
                                HStack {
                                    Text(TimestampFormat.humanDateTime(entry.timestamp))
                                        .font(DesignFont.headline)
                                        .lineLimit(1)
                                    Spacer()
                                    StatusBadge(
                                        label: entry.failed > 0 ? "With Errors" : "Completed",
                                        tone: entry.failed > 0 ? .warning : .success
                                    )
                                }
                                Text(entry.accountEmail)
                                    .font(DesignFont.footnote)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                                HStack(spacing: DesignSpacing.sm) {
                                    Label("\(entry.uploaded)", systemImage: "checkmark.circle")
                                        .foregroundStyle(.green)
                                    Label("\(entry.skipped)", systemImage: "arrow.triangle.2.circlepath")
                                        .foregroundStyle(.orange)
                                    Spacer()
                                    Text(ByteFormat.bytes(entry.totalBytes))
                                        .foregroundStyle(.secondary)
                                }
                                .font(DesignFont.caption)
                                .monospacedDigit()
                            }
                            .padding(.horizontal, DesignSpacing.lg)
                            .padding(.vertical, DesignSpacing.md)
                            .background(isSelected ? Color.accentColor.opacity(0.11) : Color.clear)
                            Divider()
                        }
                    }

                    Spacer(minLength: 0)
                }
                .frame(width: 310)

                Divider()

                // Right Run Detail
                if let entry = selectedEntry {
                    VStack(alignment: .leading, spacing: DesignSpacing.lg) {
                        HStack(alignment: .top, spacing: DesignSpacing.md) {
                            VStack(alignment: .leading, spacing: 4) {
                                HStack(spacing: DesignSpacing.sm) {
                                    Text(TimestampFormat.humanDateTime(entry.timestamp))
                                        .font(DesignFont.title3)
                                    StatusBadge(label: "Completed", tone: .success, icon: "checkmark.circle.fill")
                                }
                                Text("Account: \(entry.accountEmail)")
                                    .font(DesignFont.callout)
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                        }

                        LazyVGrid(
                            columns: [
                                GridItem(.flexible(), spacing: DesignSpacing.md),
                                GridItem(.flexible(), spacing: DesignSpacing.md),
                                GridItem(.flexible(), spacing: DesignSpacing.md),
                            ],
                            spacing: DesignSpacing.md
                        ) {
                            MetricTile(title: "Uploaded", value: "\(entry.uploaded)", icon: "checkmark.circle", tint: .green)
                            MetricTile(title: "Skipped", value: "\(entry.skipped)", icon: "arrow.triangle.2.circlepath", tint: .orange)
                            MetricTile(title: "Failed", value: "\(entry.failed)", icon: "xmark.octagon", tint: .secondary)
                            MetricTile(title: "Cancelled", value: "\(entry.cancelled)", icon: "slash.circle", tint: .secondary)
                            MetricTile(title: "Deleted", value: "\(entry.deleted)", icon: "trash", tint: .secondary)
                            MetricTile(
                                title: "Volume & Time",
                                value: ByteFormat.bytes(entry.totalBytes),
                                subtitle: ByteFormat.duration(entry.elapsedSeconds),
                                icon: "internaldrive"
                            )
                        }
                        .gpicCard(radius: DesignRadius.card, prominent: true, padding: DesignSpacing.lg)

                        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                            Text("Source Roots")
                                .font(DesignFont.headline)

                            VStack(spacing: 0) {
                                ForEach(entry.roots, id: \.self) { root in
                                    HStack(spacing: DesignSpacing.sm) {
                                        Image(systemName: "folder")
                                            .foregroundStyle(.secondary)
                                        Text(root)
                                            .font(DesignFont.monoDetail)
                                            .lineLimit(1)
                                            .truncationMode(.middle)
                                        Spacer()
                                        SnapshotButtonPill(title: "Reveal in Finder", compact: true)
                                    }
                                    .padding(.horizontal, DesignSpacing.md)
                                    .padding(.vertical, DesignSpacing.sm)
                                }
                            }
                            .background(DesignColors.controlFill.opacity(0.6), in: RoundedRectangle(cornerRadius: DesignRadius.card))
                            .overlay(
                                RoundedRectangle(cornerRadius: DesignRadius.card)
                                    .strokeBorder(DesignColors.hairline, lineWidth: 1)
                            )
                        }

                        Spacer(minLength: 0)
                    }
                    .padding(DesignSpacing.xl)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                }
            }
        }
        .background(DesignColors.contentCanvas)
    }
}

// MARK: - Snapshot 3: Accounts & Diagnostics Composite View

private struct AccountsAndDiagnosticsCompositeView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: DesignSpacing.md) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Accounts & Diagnostics")
                        .font(DesignFont.title3)
                    Text("Verified 'photos.native' credentials and live gpic doctor health checks.")
                        .font(DesignFont.footnote)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                StatusBadge(label: "All Checks Passed", tone: .success, icon: "checkmark.seal.fill")
                SnapshotButtonPill(title: "Run Online Check", icon: "network")
                SnapshotButtonPill(title: "Add Account…", icon: "plus", prominent: true)
            }
            .padding(.horizontal, DesignSpacing.xl)
            .padding(.vertical, DesignSpacing.md)
            .background(DesignColors.windowBackground.opacity(0.65))

            Divider()

            VStack(alignment: .leading, spacing: DesignSpacing.lg) {
                // Accounts Section
                VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                    HStack {
                        Text("Stored Accounts")
                            .font(DesignFont.headline)
                        Spacer()
                        Text("\(appState.accounts.count) verified")
                            .font(DesignFont.caption)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }

                    HStack(spacing: DesignSpacing.md) {
                        ForEach(appState.accounts) { account in
                            HStack(spacing: DesignSpacing.md) {
                                ZStack {
                                    Circle()
                                        .fill(Color.green.opacity(0.14))
                                        .frame(width: 38, height: 38)
                                    Image(systemName: "person.crop.circle.fill")
                                        .font(.title3)
                                        .foregroundStyle(.green)
                                }

                                VStack(alignment: .leading, spacing: 4) {
                                    HStack(spacing: 6) {
                                        Text(account.email)
                                            .font(DesignFont.headline)
                                        if account.active {
                                            StatusBadge(label: "Active", tone: .info, icon: "star.fill")
                                        }
                                    }
                                    HStack(spacing: DesignSpacing.sm) {
                                        StatusBadge(
                                            label: account.shortService,
                                            tone: .success,
                                            icon: "checkmark.seal.fill"
                                        )
                                        Label("Token stored", systemImage: "key.fill")
                                            .font(DesignFont.caption)
                                            .foregroundStyle(.secondary)
                                    }
                                    Text("Last used: \(TimestampFormat.relativeOrShort(account.lastUsed))")
                                        .font(DesignFont.caption)
                                        .foregroundStyle(.secondary)
                                }

                                Spacer()
                            }
                            .gpicCard(radius: DesignRadius.card, prominent: true, padding: DesignSpacing.md)
                        }
                    }
                }

                // Diagnostics Section
                if let doctor = appState.doctorResponse {
                    VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                        HStack(spacing: DesignSpacing.sm) {
                            Text("System Diagnostics (gpic doctor --online)")
                                .font(DesignFont.headline)
                            Spacer()
                            StatusBadge(label: "\(doctor.summary.ok) Passed", tone: .success, icon: "checkmark.circle.fill", monospacedDigits: true)
                            StatusBadge(label: "\(doctor.summary.warn) Warnings", tone: .neutral, icon: "exclamationmark.triangle.fill", monospacedDigits: true)
                            StatusBadge(label: "\(doctor.summary.error) Errors", tone: .neutral, icon: "xmark.octagon.fill", monospacedDigits: true)
                        }

                        VStack(spacing: DesignSpacing.sm) {
                            ForEach(doctor.checks) { check in
                                HStack(alignment: .center, spacing: DesignSpacing.md) {
                                    Image(systemName: "checkmark.circle.fill")
                                        .font(.title3)
                                        .foregroundStyle(.green)

                                    VStack(alignment: .leading, spacing: 2) {
                                        HStack(spacing: DesignSpacing.sm) {
                                            Text(check.name.replacingOccurrences(of: "_", with: " ").capitalized)
                                                .font(DesignFont.headline)
                                            Text(check.name)
                                                .font(DesignFont.monoCaption)
                                                .foregroundStyle(.secondary)
                                        }
                                        Text(check.message)
                                            .font(DesignFont.callout)
                                            .foregroundStyle(.secondary)
                                            .lineLimit(1)
                                    }

                                    Spacer()

                                    StatusBadge(label: "OK", tone: .success)
                                }
                                .padding(.horizontal, DesignSpacing.md)
                                .padding(.vertical, 10)
                                .background(DesignColors.controlFill.opacity(0.65), in: RoundedRectangle(cornerRadius: DesignRadius.card))
                                .overlay(
                                    RoundedRectangle(cornerRadius: DesignRadius.card)
                                        .strokeBorder(DesignColors.hairline, lineWidth: 1)
                                )
                            }
                        }
                    }
                }

                Spacer(minLength: 0)
            }
            .padding(DesignSpacing.xl)
        }
        .background(DesignColors.contentCanvas)
    }
}

// MARK: - Realistic Native macOS Window Chrome Shell for ImageRenderer

private struct ScreenshotWindowShell<Content: View>: View {
    let appState: AppState
    let selectedSection: SidebarSection
    let showInspector: Bool
    let searchPlaceholder: String
    let colorScheme: ColorScheme
    @ViewBuilder let content: () -> Content

    private var sidebarFill: Color {
        colorScheme == .dark
            ? Color(red: 0.145, green: 0.145, blue: 0.155)
            : Color(red: 0.945, green: 0.947, blue: 0.955)
    }

    private var titlebarFill: Color {
        colorScheme == .dark
            ? Color(red: 0.165, green: 0.165, blue: 0.175)
            : Color(red: 0.968, green: 0.969, blue: 0.974)
    }

    var body: some View {
        VStack(spacing: 0) {
            // Unified macOS Titlebar + Toolbar
            HStack(spacing: DesignSpacing.md) {
                HStack(spacing: 8) {
                    trafficDot(Color(red: 1.0, green: 0.373, blue: 0.341))
                    trafficDot(Color(red: 0.996, green: 0.737, blue: 0.180))
                    trafficDot(Color(red: 0.157, green: 0.784, blue: 0.251))
                }
                .padding(.leading, 4)

                Image(systemName: "sidebar.leading")
                    .font(.system(size: 14, weight: .medium))
                    .foregroundStyle(.secondary)
                    .padding(.leading, 6)

                HStack(spacing: 6) {
                    Image(systemName: "photo.on.rectangle.angled")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(Color.accentColor)
                    Text("GPic")
                        .font(.system(size: 13, weight: .semibold))
                    Text("— \(selectedSection.title)")
                        .font(.system(size: 13, weight: .regular))
                        .foregroundStyle(.secondary)
                }

                Spacer()

                // Toolbar Search Field
                HStack(spacing: 6) {
                    Image(systemName: "magnifyingglass")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Text(searchPlaceholder)
                        .font(DesignFont.callout)
                        .foregroundStyle(.tertiary)
                        .lineLimit(1)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .frame(width: 232)
                .background(DesignColors.contentCanvas, in: RoundedRectangle(cornerRadius: 7, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                        .strokeBorder(DesignColors.hairline, lineWidth: 1)
                )

                // Toolbar Action Buttons
                HStack(spacing: DesignSpacing.sm) {
                    toolbarGlyph("plus")
                    toolbarGlyph("folder.badge.plus")
                    toolbarGlyph("arrow.clockwise")

                    if appState.isUploading {
                        SnapshotButtonPill(title: "Cancel", icon: "stop.circle.fill", destructive: true, compact: true, capsule: true)
                    } else {
                        SnapshotButtonPill(title: "Start Upload", icon: "icloud.and.arrow.up.fill", prominent: true, compact: true, capsule: true)
                    }

                    if selectedSection == .queue {
                        toolbarGlyph("sidebar.trailing", active: showInspector)
                    }
                }
            }
            .padding(.horizontal, DesignSpacing.lg)
            .frame(height: 50)
            .background(titlebarFill)

            Divider()

            // Main Split Body
            HStack(spacing: 0) {
                // Sidebar
                VStack(alignment: .leading, spacing: 0) {
                    VStack(alignment: .leading, spacing: DesignSpacing.lg) {
                        sidebarGroup(title: "Upload", items: [.queue, .transfers, .history])
                        sidebarGroup(title: "System", items: [.accounts, .diagnostics])
                    }
                    .padding(DesignSpacing.md)

                    Spacer()

                    HStack(spacing: DesignSpacing.sm) {
                        ZStack {
                            Circle()
                                .fill(DesignColors.brandEmerald.opacity(0.24))
                                .frame(width: 14, height: 14)
                            Circle()
                                .fill(DesignColors.brandEmerald)
                                .frame(width: 8, height: 8)
                        }
                        VStack(alignment: .leading, spacing: 1) {
                            Text(appState.activeCredential?.email ?? "alex@example.com")
                                .font(DesignFont.footnote.weight(.semibold))
                                .lineLimit(1)
                            Text("photos.native")
                                .font(DesignFont.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Image(systemName: "chevron.right")
                            .font(.system(size: 10, weight: .semibold))
                            .foregroundStyle(.tertiary)
                    }
                    .padding(.horizontal, 11)
                    .padding(.vertical, 9)
                    .background(
                        DesignColors.contentCanvas.opacity(colorScheme == .dark ? 0.85 : 0.92),
                        in: RoundedRectangle(cornerRadius: 12, style: .continuous)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .strokeBorder(DesignColors.hairline.opacity(0.9), lineWidth: 1)
                    )
                    .shadow(color: Color.black.opacity(colorScheme == .dark ? 0.28 : 0.08), radius: 5, y: 2)
                    .padding(.horizontal, DesignSpacing.sm + 2)
                    .padding(.bottom, DesignSpacing.sm + 2)
                }
                .frame(width: 224)
                .background(sidebarFill)

                Divider()

                content()
            }
        }
        .background(DesignColors.windowBackground)
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .strokeBorder(DesignColors.hairline, lineWidth: 1)
        )
    }

    private func trafficDot(_ color: Color) -> some View {
        Circle()
            .fill(color)
            .frame(width: 12, height: 12)
            .overlay(Circle().strokeBorder(Color.black.opacity(0.14), lineWidth: 0.5))
    }

    private func toolbarGlyph(_ systemName: String, active: Bool = false) -> some View {
        Image(systemName: systemName)
            .font(.system(size: 13, weight: .medium))
            .foregroundStyle(active ? Color.accentColor : Color.primary)
            .frame(width: 28, height: 26)
            .background(
                active ? Color.accentColor.opacity(0.14) : DesignColors.controlFill.opacity(0.8),
                in: RoundedRectangle(cornerRadius: 6)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 6)
                    .strokeBorder(DesignColors.hairline, lineWidth: 1)
            )
    }

    private func sidebarGroup(title: String, items: [SidebarSection]) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title.uppercased())
                .font(.system(size: 10, weight: .semibold))
                .foregroundStyle(.secondary)
                .padding(.horizontal, DesignSpacing.sm)
                .padding(.bottom, 2)

            ForEach(items) { section in
                let isSelected = section == selectedSection
                HStack(spacing: DesignSpacing.sm) {
                    Image(systemName: section.sfSymbol)
                        .font(.system(size: 13, weight: .medium))
                        .foregroundStyle(isSelected ? Color.accentColor : Color.secondary)
                        .frame(width: 18)

                    Text(section.title)
                        .font(.system(size: 13, weight: isSelected ? .semibold : .regular))
                        .foregroundStyle(.primary)

                    Spacer()

                    sidebarBadge(for: section)
                }
                .padding(.horizontal, DesignSpacing.sm)
                .padding(.vertical, 6)
                .background(
                    isSelected
                        ? Color.accentColor.opacity(colorScheme == .dark ? 0.22 : 0.14)
                        : Color.clear,
                    in: RoundedRectangle(cornerRadius: 6, style: .continuous)
                )
            }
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
                    .background(Color.blue.opacity(0.14), in: Capsule())
            }
        case .history:
            if !appState.historyEntries.isEmpty {
                Text("\(appState.historyEntries.count)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }
        case .accounts, .diagnostics:
            EmptyView()
        }
    }
}

// MARK: - Procedural Photographic Demo Thumbnails

private enum DemoThumbnailArt {
    static func generateAll() -> [String: NSImage] {
        [
            "mountain_sunset": drawMountainSunset(),
            "ocean_waves": drawOceanWaves(),
            "coastal_cliffs": drawCoastalCliffs(),
            "golden_hour": drawGoldenHourMeadow(),
            "forest_trail": drawForestTrail(),
            "alpine_lake": drawAlpineLake(),
            "city_skyline": drawCitySkyline(),
            "night_stars": drawNightStars(),
            "yosemite_valley": drawYosemiteValley(),
        ]
    }

    private static let width = 480
    private static let height = 360

    private static func renderBitmap(_ draw: (CGContext, CGRect) -> Void) -> NSImage {
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        let bitmapInfo = CGImageAlphaInfo.premultipliedLast.rawValue
        guard let ctx = CGContext(
            data: nil,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: width * 4,
            space: colorSpace,
            bitmapInfo: bitmapInfo
        ) else {
            return NSImage(size: NSSize(width: width, height: height))
        }
        let rect = CGRect(x: 0, y: 0, width: width, height: height)
        draw(ctx, rect)
        guard let cg = ctx.makeImage() else {
            return NSImage(size: NSSize(width: width, height: height))
        }
        return NSImage(cgImage: cg, size: NSSize(width: width, height: height))
    }

    private static func fillVerticalGradient(_ ctx: CGContext, rect: CGRect, colors: [(CGFloat, CGFloat, CGFloat, CGFloat)], locations: [CGFloat]) {
        let cs = CGColorSpaceCreateDeviceRGB()
        let cgColors = colors.map { CGColor(red: $0.0, green: $0.1, blue: $0.2, alpha: $0.3) } as CFArray
        guard let grad = CGGradient(colorsSpace: cs, colors: cgColors, locations: locations) else { return }
        ctx.saveGState()
        ctx.clip(to: rect)
        ctx.drawLinearGradient(
            grad,
            start: CGPoint(x: rect.midX, y: rect.maxY),
            end: CGPoint(x: rect.midX, y: rect.minY),
            options: []
        )
        ctx.restoreGState()
    }

    private static func drawSunGlow(_ ctx: CGContext, center: CGPoint, radius: CGFloat, inner: (CGFloat, CGFloat, CGFloat, CGFloat), outer: (CGFloat, CGFloat, CGFloat, CGFloat)) {
        let cs = CGColorSpaceCreateDeviceRGB()
        let colors = [
            CGColor(red: inner.0, green: inner.1, blue: inner.2, alpha: inner.3),
            CGColor(red: outer.0, green: outer.1, blue: outer.2, alpha: outer.3),
        ] as CFArray
        guard let grad = CGGradient(colorsSpace: cs, colors: colors, locations: [0.0, 1.0]) else { return }
        ctx.drawRadialGradient(grad, startCenter: center, startRadius: 0, endCenter: center, endRadius: radius, options: [])
    }

    private static func fillRidge(_ ctx: CGContext, rect: CGRect, points: [(CGFloat, CGFloat)], color: (CGFloat, CGFloat, CGFloat, CGFloat)) {
        ctx.saveGState()
        ctx.setFillColor(red: color.0, green: color.1, blue: color.2, alpha: color.3)
        ctx.beginPath()
        ctx.move(to: CGPoint(x: 0, y: 0))
        for (nx, ny) in points {
            ctx.addLine(to: CGPoint(x: nx * rect.width, y: ny * rect.height))
        }
        ctx.addLine(to: CGPoint(x: rect.width, y: 0))
        ctx.closePath()
        ctx.fillPath()
        ctx.restoreGState()
    }

    private static func drawMountainSunset() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.14, 0.16, 0.36, 1),
                    (0.55, 0.27, 0.42, 1),
                    (0.95, 0.54, 0.30, 1),
                    (0.99, 0.80, 0.48, 1),
                ],
                locations: [0.0, 0.36, 0.72, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.64, y: rect.height * 0.52), radius: 150, inner: (1.0, 0.94, 0.75, 0.95), outer: (1.0, 0.62, 0.28, 0.0))
            fillRidge(ctx, rect: rect, points: [(0, 0.44), (0.18, 0.56), (0.36, 0.48), (0.55, 0.61), (0.74, 0.49), (0.92, 0.58), (1.0, 0.50)], color: (0.42, 0.24, 0.37, 0.92))
            fillRidge(ctx, rect: rect, points: [(0, 0.36), (0.22, 0.47), (0.44, 0.35), (0.66, 0.48), (0.84, 0.38), (1.0, 0.44)], color: (0.24, 0.15, 0.28, 0.96))
            fillRidge(ctx, rect: rect, points: [(0, 0.24), (0.16, 0.31), (0.38, 0.20), (0.62, 0.29), (0.82, 0.22), (1.0, 0.28)], color: (0.11, 0.09, 0.17, 1.0))
        }
    }

    private static func drawOceanWaves() -> NSImage {
        renderBitmap { ctx, rect in
            let skyRect = CGRect(x: 0, y: rect.height * 0.45, width: rect.width, height: rect.height * 0.55)
            fillVerticalGradient(
                ctx,
                rect: skyRect,
                colors: [
                    (0.18, 0.52, 0.84, 1),
                    (0.49, 0.78, 0.94, 1),
                    (0.95, 0.92, 0.86, 1),
                ],
                locations: [0.0, 0.58, 1.0]
            )
            let seaRect = CGRect(x: 0, y: 0, width: rect.width, height: rect.height * 0.46)
            fillVerticalGradient(
                ctx,
                rect: seaRect,
                colors: [
                    (0.05, 0.30, 0.52, 1),
                    (0.07, 0.48, 0.62, 1),
                    (0.18, 0.68, 0.72, 1),
                ],
                locations: [0.0, 0.52, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.32, y: rect.height * 0.62), radius: 110, inner: (1.0, 0.98, 0.90, 0.85), outer: (1.0, 0.95, 0.82, 0.0))

            for i in 0..<7 {
                let y = CGFloat(24 + i * 21)
                ctx.setStrokeColor(red: 0.95, green: 0.98, blue: 1.0, alpha: 0.55 - CGFloat(i) * 0.05)
                ctx.setLineWidth(3.2 - CGFloat(i) * 0.3)
                ctx.beginPath()
                ctx.move(to: CGPoint(x: 0, y: y))
                for step in stride(from: 0.0, through: Double(rect.width), by: 24.0) {
                    let wave = sin(step * 0.03 + Double(i)) * 4.5
                    ctx.addLine(to: CGPoint(x: step, y: y + wave))
                }
                ctx.strokePath()
            }
        }
    }

    private static func drawCoastalCliffs() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.16, 0.35, 0.62, 1),
                    (0.68, 0.50, 0.48, 1),
                    (0.98, 0.69, 0.36, 1),
                ],
                locations: [0.0, 0.55, 1.0]
            )
            let seaRect = CGRect(x: 0, y: 0, width: rect.width, height: rect.height * 0.42)
            fillVerticalGradient(
                ctx,
                rect: seaRect,
                colors: [
                    (0.10, 0.25, 0.42, 1),
                    (0.12, 0.42, 0.54, 1),
                    (0.75, 0.58, 0.42, 0.9),
                ],
                locations: [0.0, 0.55, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.72, y: rect.height * 0.48), radius: 120, inner: (1.0, 0.93, 0.72, 0.95), outer: (1.0, 0.65, 0.30, 0.0))
            fillRidge(ctx, rect: rect, points: [(0, 0.62), (0.14, 0.58), (0.28, 0.46), (0.42, 0.38), (0.48, 0.26), (0.42, 0.0)], color: (0.17, 0.16, 0.19, 1.0))
            fillRidge(ctx, rect: rect, points: [(0.62, 0.34), (0.66, 0.46), (0.70, 0.43), (0.73, 0.34)], color: (0.22, 0.19, 0.24, 0.92))
        }
    }

    private static func drawGoldenHourMeadow() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.28, 0.48, 0.74, 1),
                    (0.88, 0.68, 0.44, 1),
                    (0.99, 0.85, 0.52, 1),
                ],
                locations: [0.0, 0.56, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.46, y: rect.height * 0.46), radius: 170, inner: (1.0, 0.96, 0.78, 0.95), outer: (0.98, 0.74, 0.32, 0.0))
            fillRidge(ctx, rect: rect, points: [(0, 0.42), (0.30, 0.48), (0.64, 0.40), (1.0, 0.47)], color: (0.58, 0.42, 0.18, 0.92))
            fillRidge(ctx, rect: rect, points: [(0, 0.30), (0.25, 0.36), (0.58, 0.28), (0.84, 0.35), (1.0, 0.30)], color: (0.36, 0.27, 0.10, 1.0))
            fillRidge(ctx, rect: rect, points: [(0, 0.16), (0.40, 0.21), (0.76, 0.15), (1.0, 0.19)], color: (0.20, 0.16, 0.06, 1.0))
        }
    }

    private static func drawForestTrail() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.10, 0.24, 0.19, 1),
                    (0.24, 0.46, 0.36, 1),
                    (0.70, 0.82, 0.72, 1),
                ],
                locations: [0.0, 0.48, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.52, y: rect.height * 0.66), radius: 180, inner: (0.96, 0.99, 0.88, 0.78), outer: (0.65, 0.82, 0.70, 0.0))

            let trunks: [(CGFloat, CGFloat, CGFloat)] = [
                (0.08, 34, 0.12), (0.21, 24, 0.16), (0.33, 16, 0.22),
                (0.68, 18, 0.22), (0.79, 26, 0.15), (0.92, 36, 0.10),
            ]
            for (nx, w, lum) in trunks {
                ctx.setFillColor(red: lum, green: lum * 1.15, blue: lum * 0.92, alpha: 0.95)
                ctx.fill(CGRect(x: nx * rect.width - w / 2, y: 0, width: w, height: rect.height))
            }

            ctx.setFillColor(red: 0.44, green: 0.36, blue: 0.26, alpha: 0.88)
            ctx.beginPath()
            ctx.move(to: CGPoint(x: rect.width * 0.28, y: 0))
            ctx.addQuadCurve(to: CGPoint(x: rect.width * 0.50, y: rect.height * 0.44), control: CGPoint(x: rect.width * 0.44, y: rect.height * 0.22))
            ctx.addLine(to: CGPoint(x: rect.width * 0.54, y: rect.height * 0.44))
            ctx.addQuadCurve(to: CGPoint(x: rect.width * 0.72, y: 0), control: CGPoint(x: rect.width * 0.58, y: rect.height * 0.22))
            ctx.closePath()
            ctx.fillPath()
        }
    }

    private static func drawAlpineLake() -> NSImage {
        renderBitmap { ctx, rect in
            let skyRect = CGRect(x: 0, y: rect.height * 0.42, width: rect.width, height: rect.height * 0.58)
            fillVerticalGradient(
                ctx,
                rect: skyRect,
                colors: [
                    (0.11, 0.36, 0.72, 1),
                    (0.42, 0.68, 0.90, 1),
                    (0.84, 0.91, 0.96, 1),
                ],
                locations: [0.0, 0.6, 1.0]
            )
            fillRidge(ctx, rect: rect, points: [(0, 0.46), (0.16, 0.74), (0.34, 0.54), (0.54, 0.80), (0.72, 0.56), (0.88, 0.71), (1.0, 0.48)], color: (0.35, 0.44, 0.55, 1.0))
            fillRidge(ctx, rect: rect, points: [(0.10, 0.62), (0.16, 0.74), (0.24, 0.62)], color: (0.94, 0.97, 1.0, 0.88))
            fillRidge(ctx, rect: rect, points: [(0.45, 0.66), (0.54, 0.80), (0.62, 0.66)], color: (0.95, 0.98, 1.0, 0.90))
            let lakeRect = CGRect(x: 0, y: 0, width: rect.width, height: rect.height * 0.44)
            fillVerticalGradient(
                ctx,
                rect: lakeRect,
                colors: [
                    (0.04, 0.36, 0.46, 1),
                    (0.08, 0.56, 0.62, 1),
                    (0.24, 0.72, 0.74, 1),
                ],
                locations: [0.0, 0.55, 1.0]
            )
            ctx.setFillColor(red: 0.92, green: 0.97, blue: 1.0, alpha: 0.24)
            for row in 0..<6 {
                let y = CGFloat(30 + row * 18)
                let w = CGFloat(140 - row * 14)
                ctx.fill(CGRect(x: rect.width * 0.54 - w / 2, y: y, width: w, height: 3))
            }
        }
    }

    private static func drawCitySkyline() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.06, 0.09, 0.22, 1),
                    (0.18, 0.22, 0.42, 1),
                    (0.62, 0.34, 0.42, 1),
                    (0.90, 0.56, 0.38, 1),
                ],
                locations: [0.0, 0.42, 0.78, 1.0]
            )
            let waterRect = CGRect(x: 0, y: 0, width: rect.width, height: rect.height * 0.26)
            fillVerticalGradient(
                ctx,
                rect: waterRect,
                colors: [
                    (0.08, 0.11, 0.24, 1),
                    (0.20, 0.20, 0.36, 1),
                ],
                locations: [0.0, 1.0]
            )
            let towers: [(CGFloat, CGFloat, CGFloat)] = [
                (20, 44, 150), (70, 56, 210), (132, 42, 170), (180, 64, 248),
                (250, 48, 195), (304, 58, 228), (368, 46, 168), (420, 44, 140),
            ]
            let baseY = rect.height * 0.26
            for (x, w, h) in towers {
                ctx.setFillColor(red: 0.09, green: 0.10, blue: 0.18, alpha: 1.0)
                ctx.fill(CGRect(x: x, y: baseY, width: w, height: h))
                ctx.setFillColor(red: 1.0, green: 0.86, blue: 0.52, alpha: 0.78)
                var wy = baseY + 14
                while wy < baseY + h - 14 {
                    var wx = x + 7
                    while wx < x + w - 10 {
                        if Int(wx + wy) % 3 != 0 {
                            ctx.fill(CGRect(x: wx, y: wy, width: 5, height: 6))
                        }
                        wx += 11
                    }
                    wy += 14
                }
            }
        }
    }

    private static func drawNightStars() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.02, 0.04, 0.10, 1),
                    (0.06, 0.10, 0.24, 1),
                    (0.11, 0.22, 0.34, 1),
                ],
                locations: [0.0, 0.58, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.45, y: rect.height * 0.68), radius: 190, inner: (0.45, 0.62, 0.92, 0.28), outer: (0.06, 0.10, 0.24, 0.0))
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.62, y: rect.height * 0.52), radius: 140, inner: (0.80, 0.68, 0.92, 0.22), outer: (0.06, 0.10, 0.24, 0.0))

            var seed: UInt64 = 42_019
            for _ in 0..<110 {
                seed = seed &* 6364136223846793005 &+ 1442695040888963407
                let rx = CGFloat((seed >> 16) % 10_000) / 10_000.0
                seed = seed &* 6364136223846793005 &+ 1442695040888963407
                let ry = 0.28 + CGFloat((seed >> 16) % 7_200) / 10_000.0
                let r = (seed % 7 == 0) ? CGFloat(2.0) : CGFloat(1.1)
                let alpha = (seed % 5 == 0) ? CGFloat(0.95) : CGFloat(0.55)
                ctx.setFillColor(red: 0.95, green: 0.97, blue: 1.0, alpha: alpha)
                ctx.fillEllipse(in: CGRect(x: rx * rect.width, y: ry * rect.height, width: r * 2, height: r * 2))
            }

            fillRidge(ctx, rect: rect, points: [(0, 0.28), (0.20, 0.34), (0.36, 0.24), (0.58, 0.30), (0.78, 0.22), (1.0, 0.29)], color: (0.04, 0.05, 0.09, 1.0))
        }
    }

    private static func drawYosemiteValley() -> NSImage {
        renderBitmap { ctx, rect in
            fillVerticalGradient(
                ctx,
                rect: rect,
                colors: [
                    (0.24, 0.44, 0.72, 1),
                    (0.62, 0.70, 0.78, 1),
                    (0.95, 0.78, 0.56, 1),
                ],
                locations: [0.0, 0.55, 1.0]
            )
            drawSunGlow(ctx, center: CGPoint(x: rect.width * 0.52, y: rect.height * 0.58), radius: 170, inner: (1.0, 0.92, 0.72, 0.90), outer: (0.98, 0.72, 0.42, 0.0))
            // Distant Half Dome silhouette
            fillRidge(ctx, rect: rect, points: [(0.40, 0.32), (0.48, 0.62), (0.55, 0.64), (0.61, 0.54), (0.66, 0.34)], color: (0.54, 0.52, 0.58, 0.90))
            // Left granite cliff (El Capitan)
            fillRidge(ctx, rect: rect, points: [(0, 0.86), (0.18, 0.82), (0.31, 0.72), (0.36, 0.42), (0.44, 0.24)], color: (0.48, 0.41, 0.36, 0.98))
            fillRidge(ctx, rect: rect, points: [(0, 0.78), (0.14, 0.76), (0.25, 0.58), (0.32, 0.30)], color: (0.30, 0.26, 0.25, 0.95))
            // Right granite wall (Cathedral Rocks)
            fillRidge(ctx, rect: rect, points: [(0.56, 0.22), (0.68, 0.48), (0.79, 0.70), (0.90, 0.76), (1.0, 0.80)], color: (0.34, 0.31, 0.32, 0.98))
            // Pine valley floor
            fillRidge(ctx, rect: rect, points: [(0, 0.30), (0.20, 0.28), (0.42, 0.22), (0.60, 0.24), (0.82, 0.30), (1.0, 0.34)], color: (0.12, 0.20, 0.14, 1.0))
            fillRidge(ctx, rect: rect, points: [(0, 0.18), (0.30, 0.15), (0.55, 0.12), (0.80, 0.17), (1.0, 0.20)], color: (0.07, 0.12, 0.08, 1.0))
        }
    }
}

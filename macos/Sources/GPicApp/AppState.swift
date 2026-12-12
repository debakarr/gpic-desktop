import AppKit
import Foundation
import GPicCore
import Observation
import SwiftUI

// MARK: - Navigation & Filter Enums

enum SidebarGroup: String, CaseIterable {
    case workspace = "Upload"
    case system = "System"
}

enum SidebarSection: String, CaseIterable, Identifiable, Hashable {
    case queue
    case transfers
    case history
    case accounts
    case diagnostics

    var id: String { rawValue }

    var title: String {
        switch self {
        case .queue: return "Queue"
        case .transfers: return "Transfers"
        case .history: return "History"
        case .accounts: return "Accounts"
        case .diagnostics: return "Diagnostics"
        }
    }

    var sfSymbol: String {
        switch self {
        case .queue: return "photo.on.rectangle.angled"
        case .transfers: return "arrow.up.circle"
        case .history: return "clock.arrow.circlepath"
        case .accounts: return "person.crop.circle"
        case .diagnostics: return "stethoscope"
        }
    }

    var group: SidebarGroup {
        switch self {
        case .queue, .transfers, .history: return .workspace
        case .accounts, .diagnostics: return .system
        }
    }
}

enum QueueViewMode: String, CaseIterable, Identifiable {
    case grid
    case list

    var id: String { rawValue }

    var title: String {
        switch self {
        case .grid: return "Grid"
        case .list: return "List"
        }
    }

    var sfSymbol: String {
        switch self {
        case .grid: return "square.grid.2x2"
        case .list: return "list.bullet"
        }
    }
}

enum QueueMediaFilter: String, CaseIterable, Identifiable {
    case all
    case photos
    case raw
    case videos

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return "All"
        case .photos: return "Photos"
        case .raw: return "RAW"
        case .videos: return "Videos"
        }
    }

    func matches(path: String) -> Bool {
        switch self {
        case .all: return true
        case .photos: return MediaKind.classify(path: path) == .photo
        case .raw: return MediaKind.classify(path: path) == .raw
        case .videos: return MediaKind.classify(path: path) == .video
        }
    }
}

enum TransferFilter: String, CaseIterable, Identifiable {
    case all
    case active
    case uploaded
    case skipped
    case failed

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return "All"
        case .active: return "Active"
        case .uploaded: return "Uploaded"
        case .skipped: return "Skipped"
        case .failed: return "Failed"
        }
    }
}

// MARK: - Transfer Row Model

enum TransferFileStatus: String, Sendable, Equatable {
    case pending
    case staging
    case hashing
    case checking
    case resuming
    case uploading
    case committing
    case uploaded
    case skipped
    case failed
    case cancelled

    static func fromProgressStatus(_ raw: String) -> TransferFileStatus {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "staging": return .staging
        case "hashing": return .hashing
        case "checking": return .checking
        case "resuming": return .resuming
        case "uploading": return .uploading
        case "committing": return .committing
        case "completed", "uploaded": return .uploaded
        case "skipped": return .skipped
        case "error", "failed": return .failed
        case "cancelled", "canceled": return .cancelled
        default: return .pending
        }
    }

    static func fromResultStatus(_ raw: String) -> TransferFileStatus {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "uploaded", "completed": return .uploaded
        case "skipped": return .skipped
        case "cancelled", "canceled": return .cancelled
        default: return .failed
        }
    }

    var label: String {
        switch self {
        case .pending: return "Pending"
        case .staging: return "Staging"
        case .hashing: return "Hashing"
        case .checking: return "Checking"
        case .resuming: return "Resuming"
        case .uploading: return "Uploading"
        case .committing: return "Committing"
        case .uploaded: return "Uploaded"
        case .skipped: return "Skipped"
        case .failed: return "Failed"
        case .cancelled: return "Cancelled"
        }
    }

    var tone: StatusTone {
        switch self {
        case .uploaded: return .success
        case .staging, .hashing, .checking, .resuming, .uploading, .committing: return .info
        case .skipped: return .warning
        case .failed: return .error
        case .pending, .cancelled: return .neutral
        }
    }

    var sfSymbol: String {
        switch self {
        case .pending: return "clock"
        case .staging: return "externaldrive.badge.timemachine"
        case .hashing: return "number"
        case .checking: return "magnifyingglass"
        case .resuming: return "arrow.clockwise.circle.fill"
        case .uploading: return "arrow.up.circle.fill"
        case .committing: return "checkmark.icloud"
        case .uploaded: return "checkmark.circle.fill"
        case .skipped: return "arrow.triangle.2.circlepath"
        case .failed: return "xmark.octagon.fill"
        case .cancelled: return "slash.circle"
        }
    }

    var isActive: Bool {
        switch self {
        case .pending, .staging, .hashing, .checking, .resuming, .uploading, .committing:
            return true
        case .uploaded, .skipped, .failed, .cancelled:
            return false
        }
    }

    var isInFlight: Bool {
        switch self {
        case .staging, .hashing, .checking, .resuming, .uploading, .committing:
            return true
        default:
            return false
        }
    }
}

struct TransferItem: Identifiable, Equatable {
    var id: String { path }

    let path: String
    var fileName: String
    var status: TransferFileStatus
    var bytesUploaded: Int64
    var totalBytes: Int64
    var attempt: Int
    var message: String
    var mediaKey: String?
    var deleted: Bool
    var reason: String?
    var errorCode: String?
    var errorMessage: String?
    var recoveryHint: String?

    var progressFraction: Double {
        switch status {
        case .uploaded, .skipped:
            return 1.0
        case .staging, .uploading, .resuming, .committing:
            guard totalBytes > 0 else { return 0 }
            return min(1.0, max(0.0, Double(bytesUploaded) / Double(totalBytes)))
        default:
            return 0
        }
    }

    var url: URL {
        URL(fileURLWithPath: path)
    }

    var parentFolderName: String {
        url.deletingLastPathComponent().lastPathComponent
    }
}

struct ToastMessage: Identifiable, Equatable {
    let id = UUID()
    let text: String
    let tone: StatusTone
    let icon: String
}

struct AlbumGrouping: Identifiable, Equatable {
    var id: String { name }
    let name: String
    let count: Int
    let bytes: Int64
}

// MARK: - Main Application State

@MainActor
@Observable
final class AppState {
    private static let customCLIPathKey = "GPicCustomCLIPath"

    // MARK: Navigation & Layout

    var selectedSection: SidebarSection = .queue
    var showInspector: Bool = true
    var queueViewMode: QueueViewMode = .grid
    var queueMediaFilter: QueueMediaFilter = .all
    var searchText: String = ""
    var selectedQueueFilePath: String?
    var selectedTransferID: String?
    var selectedHistoryEntryID: String?

    // MARK: Queue & Plan

    var queuedRoots: [String] = []
    var dryRunPlan: UploadPlanData?
    var isScanningPlan: Bool = false
    var planError: String?
    var scanIssues: [ScanIssueItem] = []

    // MARK: Plan Options

    var selectedAccount: String = ""
    var quality: UploadQuality = .original
    var albumMode: AlbumMode = .none
    var customAlbumName: String = ""
    var recursive: Bool = true
    var threads: Int = 0
    var force: Bool = false
    var deletePolicy: DeletePolicyMode = .keep
    var sortSize: Bool = false
    var stageLocally: Bool = false
    var proxy: String = ""

    /// True when any queued root or planned file resides on a mounted external / removable volume.
    var hasExternalVolumeQueued: Bool {
        let candidates = queuedRoots + (dryRunPlan?.files.map(\.path) ?? [])
        return candidates.contains { path in
            guard path.hasPrefix("/Volumes/") else { return false }
            let parts = path.split(separator: "/", omittingEmptySubsequences: true)
            guard parts.count >= 2 else { return false }
            let volRoot = "/Volumes/\(parts[1])"
            let resolved = URL(fileURLWithPath: volRoot).resolvingSymlinksInPath().path
            return resolved != "/"
        }
    }

    // MARK: Live Transfers

    var isUploading: Bool = false
    var isCancelling: Bool = false
    var runPhaseLabel: String = "Ready"
    var runAccount: String?
    var runStartDate: Date?
    var elapsedSeconds: TimeInterval = 0
    var totalRunFiles: Int = 0
    var totalRunBytes: Int64 = 0
    var currentSpeedBytesPerSecond: Double = 0
    var estimatedEtaSeconds: TimeInterval?
    var transferItems: [TransferItem] = []
    var transferFilter: TransferFilter = .all
    var lastRunEnd: RunEndEvent?
    var runErrorBanner: String?
    var showCancelConfirmation: Bool = false
    var showDeleteConfirmation: Bool = false

    // MARK: Accounts, History, Doctor, Config

    var accounts: [CredentialSummary] = []
    var activeAccountEmail: String?
    var isLoadingAccounts: Bool = false
    var showAddAccountSheet: Bool = false

    var historyEntries: [HistoryEntry] = []
    var historyPath: String = ""
    var isLoadingHistory: Bool = false

    var doctorResponse: DoctorResponse?
    var isLoadingDoctor: Bool = false

    var configShow: ConfigShowResponse?
    var statusResponse: StatusResponse?
    var cliVersion: String = "0.6.1"
    var resolvedCLIPath: String = ""
    var customCLIPath: String = ""

    var toast: ToastMessage?

    /// Pre-populated photographic thumbnails used exclusively by `ScreenshotExporter`
    /// so SwiftUI `ImageRenderer` can render crisp snapshots synchronously.
    var demoThumbnails: [String: NSImage] = [:]

    // MARK: Services & Private Tasks

    let cli: GpicCLI
    let thumbnailLoader: ThumbnailLoader

    @ObservationIgnored private var speedEstimator = SpeedEstimator()
    @ObservationIgnored private var cancelUploadAction: (@Sendable () -> Void)?
    @ObservationIgnored private var uploadTask: Task<Void, Never>?
    @ObservationIgnored private var tickerTask: Task<Void, Never>?
    @ObservationIgnored private var planTask: Task<Void, Never>?
    @ObservationIgnored private var toastTask: Task<Void, Never>?
    @ObservationIgnored private var hasLoadedInitialConfig = false
    @ObservationIgnored private var isPreviewMode = false

    init(
        cli: GpicCLI? = nil,
        thumbnailLoader: ThumbnailLoader = ThumbnailLoader(),
        isPreviewMode: Bool = false
    ) {
        let savedPath = UserDefaults.standard.string(forKey: Self.customCLIPathKey) ?? ""
        self.customCLIPath = savedPath
        self.cli = cli ?? GpicCLI(customExecutablePath: savedPath.isEmpty ? nil : savedPath)
        self.thumbnailLoader = thumbnailLoader
        self.isPreviewMode = isPreviewMode
    }

    // MARK: - Computed Properties

    var plannedFiles: [PlannedFileItem] {
        dryRunPlan?.files ?? []
    }

    func queueMediaCount(for filter: QueueMediaFilter) -> Int {
        switch filter {
        case .all:
            return plannedFiles.count
        case .photos, .raw, .videos:
            return plannedFiles.filter { filter.matches(path: $0.path) }.count
        }
    }

    var filteredQueueFiles: [PlannedFileItem] {
        let query = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return plannedFiles.filter { item in
            guard queueMediaFilter.matches(path: item.path) else { return false }
            guard !query.isEmpty else { return true }
            return item.fileName.lowercased().contains(query)
                || item.path.lowercased().contains(query)
                || item.albumName.lowercased().contains(query)
        }
    }

    var queuedFileCount: Int {
        dryRunPlan?.totalFiles ?? plannedFiles.count
    }

    var queuedTotalBytes: Int64 {
        dryRunPlan?.totalBytes ?? plannedFiles.reduce(0) { $0 + $1.sizeBytes }
    }

    var albumGroupings: [AlbumGrouping] {
        var counts: [String: (Int, Int64)] = [:]
        for file in plannedFiles {
            let name = file.albumName.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !name.isEmpty else { continue }
            let existing = counts[name] ?? (0, 0)
            counts[name] = (existing.0 + 1, existing.1 + file.sizeBytes)
        }
        return counts
            .map { AlbumGrouping(name: $0.key, count: $0.value.0, bytes: $0.value.1) }
            .sorted { lhs, rhs in
                if lhs.count != rhs.count { return lhs.count > rhs.count }
                return lhs.name.localizedCaseInsensitiveCompare(rhs.name) == .orderedAscending
            }
    }

    var activeCredential: CredentialSummary? {
        let target = selectedAccount.trimmingCharacters(in: .whitespacesAndNewlines)
        if !target.isEmpty,
           let match = accounts.first(where: { $0.email.caseInsensitiveCompare(target) == .orderedSame }) {
            return match
        }
        if let active = activeAccountEmail,
           let match = accounts.first(where: { $0.email.caseInsensitiveCompare(active) == .orderedSame }) {
            return match
        }
        return accounts.first(where: { $0.active }) ?? accounts.first
    }

    var hasValidSelectedAccount: Bool {
        activeCredential?.isPhotosNativeValid ?? false
    }

    var hasAnyAccountWarning: Bool {
        guard !accounts.isEmpty else { return true }
        return !hasValidSelectedAccount
    }

    var canStartUpload: Bool {
        !isUploading
            && !queuedRoots.isEmpty
            && queuedFileCount > 0
            && hasValidSelectedAccount
            && !isScanningPlan
    }

    var redactedProxyDisplay: String {
        let trimmed = proxy.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "None" }
        return SecretRedactor.redact(trimmed)
    }

    // MARK: Transfer Metrics

    var completedAndActiveBytes: Int64 {
        transferItems.reduce(into: Int64(0)) { partial, item in
            switch item.status {
            case .uploaded, .skipped:
                partial += item.totalBytes
            case .uploading, .resuming, .committing:
                partial += min(item.bytesUploaded, item.totalBytes)
            default:
                break
            }
        }
    }

    var remainingTransferBytes: Int64 {
        transferItems.reduce(into: Int64(0)) { partial, item in
            guard item.status.isActive else { return }
            switch item.status {
            case .uploading, .resuming, .committing:
                partial += max(0, item.totalBytes - min(item.bytesUploaded, item.totalBytes))
            default:
                partial += max(0, item.totalBytes)
            }
        }
    }

    var overallProgressFraction: Double {
        let totalBytes = max(totalRunBytes, transferItems.reduce(Int64(0)) { $0 + $1.totalBytes })
        if totalBytes > 0 {
            return min(1.0, max(0.0, Double(completedAndActiveBytes) / Double(totalBytes)))
        }
        let totalCount = max(totalRunFiles, transferItems.count)
        guard totalCount > 0 else { return 0 }
        let done = transferItems.filter { !$0.status.isActive }.count
        return min(1.0, max(0.0, Double(done) / Double(totalCount)))
    }

    var overallProgressPercentInt: Int {
        Int((overallProgressFraction * 100.0).rounded())
    }

    var completedFilesCount: Int {
        transferItems.filter { !$0.status.isActive }.count
    }

    var failedTransferCount: Int {
        transferItems.filter { $0.status == .failed }.count
    }

    var retryableTransferCount: Int {
        transferItems.filter { $0.status == .failed || $0.status == .cancelled }.count
    }

    func transferCount(for filter: TransferFilter) -> Int {
        switch filter {
        case .all:
            return transferItems.count
        case .active:
            return transferItems.filter { $0.status.isActive }.count
        case .uploaded:
            return transferItems.filter { $0.status == .uploaded }.count
        case .skipped:
            return transferItems.filter { $0.status == .skipped }.count
        case .failed:
            return transferItems.filter { $0.status == .failed || $0.status == .cancelled }.count
        }
    }

    var filteredTransferItems: [TransferItem] {
        let query = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return transferItems.filter { item in
            let matchesFilter: Bool
            switch transferFilter {
            case .all: matchesFilter = true
            case .active: matchesFilter = item.status.isActive
            case .uploaded: matchesFilter = item.status == .uploaded
            case .skipped: matchesFilter = item.status == .skipped
            case .failed: matchesFilter = item.status == .failed || item.status == .cancelled
            }
            guard matchesFilter else { return false }
            guard !query.isEmpty else { return true }
            return item.fileName.lowercased().contains(query)
                || item.path.lowercased().contains(query)
                || (item.errorCode?.lowercased().contains(query) ?? false)
                || (item.errorMessage?.lowercased().contains(query) ?? false)
        }
    }

    var selectedTransferItem: TransferItem? {
        if let selectedTransferID,
           let match = transferItems.first(where: { $0.id == selectedTransferID }) {
            return match
        }
        return filteredTransferItems.first
    }

    var filteredHistoryEntries: [HistoryEntry] {
        let query = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !query.isEmpty else { return historyEntries }
        return historyEntries.filter { entry in
            entry.accountEmail.lowercased().contains(query)
                || entry.status.lowercased().contains(query)
                || entry.roots.contains { $0.lowercased().contains(query) }
        }
    }

    var selectedHistoryEntry: HistoryEntry? {
        if let selectedHistoryEntryID,
           let match = filteredHistoryEntries.first(where: { $0.id == selectedHistoryEntryID }) {
            return match
        }
        return filteredHistoryEntries.first
    }

    var doctorStatusTone: StatusTone? {
        guard let summary = doctorResponse?.summary else { return nil }
        if summary.error > 0 { return .error }
        if summary.warn > 0 { return .warning }
        return .success
    }

    // MARK: - Toast Helper

    func showToast(_ text: String, tone: StatusTone = .info, icon: String = "info.circle.fill") {
        toastTask?.cancel()
        toast = ToastMessage(text: SecretRedactor.redact(text), tone: tone, icon: icon)
        toastTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(3.5))
            guard !Task.isCancelled else { return }
            self?.toast = nil
        }
    }

    // MARK: - Initial & Full Refresh

    func refreshAll() async {
        guard !isPreviewMode else { return }
        let resolution = await cli.resolvedExecutable()
        resolvedCLIPath = resolution.displayPath

        await withTaskGroup(of: Void.self) { group in
            group.addTask { await self.refreshVersion() }
            group.addTask { await self.refreshAccounts() }
            group.addTask { await self.refreshConfig() }
            group.addTask { await self.refreshStatus() }
            group.addTask { await self.refreshHistory() }
            group.addTask { await self.refreshDoctor(online: false) }
        }

        if !queuedRoots.isEmpty {
            refreshPlan()
        }
    }

    func refreshCurrentSection() {
        switch selectedSection {
        case .queue:
            refreshPlan()
        case .transfers:
            if !isUploading, retryableTransferCount > 0 {
                retryFailed()
            } else {
                Task { await refreshStatus() }
            }
        case .history:
            Task { await refreshHistory() }
        case .accounts:
            Task { await refreshAccounts() }
        case .diagnostics:
            Task { await refreshDoctor(online: false) }
        }
    }

    private func refreshVersion() async {
        do {
            let response = try await cli.version()
            if !response.version.isEmpty {
                cliVersion = response.version
            }
        } catch {
            // Non-fatal; keep fallback version label.
        }
    }

    func refreshStatus() async {
        do {
            statusResponse = try await cli.status()
        } catch {
            // Non-fatal.
        }
    }

    func refreshAccounts() async {
        isLoadingAccounts = true
        defer { isLoadingAccounts = false }
        do {
            let response = try await cli.listCredentials()
            accounts = response.credentials
            activeAccountEmail = response.activeAccount
            if selectedAccount.isEmpty {
                if let active = response.activeAccount, !active.isEmpty {
                    selectedAccount = active
                } else if let valid = response.credentials.first(where: { $0.isPhotosNativeValid }) {
                    selectedAccount = valid.email
                } else if let first = response.credentials.first {
                    selectedAccount = first.email
                }
            }
        } catch {
            showToast("Failed to load accounts: \(error.localizedDescription)", tone: .error, icon: "exclamationmark.triangle.fill")
        }
    }

    func refreshConfig() async {
        do {
            let response = try await cli.configShow()
            configShow = response
            if !hasLoadedInitialConfig {
                hasLoadedInitialConfig = true
                let values = response.values
                if selectedAccount.isEmpty, !values.account.isEmpty {
                    selectedAccount = values.account
                }
                threads = max(0, min(32, values.threads))
                recursive = values.recursive
                quality = values.uploadQuality
                proxy = values.proxy
                deletePolicy = values.deletePolicy
            }
        } catch {
            // Non-fatal on initial load.
        }
    }

    func refreshHistory() async {
        isLoadingHistory = true
        defer { isLoadingHistory = false }
        do {
            let response = try await cli.history(limit: 40)
            historyEntries = response.entries
            historyPath = response.historyPath
            if selectedHistoryEntryID == nil {
                selectedHistoryEntryID = response.entries.first?.id
            }
        } catch {
            showToast("Failed to load history: \(error.localizedDescription)", tone: .error, icon: "exclamationmark.triangle.fill")
        }
    }

    func refreshDoctor(online: Bool) async {
        isLoadingDoctor = true
        defer { isLoadingDoctor = false }
        do {
            let accountArg = selectedAccount.isEmpty ? nil : selectedAccount
            doctorResponse = try await cli.doctor(online: online, account: accountArg)
            if online {
                let ok = doctorResponse?.ok ?? false
                showToast(
                    ok ? "Online auth check passed" : "Diagnostics reported issues",
                    tone: ok ? .success : .warning,
                    icon: ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill"
                )
            }
        } catch {
            showToast("Diagnostics failed: \(error.localizedDescription)", tone: .error, icon: "xmark.octagon.fill")
        }
    }

    // MARK: - Queue Management

    func addURLs(_ urls: [URL]) {
        guard !urls.isEmpty else { return }
        var existing = Set(queuedRoots)
        var addedCount = 0
        for url in urls {
            let normalized = url.standardizedFileURL.path
            guard !normalized.isEmpty else { continue }
            if existing.insert(normalized).inserted {
                queuedRoots.append(normalized)
                addedCount += 1
            }
        }
        guard addedCount > 0 else { return }
        if !isUploading {
            selectedSection = .queue
        }
        refreshPlan()
    }

    func removeRoot(_ path: String) {
        queuedRoots.removeAll { $0 == path }
        if queuedRoots.isEmpty {
            clearQueue()
        } else {
            refreshPlan()
        }
    }

    func removeSelectedQueueItem() {
        guard selectedSection == .queue, let selected = selectedQueueFilePath else { return }
        if queuedRoots.contains(selected) {
            removeRoot(selected)
        } else if let matchingRoot = queuedRoots.first(where: { selected.hasPrefix($0 + "/") || selected == $0 }) {
            if queuedRoots.count == 1 && plannedFiles.count == 1 {
                removeRoot(matchingRoot)
            } else {
                showToast("Remove the parent folder chip to exclude files inside \(URL(fileURLWithPath: matchingRoot).lastPathComponent)", tone: .neutral, icon: "folder")
            }
        }
    }

    func clearQueue() {
        planTask?.cancel()
        queuedRoots.removeAll()
        dryRunPlan = nil
        scanIssues = []
        planError = nil
        selectedQueueFilePath = nil
        queueMediaFilter = .all
        isScanningPlan = false
    }

    func buildUploadOptions(paths overridePaths: [String]? = nil) -> UploadRequestOptions {
        UploadRequestOptions(
            paths: overridePaths ?? queuedRoots,
            account: selectedAccount.isEmpty ? nil : selectedAccount,
            recursive: recursive,
            threads: threads,
            quality: quality,
            albumMode: albumMode,
            customAlbumName: customAlbumName,
            force: force,
            deletePolicy: deletePolicy,
            sortSize: sortSize,
            stage: stageLocally,
            proxy: proxy.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : proxy
        )
    }

    func refreshPlan() {
        guard !isPreviewMode else { return }
        planTask?.cancel()

        guard !queuedRoots.isEmpty else {
            dryRunPlan = nil
            scanIssues = []
            planError = nil
            isScanningPlan = false
            return
        }

        let options = buildUploadOptions()
        isScanningPlan = true
        planError = nil

        planTask = Task { [weak self] in
            // Light debounce when toggling options quickly.
            try? await Task.sleep(for: .milliseconds(120))
            guard !Task.isCancelled, let self else { return }

            do {
                let envelope = try await self.cli.dryRunPlan(options: options)
                guard !Task.isCancelled else { return }
                self.isScanningPlan = false
                if let plan = envelope.plan {
                    self.dryRunPlan = plan
                    self.scanIssues = plan.issues
                    self.planError = envelope.ok ? nil : envelope.error?.message
                    if let selected = self.selectedQueueFilePath,
                       !plan.files.contains(where: { $0.path == selected }) {
                        self.selectedQueueFilePath = plan.files.first?.path
                    } else if self.selectedQueueFilePath == nil {
                        self.selectedQueueFilePath = plan.files.first?.path
                    }
                } else {
                    self.dryRunPlan = nil
                    self.scanIssues = []
                    self.planError = envelope.error?.message ?? "No upload plan returned."
                }
            } catch {
                guard !Task.isCancelled else { return }
                self.isScanningPlan = false
                self.planError = SecretRedactor.redact(error.localizedDescription)
            }
        }
    }

    // MARK: - Native File & Folder Pickers

    func presentAddFilesPanel() {
        let panel = NSOpenPanel()
        panel.title = "Add Photos & Videos"
        panel.message = "Select photos, videos, or folders to add to the upload queue."
        panel.allowsMultipleSelection = true
        panel.canChooseFiles = true
        panel.canChooseDirectories = true
        panel.resolvesAliases = true
        if panel.runModal() == .OK {
            addURLs(panel.urls)
        }
    }

    func presentAddFolderPanel() {
        let panel = NSOpenPanel()
        panel.title = "Add Folder"
        panel.message = "Choose one or more folders containing photos or videos."
        panel.allowsMultipleSelection = true
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.resolvesAliases = true
        if panel.runModal() == .OK {
            addURLs(panel.urls)
        }
    }

    // MARK: - Upload Execution & Cancellation

    func startUploadRequested() {
        guard !isUploading else { return }
        guard !queuedRoots.isEmpty, queuedFileCount > 0 else {
            showToast("Add photos or folders to the Queue first.", tone: .warning, icon: "photo.stack")
            return
        }
        guard hasValidSelectedAccount else {
            selectedSection = .accounts
            showToast("Select or add a valid 'photos.native' account before uploading.", tone: .error, icon: "exclamationmark.shield.fill")
            return
        }
        if deletePolicy == .deleteVerified {
            showDeleteConfirmation = true
        } else {
            confirmAndStartUpload()
        }
    }

    func confirmAndStartUpload() {
        showDeleteConfirmation = false
        guard !isUploading else { return }

        let options = buildUploadOptions()
        let initialItems: [TransferItem] = plannedFiles.map { planned in
            TransferItem(
                path: planned.path,
                fileName: planned.fileName,
                status: .pending,
                bytesUploaded: 0,
                totalBytes: planned.sizeBytes,
                attempt: 1,
                message: "",
                mediaKey: nil,
                deleted: false,
                reason: nil,
                errorCode: nil,
                errorMessage: nil,
                recoveryHint: nil
            )
        }

        transferItems = initialItems
        selectedTransferID = initialItems.first?.id
        transferFilter = .all
        totalRunFiles = max(dryRunPlan?.totalFiles ?? 0, initialItems.count)
        totalRunBytes = max(dryRunPlan?.totalBytes ?? 0, initialItems.reduce(Int64(0)) { $0 + $1.totalBytes })
        runAccount = activeCredential?.email ?? selectedAccount
        runStartDate = Date()
        elapsedSeconds = 0
        currentSpeedBytesPerSecond = 0
        estimatedEtaSeconds = nil
        lastRunEnd = nil
        runErrorBanner = nil
        isCancelling = false
        isUploading = true
        runPhaseLabel = "Starting…"
        selectedSection = .transfers

        let nowTs = Date().timeIntervalSinceReferenceDate
        speedEstimator.reset(startTime: nowTs)

        startTelemetryTicker()

        uploadTask?.cancel()
        uploadTask = Task { [weak self] in
            guard let self else { return }
            let handle = await self.cli.startUpload(options: options)
            self.cancelUploadAction = handle.cancel

            do {
                for try await event in handle.stream {
                    self.handleNDJSONEvent(event)
                }
                self.finishUploadRun(error: nil)
            } catch {
                self.finishUploadRun(error: error)
            }
        }
    }

    func requestCancelUpload() {
        guard isUploading, !isCancelling else { return }
        showCancelConfirmation = true
    }

    func confirmCancelUpload() {
        showCancelConfirmation = false
        guard isUploading, !isCancelling else { return }
        isCancelling = true
        runPhaseLabel = "Cancelling (flushing resume cache)…"
        cancelUploadAction?()
    }

    func retryFailed() {
        let failedPaths = transferItems
            .filter { $0.status == .failed || $0.status == .cancelled }
            .map(\.path)
        guard !failedPaths.isEmpty else {
            showToast("No failed or cancelled files to retry.", tone: .neutral, icon: "checkmark.circle")
            return
        }
        queuedRoots = failedPaths
        selectedSection = .queue
        refreshPlan()
        showToast("Queued \(failedPaths.count) failed item(s) for retry.", tone: .info, icon: "arrow.clockwise")
    }

    func queueFailedFromHistory(_ entry: HistoryEntry) {
        guard !entry.failedPaths.isEmpty else { return }
        queuedRoots = entry.failedPaths
        selectedSection = .queue
        refreshPlan()
        showToast("Loaded \(entry.failedPaths.count) failed file(s) into Queue.", tone: .info, icon: "arrow.clockwise")
    }

    private func startTelemetryTicker() {
        tickerTask?.cancel()
        tickerTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(500))
                guard !Task.isCancelled, let self, self.isUploading else { break }
                self.updateLiveTelemetry()
            }
        }
    }

    private func updateLiveTelemetry() {
        let now = Date()
        if let start = runStartDate {
            elapsedSeconds = max(0, now.timeIntervalSince(start))
        }
        let metrics = speedEstimator.metrics(
            remainingBytes: remainingTransferBytes,
            at: now.timeIntervalSinceReferenceDate
        )
        currentSpeedBytesPerSecond = metrics.bytesPerSecond
        estimatedEtaSeconds = metrics.etaSeconds
    }

    private func handleNDJSONEvent(_ event: NDJSONEvent) {
        let nowTs = Date().timeIntervalSinceReferenceDate

        switch event {
        case .runStart(let start):
            totalRunFiles = max(start.totalFiles, transferItems.count)
            totalRunBytes = max(start.totalBytes, totalRunBytes)
            if let acct = start.account, !acct.isEmpty {
                runAccount = acct
            }
            speedEstimator.markStart(at: nowTs)
            runPhaseLabel = "Uploading (\(start.threads) thread\(start.threads == 1 ? "" : "s"))"

        case .scanIssue(let issue):
            let converted = ScanIssueItem(
                root: "",
                path: issue.path,
                kind: issue.kind,
                code: issue.code,
                message: SecretRedactor.redact(issue.message)
            )
            if !scanIssues.contains(converted) {
                scanIssues.append(converted)
            }

        case .fileProgress(let progress):
            speedEstimator.record(event: progress, at: nowTs)
            let newStatus = TransferFileStatus.fromProgressStatus(progress.status)
            if !isCancelling {
                runPhaseLabel = newStatus.label
            }
            if let idx = transferItems.firstIndex(where: { $0.path == progress.path }) {
                transferItems[idx].status = newStatus
                transferItems[idx].bytesUploaded = max(0, progress.bytesUploaded)
                if progress.totalBytes > 0 {
                    transferItems[idx].totalBytes = progress.totalBytes
                }
                transferItems[idx].attempt = progress.attempt
                if !progress.message.isEmpty {
                    transferItems[idx].message = SecretRedactor.redact(progress.message)
                }
            } else {
                let item = TransferItem(
                    path: progress.path,
                    fileName: progress.fileName.isEmpty ? URL(fileURLWithPath: progress.path).lastPathComponent : progress.fileName,
                    status: newStatus,
                    bytesUploaded: max(0, progress.bytesUploaded),
                    totalBytes: max(0, progress.totalBytes),
                    attempt: progress.attempt,
                    message: SecretRedactor.redact(progress.message),
                    mediaKey: nil,
                    deleted: false,
                    reason: nil,
                    errorCode: nil,
                    errorMessage: nil,
                    recoveryHint: nil
                )
                transferItems.append(item)
            }
            updateLiveTelemetry()

        case .fileResult(let result):
            let finalStatus = TransferFileStatus.fromResultStatus(result.status)
            let redactedErr = result.error.map { SecretRedactor.redact($0) }
            let redactedReason = result.reason.map { SecretRedactor.redact($0) }
            let hint = RecoveryHints.hint(for: result.errorCode)

            if let idx = transferItems.firstIndex(where: { $0.path == result.path }) {
                transferItems[idx].status = finalStatus
                if finalStatus == .uploaded || finalStatus == .skipped {
                    transferItems[idx].bytesUploaded = transferItems[idx].totalBytes
                }
                transferItems[idx].mediaKey = result.mediaKey
                transferItems[idx].deleted = result.deleted
                transferItems[idx].reason = redactedReason
                transferItems[idx].errorCode = result.errorCode
                transferItems[idx].errorMessage = redactedErr
                transferItems[idx].recoveryHint = hint
            } else {
                let item = TransferItem(
                    path: result.path,
                    fileName: URL(fileURLWithPath: result.path).lastPathComponent,
                    status: finalStatus,
                    bytesUploaded: 0,
                    totalBytes: 0,
                    attempt: 1,
                    message: "",
                    mediaKey: result.mediaKey,
                    deleted: result.deleted,
                    reason: redactedReason,
                    errorCode: result.errorCode,
                    errorMessage: redactedErr,
                    recoveryHint: hint
                )
                transferItems.append(item)
            }
            updateLiveTelemetry()

        case .error(let errEvent):
            let redactedMsg = SecretRedactor.redact(errEvent.message)
            let hint = errEvent.hint.map { SecretRedactor.redact($0) } ?? RecoveryHints.hint(for: errEvent.code)
            if let path = errEvent.path,
               let idx = transferItems.firstIndex(where: { $0.path == path }) {
                transferItems[idx].errorCode = errEvent.code
                transferItems[idx].errorMessage = redactedMsg
                transferItems[idx].recoveryHint = hint
            } else {
                runErrorBanner = "[\(errEvent.code)] \(redactedMsg)"
            }

        case .runEnd(let endEvent):
            lastRunEnd = endEvent
            if endEvent.durationMs > 0 {
                elapsedSeconds = Double(endEvent.durationMs) / 1000.0
            }
            if let err = endEvent.error {
                runErrorBanner = "[\(err.code)] \(SecretRedactor.redact(err.message))"
            }

        case .unknown:
            break
        }
    }

    private func finishUploadRun(error: Error?) {
        tickerTask?.cancel()
        tickerTask = nil
        cancelUploadAction = nil
        isUploading = false

        if let start = runStartDate, lastRunEnd == nil {
            elapsedSeconds = max(0, Date().timeIntervalSince(start))
        }
        currentSpeedBytesPerSecond = 0
        estimatedEtaSeconds = nil

        if let error {
            let msg = SecretRedactor.redact(error.localizedDescription)
            runErrorBanner = msg
            runPhaseLabel = isCancelling ? "Cancelled" : "Failed"
            showToast("Upload interrupted: \(msg)", tone: .error, icon: "xmark.octagon.fill")
        } else if let end = lastRunEnd {
            if isCancelling || end.totals.cancelled > 0 {
                runPhaseLabel = "Cancelled"
                showToast("Upload cancelled — resume cache saved.", tone: .warning, icon: "slash.circle")
            } else if end.totals.failed > 0 || !end.ok {
                runPhaseLabel = "Completed with Errors"
                showToast("Finished with \(end.totals.failed) failed file(s).", tone: .warning, icon: "exclamationmark.triangle.fill")
            } else {
                runPhaseLabel = "Completed"
                showToast("Uploaded \(end.totals.uploaded) file(s), skipped \(end.totals.skipped).", tone: .success, icon: "checkmark.circle.fill")
            }
        } else {
            runPhaseLabel = isCancelling ? "Cancelled" : "Completed"
        }

        isCancelling = false

        Task {
            await refreshHistory()
            await refreshStatus()
        }
    }

    // MARK: - Accounts & Config Mutations

    func addAccount(authString: String) async throws {
        _ = try await cli.addCredential(authString: authString)
        await refreshAccounts()
        await refreshDoctor(online: false)
        showToast("Account saved securely.", tone: .success, icon: "checkmark.circle.fill")
        if !queuedRoots.isEmpty {
            refreshPlan()
        }
    }

    func setActiveAccount(email: String) async {
        do {
            try await cli.setActiveAccount(email: email)
            selectedAccount = email
            await refreshAccounts()
            showToast("Active account switched to \(email).", tone: .success, icon: "person.crop.circle.badge.checkmark")
            if !queuedRoots.isEmpty {
                refreshPlan()
            }
        } catch {
            showToast("Could not switch account: \(error.localizedDescription)", tone: .error, icon: "xmark.octagon.fill")
        }
    }

    func removeAccount(email: String) async {
        do {
            try await cli.removeAccount(email: email)
            if selectedAccount.caseInsensitiveCompare(email) == .orderedSame {
                selectedAccount = ""
            }
            await refreshAccounts()
            showToast("Removed \(email).", tone: .warning, icon: "trash")
        } catch {
            showToast("Failed to remove account: \(error.localizedDescription)", tone: .error, icon: "xmark.octagon.fill")
        }
    }

    func updateConfig(key: String, value: String) async {
        do {
            try await cli.configSet(key: key, value: value)
            await refreshConfig()
            showToast("Updated default '\(key)'.", tone: .success, icon: "checkmark.circle.fill")
        } catch {
            showToast("Config update failed: \(error.localizedDescription)", tone: .error, icon: "xmark.octagon.fill")
        }
    }

    func updateCustomCLIPath(_ newPath: String) async {
        let trimmed = newPath.trimmingCharacters(in: .whitespacesAndNewlines)
        customCLIPath = trimmed
        if trimmed.isEmpty {
            UserDefaults.standard.removeObject(forKey: Self.customCLIPathKey)
        } else {
            UserDefaults.standard.set(trimmed, forKey: Self.customCLIPathKey)
        }
        await cli.setCustomExecutablePath(trimmed.isEmpty ? nil : trimmed)
        let resolution = await cli.resolvedExecutable()
        resolvedCLIPath = resolution.displayPath
        await refreshAll()
        showToast("CLI executable updated.", tone: .info, icon: "terminal")
    }

    // MARK: - System Integrations

    func revealInFinder(path: String) {
        let url = URL(fileURLWithPath: path)
        if FileManager.default.fileExists(atPath: path) {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        } else {
            let parent = url.deletingLastPathComponent()
            if FileManager.default.fileExists(atPath: parent.path) {
                NSWorkspace.shared.open(parent)
            } else {
                showToast("File no longer exists on disk.", tone: .warning, icon: "exclamationmark.triangle")
            }
        }
    }

    func copyToPasteboard(_ text: String, toastMessage: String = "Copied to clipboard") {
        let redacted = SecretRedactor.redact(text)
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(redacted, forType: .string)
        showToast(toastMessage, tone: .info, icon: "doc.on.doc")
    }

    func quickLookSelected() {
        switch selectedSection {
        case .queue:
            if let path = selectedQueueFilePath {
                QuickLookCoordinator.shared.togglePreview(for: URL(fileURLWithPath: path))
            }
        case .transfers:
            if let item = selectedTransferItem {
                QuickLookCoordinator.shared.togglePreview(for: item.url)
            }
        default:
            break
        }
    }

    func thumbnailOverride(for path: String) -> NSImage? {
        demoThumbnails[path]
    }
}

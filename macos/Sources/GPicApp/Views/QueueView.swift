import AppKit
import GPicCore
import SwiftUI
import UniformTypeIdentifiers

// MARK: - Reusable Async Thumbnail View

struct MediaThumbnailView: View {
    @Environment(AppState.self) private var appState

    let path: String
    let maxPixelSize: Int
    var cornerRadius: CGFloat = DesignRadius.control
    var showBadges: Bool = true

    @State private var loadedImage: NSImage?
    @State private var didAttemptLoad = false

    private var mediaKind: MediaKind {
        MediaKind.classify(path: path)
    }

    private var fileExtension: String {
        URL(fileURLWithPath: path).pathExtension.uppercased()
    }

    private var displayImage: NSImage? {
        appState.thumbnailOverride(for: path) ?? loadedImage
    }

    var body: some View {
        ZStack {
            Rectangle()
                .fill(DesignColors.controlFill)

            if let image = displayImage {
                Image(nsImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity)
                    .clipped()
            } else {
                placeholderView
            }

            if showBadges {
                badgeOverlay
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                .strokeBorder(DesignColors.hairline, lineWidth: 1)
        )
        .task(id: "\(path)#\(maxPixelSize)") {
            guard appState.thumbnailOverride(for: path) == nil else { return }
            let kind = MediaKind.classify(path: path)
            guard kind == .photo || kind == .video else {
                didAttemptLoad = true
                return
            }
            let image = await appState.thumbnailLoader.thumbnail(forPath: path, maxPixelSize: maxPixelSize)
            loadedImage = image
            didAttemptLoad = true
        }
    }

    @ViewBuilder
    private var placeholderView: some View {
        VStack(spacing: DesignSpacing.xs) {
            Image(systemName: mediaKind.sfSymbolName)
                .font(maxPixelSize >= 128 ? .title2 : .callout)
                .foregroundStyle(.secondary)
            if maxPixelSize >= 128, !fileExtension.isEmpty {
                Text(fileExtension)
                    .font(DesignFont.caption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(DesignColors.windowBackground.opacity(0.85), in: Capsule())
            }
        }
        .opacity(didAttemptLoad || mediaKind == .raw || mediaKind == .unknown ? 1.0 : 0.6)
    }

    @ViewBuilder
    private var badgeOverlay: some View {
        if mediaKind == .video {
            VStack {
                Spacer()
                HStack {
                    Spacer()
                    HStack(spacing: 3) {
                        Image(systemName: "film")
                            .font(.system(size: 9, weight: .semibold))
                        Text("VIDEO")
                            .font(.system(size: 9, weight: .semibold))
                    }
                    .foregroundStyle(.white)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(.black.opacity(0.68), in: Capsule())
                    .padding(6)
                }
            }
        } else if mediaKind == .raw && !fileExtension.isEmpty {
            VStack {
                HStack {
                    Spacer()
                    Text(fileExtension)
                        .font(.system(size: 9, weight: .semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(.black.opacity(0.65), in: Capsule())
                        .padding(6)
                }
                Spacer()
            }
        }
    }
}

// MARK: - Queue View

struct QueueView: View {
    @Environment(AppState.self) private var appState
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var isDropTargeted = false
    @State private var showIssuesPopover = false
    @State private var sortOrder: [KeyPathComparator<PlannedFileItem>] = [
        KeyPathComparator(\.fileName, order: .forward),
    ]

    private let gridColumns = [
        GridItem(.adaptive(minimum: 148, maximum: 180), spacing: DesignSpacing.md),
    ]

    private var sortedFiles: [PlannedFileItem] {
        appState.filteredQueueFiles.sorted(using: sortOrder)
    }

    var body: some View {
        ZStack {
            DesignColors.contentCanvas
                .ignoresSafeArea()

            if appState.queuedRoots.isEmpty {
                emptyStateView
            } else {
                populatedQueueView
            }

            if isDropTargeted {
                dropHighlightOverlay
            }
        }
        .onDrop(of: [.fileURL], isTargeted: $isDropTargeted) { providers in
            handleDrop(providers: providers)
        }
        .onDeleteCommand {
            appState.removeSelectedQueueItem()
        }
    }

    // MARK: - Empty Drop Canvas

    private var emptyStateView: some View {
        VStack(spacing: DesignSpacing.xl) {
            ContentUnavailableView {
                Label("Drop Photos, Videos, or Folders", systemImage: "photo.stack")
                    .font(DesignFont.title2)
            } description: {
                Text("Drag items from Finder, drop onto the GPic Dock icon, or choose media to preview your dry-run upload plan.")
                    .font(DesignFont.callout)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 420)
            } actions: {
                HStack(spacing: DesignSpacing.sm) {
                    Button {
                        appState.presentAddFilesPanel()
                    } label: {
                        Label("Add Files…", systemImage: "plus")
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)

                    Button {
                        appState.presentAddFolderPanel()
                    } label: {
                        Label("Add Folder…", systemImage: "folder.badge.plus")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.large)
                }
            }
            .padding(DesignSpacing.xxl)
            .frame(maxWidth: 560)
            .background(
                RoundedRectangle(cornerRadius: DesignRadius.panel, style: .continuous)
                    .fill(isDropTargeted ? Color.accentColor.opacity(0.06) : Color.clear)
            )
            .overlay(
                RoundedRectangle(cornerRadius: DesignRadius.panel, style: .continuous)
                    .strokeBorder(
                        isDropTargeted ? Color.accentColor : DesignColors.hairline,
                        style: StrokeStyle(lineWidth: isDropTargeted ? 2 : 1, dash: [6, 5])
                    )
            )
        }
        .padding(DesignSpacing.xl)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: - Populated Queue

    private var populatedQueueView: some View {
        VStack(spacing: 0) {
            queueHeaderBar
            Divider()

            if let planError = appState.planError {
                planErrorBanner(planError)
                Divider()
            }

            if appState.isScanningPlan && appState.plannedFiles.isEmpty {
                VStack(spacing: DesignSpacing.md) {
                    ProgressView()
                        .controlSize(.regular)
                    Text("Scanning media and computing dry-run upload plan…")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if appState.filteredQueueFiles.isEmpty {
                ContentUnavailableView(
                    appState.searchText.isEmpty ? "No Supported Media Found" : "No Matching Files",
                    systemImage: appState.searchText.isEmpty ? "photo.badge.exclamationmark" : "magnifyingglass",
                    description: Text(
                        appState.searchText.isEmpty
                            ? "Try enabling Include Subfolders in the Plan Inspector or inspect scan issues."
                            : "Clear the search filter to view all queued media."
                    )
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                switch appState.queueViewMode {
                case .grid:
                    thumbnailGridView
                case .list:
                    fileTableView
                }
            }
        }
    }

    private var queueHeaderBar: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            HStack(spacing: DesignSpacing.sm) {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: DesignSpacing.xs) {
                        ForEach(appState.queuedRoots, id: \.self) { root in
                            rootChip(for: root)
                        }
                    }
                    .padding(.vertical, 2)
                }

                Spacer(minLength: DesignSpacing.sm)

                if appState.isScanningPlan {
                    HStack(spacing: DesignSpacing.xs) {
                        ProgressView()
                            .controlSize(.small)
                        Text("Scanning…")
                            .font(DesignFont.footnote)
                            .foregroundStyle(.secondary)
                    }
                }

                if !appState.scanIssues.isEmpty {
                    Button {
                        showIssuesPopover.toggle()
                    } label: {
                        StatusBadge(
                            label: "\(appState.scanIssues.count) Issue\(appState.scanIssues.count == 1 ? "" : "s")",
                            tone: .warning,
                            icon: "exclamationmark.triangle.fill",
                            monospacedDigits: true
                        )
                    }
                    .buttonStyle(.plain)
                    .popover(isPresented: $showIssuesPopover, arrowEdge: .bottom) {
                        scanIssuesPopoverContent
                    }
                    .accessibilityLabel("\(appState.scanIssues.count) scan issues")
                }

                Picker("View Mode", selection: Bindable(appState).queueViewMode) {
                    ForEach(QueueViewMode.allCases) { mode in
                        Label(mode.title, systemImage: mode.sfSymbol)
                            .tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(width: 112)
                .accessibilityLabel("Queue view mode")

                Button {
                    appState.clearQueue()
                } label: {
                    Text("Clear")
                        .font(DesignFont.callout)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .help("Clear all queued items")
            }

            HStack(spacing: DesignSpacing.md) {
                Label {
                    Text("\(appState.queuedFileCount) item\(appState.queuedFileCount == 1 ? "" : "s")")
                        .monospacedDigit()
                } icon: {
                    Image(systemName: "photo.on.rectangle")
                }

                Text("·")
                    .foregroundStyle(.tertiary)

                Text(ByteFormat.bytes(appState.queuedTotalBytes))
                    .monospacedDigit()

                if !appState.albumGroupings.isEmpty {
                    Text("·")
                        .foregroundStyle(.tertiary)
                    Label {
                        Text("\(appState.albumGroupings.count) album\(appState.albumGroupings.count == 1 ? "" : "s")")
                            .monospacedDigit()
                    } icon: {
                        Image(systemName: "rectangle.stack")
                    }
                }

                Spacer()

                if appState.selectedQueueFilePath != nil {
                    Button {
                        appState.quickLookSelected()
                    } label: {
                        Label("Quick Look", systemImage: "eye")
                            .font(DesignFont.footnote)
                    }
                    .buttonStyle(.borderless)
                    .help("Preview selected file (Space)")
                }
            }
            .font(DesignFont.footnote)
            .foregroundStyle(.secondary)
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, DesignSpacing.md)
        .background(DesignColors.windowBackground.opacity(0.6))
    }

    private func rootChip(for root: String) -> some View {
        let url = URL(fileURLWithPath: root)
        let summary = appState.dryRunPlan?.roots.first { $0.root == root }
        let isDir = summary?.isDir ?? isDirectory(root)

        return HStack(spacing: 6) {
            Image(systemName: isDir ? "folder.fill" : "doc.fill")
                .font(.caption)
                .foregroundStyle(isDir ? Color.accentColor : Color.secondary)

            Text(url.lastPathComponent)
                .font(DesignFont.subheadline)
                .lineLimit(1)

            if let summary, summary.fileCount > 0 {
                Text("\(summary.fileCount)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }

            Button {
                appState.removeRoot(root)
            } label: {
                Image(systemName: "xmark.circle.fill")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Remove \(url.lastPathComponent)")
        }
        .padding(.horizontal, DesignSpacing.sm)
        .padding(.vertical, 5)
        .background(DesignColors.controlFill, in: Capsule())
        .overlay(
            Capsule()
                .strokeBorder(DesignColors.hairline, lineWidth: 1)
        )
        .help(root)
        .contextMenu {
            Button("Reveal in Finder") {
                appState.revealInFinder(path: root)
            }
            Button("Remove from Queue", role: .destructive) {
                appState.removeRoot(root)
            }
        }
    }

    private var scanIssuesPopoverContent: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            HStack {
                Label("Scan Issues", systemImage: "exclamationmark.triangle.fill")
                    .font(DesignFont.headline)
                    .foregroundStyle(.orange)
                Spacer()
                Text("\(appState.scanIssues.count)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }

            Divider()

            ScrollView {
                LazyVStack(alignment: .leading, spacing: DesignSpacing.sm) {
                    ForEach(appState.scanIssues) { issue in
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: DesignSpacing.xs) {
                                StatusBadge(label: issue.kind.capitalized, tone: .warning)
                                Text(URL(fileURLWithPath: issue.path).lastPathComponent)
                                    .font(DesignFont.subheadline)
                                    .lineLimit(1)
                            }
                            Text(issue.path)
                                .font(DesignFont.monoCaption)
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .truncationMode(.middle)
                            if !issue.message.isEmpty {
                                Text(issue.message)
                                    .font(DesignFont.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .padding(DesignSpacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                    }
                }
            }
            .frame(maxHeight: 280)
        }
        .padding(DesignSpacing.md)
        .frame(width: 380)
    }

    private func planErrorBanner(_ message: String) -> some View {
        HStack(spacing: DesignSpacing.sm) {
            Image(systemName: "exclamationmark.circle.fill")
                .foregroundStyle(.orange)
            Text(message)
                .font(DesignFont.callout)
                .foregroundStyle(.primary)
                .lineLimit(2)
            Spacer()
            Button("Retry Scan") {
                appState.refreshPlan()
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, DesignSpacing.sm)
        .background(Color.orange.opacity(0.08))
    }

    // MARK: - Thumbnail Grid

    private var thumbnailGridView: some View {
        ScrollView {
            LazyVGrid(columns: gridColumns, spacing: DesignSpacing.md) {
                ForEach(appState.filteredQueueFiles) { file in
                    QueueGridTile(
                        file: file,
                        isSelected: appState.selectedQueueFilePath == file.path
                    )
                    .onTapGesture(count: 2) {
                        appState.selectedQueueFilePath = file.path
                        QuickLookCoordinator.shared.openPreview(for: [URL(fileURLWithPath: file.path)])
                    }
                    .onTapGesture {
                        appState.selectedQueueFilePath = file.path
                    }
                    .contextMenu {
                        Button("Quick Look") {
                            appState.selectedQueueFilePath = file.path
                            QuickLookCoordinator.shared.openPreview(for: [URL(fileURLWithPath: file.path)])
                        }
                        Button("Reveal in Finder") {
                            appState.revealInFinder(path: file.path)
                        }
                        Button("Copy Path") {
                            appState.copyToPasteboard(file.path, toastMessage: "Copied file path")
                        }
                    }
                }
            }
            .padding(DesignSpacing.lg)
        }
    }

    // MARK: - Native Table View

    private var fileTableView: some View {
        Table(sortedFiles, selection: Bindable(appState).selectedQueueFilePath, sortOrder: $sortOrder) {
            TableColumn("File", value: \.fileName) { file in
                HStack(spacing: DesignSpacing.sm) {
                    MediaThumbnailView(
                        path: file.path,
                        maxPixelSize: 64,
                        cornerRadius: 4,
                        showBadges: false
                    )
                    .frame(width: 28, height: 28)

                    Text(file.fileName)
                        .font(DesignFont.body)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
            }
            .width(min: 180, ideal: 260)

            TableColumn("Folder", value: \.parentFolderName) { file in
                Text(file.parentFolderName)
                    .font(DesignFont.callout)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            .width(min: 100, ideal: 150)

            TableColumn("Size", value: \.sizeBytes) { file in
                Text(ByteFormat.bytes(file.sizeBytes))
                    .font(DesignFont.callout)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .trailing)
            }
            .width(min: 76, ideal: 92, max: 110)

            TableColumn("Album", value: \.albumName) { file in
                if file.albumName.isEmpty {
                    Text("—")
                        .font(DesignFont.callout)
                        .foregroundStyle(.tertiary)
                } else {
                    StatusBadge(label: file.albumName, tone: .info)
                }
            }
            .width(min: 110, ideal: 150)
        }
        .contextMenu(forSelectionType: String.self) { selectedIDs in
            if let path = selectedIDs.first {
                Button("Quick Look") {
                    QuickLookCoordinator.shared.openPreview(for: [URL(fileURLWithPath: path)])
                }
                Button("Reveal in Finder") {
                    appState.revealInFinder(path: path)
                }
                Button("Copy Path") {
                    appState.copyToPasteboard(path, toastMessage: "Copied file path")
                }
            }
        } primaryAction: { selectedIDs in
            if let path = selectedIDs.first {
                QuickLookCoordinator.shared.openPreview(for: [URL(fileURLWithPath: path)])
            }
        }
    }

    // MARK: - Drop Overlay & Helper

    private var dropHighlightOverlay: some View {
        RoundedRectangle(cornerRadius: DesignRadius.panel, style: .continuous)
            .strokeBorder(Color.accentColor, lineWidth: 3)
            .background(
                RoundedRectangle(cornerRadius: DesignRadius.panel, style: .continuous)
                    .fill(Color.accentColor.opacity(0.08))
            )
            .overlay {
                VStack(spacing: DesignSpacing.sm) {
                    Image(systemName: "arrow.down.doc.fill")
                        .font(.system(size: 32, weight: .semibold))
                        .foregroundStyle(Color.accentColor)
                    Text("Drop to Add to Upload Queue")
                        .font(DesignFont.headline)
                        .foregroundStyle(.primary)
                }
                .padding(.horizontal, DesignSpacing.xl)
                .padding(.vertical, DesignSpacing.lg)
                .gpicCard(radius: DesignRadius.panel, prominent: true, padding: DesignSpacing.md)
            }
            .padding(DesignSpacing.md)
            .allowsHitTesting(false)
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.16), value: isDropTargeted)
    }

    private func handleDrop(providers: [NSItemProvider]) -> Bool {
        let state = appState
        var matched = false
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
            matched = true
            provider.loadDataRepresentation(forTypeIdentifier: UTType.fileURL.identifier) { data, _ in
                guard let data,
                      let url = URL(dataRepresentation: data, relativeTo: nil) else {
                    return
                }
                Task { @MainActor in
                    state.addURLs([url])
                }
            }
        }
        return matched
    }

    private func isDirectory(_ path: String) -> Bool {
        var isDir: ObjCBool = false
        return FileManager.default.fileExists(atPath: path, isDirectory: &isDir) && isDir.boolValue
    }
}

// MARK: - Queue Grid Tile

struct QueueGridTile: View {
    let file: PlannedFileItem
    let isSelected: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            MediaThumbnailView(
                path: file.path,
                maxPixelSize: 280,
                cornerRadius: DesignRadius.control,
                showBadges: true
            )
            .aspectRatio(4 / 3, contentMode: .fit)
            .overlay(
                RoundedRectangle(cornerRadius: DesignRadius.control, style: .continuous)
                    .strokeBorder(
                        isSelected ? Color.accentColor : Color.clear,
                        lineWidth: 2.5
                    )
            )

            VStack(alignment: .leading, spacing: 2) {
                Text(file.fileName)
                    .font(DesignFont.subheadline)
                    .foregroundStyle(.primary)
                    .lineLimit(1)
                    .truncationMode(.middle)

                HStack(spacing: DesignSpacing.xs) {
                    Text(ByteFormat.bytes(file.sizeBytes))
                        .font(DesignFont.footnote)
                        .monospacedDigit()
                        .foregroundStyle(.secondary)

                    Spacer(minLength: 4)

                    if !file.albumName.isEmpty {
                        Text(file.albumName)
                            .font(.system(size: 10, weight: .medium))
                            .foregroundStyle(.blue)
                            .lineLimit(1)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 1.5)
                            .background(Color.blue.opacity(0.10), in: Capsule())
                    }
                }
            }
            .padding(.horizontal, 2)
        }
        .padding(6)
        .background(
            RoundedRectangle(cornerRadius: DesignRadius.card, style: .continuous)
                .fill(isSelected ? Color.accentColor.opacity(0.10) : Color.clear)
        )
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(file.fileName), \(ByteFormat.bytes(file.sizeBytes))\(file.albumName.isEmpty ? "" : ", album \(file.albumName)")")
    }
}

private extension PlannedFileItem {
    var parentFolderName: String {
        URL(fileURLWithPath: path).deletingLastPathComponent().lastPathComponent
    }
}

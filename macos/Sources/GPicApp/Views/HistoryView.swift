import GPicCore
import SwiftUI

struct HistoryView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        Group {
            if appState.isLoadingHistory && appState.historyEntries.isEmpty {
                VStack(spacing: DesignSpacing.md) {
                    ProgressView()
                    Text("Loading upload history…")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if appState.filteredHistoryEntries.isEmpty {
                ContentUnavailableView {
                    Label(
                        appState.historyEntries.isEmpty ? "No Upload History Yet" : "No Matching Runs",
                        systemImage: "clock.arrow.circlepath"
                    )
                    .font(DesignFont.title2)
                } description: {
                    Text(
                        appState.historyEntries.isEmpty
                            ? "Completed, cancelled, and partial runs recorded by gpic will appear here."
                            : "Clear the search bar to see all recorded runs."
                    )
                    .font(DesignFont.callout)
                    .foregroundStyle(.secondary)
                } actions: {
                    Button {
                        Task { await appState.refreshHistory() }
                    } label: {
                        Label("Refresh", systemImage: "arrow.clockwise")
                    }
                    .buttonStyle(.bordered)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                HStack(spacing: 0) {
                    runListPane
                        .frame(width: 310)

                    Divider()

                    if let entry = appState.selectedHistoryEntry {
                        runDetailPane(entry)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else {
                        ContentUnavailableView("Select a Run", systemImage: "doc.text.magnifyingglass")
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
            }
        }
        .background(DesignColors.contentCanvas)
    }

    // MARK: - Left Run List

    private var runListPane: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Recent Runs")
                    .font(DesignFont.headline)
                Spacer()
                Text("\(appState.filteredHistoryEntries.count)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }
            .padding(.horizontal, DesignSpacing.lg)
            .padding(.vertical, DesignSpacing.md)
            .background(DesignColors.windowBackground.opacity(0.6))

            Divider()

            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(appState.filteredHistoryEntries) { entry in
                        HistoryRunRow(
                            entry: entry,
                            isSelected: appState.selectedHistoryEntry?.id == entry.id
                        )
                        .onTapGesture {
                            appState.selectedHistoryEntryID = entry.id
                        }
                        Divider()
                    }
                }
            }
        }
    }

    // MARK: - Right Run Detail

    private func runDetailPane(_ entry: HistoryEntry) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: DesignSpacing.lg) {
                HStack(alignment: .top, spacing: DesignSpacing.md) {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: DesignSpacing.sm) {
                            Text(TimestampFormat.humanDateTime(entry.timestamp))
                                .font(DesignFont.title3)

                            StatusBadge(
                                label: formatRunStatus(entry.status),
                                tone: toneForRunStatus(entry.status),
                                icon: iconForRunStatus(entry.status)
                            )
                        }

                        if !entry.accountEmail.isEmpty {
                            Text("Account: \(entry.accountEmail)")
                                .font(DesignFont.callout)
                                .foregroundStyle(.secondary)
                        }
                    }

                    Spacer()

                    if !entry.failedPaths.isEmpty {
                        Button {
                            appState.queueFailedFromHistory(entry)
                        } label: {
                            Label("Retry Failed (\(entry.failedPaths.count))", systemImage: "arrow.clockwise")
                                .monospacedDigit()
                        }
                        .buttonStyle(.borderedProminent)
                    }
                }

                // Metrics Grid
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
                    MetricTile(title: "Failed", value: "\(entry.failed)", icon: "xmark.octagon", tint: entry.failed > 0 ? .red : .secondary)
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

                // Scanned Roots
                VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                    Text("Source Roots")
                        .font(DesignFont.headline)

                    if entry.roots.isEmpty {
                        Text("No roots recorded for this run.")
                            .font(DesignFont.callout)
                            .foregroundStyle(.secondary)
                    } else {
                        VStack(spacing: 0) {
                            ForEach(entry.roots, id: \.self) { root in
                                HStack(spacing: DesignSpacing.sm) {
                                    Image(systemName: "folder")
                                        .foregroundStyle(.secondary)
                                    Text(root)
                                        .font(DesignFont.monoDetail)
                                        .lineLimit(1)
                                        .truncationMode(.middle)
                                        .textSelection(.enabled)
                                    Spacer()
                                    Button("Reveal in Finder") {
                                        appState.revealInFinder(path: root)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }
                                .padding(.horizontal, DesignSpacing.md)
                                .padding(.vertical, DesignSpacing.sm)
                                if root != entry.roots.last {
                                    Divider()
                                }
                            }
                        }
                        .background(DesignColors.controlFill.opacity(0.6), in: RoundedRectangle(cornerRadius: DesignRadius.card))
                        .overlay(
                            RoundedRectangle(cornerRadius: DesignRadius.card)
                                .strokeBorder(DesignColors.hairline, lineWidth: 1)
                        )
                    }
                }

                // Failed Paths
                if !entry.failedPaths.isEmpty {
                    VStack(alignment: .leading, spacing: DesignSpacing.sm) {
                        HStack {
                            Label("Failed Paths (\(entry.failedPaths.count))", systemImage: "exclamationmark.triangle.fill")
                                .font(DesignFont.headline)
                                .foregroundStyle(.red)
                                .monospacedDigit()
                            Spacer()
                            Button {
                                appState.queueFailedFromHistory(entry)
                            } label: {
                                Label("Queue Failed Files", systemImage: "arrow.uturn.left")
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }

                        VStack(spacing: 0) {
                            ForEach(entry.failedPaths, id: \.self) { path in
                                HStack(spacing: DesignSpacing.sm) {
                                    Image(systemName: "xmark.circle.fill")
                                        .font(.caption)
                                        .foregroundStyle(.red)
                                    Text(path)
                                        .font(DesignFont.monoDetail)
                                        .lineLimit(1)
                                        .truncationMode(.middle)
                                        .textSelection(.enabled)
                                    Spacer()
                                    Button {
                                        appState.revealInFinder(path: path)
                                    } label: {
                                        Image(systemName: "folder")
                                    }
                                    .buttonStyle(.borderless)
                                    .help("Reveal in Finder")
                                }
                                .padding(.horizontal, DesignSpacing.md)
                                .padding(.vertical, DesignSpacing.sm)
                                if path != entry.failedPaths.last {
                                    Divider()
                                }
                            }
                        }
                        .background(DesignColors.dangerFill, in: RoundedRectangle(cornerRadius: DesignRadius.card))
                        .overlay(
                            RoundedRectangle(cornerRadius: DesignRadius.card)
                                .strokeBorder(DesignColors.dangerBorder, lineWidth: 1)
                        )
                    }
                }
            }
            .padding(DesignSpacing.xl)
        }
    }
}

// MARK: - History Row

private struct HistoryRunRow: View {
    let entry: HistoryEntry
    let isSelected: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(TimestampFormat.humanDateTime(entry.timestamp))
                    .font(DesignFont.headline)
                    .lineLimit(1)
                Spacer()
                StatusBadge(
                    label: formatRunStatus(entry.status),
                    tone: toneForRunStatus(entry.status)
                )
            }

            if !entry.accountEmail.isEmpty {
                Text(entry.accountEmail)
                    .font(DesignFont.footnote)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }

            HStack(spacing: DesignSpacing.sm) {
                Label("\(entry.uploaded)", systemImage: "checkmark.circle")
                    .foregroundStyle(.green)
                Label("\(entry.skipped)", systemImage: "arrow.triangle.2.circlepath")
                    .foregroundStyle(.orange)
                if entry.failed > 0 {
                    Label("\(entry.failed)", systemImage: "xmark.octagon")
                        .foregroundStyle(.red)
                }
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
        .contentShape(Rectangle())
    }
}

private func formatRunStatus(_ raw: String) -> String {
    switch raw.lowercased() {
    case "completed", "ok", "success": return "Completed"
    case "completed_with_errors", "partial": return "With Errors"
    case "cancelled", "canceled": return "Cancelled"
    case "failed", "error": return "Failed"
    default: return raw.isEmpty ? "Finished" : raw.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

private func toneForRunStatus(_ raw: String) -> StatusTone {
    switch raw.lowercased() {
    case "completed", "ok", "success": return .success
    case "completed_with_errors", "partial", "cancelled", "canceled": return .warning
    case "failed", "error": return .error
    default: return .neutral
    }
}

private func iconForRunStatus(_ raw: String) -> String {
    switch raw.lowercased() {
    case "completed", "ok", "success": return "checkmark.circle.fill"
    case "completed_with_errors", "partial": return "exclamationmark.triangle.fill"
    case "cancelled", "canceled": return "slash.circle"
    case "failed", "error": return "xmark.octagon.fill"
    default: return "clock"
    }
}

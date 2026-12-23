import GPicCore
import SwiftUI

struct HistoryView: View {
    @Environment(AppState.self) private var appState
    @State private var selectedRhythmDay: Date?

    private var rhythmDays: [BackupRhythmDay] {
        BackupRhythmBuilder.buildLast7Days(from: appState.filteredHistoryEntries)
    }

    private var displayedEntries: [HistoryEntry] {
        guard let selectedRhythmDay else {
            return appState.filteredHistoryEntries
        }
        let calendar = Calendar.current
        return appState.filteredHistoryEntries.filter { entry in
            guard let date = TimestampFormat.parseISO8601Date(entry.timestamp) else { return false }
            return calendar.isDate(date, inSameDayAs: selectedRhythmDay)
        }
    }

    private var activeHistoryEntry: HistoryEntry? {
        if let selectedID = appState.selectedHistoryEntryID,
           let match = displayedEntries.first(where: { $0.id == selectedID }) {
            return match
        }
        return displayedEntries.first ?? appState.selectedHistoryEntry
    }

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
                VStack(spacing: 0) {
                    BackupRhythmBentoCard(
                        days: rhythmDays,
                        selectedDay: selectedRhythmDay,
                        onSelectDay: { day in
                            withAnimation(.spring(response: 0.34, dampingFraction: 0.74)) {
                                if let current = selectedRhythmDay,
                                   Calendar.current.isDate(current, inSameDayAs: day.date) {
                                    selectedRhythmDay = nil
                                } else {
                                    selectedRhythmDay = day.date
                                    if let firstID = day.entryIDs.first {
                                        appState.selectedHistoryEntryID = firstID
                                    }
                                }
                            }
                        },
                        onClearSelection: {
                            withAnimation(.spring(response: 0.34, dampingFraction: 0.78)) {
                                selectedRhythmDay = nil
                            }
                        }
                    )
                    .padding(.horizontal, DesignSpacing.lg)
                    .padding(.vertical, DesignSpacing.md)
                    .background(DesignColors.windowBackground.opacity(0.55))

                    Divider()

                    HStack(spacing: 0) {
                        runListPane
                            .frame(width: 310)

                        Divider()

                        if let entry = activeHistoryEntry {
                            runDetailPane(entry)
                                .frame(maxWidth: .infinity, maxHeight: .infinity)
                        } else {
                            ContentUnavailableView("Select a Run", systemImage: "doc.text.magnifyingglass")
                                .frame(maxWidth: .infinity, maxHeight: .infinity)
                        }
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
                Text(selectedRhythmDay == nil ? "Recent Runs" : "Day Runs")
                    .font(DesignFont.headline)
                Spacer()
                if selectedRhythmDay != nil {
                    Button("All") {
                        withAnimation(.spring(response: 0.32, dampingFraction: 0.78)) {
                            selectedRhythmDay = nil
                        }
                    }
                    .buttonStyle(.borderless)
                    .font(DesignFont.caption.weight(.semibold))
                    .foregroundStyle(DesignColors.bentoCobalt)
                }
                Text("\(displayedEntries.count)")
                    .font(DesignFont.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                    .contentTransition(.numericText())
            }
            .padding(.horizontal, DesignSpacing.lg)
            .padding(.vertical, DesignSpacing.md)
            .background(DesignColors.windowBackground.opacity(0.6))

            Divider()

            if displayedEntries.isEmpty {
                VStack(spacing: DesignSpacing.sm) {
                    Image(systemName: "calendar.badge.clock")
                        .font(.title2)
                        .foregroundStyle(.secondary)
                    Text("No runs on this day")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                    Button("Show All Runs") {
                        withAnimation(.spring(response: 0.32, dampingFraction: 0.78)) {
                            selectedRhythmDay = nil
                        }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .padding()
            } else {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(displayedEntries) { entry in
                            HistoryRunRow(
                                entry: entry,
                                isSelected: activeHistoryEntry?.id == entry.id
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

// MARK: - Mintday Sky-Blue "YOUR BACKUP RHYTHM" 7-Day Capsule Chart

struct BackupRhythmDay: Identifiable, Equatable {
    let date: Date
    let weekdayLetter: String
    let dayNumber: String
    let fullDateLabel: String
    let totalBytes: Int64
    let fileCount: Int
    let runCount: Int
    let entryIDs: [String]

    var id: Date { date }
}

enum BackupRhythmBuilder {
    static func buildLast7Days(from entries: [HistoryEntry], calendar: Calendar = .current) -> [BackupRhythmDay] {
        let parsedDates: [(HistoryEntry, Date)] = entries.compactMap { entry in
            guard let d = TimestampFormat.parseISO8601Date(entry.timestamp) else { return nil }
            return (entry, d)
        }

        let anchorDate = parsedDates.map(\.1).max() ?? Date()
        let anchorStart = calendar.startOfDay(for: anchorDate)

        let weekdayFormatter = DateFormatter()
        weekdayFormatter.dateFormat = "EEEEE" // Single-letter weekday: M, T, W, T, F, S, S

        let dayNumFormatter = DateFormatter()
        dayNumFormatter.dateFormat = "d"

        let fullDateFormatter = DateFormatter()
        fullDateFormatter.dateFormat = "EEEE, d MMM"

        return (0..<7).reversed().compactMap { offset -> BackupRhythmDay? in
            guard let dayStart = calendar.date(byAdding: .day, value: -offset, to: anchorStart) else {
                return nil
            }
            let matching = parsedDates.filter { calendar.isDate($0.1, inSameDayAs: dayStart) }.map(\.0)
            let bytes = matching.reduce(Int64(0)) { $0 + max(0, $1.totalBytes) }
            let files = matching.reduce(0) { $0 + max(0, $1.uploaded + $1.skipped) }
            return BackupRhythmDay(
                date: dayStart,
                weekdayLetter: weekdayFormatter.string(from: dayStart),
                dayNumber: dayNumFormatter.string(from: dayStart),
                fullDateLabel: fullDateFormatter.string(from: dayStart),
                totalBytes: bytes,
                fileCount: files,
                runCount: matching.count,
                entryIDs: matching.map(\.id)
            )
        }
    }
}

struct BackupRhythmBentoCard: View {
    let days: [BackupRhythmDay]
    let selectedDay: Date?
    let onSelectDay: (BackupRhythmDay) -> Void
    let onClearSelection: () -> Void

    private var activeDay: BackupRhythmDay? {
        guard let selectedDay else { return nil }
        return days.first { Calendar.current.isDate($0.date, inSameDayAs: selectedDay) }
    }

    private var displayTitle: String {
        if let activeDay {
            return activeDay.fullDateLabel
        }
        return "Last 7 Days"
    }

    private var displayBytes: Int64 {
        if let activeDay {
            return activeDay.totalBytes
        }
        return days.reduce(Int64(0)) { $0 + $1.totalBytes }
    }

    private var displayFiles: Int {
        if let activeDay {
            return activeDay.fileCount
        }
        return days.reduce(0) { $0 + $1.fileCount }
    }

    private var displayRuns: Int {
        if let activeDay {
            return activeDay.runCount
        }
        return days.reduce(0) { $0 + $1.runCount }
    }

    private var maxBytes: Int64 {
        max(1, days.map(\.totalBytes).max() ?? 1)
    }

    private var rangeCaption: String {
        guard let first = days.first, let last = days.last else { return "" }
        let fmt = DateFormatter()
        fmt.dateFormat = "d MMM"
        return "\(fmt.string(from: first.date)) – \(fmt.string(from: last.date))"
    }

    var body: some View {
        HStack(alignment: .center, spacing: DesignSpacing.xl) {
            // Left: Rolling summary metrics
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: DesignSpacing.sm) {
                    Text("YOUR BACKUP RHYTHM")
                        .font(.system(size: 10.5, weight: .bold))
                        .tracking(0.9)
                        .foregroundStyle(DesignColors.bentoSkySubtleInk)

                    if activeDay != nil {
                        Button {
                            onClearSelection()
                        } label: {
                            Text("All 7 Days")
                                .font(.system(size: 10.5, weight: .semibold))
                                .foregroundStyle(DesignColors.bentoCobalt)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 2)
                                .background(DesignColors.bentoSkyBarTrack, in: Capsule())
                        }
                        .buttonStyle(.plain)
                    }
                }

                Text(displayTitle)
                    .font(DesignFont.subheadline)
                    .foregroundStyle(DesignColors.bentoSkySubtleInk)

                Text(ByteFormat.bytes(displayBytes))
                    .font(.system(size: 26, weight: .bold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(DesignColors.bentoSkyInk)
                    .contentTransition(.numericText())
                    .animation(.spring(response: 0.36, dampingFraction: 0.80), value: displayBytes)

                HStack(spacing: 5) {
                    Text("\(displayFiles) files")
                        .monospacedDigit()
                        .contentTransition(.numericText())
                    Text("·")
                    Text("\(displayRuns) \(displayRuns == 1 ? "run" : "runs")")
                        .monospacedDigit()
                        .contentTransition(.numericText())
                    if !rangeCaption.isEmpty {
                        Text("·")
                        Text(rangeCaption)
                    }
                }
                .font(DesignFont.footnote)
                .foregroundStyle(DesignColors.bentoSkySubtleInk)
                .animation(.spring(response: 0.36, dampingFraction: 0.80), value: displayFiles)
            }
            .frame(minWidth: 220, alignment: .leading)

            Spacer(minLength: DesignSpacing.md)

            // Right: 7-Day Interactive Capsule Bar Chart
            HStack(alignment: .bottom, spacing: 12) {
                ForEach(days) { day in
                    let isSelected = activeDay?.id == day.id
                    let ratio = day.totalBytes > 0
                        ? max(0.18, Double(day.totalBytes) / Double(maxBytes))
                        : 0.10

                    Button {
                        onSelectDay(day)
                    } label: {
                        VStack(spacing: 6) {
                            ZStack(alignment: .bottom) {
                                Capsule(style: .continuous)
                                    .fill(DesignColors.bentoSkyBarTrack)
                                    .frame(width: 24, height: 68)

                                Capsule(style: .continuous)
                                    .fill(
                                        isSelected
                                            ? DesignColors.bentoSkySelectedBar
                                            : (day.totalBytes > 0
                                                ? DesignColors.bentoCobalt
                                                : DesignColors.bentoCobalt.opacity(0.24))
                                    )
                                    .frame(width: 24, height: max(10, 68 * ratio))
                                    .overlay {
                                        if isSelected {
                                            Capsule(style: .continuous)
                                                .strokeBorder(DesignColors.bentoCobalt, lineWidth: 2)
                                        }
                                    }
                                    .shadow(
                                        color: isSelected ? DesignColors.bentoCobalt.opacity(0.32) : Color.clear,
                                        radius: isSelected ? 6 : 0,
                                        y: 2
                                    )
                            }
                            .scaleEffect(isSelected ? 1.06 : 1.0, anchor: .bottom)

                            VStack(spacing: 2) {
                                Text(day.weekdayLetter)
                                    .font(.system(size: 10, weight: .semibold))
                                    .foregroundStyle(DesignColors.bentoSkySubtleInk)

                                Text(day.dayNumber)
                                    .font(.system(size: 11, weight: isSelected ? .bold : .medium))
                                    .monospacedDigit()
                                    .foregroundStyle(isSelected ? Color.white : DesignColors.bentoSkyInk)
                                    .frame(width: 22, height: 22)
                                    .background {
                                        if isSelected {
                                            Circle()
                                                .fill(DesignColors.bentoCobalt)
                                                .shadow(color: DesignColors.bentoCobalt.opacity(0.35), radius: 4, y: 1)
                                        }
                                    }
                            }
                        }
                        .contentShape(Rectangle())
                        .animation(.spring(response: 0.34, dampingFraction: 0.72), value: isSelected)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("\(day.fullDateLabel), \(ByteFormat.bytes(day.totalBytes)), \(day.fileCount) files")
                }
            }
        }
        .padding(.horizontal, DesignSpacing.lg)
        .padding(.vertical, DesignSpacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                .fill(DesignColors.bentoSkyGradient)
        )
        .overlay(
            RoundedRectangle(cornerRadius: DesignRadius.bento, style: .continuous)
                .strokeBorder(DesignColors.bentoSkyBorder, lineWidth: 1)
        )
        .shadow(color: Color.black.opacity(0.05), radius: 7, y: 2)
    }
}

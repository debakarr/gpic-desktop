import GPicCore
import SwiftUI

struct DiagnosticsView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(spacing: 0) {
            diagnosticsHeader
            Divider()

            if appState.isLoadingDoctor && appState.doctorResponse == nil {
                VStack(spacing: DesignSpacing.md) {
                    ProgressView()
                    Text("Running gpic doctor checks…")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let doctor = appState.doctorResponse {
                ScrollView {
                    VStack(alignment: .leading, spacing: DesignSpacing.md) {
                        summaryBar(doctor)

                        ForEach(doctor.checks) { check in
                            doctorCheckCard(check)
                        }
                    }
                    .padding(DesignSpacing.xl)
                }
            } else {
                ContentUnavailableView {
                    Label("Diagnostics Unavailable", systemImage: "stethoscope")
                        .font(DesignFont.title2)
                } description: {
                    Text("Run gpic doctor to inspect credentials, config permissions, resume cache health, and online Google Photos authentication.")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: 420)
                } actions: {
                    Button {
                        Task { await appState.refreshDoctor(online: false) }
                    } label: {
                        Label("Run Diagnostics", systemImage: "play.fill")
                    }
                    .buttonStyle(.borderedProminent)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .background(DesignColors.contentCanvas)
    }

    private var diagnosticsHeader: some View {
        HStack(spacing: DesignSpacing.md) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Diagnostics")
                    .font(DesignFont.title3)
                Text("Inspect local configuration, stored scopes, resume cache, and live authentication.")
                    .font(DesignFont.footnote)
                    .foregroundStyle(.secondary)
            }

            Spacer()

            if appState.isLoadingDoctor {
                ProgressView()
                    .controlSize(.small)
            }

            Button {
                copyDiagnosticsReport()
            } label: {
                Label("Copy Diagnostics", systemImage: "doc.on.doc")
            }
            .buttonStyle(.bordered)
            .disabled(appState.doctorResponse == nil)

            Button {
                Task { await appState.refreshDoctor(online: false) }
            } label: {
                Label("Refresh", systemImage: "arrow.clockwise")
            }
            .buttonStyle(.bordered)
            .disabled(appState.isLoadingDoctor)

            Button {
                Task { await appState.refreshDoctor(online: true) }
            } label: {
                Label("Run Online Check", systemImage: "network")
            }
            .buttonStyle(.borderedProminent)
            .disabled(appState.isLoadingDoctor)
        }
        .padding(.horizontal, DesignSpacing.xl)
        .padding(.vertical, DesignSpacing.md)
        .background(DesignColors.windowBackground.opacity(0.6))
    }

    private func summaryBar(_ doctor: DoctorResponse) -> some View {
        HStack(spacing: DesignSpacing.md) {
            StatusBadge(
                label: "\(doctor.summary.ok) Passed",
                tone: .success,
                icon: "checkmark.circle.fill",
                monospacedDigits: true
            )
            StatusBadge(
                label: "\(doctor.summary.warn) Warning\(doctor.summary.warn == 1 ? "" : "s")",
                tone: doctor.summary.warn > 0 ? .warning : .neutral,
                icon: "exclamationmark.triangle.fill",
                monospacedDigits: true
            )
            StatusBadge(
                label: "\(doctor.summary.error) Error\(doctor.summary.error == 1 ? "" : "s")",
                tone: doctor.summary.error > 0 ? .error : .neutral,
                icon: "xmark.octagon.fill",
                monospacedDigits: true
            )

            Spacer()

            StatusBadge(
                label: doctor.online ? "Online Probe Included" : "Offline Check",
                tone: doctor.online ? .info : .neutral,
                icon: doctor.online ? "network" : "internaldrive"
            )
        }
        .gpicCard(radius: DesignRadius.card, prominent: false, padding: DesignSpacing.md)
    }

    private func doctorCheckCard(_ check: DoctorCheck) -> some View {
        let tone = toneForCheck(check)
        let symbol = symbolForCheck(check)

        return HStack(alignment: .top, spacing: DesignSpacing.md) {
            Image(systemName: symbol)
                .font(.title3)
                .foregroundStyle(tone.tintColor)
                .padding(.top, 1)

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: DesignSpacing.sm) {
                    Text(humanCheckName(check.name))
                        .font(DesignFont.headline)

                    Text(check.name)
                        .font(DesignFont.monoCaption)
                        .foregroundStyle(.secondary)

                    Spacer()

                    StatusBadge(label: check.status.uppercased(), tone: tone)
                }

                Text(SecretRedactor.redact(check.message))
                    .font(DesignFont.body)
                    .foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)

                if let hint = check.hint, !hint.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    HStack(alignment: .top, spacing: 6) {
                        Image(systemName: "lightbulb.fill")
                            .font(.caption)
                            .foregroundStyle(.orange)
                            .padding(.top, 2)
                        Text(SecretRedactor.redact(hint))
                            .font(DesignFont.monoDetail)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(DesignSpacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                }
            }
        }
        .gpicCard(radius: DesignRadius.card, prominent: true, padding: DesignSpacing.md)
    }

    private func toneForCheck(_ check: DoctorCheck) -> StatusTone {
        if check.isOK { return .success }
        if check.isWarning { return .warning }
        return .error
    }

    private func symbolForCheck(_ check: DoctorCheck) -> String {
        if check.isOK { return "checkmark.circle.fill" }
        if check.isWarning { return "exclamationmark.triangle.fill" }
        return "xmark.octagon.fill"
    }

    private func humanCheckName(_ raw: String) -> String {
        raw.replacingOccurrences(of: "_", with: " ").capitalized
    }

    private func copyDiagnosticsReport() {
        guard let doctor = appState.doctorResponse else { return }
        var lines: [String] = [
            "GPic Diagnostics Report (gpic \(appState.cliVersion))",
            "Mode: \(doctor.online ? "online" : "offline")",
            "Summary: ok=\(doctor.summary.ok), warn=\(doctor.summary.warn), error=\(doctor.summary.error)",
            "",
        ]
        for check in doctor.checks {
            lines.append("[\(check.status.uppercased())] \(check.name): \(SecretRedactor.redact(check.message))")
            if let hint = check.hint, !hint.isEmpty {
                lines.append("  Hint: \(SecretRedactor.redact(hint))")
            }
        }
        appState.copyToPasteboard(lines.joined(separator: "\n"), toastMessage: "Copied redacted diagnostics report")
    }
}

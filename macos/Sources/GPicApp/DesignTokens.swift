import AppKit
import GPicCore
import SwiftUI

// MARK: - Spacing & Radii Tokens (macos/DESIGN.md)

enum DesignSpacing {
    static let xs: CGFloat = 4
    static let sm: CGFloat = 8
    static let md: CGFloat = 12
    static let lg: CGFloat = 16
    static let xl: CGFloat = 24
    static let xxl: CGFloat = 32
}

enum DesignRadius {
    static let control: CGFloat = 6
    static let card: CGFloat = 10
    static let panel: CGFloat = 14
}

// MARK: - Adaptive Semantic Colors

enum DesignColors {
    static let windowBackground = Color(nsColor: .windowBackgroundColor)
    static let contentCanvas = Color(nsColor: .textBackgroundColor)
    static let controlFill = Color(nsColor: .controlBackgroundColor)
    static let hairline = Color(nsColor: .separatorColor)
    static let tertiaryLabel = Color(nsColor: .tertiaryLabelColor)

    static let dangerFill = Color.red.opacity(0.10)
    static let dangerBorder = Color.red.opacity(0.32)

    static let brandIndigo = Color(red: 0.184, green: 0.180, blue: 0.478)
    static let brandSapphire = Color(red: 0.086, green: 0.490, blue: 0.733)
    static let brandEmerald = Color(red: 0.169, green: 0.753, blue: 0.624)

    static let brandGradient = LinearGradient(
        colors: [brandIndigo, brandSapphire, brandEmerald],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    static let brandProgressGradient = LinearGradient(
        colors: [brandSapphire, brandEmerald],
        startPoint: .leading,
        endPoint: .trailing
    )
}

// MARK: - Typography Helpers

enum DesignFont {
    static let largeTitle = Font.largeTitle.weight(.bold)
    static let title2 = Font.title2.weight(.semibold)
    static let title3 = Font.title3.weight(.semibold)
    static let headline = Font.headline
    static let body = Font.body
    static let callout = Font.callout
    static let subheadline = Font.subheadline.weight(.medium)
    static let footnote = Font.footnote
    static let caption = Font.caption.weight(.medium)
    static let monoDetail = Font.system(.footnote, design: .monospaced)
    static let monoCaption = Font.system(.caption, design: .monospaced)
}

// MARK: - Status Tone & Capsule Pill

enum StatusTone: Sendable, Equatable {
    case success
    case info
    case warning
    case error
    case neutral

    var tintColor: Color {
        switch self {
        case .success: return .green
        case .info: return .blue
        case .warning: return .orange
        case .error: return .red
        case .neutral: return .secondary
        }
    }

    var backgroundColor: Color {
        tintColor.opacity(0.12)
    }

    var borderColor: Color {
        tintColor.opacity(0.24)
    }
}

struct StatusBadge: View {
    let label: String
    let tone: StatusTone
    var icon: String? = nil
    var monospacedDigits: Bool = false

    var body: some View {
        HStack(spacing: DesignSpacing.xs) {
            if let icon {
                Image(systemName: icon)
                    .font(.caption.weight(.semibold))
                    .imageScale(.small)
            }
            Text(label)
                .font(.caption.weight(.semibold))
                .monospacedDigit(monospacedDigits)
                .lineLimit(1)
        }
        .foregroundStyle(tone.tintColor)
        .padding(.horizontal, DesignSpacing.sm)
        .padding(.vertical, 3)
        .background(tone.backgroundColor, in: Capsule())
        .overlay(
            Capsule()
                .strokeBorder(tone.borderColor, lineWidth: 1)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel(label)
    }
}

private extension View {
    @ViewBuilder
    func monospacedDigit(_ enabled: Bool) -> some View {
        if enabled {
            self.monospacedDigit()
        } else {
            self
        }
    }
}

// MARK: - Native Material Card Modifier

struct NativeMaterialCardModifier: ViewModifier {
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    let radius: CGFloat
    let prominent: Bool
    let padding: CGFloat

    func body(content: Content) -> some View {
        content
            .padding(padding)
            .background {
                if reduceTransparency {
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .fill(prominent ? DesignColors.windowBackground : DesignColors.controlFill)
                } else {
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .fill(prominent ? AnyShapeStyle(.regularMaterial) : AnyShapeStyle(.thinMaterial))
                }
            }
            .overlay(
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .strokeBorder(DesignColors.hairline, lineWidth: 1)
            )
    }
}

extension View {
    func gpicCard(
        radius: CGFloat = DesignRadius.card,
        prominent: Bool = true,
        padding: CGFloat = DesignSpacing.md
    ) -> some View {
        modifier(NativeMaterialCardModifier(radius: radius, prominent: prominent, padding: padding))
    }
}

// MARK: - Metric Tile

struct MetricTile: View {
    let title: String
    let value: String
    var subtitle: String? = nil
    var icon: String? = nil
    var tint: Color = .primary

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: DesignSpacing.xs) {
                if let icon {
                    Image(systemName: icon)
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                }
                Text(title)
                    .font(DesignFont.subheadline)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            Text(value)
                .font(.system(.title3, design: .default).weight(.semibold))
                .monospacedDigit()
                .foregroundStyle(tint)
                .lineLimit(1)
            if let subtitle, !subtitle.isEmpty {
                Text(subtitle)
                    .font(DesignFont.footnote)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(title): \(value)")
    }
}

// MARK: - Danger Callout Banner

struct DangerBanner: View {
    let title: String
    let message: String

    var body: some View {
        HStack(alignment: .top, spacing: DesignSpacing.sm) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.callout.weight(.semibold))
                .foregroundStyle(.red)
                .padding(.top, 1)

            VStack(alignment: .leading, spacing: 3) {
                Text(title)
                    .font(DesignFont.headline)
                    .foregroundStyle(.red)
                Text(message)
                    .font(DesignFont.footnote)
                    .foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(DesignSpacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: DesignRadius.card, style: .continuous)
                .fill(DesignColors.dangerFill)
        )
        .overlay(
            RoundedRectangle(cornerRadius: DesignRadius.card, style: .continuous)
                .strokeBorder(DesignColors.dangerBorder, lineWidth: 1)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(title). \(message)")
    }
}

// MARK: - Crisp Native Linear Progress Bar

struct GPicLinearProgressBar: View {
    let value: Double
    var tint: Color? = nil
    var height: CGFloat = 6

    private var clamped: Double {
        min(1.0, max(0.0, value.isFinite ? value : 0.0))
    }

    private var fillStyle: AnyShapeStyle {
        if let tint {
            return AnyShapeStyle(tint)
        }
        return AnyShapeStyle(DesignColors.brandProgressGradient)
    }

    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule()
                    .fill(DesignColors.hairline.opacity(0.65))
                Capsule()
                    .fill(fillStyle)
                    .frame(width: max(clamped > 0 ? height : 0, geo.size.width * clamped))
            }
        }
        .frame(height: height)
        .accessibilityValue("\(Int((clamped * 100.0).rounded())) percent")
    }
}

// MARK: - Canonical Error Code Recovery Hints

enum RecoveryHints {
    static func hint(for code: String?) -> String? {
        guard let raw = code?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !raw.isEmpty else {
            return nil
        }
        switch raw {
        case "auth_scope":
            return "Stored credential lacks the 'photos.native' scope. Capture a fresh 'photos.native' auth string via adb logcat and add it in Accounts."
        case "auth_invalid", "auth_expired":
            return "Authentication failed or expired. Run 'gpic doctor --online' or re-add your 'photos.native' credential in Accounts."
        case "rate_limited":
            return "Google Photos rate-limited requests (HTTP 429). Wait a moment, lower the thread count in the Plan Inspector, and retry failed items."
        case "upload_expired":
            return "Resumable upload session expired on the server. Retry failed files to open a fresh session."
        case "no_media_key":
            return "Upload finished without a returned media key. Retry once; if persistent, verify the file is a valid media container."
        case "media_rejected":
            return "Google Photos rejected this file format or corrupted container. Verify the media plays locally or convert before retrying."
        case "network_transient", "network_timeout", "network_error":
            return "Transient network failure. Check your internet or proxy configuration and click Retry Failed; completed chunks will resume automatically."
        case "file_missing", "path_missing":
            return "Source file no longer exists on disk. Confirm the external drive or folder is still mounted."
        case "file_unreadable", "path_unreadable":
            return "Permission denied reading this file. Check macOS Full Disk Access or folder permissions."
        case "unsupported_media", "unsupported_extension", "unsupported_file_type":
            return "File type is not supported by Google Photos upload."
        case "cancelled":
            return "Run was cancelled gracefully. Resume tokens were saved so retrying continues where uploads stopped."
        default:
            return "Inspect the error detail and run Diagnostics ('gpic doctor --online') if the issue repeats."
        }
    }
}

// MARK: - Timestamp Formatting

enum TimestampFormat {
    static func humanDateTime(_ isoString: String?) -> String {
        guard let raw = isoString?.trimmingCharacters(in: .whitespacesAndNewlines),
              !raw.isEmpty else {
            return "—"
        }
        guard let date = parseISO8601(raw) else {
            return raw
        }
        return date.formatted(date: .abbreviated, time: .shortened)
    }

    static func relativeOrShort(_ isoString: String?) -> String {
        guard let raw = isoString?.trimmingCharacters(in: .whitespacesAndNewlines),
              !raw.isEmpty else {
            return "Never"
        }
        guard let date = parseISO8601(raw) else {
            return raw
        }
        return date.formatted(date: .abbreviated, time: .shortened)
    }

    private static func parseISO8601(_ raw: String) -> Date? {
        let withFractional = ISO8601DateFormatter()
        withFractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = withFractional.date(from: raw) {
            return date
        }
        let standard = ISO8601DateFormatter()
        standard.formatOptions = [.withInternetDateTime]
        if let date = standard.date(from: raw) {
            return date
        }
        return nil
    }
}

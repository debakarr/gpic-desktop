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
    static let bento: CGFloat = 18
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

    // MARK: Mintday Pastel Bento Palette (Adaptive Light + Dark)

    private static func adaptive(light: NSColor, dark: NSColor) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
        })
    }

    private static func srgb(_ hex: UInt32, alpha: CGFloat = 1.0) -> NSColor {
        let r = CGFloat((hex >> 16) & 0xFF) / 255.0
        let g = CGFloat((hex >> 8) & 0xFF) / 255.0
        let b = CGFloat(hex & 0xFF) / 255.0
        return NSColor(srgbRed: r, green: g, blue: b, alpha: alpha)
    }

    // Sage-Mint Hero (#D7EBC0 -> #C7E5A4 light; #1B2A20 -> #15221A dark)
    static let bentoMintStart = adaptive(light: srgb(0xD7EBC0), dark: srgb(0x1B2A20))
    static let bentoMintEnd = adaptive(light: srgb(0xC7E5A4), dark: srgb(0x15221A))
    static let bentoMintBorder = adaptive(light: srgb(0x8EBA66, alpha: 0.48), dark: srgb(0x4C7D5A, alpha: 0.42))
    static let bentoMintInk = adaptive(light: srgb(0x14241E), dark: srgb(0xEAF5DE))
    static let bentoMintSubtleInk = adaptive(light: srgb(0x2F4C3A), dark: srgb(0x9EC2A8))
    static let bentoMintDivider = adaptive(light: srgb(0x14241E, alpha: 0.12), dark: srgb(0xEAF5DE, alpha: 0.14))
    static let bentoMintChipFill = adaptive(light: srgb(0xFFFFFF, alpha: 0.66), dark: srgb(0xFFFFFF, alpha: 0.10))
    static let bentoMintAccent = adaptive(light: srgb(0x1D6F4B), dark: srgb(0x88D99B))

    static let bentoMintGradient = LinearGradient(
        colors: [bentoMintStart, bentoMintEnd],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    // Sky-Blue Rhythm & Telemetry (#D6E8FC -> #E6F1FD light; #172434 -> #121D2B dark)
    static let bentoSkyStart = adaptive(light: srgb(0xD6E8FC), dark: srgb(0x172434))
    static let bentoSkyEnd = adaptive(light: srgb(0xE6F1FD), dark: srgb(0x121D2B))
    static let bentoSkyBorder = adaptive(light: srgb(0x8BB8EE, alpha: 0.50), dark: srgb(0x3B5E8C, alpha: 0.45))
    static let bentoCobalt = adaptive(light: srgb(0x3467C4), dark: srgb(0x6FA0E8))
    static let bentoSkyInk = adaptive(light: srgb(0x132642), dark: srgb(0xE4EFFC))
    static let bentoSkySubtleInk = adaptive(light: srgb(0x3D5B85), dark: srgb(0x98B5DB))
    static let bentoSkyBarTrack = adaptive(light: srgb(0xFFFFFF, alpha: 0.52), dark: srgb(0xFFFFFF, alpha: 0.08))
    static let bentoSkySelectedBar = adaptive(light: srgb(0xFFFFFF, alpha: 0.94), dark: srgb(0xE8F1FD, alpha: 0.95))

    static let bentoSkyGradient = LinearGradient(
        colors: [bentoSkyStart, bentoSkyEnd],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    // Warm-Peach Camera / External Drive (#F6DEC9 -> #FBECE0 light; #2C211A -> #221914 dark)
    static let bentoPeachStart = adaptive(light: srgb(0xF6DEC9), dark: srgb(0x2C211A))
    static let bentoPeachEnd = adaptive(light: srgb(0xFBECE0), dark: srgb(0x221914))
    static let bentoPeachBorder = adaptive(light: srgb(0xDCA97F, alpha: 0.52), dark: srgb(0x73503A, alpha: 0.45))
    static let bentoPeachInk = adaptive(light: srgb(0x3A2213), dark: srgb(0xF7E6D8))
    static let bentoPeachSubtleInk = adaptive(light: srgb(0x744B31), dark: srgb(0xD0A98F))
    static let bentoPeachAccent = adaptive(light: srgb(0xC26227), dark: srgb(0xF0A26B))
    static let bentoPeachChipFill = adaptive(light: srgb(0xFFFFFF, alpha: 0.68), dark: srgb(0xFFFFFF, alpha: 0.10))

    static let bentoPeachGradient = LinearGradient(
        colors: [bentoPeachStart, bentoPeachEnd],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    // Deep Forest Charcoal Primary CTA Pill (#14241E light; #CBE8A8 dark)
    static let bentoCtaFill = adaptive(light: srgb(0x14241E), dark: srgb(0xCBE8A8))
    static let bentoCtaForeground = adaptive(light: srgb(0xFFFFFF), dark: srgb(0x12211B))
    static let bentoCtaShadow = adaptive(light: srgb(0x14241E, alpha: 0.28), dark: srgb(0x000000, alpha: 0.40))

    // Gold / Mint Coin Accents for Transfer Particles
    static let bentoGold = adaptive(light: srgb(0xF2B22C), dark: srgb(0xF8C957))
    static let bentoCoinMint = adaptive(light: srgb(0x2EA66B), dark: srgb(0x7FE3A6))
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

    static func parseISO8601Date(_ isoString: String?) -> Date? {
        guard let raw = isoString?.trimmingCharacters(in: .whitespacesAndNewlines),
              !raw.isEmpty else {
            return nil
        }
        return parseISO8601(raw)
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

// MARK: - Bundled 2.5D Spot Art Loader

@MainActor
enum SpotArt {
    private static var cache: [String: NSImage] = [:]

    static func image(named name: String) -> NSImage? {
        if let cached = cache[name] {
            return cached
        }

        var candidateURLs: [URL] = []

        // 1. Bundled inside GPic.app/Contents/Resources/
        if let bundled = Bundle.main.url(forResource: name, withExtension: "png") {
            candidateURLs.append(bundled)
        }
        if let resourceURL = Bundle.main.resourceURL {
            candidateURLs.append(resourceURL.appendingPathComponent("\(name).png"))
        }

        // 2. Fallback relative to source tree for `swift run` / `ScreenshotExporter`
        let sourceDir = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // GPicApp
            .deletingLastPathComponent() // Sources
            .deletingLastPathComponent() // macos
        candidateURLs.append(sourceDir.appendingPathComponent("Resources/\(name).png"))

        // 3. Fallback relative to current working directory
        let cwd = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        candidateURLs.append(cwd.appendingPathComponent("macos/Resources/\(name).png"))
        candidateURLs.append(cwd.appendingPathComponent("Resources/\(name).png"))

        for url in candidateURLs {
            if FileManager.default.fileExists(atPath: url.path),
               let img = NSImage(contentsOf: url) {
                cache[name] = img
                return img
            }
        }
        return nil
    }
}

struct SpotArtView: View {
    let name: String
    var size: CGFloat = 56
    var fallbackSymbol: String = "photo.stack.fill"
    var fallbackTint: Color = DesignColors.bentoMintAccent

    var body: some View {
        if let nsImage = SpotArt.image(named: name) {
            Image(nsImage: nsImage)
                .resizable()
                .interpolation(.high)
                .aspectRatio(contentMode: .fit)
                .frame(width: size, height: size)
                .accessibilityHidden(true)
        } else {
            Image(systemName: fallbackSymbol)
                .font(.system(size: size * 0.5, weight: .semibold))
                .foregroundStyle(fallbackTint)
                .frame(width: size, height: size)
                .accessibilityHidden(true)
        }
    }
}

// MARK: - Mintday 10-Segment Spring Pill Meter

struct SegmentedPillMeter: View {
    let progress: Double
    var segments: Int = 10
    var activeColor: Color = DesignColors.bentoMintAccent
    var inactiveColor: Color = DesignColors.bentoMintDivider
    var height: CGFloat = 20
    var spacing: CGFloat = 4

    private var clamped: Double {
        min(1.0, max(0.0, progress.isFinite ? progress : 0.0))
    }

    var body: some View {
        let count = max(1, segments)
        HStack(spacing: spacing) {
            ForEach(0..<count, id: \.self) { index in
                let segmentStart = Double(index) / Double(count)
                let segmentWidth = 1.0 / Double(count)
                let fillFraction = min(1.0, max(0.0, (clamped - segmentStart) / segmentWidth))
                let isFilled = fillFraction > 0.01

                GeometryReader { geo in
                    ZStack(alignment: .bottom) {
                        Capsule(style: .continuous)
                            .fill(inactiveColor)

                        Capsule(style: .continuous)
                            .fill(activeColor)
                            .frame(height: max(isFilled ? 4 : 0, geo.size.height * fillFraction))
                            .opacity(isFilled ? 1.0 : 0.0)
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .scaleEffect(y: fillFraction >= 0.99 ? 1.0 : (isFilled ? 0.96 : 0.88), anchor: .bottom)
                    .animation(
                        .spring(response: 0.36, dampingFraction: 0.76)
                            .delay(Double(index) * 0.015),
                        value: fillFraction
                    )
                }
            }
        }
        .frame(height: height)
        .accessibilityValue("\(Int((clamped * 100.0).rounded())) percent")
    }
}

// MARK: - Flying Transfer Particles (Source -> Cloud Vault Arc)

struct FlyingTransferParticles: View {
    let isActive: Bool
    var staticPhase: Double? = nil

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        if !isActive {
            EmptyView()
        } else if let staticPhase {
            particleCanvas(time: staticPhase)
        } else if reduceMotion {
            particleCanvas(time: 0.45)
        } else {
            TimelineView(.animation(minimumInterval: 1.0 / 60.0)) { timeline in
                let t = timeline.date.timeIntervalSinceReferenceDate
                particleCanvas(time: t)
            }
        }
    }

    private func particleCanvas(time: Double) -> some View {
        Canvas { context, size in
            guard size.width > 40, size.height > 20 else { return }

            let startX = size.width * 0.16
            let endX = size.width * 0.88
            let baseY = size.height * 0.62

            // Draw subtle dashed arc guide
            var guide = Path()
            guide.move(to: CGPoint(x: startX, y: baseY))
            guide.addQuadCurve(
                to: CGPoint(x: endX, y: size.height * 0.42),
                control: CGPoint(x: (startX + endX) * 0.52, y: size.height * 0.08)
            )
            context.stroke(
                guide,
                with: .color(DesignColors.bentoMintAccent.opacity(0.16)),
                style: StrokeStyle(lineWidth: 1.25, lineCap: .round, dash: [3, 5])
            )

            // 7 staggered gold & mint photo coins arcing to the vault
            let particleCount = 7
            for idx in 0..<particleCount {
                let speed = 0.34 + Double(idx % 3) * 0.045
                let offset = Double(idx) / Double(particleCount)
                let rawPhase = (time * speed + offset).truncatingRemainder(dividingBy: 1.0)
                let p = rawPhase < 0 ? rawPhase + 1.0 : rawPhase

                // Ease-in-out curve along quadratic Bezier
                let eased = p * p * (3.0 - 2.0 * p)
                let oneMinus = 1.0 - eased

                let arcLift = size.height * (0.06 + Double(idx % 3) * 0.09)
                let p0 = CGPoint(x: startX, y: baseY + CGFloat(idx % 2 == 0 ? 4 : -4))
                let p1 = CGPoint(x: (startX + endX) * 0.52, y: arcLift)
                let p2 = CGPoint(x: endX, y: size.height * 0.42)

                let x = oneMinus * oneMinus * p0.x
                    + 2 * oneMinus * eased * p1.x
                    + eased * eased * p2.x
                let y = oneMinus * oneMinus * p0.y
                    + 2 * oneMinus * eased * p1.y
                    + eased * eased * p2.y

                // Smooth fade in & fade out as coin lands in vault
                let alpha = sin(p * .pi)
                let radius: CGFloat = idx.isMultiple(of: 2) ? 4.2 : 3.4
                let coinColor = idx.isMultiple(of: 2) ? DesignColors.bentoGold : DesignColors.bentoCoinMint

                let coinRect = CGRect(
                    x: x - radius,
                    y: y - radius,
                    width: radius * 2,
                    height: radius * 2
                )

                // Soft glow halo
                let haloRect = coinRect.insetBy(dx: -2.5, dy: -2.5)
                context.fill(
                    Path(ellipseIn: haloRect),
                    with: .color(coinColor.opacity(alpha * 0.25))
                )

                // Solid coin body
                context.fill(
                    Path(ellipseIn: coinRect),
                    with: .color(coinColor.opacity(alpha * 0.92))
                )

                // Crisp specular highlight
                let specRect = CGRect(
                    x: x - radius * 0.45,
                    y: y - radius * 0.45,
                    width: radius * 0.7,
                    height: radius * 0.7
                )
                context.fill(
                    Path(ellipseIn: specRect),
                    with: .color(Color.white.opacity(alpha * 0.65))
                )
            }
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

---
name: GPic for macOS Design System
version: 1.0.0
platform: macOS
min_os: "14.0"
target_aesthetic: "Native Apple Photography Utility (macOS Sonoma / Sequoia / Tahoe 27 Liquid Glass)"
inspiration:
  - Apple Human Interface Guidelines (macOS)
  - Photos.app
  - Finder
  - Activity Monitor
tokens:
  colors:
    accent:
      action:
        light: "#0066CC"
        dark: "#2997FF"
        swiftui: "Color.accentColor"
      actionHover:
        light: "#0055B3"
        dark: "#47A7FF"
    status:
      success:
        light: "#1F8A3A"
        dark: "#30D158"
        swiftui: "Color.green"
      warning:
        light: "#B85D00"
        dark: "#FF9F0A"
        swiftui: "Color.orange"
      error:
        light: "#C92A2A"
        dark: "#FF453A"
        swiftui: "Color.red"
      info:
        light: "#0066CC"
        dark: "#64D2FF"
        swiftui: "Color.blue"
      neutral:
        light: "#6E6E73"
        dark: "#98989D"
        swiftui: "Color.secondary"
    surfaces:
      windowBackground:
        light: "#F5F5F7"
        dark: "#1E1E1E"
        appkit: "NSColor.windowBackgroundColor"
      contentCanvas:
        light: "#FFFFFF"
        dark: "#161618"
        appkit: "NSColor.textBackgroundColor"
      controlFill:
        light: "#ECECEF"
        dark: "#2C2C2E"
        appkit: "NSColor.controlBackgroundColor"
      sidebarMaterial: ".sidebar / NSVisualEffectView.Material.sidebar"
      inspectorMaterial: ".regularMaterial"
      overlayMaterial: ".thinMaterial"
      hairlineSeparator:
        light: "rgba(0, 0, 0, 0.10)"
        dark: "rgba(255, 255, 255, 0.12)"
        appkit: "NSColor.separatorColor"
      dangerCalloutFill:
        light: "rgba(201, 42, 42, 0.08)"
        dark: "rgba(255, 69, 58, 0.14)"
      dangerCalloutBorder:
        light: "rgba(201, 42, 42, 0.28)"
        dark: "rgba(255, 69, 58, 0.36)"
    text:
      primary:
        light: "#1D1D1F"
        dark: "#F5F5F7"
        swiftui: "Color.primary"
      secondary:
        light: "#515154"
        dark: "#A1A1A6"
        swiftui: "Color.secondary"
      tertiary:
        light: "#86868B"
        dark: "#6E6E73"
        appkit: "NSColor.tertiaryLabelColor"
  typography:
    families:
      display: "SF Pro Display"
      body: "SF Pro Text"
      mono: "SF Mono"
    numeric_policy: "mandatory .monospacedDigit() on all sizes, speeds, ETAs, percentages, and counters"
    scale:
      largeTitle: { size: 26, weight: "bold", tracking: -0.3 }
      title2: { size: 17, weight: "semibold", tracking: -0.2 }
      title3: { size: 15, weight: "semibold", tracking: -0.1 }
      headline: { size: 13, weight: "semibold", tracking: 0.0 }
      body: { size: 13, weight: "regular", tracking: 0.0 }
      callout: { size: 12, weight: "regular", tracking: 0.0 }
      subheadline: { size: 11, weight: "medium", tracking: 0.0 }
      footnote: { size: 11, weight: "regular", tracking: 0.0 }
      caption: { size: 10, weight: "medium", tracking: 0.1 }
      monoDetail: { size: 11, weight: "regular", design: "monospaced" }
  spacing:
    unit: 4
    scale:
      xs: 4
      sm: 8
      md: 12
      lg: 16
      xl: 24
      xxl: 32
  radii:
    control: 6
    card: 10
    panel: 14
    pill: 9999
  borders:
    hairline: 1
    focusRing: 3
  window:
    minWidth: 920
    minHeight: 600
    defaultWidth: 1160
    defaultHeight: 740
    sidebar:
      minWidth: 210
      idealWidth: 230
      maxWidth: 260
    inspector:
      minWidth: 280
      idealWidth: 304
      maxWidth: 340
  motion:
    stateTransitionMs: 180
    progressUpdateHz: 10
    respectReduceMotion: true
    respectReduceTransparency: true
---

# GPic for macOS — Design System & HIG Specification

## 1. Design Philosophy

**Photography-first native macOS utility.** GPic's interface is quiet, structured chrome that recedes completely behind user photographs, video frames, and live transfer telemetry. Every surface obeys Apple Human Interface Guidelines for macOS 14+ and adopts macOS Tahoe / 27 Liquid Glass vibrancy automatically through standard SwiftUI and AppKit materials.

### Core Principles

1. **Content & Telemetry First:** Thumbnails, transfer progress, and verification outcomes carry the visual weight. Chrome uses translucent `.sidebar`, `.regularMaterial`, `.thinMaterial`, and `1px` `NSColor.separatorColor` hairlines rather than heavy cards, custom gradients, or drop shadows.
2. **Zero Web / Electron Artifacts:** Use native `NavigationSplitView`, unified titlebar toolbars, `.inspector(isPresented:)`, `Table`, `Settings`, `MenuBarExtra`, `QuickLook`, and system SF Symbols. Never invent custom window controls, floating toast stacks, or neon accent glow.
3. **Calm Precision Under Load:** All byte counts, transfer rates, ETAs, percentages, and file counters use `.monospacedDigit()` so live telemetry updates smoothly without horizontal layout jitter.
4. **Safety by Construction:** Destructive operations (Safe Delete after verified upload, removing stored credentials) are clearly isolated with red danger callouts and explicit confirmation dialogs whose default-focused button is always the safe choice (`Keep Files` or `Cancel`). Secrets (`Token`, `androidId`, `Bearer`, proxy credentials) are never displayed, logged, or passed on command lines.

---

## 2. Color System

All colors are semantic and adapt automatically across Light Mode, Dark Mode, Increase Contrast, and Liquid Glass vibrancy.

| Token | Light Mode | Dark Mode | SwiftUI / AppKit Mapping | Usage |
| --- | --- | --- | --- | --- |
| `accent.action` | `#0066CC` | `#2997FF` | `Color.accentColor` | Primary CTAs (`Start Upload`), active progress fill, selected links |
| `status.success` | `#1F8A3A` | `#30D158` | `Color.green` | Uploaded badge, `photos.native` valid pill, Doctor `ok` |
| `status.warning` | `#B85D00` | `#FF9F0A` | `Color.orange` | Skipped/deduped pill, Cancelled state, Doctor `warn`, scan issues |
| `status.error` | `#C92A2A` | `#FF453A` | `Color.red` | Failed transfer pill, `userinfo.profile` error, Safe Delete danger callout |
| `status.info` | `#0066CC` | `#64D2FF` | `Color.blue` | Active stages (`Hashing`, `Checking`, `Resuming`, `Committing`) |
| `surface.window` | `#F5F5F7` | `#1E1E1E` | `Color(nsColor: .windowBackgroundColor)` | Primary window backdrop |
| `surface.canvas` | `#FFFFFF` | `#161618` | `Color(nsColor: .textBackgroundColor)` | Queue grid/list backdrop, detail panes |
| `surface.control` | `#ECECEF` | `#2C2C2E` | `Color(nsColor: .controlBackgroundColor)` | Filter chip fill, metadata containers |
| `surface.hairline` | `rgba(0,0,0,0.10)` | `rgba(255,255,255,0.12)` | `Color(nsColor: .separatorColor)` | `1px` dividers between panes, rows, and callouts |
| `danger.fill` | `rgba(201,42,42,0.08)` | `rgba(255,69,58,0.14)` | `Color.red.opacity(0.10)` | Safe Delete callout background |
| `danger.border` | `rgba(201,42,42,0.28)` | `rgba(255,69,58,0.36)` | `Color.red.opacity(0.32)` | `1px` Safe Delete callout border |

### Semantic Status Pills

Status pills use capsule geometry (`9999pt` radius), `caption` semibold text, `12%` tinted background fill, and `1px` `22%` tinted hairline border—never solid saturated rectangles that overpower photo thumbnails.

- **Uploaded / Valid:** Green tint + `checkmark.circle.fill`
- **Active (Hashing / Uploading / Resuming / Committing):** Blue tint + `arrow.up.circle.fill`
- **Skipped / Duplicate / Warning:** Orange tint + `arrow.triangle.2.circlepath` or `exclamationmark.triangle.fill`
- **Failed / Invalid Scope / Danger:** Red tint + `xmark.octagon.fill` or `exclamationmark.shield.fill`
- **Cancelled / Pending:** Secondary neutral tint + `slash.circle` or `clock`

---

## 3. Typography & Tabular Telemetry

GPic uses macOS system typography exclusively (`SF Pro Display`, `SF Pro Text`, and `SF Mono`) through SwiftUI semantic text styles so Dynamic Type and optical sizing work automatically.

| Role | SwiftUI Font | Weight | Usage |
| --- | --- | --- | --- |
| Section Header | `.title2` | Semibold | Empty-state titles, sheet titles |
| Pane Header | `.title3` | Semibold | History detail header, Diagnostics banner |
| Row Primary / Group Title | `.headline` | Semibold | File names, Inspector group headers, Account emails |
| Standard UI Copy | `.body` | Regular | Settings descriptions, confirmation body text |
| Secondary Detail | `.callout` / `.subheadline` | Regular / Medium | File paths, folder counts, recovery hints |
| Metadata & Pills | `.footnote` / `.caption` | Medium | Status badges, timestamps, dimension labels |
| Telemetry Figures | Any style + `.monospacedDigit()` | Regular / Semibold | **Mandatory** on every byte size, speed (`MB/s`), ETA (`1m 20s`), percentage (`64.2%`), and counter (`18 / 42`) |
| Technical Identifiers | `.system(.footnote, design: .monospaced)` | Regular | File paths, media keys, error codes (`auth_scope`), CLI hints |

---

## 4. Spacing, Radii & Window Geometry

### Spacing Scale (4pt Base Grid)

| Token | Value | Common Application |
| --- | --- | --- |
| `xs` | `4pt` | Tight icon-to-label spacing, stacked metadata lines |
| `sm` | `8pt` | Inner pill padding, row element gaps, grid gutter |
| `md` | `12pt` | Card internal padding, form row spacing, section gaps |
| `lg` | `16pt` | Pane padding, inspector group margins, modal body padding |
| `xl` | `24pt` | Empty state spacing, major section separation |
| `xxl` | `32pt` | Drop canvas breathing room |

### Corner Radii

| Token | Value | Application |
| --- | --- | --- |
| `control` | `6pt` | Thumbnail tiles, inline buttons, small error disclosures |
| `card` | `10pt` | Callout banners, summary telemetry bar, drop zone container |
| `panel` | `14pt` | Modal sheets, empty-state canvas frame |
| `pill` | `Capsule` | Status pills, filter chips, sidebar count badges |

### Window Geometry

- **Minimum Size:** `920 × 600 pt`
- **Default Launch Size:** `1160 × 740 pt` (persisted via macOS window frame restoration)
- **Sidebar Column:** `min 210 pt`, `ideal 230 pt`, `max 260 pt`
- **Plan Inspector:** `min 280 pt`, `ideal 304 pt`, `max 340 pt` (collapsible with `⌥⌘I`)
- **Dividers:** Always `1px` hairline (`Divider()` / `NSColor.separatorColor`), never thicker borders or drop shadows.

---

## 5. Component Specifications

### 5.1 Sidebar (`NavigationSplitView`)

- Uses native `.listStyle(.sidebar)` over translucent sidebar vibrancy.
- Two grouped sections:
  - **Workspace:**
    - `Queue` (`photo.on.rectangle.angled`) — badge shows queued file count (`.monospacedDigit()`).
    - `Transfers` (`arrow.up.circle`) — shows compact live progress indicator when running, or failed count badge if run ended with errors.
    - `History` (`clock.arrow.circlepath`) — recent run count.
  - **System:**
    - `Accounts` (`person.crop.circle`) — warning dot if no valid `photos.native` account is active.
    - `Diagnostics` (`stethoscope`) — error/warn dot from latest `gpic doctor` check.
- **Sidebar Footer:** Compact `.thinMaterial` active account summary pill showing active email + `photos.native` status dot; clicking opens Account switcher or Accounts view.

### 5.2 Unified Titlebar Toolbar & Search

- Uses `.windowToolbarStyle(.unified)` with clean grouped toolbar items:
  - **Leading / Principal:** View-specific controls (e.g., Grid/List segmented picker in Queue, Filter scope in Transfers).
  - **Search:** Native `.searchable(text:placement: .toolbar)` filtering queued filenames, transfer paths, or history entries.
  - **Trailing Actions:**
    - `Add Files…` (`plus`, `⌘O`) and `Add Folder…` (`folder.badge.plus`, `⌘⇧O`).
    - Primary bordered-prominent CTA: `Start Upload` (`arrow.up.circle.fill`, `⌘⏎`) when idle and queue non-empty; transforms into `Cancel` (`stop.circle.fill`, `⌘.`) while running.
    - Inspector toggle (`sidebar.trailing`, `⌥⌘I`).

### 5.3 Queue Drop Canvas, Thumbnail Grid/List & Quick Look

- **Empty State:** Centered drop canvas inside a `14pt` rounded dashed hairline frame (`1px` dashed `separatorColor`, subtle accent tint when drag hovers). Displays `photo.stack` SF Symbol, terse prompt ("Drop photos, videos, or folders here"), and primary `Add Files…` / `Add Folder…` buttons.
- **Drag & Drop:** Accepts files and folders anywhere on the Queue canvas and via Dock icon drop (`onOpenURL`). Automatically triggers dry-run planning (`gpic upload --dry-run --json`) to resolve supported files, byte totals, and scan issues.
- **Thumbnail Grid:** Adaptive `LazyVGrid` (`128pt–164pt` square tiles, `6pt` radius, `1px` subtle border). Loaded asynchronously by `ThumbnailLoader` (`CGImageSource` for photos with EXIF transform, `AVAssetImageGenerator` for videos). RAW files (`DNG`, `CR3`, `ARW`, `NEF`, etc.) display a crisp neutral tile with `camera.aperture` SF Symbol and uppercase extension badge. Videos display a bottom-trailing `film` pill.
- **List / Table Mode:** Native SwiftUI `Table` with columns: Thumbnail + Name, Size (`.monospacedDigit()`, right-aligned), Target Album, Path, and Remove action.
- **Quick Look:** Pressing `Space` on any selected item opens native macOS Quick Look (`QLPreviewPanel`) without leaving the window.
- **Scan Issues Banner:** If `dry-run` reports missing, unreadable, or unsupported files, displays an inline collapsible orange warning bar showing issue count and expandable path details.

### 5.4 Plan Inspector

- Presented via native `.inspector(isPresented:)` on the Queue workspace (toggle `⌥⌘I`).
- **Plan Summary Card:** Dry-run totals (runnable file count, total bytes, resolved threads, target account, estimated album groupings) with `.monospacedDigit()`.
- **Controls (Form-grouped):**
  - **Account:** Picker of stored accounts (flags invalid scope inline).
  - **Quality:** Segmented picker — `Original` (Pixel XL), `Saver` (Pixel 2), `Quota` (Pixel 8).
  - **Albums:** Picker — `None`, `Auto (Folders)`, `Custom` (reveals album name `TextField`).
  - **Concurrency:** `Auto` toggle + Stepper/Slider `1–32` threads (`.monospacedDigit()`).
  - **Scan & Order:** `Include Subfolders` (`-r`), `Largest Files First` (`--sort-size`), `Force Re-upload` (`-f`).
  - **Safe Delete (`-d`):** Toggle labeled `Delete local files after verification`.
    - When enabled, renders an inline **Red Danger Callout** (`danger.fill`, `1px` `danger.border`, `exclamationmark.triangle.fill`): explains that local files are deleted **only** after a verified commit or exact SHA-1 match AND unchanged size/mtime check. Starting an upload with Safe Delete enabled ALWAYS requires an explicit confirmation modal whose default-focused button is `Keep Files`.

### 5.5 Transfers View

- **Top Telemetry Bar (`.regularMaterial`, `10pt` radius, `1px` hairline):**
  - Byte-weighted linear `ProgressView` (`transferredBytes / totalBytes`), percentage (`.monospacedDigit()`).
  - Three aligned tabular metrics: **Speed** (5-second rolling average of newly transferred bytes only, excluding skipped/resumed offsets), **ETA** (`1m 20s` or `—`), **Progress** (`18 / 42 files · 1.24 GB / 3.10 GB`).
  - Graceful Cancel (`⌘.`, sends `SIGINT` to flush resume cache) and `Retry Failed` (`⌘R`) once completed with errors.
- **Filter Chips Row:** Capsule chips with live counts (`.monospacedDigit()`): `All`, `Active`, `Uploaded`, `Skipped`, `Failed`, `Cancelled`.
- **Transfer Rows:** Each row shows `32×32` thumbnail, file name, status pill (`Hashing`, `Checking`, `Resuming`, `Uploading`, `Committing`, `Uploaded`, `Skipped`, `Failed`, `Cancelled`), per-file progress bar + bytes when active, and deleted verification tag (`trash.slash` / `checkmark.seal`) when Safe Delete acted.
- **Error Detail & Recovery Hint:** Failed rows expand inline to display redacted `error_code`, concise error message, and actionable recovery hint (e.g., `auth_scope` -> capture `photos.native`, `rate_limited` -> reduce threads).

### 5.6 History Split View

- Native two-pane split (`HSplitView` or `NavigationSplitView` detail):
  - **Left Pane (Run List):** Reverse-chronological entries from `gpic history --json`. Each row displays formatted timestamp, status pill (`completed`, `completed_with_errors`, `cancelled`), account email, and compact `uploaded / skipped / failed` tabular counters.
  - **Right Pane (Run Detail):** Summary metrics grid (total files, uploaded, skipped, failed, cancelled, deleted, total bytes, elapsed duration), scanned roots list (with Reveal in Finder action), and failed paths list with one-click **`Queue Failed Files`** button to retry directly in Queue.

### 5.7 Accounts Sheet & Add Account Flow

- **Accounts List:** Shows each stored account from `gpic creds list --json` with active star/checkmark, email, token-present indicator, compact service pill (`photos.native` green vs `userinfo.profile` red), and last-used timestamp.
- **Actions:** `Set Active`, `Remove…` (confirmation dialog with default focus on `Cancel`), `Add Account…`.
- **Add Account Sheet (`460pt` width):**
  - Step-by-step terse capture instruction (`adb logcat | grep photos.native`).
  - `SecureField` (or masked input) for pasting the auth string — never renders token in plain text.
  - **Live Inline Validation (`AuthLineValidator`):** Immediately previews extracted `Email`, `androidId` present check, `Token` present check, and `service` validation (`photos.native` green check vs `userinfo.profile` explicit red error). Never exposes token or `androidId` values.
  - Submit button enabled only when `AuthLineValidator` passes; pipes credential strictly via stdin (`gpic creds add --stdin`).

### 5.8 Diagnostics View (`gpic doctor`)

- Header bar with `Run Offline Check` and `Probe Online Auth` (`--online`) buttons plus `Copy Redacted Report`.
- Displays check summary pills (`ok`, `warn`, `error`, `.monospacedDigit()`).
- Structured list of every check (`config_file`, `config_permissions`, `accounts`, `resume_cache`, `tui_dependency`, `online_auth`) with SF Symbol status icon, message, and monospaced hint block when present.

### 5.9 Native Settings (`⌘,`)

- Standard macOS `Settings` scene (`TabView` with icon tabs, `480–540pt` width):
  1. **Defaults:** Syncs directly with `gpic config show --json` and `gpic config set`: default account, threads (`0 = Auto`), recursive, quality, proxy URL (masked display if containing credentials), default delete policy.
  2. **CLI & Runtime:** Displays resolved `gpic` executable path and version, optional custom executable override picker, config/cache/history paths with Reveal in Finder buttons.

### 5.10 Menu Bar Extra (`MenuBarExtra`)

- Monochrome template SF Symbol in menu bar (`photo.on.rectangle.angled`, switches to `arrow.up.circle` while uploading).
- Popover shows current status (active account or live byte-weighted progress + speed + ETA), `Open GPic`, `Add Files…`, and `Cancel Upload` when running.

---

## 6. Keyboard Shortcuts

| Shortcut | Action | Scope |
| --- | --- | --- |
| `⌘O` | Add Files… | Global |
| `⌘⇧O` | Add Folder… | Global |
| `⌘⏎` | Start Upload (opens confirmation if Safe Delete enabled) | Queue / Global |
| `⌘.` | Cancel Running Upload (graceful `SIGINT`) | Transfers / Global |
| `⌘R` | Refresh current view / Retry Failed files | Active View |
| `⌥⌘I` | Toggle Plan Inspector | Queue |
| `⌘1` | Switch to Queue | Global |
| `⌘2` | Switch to Transfers | Global |
| `⌘3` | Switch to History | Global |
| `⌘4` | Switch to Accounts | Global |
| `⌘5` | Switch to Diagnostics | Global |
| `⌘,` | Open Native Settings | Global |
| `Space` | Quick Look selected media item | Queue / Transfers |
| `⌫` | Remove selected item(s) from Queue | Queue |

---

## 7. Accessibility & Safety Defaults

- **VoiceOver:** Every icon-only button, thumbnail tile, status pill, and progress bar provides explicit `.accessibilityLabel` and `.accessibilityValue` (e.g., `"IMG_2048.HEIC, 4.2 MB, Uploading 62 percent"`).
- **Keyboard Focus:** Full macOS keyboard navigation (`Tab` / arrow keys) with native system FocusRing; never suppress `.focusEffectDisabled()` on interactive controls.
- **Reduce Transparency:** Respect `@Environment(\.accessibilityReduceTransparency)`; fall back from `.regularMaterial` / `.thinMaterial` to opaque `NSColor.windowBackgroundColor` / `NSColor.controlBackgroundColor`.
- **Reduce Motion:** Respect `@Environment(\.accessibilityReduceMotion)`; replace spring/slide transitions with instant state swaps or subtle opacity crossfades, and halt decorative spinner motion where appropriate.
- **Safe Confirmation Defaults:**
  - Safe Delete confirmation modal: **`Keep Files`** (or **`Cancel`**) is `.keyboardShortcut(.defaultAction)`. The destructive **`Upload & Delete Verified`** button uses `.destructive` role and is NEVER bound to `Return`.
  - Remove Account confirmation modal: **`Cancel`** is default-focused; **`Remove`** uses `.destructive` role.

---

## 8. Strict Do / Don't Rules

### Do
- Use SwiftUI native materials (`.sidebar`, `.regularMaterial`, `.thinMaterial`) and `1px` `NSColor.separatorColor` dividers.
- Apply `.monospacedDigit()` to every numeric telemetry string (bytes, speeds, ETAs, percentages, counts).
- Pass credentials exclusively via stdin (`gpic creds add --stdin`) and pass all surfaced logs/errors through `SecretRedactor`.
- Keep all CLI invocations asynchronous and non-blocking off `@MainActor`.
- Send `SIGINT` on cancel so `gpic` flushes resume state and emits `run_end`.

### Don't
- Never use custom neon gradients, glowing buttons, dark-only hardcoded colors, or heavy drop shadows on chrome.
- Never display, copy, log, or pass `Token`, `androidId`, `Bearer` tokens, or proxy passwords in CLI arguments or UI text.
- Never let proportional numerals jump horizontally during live transfer updates.
- Never bind a destructive confirmation action (`Delete`, `Remove`) to the `Return` key.
- Never decode full-resolution photos or RAW files on `@MainActor` or without bounded cache cost limits.

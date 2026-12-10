#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MACOS_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_ROOT="$(cd "$MACOS_DIR/.." && pwd)"

if [[ -z "${DEVELOPER_DIR:-}" && -d "/Applications/Xcode.app/Contents/Developer" ]]; then
  export DEVELOPER_DIR="/Applications/Xcode.app/Contents/Developer"
fi

APP_NAME="GPic"
BUNDLE_ID="com.gpic.desktop"
APP_VERSION="0.4.0"
BUILD_ROOT="$MACOS_DIR/build"
APP_DIR="$BUILD_ROOT/${APP_NAME}.app"
CONTENTS_DIR="$APP_DIR/Contents"
MACOS_BIN_DIR="$CONTENTS_DIR/MacOS"
RESOURCES_DIR="$CONTENTS_DIR/Resources"

echo "==> Building release binary via SwiftPM..."
# SwiftPM's swiftc -> clang --sysroot link step omits SDKSettings.json and stamps
# LC_BUILD_VERSION.sdk = 14.0, which triggers a macOS 26/27 AppKit legacy ScrollView
# clip-view double-offset bug in .inspector (shifting checkbox hit targets by ~52pt
# and swallowing clicks on the first segment of segmented Pickers). Pass the active
# macOS SDK version explicitly to ld while keeping deployment target 14.0.
SDK_VERSION="$(xcrun --sdk macosx --show-sdk-version 2>/dev/null || true)"
SWIFT_LINKER_ARGS=()
if [[ -n "$SDK_VERSION" ]]; then
  echo "==> Linking with macOS SDK ${SDK_VERSION} (deployment target 14.0)..."
  SWIFT_LINKER_ARGS=(-Xlinker -platform_version -Xlinker macos -Xlinker 14.0 -Xlinker "$SDK_VERSION")
fi
swift build -c release "${SWIFT_LINKER_ARGS[@]}" --package-path "$MACOS_DIR"

BIN_DIR="$(swift build -c release "${SWIFT_LINKER_ARGS[@]}" --show-bin-path --package-path "$MACOS_DIR")"
BIN_PATH="$BIN_DIR/$APP_NAME"
if [[ ! -x "$BIN_PATH" ]]; then
  echo "Error: built binary not found at $BIN_PATH" >&2
  exit 1
fi

echo "==> Assembling ${APP_DIR}..."
rm -rf "$APP_DIR"
mkdir -p "$MACOS_BIN_DIR" "$RESOURCES_DIR"
cp "$BIN_PATH" "$MACOS_BIN_DIR/$APP_NAME"
chmod +x "$MACOS_BIN_DIR/$APP_NAME"

# Generate GPic.icns from docs/images/gpic-icon.svg if possible
ICON_SVG="$REPO_ROOT/docs/images/gpic-icon.svg"
ICON_ICNS="$RESOURCES_DIR/${APP_NAME}.icns"

generate_icns() {
  local svg_path="$1"
  local out_icns="$2"

  if [[ ! -f "$svg_path" ]]; then
    echo "Warning: $svg_path not found; skipping .icns generation."
    return 0
  fi

  local work_dir
  work_dir="$(mktemp -d)"
  trap 'rm -rf "$work_dir"' RETURN

  local base_png=""
  if command -v qlmanage >/dev/null 2>&1; then
    if qlmanage -t -s 1024 -o "$work_dir" "$svg_path" >/dev/null 2>&1; then
      local candidate="$work_dir/$(basename "$svg_path").png"
      if [[ -f "$candidate" ]]; then
        base_png="$candidate"
      fi
    fi
  fi

  if [[ -z "$base_png" ]] && command -v rsvg-convert >/dev/null 2>&1; then
    if rsvg-convert -w 1024 -h 1024 "$svg_path" -o "$work_dir/icon_1024.png" >/dev/null 2>&1; then
      base_png="$work_dir/icon_1024.png"
    fi
  fi

  if [[ -z "$base_png" ]]; then
    echo "Warning: Could not rasterize $svg_path (qlmanage/rsvg-convert unavailable); skipping .icns generation."
    return 0
  fi

  if ! command -v sips >/dev/null 2>&1 || ! command -v iconutil >/dev/null 2>&1; then
    echo "Warning: sips/iconutil unavailable; skipping .icns generation."
    return 0
  fi

  local iconset="$work_dir/${APP_NAME}.iconset"
  mkdir -p "$iconset"

  sips -z 16 16     "$base_png" --out "$iconset/icon_16x16.png"      >/dev/null
  sips -z 32 32     "$base_png" --out "$iconset/icon_16x16@2x.png"   >/dev/null
  sips -z 32 32     "$base_png" --out "$iconset/icon_32x32.png"      >/dev/null
  sips -z 64 64     "$base_png" --out "$iconset/icon_32x32@2x.png"   >/dev/null
  sips -z 128 128   "$base_png" --out "$iconset/icon_128x128.png"    >/dev/null
  sips -z 256 256   "$base_png" --out "$iconset/icon_128x128@2x.png" >/dev/null
  sips -z 256 256   "$base_png" --out "$iconset/icon_256x256.png"    >/dev/null
  sips -z 512 512   "$base_png" --out "$iconset/icon_256x256@2x.png" >/dev/null
  sips -z 512 512   "$base_png" --out "$iconset/icon_512x512.png"    >/dev/null
  sips -z 1024 1024 "$base_png" --out "$iconset/icon_512x512@2x.png" >/dev/null

  iconutil -c icns "$iconset" -o "$out_icns"
  echo "==> Generated icon bundle at $out_icns"
}

generate_icns "$ICON_SVG" "$ICON_ICNS"

cat > "$CONTENTS_DIR/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleExecutable</key>
    <string>${APP_NAME}</string>
    <key>CFBundleIconFile</key>
    <string>${APP_NAME}</string>
    <key>CFBundleIdentifier</key>
    <string>${BUNDLE_ID}</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>${APP_VERSION}</string>
    <key>CFBundleVersion</key>
    <string>${APP_VERSION}</string>
    <key>LSApplicationCategoryType</key>
    <string>public.app-category.photography</string>
    <key>LSMinimumSystemVersion</key>
    <string>14.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSPrincipalClass</key>
    <string>NSApplication</string>
    <key>CFBundleDocumentTypes</key>
    <array>
        <dict>
            <key>CFBundleTypeName</key>
            <string>Photos, Videos, and Folders</string>
            <key>CFBundleTypeRole</key>
            <string>Viewer</string>
            <key>LSHandlerRank</key>
            <string>Alternate</string>
            <key>LSItemContentTypes</key>
            <array>
                <string>public.image</string>
                <string>public.movie</string>
                <string>public.folder</string>
            </array>
        </dict>
    </array>
</dict>
</plist>
EOF

echo "==> Ad-hoc code signing ${APP_DIR}..."
codesign --force --deep --sign - "$APP_DIR"

echo "==> Built and signed: $APP_DIR"

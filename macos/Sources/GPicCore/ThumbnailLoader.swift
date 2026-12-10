import AppKit
import AVFoundation
import CoreMedia
import Foundation
import ImageIO
import QuickLookThumbnailing

// MARK: - Media Kind Classification

public enum MediaKind: String, Sendable, Equatable, CaseIterable {
    case photo
    case video
    case raw
    case unknown

    public static let photoExtensions: Set<String> = [
        "jpg", "jpeg", "png", "heic", "heif", "webp", "gif", "tif", "tiff", "bmp", "avif", "ico",
    ]

    public static let videoExtensions: Set<String> = [
        "mp4", "mov", "m4v", "mkv", "3gp", "3g2", "avi", "mts", "m2ts", "m2t",
        "mpg", "mpeg", "wmv", "asf", "divx", "ts", "mod", "mmv", "tod",
    ]

    public static let rawExtensions: Set<String> = [
        "dng", "cr2", "cr3", "nef", "arw", "orf", "raf", "rw2", "pef", "sr2",
    ]

    public static func classify(url: URL) -> MediaKind {
        let ext = url.pathExtension.lowercased()
        if photoExtensions.contains(ext) {
            return .photo
        }
        if videoExtensions.contains(ext) {
            return .video
        }
        if rawExtensions.contains(ext) {
            return .raw
        }
        return .unknown
    }

    public static func classify(path: String) -> MediaKind {
        classify(url: URL(fileURLWithPath: path))
    }

    public var sfSymbolName: String {
        switch self {
        case .photo: return "photo"
        case .video: return "film"
        case .raw: return "camera.aperture"
        case .unknown: return "doc"
        }
    }
}

// MARK: - Thumbnail Loader Actor

/// Asynchronous, bounded-memory thumbnail generator and cache for photos, RAW/DNG, and videos.
/// Returns `nil` cleanly for unreadable files so callers can render native SF Symbol placeholders.
public actor ThumbnailLoader {
    private let cache: NSCache<NSString, NSImage>

    public init(countLimit: Int = 400, totalCostLimitBytes: Int = 64 * 1024 * 1024) {
        let cache = NSCache<NSString, NSImage>()
        cache.countLimit = max(1, countLimit)
        cache.totalCostLimit = max(1024 * 1024, totalCostLimitBytes)
        self.cache = cache
    }

    public func clearCache() {
        cache.removeAllObjects()
    }

    /// Loads or retrieves a cached thumbnail for `url` bounded to `maxPixelSize`.
    /// Uses `CGImageSource` with EXIF orientation transform for photos and RAW/DNG files
    /// (falling back to `QLThumbnailGenerator` for RAW/DNG when macOS can decode a thumbnail),
    /// and `AVAssetImageGenerator` (frame at 0s, fallback 1s) for videos. Returns `nil` for unreadable files.
    public func thumbnail(for url: URL, maxPixelSize: Int = 256) async -> sending NSImage? {
        let kind = MediaKind.classify(url: url)
        guard kind == .photo || kind == .video || kind == .raw else {
            return nil
        }

        let targetSize = max(16, maxPixelSize)
        let key = Self.cacheKey(for: url, maxPixelSize: targetSize) as NSString

        if let cached = cache.object(forKey: key),
           let cg = cached.cgImage(forProposedRect: nil, context: nil, hints: nil) {
            return NSImage(cgImage: cg, size: cached.size)
        }

        let cgImage: CGImage?
        switch kind {
        case .photo:
            cgImage = await Task.detached(priority: .utility) {
                Self.loadPhotoThumbnailCGImage(url: url, maxPixelSize: targetSize)
            }.value
        case .raw:
            let imageIOThumb = await Task.detached(priority: .utility) {
                Self.loadPhotoThumbnailCGImage(url: url, maxPixelSize: targetSize)
            }.value
            if let imageIOThumb {
                cgImage = imageIOThumb
            } else {
                cgImage = await Self.loadQuickLookThumbnailCGImage(url: url, maxPixelSize: targetSize)
            }
        case .video:
            cgImage = await Self.loadVideoThumbnailCGImage(url: url, maxPixelSize: targetSize)
        case .unknown:
            cgImage = nil
        }

        guard let cgImage else {
            return nil
        }

        let size = NSSize(width: cgImage.width, height: cgImage.height)
        let cost = max(1, cgImage.bytesPerRow * cgImage.height)
        let cachedCopy = NSImage(cgImage: cgImage, size: size)
        cache.setObject(cachedCopy, forKey: key, cost: cost)
        return NSImage(cgImage: cgImage, size: size)
    }

    public func thumbnail(forPath path: String, maxPixelSize: Int = 256) async -> sending NSImage? {
        await thumbnail(for: URL(fileURLWithPath: path), maxPixelSize: maxPixelSize)
    }

    private static func cacheKey(for url: URL, maxPixelSize: Int) -> String {
        let standardizedPath = url.standardizedFileURL.path
        if let attrs = try? FileManager.default.attributesOfItem(atPath: standardizedPath),
           let mtime = attrs[.modificationDate] as? Date {
            return "\(standardizedPath)#\(maxPixelSize)#\(Int64(mtime.timeIntervalSince1970 * 1000))"
        }
        return "\(standardizedPath)#\(maxPixelSize)"
    }

    private nonisolated static func loadPhotoThumbnailCGImage(url: URL, maxPixelSize: Int) -> CGImage? {
        let sourceOptions: [CFString: Any] = [
            kCGImageSourceShouldCache: false,
        ]
        guard let source = CGImageSourceCreateWithURL(url as CFURL, sourceOptions as CFDictionary) else {
            return nil
        }
        let thumbOptions: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: maxPixelSize,
        ]
        return CGImageSourceCreateThumbnailAtIndex(source, 0, thumbOptions as CFDictionary)
    }

    private nonisolated static func loadVideoThumbnailCGImage(url: URL, maxPixelSize: Int) async -> CGImage? {
        let asset = AVURLAsset(url: url)
        let generator = AVAssetImageGenerator(asset: asset)
        generator.appliesPreferredTrackTransform = true
        generator.maximumSize = CGSize(width: maxPixelSize, height: maxPixelSize)

        if let first = try? await generator.image(at: .zero) {
            return first.image
        }
        let fallbackTime = CMTime(seconds: 1.0, preferredTimescale: 600)
        if let fallback = try? await generator.image(at: fallbackTime) {
            return fallback.image
        }
        return nil
    }

    private nonisolated static func loadQuickLookThumbnailCGImage(url: URL, maxPixelSize: Int) async -> CGImage? {
        guard FileManager.default.fileExists(atPath: url.path) else {
            return nil
        }
        let request = QLThumbnailGenerator.Request(
            fileAt: url,
            size: CGSize(width: maxPixelSize, height: maxPixelSize),
            scale: 1.0,
            representationTypes: .thumbnail
        )
        guard let representation = try? await QLThumbnailGenerator.shared.generateBestRepresentation(for: request) else {
            return nil
        }
        return representation.cgImage
    }
}

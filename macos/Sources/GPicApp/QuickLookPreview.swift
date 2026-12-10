import AppKit
import Foundation
import Quartz

@MainActor
final class QuickLookCoordinator: NSObject, QLPreviewPanelDataSource, QLPreviewPanelDelegate {
    static let shared = QuickLookCoordinator()

    private var previewURLs: [URL] = []

    private override init() {
        super.init()
    }

    /// Toggles the native macOS Quick Look panel for the given local file URL.
    func togglePreview(for url: URL?) {
        guard let panel = QLPreviewPanel.shared() else { return }

        guard let url, FileManager.default.fileExists(atPath: url.path) else {
            if panel.isVisible {
                panel.orderOut(nil)
            }
            return
        }

        if panel.isVisible, previewURLs == [url] {
            panel.orderOut(nil)
            return
        }

        openPreview(for: [url])
    }

    /// Opens the native macOS Quick Look panel for one or more existing local files.
    func openPreview(for urls: [URL]) {
        let existing = urls.filter { FileManager.default.fileExists(atPath: $0.path) }
        guard !existing.isEmpty, let panel = QLPreviewPanel.shared() else {
            return
        }

        previewURLs = existing
        panel.dataSource = self
        panel.delegate = self
        panel.currentPreviewItemIndex = 0
        panel.reloadData()
        panel.makeKeyAndOrderFront(nil)
    }

    // MARK: - QLPreviewPanelDataSource

    nonisolated func numberOfPreviewItems(in panel: QLPreviewPanel!) -> Int {
        MainActor.assumeIsolated {
            previewURLs.count
        }
    }

    nonisolated func previewPanel(_ panel: QLPreviewPanel!, previewItemAt index: Int) -> (any QLPreviewItem)! {
        let url: URL? = MainActor.assumeIsolated {
            guard index >= 0, index < previewURLs.count else {
                return nil
            }
            return previewURLs[index]
        }
        return url.map { $0 as NSURL }
    }
}

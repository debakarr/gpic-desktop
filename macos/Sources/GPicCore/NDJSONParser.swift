import Foundation

// MARK: - NDJSON Event Models

public struct RunStartEvent: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let timestamp: String
    public let command: String
    public let account: String?
    public let totalFiles: Int
    public let totalBytes: Int64
    public let threads: Int
    public let dryRun: Bool

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case timestamp
        case command
        case account
        case totalFiles = "total_files"
        case totalBytes = "total_bytes"
        case threads
        case dryRun = "dry_run"
    }

    public init(
        schemaVersion: Int = 1,
        timestamp: String = "",
        command: String = "upload",
        account: String? = nil,
        totalFiles: Int = 0,
        totalBytes: Int64 = 0,
        threads: Int = 1,
        dryRun: Bool = false
    ) {
        self.schemaVersion = schemaVersion
        self.timestamp = timestamp
        self.command = command
        self.account = account
        self.totalFiles = totalFiles
        self.totalBytes = totalBytes
        self.threads = threads
        self.dryRun = dryRun
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "upload"
        self.account = try c.decodeIfPresent(String.self, forKey: .account)
        self.totalFiles = try c.decodeIfPresent(Int.self, forKey: .totalFiles) ?? 0
        self.totalBytes = try c.decodeIfPresent(Int64.self, forKey: .totalBytes) ?? 0
        self.threads = try c.decodeIfPresent(Int.self, forKey: .threads) ?? 1
        self.dryRun = try c.decodeIfPresent(Bool.self, forKey: .dryRun) ?? false
    }
}

public struct ScanIssueEvent: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let timestamp: String
    public let kind: String
    public let code: String
    public let path: String
    public let message: String

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case timestamp
        case kind
        case code
        case path
        case message
    }

    public init(
        schemaVersion: Int = 1,
        timestamp: String = "",
        kind: String,
        code: String,
        path: String,
        message: String
    ) {
        self.schemaVersion = schemaVersion
        self.timestamp = timestamp
        self.kind = kind
        self.code = code
        self.path = path
        self.message = message
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? ""
        self.code = try c.decodeIfPresent(String.self, forKey: .code) ?? ""
        self.path = try c.decodeIfPresent(String.self, forKey: .path) ?? ""
        self.message = try c.decodeIfPresent(String.self, forKey: .message) ?? ""
    }
}

public struct FileProgressEvent: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let timestamp: String
    public let path: String
    public let fileName: String
    public let status: String
    public let bytesUploaded: Int64
    public let totalBytes: Int64
    public let attempt: Int
    public let message: String

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case timestamp
        case path
        case fileName = "file_name"
        case status
        case bytesUploaded = "bytes_uploaded"
        case totalBytes = "total_bytes"
        case attempt
        case message
    }

    public init(
        schemaVersion: Int = 1,
        timestamp: String = "",
        path: String,
        fileName: String,
        status: String,
        bytesUploaded: Int64 = 0,
        totalBytes: Int64 = 0,
        attempt: Int = 1,
        message: String = ""
    ) {
        self.schemaVersion = schemaVersion
        self.timestamp = timestamp
        self.path = path
        self.fileName = fileName
        self.status = status
        self.bytesUploaded = bytesUploaded
        self.totalBytes = totalBytes
        self.attempt = attempt
        self.message = message
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.path = try c.decodeIfPresent(String.self, forKey: .path) ?? ""
        self.fileName = try c.decodeIfPresent(String.self, forKey: .fileName) ?? ""
        self.status = try c.decodeIfPresent(String.self, forKey: .status) ?? ""
        self.bytesUploaded = try c.decodeIfPresent(Int64.self, forKey: .bytesUploaded) ?? 0
        self.totalBytes = try c.decodeIfPresent(Int64.self, forKey: .totalBytes) ?? 0
        self.attempt = try c.decodeIfPresent(Int.self, forKey: .attempt) ?? 1
        self.message = try c.decodeIfPresent(String.self, forKey: .message) ?? ""
    }
}

public struct FileResultEvent: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let timestamp: String
    public let path: String
    public let status: String
    public let mediaKey: String?
    public let deleted: Bool
    public let reason: String?
    public let errorCode: String?
    public let error: String?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case timestamp
        case path
        case status
        case mediaKey = "media_key"
        case deleted
        case reason
        case errorCode = "error_code"
        case error
    }

    public init(
        schemaVersion: Int = 1,
        timestamp: String = "",
        path: String,
        status: String,
        mediaKey: String? = nil,
        deleted: Bool = false,
        reason: String? = nil,
        errorCode: String? = nil,
        error: String? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.timestamp = timestamp
        self.path = path
        self.status = status
        self.mediaKey = mediaKey
        self.deleted = deleted
        self.reason = reason
        self.errorCode = errorCode
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.path = try c.decodeIfPresent(String.self, forKey: .path) ?? ""
        self.status = try c.decodeIfPresent(String.self, forKey: .status) ?? ""
        self.mediaKey = try c.decodeIfPresent(String.self, forKey: .mediaKey)
        self.deleted = try c.decodeIfPresent(Bool.self, forKey: .deleted) ?? false
        self.reason = try c.decodeIfPresent(String.self, forKey: .reason)
        self.errorCode = try c.decodeIfPresent(String.self, forKey: .errorCode)
        self.error = try c.decodeIfPresent(String.self, forKey: .error)
    }
}

public struct ErrorEvent: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let timestamp: String
    public let code: String
    public let message: String
    public let path: String?
    public let recoverable: Bool?
    public let hint: String?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case timestamp
        case code
        case message
        case path
        case recoverable
        case hint
    }

    public init(
        schemaVersion: Int = 1,
        timestamp: String = "",
        code: String,
        message: String,
        path: String? = nil,
        recoverable: Bool? = nil,
        hint: String? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.timestamp = timestamp
        self.code = code
        self.message = message
        self.path = path
        self.recoverable = recoverable
        self.hint = hint
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.code = try c.decodeIfPresent(String.self, forKey: .code) ?? ""
        self.message = try c.decodeIfPresent(String.self, forKey: .message) ?? ""
        self.path = try c.decodeIfPresent(String.self, forKey: .path)
        self.recoverable = try c.decodeIfPresent(Bool.self, forKey: .recoverable)
        self.hint = try c.decodeIfPresent(String.self, forKey: .hint)
    }
}

public struct RunEndEvent: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let timestamp: String
    public let command: String
    public let ok: Bool
    public let exitCode: Int
    public let durationMs: Int
    public let account: String?
    public let totals: UploadTotals
    public let error: CLIErrorInfo?
    public let dryRun: Bool

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case timestamp
        case command
        case ok
        case exitCode = "exit_code"
        case durationMs = "duration_ms"
        case account
        case totals
        case error
        case dryRun = "dry_run"
    }

    public init(
        schemaVersion: Int = 1,
        timestamp: String = "",
        command: String = "upload",
        ok: Bool = true,
        exitCode: Int = 0,
        durationMs: Int = 0,
        account: String? = nil,
        totals: UploadTotals = UploadTotals(),
        error: CLIErrorInfo? = nil,
        dryRun: Bool = false
    ) {
        self.schemaVersion = schemaVersion
        self.timestamp = timestamp
        self.command = command
        self.ok = ok
        self.exitCode = exitCode
        self.durationMs = durationMs
        self.account = account
        self.totals = totals
        self.error = error
        self.dryRun = dryRun
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "upload"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.exitCode = try c.decodeIfPresent(Int.self, forKey: .exitCode) ?? 0
        self.durationMs = try c.decodeIfPresent(Int.self, forKey: .durationMs) ?? 0
        self.account = try c.decodeIfPresent(String.self, forKey: .account)
        self.totals = try c.decodeIfPresent(UploadTotals.self, forKey: .totals) ?? UploadTotals()
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
        self.dryRun = try c.decodeIfPresent(Bool.self, forKey: .dryRun) ?? false
    }
}

public enum NDJSONEvent: Sendable, Equatable {
    case runStart(RunStartEvent)
    case scanIssue(ScanIssueEvent)
    case fileProgress(FileProgressEvent)
    case fileResult(FileResultEvent)
    case error(ErrorEvent)
    case runEnd(RunEndEvent)
    case unknown(eventType: String, timestamp: String)
}

public enum NDJSONParser {
    private struct EventHeader: Decodable {
        let event: String
        let timestamp: String?
    }

    public static func parseLine(_ line: String) throws -> NDJSONEvent {
        let data = Data(line.utf8)
        return try parseLine(data)
    }

    public static func parseLine(_ data: Data) throws -> NDJSONEvent {
        let decoder = JSONDecoder()
        let header = try decoder.decode(EventHeader.self, from: data)
        switch header.event {
        case "run_start":
            return .runStart(try decoder.decode(RunStartEvent.self, from: data))
        case "scan_issue":
            return .scanIssue(try decoder.decode(ScanIssueEvent.self, from: data))
        case "file_progress":
            return .fileProgress(try decoder.decode(FileProgressEvent.self, from: data))
        case "file_result":
            return .fileResult(try decoder.decode(FileResultEvent.self, from: data))
        case "error":
            return .error(try decoder.decode(ErrorEvent.self, from: data))
        case "run_end":
            return .runEnd(try decoder.decode(RunEndEvent.self, from: data))
        default:
            return .unknown(eventType: header.event, timestamp: header.timestamp ?? "")
        }
    }
}

// MARK: - Incremental NDJSON Line Buffer

/// Splits arbitrary `Data` chunks on LF (`\n`) boundaries before UTF-8 decoding,
/// safely handling partial lines and split multi-byte UTF-8 sequences.
public struct NDJSONLineBuffer: Sendable {
    private var buffer = Data()

    public init() {}

    public var pendingByteCount: Int { buffer.count }

    public mutating func append(_ chunk: Data) -> [String] {
        guard !chunk.isEmpty else { return [] }
        buffer.append(chunk)
        var lines: [String] = []
        let newline: UInt8 = 0x0A
        let carriageReturn: UInt8 = 0x0D

        while let idx = buffer.firstIndex(of: newline) {
            var slice = buffer[buffer.startIndex..<idx]
            if slice.last == carriageReturn {
                slice = slice.dropLast()
            }
            let line = String(decoding: slice, as: UTF8.self)
            buffer.removeSubrange(buffer.startIndex...idx)
            if !line.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                lines.append(line)
            }
        }
        return lines
    }

    /// Flushes any trailing line without a terminating newline on EOF.
    public mutating func flush() -> String? {
        guard !buffer.isEmpty else { return nil }
        var slice = buffer[...]
        if slice.last == 0x0D {
            slice = slice.dropLast()
        }
        let line = String(decoding: slice, as: UTF8.self)
        buffer.removeAll(keepingCapacity: false)
        let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : line
    }
}

// MARK: - 5-Second Rolling Throughput & ETA Estimator

public struct SpeedMetrics: Sendable, Equatable {
    public let bytesPerSecond: Double
    public let etaSeconds: TimeInterval?
    public let newlyTransferredBytes: Int64

    public init(bytesPerSecond: Double, etaSeconds: TimeInterval?, newlyTransferredBytes: Int64) {
        self.bytesPerSecond = bytesPerSecond
        self.etaSeconds = etaSeconds
        self.newlyTransferredBytes = newlyTransferredBytes
    }
}

/// Rolling sliding-window throughput & ETA estimator (default 5 seconds).
/// Tracks strictly newly transferred bytes: excludes skipped files and resumed offsets,
/// and remains monotonic non-negative across retries.
public struct SpeedEstimator: Sendable {
    private struct Sample: Sendable {
        let timestamp: TimeInterval
        let deltaBytes: Int64
    }

    private struct FileState: Sendable {
        var lastBytesUploaded: Int64 = 0
        var hasStartedUpload: Bool = false
    }

    public let windowDuration: TimeInterval
    private var startTime: TimeInterval?
    private var samples: [Sample] = []
    private var files: [String: FileState] = [:]
    public private(set) var newlyTransferredBytes: Int64 = 0

    public init(windowDuration: TimeInterval = 5.0, startTime: TimeInterval? = nil) {
        self.windowDuration = max(0.5, windowDuration)
        self.startTime = startTime
    }

    public mutating func reset(startTime: TimeInterval? = nil) {
        self.startTime = startTime
        self.samples.removeAll(keepingCapacity: false)
        self.files.removeAll(keepingCapacity: false)
        self.newlyTransferredBytes = 0
    }

    public mutating func markStart(at timestamp: TimeInterval) {
        if startTime == nil {
            startTime = timestamp
        }
    }

    /// Records a `file_progress` update for a file.
    /// - Skipped / non-transfer states are ignored so deduped files never inflate speed.
    /// - Initial `"resuming"` offsets establish a baseline without counting already-uploaded bytes.
    /// - Retries that restart from a lower offset reset the per-file cursor without subtracting bytes.
    public mutating func recordProgress(
        path: String,
        status: String,
        bytesUploaded: Int64,
        at timestamp: TimeInterval
    ) {
        let normalizedStatus = status.lowercased()
        let clampedBytes = max(0, bytesUploaded)

        switch normalizedStatus {
        case "resuming":
            var state = files[path] ?? FileState()
            if !state.hasStartedUpload {
                // Establish resumed baseline without counting previously uploaded bytes.
                state.lastBytesUploaded = clampedBytes
                state.hasStartedUpload = true
                files[path] = state
                if startTime == nil {
                    startTime = timestamp
                }
                prune(at: timestamp)
                return
            }
            applyTransferDelta(path: path, state: &state, bytesUploaded: clampedBytes, at: timestamp)

        case "uploading", "committing", "completed":
            var state = files[path] ?? FileState()
            if startTime == nil {
                startTime = timestamp
            }
            applyTransferDelta(path: path, state: &state, bytesUploaded: clampedBytes, at: timestamp)

        default:
            // Ignore pending, hashing, checking, skipped, error, cancelled.
            prune(at: timestamp)
        }
    }

    /// Records a `FileProgressEvent` directly.
    public mutating func record(event: FileProgressEvent, at timestamp: TimeInterval) {
        recordProgress(
            path: event.path,
            status: event.status,
            bytesUploaded: event.bytesUploaded,
            at: timestamp
        )
    }

    private mutating func applyTransferDelta(
        path: String,
        state: inout FileState,
        bytesUploaded: Int64,
        at timestamp: TimeInterval
    ) {
        state.hasStartedUpload = true
        if bytesUploaded < state.lastBytesUploaded {
            // Retry restarted from a smaller offset; stay monotonic non-negative.
            state.lastBytesUploaded = bytesUploaded
            files[path] = state
            prune(at: timestamp)
            return
        }

        let delta = bytesUploaded - state.lastBytesUploaded
        state.lastBytesUploaded = bytesUploaded
        files[path] = state

        if delta > 0 {
            newlyTransferredBytes += delta
            samples.append(Sample(timestamp: timestamp, deltaBytes: delta))
        }
        prune(at: timestamp)
    }

    private mutating func prune(at now: TimeInterval) {
        let cutoff = now - windowDuration
        if let firstValidIndex = samples.firstIndex(where: { $0.timestamp > cutoff }) {
            if firstValidIndex > 0 {
                samples.removeFirst(firstValidIndex)
            }
        } else {
            samples.removeAll(keepingCapacity: true)
        }
    }

    /// Returns rolling bytes/sec over the last `windowDuration` seconds.
    /// Returns `0.0` when idle or stalled.
    public func bytesPerSecond(at now: TimeInterval) -> Double {
        let cutoff = now - windowDuration
        var windowBytes: Int64 = 0
        var oldestInWindow: TimeInterval?

        for sample in samples where sample.timestamp > cutoff && sample.timestamp <= now {
            windowBytes += sample.deltaBytes
            if oldestInWindow == nil {
                oldestInWindow = sample.timestamp
            }
        }

        guard windowBytes > 0 else { return 0.0 }

        let baseline = startTime ?? oldestInWindow ?? now
        let effectiveWindowStart = max(baseline, cutoff)
        let elapsed = now - effectiveWindowStart
        guard elapsed > 0 else { return 0.0 }
        return max(0.0, Double(windowBytes) / elapsed)
    }

    /// Returns estimated remaining seconds, `0` when no bytes remain, or `nil` when stalled.
    public func etaSeconds(remainingBytes: Int64, at now: TimeInterval) -> TimeInterval? {
        if remainingBytes <= 0 {
            return 0
        }
        let speed = bytesPerSecond(at: now)
        guard speed > 0 else { return nil }
        return Double(remainingBytes) / speed
    }

    public func metrics(remainingBytes: Int64, at now: TimeInterval) -> SpeedMetrics {
        let speed = bytesPerSecond(at: now)
        let eta: TimeInterval?
        if remainingBytes <= 0 {
            eta = 0
        } else if speed > 0 {
            eta = Double(remainingBytes) / speed
        } else {
            eta = nil
        }
        return SpeedMetrics(
            bytesPerSecond: speed,
            etaSeconds: eta,
            newlyTransferredBytes: newlyTransferredBytes
        )
    }
}

// MARK: - Secret Redactor

public enum SecretRedactor {
    private static let patterns: [(regex: NSRegularExpression, template: String)] = {
        let specs: [(String, String)] = [
            (#"(?i)(Token=)[^&\s"']+"#, "$1[REDACTED]"),
            (#"(?i)(androidId=)[^&\s"']+"#, "$1[REDACTED]"),
            (#"(?i)(android_id=)[^&\s"']+"#, "$1[REDACTED]"),
            (#"(?i)(Bearer\s+)[^\s"']+"#, "$1[REDACTED]"),
            (#"aas_et/[^\s&"']+"#, "[REDACTED]"),
            (#"(?i)((?:[A-Za-z][A-Za-z0-9+.-]*)://)([^:@/\s]+):([^@/\s]+)@"#, "$1[REDACTED]:[REDACTED]@"),
        ]
        return specs.compactMap { pattern, template in
            guard let regex = try? NSRegularExpression(pattern: pattern, options: []) else {
                return nil
            }
            return (regex, template)
        }
    }()

    /// Strips `Token=...`, `androidId=...`, `android_id=...`, `Bearer ...`, `aas_et/...`,
    /// and `scheme://user:pass@` proxy credentials from text.
    public static func redact(_ text: String) -> String {
        guard !text.isEmpty else { return text }
        var output = text
        for entry in patterns {
            let range = NSRange(output.startIndex..<output.endIndex, in: output)
            output = entry.regex.stringByReplacingMatches(
                in: output,
                options: [],
                range: range,
                withTemplate: entry.template
            )
        }
        return output
    }
}

// MARK: - Byte, Speed & ETA Formatting

public enum ByteFormat {
    private static let posixLocale = Locale(identifier: "en_US_POSIX")

    public static func bytes(_ count: Int64) -> String {
        if count <= 0 {
            return "0 B"
        }
        return ByteCountFormatter.string(fromByteCount: count, countStyle: .file)
    }

    public static func speed(_ bytesPerSecond: Double) -> String {
        guard bytesPerSecond.isFinite, bytesPerSecond > 0 else {
            return "0 B/s"
        }
        if bytesPerSecond < 1_000 {
            return "\(Int(bytesPerSecond.rounded())) B/s"
        }
        if bytesPerSecond < 1_000_000 {
            return String(format: "%.1f KB/s", locale: posixLocale, bytesPerSecond / 1_000)
        }
        if bytesPerSecond < 1_000_000_000 {
            return String(format: "%.1f MB/s", locale: posixLocale, bytesPerSecond / 1_000_000)
        }
        return String(format: "%.2f GB/s", locale: posixLocale, bytesPerSecond / 1_000_000_000)
    }

    public static func eta(_ seconds: TimeInterval?) -> String {
        guard let seconds, seconds.isFinite, seconds >= 0 else {
            return "—"
        }
        if seconds == 0 {
            return "0s"
        }
        let total = Int(seconds.rounded())
        if total < 1 {
            return "< 1s"
        }
        if total < 60 {
            return "\(total)s"
        }
        if total < 3_600 {
            let minutes = total / 60
            let remSeconds = total % 60
            return remSeconds == 0 ? "\(minutes)m" : "\(minutes)m \(remSeconds)s"
        }
        let hours = total / 3_600
        let remMinutes = (total % 3_600) / 60
        return remMinutes == 0 ? "\(hours)h" : "\(hours)h \(remMinutes)m"
    }

    public static func duration(_ seconds: Double) -> String {
        guard seconds.isFinite, seconds >= 0 else {
            return "—"
        }
        if seconds < 10 {
            return String(format: "%.1fs", locale: posixLocale, seconds)
        }
        return eta(seconds)
    }
}

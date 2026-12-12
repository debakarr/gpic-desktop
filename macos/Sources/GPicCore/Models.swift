import Foundation

// MARK: - Shared Error Info

public struct CLIErrorInfo: Sendable, Codable, Equatable {
    public let code: String
    public let message: String
    public let hint: String?

    public init(code: String, message: String, hint: String? = nil) {
        self.code = code
        self.message = message
        self.hint = hint
    }
}

// MARK: - Version

public struct VersionResponse: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let name: String
    public let version: String
    public let error: CLIErrorInfo?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case name
        case version
        case error
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "version",
        ok: Bool = true,
        name: String = "gpic",
        version: String,
        error: CLIErrorInfo? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.name = name
        self.version = version
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "version"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.name = try c.decodeIfPresent(String.self, forKey: .name) ?? "gpic"
        self.version = try c.decodeIfPresent(String.self, forKey: .version) ?? ""
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
    }
}

// MARK: - Status & Last Run

public struct LastRunSummary: Sendable, Codable, Equatable {
    public let timestamp: String
    public let accountEmail: String
    public let totalFiles: Int
    public let uploaded: Int
    public let skipped: Int
    public let failed: Int
    public let cancelled: Int
    public let deleted: Int
    public let totalBytes: Int64
    public let elapsedSeconds: Double
    public let status: String

    enum CodingKeys: String, CodingKey {
        case timestamp
        case accountEmail = "account_email"
        case totalFiles = "total_files"
        case uploaded
        case skipped
        case failed
        case cancelled
        case deleted
        case totalBytes = "total_bytes"
        case elapsedSeconds = "elapsed_seconds"
        case status
    }

    public init(
        timestamp: String,
        accountEmail: String = "",
        totalFiles: Int = 0,
        uploaded: Int = 0,
        skipped: Int = 0,
        failed: Int = 0,
        cancelled: Int = 0,
        deleted: Int = 0,
        totalBytes: Int64 = 0,
        elapsedSeconds: Double = 0,
        status: String = ""
    ) {
        self.timestamp = timestamp
        self.accountEmail = accountEmail
        self.totalFiles = totalFiles
        self.uploaded = uploaded
        self.skipped = skipped
        self.failed = failed
        self.cancelled = cancelled
        self.deleted = deleted
        self.totalBytes = totalBytes
        self.elapsedSeconds = elapsedSeconds
        self.status = status
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.accountEmail = try c.decodeIfPresent(String.self, forKey: .accountEmail) ?? ""
        self.totalFiles = try c.decodeIfPresent(Int.self, forKey: .totalFiles) ?? 0
        self.uploaded = try c.decodeIfPresent(Int.self, forKey: .uploaded) ?? 0
        self.skipped = try c.decodeIfPresent(Int.self, forKey: .skipped) ?? 0
        self.failed = try c.decodeIfPresent(Int.self, forKey: .failed) ?? 0
        self.cancelled = try c.decodeIfPresent(Int.self, forKey: .cancelled) ?? 0
        self.deleted = try c.decodeIfPresent(Int.self, forKey: .deleted) ?? 0
        self.totalBytes = try c.decodeIfPresent(Int64.self, forKey: .totalBytes) ?? 0
        self.elapsedSeconds = try c.decodeIfPresent(Double.self, forKey: .elapsedSeconds) ?? 0
        self.status = try c.decodeIfPresent(String.self, forKey: .status) ?? ""
    }
}

public struct StatusResponse: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let activeAccount: String?
    public let accountsCount: Int
    public let configPath: String
    public let lastRunPath: String
    public let lastRun: LastRunSummary?
    public let resumableSessions: Int
    public let resumeCachePath: String
    public let error: CLIErrorInfo?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case activeAccount = "active_account"
        case accountsCount = "accounts_count"
        case configPath = "config_path"
        case lastRunPath = "last_run_path"
        case lastRun = "last_run"
        case resumableSessions = "resumable_sessions"
        case resumeCachePath = "resume_cache_path"
        case error
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "status",
        ok: Bool = true,
        activeAccount: String? = nil,
        accountsCount: Int = 0,
        configPath: String = "",
        lastRunPath: String = "",
        lastRun: LastRunSummary? = nil,
        resumableSessions: Int = 0,
        resumeCachePath: String = "",
        error: CLIErrorInfo? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.activeAccount = activeAccount
        self.accountsCount = accountsCount
        self.configPath = configPath
        self.lastRunPath = lastRunPath
        self.lastRun = lastRun
        self.resumableSessions = resumableSessions
        self.resumeCachePath = resumeCachePath
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "status"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.activeAccount = try c.decodeIfPresent(String.self, forKey: .activeAccount)
        self.accountsCount = try c.decodeIfPresent(Int.self, forKey: .accountsCount) ?? 0
        self.configPath = try c.decodeIfPresent(String.self, forKey: .configPath) ?? ""
        self.lastRunPath = try c.decodeIfPresent(String.self, forKey: .lastRunPath) ?? ""
        self.lastRun = try c.decodeIfPresent(LastRunSummary.self, forKey: .lastRun)
        self.resumableSessions = try c.decodeIfPresent(Int.self, forKey: .resumableSessions) ?? 0
        self.resumeCachePath = try c.decodeIfPresent(String.self, forKey: .resumeCachePath) ?? ""
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
    }
}

// MARK: - Doctor

public struct DoctorCheck: Sendable, Codable, Identifiable, Equatable {
    public var id: String { name }

    public let name: String
    public let status: String
    public let message: String
    public let hint: String?

    public var isOK: Bool { status.lowercased() == "ok" }
    public var isWarning: Bool { status.lowercased() == "warn" }
    public var isError: Bool { status.lowercased() == "error" }

    public init(name: String, status: String, message: String, hint: String? = nil) {
        self.name = name
        self.status = status
        self.message = message
        self.hint = hint
    }
}

public struct DoctorSummary: Sendable, Codable, Equatable {
    public let ok: Int
    public let warn: Int
    public let error: Int

    public init(ok: Int = 0, warn: Int = 0, error: Int = 0) {
        self.ok = ok
        self.warn = warn
        self.error = error
    }
}

public struct DoctorResponse: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let online: Bool
    public let checks: [DoctorCheck]
    public let summary: DoctorSummary
    public let error: CLIErrorInfo?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case online
        case checks
        case summary
        case error
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "doctor",
        ok: Bool = true,
        online: Bool = false,
        checks: [DoctorCheck] = [],
        summary: DoctorSummary = DoctorSummary(),
        error: CLIErrorInfo? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.online = online
        self.checks = checks
        self.summary = summary
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "doctor"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.online = try c.decodeIfPresent(Bool.self, forKey: .online) ?? false
        self.checks = try c.decodeIfPresent([DoctorCheck].self, forKey: .checks) ?? []
        self.summary = try c.decodeIfPresent(DoctorSummary.self, forKey: .summary) ?? DoctorSummary()
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
    }
}

// MARK: - Credentials

public struct CredentialSummary: Sendable, Codable, Identifiable, Equatable {
    public var id: String { email.lowercased() }

    public let email: String
    public let active: Bool
    public let tokenPresent: Bool
    public let service: String?
    public let lastUsed: String?

    enum CodingKeys: String, CodingKey {
        case email
        case active
        case tokenPresent = "token_present"
        case service
        case lastUsed = "last_used"
    }

    public init(
        email: String,
        active: Bool,
        tokenPresent: Bool,
        service: String? = nil,
        lastUsed: String? = nil
    ) {
        self.email = email
        self.active = active
        self.tokenPresent = tokenPresent
        self.service = service
        self.lastUsed = lastUsed
    }

    /// Compact display label matching `gphotos/cli.py`'s `_compact_service_label`.
    public var shortService: String {
        Self.compactServiceLabel(service)
    }

    /// True when the credential has a token and a `photos.native` service (never `userinfo.profile`).
    public var isPhotosNativeValid: Bool {
        guard tokenPresent, let svc = service else { return false }
        return svc.contains("photos.native") && !svc.contains("userinfo.profile")
    }

    public static func compactServiceLabel(_ rawService: String?) -> String {
        guard let raw = rawService?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return "-"
        }
        if raw.contains("photos.native") {
            return "photos.native"
        }
        if raw.contains("userinfo.profile") {
            return "userinfo.profile"
        }
        let prefix = "oauth2:https://www.googleapis.com/auth/"
        if raw.hasPrefix(prefix) {
            return String(raw.dropFirst(prefix.count))
        }
        return raw
    }
}

public struct CredsListResponse: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let activeAccount: String?
    public let credentials: [CredentialSummary]
    public let error: CLIErrorInfo?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case activeAccount = "active_account"
        case credentials
        case error
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "creds list",
        ok: Bool = true,
        activeAccount: String? = nil,
        credentials: [CredentialSummary] = [],
        error: CLIErrorInfo? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.activeAccount = activeAccount
        self.credentials = credentials
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "creds list"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.activeAccount = try c.decodeIfPresent(String.self, forKey: .activeAccount)
        self.credentials = try c.decodeIfPresent([CredentialSummary].self, forKey: .credentials) ?? []
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
    }
}

// MARK: - Config

public struct ConfigValues: Sendable, Codable, Equatable {
    public let account: String
    public let threads: Int
    public let recursive: Bool
    public let quality: String
    public let proxy: String
    public let delete: String

    public var uploadQuality: UploadQuality {
        UploadQuality(rawValue: quality.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()) ?? .original
    }

    public var deletePolicy: DeletePolicyMode {
        DeletePolicyMode.parse(delete)
    }

    enum CodingKeys: String, CodingKey {
        case account
        case threads
        case recursive
        case quality
        case proxy
        case delete
    }

    public init(
        account: String = "",
        threads: Int = 0,
        recursive: Bool = false,
        quality: String = "original",
        proxy: String = "",
        delete: String = "keep"
    ) {
        self.account = account
        self.threads = threads
        self.recursive = recursive
        self.quality = quality
        self.proxy = proxy
        self.delete = delete
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.account = Self.decodeFlexibleString(from: c, forKey: .account) ?? ""
        self.threads = Self.decodeFlexibleInt(from: c, forKey: .threads) ?? 0
        self.recursive = Self.decodeFlexibleBool(from: c, forKey: .recursive) ?? false
        let rawQuality = Self.decodeFlexibleString(from: c, forKey: .quality)?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        self.quality = (rawQuality?.isEmpty == false ? rawQuality! : "original")
        self.proxy = Self.decodeFlexibleString(from: c, forKey: .proxy) ?? ""

        if let boolDelete = try? c.decodeIfPresent(Bool.self, forKey: .delete) {
            self.delete = boolDelete ? DeletePolicyMode.deleteVerified.rawValue : DeletePolicyMode.keep.rawValue
        } else if let intDelete = try? c.decodeIfPresent(Int.self, forKey: .delete) {
            self.delete = intDelete != 0 ? DeletePolicyMode.deleteVerified.rawValue : DeletePolicyMode.keep.rawValue
        } else if let strDelete = try? c.decodeIfPresent(String.self, forKey: .delete), !strDelete.isEmpty {
            self.delete = strDelete
        } else {
            self.delete = DeletePolicyMode.keep.rawValue
        }
    }

    private static func decodeFlexibleString(
        from container: KeyedDecodingContainer<CodingKeys>,
        forKey key: CodingKeys
    ) -> String? {
        if let str = try? container.decodeIfPresent(String.self, forKey: key) {
            return str
        }
        if let intVal = try? container.decodeIfPresent(Int.self, forKey: key) {
            return String(intVal)
        }
        if let boolVal = try? container.decodeIfPresent(Bool.self, forKey: key) {
            return boolVal ? "true" : "false"
        }
        return nil
    }

    private static func decodeFlexibleInt(
        from container: KeyedDecodingContainer<CodingKeys>,
        forKey key: CodingKeys
    ) -> Int? {
        if let intVal = try? container.decodeIfPresent(Int.self, forKey: key) {
            return intVal
        }
        if let strVal = try? container.decodeIfPresent(String.self, forKey: key) {
            return Int(strVal.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        if let boolVal = try? container.decodeIfPresent(Bool.self, forKey: key) {
            return boolVal ? 1 : 0
        }
        return nil
    }

    private static func decodeFlexibleBool(
        from container: KeyedDecodingContainer<CodingKeys>,
        forKey key: CodingKeys
    ) -> Bool? {
        if let boolVal = try? container.decodeIfPresent(Bool.self, forKey: key) {
            return boolVal
        }
        if let intVal = try? container.decodeIfPresent(Int.self, forKey: key) {
            return intVal != 0
        }
        if let strVal = try? container.decodeIfPresent(String.self, forKey: key) {
            switch strVal.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
            case "1", "true", "yes", "on":
                return true
            case "0", "false", "no", "off", "":
                return false
            default:
                return nil
            }
        }
        return nil
    }
}

public struct ConfigShowResponse: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let configPath: String
    public let lastRunPath: String?
    public let resumeCachePath: String?
    public let values: ConfigValues
    public let error: CLIErrorInfo?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case configPath = "config_path"
        case lastRunPath = "last_run_path"
        case resumeCachePath = "resume_cache_path"
        case values
        case error
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "config show",
        ok: Bool = true,
        configPath: String = "",
        lastRunPath: String? = nil,
        resumeCachePath: String? = nil,
        values: ConfigValues = ConfigValues(),
        error: CLIErrorInfo? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.configPath = configPath
        self.lastRunPath = lastRunPath
        self.resumeCachePath = resumeCachePath
        self.values = values
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "config show"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.configPath = try c.decodeIfPresent(String.self, forKey: .configPath) ?? ""
        self.lastRunPath = try c.decodeIfPresent(String.self, forKey: .lastRunPath)
        self.resumeCachePath = try c.decodeIfPresent(String.self, forKey: .resumeCachePath)
        self.values = try c.decodeIfPresent(ConfigValues.self, forKey: .values) ?? ConfigValues()
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
    }
}

// MARK: - History

public struct HistoryEntry: Sendable, Codable, Identifiable, Equatable {
    public var id: String {
        "\(timestamp)|\(accountEmail)|\(totalFiles)|\(totalBytes)|\(status)|\(roots.joined(separator: ","))"
    }

    public let timestamp: String
    public let accountEmail: String
    public let totalFiles: Int
    public let uploaded: Int
    public let skipped: Int
    public let failed: Int
    public let cancelled: Int
    public let deleted: Int
    public let totalBytes: Int64
    public let elapsedSeconds: Double
    public let status: String
    public let roots: [String]
    public let failedPaths: [String]
    public let outputDir: String

    enum CodingKeys: String, CodingKey {
        case timestamp
        case accountEmail = "account_email"
        case totalFiles = "total_files"
        case uploaded
        case skipped
        case failed
        case cancelled
        case deleted
        case totalBytes = "total_bytes"
        case elapsedSeconds = "elapsed_seconds"
        case status
        case roots
        case failedPaths = "failed_paths"
        case outputDir = "output_dir"
    }

    public init(
        timestamp: String,
        accountEmail: String = "",
        totalFiles: Int = 0,
        uploaded: Int = 0,
        skipped: Int = 0,
        failed: Int = 0,
        cancelled: Int = 0,
        deleted: Int = 0,
        totalBytes: Int64 = 0,
        elapsedSeconds: Double = 0,
        status: String = "",
        roots: [String] = [],
        failedPaths: [String] = [],
        outputDir: String = ""
    ) {
        self.timestamp = timestamp
        self.accountEmail = accountEmail
        self.totalFiles = totalFiles
        self.uploaded = uploaded
        self.skipped = skipped
        self.failed = failed
        self.cancelled = cancelled
        self.deleted = deleted
        self.totalBytes = totalBytes
        self.elapsedSeconds = elapsedSeconds
        self.status = status
        self.roots = roots
        self.failedPaths = failedPaths
        self.outputDir = outputDir
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp) ?? ""
        self.accountEmail = try c.decodeIfPresent(String.self, forKey: .accountEmail) ?? ""
        self.totalFiles = try c.decodeIfPresent(Int.self, forKey: .totalFiles) ?? 0
        self.uploaded = try c.decodeIfPresent(Int.self, forKey: .uploaded) ?? 0
        self.skipped = try c.decodeIfPresent(Int.self, forKey: .skipped) ?? 0
        self.failed = try c.decodeIfPresent(Int.self, forKey: .failed) ?? 0
        self.cancelled = try c.decodeIfPresent(Int.self, forKey: .cancelled) ?? 0
        self.deleted = try c.decodeIfPresent(Int.self, forKey: .deleted) ?? 0
        self.totalBytes = try c.decodeIfPresent(Int64.self, forKey: .totalBytes) ?? 0
        self.elapsedSeconds = try c.decodeIfPresent(Double.self, forKey: .elapsedSeconds) ?? 0
        self.status = try c.decodeIfPresent(String.self, forKey: .status) ?? ""
        self.roots = try c.decodeIfPresent([String].self, forKey: .roots) ?? []
        self.failedPaths = try c.decodeIfPresent([String].self, forKey: .failedPaths) ?? []
        self.outputDir = try c.decodeIfPresent(String.self, forKey: .outputDir) ?? ""
    }
}

public struct HistoryResponse: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let historyPath: String
    public let entries: [HistoryEntry]
    public let error: CLIErrorInfo?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case historyPath = "history_path"
        case entries
        case error
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "history",
        ok: Bool = true,
        historyPath: String = "",
        entries: [HistoryEntry] = [],
        error: CLIErrorInfo? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.historyPath = historyPath
        self.entries = entries
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "history"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.historyPath = try c.decodeIfPresent(String.self, forKey: .historyPath) ?? ""
        self.entries = try c.decodeIfPresent([HistoryEntry].self, forKey: .entries) ?? []
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
    }
}

// MARK: - Upload Plan & Envelope

public struct ScanRootItem: Sendable, Codable, Identifiable, Equatable {
    public var id: String { root }

    public let root: String
    public let exists: Bool
    public let isDir: Bool
    public let fileCount: Int
    public let totalBytes: Int64
    public let missingCount: Int
    public let unreadableCount: Int
    public let unsupportedCount: Int

    enum CodingKeys: String, CodingKey {
        case root
        case exists
        case isDir = "is_dir"
        case fileCount = "file_count"
        case totalBytes = "total_bytes"
        case missingCount = "missing_count"
        case unreadableCount = "unreadable_count"
        case unsupportedCount = "unsupported_count"
    }

    public init(
        root: String,
        exists: Bool,
        isDir: Bool,
        fileCount: Int,
        totalBytes: Int64,
        missingCount: Int = 0,
        unreadableCount: Int = 0,
        unsupportedCount: Int = 0
    ) {
        self.root = root
        self.exists = exists
        self.isDir = isDir
        self.fileCount = fileCount
        self.totalBytes = totalBytes
        self.missingCount = missingCount
        self.unreadableCount = unreadableCount
        self.unsupportedCount = unsupportedCount
    }
}

public struct ScanIssueItem: Sendable, Codable, Identifiable, Equatable {
    public var id: String { "\(kind)|\(code)|\(path)" }

    public let root: String
    public let path: String
    public let kind: String
    public let code: String
    public let message: String

    enum CodingKeys: String, CodingKey {
        case root
        case path
        case kind
        case code
        case message
    }

    public init(
        root: String = "",
        path: String,
        kind: String,
        code: String,
        message: String
    ) {
        self.root = root
        self.path = path
        self.kind = kind
        self.code = code
        self.message = message
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.root = try c.decodeIfPresent(String.self, forKey: .root) ?? ""
        self.path = try c.decodeIfPresent(String.self, forKey: .path) ?? ""
        self.kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? ""
        self.code = try c.decodeIfPresent(String.self, forKey: .code) ?? ""
        self.message = try c.decodeIfPresent(String.self, forKey: .message) ?? ""
    }
}

public struct PlannedFileItem: Sendable, Codable, Identifiable, Equatable {
    public var id: String { path }

    public let path: String
    public let sizeBytes: Int64
    public let albumName: String
    public let deletePolicy: String

    public var fileName: String {
        URL(fileURLWithPath: path).lastPathComponent
    }

    enum CodingKeys: String, CodingKey {
        case path
        case sizeBytes = "size_bytes"
        case albumName = "album_name"
        case deletePolicy = "delete_policy"
    }

    public init(
        path: String,
        sizeBytes: Int64,
        albumName: String = "",
        deletePolicy: String = "keep"
    ) {
        self.path = path
        self.sizeBytes = sizeBytes
        self.albumName = albumName
        self.deletePolicy = deletePolicy
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.path = try c.decode(String.self, forKey: .path)
        self.sizeBytes = try c.decodeIfPresent(Int64.self, forKey: .sizeBytes) ?? 0
        self.albumName = try c.decodeIfPresent(String.self, forKey: .albumName) ?? ""
        self.deletePolicy = try c.decodeIfPresent(String.self, forKey: .deletePolicy) ?? "keep"
    }
}

public struct UploadPlanData: Sendable, Codable, Equatable {
    public let dryRun: Bool
    public let accountEmail: String
    public let totalFiles: Int
    public let totalBytes: Int64
    public let threads: Int
    public let quality: String
    public let albumMode: String
    public let albumName: String
    public let deletePolicy: String
    public let roots: [ScanRootItem]
    public let issues: [ScanIssueItem]
    public let files: [PlannedFileItem]

    enum CodingKeys: String, CodingKey {
        case dryRun = "dry_run"
        case accountEmail = "account_email"
        case totalFiles = "total_files"
        case totalBytes = "total_bytes"
        case threads
        case quality
        case albumMode = "album_mode"
        case albumName = "album_name"
        case deletePolicy = "delete_policy"
        case roots
        case issues
        case files
    }

    public init(
        dryRun: Bool = true,
        accountEmail: String = "",
        totalFiles: Int = 0,
        totalBytes: Int64 = 0,
        threads: Int = 1,
        quality: String = "Original (Pixel XL)",
        albumMode: String = "none",
        albumName: String = "",
        deletePolicy: String = "keep",
        roots: [ScanRootItem] = [],
        issues: [ScanIssueItem] = [],
        files: [PlannedFileItem] = []
    ) {
        self.dryRun = dryRun
        self.accountEmail = accountEmail
        self.totalFiles = totalFiles
        self.totalBytes = totalBytes
        self.threads = threads
        self.quality = quality
        self.albumMode = albumMode
        self.albumName = albumName
        self.deletePolicy = deletePolicy
        self.roots = roots
        self.issues = issues
        self.files = files
    }
}

public struct UploadTotals: Sendable, Codable, Equatable {
    public let total: Int
    public let uploaded: Int
    public let skipped: Int
    public let failed: Int
    public let cancelled: Int
    public let deleted: Int
    public let bytes: Int64

    public init(
        total: Int = 0,
        uploaded: Int = 0,
        skipped: Int = 0,
        failed: Int = 0,
        cancelled: Int = 0,
        deleted: Int = 0,
        bytes: Int64 = 0
    ) {
        self.total = total
        self.uploaded = uploaded
        self.skipped = skipped
        self.failed = failed
        self.cancelled = cancelled
        self.deleted = deleted
        self.bytes = bytes
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.total = try c.decodeIfPresent(Int.self, forKey: .total) ?? 0
        self.uploaded = try c.decodeIfPresent(Int.self, forKey: .uploaded) ?? 0
        self.skipped = try c.decodeIfPresent(Int.self, forKey: .skipped) ?? 0
        self.failed = try c.decodeIfPresent(Int.self, forKey: .failed) ?? 0
        self.cancelled = try c.decodeIfPresent(Int.self, forKey: .cancelled) ?? 0
        self.deleted = try c.decodeIfPresent(Int.self, forKey: .deleted) ?? 0
        self.bytes = try c.decodeIfPresent(Int64.self, forKey: .bytes) ?? 0
    }
}

public struct UploadFileResult: Sendable, Codable, Identifiable, Equatable {
    public var id: String { path }

    public let path: String
    public let status: String
    public let mediaKey: String?
    public let deleted: Bool
    public let reason: String?
    public let errorCode: String?
    public let error: String?

    enum CodingKeys: String, CodingKey {
        case path
        case status
        case mediaKey = "media_key"
        case deleted
        case reason
        case errorCode = "error_code"
        case error
    }

    public init(
        path: String,
        status: String,
        mediaKey: String? = nil,
        deleted: Bool = false,
        reason: String? = nil,
        errorCode: String? = nil,
        error: String? = nil
    ) {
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
        self.path = try c.decode(String.self, forKey: .path)
        self.status = try c.decode(String.self, forKey: .status)
        self.mediaKey = try c.decodeIfPresent(String.self, forKey: .mediaKey)
        self.deleted = try c.decodeIfPresent(Bool.self, forKey: .deleted) ?? false
        self.reason = try c.decodeIfPresent(String.self, forKey: .reason)
        self.errorCode = try c.decodeIfPresent(String.self, forKey: .errorCode)
        self.error = try c.decodeIfPresent(String.self, forKey: .error)
    }
}

public struct UploadEnvelope: Sendable, Codable, Equatable {
    public let schemaVersion: Int
    public let command: String
    public let ok: Bool
    public let startedAt: String
    public let durationMs: Int
    public let account: String?
    public let totals: UploadTotals
    public let results: [UploadFileResult]
    public let error: CLIErrorInfo?
    public let dryRun: Bool?
    public let plan: UploadPlanData?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case command
        case ok
        case startedAt = "started_at"
        case durationMs = "duration_ms"
        case account
        case totals
        case results
        case error
        case dryRun = "dry_run"
        case plan
    }

    public init(
        schemaVersion: Int = 1,
        command: String = "upload",
        ok: Bool = true,
        startedAt: String = "",
        durationMs: Int = 0,
        account: String? = nil,
        totals: UploadTotals = UploadTotals(),
        results: [UploadFileResult] = [],
        error: CLIErrorInfo? = nil,
        dryRun: Bool? = nil,
        plan: UploadPlanData? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.command = command
        self.ok = ok
        self.startedAt = startedAt
        self.durationMs = durationMs
        self.account = account
        self.totals = totals
        self.results = results
        self.error = error
        self.dryRun = dryRun
        self.plan = plan
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try c.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 1
        self.command = try c.decodeIfPresent(String.self, forKey: .command) ?? "upload"
        self.ok = try c.decodeIfPresent(Bool.self, forKey: .ok) ?? false
        self.startedAt = try c.decodeIfPresent(String.self, forKey: .startedAt) ?? ""
        self.durationMs = try c.decodeIfPresent(Int.self, forKey: .durationMs) ?? 0
        self.account = try c.decodeIfPresent(String.self, forKey: .account)
        self.totals = try c.decodeIfPresent(UploadTotals.self, forKey: .totals) ?? UploadTotals()
        self.results = try c.decodeIfPresent([UploadFileResult].self, forKey: .results) ?? []
        self.error = try c.decodeIfPresent(CLIErrorInfo.self, forKey: .error)
        self.dryRun = try c.decodeIfPresent(Bool.self, forKey: .dryRun)
        self.plan = try c.decodeIfPresent(UploadPlanData.self, forKey: .plan)
    }
}

// MARK: - Upload Request Options

public enum UploadQuality: String, Sendable, Codable, CaseIterable, Identifiable, Equatable {
    case original
    case saver
    case quota

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .original: return "Original (Pixel XL)"
        case .saver: return "Storage Saver (Pixel 2)"
        case .quota: return "Quota (Pixel 8)"
        }
    }
}

public enum AlbumMode: String, Sendable, Codable, CaseIterable, Identifiable, Equatable {
    case none
    case auto
    case custom

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .none: return "None"
        case .auto: return "Auto (by Folder)"
        case .custom: return "Custom Album"
        }
    }
}

public enum DeletePolicyMode: String, Sendable, Codable, CaseIterable, Identifiable, Equatable {
    case keep = "keep"
    case deleteVerified = "delete_verified"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .keep: return "Keep Local Files"
        case .deleteVerified: return "Delete After Verified Upload"
        }
    }

    public var isDestructive: Bool {
        self == .deleteVerified
    }

    public static func parse(_ raw: String) -> DeletePolicyMode {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "delete_verified", "verified", "true", "1", "yes", "on":
            return .deleteVerified
        default:
            return .keep
        }
    }
}

public struct UploadRequestOptions: Sendable, Codable, Equatable {
    public var paths: [String]
    public var account: String?
    public var recursive: Bool
    public var threads: Int
    public var quality: UploadQuality
    public var albumMode: AlbumMode
    public var customAlbumName: String
    public var force: Bool
    public var deletePolicy: DeletePolicyMode
    public var sortSize: Bool
    public var stage: Bool
    public var proxy: String?

    public init(
        paths: [String],
        account: String? = nil,
        recursive: Bool = false,
        threads: Int = 0,
        quality: UploadQuality = .original,
        albumMode: AlbumMode = .none,
        customAlbumName: String = "",
        force: Bool = false,
        deletePolicy: DeletePolicyMode = .keep,
        sortSize: Bool = false,
        stage: Bool = false,
        proxy: String? = nil
    ) {
        self.paths = paths
        self.account = account
        self.recursive = recursive
        self.threads = threads
        self.quality = quality
        self.albumMode = albumMode
        self.customAlbumName = customAlbumName
        self.force = force
        self.deletePolicy = deletePolicy
        self.sortSize = sortSize
        self.stage = stage
        self.proxy = proxy
    }
}

// MARK: - Offline Auth Line Validator

/// Offline validation result for a pasted Android Google Photos auth string.
/// Intentionally never stores or exposes `Token`, `androidId`, or the raw input string.
public struct AuthLineValidationResult: Sendable, Equatable {
    public let isValid: Bool
    public let email: String?
    public let hasAndroidId: Bool
    public let hasToken: Bool
    public let service: String?
    public let shortService: String
    public let isUserInfoProfile: Bool
    public let missingFields: [String]
    public let errorCode: String?
    public let message: String

    public init(
        isValid: Bool,
        email: String?,
        hasAndroidId: Bool,
        hasToken: Bool,
        service: String?,
        shortService: String,
        isUserInfoProfile: Bool,
        missingFields: [String],
        errorCode: String?,
        message: String
    ) {
        self.isValid = isValid
        self.email = email
        self.hasAndroidId = hasAndroidId
        self.hasToken = hasToken
        self.service = service
        self.shortService = shortService
        self.isUserInfoProfile = isUserInfoProfile
        self.missingFields = missingFields
        self.errorCode = errorCode
        self.message = message
    }
}

public enum AuthLineValidator {
    /// Mirrors `gphotos/config.py`'s `parse_auth_params` and `validate_auth_string`
    /// (and `gphotos/auth.py`'s `androidId`/`android_id` handling) offline without exposing secrets.
    public static func validate(_ raw: String) -> AuthLineValidationResult {
        let cleaned = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else {
            return AuthLineValidationResult(
                isValid: false,
                email: nil,
                hasAndroidId: false,
                hasToken: false,
                service: nil,
                shortService: "-",
                isUserInfoProfile: false,
                missingFields: ["androidId", "Email", "Token", "service"],
                errorCode: "auth_invalid",
                message: "Auth string is empty."
            )
        }

        let params = parseFormParams(cleaned)
        let androidId = params["androidId"] ?? params["android_id"] ?? ""
        let email = params["Email"] ?? ""
        let token = params["Token"] ?? ""
        let service = params["service"] ?? ""

        let hasAndroidId = !androidId.isEmpty
        let hasToken = !token.isEmpty
        let resolvedEmail: String? = email.isEmpty ? nil : email
        let resolvedService: String? = service.isEmpty ? nil : service
        let shortService = CredentialSummary.compactServiceLabel(resolvedService)
        let isUserInfoProfile = service.contains("userinfo.profile")

        var missing: [String] = []
        if !hasAndroidId { missing.append("androidId") }
        if resolvedEmail == nil { missing.append("Email") }
        if !hasToken { missing.append("Token") }
        if resolvedService == nil { missing.append("service") }

        if !missing.isEmpty {
            return AuthLineValidationResult(
                isValid: false,
                email: resolvedEmail,
                hasAndroidId: hasAndroidId,
                hasToken: hasToken,
                service: resolvedService,
                shortService: shortService,
                isUserInfoProfile: isUserInfoProfile,
                missingFields: missing,
                errorCode: "auth_invalid",
                message: "Missing required field(s): \(missing.joined(separator: ", "))."
            )
        }

        if isUserInfoProfile {
            return AuthLineValidationResult(
                isValid: false,
                email: resolvedEmail,
                hasAndroidId: hasAndroidId,
                hasToken: hasToken,
                service: resolvedService,
                shortService: shortService,
                isUserInfoProfile: true,
                missingFields: [],
                errorCode: "auth_scope",
                message: "Rejected 'userinfo.profile' service; Google Photos upload requires a 'photos.native' service."
            )
        }

        if !service.contains("photos.native") {
            return AuthLineValidationResult(
                isValid: false,
                email: resolvedEmail,
                hasAndroidId: hasAndroidId,
                hasToken: hasToken,
                service: resolvedService,
                shortService: shortService,
                isUserInfoProfile: false,
                missingFields: [],
                errorCode: "auth_scope",
                message: "Unsupported service '\(shortService)'; expected a 'photos.native' service."
            )
        }

        return AuthLineValidationResult(
            isValid: true,
            email: resolvedEmail,
            hasAndroidId: hasAndroidId,
            hasToken: hasToken,
            service: resolvedService,
            shortService: shortService,
            isUserInfoProfile: false,
            missingFields: [],
            errorCode: nil,
            message: "Valid photos.native credential for \(resolvedEmail ?? "account")."
        )
    }

    private static func parseFormParams(_ input: String) -> [String: String] {
        var result: [String: String] = [:]
        for pair in input.split(separator: "&", omittingEmptySubsequences: true) {
            guard let eqIdx = pair.firstIndex(of: "=") else { continue }
            let rawKey = String(pair[..<eqIdx])
            let rawVal = String(pair[pair.index(after: eqIdx)...])
            let key = decodeFormComponent(rawKey)
            let val = decodeFormComponent(rawVal).trimmingCharacters(in: .whitespacesAndNewlines)
            guard !key.isEmpty, !val.isEmpty else { continue }
            if result[key] == nil {
                result[key] = val
            }
        }
        return result
    }

    private static func decodeFormComponent(_ raw: String) -> String {
        let withSpaces = raw.replacingOccurrences(of: "+", with: " ")
        return withSpaces.removingPercentEncoding ?? withSpaces
    }
}

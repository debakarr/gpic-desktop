import Darwin
import Foundation
import os

// MARK: - Executable Resolution & Errors

public struct CLIExecutableResolution: Sendable, Equatable {
    public let executableURL: URL
    public let prefixArguments: [String]
    public let source: String

    public init(executableURL: URL, prefixArguments: [String] = [], source: String) {
        self.executableURL = executableURL
        self.prefixArguments = prefixArguments
        self.source = source
    }

    public var displayPath: String {
        if prefixArguments.isEmpty {
            return executableURL.path
        }
        return ([executableURL.path] + prefixArguments).joined(separator: " ")
    }
}

public enum GpicCLIError: Error, LocalizedError, Sendable, Equatable {
    case executableNotFound(String)
    case launchFailed(String)
    case commandFailed(exitCode: Int, stderr: String, stdout: String)
    case invalidJSON(command: String, details: String, stderr: String)

    public var errorDescription: String? {
        switch self {
        case .executableNotFound(let message):
            return message
        case .launchFailed(let message):
            return "Failed to launch gpic: \(message)"
        case .commandFailed(let exitCode, let stderr, let stdout):
            let detail = !stderr.isEmpty ? stderr : stdout
            if detail.isEmpty {
                return "gpic exited with status \(exitCode)."
            }
            return "gpic exited with status \(exitCode): \(detail)"
        case .invalidJSON(let command, let details, let stderr):
            if stderr.isEmpty {
                return "Invalid JSON from 'gpic \(command)': \(details)"
            }
            return "Invalid JSON from 'gpic \(command)': \(details) (\(stderr))"
        }
    }
}

private struct ProcessOutput: Sendable {
    let exitCode: Int
    let stdout: Data
    let stderr: Data
}

private struct InterruptState: Sendable {
    var pid: pid_t?
    var finished: Bool = false
    var cancelRequested: Bool = false
}

// MARK: - GpicCLI Actor

public actor GpicCLI {
    private var customExecutablePath: String?

    public init(customExecutablePath: String? = nil) {
        self.customExecutablePath = customExecutablePath
    }

    public func setCustomExecutablePath(_ path: String?) {
        let trimmed = path?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.customExecutablePath = (trimmed?.isEmpty == false) ? trimmed : nil
    }

    public func resolvedExecutable() -> CLIExecutableResolution {
        Self.resolveExecutable(customPath: customExecutablePath)
    }

    // MARK: - Pure Testable Helpers

    /// Resolves `gpic` executable path in deterministic precedence order:
    /// 1. Explicit custom path
    /// 2. Repo `.venv/bin/gpic` walking up from executable / bundle / current working directory
    /// 3. `~/.local/bin/gpic`
    /// 4. `/opt/homebrew/bin/gpic`
    /// 5. `/usr/local/bin/gpic`
    /// 6. `/usr/bin/env gpic`
    public static func resolveExecutable(
        customPath: String? = nil,
        searchStartDirectories: [URL]? = nil,
        homeDirectory: URL = FileManager.default.homeDirectoryForCurrentUser,
        fileManager: FileManager = .default
    ) -> CLIExecutableResolution {
        if let rawCustom = customPath?.trimmingCharacters(in: .whitespacesAndNewlines), !rawCustom.isEmpty {
            let expanded = (rawCustom as NSString).expandingTildeInPath
            if fileManager.isExecutableFile(atPath: expanded) {
                return CLIExecutableResolution(
                    executableURL: URL(fileURLWithPath: expanded),
                    prefixArguments: [],
                    source: "custom"
                )
            }
        }

        let startDirs: [URL]
        if let provided = searchStartDirectories {
            startDirs = provided
        } else {
            var discovered: [URL] = []
            if let arg0 = CommandLine.arguments.first, !arg0.isEmpty {
                let execURL = URL(fileURLWithPath: arg0).standardizedFileURL.deletingLastPathComponent()
                discovered.append(execURL)
            }
            discovered.append(Bundle.main.bundleURL.standardizedFileURL)
            discovered.append(URL(fileURLWithPath: fileManager.currentDirectoryPath).standardizedFileURL)
            startDirs = discovered
        }

        var visited = Set<String>()
        for startDir in startDirs {
            var current = startDir.standardizedFileURL
            for _ in 0..<12 {
                let pathKey = current.path
                if visited.insert(pathKey).inserted {
                    let candidate = current.appendingPathComponent(".venv/bin/gpic")
                    if fileManager.isExecutableFile(atPath: candidate.path) {
                        return CLIExecutableResolution(
                            executableURL: candidate,
                            prefixArguments: [],
                            source: "venv"
                        )
                    }
                }
                let parent = current.deletingLastPathComponent()
                if parent.path == current.path {
                    break
                }
                current = parent
            }
        }

        let standardCandidates: [(URL, String)] = [
            (homeDirectory.appendingPathComponent(".local/bin/gpic"), "local"),
            (URL(fileURLWithPath: "/opt/homebrew/bin/gpic"), "homebrew"),
            (URL(fileURLWithPath: "/usr/local/bin/gpic"), "usr-local"),
        ]

        for (candidate, source) in standardCandidates {
            if fileManager.isExecutableFile(atPath: candidate.path) {
                return CLIExecutableResolution(
                    executableURL: candidate,
                    prefixArguments: [],
                    source: source
                )
            }
        }

        return CLIExecutableResolution(
            executableURL: URL(fileURLWithPath: "/usr/bin/env"),
            prefixArguments: ["gpic"],
            source: "env"
        )
    }

    /// Pure deterministic builder for `gpic upload` arguments.
    public static func buildUploadArgs(
        options: UploadRequestOptions,
        dryRun: Bool,
        jsonLines: Bool
    ) -> [String] {
        var args: [String] = ["upload"]

        if dryRun {
            args.append("--dry-run")
            args.append(jsonLines ? "--json-lines" : "--json")
        } else {
            args.append(jsonLines ? "--json-lines" : "--json")
            args.append("--yes")
        }

        if options.recursive {
            args.append("-r")
        }

        if options.threads > 0 {
            args.append("-t")
            args.append(String(min(options.threads, 32)))
        }

        if let account = options.account?.trimmingCharacters(in: .whitespacesAndNewlines), !account.isEmpty {
            args.append("--account")
            args.append(account)
        }

        switch options.quality {
        case .original:
            break
        case .saver:
            args.append("--saver")
        case .quota:
            args.append("--quota")
        }

        switch options.albumMode {
        case .none:
            break
        case .auto:
            args.append("-a")
            args.append("AUTO")
        case .custom:
            let name = options.customAlbumName.trimmingCharacters(in: .whitespacesAndNewlines)
            if !name.isEmpty {
                args.append("-a")
                args.append(name)
            }
        }

        if options.force {
            args.append("-f")
        }

        if options.deletePolicy == .deleteVerified {
            args.append("-d")
        }

        if options.sortSize {
            args.append("--sort-size")
        }

        if options.stage {
            args.append("--stage")
        }

        if let proxy = options.proxy?.trimmingCharacters(in: .whitespacesAndNewlines), !proxy.isEmpty {
            args.append("--proxy")
            args.append(proxy)
        }

        if options.paths.contains(where: { $0.hasPrefix("-") }) {
            args.append("--")
        }
        args.append(contentsOf: options.paths)
        return args
    }

    // MARK: - Subcommands

    public func version() async throws -> VersionResponse {
        try await runJSON(["version", "--json"], commandLabel: "version")
    }

    public func status() async throws -> StatusResponse {
        try await runJSON(["status", "--json"], commandLabel: "status")
    }

    public func doctor(online: Bool = false, account: String? = nil) async throws -> DoctorResponse {
        var args = ["doctor", "--json"]
        if online {
            args.append("--online")
        }
        if let acct = account?.trimmingCharacters(in: .whitespacesAndNewlines), !acct.isEmpty {
            args.append("--account")
            args.append(acct)
        }
        return try await runJSON(args, commandLabel: "doctor")
    }

    public func listCredentials() async throws -> CredsListResponse {
        try await runJSON(["creds", "list", "--json"], commandLabel: "creds list")
    }

    /// Adds a credential by piping it exclusively over stdin to `gpic creds add --stdin`.
    /// Never passes credentials via CLI arguments or environment variables.
    public func addCredential(authString: String) async throws -> String {
        let payload = Data((authString + "\n").utf8)
        let output = try await runProcess(arguments: ["creds", "add", "--stdin"], stdinData: payload)
        let stdoutText = SecretRedactor.redact(String(decoding: output.stdout, as: UTF8.self))
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let stderrText = SecretRedactor.redact(String(decoding: output.stderr, as: UTF8.self))
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if output.exitCode != 0 {
            throw GpicCLIError.commandFailed(
                exitCode: output.exitCode,
                stderr: stderrText,
                stdout: stdoutText
            )
        }
        return stdoutText
    }

    public func setActiveAccount(email: String) async throws {
        try await runExpectSuccess(["creds", "set", email])
    }

    public func removeAccount(email: String) async throws {
        try await runExpectSuccess(["creds", "remove", "--yes", email])
    }

    public func configShow() async throws -> ConfigShowResponse {
        try await runJSON(["config", "show", "--json"], commandLabel: "config show")
    }

    public func configSet(key: String, value: String) async throws {
        try await runExpectSuccess(["config", "set", key, value])
    }

    public func history(limit: Int = 20) async throws -> HistoryResponse {
        let clampedLimit = max(1, limit)
        return try await runJSON(["history", "--limit", "\(clampedLimit)", "--json"], commandLabel: "history")
    }

    public func dryRunPlan(options: UploadRequestOptions) async throws -> UploadEnvelope {
        let args = Self.buildUploadArgs(options: options, dryRun: true, jsonLines: false)
        return try await runJSON(args, commandLabel: "upload --dry-run")
    }

    // MARK: - Streaming Upload

    /// Launches `gpic upload --json-lines --yes ...` and streams parsed `NDJSONEvent` values.
    /// Calling `cancel()` delivers `SIGINT` (`Darwin.kill(pid, SIGINT)`) so `gpic` flushes
    /// its resume cache and emits a final `run_end` summary.
    public func startUpload(
        options: UploadRequestOptions
    ) -> (stream: AsyncThrowingStream<NDJSONEvent, Error>, cancel: @Sendable () -> Void) {
        let resolution = resolvedExecutable()
        let args = resolution.prefixArguments + Self.buildUploadArgs(options: options, dryRun: false, jsonLines: true)
        let interruptLock = OSAllocatedUnfairLock(initialState: InterruptState())

        let cancelClosure: @Sendable () -> Void = {
            let pidToSignal: pid_t? = interruptLock.withLock { state in
                state.cancelRequested = true
                guard !state.finished else { return nil }
                return state.pid
            }
            if let pid = pidToSignal, pid > 0 {
                _ = Darwin.kill(pid, SIGINT)
            }
        }

        let stream = AsyncThrowingStream<NDJSONEvent, Error> { continuation in
            continuation.onTermination = { termination in
                if case .cancelled = termination {
                    cancelClosure()
                }
            }

            let launchQueue = DispatchQueue(label: "com.gpic.cli.upload.launch", qos: .userInitiated)
            launchQueue.async {
                let process = Process()
                process.executableURL = resolution.executableURL
                process.arguments = args
                process.environment = Self.subprocessEnvironment()
                process.standardInput = FileHandle.nullDevice

                let stdoutPipe = Pipe()
                let stderrPipe = Pipe()
                process.standardOutput = stdoutPipe
                process.standardError = stderrPipe

                do {
                    try process.run()
                } catch {
                    interruptLock.withLock { state in
                        state.finished = true
                        state.pid = nil
                    }
                    continuation.finish(
                        throwing: GpicCLIError.launchFailed(
                            SecretRedactor.redact(error.localizedDescription)
                        )
                    )
                    return
                }

                let pid = process.processIdentifier
                let shouldInterruptImmediately: Bool = interruptLock.withLock { state in
                    state.pid = pid
                    return state.cancelRequested
                }
                if shouldInterruptImmediately, pid > 0 {
                    _ = Darwin.kill(pid, SIGINT)
                }

                let stderrLimitBytes = 256 * 1024
                let stderrLock = OSAllocatedUnfairLock(initialState: Data())
                let group = DispatchGroup()

                // Drain stderr concurrently to prevent 64 KB pipe deadlock.
                group.enter()
                let stderrQueue = DispatchQueue(label: "com.gpic.cli.upload.stderr", qos: .utility)
                stderrQueue.async {
                    let handle = stderrPipe.fileHandleForReading
                    defer {
                        try? handle.close()
                        group.leave()
                    }
                    while true {
                        let chunk = handle.availableData
                        if chunk.isEmpty { break }
                        stderrLock.withLock { data in
                            let remaining = stderrLimitBytes - data.count
                            if remaining > 0 {
                                data.append(chunk.prefix(remaining))
                            }
                        }
                    }
                }

                // Read stdout incrementally via NDJSONLineBuffer until EOF.
                let stdoutHandle = stdoutPipe.fileHandleForReading
                var lineBuffer = NDJSONLineBuffer()
                var sawRunEnd = false
                var parseFailure: Error?

                while true {
                    let chunk = stdoutHandle.availableData
                    if chunk.isEmpty { break }
                    let lines = lineBuffer.append(chunk)
                    for line in lines {
                        do {
                            let event = try NDJSONParser.parseLine(line)
                            if case .runEnd = event {
                                sawRunEnd = true
                            }
                            continuation.yield(event)
                        } catch {
                            parseFailure = GpicCLIError.invalidJSON(
                                command: "upload --json-lines",
                                details: SecretRedactor.redact(error.localizedDescription),
                                stderr: ""
                            )
                        }
                    }
                }

                if let trailing = lineBuffer.flush() {
                    do {
                        let event = try NDJSONParser.parseLine(trailing)
                        if case .runEnd = event {
                            sawRunEnd = true
                        }
                        continuation.yield(event)
                    } catch {
                        if parseFailure == nil {
                            parseFailure = GpicCLIError.invalidJSON(
                                command: "upload --json-lines",
                                details: SecretRedactor.redact(error.localizedDescription),
                                stderr: ""
                            )
                        }
                    }
                }
                try? stdoutHandle.close()

                process.waitUntilExit()
                group.wait()

                interruptLock.withLock { state in
                    state.finished = true
                    state.pid = nil
                }

                let exitCode = Int(process.terminationStatus)
                let stderrText = SecretRedactor.redact(
                    String(decoding: stderrLock.withLock { $0 }, as: UTF8.self)
                ).trimmingCharacters(in: .whitespacesAndNewlines)

                if sawRunEnd {
                    continuation.finish()
                } else if let parseFailure {
                    if exitCode != 0, !stderrText.isEmpty {
                        continuation.finish(
                            throwing: GpicCLIError.commandFailed(
                                exitCode: exitCode,
                                stderr: stderrText,
                                stdout: ""
                            )
                        )
                    } else {
                        continuation.finish(throwing: parseFailure)
                    }
                } else if exitCode != 0 {
                    continuation.finish(
                        throwing: GpicCLIError.commandFailed(
                            exitCode: exitCode,
                            stderr: stderrText,
                            stdout: ""
                        )
                    )
                } else {
                    continuation.finish()
                }
            }
        }

        return (stream, cancelClosure)
    }

    // MARK: - Internal Subprocess Execution

    private static func subprocessEnvironment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        env["NO_COLOR"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        return env
    }

    private func runExpectSuccess(_ arguments: [String]) async throws {
        let output = try await runProcess(arguments: arguments, stdinData: nil)
        if output.exitCode != 0 {
            let stdoutText = SecretRedactor.redact(String(decoding: output.stdout, as: UTF8.self))
                .trimmingCharacters(in: .whitespacesAndNewlines)
            let stderrText = SecretRedactor.redact(String(decoding: output.stderr, as: UTF8.self))
                .trimmingCharacters(in: .whitespacesAndNewlines)
            throw GpicCLIError.commandFailed(
                exitCode: output.exitCode,
                stderr: stderrText,
                stdout: stdoutText
            )
        }
    }

    private func runJSON<T: Decodable & Sendable>(
        _ arguments: [String],
        commandLabel: String
    ) async throws -> T {
        let output = try await runProcess(arguments: arguments, stdinData: nil)
        let decoder = JSONDecoder()

        if !output.stdout.isEmpty {
            do {
                return try decoder.decode(T.self, from: output.stdout)
            } catch let decodeError {
                let stderrText = SecretRedactor.redact(String(decoding: output.stderr, as: UTF8.self))
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                let stdoutText = SecretRedactor.redact(String(decoding: output.stdout, as: UTF8.self))
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                if output.exitCode != 0 {
                    throw GpicCLIError.commandFailed(
                        exitCode: output.exitCode,
                        stderr: stderrText,
                        stdout: stdoutText
                    )
                }
                throw GpicCLIError.invalidJSON(
                    command: commandLabel,
                    details: SecretRedactor.redact(decodeError.localizedDescription),
                    stderr: stderrText
                )
            }
        }

        let stderrText = SecretRedactor.redact(String(decoding: output.stderr, as: UTF8.self))
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if output.exitCode != 0 {
            throw GpicCLIError.commandFailed(
                exitCode: output.exitCode,
                stderr: stderrText,
                stdout: ""
            )
        }
        throw GpicCLIError.invalidJSON(
            command: commandLabel,
            details: "Empty stdout.",
            stderr: stderrText
        )
    }

    private func runProcess(arguments: [String], stdinData: Data?) async throws -> ProcessOutput {
        let resolution = resolvedExecutable()
        let fullArgs = resolution.prefixArguments + arguments

        return try await withCheckedThrowingContinuation { continuation in
            let queue = DispatchQueue(label: "com.gpic.cli.run", qos: .userInitiated)
            queue.async {
                let process = Process()
                process.executableURL = resolution.executableURL
                process.arguments = fullArgs
                process.environment = Self.subprocessEnvironment()

                let stdoutPipe = Pipe()
                let stderrPipe = Pipe()
                process.standardOutput = stdoutPipe
                process.standardError = stderrPipe

                let stdinPipe: Pipe?
                if stdinData != nil {
                    let pipe = Pipe()
                    process.standardInput = pipe
                    stdinPipe = pipe
                } else {
                    process.standardInput = FileHandle.nullDevice
                    stdinPipe = nil
                }

                do {
                    try process.run()
                } catch {
                    continuation.resume(
                        throwing: GpicCLIError.launchFailed(
                            SecretRedactor.redact(error.localizedDescription)
                        )
                    )
                    return
                }

                let group = DispatchGroup()
                let stdoutLock = OSAllocatedUnfairLock(initialState: Data())
                let stderrLock = OSAllocatedUnfairLock(initialState: Data())

                if let stdinPipe, let stdinData {
                    group.enter()
                    DispatchQueue.global(qos: .userInitiated).async {
                        let writer = stdinPipe.fileHandleForWriting
                        defer {
                            try? writer.close()
                            group.leave()
                        }
                        try? writer.write(contentsOf: stdinData)
                    }
                }

                group.enter()
                DispatchQueue.global(qos: .userInitiated).async {
                    let reader = stdoutPipe.fileHandleForReading
                    defer {
                        try? reader.close()
                        group.leave()
                    }
                    let data = reader.readDataToEndOfFile()
                    stdoutLock.withLock { $0 = data }
                }

                group.enter()
                DispatchQueue.global(qos: .utility).async {
                    let reader = stderrPipe.fileHandleForReading
                    defer {
                        try? reader.close()
                        group.leave()
                    }
                    let data = reader.readDataToEndOfFile()
                    stderrLock.withLock { $0 = data }
                }

                process.waitUntilExit()
                group.wait()

                continuation.resume(
                    returning: ProcessOutput(
                        exitCode: Int(process.terminationStatus),
                        stdout: stdoutLock.withLock { $0 },
                        stderr: stderrLock.withLock { $0 }
                    )
                )
            }
        }
    }
}

import AppKit
import Foundation
import ImageIO
import UniformTypeIdentifiers
import XCTest
@testable import GPicCore

final class GPicCoreTests: XCTestCase {
    private let decoder = JSONDecoder()

    // MARK: - JSON Schema v1 Decoding Tests

    func testDecodeVersionResponse() throws {
        let json = """
        {
          "schema_version": 1,
          "command": "version",
          "ok": true,
          "name": "gpic",
          "version": "0.3.0"
        }
        """
        let resp = try decoder.decode(VersionResponse.self, from: Data(json.utf8))
        XCTAssertEqual(resp.schemaVersion, 1)
        XCTAssertEqual(resp.command, "version")
        XCTAssertTrue(resp.ok)
        XCTAssertEqual(resp.name, "gpic")
        XCTAssertEqual(resp.version, "0.3.0")
        XCTAssertNil(resp.error)
    }

    func testDecodeStatusResponseWithAndWithoutLastRun() throws {
        let jsonNullRun = """
        {
          "schema_version": 1,
          "command": "status",
          "ok": true,
          "active_account": "alice@example.com",
          "accounts_count": 2,
          "config_path": "/Users/alice/Library/Application Support/gpic/config.json",
          "last_run_path": "/Users/alice/Library/Application Support/gpic/last_run.json",
          "last_run": null,
          "resumable_sessions": 1,
          "resume_cache_path": "/Users/alice/Library/Caches/gpic/upload_cache.json"
        }
        """
        let resp1 = try decoder.decode(StatusResponse.self, from: Data(jsonNullRun.utf8))
        XCTAssertEqual(resp1.schemaVersion, 1)
        XCTAssertTrue(resp1.ok)
        XCTAssertEqual(resp1.activeAccount, "alice@example.com")
        XCTAssertEqual(resp1.accountsCount, 2)
        XCTAssertNil(resp1.lastRun)
        XCTAssertEqual(resp1.resumableSessions, 1)

        let jsonWithRun = """
        {
          "schema_version": 1,
          "command": "status",
          "ok": true,
          "active_account": "alice@example.com",
          "accounts_count": 1,
          "config_path": "/tmp/config.json",
          "last_run_path": "/tmp/last_run.json",
          "last_run": {
            "timestamp": "2026-12-01T12:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 5,
            "uploaded": 4,
            "skipped": 1,
            "failed": 0,
            "cancelled": 0,
            "deleted": 2,
            "total_bytes": 12345678,
            "elapsed_seconds": 3.45,
            "status": "completed"
          },
          "resumable_sessions": 0,
          "resume_cache_path": "/tmp/upload_cache.json"
        }
        """
        let resp2 = try decoder.decode(StatusResponse.self, from: Data(jsonWithRun.utf8))
        XCTAssertEqual(resp2.lastRun?.uploaded, 4)
        XCTAssertEqual(resp2.lastRun?.deleted, 2)
        XCTAssertEqual(resp2.lastRun?.totalBytes, 12_345_678)
        XCTAssertEqual(resp2.lastRun?.status, "completed")
    }

    func testDecodeDoctorResponse() throws {
        let json = """
        {
          "schema_version": 1,
          "command": "doctor",
          "ok": false,
          "online": true,
          "checks": [
            {
              "name": "config_file",
              "status": "ok",
              "message": "Loaded /path/to/config.json",
              "hint": null
            },
            {
              "name": "tui_dependency",
              "status": "warn",
              "message": "textual not installed",
              "hint": "Install TUI support"
            },
            {
              "name": "online_auth",
              "status": "error",
              "message": "Auth endpoint returned HTTP 403 Forbidden",
              "hint": "Capture a photos.native credential"
            }
          ],
          "summary": {
            "ok": 1,
            "warn": 1,
            "error": 1
          },
          "error": {
            "code": "auth_scope",
            "message": "Auth endpoint returned HTTP 403 Forbidden",
            "hint": "Capture a photos.native credential"
          }
        }
        """
        let resp = try decoder.decode(DoctorResponse.self, from: Data(json.utf8))
        XCTAssertFalse(resp.ok)
        XCTAssertTrue(resp.online)
        XCTAssertEqual(resp.checks.count, 3)
        XCTAssertTrue(resp.checks[0].isOK)
        XCTAssertTrue(resp.checks[1].isWarning)
        XCTAssertTrue(resp.checks[2].isError)
        XCTAssertEqual(resp.summary, DoctorSummary(ok: 1, warn: 1, error: 1))
        XCTAssertEqual(resp.error?.code, "auth_scope")
    }

    func testDecodeCredsListResponseAndHelpers() throws {
        let json = """
        {
          "schema_version": 1,
          "command": "creds list",
          "ok": true,
          "active_account": "alice@example.com",
          "credentials": [
            {
              "email": "alice@example.com",
              "active": true,
              "token_present": true,
              "service": "oauth2:https://www.googleapis.com/auth/photos.native",
              "last_used": "2026-12-01T10:00:00+00:00"
            },
            {
              "email": "bob@example.com",
              "active": false,
              "token_present": true,
              "service": "oauth2:https://www.googleapis.com/auth/userinfo.profile",
              "last_used": null
            },
            {
              "email": "carol@example.com",
              "active": false,
              "token_present": false,
              "service": "oauth2:https://www.googleapis.com/auth/photos.native",
              "last_used": null
            },
            {
              "email": "dave@example.com",
              "active": false,
              "token_present": true,
              "service": null,
              "last_used": null
            }
          ]
        }
        """
        let resp = try decoder.decode(CredsListResponse.self, from: Data(json.utf8))
        XCTAssertTrue(resp.ok)
        XCTAssertEqual(resp.activeAccount, "alice@example.com")
        XCTAssertEqual(resp.credentials.count, 4)

        XCTAssertEqual(resp.credentials[0].shortService, "photos.native")
        XCTAssertTrue(resp.credentials[0].isPhotosNativeValid)

        XCTAssertEqual(resp.credentials[1].shortService, "userinfo.profile")
        XCTAssertFalse(resp.credentials[1].isPhotosNativeValid)

        XCTAssertEqual(resp.credentials[2].shortService, "photos.native")
        XCTAssertFalse(resp.credentials[2].isPhotosNativeValid) // token missing

        XCTAssertEqual(resp.credentials[3].shortService, "-")
        XCTAssertFalse(resp.credentials[3].isPhotosNativeValid)
    }

    func testDecodeConfigShowResponseResilientTypes() throws {
        let jsonStringValues = """
        {
          "schema_version": 1,
          "command": "config show",
          "ok": true,
          "config_path": "/tmp/config.json",
          "values": {
            "account": "alice@example.com",
            "threads": "6",
            "recursive": "true",
            "quality": "saver",
            "proxy": "http://127.0.0.1:8080",
            "delete": "delete_verified"
          }
        }
        """
        let respStr = try decoder.decode(ConfigShowResponse.self, from: Data(jsonStringValues.utf8))
        XCTAssertTrue(respStr.ok)
        XCTAssertEqual(respStr.configPath, "/tmp/config.json")
        XCTAssertEqual(respStr.values.account, "alice@example.com")
        XCTAssertEqual(respStr.values.threads, 6)
        XCTAssertTrue(respStr.values.recursive)
        XCTAssertEqual(respStr.values.uploadQuality, .saver)
        XCTAssertEqual(respStr.values.proxy, "http://127.0.0.1:8080")
        XCTAssertEqual(respStr.values.deletePolicy, .deleteVerified)

        let jsonNativeTypes = """
        {
          "schema_version": 1,
          "command": "config show",
          "ok": true,
          "config_path": "/tmp/config.json",
          "values": {
            "account": null,
            "threads": 4,
            "recursive": false,
            "quality": "quota",
            "proxy": "",
            "delete": true
          }
        }
        """
        let respNative = try decoder.decode(ConfigShowResponse.self, from: Data(jsonNativeTypes.utf8))
        XCTAssertEqual(respNative.values.account, "")
        XCTAssertEqual(respNative.values.threads, 4)
        XCTAssertFalse(respNative.values.recursive)
        XCTAssertEqual(respNative.values.uploadQuality, .quota)
        XCTAssertEqual(respNative.values.deletePolicy, .deleteVerified)
    }

    func testDecodeHistoryResponse() throws {
        let json = """
        {
          "schema_version": 1,
          "command": "history",
          "ok": true,
          "history_path": "/Users/alice/Library/Application Support/gpic/run_history.json",
          "entries": [
            {
              "timestamp": "2026-12-01T12:00:00+00:00",
              "account_email": "alice@example.com",
              "total_files": 10,
              "uploaded": 8,
              "skipped": 1,
              "failed": 1,
              "cancelled": 0,
              "deleted": 0,
              "total_bytes": 52428800,
              "elapsed_seconds": 14.2,
              "status": "completed_with_errors",
              "roots": ["/Users/alice/Photos/Trip"],
              "failed_paths": ["/Users/alice/Photos/Trip/bad.mp4"],
              "output_dir": "/Users/alice/Photos/Trip"
            },
            {
              "timestamp": "2026-11-30T09:30:00+00:00",
              "account_email": "alice@example.com",
              "total_files": 3,
              "uploaded": 3,
              "skipped": 0,
              "failed": 0,
              "cancelled": 0,
              "deleted": 3,
              "total_bytes": 9000000,
              "elapsed_seconds": 2.5,
              "status": "completed"
            }
          ]
        }
        """
        let resp = try decoder.decode(HistoryResponse.self, from: Data(json.utf8))
        XCTAssertTrue(resp.ok)
        XCTAssertEqual(resp.entries.count, 2)
        XCTAssertEqual(resp.entries[0].failedPaths, ["/Users/alice/Photos/Trip/bad.mp4"])
        XCTAssertEqual(resp.entries[0].roots, ["/Users/alice/Photos/Trip"])
        XCTAssertEqual(resp.entries[0].outputDir, "/Users/alice/Photos/Trip")
        XCTAssertEqual(resp.entries[1].roots, [])
        XCTAssertEqual(resp.entries[1].failedPaths, [])
        XCTAssertEqual(resp.entries[1].deleted, 3)
    }

    func testDecodeUploadDryRunEnvelope() throws {
        let json = """
        {
          "schema_version": 1,
          "command": "upload",
          "ok": true,
          "started_at": "2026-12-01T12:00:00Z",
          "duration_ms": 42,
          "account": "alice@example.com",
          "totals": {
            "total": 2,
            "uploaded": 0,
            "skipped": 0,
            "failed": 0,
            "cancelled": 0,
            "deleted": 0,
            "bytes": 3500000
          },
          "results": [],
          "error": null,
          "dry_run": true,
          "plan": {
            "dry_run": true,
            "account_email": "alice@example.com",
            "total_files": 2,
            "total_bytes": 3500000,
            "threads": 4,
            "quality": "Original (Pixel XL)",
            "album_mode": "auto",
            "album_name": "",
            "delete_policy": "keep",
            "roots": [
              {
                "root": "/Users/alice/DJI",
                "exists": true,
                "is_dir": true,
                "file_count": 2,
                "total_bytes": 3500000,
                "missing_count": 0,
                "unreadable_count": 0,
                "unsupported_count": 1
              }
            ],
            "issues": [
              {
                "root": "/Users/alice/DJI",
                "path": "/Users/alice/DJI/notes.txt",
                "kind": "unsupported",
                "code": "UNSUPPORTED_EXTENSION",
                "message": "Unsupported file extension '.txt'"
              }
            ],
            "files": [
              {
                "path": "/Users/alice/DJI/IMG_0001.JPG",
                "size_bytes": 1500000,
                "album_name": "DJI",
                "delete_policy": "keep"
              },
              {
                "path": "/Users/alice/DJI/VID_0002.MP4",
                "size_bytes": 2000000,
                "album_name": "DJI",
                "delete_policy": "keep"
              }
            ]
          }
        }
        """
        let env = try decoder.decode(UploadEnvelope.self, from: Data(json.utf8))
        XCTAssertTrue(env.ok)
        XCTAssertEqual(env.dryRun, true)
        XCTAssertEqual(env.totals.total, 2)
        XCTAssertEqual(env.plan?.threads, 4)
        XCTAssertEqual(env.plan?.roots.count, 1)
        XCTAssertEqual(env.plan?.issues.count, 1)
        XCTAssertEqual(env.plan?.files.count, 2)
        XCTAssertEqual(env.plan?.files.first?.fileName, "IMG_0001.JPG")
    }

    // MARK: - NDJSON Line Buffer & Event Parsing

    func testNDJSONLineBufferPartialChunksAndUTF8Split() {
        var buffer = NDJSONLineBuffer()
        let line1 = "{\"event\":\"run_start\",\"account\":\"alice@example.com\"}"
        let line2 = "{\"event\":\"file_progress\",\"file_name\":\"東京_📷.jpg\"}"
        let line3 = "{\"event\":\"run_end\",\"ok\":true}"
        let fullData = Data("\(line1)\r\n\(line2)\n\(line3)".utf8)

        // Slice right in the middle of a multi-byte UTF-8 sequence in line2.
        let split1 = 15
        let split2 = line1.utf8.count + 2 + 40
        let out1 = buffer.append(fullData.subdata(in: 0..<split1))
        XCTAssertEqual(out1, [])

        let out2 = buffer.append(fullData.subdata(in: split1..<split2))
        XCTAssertEqual(out2, [line1])

        let out3 = buffer.append(fullData.subdata(in: split2..<fullData.count))
        XCTAssertEqual(out3, [line2])

        let remaining = buffer.flush()
        XCTAssertEqual(remaining, line3)
        XCTAssertNil(buffer.flush())
    }

    func testNDJSONParserAllEventTypes() throws {
        let eventsJSON: [String] = [
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:00Z","event":"run_start","command":"upload","account":"alice@example.com","total_files":2,"total_bytes":5000,"threads":4,"dry_run":false}"#,
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:00Z","event":"scan_issue","kind":"unsupported","code":"UNSUPPORTED_EXTENSION","path":"/tmp/a.txt","message":"Unsupported"}"#,
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:01Z","event":"file_progress","path":"/tmp/a.jpg","file_name":"a.jpg","status":"uploading","bytes_uploaded":2500,"total_bytes":5000,"attempt":1,"message":"Uploading..."}"#,
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:02Z","event":"file_result","path":"/tmp/a.jpg","status":"uploaded","media_key":"AF1QipXYZ","deleted":false,"reason":"Uploaded","error_code":null,"error":null}"#,
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:03Z","event":"error","code":"network","message":"Connection reset","path":"/tmp/b.jpg","recoverable":true,"hint":"Retry upload"}"#,
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:04Z","event":"run_end","command":"upload","ok":false,"exit_code":5,"duration_ms":4000,"account":"alice@example.com","totals":{"total":2,"uploaded":1,"skipped":0,"failed":1,"cancelled":0,"deleted":0,"bytes":5000},"error":{"code":"partial_failure","message":"1 failed","hint":"Retry"},"dry_run":false}"#,
            #"{"schema_version":1,"timestamp":"2026-12-01T12:00:05Z","event":"future_metric","value":123}"#,
        ]

        let parsed = try eventsJSON.map { try NDJSONParser.parseLine($0) }
        guard case .runStart(let start) = parsed[0] else { return XCTFail("Expected runStart") }
        XCTAssertEqual(start.totalFiles, 2)
        XCTAssertEqual(start.threads, 4)

        guard case .scanIssue(let issue) = parsed[1] else { return XCTFail("Expected scanIssue") }
        XCTAssertEqual(issue.kind, "unsupported")
        XCTAssertEqual(issue.code, "UNSUPPORTED_EXTENSION")

        guard case .fileProgress(let progress) = parsed[2] else { return XCTFail("Expected fileProgress") }
        XCTAssertEqual(progress.bytesUploaded, 2500)
        XCTAssertEqual(progress.status, "uploading")

        guard case .fileResult(let result) = parsed[3] else { return XCTFail("Expected fileResult") }
        XCTAssertEqual(result.mediaKey, "AF1QipXYZ")
        XCTAssertEqual(result.status, "uploaded")

        guard case .error(let err) = parsed[4] else { return XCTFail("Expected error") }
        XCTAssertEqual(err.code, "network")
        XCTAssertEqual(err.recoverable, true)

        guard case .runEnd(let end) = parsed[5] else { return XCTFail("Expected runEnd") }
        XCTAssertFalse(end.ok)
        XCTAssertEqual(end.exitCode, 5)
        XCTAssertEqual(end.totals.failed, 1)
        XCTAssertEqual(end.error?.code, "partial_failure")

        guard case .unknown(let type, _) = parsed[6] else { return XCTFail("Expected unknown") }
        XCTAssertEqual(type, "future_metric")
    }

    // MARK: - SpeedEstimator & Formatting

    func testSpeedEstimatorRollingWindowExcludesSkippedAndResumedOffsets() {
        var estimator = SpeedEstimator(windowDuration: 5.0, startTime: 100.0)

        // Skipped file must NOT contribute to transferred bytes.
        estimator.recordProgress(path: "/a.jpg", status: "skipped", bytesUploaded: 10_000_000, at: 100.5)
        XCTAssertEqual(estimator.newlyTransferredBytes, 0)
        XCTAssertEqual(estimator.bytesPerSecond(at: 100.5), 0)

        // Resumed file starts at 4 MB offset; baseline must NOT count as newly transferred.
        estimator.recordProgress(path: "/b.mp4", status: "resuming", bytesUploaded: 4_000_000, at: 100.5)
        XCTAssertEqual(estimator.newlyTransferredBytes, 0)

        // Upload 2 MB above resumed offset (4 MB -> 6 MB) at t=102.0 (elapsed 2.0s => 1 MB/s).
        estimator.recordProgress(path: "/b.mp4", status: "uploading", bytesUploaded: 6_000_000, at: 102.0)
        XCTAssertEqual(estimator.newlyTransferredBytes, 2_000_000)
        XCTAssertEqual(estimator.bytesPerSecond(at: 102.0), 1_000_000, accuracy: 1.0)
        XCTAssertEqual(estimator.etaSeconds(remainingBytes: 4_000_000, at: 102.0) ?? -1, 4.0, accuracy: 0.01)

        // At t=108.0, t=102.0 sample is older than 5s window -> stalled => speed 0, ETA nil.
        XCTAssertEqual(estimator.bytesPerSecond(at: 108.0), 0.0)
        XCTAssertNil(estimator.etaSeconds(remainingBytes: 4_000_000, at: 108.0))
        XCTAssertEqual(estimator.etaSeconds(remainingBytes: 0, at: 108.0), 0.0)

        // New sample at t=109.0 (+500 KB) and t=110.0 (+500 KB) => 1 MB over 5s window = 200 KB/s.
        estimator.recordProgress(path: "/b.mp4", status: "uploading", bytesUploaded: 6_500_000, at: 109.0)
        estimator.recordProgress(path: "/b.mp4", status: "uploading", bytesUploaded: 7_000_000, at: 110.0)
        XCTAssertEqual(estimator.newlyTransferredBytes, 3_000_000)
        XCTAssertEqual(estimator.bytesPerSecond(at: 110.0), 200_000, accuracy: 1.0)

        // Retry drop (bytesUploaded resets to 0) must keep newlyTransferredBytes monotonic.
        estimator.recordProgress(path: "/b.mp4", status: "uploading", bytesUploaded: 0, at: 110.5)
        XCTAssertEqual(estimator.newlyTransferredBytes, 3_000_000)
    }

    func testByteFormat() {
        XCTAssertEqual(ByteFormat.bytes(0), "0 B")
        XCTAssertFalse(ByteFormat.bytes(1_500_000).isEmpty)
        XCTAssertEqual(ByteFormat.speed(0), "0 B/s")
        XCTAssertEqual(ByteFormat.speed(512), "512 B/s")
        XCTAssertEqual(ByteFormat.speed(250_000), "250.0 KB/s")
        XCTAssertEqual(ByteFormat.speed(12_500_000), "12.5 MB/s")
        XCTAssertEqual(ByteFormat.speed(1_250_000_000), "1.25 GB/s")
        XCTAssertEqual(ByteFormat.eta(nil), "—")
        XCTAssertEqual(ByteFormat.eta(0), "0s")
        XCTAssertEqual(ByteFormat.eta(45), "45s")
        XCTAssertEqual(ByteFormat.eta(80), "1m 20s")
        XCTAssertEqual(ByteFormat.eta(120), "2m")
        XCTAssertEqual(ByteFormat.eta(3660), "1h 1m")
    }

    // MARK: - SecretRedactor

    func testSecretRedactorScrubsAllSensitiveCredentials() {
        let raw = """
        androidId=3892ab12cd34ef56&Email=alice%40example.com&Token=aas_et/AKppINSuperSecretToken123&service=oauth2:photos.native
        Authorization: Bearer ya29.a0AfH6SM_VerySecretBearer
        proxy=http://proxyuser:s3cr3tPass@proxy.corp.local:8080 socks5h://bob:pw99@10.0.0.1:1080
        android_id=9988776655
        """
        let clean = SecretRedactor.redact(raw)

        XCTAssertFalse(clean.contains("3892ab12cd34ef56"))
        XCTAssertFalse(clean.contains("AKppINSuperSecretToken123"))
        XCTAssertFalse(clean.contains("ya29.a0AfH6SM_VerySecretBearer"))
        XCTAssertFalse(clean.contains("proxyuser"))
        XCTAssertFalse(clean.contains("s3cr3tPass"))
        XCTAssertFalse(clean.contains("pw99"))
        XCTAssertFalse(clean.contains("9988776655"))

        XCTAssertTrue(clean.contains("Email=alice%40example.com"))
        XCTAssertTrue(clean.contains("Token=[REDACTED]"))
        XCTAssertTrue(clean.contains("androidId=[REDACTED]"))
        XCTAssertTrue(clean.contains("Bearer [REDACTED]"))
        XCTAssertTrue(clean.contains("http://[REDACTED]:[REDACTED]@proxy.corp.local:8080"))
        XCTAssertTrue(clean.contains("socks5h://[REDACTED]:[REDACTED]@10.0.0.1:1080"))
    }

    // MARK: - AuthLineValidator

    func testAuthLineValidatorValidPhotosNative() {
        let raw = "androidId=3892ab12&Email=alice%40example.com&Token=aas_et/SECRET999&service=oauth2%3Ahttps%3A%2F%2Fwww.googleapis.com%2Fauth%2Fphotos.native"
        let result = AuthLineValidator.validate(raw)

        XCTAssertTrue(result.isValid)
        XCTAssertEqual(result.email, "alice@example.com")
        XCTAssertTrue(result.hasAndroidId)
        XCTAssertTrue(result.hasToken)
        XCTAssertEqual(result.shortService, "photos.native")
        XCTAssertFalse(result.isUserInfoProfile)
        XCTAssertTrue(result.missingFields.isEmpty)
        XCTAssertNil(result.errorCode)
        XCTAssertFalse(result.message.contains("SECRET999"))
        XCTAssertFalse(result.message.contains("3892ab12"))
    }

    func testAuthLineValidatorRejectsUserInfoProfile() {
        let raw = "android_id=123456&Email=alice@example.com&Token=aas_et/SECRET&service=oauth2:https://www.googleapis.com/auth/userinfo.profile"
        let result = AuthLineValidator.validate(raw)

        XCTAssertFalse(result.isValid)
        XCTAssertTrue(result.isUserInfoProfile)
        XCTAssertEqual(result.errorCode, "auth_scope")
        XCTAssertEqual(result.shortService, "userinfo.profile")
    }

    func testAuthLineValidatorFlagsMissingFields() {
        let missingTokenAndDevice = AuthLineValidator.validate("Email=alice@example.com&service=oauth2:photos.native")
        XCTAssertFalse(missingTokenAndDevice.isValid)
        XCTAssertEqual(missingTokenAndDevice.errorCode, "auth_invalid")
        XCTAssertEqual(missingTokenAndDevice.missingFields, ["androidId", "Token"])
        XCTAssertEqual(missingTokenAndDevice.email, "alice@example.com")

        let empty = AuthLineValidator.validate("   \n ")
        XCTAssertFalse(empty.isValid)
        XCTAssertEqual(empty.errorCode, "auth_invalid")
        XCTAssertEqual(empty.missingFields, ["androidId", "Email", "Token", "service"])
    }

    // MARK: - GpicCLI Argument Builder & Resolution

    func testBuildUploadArgsDryRunAndStreamingOptions() {
        let dryRunOptions = UploadRequestOptions(
            paths: ["/Photos/Trip"],
            account: "alice@example.com",
            recursive: true,
            threads: 6,
            quality: .saver,
            albumMode: .auto,
            force: true,
            deletePolicy: .deleteVerified,
            sortSize: true,
            stage: true,
            proxy: "http://127.0.0.1:8080"
        )
        let dryArgs = GpicCLI.buildUploadArgs(options: dryRunOptions, dryRun: true, jsonLines: false)
        XCTAssertEqual(
            dryArgs,
            [
                "upload",
                "--dry-run",
                "--json",
                "-r",
                "-t", "6",
                "--account", "alice@example.com",
                "--saver",
                "-a", "AUTO",
                "-f",
                "-d",
                "--sort-size",
                "--stage",
                "--proxy", "http://127.0.0.1:8080",
                "/Photos/Trip",
            ]
        )

        let liveQuotaOptions = UploadRequestOptions(
            paths: ["/Photos/a.jpg", "-weird-name.jpg"],
            quality: .quota,
            albumMode: .custom,
            customAlbumName: "Summer 2026"
        )
        let liveArgs = GpicCLI.buildUploadArgs(options: liveQuotaOptions, dryRun: false, jsonLines: true)
        XCTAssertEqual(
            liveArgs,
            [
                "upload",
                "--json-lines",
                "--yes",
                "--quota",
                "-a", "Summer 2026",
                "--",
                "/Photos/a.jpg",
                "-weird-name.jpg",
            ]
        )
    }

    func testResolveExecutablePrecedence() throws {
        let fm = FileManager.default
        let tempRoot = fm.temporaryDirectory.appendingPathComponent("gpic-resolve-\(UUID().uuidString)")
        defer { try? fm.removeItem(at: tempRoot) }

        let venvBin = tempRoot.appendingPathComponent(".venv/bin")
        let nestedDir = tempRoot.appendingPathComponent("macos/Sources/GPicCore")
        try fm.createDirectory(at: venvBin, withIntermediateDirectories: true)
        try fm.createDirectory(at: nestedDir, withIntermediateDirectories: true)

        let venvGpic = venvBin.appendingPathComponent("gpic")
        try Data("#!/bin/sh\nexit 0\n".utf8).write(to: venvGpic)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: venvGpic.path)

        let customGpic = tempRoot.appendingPathComponent("custom-gpic")
        try Data("#!/bin/sh\nexit 0\n".utf8).write(to: customGpic)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: customGpic.path)

        // 1. Explicit custom path wins.
        let customRes = GpicCLI.resolveExecutable(
            customPath: customGpic.path,
            searchStartDirectories: [nestedDir],
            homeDirectory: tempRoot
        )
        XCTAssertEqual(customRes.source, "custom")
        XCTAssertEqual(customRes.executableURL.path, customGpic.path)

        // 2. Repo .venv walk-up wins when no custom path is set.
        let venvRes = GpicCLI.resolveExecutable(
            customPath: nil,
            searchStartDirectories: [nestedDir],
            homeDirectory: tempRoot
        )
        XCTAssertEqual(venvRes.source, "venv")
        XCTAssertEqual(venvRes.executableURL.standardizedFileURL.path, venvGpic.standardizedFileURL.path)
    }

    func testAddCredentialPipesViaStdinNeverArgvAndDoctorHandlesNonZeroExit() async throws {
        let fm = FileManager.default
        let tempDir = fm.temporaryDirectory.appendingPathComponent("gpic-stub-\(UUID().uuidString)")
        try fm.createDirectory(at: tempDir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: tempDir) }

        let capturedArgsFile = tempDir.appendingPathComponent("args.txt")
        let capturedStdinFile = tempDir.appendingPathComponent("stdin.txt")
        let stubURL = tempDir.appendingPathComponent("fake-gpic")
        let script = """
        #!/bin/sh
        printf '%s\\n' "$@" > "\(capturedArgsFile.path)"
        if [ "$1" = "creds" ] && [ "$2" = "add" ] && [ "$3" = "--stdin" ]; then
          cat > "\(capturedStdinFile.path)"
          echo "Added credential for alice@example.com"
          exit 0
        fi
        if [ "$1" = "doctor" ]; then
          cat <<'EOF'
        {"schema_version":1,"command":"doctor","ok":false,"online":false,"checks":[{"name":"accounts","status":"error","message":"No credentials","hint":"Run gpic creds add"}],"summary":{"ok":0,"warn":0,"error":1},"error":{"code":"auth_error","message":"No credentials","hint":"Run gpic creds add"}}
        EOF
          exit 3
        fi
        exit 2
        """
        try Data(script.utf8).write(to: stubURL)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: stubURL.path)

        let cli = GpicCLI(customExecutablePath: stubURL.path)
        let secretAuth = "androidId=secretdev123&Email=alice@example.com&Token=aas_et/TOPSECRET&service=oauth2:photos.native"
        let addOut = try await cli.addCredential(authString: secretAuth)
        XCTAssertEqual(addOut, "Added credential for alice@example.com")

        let recordedArgs = try String(contentsOf: capturedArgsFile, encoding: .utf8)
        let recordedStdin = try String(contentsOf: capturedStdinFile, encoding: .utf8)
        XCTAssertFalse(recordedArgs.contains("TOPSECRET"))
        XCTAssertFalse(recordedArgs.contains("secretdev123"))
        XCTAssertTrue(recordedArgs.contains("--stdin"))
        XCTAssertEqual(recordedStdin.trimmingCharacters(in: .whitespacesAndNewlines), secretAuth)

        let doc = try await cli.doctor(online: false)
        XCTAssertFalse(doc.ok)
        XCTAssertEqual(doc.summary.error, 1)
        XCTAssertEqual(doc.error?.code, "auth_error")
    }

    func testStartUploadStreamsNDJSONAndGracefulCancelSIGINT() async throws {
        let fm = FileManager.default
        let tempDir = fm.temporaryDirectory.appendingPathComponent("gpic-stream-\(UUID().uuidString)")
        try fm.createDirectory(at: tempDir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: tempDir) }

        let stubURL = tempDir.appendingPathComponent("fake-gpic-stream")
        let script = """
        #!/usr/bin/python3
        import json, signal, sys, time
        cancelled = False
        def on_int(sig, frame):
            global cancelled
            cancelled = True
        signal.signal(signal.SIGINT, on_int)
        def emit(obj):
            sys.stdout.write(json.dumps(obj) + "\\n")
            sys.stdout.flush()
        emit({"schema_version": 1, "timestamp": "2026-12-01T12:00:00Z", "event": "run_start", "command": "upload", "account": "alice@example.com", "total_files": 1, "total_bytes": 1000, "threads": 2, "dry_run": False})
        emit({"schema_version": 1, "timestamp": "2026-12-01T12:00:01Z", "event": "file_progress", "path": "/tmp/a.jpg", "file_name": "a.jpg", "status": "uploading", "bytes_uploaded": 500, "total_bytes": 1000, "attempt": 1, "message": "Uploading..."})
        deadline = time.time() + 5.0
        while not cancelled and time.time() < deadline:
            time.sleep(0.02)
        emit({"schema_version": 1, "timestamp": "2026-12-01T12:00:02Z", "event": "run_end", "command": "upload", "ok": False, "exit_code": 130, "duration_ms": 200, "account": "alice@example.com", "totals": {"total": 1, "uploaded": 0, "skipped": 0, "failed": 0, "cancelled": 1, "deleted": 0, "bytes": 1000}, "error": {"code": "cancelled", "message": "Cancelled", "hint": None}, "dry_run": False})
        sys.exit(130)
        """
        try Data(script.utf8).write(to: stubURL)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: stubURL.path)

        let cli = GpicCLI(customExecutablePath: stubURL.path)
        let (stream, cancel) = await cli.startUpload(options: UploadRequestOptions(paths: ["/tmp/a.jpg"]))

        var events: [NDJSONEvent] = []
        for try await event in stream {
            events.append(event)
            if case .fileProgress = event {
                cancel()
            }
        }

        XCTAssertEqual(events.count, 3)
        guard case .runStart = events[0] else { return XCTFail("Expected runStart") }
        guard case .fileProgress = events[1] else { return XCTFail("Expected fileProgress") }
        guard case .runEnd(let end) = events[2] else { return XCTFail("Expected runEnd") }
        XCTAssertEqual(end.exitCode, 130)
        XCTAssertEqual(end.totals.cancelled, 1)
    }

    // MARK: - ThumbnailLoader

    func testThumbnailLoaderPhotoRawAndUnreadable() async throws {
        XCTAssertEqual(MediaKind.classify(path: "/tmp/IMG_1.HEIC"), .photo)
        XCTAssertEqual(MediaKind.classify(path: "/tmp/CLIP.MP4"), .video)
        XCTAssertEqual(MediaKind.classify(path: "/tmp/SHOT.DNG"), .raw)
        XCTAssertEqual(MediaKind.classify(path: "/tmp/readme.txt"), .unknown)

        let fm = FileManager.default
        let tempDir = fm.temporaryDirectory.appendingPathComponent("gpic-thumb-\(UUID().uuidString)")
        try fm.createDirectory(at: tempDir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: tempDir) }

        // Create a valid 64x64 PNG image.
        let pngURL = tempDir.appendingPathComponent("sample.png")
        try createSamplePNG(at: pngURL, width: 64, height: 64)

        let loader = ThumbnailLoader()
        let img1 = await loader.thumbnail(for: pngURL, maxPixelSize: 32)
        XCTAssertNotNil(img1)
        XCTAssertEqual(Int(img1?.size.width ?? 0), 32)

        // Second call hits NSCache cleanly.
        let img2 = await loader.thumbnail(for: pngURL, maxPixelSize: 32)
        XCTAssertNotNil(img2)

        // Valid TIFF-based DNG decodes a real thumbnail cleanly.
        let validDngURL = tempDir.appendingPathComponent("valid.dng")
        try createSampleTIFF(at: validDngURL, width: 64, height: 64)
        let validDngThumb = await loader.thumbnail(for: validDngURL, maxPixelSize: 32)
        XCTAssertNotNil(validDngThumb)
        XCTAssertEqual(Int(validDngThumb?.size.width ?? 0), 32)

        // Unreadable RAW and missing files return nil cleanly.
        let rawURL = tempDir.appendingPathComponent("camera.dng")
        try Data([0x00, 0x01, 0x02]).write(to: rawURL)
        let rawThumb = await loader.thumbnail(for: rawURL, maxPixelSize: 64)
        XCTAssertNil(rawThumb)

        let missingThumb = await loader.thumbnail(
            for: tempDir.appendingPathComponent("does-not-exist.jpg"),
            maxPixelSize: 64
        )
        XCTAssertNil(missingThumb)
    }

    private func createSampleTIFF(at url: URL, width: Int, height: Int) throws {
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: nil,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: width * 4,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else {
            throw XCTSkip("Could not create CGContext")
        }
        ctx.setFillColor(red: 0.16, green: 0.49, blue: 0.73, alpha: 1.0)
        ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
        guard let image = ctx.makeImage(),
              let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.tiff.identifier as CFString, 1, nil) else {
            throw XCTSkip("Could not create TIFF destination")
        }
        CGImageDestinationAddImage(dest, image, nil)
        XCTAssertTrue(CGImageDestinationFinalize(dest))
    }

    private func createSamplePNG(at url: URL, width: Int, height: Int) throws {
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: nil,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: width * 4,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else {
            throw NSError(domain: "GPicCoreTests", code: 1)
        }
        ctx.setFillColor(red: 0.0, green: 0.4, blue: 0.8, alpha: 1.0)
        ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
        guard let cgImage = ctx.makeImage(),
              let dest = CGImageDestinationCreateWithURL(
                url as CFURL,
                UTType.png.identifier as CFString,
                1,
                nil
              ) else {
            throw NSError(domain: "GPicCoreTests", code: 2)
        }
        CGImageDestinationAddImage(dest, cgImage, nil)
        guard CGImageDestinationFinalize(dest) else {
            throw NSError(domain: "GPicCoreTests", code: 3)
        }
    }
}

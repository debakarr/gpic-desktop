# GPic Protocol Specification (`core-v1`)

This document specifies the internal Google Photos mobile upload protocol shared by `gpic-desktop` (Python) and `gpic-android` (Kotlin). All endpoints, headers, protobuf field semantics, retry policies, and error classifications below are normative for `core-v1`.

---

## 1. Hosts & Endpoints

| Operation | Method | URL | Request Payload | Response Payload |
| --- | --- | --- | --- | --- |
| Auth exchange | `POST` | `https://android.googleapis.com/auth` | `application/x-www-form-urlencoded` | Key-value text lines (`Auth=...`, `Expiry=...`) |
| Get upload token | `POST` | `https://photos.googleapis.com/data/upload/uploadmedia/interactive` | `GetUploadToken` protobuf | Empty body; `X-GUploader-UploadID` header |
| Upload bytes | `PUT` | `https://photos.googleapis.com/data/upload/uploadmedia/interactive?upload_id=<id>` | Raw file bytes (`application/octet-stream`) | `CommitToken` protobuf |
| Resume probe | `PUT` | `https://photos.googleapis.com/data/upload/uploadmedia/interactive?upload_id=<id>` | Empty body (`Content-Length: 0`) | `308` + `Range` header, or `200`/`201` + `CommitToken`, or `404`/`410` |
| Hash check | `POST` | `https://photosdata-pa.googleapis.com/6439526531001121323/5084965799730810217` | `HashCheck` protobuf | `RemoteMatches` protobuf (optionally gzip-compressed) |
| Commit upload | `POST` | `https://photosdata-pa.googleapis.com/6439526531001121323/16538846908252377752` | `CommitUpload` protobuf | `CommitUploadResponse` protobuf (optionally gzip-compressed) |
| Create album | `POST` | `https://photosdata-pa.googleapis.com/6439526531001121323/8386163679468898444` | `CreateAlbum` protobuf | `CreateAlbumResponse` protobuf (optionally gzip-compressed) |
| Add media to album | `POST` | `https://photosdata-pa.googleapis.com/6439526531001121323/484917746253879292` | `AddMediaToAlbum` protobuf | Empty / protobuf ack |

---

## 2. Headers, User-Agents & Device Spoofing

### 2.1 Auth Endpoint Headers

```http
app: com.google.android.apps.photos
device: <androidId>
Content-Type: application/x-www-form-urlencoded
User-Agent: GoogleAuth/1.4 (Pixel XL PQ2A.190205.001); gzip
```

### 2.2 Photos API / Upload Headers

Common headers on all Photos API and upload calls:

```http
Authorization: Bearer <bearer_token>
User-Agent: com.google.android.apps.photos/49029607 (Linux; U; Android 9; en; Pixel XL; Build/PQ2A.190205.001; Cronet/127.0.6510.5) (gzip)
Accept-Language: <language>        # default "en"
Accept-Encoding: gzip
```

Protobuf RPC calls (`GetUploadToken`, `HashCheck`, `CommitUpload`, `CreateAlbum`, `AddMediaToAlbum`) also set:

```http
Content-Type: application/x-protobuf
```

Library mutation endpoints (`CommitUpload`, `CreateAlbum`, `AddMediaToAlbum`) additionally require extension headers:

```http
x-goog-ext-173412678-bin: CgcIAhClARgC
x-goog-ext-174067345-bin: CgIIAg==
```

### 2.3 Device Info & Quality Modes

Protobuf device metadata (`CommitUpload.field2`, `CreateAlbum.device_info`, `AddMediaToAlbum.device_info`) uses:

| Mode | `model` | `make` | `android_api_version` | `CommitUpload.field1[i].quality` |
| --- | --- | --- | --- | --- |
| Original (unlimited Pixel spoof) | `Pixel XL` | `Google` | `28` | `3` |
| Storage Saver | `Pixel 2` | `Google` | `28` | `1` |
| Storage Quota | `Pixel 8` | `Google` | `28` | `3` |

Note: `User-Agent` remains `Pixel XL` across modes; quality spoofing is driven by the protobuf `model` and `quality` fields.

---

## 3. Master-Token → Bearer Exchange & Auth Validation

### 3.1 Auth String Format

The pasted credential line is URL-encoded `key=value` pairs (`adb logcat | grep photos.native`). Required fields:

- `androidId` (or fallback `android_id`): non-empty device ID
- `Email`: non-empty Google account email (matched case-insensitively on exact email; never substring-matched)
- `Token`: non-empty master token (`aas_et/...`)
- `service`: non-empty OAuth scope string; **must** contain `photos.native` and **must not** be `userinfo.profile`

### 3.2 Token Exchange Form Payload

1. Start with defaults:
   - `app = "com.google.android.apps.photos"`
   - `callerPkg = "com.google.android.apps.photos"`
   - `device = <androidId>`
2. Merge all parsed auth-string parameters **except**:
   - `it_caveat_types`
   - `assertion_jwt`
   - `token_binding_alias`
3. Never hardcode `service=photoslibrary`; preserve the `service` from the auth string.

### 3.3 Response Parsing & Expiry Handling

`POST https://android.googleapis.com/auth` returns `key=value` lines:

- `Auth=<bearer_token>` (required; missing `Auth` is an `auth_invalid` error)
- `Expiry=<unix_epoch_seconds>` (optional; if `0` or omitted, treat as `now + 3600` or refresh immediately)

Clients cache the bearer token in memory with double-checked locking. Refresh before expiry (recommended safety skew: `60` seconds).

---

## 4. Upload Lifecycle & Protobuf Flows

### 4.1 Hash Check (`HashCheck` / `RemoteMatches`)

- Build `HashCheck`:
  - `field1.field1`: one `InnerField1Type(sha1_hash=<20 raw bytes>)` per file
  - `field1.field2`: empty `InnerField2Type`
- Response (`RemoteMatches`, gunzipped if gzip magic `0x1f 0x8b` is present):
  - Iterate `field1.field2` (`RMField2Type`):
  - If `m.field2.media_key` is non-empty, record `m.field1.sha1_hash` → `m.field2.media_key`.
- **Best-effort invariant:** Duplicate check must never abort an upload batch solely due to an unparseable/partial `RemoteMatches` payload; treat malformed/empty replies as no match and proceed to upload.

### 4.2 Upload Token (`GetUploadToken`)

- Body: `GetUploadToken(f1=2, f2=2, f3=1, f4=3, file_size_bytes=<size>)`
- Headers:
  - Normal mode: `X-Goog-Hash: sha1=<base64_sha1>`, `X-Upload-Content-Length: <size>`
  - Skip-hash / force mode: `X-Upload-Content-Length: <size>` (SHA-1 computed during streaming PUT)
- Response header: `X-GUploader-UploadID` (case-insensitive header lookup). Missing header is an error.
- Session TTL: cached locally for up to **24 hours (`86400s`)** for cross-run resume.

### 4.3 Resumable Upload & Resume Probe

- Streaming chunk size: **256 KiB** (`262144` bytes).
- Upload PUT headers:
  - `Content-Type: application/octet-stream`
  - `Content-Length: <file_size - start_byte>`
  - `Content-Range: bytes <start_byte>-<file_size - 1>/<file_size>`
- Resume probe (`PUT` with `Content-Length: 0`, `Content-Range: bytes */<file_size>`):
  - `200` / `201`: upload already complete; parse body as `CommitToken`.
  - `308`: parse `Range` header (`bytes=0-<last_inclusive>`); resume from `next_byte = last_inclusive + 1`. If `Range` header is absent or unparseable, resume from `0`.
  - `404` / `410` / other: session expired (`upload_expired`); discard cached `upload_id` and request a new upload token.
- SHA-1 note on resume: when `start_byte > 0`, a streaming hasher only sees the tail bytes, so full-file SHA-1 must be read from byte 0 before `CommitUpload`.

### 4.4 Commit (`CommitUpload` / `CommitUploadResponse`)

- Per item (`CommitUpload.Field1Type`):
  - `field1`: `InnerField1Type(field1=commit_token.field1, field2=commit_token.field2)`
  - `file_name`: basename of file
  - `sha1_hash`: raw 20-byte SHA-1 digest
  - `field4`: `Field4Type(file_last_modified_timestamp=<unix_seconds>, field2=46000000)`
  - `quality`: `1` (`Pixel 2` saver) or `3` (`Pixel XL` / `Pixel 8`)
  - `field10`: `1`
- Top-level `CommitUpload`:
  - `field1`: `repeated Field1Type` (1..20 items)
  - `field2`: `Field2Type(model=..., make="Google", android_api_version=28)`
  - `field3`: `0x01 0x03` (`b"\x01\x03"`)
- Response (`CommitUploadResponse`):
  - `field1` is `repeated Field1Type` in **exact request order**.
  - `field1[i].field3.media_key` holds the created/matched media key.
  - Empty `media_key` (or empty `field1` for a non-empty commit) means Google Photos refused to add the item (`no_media_key` / `media_rejected`) — e.g., non-media payloads or unsupported WebP stickers.

### 4.5 Albums (`CreateAlbum`, `AddMediaToAlbum`)

- `CreateAlbum`:
  - `album_name`: target album title
  - `timestamp`: current unix seconds
  - `field3`: `1`
  - `media_keys`: `[Field4Type(field1=Field1Type(media_key=k)) ...]`
  - `field7`: `Field7Type(field1=3)`
  - `device_info`: `Field8Type(model, make, android_api_version)`
  - Response: `CreateAlbumResponse.field1.album_media_key` (must be non-empty).
- `AddMediaToAlbum`:
  - `media_keys`: `repeated string`
  - `album_media_key`: target album key
  - `field5`: `Field5Type(field1=2)`
  - `device_info`: `Field6Type(model, make, android_api_version)`
  - `timestamp`: current unix seconds

---

## 5. Batching, Pacing & SHA-1 Encoding

### 5.1 Batch Limits & Ordering

| Operation | Max Batch Size | Reply Mapping |
| --- | --- | --- |
| `HashCheck` | `100` hashes per request | Unordered/sparse matches; each match echoes `sha1_hash` |
| `CommitUpload` | `20` items per request | Positional: `response.field1[i]` corresponds to `request.field1[i]` |

- If a batched `CommitUpload` returns a mismatched item count or fails as a batch, clients fall back to committing items individually so one bad item does not fail its neighbors.
- Library API calls (`photosdata-pa.googleapis.com`) are rate-limited per account per minute.

### 5.2 SHA-1 Encoding Across Boundaries

| Boundary | Encoding | Example / Notes |
| --- | --- | --- |
| `GetUploadToken` `X-Goog-Hash` header | Standard Base64 | `sha1=<28-char base64>` |
| `HashCheck.field1.field1[i].sha1_hash` | Raw 20-byte `bytes` | Protobuf `bytes` |
| `RemoteMatches.field1.field2[i].field1.sha1_hash` | Raw 20-byte `bytes` | Echoed raw bytes |
| `CommitUpload.field1[i].sha1_hash` | Raw 20-byte `bytes` | Protobuf `bytes` |
| Internal lookup maps & debug logs | Lowercase hex (`40` chars) | `0123456789abcdef...` |

---

## 6. Shared Error Taxonomy

All clients map protocol, HTTP, and local-run failures to these canonical error codes:

| Code | Retryable | Trigger / Mapping |
| --- | --- | --- |
| `auth_invalid` | No | Missing/empty/malformed auth string (`androidId`, `Email`, `Token`, `service`), HTTP `400` `UNREGISTERED_ON_API_CONSOLE`, HTTP `401`, missing `Auth` in token response |
| `auth_scope` | No | `service` is `userinfo.profile` or lacks `photos.native`, or HTTP `403` from Photos/upload API |
| `rate_limited` | Yes | HTTP `429` (`Retry-After` header seconds if present, else backoff schedule `[10, 20, 40, 60]` seconds) |
| `upload_expired` | Yes (new token) | Resume probe returns `404`/`410` or expired/unknown `upload_id`; drop cached session and request fresh token |
| `media_rejected` | No | Non-429 `4xx` during upload/commit (e.g. `400`/`415`/`422`), byte-sniff mismatch, or server refusal of media bytes |
| `no_media_key` | No | `CommitUploadResponse` returns empty `media_key` or empty `field1` list for committed item |
| `network` | Yes | Transport/socket/DNS/TLS/timeout errors (`RequestError`, `TimeoutException`, `IOException`) or HTTP `5xx` (`500..599`) |
| `cancelled` | No | Explicit cancellation via `CancelToken` / `cancel()` |
| `partial` | Mixed | Batch completed with both succeeded (`uploaded`/`skipped`) and `failed` items |

### Retry Rules

- `should_retry(status_code)` is `true` iff `status_code == 429 or status_code >= 500`.
- Non-429 `4xx` responses (`400`, `401`, `403`, `404`, `410`, `415`, etc.) never retry in `postProtoRaw` / `upload`.
- Standard retry backoff (`5xx` / transient network): `min(initial * factor^attempt, max_delay) + jitter[0, 0.1 * delay]` with `initial=1s`, `factor=2.0`, `max_delay=30s`, `max_retries=3`.
- Rate-limit (`429`) wait: integer `Retry-After` seconds if valid (`> 0`), else fallback schedule `10s, 20s, 40s, 60s` (capped at `60s`).

---

## 7. Python (`gpic-desktop`) vs Kotlin (`gpic-android`) Comparison

| Invariant / Behavior | Python (`gpic-desktop`) | Kotlin (`gpic-android`) | Contract Target (`core-v1`) |
| --- | --- | --- | --- |
| `.proto` schemas | Previously singular `HashCheck`/`CommitUpload`; now synced to `gpic-core` (`repeated`) | `repeated` fields + Java outer-class options | Canonical `gpic-core/protos/*.proto` |
| `HashCheck` batching | Single call or `find_media_by_hashes` (max 100) | `Batcher` (100 hashes / 250 ms window) | Up to 100 hashes per `HashCheck` |
| `CommitUpload` batching | Single call or `commit_uploads` (max 20) | `Batcher` (20 commits / 300 ms window + single fallback) | Up to 20 commits per `CommitUpload` |
| Rate-limit pacing | Retry-After + `[10, 20, 40, 60]`s schedule on 429 | App-wide `Pacer` (AIMD 8/s, min 1/s, max 12/s) + account-wide quota pause | Retry-After + `[10, 20, 40, 60]`s; pacing recommended |
| Auth string validation | Validates `androidId`, `Email`, `Token`, `photos.native`, rejects `userinfo.profile` | Validates `androidId`, `Email`, `Token` at exchange; warns/hints on `service` | Reject missing fields & `userinfo.profile`; require `photos.native` |
| Account matching | Exact case-insensitive email match | Account ID keyed per credential (`accountIdFromAuth`) | Exact case-insensitive email match |
| Token expiry skew | `expiry > now` (`0` triggers refresh) | `expiry > now + 60` (`0` defaults to `now + 3600`) | Refresh with skew; `Expiry=0` treated conservatively |
| Resume `308` offset | Parses `Range: bytes=0-<last>` → `last + 1` (previously `last` bug fixed or verified) | `nextByteFromRange` → `last + 1` | `last_inclusive + 1` (or `0` if missing) |
| Gzip responses | `httpx` transparent decompression | Explicit `gunzipMaybe` (`0x1f 0x8b`) | Handle both gzipped and plain protobuf replies |
| Malformed `RemoteMatches` | Catches `DecodeError`, returns `{}` | Catches parse exception, returns `emptyMap()` | Best-effort dedup: treat unparseable as no match |
| Safe delete (`--delete`) | Only when `committed` or `sha1_match` AND `size`+`mtime_ns` unchanged | Only when uploaded or exact SHA-1 match AND original GPS not stripped | Never delete on `name_size_match`, failure, cancel, or modified/stripped file |
| Error taxonomy | Canonical lowercase codes (`auth_invalid`, `auth_scope`, ...) | Exception types (`RejectedByPhotosException`, HTTP codes) | Canonical 9-code taxonomy in spec |

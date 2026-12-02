"""Conformance tests executing all gpic-core/contract/fixtures/*.json against gphotos.

This module intentionally does not import Click, Rich, or Textual so it can run
in minimal core-only test environments.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from gphotos.AddMediaToAlbum_pb2 import AddMediaToAlbum
from gphotos.api import GooglePhotosAPI
from gphotos.auth import AuthManager
from gphotos.CommitToken_pb2 import CommitToken
from gphotos.CommitUpload_pb2 import CommitUpload
from gphotos.config import AuthValidationError, ConfigManager, Credential, validate_auth_string
from gphotos.core import (
    DeletePolicy,
    UploadOptions,
    auto_album_for_path,
    is_supported_path,
    normalize_extension,
    plan,
    run,
    scan,
)
from gphotos.CreateAlbum_pb2 import CreateAlbum
from gphotos.HashCheck_pb2 import HashCheck
from gphotos.progress import ProgressTracker
from gphotos.retry import (
    ERROR_CODES,
    ProtocolError,
    RetryConfig,
    calculate_backoff,
    classify_http_error,
    rate_limit_delay,
    should_retry,
)
from gphotos.upload import UploadResult, classify_error

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "contract" / "fixtures"
SYNTHETIC_AUTH = (
    "androidId=0000000000000001"
    "&Email=conformance@example.com"
    "&Token=SYNTHETIC_MASTER_TOKEN_CONFORMANCE"
    "&service=oauth2:https://www.googleapis.com/auth/photos.native"
)


def _load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def _make_mocked_api(handler) -> GooglePhotosAPI:
    api = GooglePhotosAPI(auth_string=SYNTHETIC_AUTH)
    api._client = httpx.Client(transport=httpx.MockTransport(handler))
    api._auth = AuthManager(api._client)
    api._auth._token = "SYNTHETIC_BEARER_TOKEN"
    api._auth._expiry = 9_999_999_999
    return api


# ---------------------------------------------------------------------------
# Meta: all fixtures covered, pinned version present, zero secrets in fixtures
# ---------------------------------------------------------------------------


def test_contract_metadata_and_no_real_secrets_in_fixtures():
    version = (REPO_ROOT / "core.version").read_text(encoding="utf-8").strip()
    assert version == "core-v1"
    assert (REPO_ROOT / "contract" / "spec" / "PROTOCOL.md").is_file()

    expected_fixtures = {
        "albums.json",
        "auth_parsing.json",
        "commit_replies.json",
        "duplicate_skip.json",
        "hash_check.json",
        "path_normalization.json",
        "rate_limit.json",
    }
    actual_fixtures = {p.name for p in FIXTURES_DIR.glob("*.json")}
    assert actual_fixtures == expected_fixtures

    for p in sorted(FIXTURES_DIR.glob("*.json")):
        raw = p.read_text(encoding="utf-8")
        assert "aas_et/" not in raw, f"Real master token prefix found in {p.name}"
        assert "ya29." not in raw, f"Real bearer token prefix found in {p.name}"
        assert "@gmail.com" not in raw.lower(), f"Real gmail address found in {p.name}"


# ---------------------------------------------------------------------------
# 1. auth_parsing.json
# ---------------------------------------------------------------------------


def test_conformance_auth_parsing(tmp_path: Path):
    fixture = _load_fixture("auth_parsing.json")

    for case in fixture["parse_cases"]:
        if case["valid"]:
            params = validate_auth_string(case["auth_string"])
            expected = case["expected_fields"]
            actual_android_id = params.get("androidId") or params.get("android_id", "")
            assert actual_android_id == expected["android_id"], case["id"]
            assert params["Email"] == expected["email"], case["id"]
            assert params["service"] == expected["service"], case["id"]
            assert params.get("lang", "en") == expected["language"], case["id"]
        else:
            with pytest.raises(AuthValidationError) as exc_info:
                validate_auth_string(case["auth_string"])
            assert exc_info.value.code == case["error_code"], case["id"]
            assert case["error_contains"] in str(exc_info.value), case["id"]

    for case in fixture["account_lookup_cases"]:
        cfg = ConfigManager(config_path=tmp_path / f"{case['id']}.json")
        for email in case["stored_emails"]:
            cfg.add_credential(
                f"androidId=0000000000000001&Email={email}"
                f"&Token=SYNTHETIC_MASTER_TOKEN&service=oauth2:https://www.googleapis.com/auth/photos.native"
            )
        found = cfg.get_credential(case["query"])
        if case["expected_email"] is None:
            assert found is None, case["id"]
        else:
            assert found is not None and found.email == case["expected_email"], case["id"]

    for case in fixture["token_exchange_cases"]:
        captured_forms: list[dict[str, str]] = []

        def _auth_handler(request: httpx.Request) -> httpx.Response:
            assert str(request.url) == "https://android.googleapis.com/auth"
            parsed = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            captured_forms.append(parsed)
            return httpx.Response(200, text="Auth=SYNTHETIC_BEARER_EXCHANGED\nExpiry=9999999999\n")

        client = httpx.Client(transport=httpx.MockTransport(_auth_handler))
        auth_mgr = AuthManager(client)
        bearer = auth_mgr.get_bearer_token(case["auth_string"])
        assert bearer == "SYNTHETIC_BEARER_EXCHANGED", case["id"]
        assert len(captured_forms) == 1
        form = captured_forms[0]
        for k, v in case["expected_form_present"].items():
            assert form.get(k) == v, f"{case['id']}: expected {k}={v}"
        for absent in case["expected_form_absent"]:
            assert absent not in form, f"{case['id']}: unexpected {absent}"


# ---------------------------------------------------------------------------
# 2. hash_check.json
# ---------------------------------------------------------------------------


def test_conformance_hash_check():
    fixture = _load_fixture("hash_check.json")

    for case in fixture["sha1_encoding_cases"]:
        digest = hashlib.sha1(case["payload_utf8"].encode("utf-8")).digest()
        assert digest.hex() == case["sha1_hex"], case["id"]
        sha1_b64 = base64.b64encode(digest).decode("ascii")
        assert sha1_b64 == case["sha1_base64"], case["id"]

        captured_headers: dict[str, str] = {}

        def _token_handler(request: httpx.Request) -> httpx.Response:
            captured_headers.update(dict(request.headers))
            return httpx.Response(200, headers={"X-GUploader-UploadID": "UPLOAD_ID_1"})

        api = _make_mocked_api(_token_handler)
        upload_id = api.get_upload_token(sha1_b64, len(case["payload_utf8"]))
        assert upload_id == "UPLOAD_ID_1"
        assert captured_headers.get("x-goog-hash") == case["x_goog_hash_header"], case["id"]

    for case in fixture["remote_matches_cases"]:
        requested_bytes = [bytes.fromhex(h) for h in case["requested_sha1_hex"]]
        reply_bytes = base64.b64decode(case["response_b64"]) if case["response_b64"] else b""
        captured_requests: list[bytes] = []

        def _hash_handler(request: httpx.Request) -> httpx.Response:
            captured_requests.append(request.content)
            return httpx.Response(200, content=reply_bytes)

        api = _make_mocked_api(_hash_handler)
        matches = api.find_media_by_hashes(requested_bytes)

        # Verify outgoing HashCheck protobuf carries all requested hashes
        assert len(captured_requests) == 1
        sent = HashCheck()
        sent.ParseFromString(captured_requests[0])
        assert [item.sha1_hash for item in sent.field1.field1] == requested_bytes, case["id"]

        actual_hex_map = {k.hex(): v for k, v in matches.items()}
        assert actual_hex_map == case["expected_matches"], case["id"]


# ---------------------------------------------------------------------------
# 3. commit_replies.json
# ---------------------------------------------------------------------------


def test_conformance_commit_replies():
    fixture = _load_fixture("commit_replies.json")

    for case in fixture["cases"]:
        item_count = case["item_count"]
        reply_bytes = base64.b64decode(case["response_b64"]) if case["response_b64"] else b""
        captured_requests: list[bytes] = []

        def _commit_handler(request: httpx.Request) -> httpx.Response:
            captured_requests.append(request.content)
            return httpx.Response(200, content=reply_bytes)

        api = _make_mocked_api(_commit_handler)
        items = [
            (
                CommitToken(field1=100 + i, field2=f"tok-{i}".encode()),
                f"photo_{i}.jpg",
                hashlib.sha1(f"photo-{i}".encode()).digest(),
                1_700_000_000 + i,
            )
            for i in range(item_count)
        ]

        if case["expect_ok"]:
            keys = api.commit_uploads(items)
            assert keys == case["expected_keys"], case["id"]

            sent = CommitUpload()
            sent.ParseFromString(captured_requests[0])
            assert len(sent.field1) == item_count, case["id"]
            assert sent.field3 == b"\x01\x03", case["id"]

            for idx in case.get("rejected_indices", []):
                assert keys[idx] is None, case["id"]

            # Verify single commit_upload raises no_media_key when the returned media_key is empty
            if "single_item_error_code" in case:
                empty_single = base64.b64decode("CgIaAA==")  # 1 Field1Type with empty media_key
                api_single = _make_mocked_api(
                    lambda req, body=empty_single: httpx.Response(200, content=body)
                )
                with pytest.raises(ProtocolError) as exc_info:
                    api_single.commit_upload(*items[0])
                assert exc_info.value.code == case["single_item_error_code"], case["id"]
        else:
            with pytest.raises(ProtocolError) as exc_info:
                api.commit_uploads(items)
            assert exc_info.value.code == case["error_code"], case["id"]


# ---------------------------------------------------------------------------
# 4. albums.json
# ---------------------------------------------------------------------------


def test_conformance_albums():
    fixture = _load_fixture("albums.json")

    for case in fixture["create_album_cases"]:
        reply_bytes = base64.b64decode(case["response_b64"]) if case["response_b64"] else b""
        captured: list[bytes] = []

        def _create_handler(request: httpx.Request) -> httpx.Response:
            captured.append(request.content)
            return httpx.Response(200, content=reply_bytes)

        api = _make_mocked_api(_create_handler)
        if case["expect_ok"]:
            album_key = api.create_album(case["album_name"], case["media_keys"])
            assert album_key == case["expected_album_key"], case["id"]
            sent = CreateAlbum()
            sent.ParseFromString(captured[0])
            assert sent.album_name == case["album_name"]
            assert [m.field1.media_key for m in sent.media_keys] == case["media_keys"]
            assert sent.field3 == case["expected_request_fields"]["field3"]
            assert sent.field7.field1 == case["expected_request_fields"]["field7_field1"]
        else:
            with pytest.raises(ProtocolError) as exc_info:
                api.create_album(case["album_name"], case["media_keys"])
            assert exc_info.value.code == "no_media_key", case["id"]

    for case in fixture["add_media_to_album_cases"]:
        captured_add: list[bytes] = []

        def _add_handler(request: httpx.Request) -> httpx.Response:
            captured_add.append(request.content)
            return httpx.Response(200, content=b"")

        api = _make_mocked_api(_add_handler)
        api.add_media_to_album(case["album_media_key"], case["media_keys"])
        assert len(captured_add) == 1
        sent = AddMediaToAlbum()
        sent.ParseFromString(captured_add[0])
        assert sent.album_media_key == case["album_media_key"]
        assert list(sent.media_keys) == case["media_keys"]
        assert sent.field5.field1 == case["expected_request_fields"]["field5_field1"]


# ---------------------------------------------------------------------------
# 5. rate_limit.json
# ---------------------------------------------------------------------------


def test_conformance_rate_limit():
    fixture = _load_fixture("rate_limit.json")

    for case in fixture["http_status_cases"]:
        status = case["status"]
        body = case["body"]
        assert should_retry(status) is case["retryable"], case
        if "error_code" in case:
            code = classify_http_error(status, body, is_resume=False)
            assert code == case["error_code"], case
            assert code in ERROR_CODES
        if "resume_error_code" in case:
            code = classify_http_error(status, body, is_resume=True)
            assert code == case["resume_error_code"], case
            assert code in ERROR_CODES

    for case in fixture["rate_limit_delay_cases"]:
        delay = rate_limit_delay(case["quota_hit"], case["retry_after"])
        assert delay == pytest.approx(case["expected_seconds"]), case

    for case in fixture["backoff_cases"]:
        cfg = RetryConfig(
            initial_delay=case["initial"],
            backoff_factor=case["factor"],
            max_delay=case["max_delay"],
        )
        for _ in range(20):
            delay = calculate_backoff(case["attempt"], cfg)
            assert case["min_seconds"] <= delay <= case["max_seconds"], case


# ---------------------------------------------------------------------------
# 6. duplicate_skip.json
# ---------------------------------------------------------------------------


def test_conformance_duplicate_skip(tmp_path: Path):
    fixture = _load_fixture("duplicate_skip.json")

    for case in fixture["cases"]:
        case_dir = tmp_path / case["id"]
        case_dir.mkdir()
        target = case_dir / "sample.jpg"
        target.write_bytes(b"original-photo-bytes")

        scan_res = scan([target])
        policy = DeletePolicy(case["delete_policy"])
        upload_plan = plan(
            scan_res,
            UploadOptions(threads=1, delete_policy=policy),
            Credential(email="conformance@example.com", auth_string=SYNTHETIC_AUTH),
        )

        class _StubManager:
            def __init__(self, **kwargs):
                self._on_event = kwargs["on_event"]
                self.progress = ProgressTracker()
                self.results: list[UploadResult] = []

            def start(self, paths, files=None):
                if case["file_modified"]:
                    target.write_bytes(b"modified-photo-bytes-longer")
                status = case["status"]
                success = status in ("uploaded", "skipped")
                ur = UploadResult(
                    str(target),
                    success,
                    "MK_CONFORMANCE" if success else "",
                    error="" if success else ("Cancelled" if status == "cancelled" else "Failure"),
                    status=status,
                    reason=status,
                    verification=case["verification"],
                    error_code="" if success else ("cancelled" if status == "cancelled" else "network"),
                )
                self.results.append(ur)
                self._on_event("file_result", ur)

            def cancel(self):
                pass

        result = run(upload_plan, manager_cls=_StubManager)
        assert len(result.results) == 1
        fr = result.results[0]
        assert fr.deleted is case["expect_deleted"], case["id"]
        assert target.exists() is (not case["expect_deleted"]), case["id"]


# ---------------------------------------------------------------------------
# 7. path_normalization.json
# ---------------------------------------------------------------------------


def test_conformance_path_normalization():
    fixture = _load_fixture("path_normalization.json")

    for case in fixture["cases"]:
        path = case["path"]
        assert normalize_extension(path) == case["expected_extension"], case["id"]
        assert is_supported_path(path) is case["supported"], case["id"]
        assert auto_album_for_path(path) == case["expected_auto_album"], case["id"]


# ---------------------------------------------------------------------------
# Shared error taxonomy alignment
# ---------------------------------------------------------------------------


def test_shared_error_taxonomy_classification():
    assert set(ERROR_CODES) == {
        "auth_invalid",
        "auth_scope",
        "rate_limited",
        "upload_expired",
        "media_rejected",
        "no_media_key",
        "network",
        "cancelled",
        "partial",
    }
    assert classify_error(ProtocolError("upload_expired", "gone")) == "upload_expired"
    assert classify_error("HTTP 429 Too Many Requests") == "rate_limited"
    assert classify_error("HTTP 403 Forbidden") == "auth_scope"
    assert classify_error("HTTP 401 Unauthorized") == "auth_invalid"
    assert classify_error("Upload rejected: no media key returned") == "no_media_key"
    assert classify_error("Upload rejected (400): bad media") == "media_rejected"
    assert classify_error("Connection timed out") == "network"
    assert classify_error("Upload cancelled") == "cancelled"

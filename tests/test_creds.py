from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from click.testing import CliRunner

import gphotos.cli as cli_mod
from gphotos.cli import cli
from gphotos.config import ConfigManager, Credential, validate_auth_string


SECRET_ANDROID_ID = "3f9a1b2c4d5e6f70"
SECRET_TOKEN = "aas_et/AKppIN-SUPER-SECRET-TOKEN-VALUE"
SERVICE_PHOTOS = "oauth2:https://www.googleapis.com/auth/photos.native"


def make_auth(
    email: str = "alice@example.com",
    android_id: str = SECRET_ANDROID_ID,
    token: str = SECRET_TOKEN,
    service: str = SERVICE_PHOTOS,
    android_id_key: str = "androidId",
) -> str:
    parts = []
    if android_id is not None:
        parts.append(f"{android_id_key}={android_id}")
    if email is not None:
        parts.append(f"Email={email}")
    if token is not None:
        parts.append(f"Token={token}")
    if service is not None:
        parts.append(f"service={service}")
    return "&".join(parts)


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def cfg_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "config.json"
    monkeypatch.setattr(cli_mod, "ConfigManager", lambda: ConfigManager(config_path=path))
    monkeypatch.delenv("GP_AUTH_DATA", raising=False)
    return path


def _assert_no_secrets(result, *extra_secrets: str) -> None:
    combined = (result.stdout or "") + (result.stderr or "")
    for secret in (SECRET_TOKEN, SECRET_ANDROID_ID, *extra_secrets):
        assert secret not in combined


def test_validate_auth_string_valid_variants():
    params = validate_auth_string(make_auth())
    assert params["Email"] == "alice@example.com"
    assert params["Token"] == SECRET_TOKEN

    params_snake = validate_auth_string(make_auth(android_id_key="android_id"))
    assert params_snake["android_id"] == SECRET_ANDROID_ID


@pytest.mark.parametrize(
    "auth_str, expected_msg",
    [
        ("", "empty"),
        ("   \n", "empty"),
        ("not-a-query-string", "invalid"),
        (make_auth(token=None), "Token"),
        (make_auth(android_id=None), "androidId"),
        (make_auth(email=None), "Email"),
        (make_auth(service=None), "service"),
        (make_auth(service="oauth2:https://www.googleapis.com/auth/userinfo.profile"), "userinfo.profile"),
        (make_auth(service="oauth2:https://www.googleapis.com/auth/drive"), "photos.native"),
    ],
)
def test_validate_auth_string_rejects_invalid(auth_str: str, expected_msg: str):
    with pytest.raises(ValueError) as exc:
        validate_auth_string(auth_str)
    assert expected_msg in str(exc.value)


def test_creds_add_help_mentions_plaintext_and_permissions(runner: CliRunner, cfg_path: Path):
    res = runner.invoke(cli, ["creds", "add", "--help"])
    assert res.exit_code == 0
    out = res.output.lower()
    assert "plain text" in out
    assert "owner-only" in out
    assert "gpic creds add" in out
    assert "gphotos creds add" not in out


def test_creds_add_prompt_hidden_and_rejects_invalid(runner: CliRunner, cfg_path: Path):
    bad = make_auth(token=None)
    res_bad = runner.invoke(cli, ["creds", "add"], input=bad + "\n")
    assert res_bad.exit_code == 3
    assert "Token" in res_bad.stderr
    assert ConfigManager(cfg_path).config.credentials == []
    _assert_no_secrets(res_bad)

    userinfo = make_auth(service="oauth2:https://www.googleapis.com/auth/userinfo.profile")
    res_ui = runner.invoke(cli, ["creds", "add", "--stdin"], input=userinfo)
    assert res_ui.exit_code == 3
    assert "userinfo.profile" in res_ui.stderr
    assert "adb logcat | grep photos.native" in res_ui.stderr
    _assert_no_secrets(res_ui)

    good = make_auth()
    res_ok = runner.invoke(cli, ["creds", "add"], input=good + "\n")
    assert res_ok.exit_code == 0
    assert "Added credential for alice@example.com" in res_ok.stdout
    assert "Set as active" in res_ok.stdout
    _assert_no_secrets(res_ok)

    mgr = ConfigManager(cfg_path)
    assert len(mgr.config.credentials) == 1
    assert mgr.config.selected_email == "alice@example.com"


def test_creds_add_positional_warns_and_stdin_works(runner: CliRunner, cfg_path: Path):
    good_a = make_auth(email="alice@example.com")
    res_pos = runner.invoke(cli, ["creds", "add", good_a])
    assert res_pos.exit_code == 0
    assert "shell history" in res_pos.stderr.lower()
    _assert_no_secrets(res_pos)

    token_b = "aas_et/SECOND-SECRET-TOKEN"
    android_b = "9988776655443322"
    good_b = make_auth(email="bob@example.com", token=token_b, android_id=android_b)
    res_stdin = runner.invoke(cli, ["creds", "add", "--stdin"], input=good_b)
    assert res_stdin.exit_code == 0
    assert "Added credential for bob@example.com" in res_stdin.stdout
    _assert_no_secrets(res_stdin, token_b, android_b)


def test_creds_set_exact_case_insensitive_only(runner: CliRunner, cfg_path: Path):
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth(email="alice@example.com"))
    mgr.add_credential(make_auth(email="alice.work@example.com", token="tok2", android_id="aid2"))
    mgr.set_active("alice@example.com")

    # Partial/substring match must fail with exit code 3 and list available emails
    res_sub = runner.invoke(cli, ["creds", "set", "alice"])
    assert res_sub.exit_code == 3
    assert "alice@example.com" in res_sub.stderr
    assert "alice.work@example.com" in res_sub.stderr
    assert ConfigManager(cfg_path).config.selected_email == "alice@example.com"
    _assert_no_secrets(res_sub, "tok2", "aid2")

    # Exact case-insensitive match succeeds
    res_exact = runner.invoke(cli, ["creds", "set", "ALICE.WORK@EXAMPLE.COM"])
    assert res_exact.exit_code == 0
    assert ConfigManager(cfg_path).config.selected_email == "alice.work@example.com"
    _assert_no_secrets(res_exact, "tok2", "aid2")


def test_creds_remove_missing_confirmation_and_yes(runner: CliRunner, cfg_path: Path):
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth(email="alice@example.com"))
    mgr.add_credential(make_auth(email="bob@example.com", token="tok2", android_id="aid2"))
    mgr.set_active("alice@example.com")

    # Missing account (and substring) exits 3 and says nothing removed
    res_missing = runner.invoke(cli, ["creds", "remove", "missing@example.com", "--yes"])
    assert res_missing.exit_code == 3
    assert "Nothing removed" in res_missing.stderr
    assert "alice@example.com" in res_missing.stderr
    assert "bob@example.com" in res_missing.stderr

    res_sub = runner.invoke(cli, ["creds", "remove", "bob", "--yes"])
    assert res_sub.exit_code == 3
    assert len(ConfigManager(cfg_path).config.credentials) == 2

    # Decline confirmation keeps account
    res_abort = runner.invoke(cli, ["creds", "remove", "bob@example.com"], input="n\n")
    assert res_abort.exit_code != 0
    assert len(ConfigManager(cfg_path).config.credentials) == 2

    # Confirm via prompt removes account
    res_confirm = runner.invoke(cli, ["creds", "remove", "BOB@EXAMPLE.COM"], input="y\n")
    assert res_confirm.exit_code == 0
    assert "Removed credential for bob@example.com" in res_confirm.stdout
    assert [c.email for c in ConfigManager(cfg_path).config.credentials] == ["alice@example.com"]

    # --yes removes without prompt
    res_yes = runner.invoke(cli, ["creds", "remove", "alice@example.com", "--yes"])
    assert res_yes.exit_code == 0
    assert "Removed credential for alice@example.com" in res_yes.stdout
    assert ConfigManager(cfg_path).config.credentials == []


def test_creds_list_rich_table_and_no_secrets(runner: CliRunner, cfg_path: Path):
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth(email="alice@example.com"))
    mgr.set_active("alice@example.com")
    mgr.mark_used("alice@example.com")
    # Legacy credential without token in auth_string
    mgr.config.credentials.append(
        Credential(
            email="broken@example.com",
            auth_string="androidId=legacyid&Email=broken@example.com&service=photos.native",
        )
    )
    mgr.save()

    res = runner.invoke(cli, ["creds", "list"])
    assert res.exit_code == 0
    for header in ("Email", "Active", "Token Present", "Service", "Last Used"):
        assert header in res.stdout
    assert "alice@example.com" in res.stdout
    assert "broken@example.com" in res.stdout
    assert "yes" in res.stdout
    assert "no" in res.stdout
    assert "never" in res.stdout
    _assert_no_secrets(res, "legacyid")


def test_upload_no_creds_message_uses_gpic(runner: CliRunner, cfg_path: Path, tmp_path: Path):
    img = tmp_path / "photo.jpg"
    img.write_bytes(b"fake")
    res = runner.invoke(cli, ["upload", str(img)])
    assert res.exit_code == 3
    assert "gpic creds add" in res.stderr
    assert "gphotos creds add" not in res.stderr


def test_upload_account_flag_does_not_mutate_active_and_updates_last_used(
    runner: CliRunner, cfg_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    token_b = "aas_et/BOB-SECRET-TOKEN"
    android_b = "1122334455667788"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth(email="a@example.com"))
    mgr.add_credential(make_auth(email="b@example.com", token=token_b, android_id=android_b))
    mgr.set_active("a@example.com")

    img = tmp_path / "photo.jpg"
    img.write_bytes(b"fake")

    # Unknown account exits 3 before upload
    res_unknown = runner.invoke(cli, ["upload", "--account", "c@example.com", str(img)])
    assert res_unknown.exit_code == 3
    assert "a@example.com" in res_unknown.stderr
    assert "b@example.com" in res_unknown.stderr
    _assert_no_secrets(res_unknown, token_b, android_b)

    used_creds: list[Credential] = []

    class DummyProgress:
        total_files = 1
        total_bytes = 4
        done_count = 1
        completed = 1
        failed = 0
        skipped = 0

    class DummyManager:
        def __init__(self, credential, **kwargs):
            used_creds.append(credential)
            self.progress = DummyProgress()
            self.results = []
            self._threads = kwargs.get("threads") or 1
            self._on_event = kwargs.get("on_event")

        @staticmethod
        def auto_threads(files):
            return 1

        def _scan_files(self, paths):
            return [str(img)]

        def start(self, paths, files=None):
            pass

        def cancel(self):
            pass

    class DummyDisplay:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", DummyManager)
    monkeypatch.setattr(cli_mod, "RichUploadDisplay", DummyDisplay)

    res = runner.invoke(cli, ["upload", "--account", "b@example.com", str(img)])
    assert res.exit_code == 0
    assert len(used_creds) == 1
    assert used_creds[0].email == "b@example.com"
    assert "b@example.com" in res.stdout
    _assert_no_secrets(res, token_b, android_b)

    reloaded = ConfigManager(cfg_path)
    assert reloaded.config.selected_email == "a@example.com"
    assert reloaded.get_credential("a@example.com").last_used == ""
    last_used_b = reloaded.get_credential("b@example.com").last_used
    assert last_used_b != ""
    datetime.fromisoformat(last_used_b)


def test_auth_manager_403_bad_authentication_maps_to_auth_invalid():
    import httpx
    from gphotos.auth import AuthManager
    from gphotos.retry import ProtocolError

    def _make_mgr(status: int, body: str) -> AuthManager:
        client = httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(status, text=body)
            )
        )
        return AuthManager(client)

    with pytest.raises(ProtocolError) as exc_bad:
        _make_mgr(403, "Error=BadAuthentication\n").get_bearer_token(make_auth())
    assert exc_bad.value.code == "auth_invalid"

    with pytest.raises(ProtocolError) as exc_scope:
        _make_mgr(403, "Error=Forbidden\n").get_bearer_token(make_auth())
    assert exc_scope.value.code == "auth_scope"

    with pytest.raises(ProtocolError) as exc_401:
        _make_mgr(401, "Unauthorized").get_bearer_token(make_auth())
    assert exc_401.value.code == "auth_invalid"


def test_creds_add_feedback_env_update_second_account_and_empty_stdin(
    runner: CliRunner, cfg_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # 1. Empty --stdin prints photos.native filter hint
    res_empty = runner.invoke(cli, ["creds", "add", "--stdin"], input="   \n")
    assert res_empty.exit_code == 3
    assert "photos.native" in res_empty.stderr
    assert "stdin" in res_empty.stderr.lower()

    # 2. GP_AUTH_DATA env var announcement
    monkeypatch.setenv("GP_AUTH_DATA", make_auth(email="alice@example.com"))
    res_env = runner.invoke(cli, ["creds", "add"])
    assert res_env.exit_code == 0
    assert "GP_AUTH_DATA" in res_env.stderr
    assert "Added credential for alice@example.com" in res_env.stdout
    assert "Set as active" in res_env.stdout
    _assert_no_secrets(res_env)
    monkeypatch.delenv("GP_AUTH_DATA", raising=False)

    # 3. Re-adding same email distinguishes Updated vs Added
    res_upd = runner.invoke(
        cli, ["creds", "add", "--stdin"], input=make_auth(email="alice@example.com")
    )
    assert res_upd.exit_code == 0
    assert "Updated credential for alice@example.com" in res_upd.stdout
    _assert_no_secrets(res_upd)

    # 4. Adding a second account notes active account remains + gpic creds set hint
    res_second = runner.invoke(
        cli, ["creds", "add", "--stdin"], input=make_auth(email="bob@example.com")
    )
    assert res_second.exit_code == 0
    assert "Added credential for bob@example.com" in res_second.stdout
    assert "Active account remains alice@example.com" in res_second.stdout
    assert "gpic creds set bob@example.com" in res_second.stdout
    _assert_no_secrets(res_second)


def test_creds_list_compact_service_and_help_docstrings(runner: CliRunner, cfg_path: Path):
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth(email="alice@example.com"))
    mgr.set_active("alice@example.com")

    res = runner.invoke(cli, ["creds", "list", "--no-color"])
    assert res.exit_code == 0
    assert "photos.native" in res.stdout
    assert "oauth2:https://www.googleapis.com/auth/photos.native" not in res.stdout

    res_remove_help = runner.invoke(cli, ["creds", "remove", "--help"])
    assert res_remove_help.exit_code == 0
    assert "Remove" in res_remove_help.stdout

    res_set_help = runner.invoke(cli, ["creds", "set", "--help"])
    assert res_set_help.exit_code == 0
    assert "active" in res_set_help.stdout.lower()

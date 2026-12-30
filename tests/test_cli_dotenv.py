import os
from pathlib import Path

import pytest

from freefall import cli

KEY = "OPENCODE_GO_API_KEY"


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(cli, "__file__", str(tmp_path / "src/freefall/cli.py"))
    monkeypatch.setenv(KEY, "placeholder")
    monkeypatch.delenv(KEY, raising=False)
    (tmp_path / "pyproject.toml").touch()
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    (elsewhere / ".env").write_text(f"{KEY}=untrusted")
    return tmp_path / ".env"


def test_entrypoint_loads_checkout(checkout, monkeypatch):
    checkout.write_text(f'{KEY}="synthetic-key"\n', encoding="utf-8-sig")
    monkeypatch.setattr("freefall.redact.install_output_redaction", lambda: None)
    monkeypatch.setattr(cli, "cmd_opencode", lambda args: int(os.getenv(KEY) != "synthetic-key"))
    assert cli.main(["opencode", "--send-to", "go"]) == 0


def test_shell_wins(checkout, monkeypatch):
    monkeypatch.setenv(KEY, "session")
    checkout.write_text(f"{KEY}=file")
    cli._load_dotenv()
    assert os.environ[KEY] == "session"


def test_no_cwd_lookup_and_user_fallback(checkout):
    cli._load_dotenv()
    assert KEY not in os.environ
    user = checkout.parent / ".config/freefall/.env"
    user.parent.mkdir(parents=True)
    user.write_text(f"{KEY}=user")
    checkout.write_text(f"{KEY}=")
    cli._load_dotenv()
    assert os.environ[KEY] == "user"

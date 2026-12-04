"""Unit tests for per-assignment secret propagation and dynamic backfill prefixes."""
import sys
import types
from unittest import mock

import pytest


def _ensure_stub_deps():
    """Allow running unit tests without PyGithub or PyNaCl installed locally."""
    if "nacl" not in sys.modules:
        nacl = types.ModuleType("nacl")
        nacl.encoding = types.SimpleNamespace(Base64Encoder=object)
        nacl.public = types.SimpleNamespace(PublicKey=object, SealedBox=object)
        sys.modules["nacl"] = nacl
        sys.modules["nacl.encoding"] = nacl.encoding
        sys.modules["nacl.public"] = nacl.public
    if "github" not in sys.modules:
        gh = types.ModuleType("github")
        gh.Auth = types.SimpleNamespace(Token=lambda t: t)
        gh.Github = object
        gh.GithubException = Exception
        sys.modules["github"] = gh


_ensure_stub_deps()

import backfill_repo_secrets  # noqa: E402
import provision_from_issue  # noqa: E402
import provision_repos  # noqa: E402
import requests  # noqa: E402


def test_secrets_for_assignment_defaults_without_extra_secrets():
    pairs = provision_repos.secrets_for_assignment("FM2")
    assert pairs == [("MOODLE_URL", "MOODLE_URL"), ("MOODLE_TOKEN", "MOODLE_TOKEN")]
    assert provision_repos.secrets_for_assignment(None) == pairs


def test_secrets_for_assignment_includes_extra_secrets(monkeypatch):
    fake_cfg = dict(provision_repos.ASSIGNMENT_CONFIG)
    fake_cfg["DAEM1U7"] = {
        "template": "dae-m1u7-blueprint-template",
        "prefix": "dae-m1u7-blueprint",
        "private": True,
        "extra_secrets": {"LABKIT_MARKING_KEY_B64": "LABKIT_MARKING_KEY_DAEM1U7"},
    }
    monkeypatch.setattr(provision_repos, "ASSIGNMENT_CONFIG", fake_cfg)
    assert provision_repos.secrets_for_assignment("DAEM1U7") == [
        ("MOODLE_URL", "MOODLE_URL"),
        ("MOODLE_TOKEN", "MOODLE_TOKEN"),
        ("LABKIT_MARKING_KEY_B64", "LABKIT_MARKING_KEY_DAEM1U7"),
    ]


def test_set_private_repo_secrets_pushes_extra_secret_and_keeps_stdout_clean(monkeypatch, capsys):
    fake_cfg = dict(provision_repos.ASSIGNMENT_CONFIG)
    fake_cfg["DAEM2U5"] = {
        "template": "dae-m2u5-sql-lab-1-template",
        "prefix": "dae-m2u5-sql-lab-1",
        "private": True,
        "extra_secrets": {"LABKIT_MARKING_KEY_B64": "LABKIT_MARKING_KEY_DAEM2U5"},
    }
    monkeypatch.setattr(provision_repos, "ASSIGNMENT_CONFIG", fake_cfg)
    monkeypatch.setenv("MOODLE_URL", "https://learn.izen.ai/webservice/rest/server.php")
    monkeypatch.setenv("MOODLE_TOKEN", "tok")
    monkeypatch.setenv("LABKIT_MARKING_KEY_DAEM2U5", "b64-secret-key")

    pushed = []
    monkeypatch.setattr(
        provision_repos,
        "set_repo_secret",
        lambda token, repo, name, val: pushed.append((repo, name, val)),
    )

    provision_repos.set_private_repo_secrets("pat", "dae-m2u5-sql-lab-1-alice", "DAEM2U5")
    captured = capsys.readouterr()
    assert captured.out == ""  # must never leak secret telemetry into public issue comments
    assert "[create] set repo secret LABKIT_MARKING_KEY_B64" in captured.err
    assert pushed == [
        ("dae-m2u5-sql-lab-1-alice", "MOODLE_URL", "https://learn.izen.ai/webservice/rest/server.php"),
        ("dae-m2u5-sql-lab-1-alice", "MOODLE_TOKEN", "tok"),
        ("dae-m2u5-sql-lab-1-alice", "LABKIT_MARKING_KEY_B64", "b64-secret-key"),
    ]


def test_provision_from_issue_handles_requests_http_error(monkeypatch, capsys):
    monkeypatch.setenv("PROVISION_PAT", "fake-pat")
    monkeypatch.setenv("GITHUB_USERNAME", "alice")
    monkeypatch.setenv("ASSIGNMENT_CODE", "FM2")
    monkeypatch.setattr(provision_from_issue, "is_known_student", lambda u: True)
    monkeypatch.setattr(provision_from_issue, "Github", lambda auth=None: object())
    monkeypatch.setattr(provision_from_issue, "repo_exists", lambda gh, name: False)

    def _boom(*args, **kwargs):
        raise requests.HTTPError("404 Template Not Found")

    monkeypatch.setattr(provision_from_issue, "generate_from_template", _boom)

    with pytest.raises(SystemExit) as exc:
        provision_from_issue.main()
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "Something went wrong creating your repo" in captured.out
    assert "404 Template Not Found" in captured.err


def test_backfill_prefixes_derived_from_assignment_config():
    prefixes = backfill_repo_secrets.private_repo_prefixes()
    assert "fm3-python-programming-" in prefixes
    assert "fm5-pandas-" in prefixes  # legacy prefix preserved
    assert "mle-m2a-regression-metrics-" in prefixes
    assert backfill_repo_secrets.assignment_code_for_repo("fm8-feature-engineering-alice") == "FM7"
    assert backfill_repo_secrets.assignment_code_for_repo("unknown-repo-alice") is None

"""`session_boot.py --reconcile-companion`: resolves provably dead attempts, never starts anything."""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import companion_dispatch as dispatch  # noqa: E402
import session_boot  # noqa: E402
from test_companion_dispatch import _fixture  # noqa: E402
from test_companion_reconcile import _attempt  # noqa: E402


@pytest.fixture
def world(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    runtime = dispatch._runtime()
    monkeypatch.setattr(dispatch, "_sdk_modules", lambda: (runtime[3], runtime[4]))
    # nothing may ever start from this command: any start attempt is a test failure
    monkeypatch.setattr(runtime[3].AgentLauncher, "start",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("reconcile must never start")))
    return claim, calls, config, tmp_path


def _scan(monkeypatch, result, seen=None):
    monkeypatch.setattr(dispatch, "_children_scan",
                        lambda *args: (seen.append(args) if seen is not None else None) or result)


def test_dead_old_attempt_is_abandoned_without_any_start(world, monkeypatch):
    claim, calls, config, tmp_path = world
    path = _attempt(tmp_path, claim, age=timedelta(minutes=20))
    _scan(monkeypatch, "none")
    result = dispatch.reconcile_attempts(config=config)
    assert result["status"] == "reconciled" and result["started"] is False
    assert [row["dispatch_name"] for row in result["abandoned"]] == [claim["dispatch_name"]]
    assert result["blocked"] == [] and calls == []
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "abandoned"
    log = (tmp_path / ".ticket-master-companion" / dispatch.RECONCILE_LOG).read_text(encoding="utf-8")
    assert json.loads(log.splitlines()[-1])["resolved_by"]["session_id"] == "reconcile-only"


@pytest.mark.parametrize("scan", ["live", "unknown"])
def test_live_or_unclear_attempt_stays_blocked_and_unchanged(world, monkeypatch, scan):
    claim, calls, config, tmp_path = world
    path = _attempt(tmp_path, claim, age=timedelta(minutes=20))
    _scan(monkeypatch, scan)
    result = dispatch.reconcile_attempts(config=config)
    assert result["abandoned"] == [] and len(result["blocked"]) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "invoked-unknown"


def test_recent_attempt_is_blocked_and_not_scanned(world, monkeypatch):
    claim, calls, config, tmp_path = world
    _attempt(tmp_path, claim, age=timedelta(minutes=2))
    seen = []
    _scan(monkeypatch, "none", seen)
    result = dispatch.reconcile_attempts(config=config)
    assert len(result["blocked"]) == 1 and seen == []


@pytest.mark.parametrize("resolver_elevated, elevated_field, outcome", [
    (False, "absent", "blocked"),    # old attempt, unprivileged resolver: blind spot, stays blocked
    (False, True, "blocked"),
    (False, False, "abandoned"),     # an unprivileged attempt cannot have an elevated child
    (True, "absent", "abandoned"),   # only an elevated run resolves an old attempt
])
def test_old_attempts_are_resolved_only_by_an_elevated_run(world, monkeypatch, resolver_elevated,
                                                          elevated_field, outcome):
    claim, calls, config, tmp_path = world
    path = _attempt(tmp_path, claim, age=timedelta(minutes=20))
    record = json.loads(path.read_text(encoding="utf-8"))
    if elevated_field != "absent":
        record["elevated"] = elevated_field
    path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(dispatch, "_is_elevated", lambda: resolver_elevated)
    monkeypatch.setattr(dispatch, "_children_scan",
                        lambda name, wd, cwd, since, blind=True: "unknown" if blind else "none")
    result = dispatch.reconcile_attempts(config=config)
    assert [row["dispatch_name"] for row in result[outcome]] == [claim["dispatch_name"]]
    assert result["elevated"] is resolver_elevated


def test_a_blocked_old_attempt_names_the_elevated_way_out(world, monkeypatch):
    claim, calls, config, tmp_path = world
    _attempt(tmp_path, claim, age=timedelta(minutes=20))
    monkeypatch.setattr(dispatch, "_is_elevated", lambda: False)
    _scan(monkeypatch, "unknown")
    row = dispatch.reconcile_attempts(config=config)["blocked"][0]
    assert "elevated" in row["hint"]


def test_one_blocked_attempt_does_not_hide_a_resolvable_one(world, monkeypatch):
    claim, calls, config, tmp_path = world
    other = session_boot.companion_claim("other-session", config=config)
    _attempt(tmp_path, claim, age=timedelta(minutes=20))
    _attempt(tmp_path, other, age=timedelta(minutes=20))
    monkeypatch.setattr(dispatch, "_children_scan",
                        lambda name, *a: "live" if name == claim["dispatch_name"] else "none")
    result = dispatch.reconcile_attempts(config=config)
    assert [r["dispatch_name"] for r in result["abandoned"]] == [other["dispatch_name"]]
    assert [r["dispatch_name"] for r in result["blocked"]] == [claim["dispatch_name"]]


def test_no_attempts_and_disabled_profile(world, tmp_path, monkeypatch):
    claim, calls, config, tmp = world
    assert dispatch.reconcile_attempts(config=config) == {
        "status": "reconciled", "started": False, "elevated": dispatch._is_elevated(),
        "abandoned": [], "blocked": []}
    profile = Path(config["session_profile_path"])
    data = json.loads(profile.read_text(encoding="utf-8"))
    data["settings"]["companion"]["enabled"] = False
    profile.write_text(json.dumps(data), encoding="utf-8")
    assert dispatch.reconcile_attempts(config=config) == {"status": "disabled"}


def test_cli_switch_runs_the_resolver_and_nothing_else(world, monkeypatch, capsys):
    claim, calls, config, tmp_path = world
    _attempt(tmp_path, claim, age=timedelta(minutes=20))
    _scan(monkeypatch, "none")
    monkeypatch.setattr(session_boot.config_paths, "tm_config", lambda path=None: config)
    monkeypatch.setattr(sys, "argv", ["session_boot.py", "--reconcile-companion"])
    assert session_boot._cli() == 0
    out = json.loads(capsys.readouterr().out)
    assert out["started"] is False and len(out["abandoned"]) == 1 and calls == []

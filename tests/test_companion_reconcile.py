"""Automatic resolver for an unregistered start attempt (fake-only, never launches anything)."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import companion_dispatch as dispatch  # noqa: E402
import session_boot  # noqa: E402
from test_companion_dispatch import _admission, _file, _fixture  # noqa: E402


def _attempt(tmp_path, claim, *, age, status="invoked-unknown", paths=True):
    """A prior attempt that left no registry record (the launcher never published one)."""
    record = {"schema": dispatch.ATTEMPT_SCHEMA, "session_id": claim["session_id"],
              "claim_id": claim["claim_id"], "dispatch_name": claim["dispatch_name"],
              "created_at": (datetime.now(timezone.utc) - age).isoformat(), "status": status}
    if paths:
        work_dir = tmp_path / f"agent_{claim['dispatch_name']}"
        record.update(expected_work_dir=str(work_dir), expected_cwd=str(work_dir))
    path = tmp_path / ".ticket-master-companion" / f"{claim['session_id']}.dispatch-attempt"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _second(tmp_path, monkeypatch, *, age, scan, **kwargs):
    first, calls, config = _fixture(tmp_path, monkeypatch)
    second = session_boot.companion_claim("next-session", config=config)
    path = _attempt(tmp_path, first, age=age, **kwargs)
    seen = []
    monkeypatch.setattr(dispatch, "_children_scan",
                        lambda *args: seen.append(args) or scan)
    monkeypatch.setattr(session_boot, "companion_ack",
                        lambda *a, **k: {"acceptance_evidence": {"pid": 43}})
    return first, second, calls, config, path, seen


def _run(tmp_path, second, config):
    return dispatch.dispatch_companion(second["session_id"],
                                       _file(tmp_path, _admission(second)), config=config)


def test_dead_old_attempt_is_abandoned_logged_and_frees_the_slot(tmp_path, monkeypatch):
    first, second, calls, config, path, seen = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none")
    assert _run(tmp_path, second, config)["status"] == "accepted"
    assert len(calls) == 1 and seen[0][0] == first["dispatch_name"]
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["status"] == "abandoned" and record["previous_status"] == "invoked-unknown"
    assert "abandoned_at" in record and "no child" in record["abandoned_reason"]
    log = (tmp_path / ".ticket-master-companion" / dispatch.RECONCILE_LOG).read_text(encoding="utf-8")
    entry = json.loads(log.splitlines()[-1])
    assert entry["action"] == "abandoned" and entry["dispatch_name"] == first["dispatch_name"]


def test_live_child_keeps_the_ledger_blocked(tmp_path, monkeypatch):
    first, second, calls, config, path, _ = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="live")
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)
    assert calls == []
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "invoked-unknown"


def test_unknown_process_state_keeps_the_ledger_blocked(tmp_path, monkeypatch):
    first, second, calls, config, path, _ = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="unknown")
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "invoked-unknown"


def test_recent_attempt_is_not_even_scanned(tmp_path, monkeypatch):
    # a start in flight has not published its registry record yet
    first, second, calls, config, path, seen = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=2), scan="none")
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)
    assert seen == [] and calls == []


def test_attempt_without_own_paths_is_never_abandoned(tmp_path, monkeypatch):
    first, calls, config = _fixture(tmp_path, monkeypatch)
    second = session_boot.companion_claim("next-session", config=config)
    _attempt(tmp_path, first, age=timedelta(hours=3), paths=False)
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)  # real scan: missing paths -> unknown
    assert calls == []


def test_abandoned_attempt_is_terminal_and_never_rescanned(tmp_path, monkeypatch):
    first, second, calls, config, path, seen = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none", status="abandoned")
    monkeypatch.setattr(dispatch, "_children_scan",
                        lambda *a: (_ for _ in ()).throw(AssertionError("rescanned")))
    assert _run(tmp_path, second, config)["status"] == "accepted"


def test_abandoned_claim_is_never_restarted(tmp_path, monkeypatch):
    first, second, calls, config, path, _ = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none", status="abandoned")
    result = dispatch.dispatch_companion(
        first["session_id"], _file(tmp_path, _admission(first)), config=config)
    assert result["status"] == "pending-reconcile" and calls == []


def test_attempt_status_follows_the_start(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    attempt = tmp_path / ".ticket-master-companion" / "test-session.dispatch-attempt"
    monkeypatch.setattr(session_boot, "companion_ack",
                        lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    assert dispatch.dispatch_companion("test-session", _file(tmp_path, _admission(claim)),
                                       config=config)["status"] == "accepted"
    record = json.loads(attempt.read_text(encoding="utf-8"))
    assert record["status"] == "accepted" and "updated_at" in record


def test_attempt_status_records_a_failed_ack(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    attempt = tmp_path / ".ticket-master-companion" / "test-session.dispatch-attempt"
    monkeypatch.setattr(session_boot, "companion_ack",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("no PID")))
    dispatch.dispatch_companion("test-session", _file(tmp_path, _admission(claim)), config=config)
    assert json.loads(attempt.read_text(encoding="utf-8"))["status"] == "ack-unavailable"


def test_attempt_status_records_a_raising_launcher(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    attempt = tmp_path / ".ticket-master-companion" / "test-session.dispatch-attempt"
    runtime = dispatch._runtime()

    class Raising(runtime[3].AgentLauncher):
        def start(self, name, **kwargs):
            raise RuntimeError("boom")

    monkeypatch.setattr(dispatch, "_runtime", lambda: (*runtime[:3], SimpleNamespace(
        AgentLauncher=Raising, AgentProcessRegistry=runtime[3].AgentProcessRegistry), runtime[4]))
    dispatch.dispatch_companion("test-session", _file(tmp_path, _admission(claim)), config=config)
    record = json.loads(attempt.read_text(encoding="utf-8"))
    assert record["status"] == "launcher-raised" and record["error"] == "RuntimeError"


class _Gone(Exception):
    pass


class _Err(Exception):
    pass


def _fake_psutil(monkeypatch, rows, *, me="me", boom_iter=False):
    """rows: list of (username, cmdline, cwd) with cwd/cmdline possibly an Exception to raise."""
    def process(row):
        user, command, cwd = row[:3]
        born = row[3] if len(row) > 3 else 2_000_000_000.0  # default: created after the attempt

        def get(value):
            def call():
                if isinstance(value, Exception):
                    raise value
                return value
            return call

        return SimpleNamespace(username=get(user), cmdline=get(command), cwd=get(cwd),
                               create_time=get(born))

    def iterate():
        if boom_iter:
            raise _Err("enumeration failed")
        return [process(r) for r in rows]

    monkeypatch.setitem(sys.modules, "psutil", SimpleNamespace(
        Error=_Err, NoSuchProcess=_Gone, Process=lambda: SimpleNamespace(username=lambda: me),
        process_iter=iterate))


NAME, WORK, SINCE = "tm-" + "a" * 32, "C:/sdk/agent_x", 1_000_000_000.0


def test_scan_none_only_after_a_complete_clean_enumeration(monkeypatch):
    _fake_psutil(monkeypatch, [("me", ["python", "other.py"], "C:/elsewhere"),
                               ("someone-else", _Err("denied"), _Err("denied"))])  # foreign: ignored
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "none"


def test_scan_finds_the_child_by_name_or_work_dir(monkeypatch):
    _fake_psutil(monkeypatch, [("me", ["codex", NAME], "C:/elsewhere")])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "live"
    _fake_psutil(monkeypatch, [("me", ["codex"], WORK + "/sub")])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "live"


@pytest.mark.parametrize("rows, kwargs", [
    ([("me", ["x"], _Err("access denied"))], {}),       # own process we cannot read
    ([("me", _Err("access denied"), "C:/x")], {}),
    ([], {"boom_iter": True}),                          # enumeration itself failed
])
def test_scan_unknown_when_an_own_process_or_the_enumeration_is_unreadable(monkeypatch, rows, kwargs):
    _fake_psutil(monkeypatch, rows, **kwargs)
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "unknown"


def test_scan_unknown_without_psutil_or_without_attempt_paths(monkeypatch):
    monkeypatch.setitem(sys.modules, "psutil", None)
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "unknown"
    _fake_psutil(monkeypatch, [])
    assert dispatch._children_scan(NAME, None, WORK, SINCE) == "unknown"
    assert dispatch._children_scan(NAME, WORK, "", SINCE) == "unknown"


def test_scan_skips_unreadable_processes_older_than_the_attempt_only(monkeypatch):
    # an elevated same-account process that already ran before the attempt cannot be its child
    _fake_psutil(monkeypatch, [("me", _Err("denied"), _Err("denied"), SINCE - 100)])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "none"
    _fake_psutil(monkeypatch, [("me", _Err("denied"), _Err("denied"), SINCE + 5)])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "unknown"
    _fake_psutil(monkeypatch, [("me", ["codex", NAME], "C:/x", SINCE - 100)])  # old, even with the name
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "none"
    _fake_psutil(monkeypatch, [("elevated-user-unreadable", _Err("d"), _Err("d"))])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE, False) == "none"  # foreign owner


YOUNG, OLD = SINCE + 5, SINCE - 100


def test_unreadable_owner_young_process_blocks_when_the_child_could_be_elevated(monkeypatch):
    _fake_psutil(monkeypatch, [(_Err("denied"), _Err("denied"), _Err("denied"), YOUNG)])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE, True) == "unknown"
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE) == "unknown"  # default is the safe one
    # no blind spot (non-elevated attempt, or an elevated resolver): such a process is skipped
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE, False) == "none"
    # created before the attempt: cannot be its child, whatever it is
    _fake_psutil(monkeypatch, [(_Err("denied"), _Err("denied"), _Err("denied"), OLD)])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE, True) == "none"
    # creation time unreadable on top: unknown
    _fake_psutil(monkeypatch, [(_Err("denied"), _Err("denied"), _Err("denied"), _Err("denied"))])
    assert dispatch._children_scan(NAME, WORK, WORK, SINCE, True) == "unknown"


@pytest.mark.parametrize("attempt_elevated, resolver_elevated, blind", [
    (True, False, True),    # elevated child, unprivileged resolver: cannot look inside
    (None, False, True),    # unknown elevation of the attempt counts as elevated
    ("absent", False, True),
    (False, False, False),  # unprivileged attempt cannot have elevated children
    (True, True, False),    # elevated resolver sees everything
    (True, None, True),     # resolver's own elevation unknown
])
def test_blind_spot_follows_attempt_and_resolver_elevation(
        tmp_path, monkeypatch, attempt_elevated, resolver_elevated, blind):
    first, second, calls, config, path, seen = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none")
    record = json.loads(path.read_text(encoding="utf-8"))
    if attempt_elevated != "absent":
        record["elevated"] = attempt_elevated
    path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(dispatch, "_is_elevated", lambda: resolver_elevated)
    assert _run(tmp_path, second, config)["status"] == "accepted"
    assert seen[0][4] is blind


def test_new_attempt_records_whether_it_was_elevated(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(dispatch, "_is_elevated", lambda: True)
    monkeypatch.setattr(session_boot, "companion_ack",
                        lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    dispatch.dispatch_companion("test-session", _file(tmp_path, _admission(claim)), config=config)
    attempt = tmp_path / ".ticket-master-companion" / "test-session.dispatch-attempt"
    assert json.loads(attempt.read_text(encoding="utf-8"))["elevated"] is True


def test_elevated_attempt_with_unreadable_young_process_stays_blocked_end_to_end(tmp_path, monkeypatch):
    first, calls, config = _fixture(tmp_path, monkeypatch)
    second = session_boot.companion_claim("next-session", config=config)
    path = _attempt(tmp_path, first, age=timedelta(minutes=20))
    record = json.loads(path.read_text(encoding="utf-8"))
    record["elevated"] = True
    path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(dispatch, "_is_elevated", lambda: False)
    born = datetime.fromisoformat(record["created_at"]).timestamp() + 30
    _fake_psutil(monkeypatch, [(_Err("denied"), _Err("denied"), _Err("denied"), born)])
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "invoked-unknown" and calls == []
    record["elevated"] = False  # same world, non-elevated attempt: resolver fires
    path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(session_boot, "companion_ack",
                        lambda *a, **k: {"acceptance_evidence": {"pid": 43}})
    assert _run(tmp_path, second, config)["status"] == "accepted"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "abandoned"


def test_log_names_who_resolved(tmp_path, monkeypatch):
    first, second, calls, config, path, _ = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none")
    monkeypatch.setattr(dispatch.socket, "gethostname", lambda: "HOST-A")
    assert _run(tmp_path, second, config)["status"] == "accepted"
    entry = json.loads((tmp_path / ".ticket-master-companion" / dispatch.RECONCILE_LOG)
                       .read_text(encoding="utf-8").splitlines()[-1])
    who = {"session_id": second["session_id"], "pid": os.getpid(), "host": "HOST-A"}
    assert entry["resolved_by"] == who
    assert json.loads(path.read_text(encoding="utf-8"))["abandoned_by"] == who


def test_log_is_written_before_the_attempt_is_marked(tmp_path, monkeypatch):
    first, second, calls, config, path, _ = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none")

    def crash(*args, **kwargs):
        raise OSError("crash between log and mark")

    monkeypatch.setattr(dispatch, "_update_attempt", crash)
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)
    log = tmp_path / ".ticket-master-companion" / dispatch.RECONCILE_LOG
    assert log.exists() and json.loads(log.read_text(encoding="utf-8").splitlines()[0])["action"] == "abandoned"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "invoked-unknown"
    assert calls == []


def test_no_abandoned_attempt_without_a_log_entry(tmp_path, monkeypatch):
    first, second, calls, config, path, _ = _second(
        tmp_path, monkeypatch, age=timedelta(minutes=20), scan="none")
    (tmp_path / ".ticket-master-companion" / dispatch.RECONCILE_LOG).mkdir()  # log cannot be opened
    with pytest.raises(ValueError, match="cannot be reconciled"):
        _run(tmp_path, second, config)
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "invoked-unknown"
    assert calls == []

"""Per-area runtime activation (`active_areas`) and the read-area review conditions."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import session_boot  # noqa: E402
import session_profile  # noqa: E402

AREAS = ("approval_routing", "decision_draw", "attention", "audit", "companion", "umbruch")
_MISSING = object()
READ_AREAS = ["approval_routing", "decision_draw", "attention"]


def _write(path: Path, *, compatibility="pending", active_areas=_MISSING, enabled=AREAS) -> Path:
    data = {"schema": "ticket-master.session-profile.v1", "runtime_compatibility": compatibility,
            "settings": {name: {"enabled": True} for name in enabled}}
    if active_areas is not _MISSING:
        data["active_areas"] = active_areas
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _effective(tmp_path, monkeypatch, **kwargs):
    monkeypatch.setenv("TM_SESSION_PROFILE", str(_write(tmp_path / "p.json", **kwargs)))
    return session_profile.effective_settings()


def _enabled(result):
    return {name for name, value in result["settings"].items() if value["enabled"]}


def test_pending_without_active_areas_disables_every_area(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch)
    assert _enabled(result) == set()
    assert result["active_areas"] == []


def test_active_areas_lift_the_pending_gate_only_for_named_areas(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch, active_areas=READ_AREAS)
    assert _enabled(result) == set(READ_AREAS)
    assert result["runtime_compatibility"] == "pending"
    assert result["active_areas"] == READ_AREAS
    assert result["requested"]["companion"]["enabled"] is True  # the wish is preserved


def test_active_area_never_enables_what_the_profile_did_not_request(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch, active_areas=READ_AREAS, enabled=("attention",))
    assert _enabled(result) == {"attention"}


def test_global_active_still_enables_everything(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch, compatibility="active", active_areas=["attention"])
    assert _enabled(result) == set(AREAS)


@pytest.mark.parametrize("bad", [
    ["companion"],                  # blocked: needs AgentLauncher, workroot, role model
    ["audit"],                      # blocked until source review A10/A11 are met
    ["approval_routing", "companion"],
    ["attention", "audit"],
    ["umbruch", "companion"], ["umbruch", "audit"],   # umbruch alone is fine, never together with a blocked area
    [["attention"]], [{}], [[]], [1.5], [3], [{"attention": 1}],  # unhashable/non-str elements: no traceback
    ["Attention"],                  # case variant
    ["attention "],                 # whitespace variant
    ["unknown_area"],
    ["attention", "attention"],     # duplicate
    [""], [1], [None], [True],
    "attention", {"attention": True}, 1, True, None,
])
def test_invalid_active_areas_fail_closed(tmp_path, monkeypatch, bad):
    with pytest.raises(ValueError, match="active_areas"):
        _effective(tmp_path, monkeypatch, active_areas=bad)


def test_companion_claim_stays_disabled_with_read_areas_active(tmp_path, monkeypatch):
    profile = _write(tmp_path / "p.json", active_areas=READ_AREAS)
    monkeypatch.setenv("TM_SESSION_PROFILE", str(profile))
    monkeypatch.setattr(session_boot, "_capacity_root", lambda: tmp_path)
    assert session_boot.companion_claim("session-one", config={})["status"] == "disabled"
    with pytest.raises(ValueError, match="disabled by profile"):
        session_boot.companion_ack("session-one", "receipt", config={})


def test_audit_and_umbruch_stay_off_with_read_areas_active(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch, active_areas=READ_AREAS)
    assert result["settings"]["audit"]["enabled"] is False
    assert result["settings"]["umbruch"]["enabled"] is False


def test_umbruch_can_be_cleared_per_area_and_only_it(tmp_path, monkeypatch):
    """A15 (#87) is merged and second-reviewed: the report-only umbruch area may lift the pending block alone."""
    result = _effective(tmp_path, monkeypatch, active_areas=READ_AREAS + ["umbruch"])
    assert _enabled(result) == set(READ_AREAS) | {"umbruch"}
    assert result["active_areas"] == READ_AREAS + ["umbruch"]
    assert result["settings"]["audit"]["enabled"] is False        # still blocked per area
    assert result["settings"]["companion"]["enabled"] is False    # still blocked per area


def test_umbruch_per_area_clearance_needs_the_profile_to_request_it(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch, active_areas=["umbruch"], enabled=("attention",))
    assert result["settings"]["umbruch"]["enabled"] is False


def test_companion_claim_stays_disabled_with_umbruch_active(tmp_path, monkeypatch):
    profile = _write(tmp_path / "p.json", active_areas=READ_AREAS + ["umbruch"])
    monkeypatch.setenv("TM_SESSION_PROFILE", str(profile))
    monkeypatch.setattr(session_boot, "_capacity_root", lambda: tmp_path)
    assert session_boot.companion_claim("session-one", config={})["status"] == "disabled"


def test_audit_umbruch_companion_still_work_through_global_active(tmp_path, monkeypatch):
    result = _effective(tmp_path, monkeypatch, compatibility="active")
    assert {"audit", "umbruch", "companion"} <= _enabled(result)


def test_attention_redacts_secret_like_values(tmp_path):
    now = datetime(2026, 10, 25, 2, 30, tzinfo=timezone.utc)
    log = tmp_path / "x.log"
    log.write_text("2026-10-25T02:29:00Z ERROR login blocked password=hunter2 token: abc123def "
                   "Authorization: Bearer eyJhbGciOi.payload api_key=\"k-1\"\n", encoding="utf-8")
    import os

    os.utime(log, (now.timestamp(), now.timestamp()))
    result = session_boot.attention_report(
        {"enabled": True, "lookback_hours": 24, "sources": [str(log)],
         "filters": ["error", "blocked", "decision", "deadline"]}, now=now)
    text = result["items"][0]["text"]
    for secret in ("hunter2", "abc123def", "eyJhbGciOi", "k-1"):
        assert secret not in text
    assert "ERROR login blocked" in text and "[REDACTED]" in text


def test_decision_sources_failure_is_unknown_and_missing_config_is_unconfigured(tmp_path):
    broken = tmp_path / "broken.py"
    broken.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    result = session_boot.decision_sources(
        {"enabled": True}, {"decision_index_module": str(broken), "decision_root": str(tmp_path)})
    assert result["status"] == "unknown" and result["candidates"] == []
    assert session_boot.decision_sources({"enabled": True}, {})["status"] == "unconfigured"
    assert session_boot.decision_sources({"enabled": False})["status"] == "disabled"

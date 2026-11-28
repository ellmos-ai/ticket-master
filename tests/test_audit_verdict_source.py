"""Boot step (c6) `auditor_bridge --check` and the report (c8) share one source for `audit` enabled."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import auditor_bridge  # noqa: E402
import session_boot  # noqa: E402


def _profile(path: Path, *, compatibility="active", audit=True) -> Path:
    settings = {"audit": {"enabled": True}} if audit else {"attention": {"enabled": True}}
    path.write_text(json.dumps({"schema": "ticket-master.session-profile.v1",
                                "runtime_compatibility": compatibility, "settings": settings}),
                    encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _present_auditor(monkeypatch, tmp_path):
    monkeypatch.delenv("TM_SESSION_PROFILE", raising=False)
    monkeypatch.setattr(auditor_bridge, "detect_auditor",
                        lambda **k: {"present": True, "path": "x", "version": "0"})
    monkeypatch.setattr(auditor_bridge, "spar_gate", lambda *a, **k: "off")
    monkeypatch.setattr(auditor_bridge, "due_check",
                        lambda *a, **k: {"due": True, "domain": "ai-bundles", "window": "20261123"})
    monkeypatch.setattr(auditor_bridge, "_resolve_system_auditor_config", lambda: None)


def _config(tmp_path, profile=None, *, bridge_enabled=False):
    config = {"reports_dir": str(tmp_path), "auditor_bridge": {"enabled": bridge_enabled},
              "session_profile_path": str(profile or tmp_path / "no-such-profile.json")}
    return config


def _verdicts(config):
    return (auditor_bridge.decide(auditor_bridge._build_decide_config(config))["action"],
            session_boot.report(config)["audit"]["action"])


def test_profile_enables_audit_regardless_of_the_bridge_flag(tmp_path):
    config = _config(tmp_path, _profile(tmp_path / "p.json"), bridge_enabled=False)
    bridge = auditor_bridge._build_decide_config(config)["auditor_bridge"]
    assert bridge["enabled"] is True and bridge["enabled_source"] == "session_profile"
    assert _verdicts(config) == ("spawn", "spawn")


@pytest.mark.parametrize("compatibility, audit", [
    ("pending", True),    # wish without runtime clearance
    ("active", False),    # cleared but not wished
    ("pending", False),
])
def test_profile_that_does_not_enable_audit_wins_over_the_bridge_flag(tmp_path, compatibility, audit):
    config = _config(tmp_path, _profile(tmp_path / "p.json", compatibility=compatibility, audit=audit),
                     bridge_enabled=True)
    assert auditor_bridge._build_decide_config(config)["auditor_bridge"]["enabled"] is False
    c6, c8 = _verdicts(config)
    assert c6 == c8 == "disabled"
    assert "session profile" in auditor_bridge.decide(auditor_bridge._build_decide_config(config))["reason"]


def test_without_profile_the_historical_bridge_flag_applies(tmp_path):
    for flag, expected in ((False, "disabled"), (True, "spawn")):
        config = _config(tmp_path, bridge_enabled=flag)
        bridge = auditor_bridge._build_decide_config(config)["auditor_bridge"]
        assert bridge["enabled_source"] == "config"
        assert auditor_bridge.decide(auditor_bridge._build_decide_config(config))["action"] == expected


def test_invalid_profile_is_fail_closed_disabled(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    config = _config(tmp_path, bad, bridge_enabled=True)
    bridge = auditor_bridge._build_decide_config(config)["auditor_bridge"]
    assert bridge["enabled"] is False and bridge["enabled_source"] == "session_profile"
    assert auditor_bridge.decide(auditor_bridge._build_decide_config(config))["action"] == "disabled"


def test_manual_codeword_still_bypasses_the_profile(tmp_path):
    config = _config(tmp_path, _profile(tmp_path / "p.json", compatibility="pending"))
    assert auditor_bridge.decide(auditor_bridge._build_decide_config(config), manual=True)["action"] == "spawn"

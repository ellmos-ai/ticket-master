"""A6 model class from the canonical role matrix, A7 quota floor from the audit thresholds (fake-only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import auditor_bridge  # noqa: E402
import companion_dispatch as dispatch  # noqa: E402
import session_boot  # noqa: E402
from test_companion_dispatch import _admission, _file, _fixture, _write_matrix  # noqa: E402

PROFILE = {"settings": {"companion": {}}}


def _run(tmp_path, claim, config, admission=None):
    return dispatch.dispatch_companion(claim["session_id"],
                                       _file(tmp_path, admission or _admission(claim)), config=config)


# ---- A6: model class ---------------------------------------------------------------------------

def test_class_is_derived_from_the_matrix_tiers(tmp_path, monkeypatch):
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(_write_matrix(tmp_path)))
    assert dispatch._model_class("codex", "gpt-6-luna", PROFILE) == "low-medium"
    assert dispatch._model_class("codex", "gpt-6.1-sol", PROFILE) == "high"


def test_a_model_in_a_high_and_a_low_tier_counts_as_high(tmp_path, monkeypatch):
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(_write_matrix(tmp_path, high="gpt-6-luna")))
    assert dispatch._model_class("codex", "gpt-6-luna", PROFILE) == "high"


@pytest.mark.parametrize("model, message", [
    ("gpt-made-up", "not in the canonical role matrix"),
    ("gpt-unlisted-in-tiers", "no tier"),
])
def test_unknown_or_unplaced_models_fail_closed(tmp_path, monkeypatch, model, message):
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(_write_matrix(tmp_path)))
    with pytest.raises(ValueError, match=message):
        dispatch._model_class("codex", model, PROFILE)


def test_deprecated_model_and_unknown_provider_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(_write_matrix(tmp_path, deprecated=("gpt-6-luna",))))
    with pytest.raises(ValueError, match="deprecated"):
        dispatch._model_class("codex", "gpt-6-luna", PROFILE)
    with pytest.raises(ValueError, match="provider"):
        dispatch._model_class("kimi", "gpt-6-luna", PROFILE)


@pytest.mark.parametrize("schema", ["2.0.0", "", None, 1])
def test_unsupported_schema_fails_closed(tmp_path, monkeypatch, schema):
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(_write_matrix(tmp_path, schema=schema)))
    with pytest.raises(ValueError, match="schema"):
        dispatch._model_class("codex", "gpt-6-luna", PROFILE)


def test_missing_or_unreadable_matrix_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(tmp_path / "nope.json"))
    with pytest.raises(ValueError, match="role matrix unavailable"):
        dispatch._model_class("codex", "gpt-6-luna", PROFILE)
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(broken))
    with pytest.raises(ValueError, match="role matrix unavailable"):
        dispatch._model_class("codex", "gpt-6-luna", PROFILE)


def test_path_precedence_env_then_profile_then_host_neutral_defaults(tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    env_file = _write_matrix(tmp_path)
    profile_file = _write_matrix(other)
    profile = {"settings": {"companion": {"model_matrix": str(profile_file)}}}
    monkeypatch.setenv(dispatch.MODEL_MATRIX_ENV, str(env_file))
    assert dispatch._matrix_path(profile) == env_file
    monkeypatch.delenv(dispatch.MODEL_MATRIX_ENV)
    assert dispatch._matrix_path(profile) == profile_file
    # defaults come from the home directory, never from a fixed account name
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    deployed = tmp_path / "home" / ".claude" / "skills" / "model-strategy"
    deployed.mkdir(parents=True)
    (deployed / "models.local.json").write_text("{}", encoding="utf-8")
    assert dispatch._matrix_path(PROFILE) == deployed / "models.local.json"
    (deployed / "models.local.json").unlink()
    with pytest.raises(ValueError, match="role matrix unavailable"):
        dispatch._matrix_path(PROFILE)


def test_profile_accepts_a_matrix_path_only_as_a_string(tmp_path, monkeypatch):
    from session_profile import load_profile

    path = tmp_path / "p.json"
    base = {"schema": "ticket-master.session-profile.v1", "runtime_compatibility": "active"}
    path.write_text(json.dumps({**base, "settings": {"companion": {"enabled": True, "model_matrix": "<HOME>/m.json"}}}),
                    encoding="utf-8")
    monkeypatch.setenv("TM_SESSION_PROFILE", str(path))
    assert load_profile()["settings"]["companion"]["model_matrix"] == "<HOME>/m.json"
    path.write_text(json.dumps({**base, "settings": {"companion": {"enabled": True, "model_matrix": 3}}}),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="model_matrix"):
        load_profile()


def test_dispatch_refuses_a_high_class_model_and_never_starts(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, model="gpt-6.1-sol")
    admission = _admission(claim)
    admission["model"] = "gpt-6.1-sol"
    with pytest.raises(ValueError, match="not low-medium"):
        _run(tmp_path, claim, config, admission)
    assert calls == []


def test_dispatch_without_attestation_uses_the_derived_class(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    admission = _admission(claim)
    del admission["model_class"]
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    assert _run(tmp_path, claim, config, admission)["status"] == "accepted"
    assert len(calls) == 1


def test_a_conflicting_attestation_is_refused(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    admission = _admission(claim)
    admission["model_class"] = "high"
    with pytest.raises(ValueError, match="differs from the canonical role matrix"):
        _run(tmp_path, claim, config, admission)
    assert calls == []


# ---- A7: quota floor ---------------------------------------------------------------------------

def _with_remaining(admission, *values):
    quota = admission["quota"]["readback"]
    quota["windows"] = {f"w{i}": {"remaining_percent": v} for i, v in enumerate(values)}
    admission["quota"]["sha256"] = dispatch._digest(quota)
    return admission


@pytest.mark.parametrize("values, ok", [
    ((21,), True), ((20,), False), ((19.9,), False), ((100, 21), True), ((100, 20), False), ((50, 5), False),
])
def test_start_needs_more_remaining_than_the_sparmodus_floor(tmp_path, monkeypatch, values, ok):
    monkeypatch.setattr(auditor_bridge, "DEFAULT_THRESHOLDS_CONFIG_PATH", tmp_path / "no-thresholds.json")
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    admission = _with_remaining(_admission(claim), *values)
    if ok:
        assert _run(tmp_path, claim, config, admission)["status"] == "accepted"
    else:
        with pytest.raises(ValueError, match="sparmodus floor"):
            _run(tmp_path, claim, config, admission)
        assert calls == []


def test_floor_follows_the_audit_thresholds_file(tmp_path, monkeypatch):
    thresholds = tmp_path / "token_budget_config.json"
    thresholds.write_text(json.dumps({"thresholds": {"sparmodus_used_pct": 50, "notaus_used_pct": 70}}),
                          encoding="utf-8")
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    config["thresholds_path"] = str(thresholds)
    with pytest.raises(ValueError, match="floor of 50"):
        _run(tmp_path, claim, config, _with_remaining(_admission(claim), 40))
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    assert _run(tmp_path, claim, config, _with_remaining(_admission(claim), 60))["status"] == "accepted"


def test_floor_uses_the_same_loader_and_defaults_as_the_audit_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(auditor_bridge, "DEFAULT_THRESHOLDS_CONFIG_PATH", tmp_path / "none.json")
    assert auditor_bridge.DEFAULT_THRESHOLDS["sparmodus_used_pct"] == 80
    seen = []
    real = auditor_bridge._load_thresholds
    monkeypatch.setattr(auditor_bridge, "_load_thresholds", lambda path: seen.append(path) or real(path))
    assert dispatch._quota_floor({}) == 100 - auditor_bridge.DEFAULT_THRESHOLDS["sparmodus_used_pct"]
    assert seen, "the audit loader was not used"

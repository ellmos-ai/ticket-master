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
    monkeypatch.setattr(auditor_bridge, "_load_thresholds", lambda path, window="five_hour": seen.append(path) or real(path, window))
    assert dispatch._quota_floor({}) == 100 - auditor_bridge.DEFAULT_THRESHOLDS["sparmodus_used_pct"]
    assert seen, "the audit loader was not used"


# ---- A7 follow-up: the threshold belongs to the window (5h vs seven-day) -------------------------

def _thresholds_file(tmp_path, five_hour=None, seven_day=None):
    data = {}
    if five_hour is not None:
        data["thresholds"] = five_hour
    if seven_day is not None:
        data["thresholds_seven_day"] = seven_day
    path = tmp_path / "token_budget_config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_loader_reads_the_seven_day_section_for_the_seven_day_window(tmp_path):
    path = _thresholds_file(tmp_path, {"sparmodus_used_pct": 80}, {"sparmodus_used_pct": 60})
    assert auditor_bridge._load_thresholds(path)["sparmodus_used_pct"] == 80
    assert auditor_bridge._load_thresholds(path, "five_hour")["sparmodus_used_pct"] == 80
    assert auditor_bridge._load_thresholds(path, "seven_day")["sparmodus_used_pct"] == 60


def test_seven_day_falls_back_to_the_hook_weekly_defaults_not_to_the_five_hour_value(tmp_path):
    # Same behaviour as token_budget_guard._load_weekly_thresholds: the weekly window never inherits `thresholds`.
    # section missing -> weekly defaults (80/97); key missing inside the section -> weekly default for that key.
    five = {"sparmodus_used_pct": 50, "notaus_used_pct": 70}
    path = _thresholds_file(tmp_path, five)
    assert auditor_bridge._load_thresholds(path, "seven_day") == {"sparmodus_used_pct": 80, "notaus_used_pct": 97}
    path = _thresholds_file(tmp_path, five, {"notaus_used_pct": 95})
    assert auditor_bridge._load_thresholds(path, "seven_day") == {"sparmodus_used_pct": 80, "notaus_used_pct": 95}
    assert auditor_bridge._load_thresholds(path) == five  # the five-hour call is unchanged


def test_seven_day_without_any_file_uses_the_weekly_defaults(tmp_path):
    assert auditor_bridge._load_thresholds(tmp_path / "none.json", "seven_day") == \
        auditor_bridge.DEFAULT_WEEKLY_THRESHOLDS == {"sparmodus_used_pct": 80, "notaus_used_pct": 97}
    assert auditor_bridge._load_thresholds(tmp_path / "none.json") == auditor_bridge.DEFAULT_THRESHOLDS


def _with_windows(admission, top=None, **windows):
    """windows: name -> remaining percent, or a dict with remaining_percent and e.g. window_minutes."""
    quota = admission["quota"]["readback"]
    quota["windows"] = {key: value if isinstance(value, dict) else {"remaining_percent": value}
                        for key, value in windows.items()}
    if top is not None:
        quota["remaining_percent"] = top
    admission["quota"]["sha256"] = dispatch._digest(quota)
    return admission


def _slot(percent, minutes):
    return {"remaining_percent": percent, "window_minutes": minutes}


def _weekly_config(tmp_path, monkeypatch, five_hour, seven_day):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    config["thresholds_path"] = str(_thresholds_file(tmp_path, {"sparmodus_used_pct": five_hour},
                                                     None if seven_day is None else {"sparmodus_used_pct": seven_day}))
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    return claim, calls, config


def _expect(tmp_path, claim, calls, config, admission, ok):
    if ok:
        assert _run(tmp_path, claim, config, admission)["status"] == "accepted"
    else:
        with pytest.raises(ValueError, match="sparmodus floor"):
            _run(tmp_path, claim, config, admission)
        assert calls == []


# 5h used limit 80 -> floor 20, seven-day used limit 60 -> floor 40
@pytest.mark.parametrize("five_hour_left, seven_day_left, ok", [
    (25, 45, True),    # both above their own floor
    (25, 35, False),   # 7d left 35 is not above its own floor 40 (it would pass the 5h floor of 20)
    (15, 90, False),   # 5h left 15 is not above its floor 20
])
def test_each_named_window_is_measured_against_its_own_floor(tmp_path, monkeypatch, five_hour_left, seven_day_left, ok):
    claim, calls, config = _weekly_config(tmp_path, monkeypatch, five_hour=80, seven_day=60)
    admission = _with_windows(_admission(claim), five_hour=five_hour_left, seven_day=seven_day_left)
    _expect(tmp_path, claim, calls, config, admission, ok)


@pytest.mark.parametrize("primary, ok", [(_slot(45, 10080), True), (_slot(35, 10080), False), (_slot(25, 10080), False)])
def test_codex_primary_slot_of_10080_minutes_is_the_weekly_window(tmp_path, monkeypatch, primary, ok):
    # Real Codex rollouts: primary=10080 minutes (7 days), secondary=null. The slot name says nothing.
    claim, calls, config = _weekly_config(tmp_path, monkeypatch, five_hour=80, seven_day=60)
    _expect(tmp_path, claim, calls, config, _with_windows(_admission(claim), primary=primary), ok)


def _case(windows, ok, top=None):
    return pytest.param(windows, top, ok, id=f"{'ok' if ok else 'refused'}-{windows}-top{top}")


def _first_slot_is(first, second, five_hour_left, seven_day_left):
    return {first: _slot(five_hour_left, 300), second: _slot(seven_day_left, 10080)}


# 5h floor 20, seven-day floor 40, unknown window -> max = 40
@pytest.mark.parametrize("windows, top, ok", [
    _case(_first_slot_is("primary", "secondary", 25, 45), True),    # slot order does not matter
    _case(_first_slot_is("secondary", "primary", 25, 45), True),
    _case(_first_slot_is("primary", "secondary", 25, 35), False),
    _case(_first_slot_is("secondary", "primary", 25, 35), False),
    _case(_first_slot_is("primary", "secondary", 15, 90), False),
    # minutes win over the name: a "seven_day" of 300 minutes is a 5h window, a "five_hour" of 10080 a weekly one
    _case({"seven_day": _slot(30, 300)}, True),
    _case({"five_hour": _slot(30, 10080)}, False),
    # unknown windows (no/odd minutes, other length, unknown name) and the top-level remainder: stricter floor
    _case({"mystery": 30}, False), _case({"mystery": 45}, True),
    _case({"mystery": _slot(30, 1440)}, False), _case({"mystery": _slot(45, 1440)}, True),
    _case({"mystery": _slot(30, 0)}, False), _case({"mystery": _slot(30, True)}, False),
    _case({"mystery": _slot(30, "10080")}, False), _case({"mystery": _slot(30, None)}, False),
    _case({"five_hour": 90}, False, top=30), _case({"five_hour": 90}, True, top=45),
    # a named window with a present but unusable window_minutes is unknown, not "named": stricter floor
    *[_case({name: _slot(30, bad)}, False)
      for name in ("five_hour", "5h", "seven_day") for bad in ("300", "10080", float("nan"), float("inf"), True)],
    # window_minutes None counts as absent: the name still decides (5h floor 20 -> 30 % is enough, 7d floor 40 is not)
    _case({"five_hour": _slot(30, None)}, True), _case({"seven_day": _slot(30, None)}, False),
])
def test_window_classification_is_by_minutes_and_unknown_windows_are_fail_closed(tmp_path, monkeypatch, windows,
                                                                                top, ok):
    claim, calls, config = _weekly_config(tmp_path, monkeypatch, five_hour=80, seven_day=60)
    _expect(tmp_path, claim, calls, config, _with_windows(_admission(claim), top=top, **windows), ok)


@pytest.mark.parametrize("five_hour_left, seven_day_left, ok", [(55, 25, True), (55, 15, False), (45, 90, False)])
def test_missing_seven_day_section_means_the_hook_weekly_default_for_the_weekly_window(tmp_path, monkeypatch,
                                                                                      five_hour_left, seven_day_left, ok):
    # 5h limit 50 -> floor 50; the weekly window does not inherit it but uses the hook default 80 -> floor 20
    claim, calls, config = _weekly_config(tmp_path, monkeypatch, five_hour=50, seven_day=None)
    _expect(tmp_path, claim, calls, config,
            _with_windows(_admission(claim), five_hour=five_hour_left, seven_day=seven_day_left), ok)

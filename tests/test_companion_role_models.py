"""A4 `settings.companion.role_models`: per-role model/effort for the companion dispatch (fake-only).

The override replaces model and effort that TASKPLAN's role profile would give; provider and role are still
checked against TASKPLAN. Everything is validated against the canonical role matrix before the attempt exists.
Also pins the #85 review follow-ups: a malformed matrix raises ValueError (F2).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import companion_dispatch as dispatch  # noqa: E402
import session_boot  # noqa: E402
from session_profile import load_profile  # noqa: E402
from test_companion_dispatch import _admission, _file, _fixture  # noqa: E402

ROLES = ("taskwriter", "tasksolver", "maintainer")


def _roles(model="gpt-6-luna", effort="high"):
    return {"role_models": {role: {"model": model, "effort": effort} for role in ROLES}}


def _run(tmp_path, claim, config, monkeypatch):
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    return dispatch.dispatch_companion(claim["session_id"], _file(tmp_path, _admission(claim)), config=config)


def _edit_matrix(tmp_path, change):
    path = tmp_path / "models.local.json"
    matrix = json.loads(path.read_text(encoding="utf-8"))
    change(matrix)
    path.write_text(json.dumps(matrix), encoding="utf-8")


# ---- profile validation ------------------------------------------------------------------------

def _profile(tmp_path, monkeypatch, companion):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"schema": "ticket-master.session-profile.v1", "runtime_compatibility": "active",
                                "settings": {"companion": {"enabled": True, **companion}}}), encoding="utf-8")
    monkeypatch.setenv("TM_SESSION_PROFILE", str(path))
    return load_profile()


def test_profile_accepts_role_models_for_known_roles(tmp_path, monkeypatch):
    rm = {"tasksolver": {"model": "gpt-6-luna", "effort": "high"}}
    assert _profile(tmp_path, monkeypatch, {"role_models": rm})["settings"]["companion"]["role_models"] == rm
    assert _profile(tmp_path, monkeypatch, {"role_models": {}})["configured"]


@pytest.mark.parametrize("role_models", [
    [], "x", {"nobody": {"model": "m", "effort": "high"}},
    {"tasksolver": "gpt-6-luna"}, {"tasksolver": {"model": "m"}}, {"tasksolver": {"effort": "high"}},
    {"tasksolver": {"model": "", "effort": "high"}}, {"tasksolver": {"model": "m", "effort": " "}},
    {"tasksolver": {"model": 3, "effort": "high"}}, {"tasksolver": {"model": "m", "effort": None}},
    {"tasksolver": {"model": "m", "effort": "high", "extra": "x"}},
])
def test_profile_rejects_malformed_role_models(tmp_path, monkeypatch, role_models):
    with pytest.raises(ValueError, match="role_models"):
        _profile(tmp_path, monkeypatch, {"role_models": role_models})


# ---- dispatch ----------------------------------------------------------------------------------

def test_override_replaces_the_taskplan_effort(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="high"))
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"
    assert calls[0][1]["effort"] == "high" and calls[0][1]["model"] == "gpt-6-luna"  # TASKPLAN said "medium"


def test_without_an_entry_the_taskplan_values_stay(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"
    assert calls[0][1]["effort"] == "medium"


@pytest.mark.parametrize("effort, message", [
    ("xhigh", "not a valid effort level"),   # gpt-6-luna has no xhigh: the TASKPLAN trap
    ("max", "above the ceiling"),            # valid for the model, above the tier ceiling "high"
    ("turbo", "not a valid effort level"),
])
def test_invalid_or_too_high_effort_is_refused_before_any_attempt(tmp_path, monkeypatch, effort, message):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort=effort))
    with pytest.raises(ValueError, match=message):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == [] and not list(tmp_path.rglob("*.dispatch-attempt"))


def test_ceiling_is_the_higher_one_when_the_model_sits_in_both_tiers(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="high"))  # worker high, light medium
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"


def test_a_model_only_in_the_light_tier_is_capped_at_medium(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="high"))
    _edit_matrix(tmp_path, lambda m: m["automation_role_routing"]["tiers"]["worker"]["providers"]["openai-codex"]
                 .update(model_id="gpt-6.1-sol"))
    with pytest.raises(ValueError, match="above the ceiling"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


def test_a_tier_without_a_ceiling_fails_closed(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="medium"))
    _edit_matrix(tmp_path, lambda m: m["automation_role_routing"]["tiers"]["light_worker"]["providers"]
                 ["openai-codex"].pop("reasoning_effort"))
    with pytest.raises(ValueError, match="no effort ceiling"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


def test_a_model_without_effort_levels_in_the_matrix_fails_closed(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="medium"))
    _edit_matrix(tmp_path, lambda m: next(r for r in m["models"] if r["id"] == "gpt-6-luna").pop("effort_levels"))
    with pytest.raises(ValueError, match="not a valid effort level"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


def test_only_model_id_of_a_tier_counts(tmp_path, monkeypatch):
    """F1: reviewer_model_id / alt_model_id never place a model in a tier."""
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="medium"))
    def change(m):
        tiers = m["automation_role_routing"]["tiers"]
        for tier in ("worker", "light_worker"):
            listed = tiers[tier]["providers"]["openai-codex"]
            listed["alt_model_id"] = listed.pop("model_id")
    _edit_matrix(tmp_path, change)
    with pytest.raises(ValueError, match="in no tier"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


def test_an_override_model_that_differs_from_the_admission_is_refused(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(model="gpt-6.1-sol", effort="high"))
    with pytest.raises(ValueError, match="differs from configured provider/model"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


def test_a_high_class_override_is_refused_even_with_a_matching_admission(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(model="gpt-6.1-sol", effort="high"))
    admission = _admission(claim)
    admission["model"] = "gpt-6.1-sol"
    admission.pop("model_class")
    with pytest.raises(ValueError, match="not low-medium"):
        dispatch.dispatch_companion(claim["session_id"], _file(tmp_path, admission), config=config)
    assert calls == []


def test_the_override_fills_an_unconfigured_taskplan_model(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="high"))
    plain = dispatch._runtime()
    monkeypatch.setattr(dispatch, "_runtime", lambda: (plain[0], type("R", (), {
        "runtime_profile": staticmethod(lambda role, provider: {
            "role": role, "provider": provider, "model": "", "reasoning_effort": ""})}), *plain[2:]))
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"
    assert calls[0][1]["effort"] == "high"


def test_without_an_entry_an_unconfigured_taskplan_model_still_aborts(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    plain = dispatch._runtime()
    monkeypatch.setattr(dispatch, "_runtime", lambda: (plain[0], type("R", (), {
        "runtime_profile": staticmethod(lambda role, provider: {
            "role": role, "provider": provider, "model": "", "reasoning_effort": ""})}), *plain[2:]))
    with pytest.raises(ValueError, match="not explicitly configured"):
        _run(tmp_path, claim, config, monkeypatch)


def test_the_override_cannot_change_provider_or_role(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch, companion=_roles(effort="high"))
    plain = dispatch._runtime()
    monkeypatch.setattr(dispatch, "_runtime", lambda: (plain[0], type("R", (), {
        "runtime_profile": staticmethod(lambda role, provider: {
            "role": "someone-else", "provider": provider, "model": "gpt-6-luna",
            "reasoning_effort": "high"})}), *plain[2:]))
    with pytest.raises(ValueError, match="not explicitly configured"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


# ---- F2: malformed matrix -> ValueError, never AttributeError/TypeError --------------------------

@pytest.mark.parametrize("change", [
    lambda m: m["automation_role_routing"].update(tiers=[]),
    lambda m: m["automation_role_routing"].update(tiers=["worker"]),
    lambda m: m["automation_role_routing"]["tiers"]["worker"].update(providers=[]),
    lambda m: m["automation_role_routing"]["tiers"].update(worker=[]),
    lambda m: m["automation_role_routing"]["tiers"]["worker"]["providers"].update({"openai-codex": ["x"]}),
    lambda m: m.update(automation_role_routing=[]),
    lambda m: m.update(models={"id": "gpt-6-luna"}),
    lambda m: m.update(models=3),
])
def test_a_malformed_matrix_is_a_clean_value_error(tmp_path, monkeypatch, change):
    _fixture(tmp_path, monkeypatch)
    _edit_matrix(tmp_path, change)
    with pytest.raises(ValueError, match="role matrix"):
        dispatch._model_class("codex", "gpt-6-luna", {"settings": {"companion": {}}})

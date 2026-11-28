"""A15: interactive vs automation for the umbruch publication rule (information only, no gate)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import session_boot  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _profile(tmp_path, monkeypatch, *, umbruch=True):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"schema": "ticket-master.session-profile.v1", "runtime_compatibility": "active",
                                "settings": {"umbruch": {"enabled": umbruch}}}), encoding="utf-8")
    monkeypatch.setenv("TM_SESSION_PROFILE", str(path))
    return {"session_profile_path": str(path)}


def test_default_is_interactive_with_the_immediate_publication_rule(tmp_path, monkeypatch):
    monkeypatch.delenv("TM_AUTOMATION", raising=False)
    umbruch = session_boot.report(_profile(tmp_path, monkeypatch))["umbruch"]
    assert umbruch["mode"] == "interactive" and umbruch["gate"] is False
    assert "same turn" in umbruch["rule"] and "readback" in umbruch["rule"]
    assert "blocks nothing" in umbruch["rule"]


@pytest.mark.parametrize("value", ["1", "true", "yes", "automation"])
def test_environment_switches_to_automation_and_unclear_values_fail_toward_the_slow_path(
        tmp_path, monkeypatch, value):
    monkeypatch.setenv("TM_AUTOMATION", value)
    umbruch = session_boot.report(_profile(tmp_path, monkeypatch))["umbruch"]
    assert umbruch["mode"] == "automation" and umbruch["gate"] is False
    assert "never publish immediately" in umbruch["rule"] and "next regular deploy" in umbruch["rule"]
    assert "blocks nothing" in umbruch["rule"]


@pytest.mark.parametrize("value", ["", "0"])
def test_empty_or_zero_environment_stays_interactive(tmp_path, monkeypatch, value):
    monkeypatch.setenv("TM_AUTOMATION", value)
    assert session_boot.report(_profile(tmp_path, monkeypatch))["umbruch"]["mode"] == "interactive"


def test_explicit_flag_wins_over_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("TM_AUTOMATION", "0")
    config = _profile(tmp_path, monkeypatch)
    assert session_boot.report(config, automation=True)["umbruch"]["mode"] == "automation"


def test_mode_is_reported_even_when_umbruch_is_not_enabled(tmp_path, monkeypatch):
    monkeypatch.delenv("TM_AUTOMATION", raising=False)
    umbruch = session_boot.report(_profile(tmp_path, monkeypatch, umbruch=False))["umbruch"]
    assert umbruch["enabled"] is False and umbruch["mode"] == "interactive"


def test_cli_flag_reaches_the_report(tmp_path, monkeypatch, capsys):
    config = _profile(tmp_path, monkeypatch)
    monkeypatch.delenv("TM_AUTOMATION", raising=False)
    monkeypatch.setattr(session_boot.config_paths, "tm_config", lambda path=None: config)
    monkeypatch.setattr(sys, "argv", ["session_boot.py", "--report", "--automation"])
    assert session_boot._cli() == 0
    assert json.loads(capsys.readouterr().out)["umbruch"]["mode"] == "automation"


def test_prompts_state_both_modes_and_that_the_report_is_only_information():
    de = re.sub(r"\s+", " ", (ROOT / "prompts/TICKET-MASTER.de.md").read_text(encoding="utf-8"))
    en = re.sub(r"\s+", " ", (ROOT / "prompts/TICKET-MASTER.en.md").read_text(encoding="utf-8"))
    for marker in ("Interaktiver Lauf", "Automationslauf", "umbruch.mode", "sperrt nichts"):
        assert marker in de, marker
    for marker in ("Interactive run", "Automation run", "umbruch.mode", "blocks nothing"):
        assert marker in en, marker


# ─── Regel "Veröffentlichen: interaktiv sofort, Automation langsam" (OneDrive-CLAUDE.md, U 2026-11-21) ───

def _norm(path):
    return re.sub(r"\s+", " ", (ROOT / path).read_text(encoding="utf-8"))


PROMPT_SENTENCES = {
    "prompts/TICKET-MASTER.de.md": (
        "eigenem Deploy-Schritt aus `main`", "umbruch-website",
        "Ein Merge nach `main` gilt dort als verzögerte Veröffentlichung",
        "vor dem Ja nicht als mergebarer PR offen liegen",
        "Branch ohne PR oder geschlossenen PR",
    ),
    "prompts/TICKET-MASTER.en.md": (
        "own deploy step from `main`", "umbruch-website",
        "A merge into `main` counts there as a delayed publication",
        "must not sit open as a mergeable PR before the approval",
        "branch without a PR or a closed PR",
    ),
}


@pytest.mark.parametrize("path", PROMPT_SENTENCES)
def test_prompts_carry_scope_delayed_publication_and_no_mergeable_pr_before_approval(path):
    text = _norm(path)
    for sentence in PROMPT_SENTENCES[path]:
        assert sentence in text, sentence


def test_automation_report_text_names_the_same_three_points_and_suggests_no_mergeable_pr(tmp_path, monkeypatch):
    monkeypatch.setenv("TM_AUTOMATION", "1")
    rule = session_boot.report(_profile(tmp_path, monkeypatch))["umbruch"]["rule"]
    for phrase in ("own deploy step from main", "delayed publication", "not as a mergeable PR",
                   "branch without a PR or a closed PR", "already approved"):
        assert phrase in rule, phrase
    assert "never publish immediately" in rule and "blocks nothing" in rule


def test_interactive_report_text_names_the_scope(tmp_path, monkeypatch):
    monkeypatch.delenv("TM_AUTOMATION", raising=False)
    rule = session_boot.report(_profile(tmp_path, monkeypatch))["umbruch"]["rule"]
    assert "own deploy step from main" in rule


@pytest.mark.parametrize("path", ["docs/SESSION_PROFILE.de.md", "docs/SESSION_PROFILE.en.md"])
def test_profile_docs_mention_the_delayed_publication_rule(path):
    text = _norm(path)
    assert ("mergebarer PR" in text) or ("mergeable PR" in text)

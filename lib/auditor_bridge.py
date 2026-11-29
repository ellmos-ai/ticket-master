r"""
auditor_bridge.py — Thin bridge between ticket-master and the system-auditor CLI.

Ticket T-20260830-948243522 (section "ZENTRALER BEFUND"): system-auditor already
owns the window/rotation/staleness math (`time-token`, `next-domain`, `stale`,
`reports`). This module never recomputes that -- it only ASKS the installed
auditor and combines its answers. Building a second timestamp store or rotation
calculator here would be exactly the parallel standard P-009 forbids.

Four pure-ish functions plus a CLI:

* detect_auditor()      -- is system-auditor installed at all (CLI or package)?
* due_check(reports_dir)-- ask system-auditor whether something is due right now.
* spar_gate(...)        -- three-valued sparmodus read: "off" | "on" | "unknown".
  "unknown" must NEVER be treated as "off" -- an audit is an expensive
  multi-agent run, and a silent read failure looks exactly like a quiet normal
  state (the same failure mode this ticket's night was named after).
* decide(config)        -- combines the above into one spawn/skip verdict.
* findings_to_tickets() -- keeps finding-ID duplicate protection while
  exposing linked tickets that lack a current readback as needs_readback.

CLI:
    python lib/auditor_bridge.py --check [--manual] [--config <ticket-master.config.json>]
    python lib/auditor_bridge.py --findings-to-tickets [--apply] [--findings-dir DIR] [--tickets-dir DIR]
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

try:  # package import (``from lib import auditor_bridge``)
    from . import config_paths, session_profile, ticket_writer
except ImportError:  # direct script/module import from ``lib`` on sys.path
    import config_paths
    import session_profile
    import ticket_writer


# --------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------

# Config schema added to config/ticket-master.config(.example).json by this
# ticket. "min_interval" is intentionally NOT consulted by decide() below:
# system-auditor's own time-grid/period already governs when a domain becomes
# due (see due_check()), and a second cadence store here would be exactly the
# parallel standard the ticket's "ZENTRALER BEFUND" forbids. The field stays
# in the schema as documentation of intended cadence / for a future, explicit
# consumer -- it is not silently ignored, it is deliberately unused.
DEFAULT_AUDITOR_BRIDGE_CONFIG: dict[str, Any] = {
    "enabled": False,
    "min_interval": "7d",
    "spar_gate": True,
    "codeword": "audit!",
}

# Sparmodus/notaus state written by the token-budget hooks (~/CLAUDE.md,
# skills `sparmodus`/`notaus`). Defaults match the live paths measured on
# ASUS-GEI (T-20260830-948243522); callers may override every path.
DEFAULT_SPARMODUS_STATE_PATH = Path.home() / ".claude" / "state" / "sparmodus_state.json"
DEFAULT_TOKEN_BUDGET_PATH = Path.home() / ".claude" / "state" / "token_budget.json"
DEFAULT_THRESHOLDS_CONFIG_PATH = Path.home() / ".claude" / "hooks" / "token_budget_config.json"

# Fallback thresholds (ticket wording: "Default spar 80 / notaus 90"), used
# when the thresholds config file is missing/unreadable -- fail-open on the
# NUMBER, never on the three-valued verdict (see spar_gate()).
DEFAULT_THRESHOLDS = {"sparmodus_used_pct": 80, "notaus_used_pct": 90}
# Seven-day window defaults of the budget guard hook (token_budget_guard.DEFAULT_WEEKLY_THRESHOLDS, same keys).
DEFAULT_WEEKLY_THRESHOLDS = {"sparmodus_used_pct": 80, "notaus_used_pct": 97}

_KNOWN_SPARMODUS_MODES = {"off", "manual-spar", "auto-spar", "notaus"}


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _subprocess_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _read_json(path: str | Path | None) -> Any | None:
    """Read+parse JSON, or None on any missing/unreadable/invalid file.

    "Absent beats wrong" (mirrors system_auditor.config's own doctrine):
    callers decide what "None" means for them (usually "unknown").
    """
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def _load_thresholds(path: str | Path | None, window: str = "five_hour") -> dict[str, float]:
    """Thresholds of the budget guard for one window, resolved like the hook does: `five_hour` (default)
    reads `thresholds` over DEFAULT_THRESHOLDS; `seven_day` reads `thresholds_seven_day` over
    DEFAULT_WEEKLY_THRESHOLDS (the weekly window never inherits the five-hour section)."""
    weekly = window == "seven_day"
    merged = dict(DEFAULT_WEEKLY_THRESHOLDS if weekly else DEFAULT_THRESHOLDS)
    data = _read_json(path)
    thresholds = data.get("thresholds_seven_day" if weekly else "thresholds") if isinstance(data, dict) else None
    if isinstance(thresholds, dict):
        for key in merged:
            value = thresholds.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                merged[key] = value
    return merged


def _run_json(cli_path: str, args: list[str], *, timeout: float = 30.0) -> dict | None:
    """Run ``system-auditor --json <args>`` and return the parsed object, or
    None on any process/parse failure. Warnings (e.g. the unset-auditor
    notice) go to stderr in system-auditor and are discarded here -- only the
    machine-readable stdout payload is consulted, never a printed message."""
    try:
        result = subprocess.run(
            [cli_path, "--json", *args],
            capture_output=True, text=True, timeout=timeout, env=_subprocess_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        parsed = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


# --------------------------------------------------------------------------
# detect_auditor
# --------------------------------------------------------------------------

def detect_auditor() -> dict[str, Any]:
    """Presence check via the regular install surfaces only -- never a guessed
    path. Prefers the CLI (what due_check() actually calls); falls back to the
    importable package so a venv without the console-script entry point is
    still reported as present."""
    path = shutil.which("system-auditor")
    if path:
        version = None
        try:
            result = subprocess.run(
                [path, "--version"], capture_output=True, text=True,
                timeout=10, env=_subprocess_env(),
            )
            if result.returncode == 0:
                version = result.stdout.strip().rsplit(" ", 1)[-1] or None
        except (OSError, subprocess.SubprocessError):
            pass
        return {"present": True, "path": path, "version": version}

    import importlib.util

    spec = importlib.util.find_spec("system_auditor")
    if spec is not None:
        version = None
        try:
            import importlib

            version = getattr(importlib.import_module("system_auditor"), "__version__", None)
        except ImportError:
            pass
        return {"present": True, "path": None, "version": version}

    return {"present": False, "path": None, "version": None}


# --------------------------------------------------------------------------
# due_check
# --------------------------------------------------------------------------

def due_check(reports_dir: str | Path) -> dict[str, Any]:
    """Ask system-auditor whether the domain it is currently rotating to is
    already covered for the current window. Never computes the window,
    rotation or staleness itself -- only checks whether the CLI's own
    ``reports`` listing already contains an entry for (window, domain).

    Returns {"due": bool | None, "domain": str | None, "window": str | None,
    "raw": {...}}. ``due`` is None ("not determinable") whenever the CLI is
    missing or any of the queried subcommands fails/returns unparsable JSON --
    the caller must not treat that like False.
    """
    cli_path = shutil.which("system-auditor")
    if cli_path is None:
        return {"due": None, "domain": None, "window": None, "raw": None}

    reports_dir = str(reports_dir)
    time_token = _run_json(cli_path, ["time-token"])
    next_domain = _run_json(cli_path, ["next-domain", "--reports", reports_dir])
    stale = _run_json(cli_path, ["stale", "--reports", reports_dir])
    reports = _run_json(cli_path, ["reports", "--reports", reports_dir])
    raw = {"time_token": time_token, "next_domain": next_domain, "stale": stale, "reports": reports}

    window = time_token.get("time_token") if time_token else None
    domain = next_domain.get("domain") if next_domain else None
    if window is None or domain is None or reports is None:
        return {"due": None, "domain": domain, "window": window, "raw": raw}

    entries = reports.get("reports")
    if not isinstance(entries, list):
        return {"due": None, "domain": domain, "window": window, "raw": raw}

    already_done = any(
        isinstance(entry, str) and entry.split(" · ")[:2] == [window, domain]
        for entry in entries
    )
    return {"due": not already_done, "domain": domain, "window": window, "raw": raw}


# --------------------------------------------------------------------------
# spar_gate
# --------------------------------------------------------------------------

def spar_gate(
    state_path: str | Path | None,
    budget_path: str | Path | None,
    thresholds: dict[str, float] | None = None,
) -> str:
    """Three-valued sparmodus read: "off" | "on" | "unknown".

    "unknown" is returned whenever the sparmodus_state.json mode cannot be
    established AND the token budget does not independently show an
    over-threshold usage -- it must never collapse to "off" (that was the
    fault line this ticket is named after: a silent read failure looking like
    a quiet normal state).

    ``mode`` from state_path is authoritative for "off" (an explicitly valid
    "off" is trusted even if budget_path is missing/unreadable). Any
    non-"off" known mode ("manual-spar"/"auto-spar"/"notaus") is "on"
    regardless of the budget file. Independently, if the live 5h usage from
    budget_path is already at/over the configured sparmodus threshold, that
    always wins as "on" too -- a defensive catch for a stale "off" written
    before the hook re-ran this prompt.
    """
    merged_thresholds = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        merged_thresholds.update(thresholds)

    state = _read_json(state_path)
    mode = state.get("mode") if isinstance(state, dict) else None
    mode_known = mode in _KNOWN_SPARMODUS_MODES

    budget = _read_json(budget_path)
    used_pct = None
    if isinstance(budget, dict):
        five_hour = budget.get("five_hour")
        if isinstance(five_hour, dict):
            value = five_hour.get("used_percentage")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                used_pct = value

    if mode_known and mode != "off":
        return "on"
    if used_pct is not None and used_pct >= merged_thresholds["sparmodus_used_pct"]:
        return "on"
    if mode_known:  # mode == "off", not overridden by the budget cross-check above
        return "off"
    return "unknown"


# --------------------------------------------------------------------------
# decide
# --------------------------------------------------------------------------

def decide(config: dict[str, Any], *, manual: bool = False) -> dict[str, Any]:
    """Combine detect_auditor()/spar_gate()/due_check() into one verdict.

    ``config`` keys (all optional except where a default would be unsafe):
      auditor_bridge:        {"enabled", "min_interval", "spar_gate", "codeword"}
      reports_dir:           passed straight to due_check()
      sparmodus_state_path, token_budget_path, thresholds: passed to spar_gate()

    ``manual=True`` is the POSITION-0 codeword path: it bypasses the
    ``enabled`` switch and the due-check (the user asked for it right now,
    regardless of rotation), but still respects presence and the sparmodus
    gate -- an audit stays a multi-agent run that must not fire during
    sparmodus/notaus just because it was requested by hand.

    Returns {"action": "spawn"|"skip"|"disabled"|"absent"|"unknown",
    "reason": str, "detection": {...}, ...}. "unknown" is used whenever a
    needed signal (sparmodus state, reports_dir) could not be read/resolved --
    never silently defaulted to "spawn" or "skip".
    """
    bridge_cfg = dict(DEFAULT_AUDITOR_BRIDGE_CONFIG)
    bridge_cfg.update(config.get("auditor_bridge") or {})

    detection = detect_auditor()
    if not detection["present"]:
        return {
            "action": "absent",
            "reason": "system-auditor not found (no CLI on PATH, package not importable)",
            "detection": detection,
        }

    # Computed unconditionally (before the enabled/manual branch) so the
    # verdict is always transparent about the current sparmodus read, even
    # when the actual action is "disabled" for an unrelated reason (config
    # off). Only USED as a gate below when bridge_cfg["spar_gate"] is true.
    gate = spar_gate(
        config.get("sparmodus_state_path"),
        config.get("token_budget_path"),
        config.get("thresholds"),
    )
    gate_enabled = bridge_cfg.get("spar_gate", True)

    if not manual and not bridge_cfg.get("enabled", False):
        origin = ("the session profile does not enable audit (audit.enabled with a runtime clearance)"
                  if bridge_cfg.get("enabled_source") == "session_profile"
                  else "auditor_bridge.enabled is false (conservative default)")
        return {
            "action": "disabled",
            "reason": f"{origin}; the codeword {bridge_cfg.get('codeword')!r} spawns manually",
            "detection": detection,
            "spar_gate": gate,
        }

    if gate_enabled:
        if gate == "unknown":
            return {
                "action": "unknown",
                "reason": "sparmodus state not determinable; refusing to spawn a "
                          "multi-agent audit on an unknown budget state",
                "detection": detection,
                "spar_gate": gate,
            }
        if gate == "on":
            return {
                "action": "skip",
                "reason": "sparmodus/notaus is active; an audit is a multi-agent "
                          "run and is exactly what the spar gate must stop",
                "detection": detection,
                "spar_gate": gate,
            }

    if manual:
        return {
            "action": "spawn",
            "reason": "manual codeword trigger",
            "detection": detection,
            "spar_gate": gate,
        }

    reports_dir = config.get("reports_dir")
    if not reports_dir:
        return {
            "action": "unknown",
            "reason": "no reports_dir resolved; cannot ask system-auditor whether "
                      "anything is due",
            "detection": detection,
            "spar_gate": gate,
        }

    due = due_check(reports_dir)
    if due["due"] is None:
        return {
            "action": "unknown",
            "reason": "system-auditor query failed; due-ness not determinable",
            "detection": detection,
            "spar_gate": gate,
            "due_check": due,
        }
    if not due["due"]:
        return {
            "action": "skip",
            "reason": f"domain {due['domain']!r} already has a report for window {due['window']}",
            "detection": detection,
            "spar_gate": gate,
            "due_check": due,
        }
    return {
        "action": "spawn",
        "reason": f"domain {due['domain']!r} is due for window {due['window']}",
        "detection": detection,
        "spar_gate": gate,
        "due_check": due,
    }


# --------------------------------------------------------------------------
# findings_to_tickets
# --------------------------------------------------------------------------

_FINDING_OBSERVATION_DATE_RE = re.compile(r"^M-(\d{8})-")
_READBACK_LOG_LINE_RE = re.compile(
    r"^\s*(?P<date>\d{4}-\d{2}-\d{2})\s*\|\s*"
    r"(?P<actor>[^|\s@]+@[^|\s@]+)\s*\|\s*"
    r"(?P<statement>.+?)\s+—\s+(?P<evidence>\S.*)\s*$",
    re.IGNORECASE,
)
# This is a bounded recognizer, not a bag of positive/negative keywords.
# Every clause must be consumed by an assertion or evidence production. Thus
# an unrecognized qualification cannot borrow a neighbouring hash/path to
# turn a non-measurement into a receipt. See docs/AUDITOR_READBACK.md.
_READBACK_PLACEHOLDER = r"<[A-Za-z][A-Za-z0-9_-]*>"
_READBACK_PATH = rf"(?:{_READBACK_PLACEHOLDER}[\\/]|[A-Za-z]:[\\/]|[./\\]|[\w.-]+[/\\])[\w./\\:-]+|[\w.-]+\.(?:py|md|json|toml|ya?ml|ini|cfg|log|txt|pdf)"
_READBACK_SCALAR = (
    r"(?:-?\d+(?:\.\d+)?|true|false|none|unknown|clear|locked|open|closed|"
    r"present|missing|available|unavailable|error|failed|pass|passed|fail|"
    r"frei|gesperrt|offen|geschlossen|vorhanden|fehlt|unbekannt|"
    r"aktiv|inaktiv|dedup-aware)"
)
_READBACK_FIELDS_RE = re.compile(
    rf"(?P<key>location|ort|path|pfad|value|wert|observed|beobachtet|state|status|lock)"
    rf"\s*[:=]\s*(?P<value>{_READBACK_PATH}|{_READBACK_SCALAR})(?=\s|$)",
    re.IGNORECASE,
)
_READBACK_PROSE_RE = re.compile(
    rf"(?:at|in|bei|an|Ort:|Pfad:)?\s*(?P<location>{_READBACK_PATH})\s+"
    rf"(?:(?:currently|derzeit|aktuell)\s+)?"
    rf"(?:is|was|ist|sind|shows?|showed|reports?|reported|returns?|returned|"
    rf"contains?|contained|lists?|listed|zeigt|zeigte|meldet|meldete|liefert|"
    rf"lieferte|enthält|ergibt|ergab|beträgt)\s+(?P<value>{_READBACK_SCALAR})"
    rf"(?:\s+(?:linked\s+|verknüpfte\s+)?(?:tickets?|files?|Dateien|locks?|entries|Einträge|tests?))?",
    re.IGNORECASE,
)
_READBACK_ARTIFACT_RE = re.compile(
    rf"(?:(?:sha-?256|hash)\s*[:=]?\s*[0-9a-f]{{8,64}}|"
    rf"commit\s+[0-9a-f]{{7,40}}|https?://[^\s;]+|"
    rf"(?:(?:log|receipt|report|Beleg|Protokoll)\s*[:=]\s*)?(?:{_READBACK_PATH}))",
    re.IGNORECASE,
)
_READBACK_FULL_SHA256_RE = re.compile(
    r"(?:(?:Beleg|receipt)\s*[:=]?\s*)?sha-?256\s*[:=]\s*[0-9a-f]{64}",
    re.IGNORECASE,
)
_READBACK_COMMIT_RE = re.compile(r"commit\s+[0-9a-f]{7,40}", re.IGNORECASE)
_READBACK_COUNT_RE = re.compile(
    r"(?:value|wert|count|anzahl|files?|dateien|entries|einträge|tickets?|locks?|tests?)"
    r"\s*[:=]\s*(?P<count>-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_READBACK_PATH_ARTIFACT_RE = re.compile(
    rf"(?:(?:log|receipt|report|Beleg|Protokoll)\s*[:=]\s*)?"
    rf"(?P<path>{_READBACK_PATH})",
    re.IGNORECASE,
)
_READBACK_TEST_RE = re.compile(
    # Arguments are flags/paths, not arbitrary prose that could hide a denial.
    rf"(?:python\s+-m\s+)?pytest(?:\s+(?:-[\w=-]+|(?:{_READBACK_PATH})))*\s*:\s*"
    rf"\d+\s+(?:passed|failed|skipped|errors?)(?:,\s*\d+\s+(?:passed|failed|skipped|errors?))*",
    re.IGNORECASE,
)
_READBACK_COMMAND_RE = re.compile(
    rf"(?:lock_scan|(?:API|CLI|query|command|Messung)\s+(?:readback\s+)?"
    rf"(?:returned|reports?|shows?|liefert|meldet|ergibt|zeigt)|"
    rf"command\s*[:=]\s*[\w./\\-]+)"
    rf"(?:\s+(?:--[\w-]+|(?:{_READBACK_PATH})))*\s+"
    rf"(?P<outputs>(?:(?:exit(?:[_ -]?code)?|http|status|value|result|output)"
    rf"\s*[:=]\s*{_READBACK_SCALAR}(?=\s|$)\s*)+)",
    re.IGNORECASE,
)
_READBACK_OUTPUT_RE = re.compile(
    rf"(?P<key>exit(?:[_ -]?code)?|http|status|value|result|output)\s*[:=]\s*"
    rf"(?P<value>{_READBACK_SCALAR})(?=\s|$)", re.IGNORECASE,
)


def _readback_assertion(finding_id: str, statement: str) -> tuple[str, str] | None:
    """Bind one ID, an actual location and a value in one complete assertion."""
    prefix = re.match(
        rf"(?i:Finding|Readback|Messung)?\s*{re.escape(finding_id)}\s+", statement,
    )
    if prefix is None:
        return None
    body = statement[prefix.end():].strip()
    prose = _READBACK_PROSE_RE.fullmatch(body)
    if prose:
        return prose.group("value").lower(), prose.group("location")
    fields: dict[str, str] = {}
    while body:
        field = _READBACK_FIELDS_RE.match(body)
        if field is None:
            return None
        key, value = field.group("key").lower(), field.group("value")
        if key in {"location", "ort", "path", "pfad"}:
            key = "location"
            if re.fullmatch(_READBACK_PATH, value, re.IGNORECASE) is None:
                return None
        elif key in {"value", "wert", "observed", "beobachtet"}:
            key = "value"
        if key != "location" and re.fullmatch(_READBACK_SCALAR, value, re.IGNORECASE) is None:
            return None
        if key in fields:
            return None  # ambiguous, even if two spellings happen to agree
        fields[key] = value if key == "location" else value.lower()
        body = body[field.end():].strip()
    if "location" not in fields:
        return None
    results = {fields[key] for key in ("value", "state", "status") if key in fields}
    if len(results) != 1:
        return None
    observed = fields.get("value", fields.get("state", fields.get("status")))
    return observed, fields["location"]


def _local_host_names() -> set[str]:
    """Return only host names that can identify this filesystem view."""
    names = {"localhost", "127.0.0.1", "::1"}
    for candidate in (
        socket.gethostname(), os.environ.get("COMPUTERNAME"), os.environ.get("HOSTNAME"),
    ):
        if candidate and candidate.strip():
            names.add(candidate.strip().casefold())
    return names


def _is_foreign_absolute_path(value: str) -> bool:
    """Return whether *value* is absolute only in another OS path flavor."""
    windows_absolute = PureWindowsPath(value).is_absolute()
    posix_absolute = PurePosixPath(value).is_absolute()
    if os.name == "nt":
        return posix_absolute and not windows_absolute
    return windows_absolute and not posix_absolute


def _local_path_state(
    location: str, actor: str, location_base: str | Path | None,
) -> bool | None:
    """Return True/False only when this host can prove path presence/absence.

    ``None`` means unresolved: the receipt came from another host, contains a
    portable placeholder, or the local filesystem refused a conclusive stat.
    """
    actor_host = actor.rsplit("@", 1)[-1].strip().casefold()
    if (
        actor_host not in _local_host_names()
        or re.search(r"<[^<>]+>", location)
        or location.startswith(("\\\\", "//"))
        or _is_foreign_absolute_path(location)
    ):
        return None

    try:
        path = Path(location).expanduser()
        if not path.is_absolute():
            base = Path(location_base).expanduser() if location_base is not None else Path.cwd()
            if (
                re.search(r"<[^<>]+>", str(base))
                or str(base).startswith(("\\\\", "//"))
                or _is_foreign_absolute_path(str(base))
            ):
                return None
            path = base / path
        path.stat()
    except FileNotFoundError:
        return False
    except (OSError, RuntimeError, ValueError):
        return None
    return True


def _readback_evidence(
    value: str,
    evidence: str,
    *,
    actor: str,
    location_base: str | Path | None,
) -> bool:
    """Recognize entire evidence clauses; unknown context stays observable.

    A failed command is an observation too. Its exit code need not be zero;
    reported state/value outputs, however, must agree with the assertion.
    """
    measured = False
    concrete = False
    commit = False
    independent = re.fullmatch(r"-?\d+(?:\.\d+)?", value) is not None
    for clause in evidence.split(";"):
        clause = clause.strip()
        if not clause:
            return False
        command = _READBACK_COMMAND_RE.fullmatch(clause)
        if command:
            outputs = list(_READBACK_OUTPUT_RE.finditer(command.group("outputs")))
            # Every spelling names the same exit-code measurement.
            keys = [
                "exit" if item.group("key").lower().startswith("exit")
                else item.group("key").lower()
                for item in outputs
            ]
            if len(keys) != len(set(keys)):
                return False
            states = [item.group("value").lower() for item in outputs
                      if item.group("key").lower() in {"status", "value", "result", "output"}]
            if states and any(state != value for state in states):
                return False
            measured = True
            concrete = True
            independent = True
        elif _READBACK_TEST_RE.fullmatch(clause):
            failures = sum(int(count) for count in re.findall(r"(\d+)\s+(?:failed|errors?)", clause, re.I))
            if value in {"failed", "fail", "error"} and not failures:
                return False
            if value in {"clear", "frei", "pass", "passed"} and failures:
                return False
            measured = True
            concrete = True
            independent = True
        elif _READBACK_COMMIT_RE.fullmatch(clause):
            commit = True
            concrete = True
        elif count := _READBACK_COUNT_RE.fullmatch(clause):
            if re.fullmatch(r"-?\d+(?:\.\d+)?", value) and count.group("count") != value:
                return False
            measured = True
            concrete = True
            independent = True
        elif _READBACK_FULL_SHA256_RE.fullmatch(clause):
            concrete = True
            independent = True
        elif _READBACK_ARTIFACT_RE.fullmatch(clause):
            concrete = True
            path_artifact = _READBACK_PATH_ARTIFACT_RE.fullmatch(clause)
            if path_artifact and _local_path_state(
                path_artifact.group("path"), actor, location_base,
            ) is True:
                independent = True
        elif clause.lower() in {"no lock found", "kein lock gefunden"} and value in {"clear", "frei"}:
            pass  # observed absence of a lock, not absence of a measurement
        else:
            return False
    # Ambiguous failure/absence words require an execution result. A standalone
    # hash plus "unavailable" cannot establish whether anything was measured.
    return concrete and (not commit or independent) and (
        measured or value not in {"missing", "unavailable", "error", "failed", "fehlt", "fail"}
    )


def _finding_observation_date(finding_id: str) -> date | None:
    """Date encoded by system-auditor's M-YYYYMMDD finding ID, if valid."""
    match = _FINDING_OBSERVATION_DATE_RE.match(finding_id)
    if match is None:
        return None
    value = match.group(1)
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    except ValueError:
        return None


def _contains_finding_id(text: str, finding_id: str) -> bool:
    """Match a full ID token so a longer, different finding cannot validate it."""
    return re.search(
        rf"(?<![A-Za-z0-9_-]){re.escape(finding_id)}(?![A-Za-z0-9_-])",
        text,
    ) is not None


def _current_readback_status(
    finding_id: str,
    ticket_text: str,
    *,
    location_base: str | Path | None = None,
) -> tuple[bool, str | None]:
    """Recognize bounded dated assertions, never infer truth from ID linkage.

    A receipt predating the finding is stale; future dates are not current.
    There is no additional TTL or claim of general natural-language validation.
    Unrecognized/ambiguous assertions remain needs_readback, without a duplicate.
    """
    observation_date = _finding_observation_date(finding_id)
    if observation_date is None:
        return False, None

    missing_location = False
    for line in ticket_text.splitlines():
        match = _READBACK_LOG_LINE_RE.match(line)
        if match is None:
            continue
        try:
            readback_date = date.fromisoformat(match.group("date"))
        except ValueError:
            continue
        if readback_date < observation_date or readback_date > date.today():
            continue

        assertion = _readback_assertion(finding_id, match.group("statement"))
        if assertion is None:
            continue
        value, location = assertion
        location_state = _local_path_state(
            location, match.group("actor"), location_base,
        )
        if location_state is False:
            missing_location = True
            continue
        evidence = match.group("evidence")
        if not _readback_evidence(
            value, evidence, actor=match.group("actor"), location_base=location_base,
        ):
            continue
        return True, None
    return False, "location not found" if missing_location else None


def _has_current_readback(
    finding_id: str,
    ticket_text: str,
    *,
    location_base: str | Path | None = None,
) -> bool:
    """Compatibility wrapper returning only the current/not-current verdict."""
    return _current_readback_status(
        finding_id, ticket_text, location_base=location_base,
    )[0]


TicketLink = tuple[Path, str]

_FINDING_LINE_RE = re.compile(
    r"^Finding:[ \t]*(?P<id>[^ \t\r\n](?:[^\r\n]*?[^ \t\r\n])?)[ \t]*\r?$",
    re.MULTILINE,
)


def _has_finding_line(text: str, finding_id: str) -> bool:
    """True only for the ``Finding: <id>`` line that ``_finding_to_ticket_text`` writes.

    A cross-reference elsewhere in a ticket must not count as the finding's ticket,
    otherwise a measure that was never delivered is never created.
    """
    return re.search(
        rf"^Finding:[ \t]*{re.escape(finding_id)}[ \t]*\r?$", text, re.MULTILINE,
    ) is not None


def _index_ticket_entry(
    ticket_index: dict[str, list[TicketLink]], entry: Path, text: str,
) -> None:
    """Record ``(entry, text)`` once per distinct ``Finding: <id>`` line in *text*."""
    seen: set[str] = set()
    for match in _FINDING_LINE_RE.finditer(text):
        finding_id = match.group("id")
        if finding_id not in seen:
            seen.add(finding_id)
            ticket_index.setdefault(finding_id, []).append((entry, text))


_INDEX_READ_WORKERS = 64


def _read_ticket_entry(entry: Path) -> str | None:
    try:
        return entry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _build_finding_ticket_index(tickets_dir: Path) -> dict[str, list[TicketLink]]:
    """Scan ``iter_lifecycle_files(tickets_dir)`` once into ``finding_id -> list[TicketLink]``.

    Overlaps per-file reads across a bounded thread pool when multiple tickets
    exist (cloud-synced Windows/OneDrive filter opens otherwise pay ~25 ms per
    sequential file), while preserving exact ``iter_lifecycle_files`` order.
    """
    ticket_index: dict[str, list[TicketLink]] = {}
    entries = [
        entry
        for entry, _date, _number, _suffix in ticket_writer.iter_lifecycle_files(tickets_dir)
    ]
    if not entries:
        return ticket_index
    if len(entries) == 1:
        texts = [_read_ticket_entry(entries[0])]
    else:
        try:
            with ThreadPoolExecutor(max_workers=min(_INDEX_READ_WORKERS, len(entries))) as pool:
                texts = list(pool.map(_read_ticket_entry, entries))
        except RuntimeError:
            texts = [_read_ticket_entry(entry) for entry in entries]
    for entry, text in zip(entries, texts):
        if text is not None:
            _index_ticket_entry(ticket_index, entry, text)
    return ticket_index


def _finding_ticket_links(
    finding_id: str,
    tickets_dir: Path,
    *,
    ticket_index: dict[str, list[TicketLink]] | None = None,
) -> list[TicketLink]:
    """Return tickets carrying the finding's ``Finding:`` line; a link alone is not a current readback."""
    if ticket_index is not None and finding_id and finding_id == finding_id.strip(" \t\r\n"):
        return list(ticket_index.get(finding_id, ()))
    links: list[TicketLink] = []
    for entry, _date, _number, _suffix in ticket_writer.iter_lifecycle_files(tickets_dir):
        try:
            text = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if _has_finding_line(text, finding_id):
            links.append((entry, text))
    return links


def _finding_already_ticketed(finding_id: str, tickets_dir: Path) -> bool:
    """Whether any ticket links the ID; callers must still assess its readback."""
    return bool(_finding_ticket_links(finding_id, tickets_dir))


def _finding_to_ticket_text(path: Path, finding_id: str) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    first_line = next((line for line in text.splitlines() if line.strip()), f"# {finding_id}")
    heading = first_line.lstrip("#").strip()
    _prefix, sep, suffix = heading.partition("—")  # em dash, as findings use it
    title = suffix.strip() if sep and suffix.strip() else heading
    body = (
        "Automatisch aus einem system-auditor-Finding erzeugter Ticket-Entwurf.\n\n"
        f"Finding: {finding_id}\n"
        f"Quelle: {path}\n\n"
        "--- Finding-Inhalt ---\n"
        f"{text.strip()}\n"
    )
    return title, body


def findings_to_tickets(
    findings_dir: str | Path,
    tickets_dir: str | Path,
    dry_run: bool = True,
    *,
    location_base: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Turn each undedicated system-auditor finding (``findings/M-*.md``) into
    a draft ticket-master INBOX ticket. Dedup key is the finding ID itself
    (``M-YYYYMMDD-slug``, from the filename): a finding already referenced by
    any ticket in any lifecycle folder is skipped, never re-created.

    Builds a single-pass ``finding_id -> list[TicketLink]`` index upfront so
    deduplication runs in ``O(F + T)`` instead of ``O(F * T)`` filesystem reads.

    dry_run=True (default) plans only -- no file is written, ticket_writer is
    never called. Pass dry_run=False (the CLI's --apply) to actually create
    tickets via ticket_writer.create()'s atomic exclusive-create.
    """
    findings_dir = Path(findings_dir)
    tickets_dir = Path(tickets_dir)
    results: list[dict[str, Any]] = []
    if not findings_dir.is_dir():
        return results

    finding_paths = sorted(findings_dir.glob("M-*.md"))
    if not finding_paths:
        return results

    ticket_index = _build_finding_ticket_index(tickets_dir)
    for path in finding_paths:
        finding_id = path.stem
        links = _finding_ticket_links(
            finding_id, tickets_dir, ticket_index=ticket_index,
        )
        if links:
            readbacks = [
                (entry, *_current_readback_status(
                    finding_id, ticket_text, location_base=location_base,
                ))
                for entry, ticket_text in links
            ]
            current_links = [
                entry for entry, current, _reason in readbacks if current
            ]
            if current_links:
                results.append({
                    "finding_id": finding_id, "finding_path": str(path),
                    "status": "skipped_existing", "ticket_path": None,
                })
            else:
                results.append({
                    "finding_id": finding_id, "finding_path": str(path),
                    "status": "needs_readback", "ticket_path": None,
                    "existing_ticket_paths": [str(entry) for entry, _ in links],
                    "reason": "location not found" if any(
                        reason == "location not found"
                        for _entry, _current, reason in readbacks
                    ) else (
                        "finding ID is linked, but no current dated location/value "
                        "readback receipt was recognized; duplicate creation suppressed"
                    ),
                })
            continue

        title, body = _finding_to_ticket_text(path, finding_id)
        if dry_run:
            results.append({
                "finding_id": finding_id, "finding_path": str(path),
                "status": "planned", "ticket_path": None, "title": title,
            })
            continue

        ticket_path = ticket_writer.create(
            title, body, priority="mittel", pipeline="<offen>", tickets_dir=tickets_dir,
        )
        created_entry = Path(ticket_path)
        try:
            created_text = created_entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        else:
            _index_ticket_entry(ticket_index, created_entry, created_text)
        results.append({
            "finding_id": finding_id, "finding_path": str(path),
            "status": "created", "ticket_path": ticket_path,
        })
    return results


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _default_tm_config_path() -> Path:
    return Path(__file__).resolve().parent.parent / "config" / "ticket-master.config.json"


def _load_tm_config(path: str | Path | None) -> dict[str, Any]:
    resolved = Path(path) if path else _default_tm_config_path()
    data = _read_json(resolved)
    return data if isinstance(data, dict) else {}


def _resolve_system_auditor_config():
    """Best-effort import of system-auditor's OWN resolved Config (reports_dir/
    findings_dir with <HOME> already expanded), so this bridge never
    reimplements system-auditor's config search path or placeholder expansion
    (P-009). Returns None if system_auditor is not importable or fails to load."""
    try:
        from system_auditor.config import load as sa_load_config
    except ImportError:
        return None
    try:
        return sa_load_config()
    except Exception:  # noqa: BLE001 - "absent beats wrong", never crash the bridge
        return None


def _bridge_config(tm_config: dict[str, Any]) -> dict[str, Any]:
    """The bridge config with ONE source for `enabled`.

    A configured session profile decides (effective `audit.enabled`, i.e. the wish AND the runtime clearance);
    an unreadable/invalid profile is fail-closed disabled. Without any profile the historical
    `auditor_bridge.enabled` of the config applies. Boot step (c6, `--check`) and the report (c8) both
    come through here, so they cannot disagree.
    """
    bridge = dict(tm_config.get("auditor_bridge") or {})
    try:
        effective = session_profile.effective_settings(tm_config)
    except ValueError:
        return {**bridge, "enabled": False, "enabled_source": "session_profile"}
    if effective["configured"]:
        return {**bridge, "enabled": bool(effective["settings"]["audit"]["enabled"]),
                "enabled_source": "session_profile"}
    return {**bridge, "enabled_source": "config"}


def _build_decide_config(tm_config: dict[str, Any]) -> dict[str, Any]:
    sa_config = _resolve_system_auditor_config()
    reports_dir = tm_config.get("reports_dir") or (getattr(sa_config, "reports_dir", "") or None)
    return {
        "auditor_bridge": _bridge_config(tm_config),
        "reports_dir": reports_dir,
        "sparmodus_state_path": tm_config.get("sparmodus_state_path") or str(DEFAULT_SPARMODUS_STATE_PATH),
        "token_budget_path": tm_config.get("token_budget_path") or str(DEFAULT_TOKEN_BUDGET_PATH),
        "thresholds": _load_thresholds(
            tm_config.get("thresholds_path") or str(DEFAULT_THRESHOLDS_CONFIG_PATH)
        ),
    }


def _cli(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="auditor_bridge",
        description="Bridge between ticket-master and the system-auditor CLI.",
    )
    parser.add_argument("--check", action="store_true", help="print the decide() verdict as JSON")
    parser.add_argument("--manual", action="store_true",
                         help="codeword path: bypass enabled/due-check, still gate on presence+sparmodus")
    parser.add_argument("--config", default=None, help="ticket-master.config.json path")
    parser.add_argument("--findings-to-tickets", action="store_true",
                         help="turn undedicated system-auditor findings into draft tickets")
    parser.add_argument("--apply", action="store_true",
                         help="with --findings-to-tickets: actually create tickets (default: dry run)")
    parser.add_argument("--findings-dir", default=None)
    parser.add_argument("--tickets-dir", default=None)
    args = parser.parse_args(argv)

    if not args.check and not args.findings_to_tickets:
        parser.error("one of --check or --findings-to-tickets is required")

    if args.findings_to_tickets:
        tm_config = _load_tm_config(args.config)
        sa_config = _resolve_system_auditor_config()
        bridge_config = tm_config.get("auditor_bridge") or {}
        location_base = config_paths.resolve_config_path(
            bridge_config.get("location_base") if isinstance(bridge_config, dict) else None
        )
        findings_dir = args.findings_dir or tm_config.get("findings_dir") or getattr(sa_config, "findings_dir", "")
        # Config values may carry <HOME>/<USER> (see config/*.example.json). Without
        # this, a placeholder path reaches the dedup check unexpanded: the lookup
        # then runs against a directory literally named "<HOME>/...", finds no
        # existing tickets and reports every finding as new (T-20260912-206012253).
        findings_dir = config_paths.resolve_config_path(findings_dir)
        # Praezedenz-Angleichung (T-20260913-156957497): Dieses Modul las als
        # einziges Konfiguration VOR Umgebung, der Rest des Pakets umgekehrt. Wo
        # beide gesetzt sind und auseinanderlaufen, schrieb derselbe Aufruf hier
        # in eine andere Queue als ticket_writer. Jetzt gilt ueberall
        # Aufrufer > Umgebung > Konfiguration, aufgeloest an einer Stelle.
        tickets_dir = config_paths.resolve_tickets_dir(args.tickets_dir, config=tm_config)
        if tickets_dir:
            tickets_dir = config_paths.resolve_queue_alias(tickets_dir)
        if not findings_dir or not tickets_dir:
            print(json.dumps({
                "error": "findings_dir/tickets_dir not resolvable; pass --findings-dir/--tickets-dir",
            }))
            return 1
        results = findings_to_tickets(
            findings_dir,
            tickets_dir,
            dry_run=not args.apply,
            location_base=location_base,
        )
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0

    tm_config = _load_tm_config(args.config)
    result = decide(_build_decide_config(tm_config), manual=args.manual)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(_cli(sys.argv[1:]))

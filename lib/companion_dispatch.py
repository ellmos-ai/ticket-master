"""Optional, claim-bound AgentLauncher child dispatch for a Ticket Master session.

The controlling agent supplies current management and quota observations.  This
adapter validates their binding and freshness; it does not discover native chat
slots or grant authority by itself.  The optional SDK is imported only here.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import re
import socket
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from . import auditor_bridge, config_paths, session_boot, session_profile
except ImportError:
    import auditor_bridge
    import config_paths
    import session_boot
    import session_profile


ADMISSION_SCHEMA = "ticket-master.companion-admission.v1"
ATTEMPT_SCHEMA = "ticket-master.companion-dispatch-attempt.v1"
MAX_AGE = timedelta(minutes=2)
# Canonical role matrix (model-strategy `models.local.json`, schema 1.x): the model class of a companion is read
# from it, never attested by the controlling agent. Path: env > profile `companion.model_matrix` > host-neutral
# defaults below (deployed copies first, then the OneDrive library).
MODEL_MATRIX_ENV = "TM_MODEL_MATRIX"
MODEL_MATRIX_RELATIVE = ("skills", "dev", "model-strategy", "models.local.json")
MATRIX_PROVIDERS = {"codex": "openai-codex", "claude": "anthropic", "agy": "google-gemini-antigravity"}
LOW_MEDIUM_TIERS = ("worker", "light_worker")  # Tier 2 and 3 of automation_role_routing
EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")  # ascending
# An attempt without registry record or acceptance evidence is only reconciled after this period (a start in
# flight registers within seconds) AND after a clean process scan found no child of that attempt.
ABANDON_AFTER = timedelta(minutes=15)
RECONCILE_LOG = ".companion-reconcile.log"  # not *.json: the claim ledger reads every *.json


def _stamp(value: Any, label: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a UTC timestamp")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} must be a UTC timestamp") from exc
    if stamp.tzinfo is None or stamp.utcoffset() != timedelta(0):
        raise ValueError(f"{label} must be a UTC timestamp")
    return stamp


def _digest(data: Any) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _evidence(admission: dict[str, Any], key: str, now: datetime) -> dict[str, Any]:
    row = admission.get(key)
    if not isinstance(row, dict) or not isinstance(row.get("readback"), dict):
        raise ValueError(f"{key} readback missing")
    if row.get("sha256") != _digest(row["readback"]):
        raise ValueError(f"{key} readback hash differs")
    checked = _stamp(row.get("checked_at"), f"{key}.checked_at")
    if checked > now or now - checked > MAX_AGE:
        raise ValueError(f"{key} readback is stale")
    return row["readback"]


def _matrix_candidates(profile: dict[str, Any]) -> list[Path]:
    home = Path.home()
    configured = os.environ.get(MODEL_MATRIX_ENV) or (
        profile.get("settings", {}).get("companion", {}).get("model_matrix"))
    if configured:
        resolved = config_paths.resolve_config_path(configured)
        return [resolved] if resolved else []
    return [home / ".claude" / "skills" / "model-strategy" / "models.local.json",
            home / ".codex" / "skills" / "model-strategy" / "models.local.json",
            home / "OneDrive" / ".TOPICS" / ".AI" / ".SKILLS" / Path(*MODEL_MATRIX_RELATIVE)]


def _matrix_path(profile: dict[str, Any]) -> Path:
    for candidate in _matrix_candidates(profile):
        if candidate.is_file():
            return candidate
    raise ValueError("companion role matrix unavailable: no models.local.json found "
                     f"(set {MODEL_MATRIX_ENV} or companion.model_matrix)")


def _read_matrix(profile: dict[str, Any]) -> dict[str, Any]:
    """The canonical role matrix (schema 1.x) as a dict; anything unreadable or unsupported raises ValueError."""
    path = _matrix_path(profile)
    try:
        matrix = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"companion role matrix unavailable: {path}: {exc}") from exc
    version = matrix.get("schema_version") if isinstance(matrix, dict) else None
    if not isinstance(version, str) or not version.startswith("1."):
        raise ValueError(f"companion role matrix schema {version!r} is not supported (need 1.x): {path}")
    return matrix


def _matrix_entry(matrix: dict[str, Any], provider: str, model: str) -> tuple[str, dict[str, Any]]:
    provider_id = MATRIX_PROVIDERS.get(provider)
    if provider_id is None:
        raise ValueError(f"companion provider {provider!r} has no role matrix mapping")
    models = matrix.get("models", [])
    if not isinstance(models, list):
        raise ValueError("companion role matrix `models` must be a list")
    entry = next((row for row in models
                  if isinstance(row, dict) and row.get("id") == model and row.get("provider") == provider_id), None)
    if entry is None:
        raise ValueError(f"companion model {model!r} is not in the canonical role matrix for {provider_id}")
    return provider_id, entry


def _tier_listings(matrix: dict[str, Any], provider_id: str) -> list[tuple[str, dict[str, Any]]]:
    """(tier, listing) for every tier that names the provider. Only the listing's `model_id` places a model in
    a tier (not reviewer_model_id / alt_model_id). A wrong shape raises ValueError, never AttributeError."""
    routing = matrix.get("automation_role_routing", {})
    tiers = routing.get("tiers", {}) if isinstance(routing, dict) else None
    if not isinstance(tiers, dict):
        raise ValueError("companion role matrix `automation_role_routing.tiers` must be an object")
    found = []
    for tier, spec in tiers.items():
        providers = spec.get("providers", {}) if isinstance(spec, dict) else None
        if not isinstance(providers, dict):
            raise ValueError(f"companion role matrix tier {tier!r} must be an object with `providers` an object")
        listed = providers.get(provider_id)
        if listed is None:
            continue
        if not isinstance(listed, dict):
            raise ValueError(f"companion role matrix tier {tier!r} provider {provider_id!r} must be an object")
        found.append((tier, listed))
    return found


def _model_class(provider: str, model: str, profile: dict[str, Any]) -> str:
    """"low-medium" or "high" for a configured model, from the canonical role matrix; anything unclear raises."""
    matrix = _read_matrix(profile)
    provider_id, entry = _matrix_entry(matrix, provider, model)
    if entry.get("deprecated"):
        raise ValueError(f"companion model {model!r} is deprecated in the canonical role matrix")
    low, high = set(), set()
    for tier, listed in _tier_listings(matrix, provider_id):
        if isinstance(listed.get("model_id"), str):
            (low if tier in LOW_MEDIUM_TIERS else high).add(listed["model_id"])
    if model in high:
        return "high"  # also when it is listed in a low tier: the stricter class wins
    if model in low:
        return "low-medium"
    raise ValueError(f"companion model {model!r} is in no tier of the canonical role matrix")


def _check_effort(provider: str, model: str, effort: str, profile: dict[str, Any]) -> None:
    """Effort of a `role_models` override: a level of the model itself AND within the ceiling of its low-medium
    tier(s) (the higher one when the model sits in both). Anything unclear raises ValueError."""
    matrix = _read_matrix(profile)
    provider_id, entry = _matrix_entry(matrix, provider, model)
    levels = entry.get("effort_levels")
    if effort not in EFFORT_ORDER or not isinstance(levels, list) or effort not in levels:
        shown = levels if isinstance(levels, list) else "none"
        raise ValueError(f"companion effort {effort!r} is not a valid effort level of {model!r} "
                         f"(levels in the canonical role matrix: {shown})")
    ceilings = []
    for tier, listed in _tier_listings(matrix, provider_id):
        if tier in LOW_MEDIUM_TIERS and listed.get("model_id") == model:
            ceiling = listed.get("reasoning_effort")
            if ceiling not in EFFORT_ORDER:
                raise ValueError(f"companion role matrix tier {tier!r} has no effort ceiling for {model!r}")
            ceilings.append(EFFORT_ORDER.index(ceiling))
    if not ceilings:
        raise ValueError(f"companion model {model!r} is in no low-medium tier of the canonical role matrix")
    if EFFORT_ORDER.index(effort) > max(ceilings):
        raise ValueError(f"companion effort {effort!r} is above the ceiling {EFFORT_ORDER[max(ceilings)]!r} "
                         f"of {model!r} in the canonical role matrix")


def _permission_mode(provider: str) -> str:
    """Codex runs sandboxed in `workspace-write` (writes only in the SDK work tree, no network); `restricted`
    started it without sandbox flags (source review A5). Other providers stay as before."""
    return "workspace-write" if provider == "codex" else "restricted"


def _role_override(profile: dict[str, Any], role: str) -> tuple[str, str] | None:
    """(model, effort) from `settings.companion.role_models` for this role, validated by session_profile."""
    entry = (profile.get("settings", {}).get("companion", {}).get("role_models") or {}).get(role)
    return (entry["model"], entry["effort"]) if entry else None


FIVE_HOUR_NAMES = ("five_hour", "5h")
WEEKLY_NAMES = ("seven_day", "7d", "weekly")
FIVE_HOUR_MINUTES = 300
WEEK_MINUTES = 10080


def _window_kind(name: Any, window: dict[str, Any]) -> str | None:
    """`five_hour`, `seven_day` or None (unknown). The measured length wins: Codex reports its windows as
    `primary`/`secondary` and only `window_minutes` says which one is meant (<= 5 h, >= 7 days). The name is
    only a fallback when no length is given at all; an unusable length (string, NaN, inf, bool, out of range)
    and any other name are unknown (callers fail closed)."""
    minutes = window.get("window_minutes")
    if minutes is not None:  # a length is given: it decides, and when it is unusable the window is unknown
        if (isinstance(minutes, (int, float)) and not isinstance(minutes, bool) and math.isfinite(minutes)):
            if 0 < minutes <= FIVE_HOUR_MINUTES:
                return "five_hour"
            if minutes >= WEEK_MINUTES:
                return "seven_day"
        return None
    key = str(name).lower()
    if key in WEEKLY_NAMES:
        return "seven_day"
    if key in FIVE_HOUR_NAMES:
        return "five_hour"
    return None


def _quota_floor(config: dict[str, Any] | None, window: str = "five_hour") -> float:
    """Remaining percent that must be exceeded: the audit gate's sparmodus threshold of that window,
    from the same loader (the seven-day window reads `thresholds_seven_day`, else the hook's weekly defaults)."""
    thresholds = auditor_bridge._load_thresholds(
        (config or {}).get("thresholds_path") or str(auditor_bridge.DEFAULT_THRESHOLDS_CONFIG_PATH), window)
    return 100.0 - float(thresholds["sparmodus_used_pct"])


def _positive_remainder(value: Any, floor: float = 0.0) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and floor < value <= 100)


def _quota_has_budget(quota: dict[str, Any], floor: float = 0.0, weekly_floor: float | None = None) -> bool:
    """Every reported provider window is a limit, not an alternative budget. A window classified as five-hour
    uses `floor`, a seven-day window `weekly_floor` (default: `floor`); an unknown window and the top-level
    remainder (window not identified) use the stricter of both."""
    weekly_floor = floor if weekly_floor is None else weekly_floor
    strictest = max(floor, weekly_floor)
    values = []
    if "remaining_percent" in quota:
        values.append((quota["remaining_percent"], strictest))
    if "windows" in quota:
        windows = quota["windows"]
        if not isinstance(windows, dict) or not windows:
            return False
        for name, window in windows.items():
            if not isinstance(window, dict) or "remaining_percent" not in window:
                return False
            limit = {"five_hour": floor, "seven_day": weekly_floor}.get(_window_kind(name, window), strictest)
            values.append((window["remaining_percent"], limit))
    return bool(values) and all(_positive_remainder(value, limit) for value, limit in values)


def _validate_admission(admission: Any, claim: dict[str, Any], profile: dict[str, Any],
                        provider: str, model: str, now: datetime,
                        sdk_active: int = 0, quota_floor: float = 0.0,
                        weekly_quota_floor: float | None = None) -> None:
    if not isinstance(admission, dict) or admission.get("schema") != ADMISSION_SCHEMA:
        raise ValueError("companion admission schema missing")
    for key in ("session_id", "claim_id", "role"):
        if admission.get(key) != claim.get(key):
            raise ValueError(f"companion admission {key} differs from claim")
    if admission.get("provider") != provider or admission.get("model") != model:
        raise ValueError("companion admission differs from configured provider/model")
    derived = _model_class(provider, model, profile)
    if derived != "low-medium":
        raise ValueError(f"companion model {model!r} is class {derived!r}, not low-medium "
                         "(canonical role matrix)")
    if admission.get("model_class") not in (None, derived):
        raise ValueError("companion admission model_class differs from the canonical role matrix")
    issued = _stamp(admission.get("issued_at"), "admission.issued_at")
    expires = _stamp(admission.get("expires_at"), "admission.expires_at")
    if issued > now or expires <= now or expires - issued > MAX_AGE:
        raise ValueError("companion admission is stale or has invalid lifetime")

    management = _evidence(admission, "management", now)
    if admission["management"].get("source") != "collaboration.list_agents":
        raise ValueError("native management source missing")
    agents = management.get("agents")
    classes = admission.get("agent_classes")
    if not isinstance(agents, list) or not isinstance(classes, dict):
        raise ValueError("management agents or agent classification missing")
    names: set[str] = set()
    active_low = active_high = 0
    for agent in agents:
        if not isinstance(agent, dict) or not isinstance(agent.get("agent_name"), str):
            raise ValueError("invalid management agent row")
        name = agent["agent_name"]
        if name in names:
            raise ValueError("duplicate management agent")
        names.add(name)
        kind = classes.get(name)
        if kind not in {"low-medium", "high", "other"}:
            raise ValueError("management agent class unknown")
        status = agent.get("agent_status")
        if status == "running":
            active_low += kind == "low-medium"
            active_high += kind == "high"
        elif not (isinstance(status, dict) and set(status) == {"completed"}):
            raise ValueError("management agent status unknown")
    if set(classes) != names:
        raise ValueError("management classification does not cover the readback")
    slot = admission.get("slot")
    limit = profile["settings"]["companion"]["max_luna"]
    high_limit = profile["settings"]["companion"]["max_high"]
    if (not isinstance(slot, dict) or type(slot.get("limit")) is not int
            or not 0 < slot["limit"] <= limit
            or active_low + sdk_active >= slot["limit"]
            or active_high > high_limit):
        raise ValueError("no attested companion slot is available")

    quota = _evidence(admission, "quota", now)
    if admission["quota"].get("provider") != provider or quota.get("status") != "OK":
        raise ValueError("provider quota readback is not OK")
    quota_checked = _stamp(quota.get("checked_at"), "quota.readback.checked_at")
    if quota_checked > now or now - quota_checked > MAX_AGE:
        raise ValueError("provider quota measurement is stale")
    if not _quota_has_budget(quota, quota_floor, weekly_quota_floor):
        weekly = ("" if weekly_quota_floor in (None, quota_floor)
                  else f" (seven-day window: {weekly_quota_floor:g}%)")
        raise ValueError("provider quota has no positive measured remainder above the sparmodus floor "
                         f"of {quota_floor:g}%{weekly}")
    gate = admission.get("task_gate")
    if not isinstance(gate, dict) or (
            gate.get("status") != "ready" or gate.get("role") != claim["role"]
            or gate.get("locks") != "clear" or gate.get("scope") != "authorized"
            or not isinstance(gate.get("source"), str) or not gate["source"].strip()
            or not isinstance(gate.get("task_ref"), str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", gate["task_ref"])):
        raise ValueError("task/lock/scope gate is not attested")


def _claim(session_id: str, directory: Path) -> dict[str, Any]:
    if not session_boot.SESSION_ID.fullmatch(session_id):
        raise ValueError("invalid session ID")
    path = directory / f"{session_id}.json"
    item = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(item, dict) or item.get("schema") != "ticket-master.companion-claim.v2"
            or item.get("session_id") != session_id or item.get("role") not in session_boot.ROLES
            or not isinstance(item.get("claim_id"), str)
            or not re.fullmatch(r"[0-9a-f]{32}", item["claim_id"])
            or item.get("dispatch_name") != session_boot._dispatch_name(session_id, item["claim_id"])):
        raise ValueError("companion claim is invalid")
    return item


def _runtime() -> tuple[Any, Any, Any, Any, Any]:
    try:
        return (importlib.import_module("taskplan.config"),
                importlib.import_module("taskplan.runtime"),
                importlib.import_module("taskplan.workflows"),
                importlib.import_module("agent_launcher"),
                importlib.import_module("filelock"))
    except ImportError as exc:
        raise ValueError("optional TASKPLAN/AgentLauncher runtime unavailable") from exc


def _sdk_modules() -> tuple[Any, Any]:
    """AgentLauncher and filelock only: the resolver-only run needs no TASKPLAN."""
    try:
        return importlib.import_module("agent_launcher"), importlib.import_module("filelock")
    except ImportError as exc:
        raise ValueError("optional AgentLauncher runtime unavailable") from exc


def _process_state(pid: Any, birth: Any) -> str:
    """Only a measured missing/reused PID proves that a prior child ended."""
    if (type(pid) is not int or pid <= 0 or isinstance(birth, bool)
            or not isinstance(birth, (int, float)) or not math.isfinite(birth)
            or birth <= 0):
        return "unknown"
    try:
        psutil = importlib.import_module("psutil")  # AgentLauncher's dependency
    except ImportError:
        return "unknown"
    try:
        process = psutil.Process(pid)
        if process.create_time() != float(birth):
            return "ended"
        return "live" if process.is_running() else "ended"
    except psutil.NoSuchProcess:
        return "ended"
    except (psutil.Error, OSError, ValueError):
        # AccessDenied and other probe errors cannot establish a free slot.
        return "unknown"


def _is_elevated() -> bool | None:
    """Whether this process runs with administrator/root rights; None if that cannot be told."""
    try:
        if os.name == "nt":
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except (AttributeError, OSError):
        return None


def _children_scan(dispatch_name: str, work_dir: Any, cwd: Any, since: float,
                   blind_spot: bool = True) -> str:
    """Look for OS processes of this OS user that belong to one start attempt.

    "none" only after a complete, error-free enumeration: no process of the current user carries the dispatch name
    on its command line or runs inside the attempt's work directory.  "live" if one does.  Everything else
    (psutil missing, enumeration or per-process probe errors for our own processes) is "unknown".
    A process created before the attempt (`since`, epoch seconds) cannot be its child and is skipped even if
    its details are unreadable.  A process whose OWNER is unreadable (protected or elevated) and that was created
    since the attempt is skipped only if `blind_spot` is False, i.e. the attempt was not elevated or this resolver
    is; otherwise it could be an elevated child of the same account that we cannot inspect: "unknown".
    """
    try:
        psutil = importlib.import_module("psutil")
    except ImportError:
        return "unknown"
    roots = []
    for raw in (work_dir, cwd):
        if not isinstance(raw, str) or not raw.strip():
            return "unknown"
        roots.append(Path(raw))
    try:
        me = psutil.Process().username()
        for process in psutil.process_iter():
            try:
                owner = process.username()
            except psutil.NoSuchProcess:
                continue
            except (psutil.Error, OSError, ValueError):
                owner = None
            if owner is None:
                if not blind_spot:
                    continue  # cannot be a child of a non-elevated attempt (or we see everything anyway)
                try:
                    if process.create_time() >= since - 1.0:
                        return "unknown"  # young, unreadable owner: might be the elevated child
                except psutil.NoSuchProcess:
                    pass
                except (psutil.Error, OSError, ValueError):
                    return "unknown"
                continue
            if owner != me:
                continue  # another account: not a child of this OS user
            try:
                if process.create_time() < since - 1.0:
                    continue
                command = " ".join(process.cmdline())
                where = Path(process.cwd())
            except psutil.NoSuchProcess:
                continue
            except (psutil.Error, OSError, ValueError):
                # Cannot read a process of our own account: it might be the child.
                return "unknown"
            if dispatch_name in command or any(where == r or r in where.parents for r in roots):
                return "live"
    except (psutil.Error, OSError, ValueError):
        return "unknown"
    return "none"


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
        handle.write("\n")
    os.replace(temp, path)


def _update_attempt(path: Path, **fields: Any) -> None:
    """Advance the durable attempt record (called under the dispatch lock)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(fields, updated_at=datetime.now(timezone.utc).isoformat())
    _write_json_atomic(path, data)


def _note_attempt(path: Path, **fields: Any) -> None:
    """Best effort progress note on the way out of a dispatch; a failure keeps the earlier status."""
    try:
        _update_attempt(path, **fields)
    except (OSError, ValueError):
        pass


def _append_log_line(path: Path, entry: dict[str, Any]) -> None:
    """One O_APPEND write of one complete line, flushed to disk before returning."""
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        if os.write(fd, line) != len(line):
            raise OSError("short write to the reconcile log")
        os.fsync(fd)
    finally:
        os.close(fd)


def _abandon_attempt(directory: Path, path: Path | None, data: dict[str, Any], now: datetime,
                     resolver: dict[str, Any] | None = None) -> bool:
    """Automatic resolver for an attempt that left no registry record and no acceptance evidence.

    Frees the slot only when all of these hold: the attempt is older than ABANDON_AFTER, it names its
    own work directory and cwd, and a clean scan finds no live child.  Anything unclear stays blocked.
    The log line (who resolved: session, pid, host) is written and synced BEFORE the attempt is marked, so
    there is never an `abandoned` attempt without a log entry; if either write fails the attempt stays blocked.
    """
    if path is None:
        return False
    try:
        created = _stamp(data.get("created_at"), "attempt.created_at")
    except ValueError:
        return False
    if now - created < ABANDON_AFTER:
        return False
    # No evidence of the attempt's elevation (older records) counts as elevated.
    blind_spot = data.get("elevated") is not False and _is_elevated() is not True
    if _children_scan(data["dispatch_name"], data.get("expected_work_dir"),
                      data.get("expected_cwd"), created.timestamp(), blind_spot) != "none":
        return False
    stamp = now.isoformat()
    reason = ("no registry record, no acceptance evidence, older than "
              f"{int(ABANDON_AFTER.total_seconds() // 60)} min, clean process scan found no child")
    who = {"session_id": (resolver or {}).get("session_id"), "pid": os.getpid(),
           "host": socket.gethostname()}
    try:
        _append_log_line(directory / RECONCILE_LOG,
                         {"at": stamp, "dispatch_name": data["dispatch_name"],
                          "attempt_session_id": data.get("session_id"), "action": "abandoned",
                          "previous_status": data.get("status"), "reason": reason, "resolved_by": who})
        _update_attempt(path, status="abandoned", abandoned_at=stamp, abandoned_reason=reason,
                        previous_status=data.get("status"), abandoned_by=who)
    except (OSError, ValueError):
        return False
    return True


def _sdk_occupancy(directory: Path, registry_dirs: set[Path],
                   launcher_module: Any, attempts: dict[str, dict[str, Any]],
                   attempt_paths: dict[str, Path] | None = None,
                   now: datetime | None = None,
                   resolver: dict[str, Any] | None = None,
                   outcomes: "list[dict[str, Any]] | None" = None) -> int:
    """Read existing SDK registries and claim ledger under the dispatch lock.

    Native chat management cannot see these OS children.  Missing/corrupt
    records and ambiguous attempts fail closed; no registry is modified.
    An attempt without any record is resolved automatically by `_abandon_attempt` once it is
    provably dead; an `abandoned` attempt no longer blocks.  With `outcomes` (resolver-only run) an
    unresolvable attempt is reported instead of raising, so one blocked attempt cannot hide the others.
    """
    now = now or datetime.now(timezone.utc)
    attempt_paths = attempt_paths or {}
    registry_type = getattr(launcher_module, "AgentProcessRegistry", None)
    if registry_type is None:
        raise ValueError("agent-launcher registry API unavailable")
    claims: dict[str, dict[str, Any]] = {}
    for path in directory.glob("*.json"):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("companion claim ledger unreadable") from exc
        if (not isinstance(item, dict)
                or item.get("schema") != "ticket-master.companion-claim.v2"
                or not isinstance(item.get("session_id"), str)
                or not isinstance(item.get("claim_id"), str)
                or not isinstance(item.get("dispatch_name"), str)
                or item["dispatch_name"] != session_boot._dispatch_name(
                    item["session_id"], item["claim_id"])):
            raise ValueError("companion claim ledger invalid")
        claims[item["dispatch_name"]] = item
    names = set(attempts) | set(claims)
    record_sources: dict[str, set[Path]] = {}
    registries = []
    for registry_dir in registry_dirs:
        registry = registry_type(registry_dir)
        registries.append((registry_dir, registry))
        # list_all() deliberately omits identity failures.  Enumerate its
        # own registry records so a corrupt/uncertain tm-* child is not free.
        try:
            mode = registry_dir.stat().st_mode
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ValueError("companion registry is unreadable") from exc
        if not stat.S_ISDIR(mode):
            raise ValueError("companion registry is not a directory")
        try:
            for path in registry_dir.iterdir():
                if path.name.startswith("tm-") and path.suffix == ".pid":
                    record_sources.setdefault(path.stem, set()).add(registry_dir)
        except OSError as exc:
            raise ValueError("companion registry is unreadable") from exc
        names.update(record_sources)
    live_ids: set[tuple[int, float]] = set()
    for name in names:
        if not re.fullmatch(r"tm-[0-9a-f]{32}", name):
            raise ValueError("companion registry name is invalid")
        rows = []
        for registry_dir, registry in registries:
            row = registry.load_metadata(name)
            if not row and registry_dir in record_sources.get(name, set()):
                raise ValueError("companion registry record is unreadable")
            if row:
                rows.append((registry, row))
        if len(rows) > 1 and any(row != rows[0][1] for _, row in rows[1:]):
            raise ValueError("companion registry identities conflict")
        if rows:
            registry, row = rows[0]
            session_id = row.get("ticket_master_session_id")
            claim_id = row.get("ticket_master_claim_id")
            role = row.get("ticket_master_role")
            if (row.get("name") != name or row.get("launch_state") != "active"
                    or not isinstance(session_id, str)
                    or not isinstance(claim_id, str)
                    or role not in session_boot.ROLES
                    or session_boot._dispatch_name(session_id, claim_id) != name):
                raise ValueError("companion registry identity is uncertain")
            claim = claims.get(name)
            if claim and (claim["session_id"] != session_id
                          or claim["claim_id"] != claim_id or claim["role"] != role):
                raise ValueError("companion registry differs from claim")
            pid, birth = row.get("pid"), row.get("process_create_time")
            if (type(pid) is not int or pid <= 0 or isinstance(birth, bool)
                    or not isinstance(birth, (int, float))
                    or not math.isfinite(birth) or birth <= 0):
                raise ValueError("companion process identity is uncertain")
            try:
                observed = registry.probe_running(name)
                stable = registry.load_metadata(name) == row
            except (AttributeError, OSError, ValueError) as exc:
                raise ValueError("companion process identity is unreadable") from exc
            if not stable:
                raise ValueError("companion process identity changed")
            if observed == pid:
                live_ids.add((pid, float(birth)))
            elif observed == 0:
                if _process_state(pid, birth) != "ended":
                    raise ValueError("companion process identity is uncertain")
            else:
                raise ValueError("companion process identity changed")
            continue
        claim = claims.get(name)
        evidence = claim.get("acceptance_evidence") if claim else None
        if isinstance(evidence, dict) and evidence.get("name") == name:
            pid, birth = evidence.get("pid"), evidence.get("process_create_time")
            state = _process_state(pid, birth)
            if state == "unknown":
                raise ValueError("companion acceptance process is uncertain")
            if state == "live":
                live_ids.add((pid, float(birth)))
        elif name in attempts:
            if attempts[name].get("status") == "abandoned":
                continue
            if _abandon_attempt(directory, attempt_paths.get(name), attempts[name], now, resolver):
                if outcomes is not None:
                    outcomes.append({"dispatch_name": name, "outcome": "abandoned"})
            elif outcomes is not None:
                hint = ("no verdict possible: run once from an elevated session "
                        "(administrator/root) or wait for the attempt to age"
                        if attempts[name].get("elevated") is not False and _is_elevated() is not True
                        else "not provably dead (live, unknown, too recent or no own paths)")
                outcomes.append({"dispatch_name": name, "outcome": "blocked",
                                 "status": attempts[name].get("status"), "hint": hint})
            else:
                raise ValueError("prior companion start cannot be reconciled")
    return len(live_ids)


def reconcile_attempts(*, config: dict[str, Any] | None = None,
                       now: datetime | None = None) -> dict[str, Any]:
    """Resolver-only run: abandon provably dead unregistered attempts; never starts anything.

    Same rules and same log as the automatic resolver in `dispatch_companion` (age, own paths, clean scan,
    elevation blind spot); it only reads the claim ledger and the registries and writes the reconcile log
    and the attempt record of attempts it can prove dead.  No admission, no TASKPLAN, no AgentLauncher start.
    """
    now = now or datetime.now(timezone.utc)
    dispatch_config = dict(config or {})
    profile = session_profile.effective_settings(dispatch_config)
    if not profile["settings"]["companion"]["enabled"]:
        return {"status": "disabled"}
    session_boot._sdk_work_root(dispatch_config)  # validates the SDK work root like a dispatch does
    directory = session_boot._ledger_dir(profile, dispatch_config)
    launcher_module, filelock_module = _sdk_modules()
    registry_dir = dispatch_config.get("agent_launcher_registry_dir")
    if registry_dir is None:
        registry_dir = Path.home() / ".agent-launcher" / "registry"
    elif not isinstance(registry_dir, str) or not registry_dir:
        raise ValueError("invalid agent-launcher registry directory")
    registry_dirs = {Path(registry_dir)}
    default_registry = Path.home() / ".agent-launcher" / "registry"
    if default_registry != Path(registry_dir):
        try:
            default_mode = default_registry.stat().st_mode
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise ValueError("default companion registry is unreadable") from exc
        else:
            if not stat.S_ISDIR(default_mode):
                raise ValueError("default companion registry is not a directory")
            registry_dirs.add(default_registry)
    global_lock = filelock_module.FileLock(str(directory / ".companion-dispatch.lock"))
    try:
        global_lock.acquire(timeout=0)
    except Exception as exc:
        raise ValueError("companion dispatch reservation unavailable") from exc
    try:
        attempts: dict[str, dict[str, Any]] = {}
        paths: dict[str, Path] = {}
        for prior in directory.glob("*.dispatch-attempt"):
            data = json.loads(prior.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("schema") != ATTEMPT_SCHEMA
                    or not isinstance(data.get("dispatch_name"), str)
                    or data["dispatch_name"] in attempts):
                raise ValueError("prior companion attempt is invalid")
            attempts[data["dispatch_name"]] = data
            paths[data["dispatch_name"]] = prior
        outcomes: list[dict[str, Any]] = []
        _sdk_occupancy(directory, registry_dirs, launcher_module, attempts, paths, now,
                       {"session_id": "reconcile-only"}, outcomes)
    finally:
        global_lock.release()
    return {"status": "reconciled", "started": False, "elevated": _is_elevated(),
            "abandoned": [row for row in outcomes if row["outcome"] == "abandoned"],
            "blocked": [row for row in outcomes if row["outcome"] == "blocked"]}


def dispatch_companion(session_id: str, admission_file: str | Path, *,
                       config: dict[str, Any] | None = None,
                       now: datetime | None = None) -> dict[str, Any]:
    """Attempt one SDK child for an existing pending claim; never start twice.

    An interrupted or ambiguous attempt is deliberately not retried.  The
    controlling agent must reconcile the existing native registry/process and
    pending claim before a new session can be considered.
    """
    now = now or datetime.now(timezone.utc)
    # Freeze the caller's root and registry choices before any SDK callback
    # can mutate its configuration. The OS-wide ledger remains separate.
    dispatch_config = dict(config or {})
    profile = session_profile.effective_settings(dispatch_config)
    if not profile["settings"]["companion"]["enabled"]:
        return {"status": "disabled"}
    work_root = session_boot._sdk_work_root(dispatch_config)
    directory = session_boot._ledger_dir(profile, dispatch_config)
    claim = _claim(session_id, directory)
    if claim["status"] == "accepted":
        session_boot._validated_recorded_acceptance(claim, directory)
        return {"status": "accepted", "claim_id": claim["claim_id"]}
    if claim["status"] != "pending":
        raise ValueError("companion claim is not pending")
    admission = json.loads(Path(admission_file).read_text(encoding="utf-8"))

    taskplan_config, taskplan_runtime, workflows, launcher_module, filelock_module = _runtime()
    try:
        provider = taskplan_config.provider_name()
        role_profile = taskplan_runtime.runtime_profile(claim["role"], provider)
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("canonical TASKPLAN role resolver unavailable") from exc
    if not isinstance(role_profile, dict):
        raise ValueError("canonical TASKPLAN role profile invalid")
    # `settings.companion.role_models` replaces model and effort of the TASKPLAN profile; provider and role are
    # still checked against TASKPLAN below.
    override = _role_override(profile, claim["role"])
    model, effort = override if override else (role_profile.get("model"), role_profile.get("reasoning_effort"))
    if (not isinstance(provider, str) or not provider
            or not isinstance(model, str) or not model.strip()
            or role_profile.get("role") != claim["role"]
            or role_profile.get("provider") != provider
            or not isinstance(effort, str) or not effort.strip()):
        raise ValueError("role provider/model is not explicitly configured")
    try:
        prompt = workflows.get_workflow_prompt_path(claim["role"].upper())
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("canonical TASKPLAN role prompt unavailable") from exc
    if not isinstance(prompt, Path):
        raise ValueError("canonical TASKPLAN role prompt is not a path")
    if not prompt.is_file() or not prompt.read_text(encoding="utf-8").strip():
        raise ValueError("canonical TASKPLAN role prompt unavailable")
    quota_floor = _quota_floor(dispatch_config)
    weekly_floor = _quota_floor(dispatch_config, "seven_day")
    _validate_admission(admission, claim, profile, provider, model, now, quota_floor=quota_floor,
                        weekly_quota_floor=weekly_floor)
    if override:
        _check_effort(provider, model, effort, profile)
    registry_dir = dispatch_config.get("agent_launcher_registry_dir")
    if registry_dir is None:
        registry_dir = Path.home() / ".agent-launcher" / "registry"
    elif not isinstance(registry_dir, str) or not registry_dir:
        raise ValueError("invalid agent-launcher registry directory")
    # companion_claim() reads every *.json in this shared directory as a claim.
    attempt = directory / f"{session_id}.dispatch-attempt"
    global_lock = filelock_module.FileLock(str(directory / ".companion-dispatch.lock"))
    try:
        global_lock.acquire(timeout=0)
    except Exception as exc:
        raise ValueError("companion dispatch reservation unavailable") from exc
    try:
        claim = _claim(session_id, directory)
        if claim["status"] != "pending" or attempt.exists():
            return {"status": "pending-reconcile", "claim_id": claim["claim_id"]}
        # The measurement, not a newly issued wrapper, must follow every
        # earlier start attempt in this ledger.
        management_checked = _stamp(admission["management"]["checked_at"],
                                    "management.checked_at")
        quota_checked = _stamp(admission["quota"]["checked_at"], "quota.checked_at")
        quota_measured = _stamp(admission["quota"]["readback"]["checked_at"],
                                "quota.readback.checked_at")
        prior_attempts: dict[str, dict[str, Any]] = {}
        prior_paths: dict[str, Path] = {}
        for prior in directory.glob("*.dispatch-attempt"):
            data = json.loads(prior.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("schema") != ATTEMPT_SCHEMA
                    or not isinstance(data.get("dispatch_name"), str)
                    or data.get("dispatch_name") in prior_attempts):
                raise ValueError("prior companion attempt is invalid")
            prior_attempts[data["dispatch_name"]] = data
            prior_paths[data["dispatch_name"]] = prior
            created = _stamp(data.get("created_at"), "attempt.created_at")
            if min(management_checked, quota_checked, quota_measured) <= created:
                raise ValueError("management admission predates another dispatch attempt")
        registry_dirs = {Path(registry_dir)}
        default_registry = Path.home() / ".agent-launcher" / "registry"
        if default_registry != Path(registry_dir):
            try:
                default_mode = default_registry.stat().st_mode
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise ValueError("default companion registry is unreadable") from exc
            else:
                if not stat.S_ISDIR(default_mode):
                    raise ValueError("default companion registry is not a directory")
                registry_dirs.add(default_registry)
        checked_now = datetime.now(timezone.utc)
        sdk_active = _sdk_occupancy(directory, registry_dirs, launcher_module,
                                    prior_attempts, prior_paths, checked_now,
                                    {"session_id": session_id})
        _validate_admission(admission, claim, profile, provider, model,
                            checked_now, sdk_active=sdk_active, quota_floor=quota_floor,
                            weekly_quota_floor=weekly_floor)
        launcher = launcher_module.AgentLauncher(Path(registry_dir), work_root)
        work_dir, launch_cwd = session_boot._sdk_start_paths(
            work_root, claim["dispatch_name"], launcher)
        record = {"schema": ATTEMPT_SCHEMA, "session_id": session_id,
                  "claim_id": claim["claim_id"], "dispatch_name": claim["dispatch_name"],
                  "admission_sha256": _digest(admission),
                  "sdk_work_root": str(work_root),
                  "expected_work_dir": str(work_dir), "expected_cwd": str(launch_cwd),
                  "created_at": datetime.now(timezone.utc).isoformat(), "status": "invoked-unknown",
                  "elevated": _is_elevated()}
        with attempt.open("x", encoding="utf-8") as handle:
            json.dump(record, handle, ensure_ascii=False)
            handle.write("\n")
        try:
            result = launcher.start(
                claim["dispatch_name"], provider=provider, model=model,
                effort=effort,
                prompt_file=prompt,
                request=(f"Run exactly one authorized TASKPLAN {claim['role']} task "
                         f"for Ticket Master session {session_id}. Match the current "
                         f"selector result to preflight task reference "
                         f"{admission['task_gate']['task_ref']}; on mismatch report "
                         "and stop without taking another task. Then report and stop."),
                permission_mode=_permission_mode(provider), headless=True,
                extra_metadata={"ticket_master_session_id": session_id,
                                "ticket_master_claim_id": claim["claim_id"],
                                "ticket_master_role": claim["role"],
                                "ticket_master_work_root": str(work_root)},
            )
        except Exception as exc:
            _note_attempt(attempt, status="launcher-raised", error=type(exc).__name__)
            return {"status": "pending-reconcile", "reason": f"launcher raised {type(exc).__name__}"}
        if (getattr(result, "ok", None) is not True
                or getattr(result, "name", None) != claim["dispatch_name"]
                or getattr(result, "already_running", None)):
            _note_attempt(attempt, status="start-not-certified")
            return {"status": "pending-reconcile", "reason": "launcher did not certify a new start"}
        # This is the existing native registry/PID/birth verifier, not a new
        # acceptance rule or an acceptance based on StartResult alone.
        try:
            accepted = session_boot.companion_ack(
                session_id, f"agent-launcher:{claim['dispatch_name']}",
                config=dispatch_config)
        except (ValueError, OSError) as exc:
            _note_attempt(attempt, status="ack-unavailable")
            return {"status": "pending-reconcile", "reason": f"native ACK unavailable: {exc}"}
        _note_attempt(attempt, status="accepted")
        return {"status": "accepted", "claim_id": claim["claim_id"],
                "acceptance_evidence": accepted["acceptance_evidence"]}
    finally:
        global_lock.release()

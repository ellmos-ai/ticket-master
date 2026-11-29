"""Ticket routing schema v2: targets, execution bindings, leases and ledgers.

This module owns the ticket contract but deliberately owns no transport and no
model registry.  System identities are supplied as an evidence-bearing
snapshot; execution selectors are resolved by Clutch's public resolver (or an
injected compatible callable).  The only output intended for ``.SYNC`` is a
small, idempotent ``route_intent`` mapping.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


ROUTING_SCHEMA = 2
DEFAULT_BINDING_TTL_DAYS = 7
TICKET_KINDS = frozenset({"normal", "transfer", "fork"})
TARGET_KINDS = frozenset({"any", "all", "grouped", "exact"})
BINDING_MODES = frozenset({"required", "preferred"})
LEDGER_STATES = frozenset({"pending", "claimed", "done", "blocked"})
_BASE_RE = re.compile(
    r"^(?P<stem>T-(?P<date>\d{8})-(?P<number>\d+)"
    r"(?:_(?P<slug>[A-Za-z0-9][\w-]*))?)(?P<suffixes>(?:\.[^.]+)*)\.txt$"
)
_FIELD_RE = re.compile(r"^(?P<name>[A-Z][A-Z0-9_]*):\s*(?P<value>.*)$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_SELECTOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

logger = logging.getLogger(__name__)


class RoutingContractError(ValueError):
    """A routing contract is invalid or an operation must fail closed."""


class ClaimDeniedError(RoutingContractError):
    """The current host/runner may not acquire the ticket lease."""


class ReceiptConflictError(RoutingContractError):
    """A receipt is incomplete, contradictory or reuses a signature."""


class StaleContentError(RoutingContractError):
    """A compare-and-swap write found the file changed since it was read
    (T-20260903-965930417). Carries the file's CURRENT text so the caller
    can merge instead of guessing or clobbering."""

    def __init__(self, path: Path, current_text: str):
        super().__init__(f"{path} changed since it was read for update")
        self.path = path
        self.current_text = current_text


def _utc(value: datetime | str | None = None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def utc_text(value: datetime | str | None = None) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _json_value(fields: Mapping[str, str], name: str, default: Any) -> Any:
    raw = fields.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RoutingContractError(f"{name} is not valid JSON") from exc


def parse_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        match = _FIELD_RE.match(line.strip())
        if match:
            fields[match.group("name")] = match.group("value").strip()
    return fields


def update_fields(text: str, updates: Mapping[str, Any], *, log: str | None = None) -> str:
    """Replace unique scalar fields and insert missing fields before HISTORY."""
    rendered = {
        key: (_json(value) if isinstance(value, (dict, list, tuple)) else str(value))
        for key, value in updates.items()
    }
    lines = text.splitlines()
    found: set[str] = set()
    for index, line in enumerate(lines):
        match = _FIELD_RE.match(line.strip())
        if match and match.group("name") in rendered:
            name = match.group("name")
            if name in found:
                raise RoutingContractError(f"duplicate metadata field: {name}")
            lines[index] = f"{name}: {rendered[name]}"
            found.add(name)
    missing = [f"{name}: {rendered[name]}" for name in rendered if name not in found]
    if missing:
        insert_at = next(
            (i for i, line in enumerate(lines) if "HISTORY / LOG" in line or "VERLAUF / LOG" in line),
            len(lines),
        )
        lines[insert_at:insert_at] = missing + [""]
    if log:
        insert_at = next(
            (i + 2 for i, line in enumerate(lines) if "HISTORY / LOG" in line or "VERLAUF / LOG" in line),
            len(lines),
        )
        lines.insert(min(insert_at, len(lines)), log)
    return "\n".join(lines).rstrip("\n") + "\n"


@dataclass(frozen=True)
class TicketName:
    filename: str
    stem: str
    date: str
    number: str
    slug: str | None = None
    target: str | None = None
    via: str | None = None
    claim: str | None = None
    legacy_claim: str | None = None

    @property
    def is_v2(self) -> bool:
        return any(value is not None for value in (self.target, self.via, self.claim))

    def render(self, *, target: str | None = None, via: str | None = None,
               claim: str | None = None) -> str:
        target = self.target if target is None else target
        via = self.via if via is None else via
        claim = self.claim if claim is None else claim
        suffix = f".to-{target}" if target else ""
        suffix += f".via-{via}" if via else ""
        suffix += f".claim-{claim}" if claim else ""
        return f"{self.stem}{suffix}.txt"

    def unclaimed(self) -> str:
        if self.is_v2:
            return self.render(claim=None) if self.claim is None else _render_name(
                self.stem, self.target, self.via, None
            )
        if self.legacy_claim:
            return f"{self.stem}.txt"
        return self.filename


def _render_name(stem: str, target: str | None, via: str | None, claim: str | None) -> str:
    suffix = f".to-{target}" if target else ""
    suffix += f".via-{via}" if via else ""
    suffix += f".claim-{claim}" if claim else ""
    return f"{stem}{suffix}.txt"


def parse_ticket_name(filename: str) -> TicketName:
    """Parse v2 axes without reinterpreting any legacy ``.<HOST>`` claim."""
    match = _BASE_RE.fullmatch(filename)
    if match is None:
        raise RoutingContractError(f"invalid ticket filename: {filename}")
    tokens = [token for token in match.group("suffixes").split(".") if token]
    if not tokens:
        return TicketName(filename, match.group("stem"), match.group("date"),
                          match.group("number"), match.group("slug"))
    if not any(token.startswith(("to-", "via-", "claim-")) for token in tokens):
        # Every old suffix, including LAPTOP-WORKSTATION-LG, remains one
        # opaque legacy claim.  It is never split into hosts or targets.
        return TicketName(filename, match.group("stem"), match.group("date"),
                          match.group("number"), match.group("slug"),
                          legacy_claim=".".join(tokens))

    target = via = claim = None
    index = 0
    if index < len(tokens) and tokens[index].startswith("to-"):
        target = tokens[index][3:]
        index += 1
        if not _TOKEN_RE.fullmatch(target):
            raise RoutingContractError("invalid target segment")
    if index < len(tokens) and tokens[index].startswith("via-"):
        via_parts = [tokens[index][4:]]
        index += 1
        while index < len(tokens) and not tokens[index].startswith("claim-"):
            if tokens[index].startswith(("to-", "via-")):
                raise RoutingContractError("duplicate or out-of-order routing segment")
            via_parts.append(tokens[index])
            index += 1
        via = ".".join(via_parts)
        if not _SELECTOR_RE.fullmatch(via):
            raise RoutingContractError("invalid via segment")
    if index < len(tokens) and tokens[index].startswith("claim-"):
        claim = tokens[index][6:]
        index += 1
        if not _TOKEN_RE.fullmatch(claim):
            raise RoutingContractError("invalid claim segment")
    if index != len(tokens) or not any((target, via, claim)):
        raise RoutingContractError("unknown or out-of-order routing segment")
    return TicketName(filename, match.group("stem"), match.group("date"),
                      match.group("number"), match.group("slug"), target, via, claim)


def _resolution_dict(result: Any, requested: str) -> dict[str, Any]:
    data = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    return {
        "requested_selector": requested,
        "canonical_selector": data.get("canonical_selector"),
        "selector_type": data.get("selector_type", "unresolved"),
        "model_selection": data.get("model_selection"),
        "resolved": bool(data.get("resolved")),
        "claimable": bool(data.get("claimable")),
        "runner": data.get("runner"),
        "provider": data.get("provider"),
        "registry_name": data.get("registry_name"),
        "model_id": data.get("model_id"),
        "allowed_runners": list(data.get("allowed_runners", [])),
        "eligible_models": list(data.get("eligible_models", [])),
        "availability": data.get("availability", {}),
        "reason": data.get("reason"),
        "registry_fingerprint": data.get("registry_fingerprint"),
        "resolved_at": data.get("resolved_at"),
    }


def resolve_execution(selector: str, *, runner: str | None = None,
                      resolver: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Consume Clutch's public resolver and preserve loud outage evidence."""
    def unavailable(reason: str) -> dict[str, Any]:
        return {
            "requested_selector": selector,
            "canonical_selector": None,
            "selector_type": "unresolved",
            "model_selection": None,
            "resolved": False,
            "claimable": False,
            "runner": runner,
            "provider": None,
            "registry_name": None,
            "model_id": None,
            "allowed_runners": [],
            "eligible_models": [],
            "availability": {},
            "reason": reason,
            "registry_fingerprint": None,
            "resolved_at": utc_text(),
        }

    # Bound to its own name rather than rebinding the parameter: `... as
    # resolver` left the parameter typed `Callable | None` for the whole
    # function, so every static check reported the call below as a possible
    # call on None. It never was -- the import branch returns on failure, and
    # a resolver that somehow ended up None would be caught by the `except
    # Exception` around the call and reported as `registry-error:TypeError`
    # rather than crashing (both verified empirically, 2026-09-13, once with
    # clutch installed and once with its import blocked). The warning was
    # therefore noise, but recurring noise costs every reviewer the same
    # investigation, so the shape is fixed instead of re-explained.
    resolve = resolver
    if resolve is None:
        try:
            from clutch import resolve_execution_selector as resolve  # type: ignore
        except (ImportError, OSError) as exc:
            reason = f"resolver-import-error:{type(exc).__name__}"
            logger.error(
                "Clutch execution resolver import failed for selector %r: %s: %s",
                selector, type(exc).__name__, exc, exc_info=True,
            )
            return unavailable(reason)
    try:
        result = _resolution_dict(resolve(selector, runner=runner), selector)
    except Exception as exc:  # persist only the type; keep the cause in the local error log
        reason = f"registry-error:{type(exc).__name__}"
        logger.error(
            "Clutch execution resolver failed for selector %r: %s: %s",
            selector, type(exc).__name__, exc, exc_info=True,
        )
        return unavailable(reason)
    if not result.get("resolved"):
        logger.error(
            "Clutch execution binding is unresolved for selector %r: %s",
            selector, result.get("reason") or "reason-not-reported",
        )
    elif runner and not result.get("claimable"):
        logger.error(
            "Clutch execution binding for selector %r is not claimable by runner %r: %s",
            selector, runner, result.get("reason") or "reason-not-reported",
        )
    return result


def _registry_systems(snapshot: Mapping[str, Any]) -> tuple[dict[str, dict[str, Any]], str, str]:
    source = str(snapshot.get("source", "")).strip()
    checked_at = str(snapshot.get("checked_at", "")).strip()
    raw = snapshot.get("systems", {})
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        systems = {str(item.get("id", "")): dict(item) for item in raw}
    elif isinstance(raw, Mapping):
        systems = {str(key): dict(value) for key, value in raw.items()}
    else:
        systems = {}
    if not source or not checked_at or not systems or any(not key for key in systems):
        raise RoutingContractError("system registry snapshot needs source, checked_at and systems")
    lowered = [key.casefold() for key in systems]
    if len(lowered) != len(set(lowered)):
        raise RoutingContractError("duplicate system identifiers in registry snapshot")
    return systems, source, checked_at


def resolve_targets(target_kind: str, *, target: str | None = None,
                    targets: Sequence[str] | None = None,
                    registry_snapshot: Mapping[str, Any]) -> dict[str, Any]:
    if target_kind not in TARGET_KINDS:
        raise RoutingContractError(f"unknown target kind: {target_kind}")
    systems, source, checked_at = _registry_systems(registry_snapshot)
    canonical = {key.casefold(): key for key in systems}
    if target_kind == "any":
        selected: list[str] = []
    elif target_kind == "all":
        selected = sorted(key for key, value in systems.items() if value.get("active", True))
    elif target_kind == "exact":
        if not target or target.casefold() not in canonical:
            raise RoutingContractError(f"unknown exact target: {target}")
        selected = [canonical[target.casefold()]]
    else:
        requested = list(targets or [])
        if not requested:
            raise RoutingContractError("grouped target requires an explicit target set")
        unknown = [item for item in requested if item.casefold() not in canonical]
        if unknown:
            raise RoutingContractError(f"unknown grouped targets: {', '.join(unknown)}")
        selected = sorted({canonical[item.casefold()] for item in requested})
    if target_kind != "any" and not selected:
        raise RoutingContractError("target snapshot resolved to an empty set")
    safe_keys = ("slot", "hostname", "host", "active", "capabilities", "runners")
    details = {
        key: {field: systems[key][field] for field in safe_keys if field in systems[key]}
        for key in selected
    }
    return {
        "kind": target_kind,
        "systems": selected,
        "details": details,
        "source": source,
        "checked_at": checked_at,
        "fingerprint": "sha256:" + hashlib.sha256(_json({
            "systems": details,
            "source": source,
            "checked_at": checked_at,
        }).encode("utf-8")).hexdigest(),
    }


def normalize_alias(ticket_stem: str, aliases: Sequence[str], *,
                    registry_snapshot: Mapping[str, Any],
                    resolver: Callable[..., Any] | None = None) -> tuple[str, dict[str, Any] | None]:
    """Normalize user-facing suffix aliases using registry evidence only."""
    if not aliases:
        return f"{ticket_stem}.txt", None
    systems, _source, _checked = _registry_systems(registry_snapshot)
    system_names = {name.casefold(): name for name in systems}
    parts = [part.lstrip(".") for part in aliases if part.lstrip(".")]
    first = parts[0]
    target: str | None = None
    via_parts = parts
    if first in {"all", "grouped"}:
        target = first
        via_parts = parts[1:]
    elif first.casefold() in system_names:
        target = system_names[first.casefold()]
        via_parts = parts[1:]
    via = None
    note = None
    if via_parts:
        requested = ".".join(via_parts)
        note = resolve_execution(requested, resolver=resolver)
        via = note.get("canonical_selector") or requested
    return _render_name(ticket_stem, target, via, None), note


@dataclass(frozen=True)
class ContractView:
    path: Path
    name: TicketName
    text: str
    fields: Mapping[str, str]
    ticket_id: str
    ticket_kind: str
    target_kind: str
    target_systems: tuple[str, ...]
    ledger: tuple[Mapping[str, Any], ...]
    execution_matrix: Mapping[str, Any]
    resolution: Mapping[str, Any]
    binding_mode: str
    binding_expires_at: str | None

    @property
    def claimed_host(self) -> str | None:
        return self.name.claim or self.fields.get("CLAIMED_BY_HOST") or None


def load_contract(path: Path | str) -> ContractView:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    fields = parse_fields(text)
    name = parse_ticket_name(path.name)
    schema = fields.get("ROUTING_SCHEMA")
    if schema != str(ROUTING_SCHEMA):
        raise RoutingContractError("ticket is not routing schema 2")
    ledger = _json_value(fields, "SYSTEM_LEDGER", [])
    # T-20260902-792359826 Nebenbefund: a row with a non-object "receipt"
    # (e.g. a bare string) used to pass this check and crash contract_errors()
    # downstream several fields later ('str' object has no attribute 'get').
    # Reject it here, at the single choke point every caller (contract_errors,
    # record_receipt, ...) already goes through -- reported, not thrown.
    if not isinstance(ledger, list) or not all(
        isinstance(row, dict) and (row.get("receipt") is None or isinstance(row["receipt"], dict))
        for row in ledger
    ):
        raise RoutingContractError("SYSTEM_LEDGER must be a JSON row list with object receipts")
    matrix = _json_value(fields, "EXECUTION_MATRIX", {})
    resolution = _json_value(fields, "RESOLUTION_NOTE", {})
    return ContractView(
        path=path,
        name=name,
        text=text,
        fields=fields,
        ticket_id=fields.get("ID", name.stem),
        ticket_kind=fields.get("TICKET_KIND", "normal"),
        target_kind=fields.get("TARGET_KIND", "any"),
        target_systems=tuple(_json_value(fields, "TARGET_SYSTEMS", [])),
        ledger=tuple(ledger),
        execution_matrix=matrix if isinstance(matrix, dict) else {},
        resolution=resolution if isinstance(resolution, dict) else {},
        binding_mode=fields.get("BINDING_MODE", "required"),
        binding_expires_at=fields.get("BINDING_EXPIRES_AT") or None,
    )


def contract_errors(path: Path | str, *, now: datetime | str | None = None) -> list[str]:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        fields = parse_fields(text)
        name = parse_ticket_name(path.name)
    except (OSError, UnicodeError, RoutingContractError) as exc:
        return [str(exc)]
    schema = fields.get("ROUTING_SCHEMA")
    if schema != str(ROUTING_SCHEMA):
        return ["v2 filename requires ROUTING_SCHEMA: 2"] if name.is_v2 else []
    try:
        view = load_contract(path)
    except RoutingContractError as exc:
        return [str(exc)]
    errors: list[str] = []
    if view.ticket_kind not in TICKET_KINDS:
        errors.append("invalid TICKET_KIND")
    if view.target_kind not in TARGET_KINDS:
        errors.append("invalid TARGET_KIND")
    expected_target = None if view.target_kind == "any" else (
        view.target_kind if view.target_kind in {"all", "grouped"} else
        (view.target_systems[0] if len(view.target_systems) == 1 else None)
    )
    if name.target != expected_target:
        errors.append("filename target and TARGET_KIND/TARGET_SYSTEMS disagree")
    selector = view.fields.get("MODEL_SELECTOR") or None
    if name.via != selector:
        errors.append("filename via selector and MODEL_SELECTOR disagree")
    metadata_claim = view.fields.get("CLAIMED_BY_HOST") or None
    if name.claim != metadata_claim:
        errors.append("filename claim and CLAIMED_BY_HOST disagree")
    if view.binding_mode not in BINDING_MODES:
        errors.append("invalid BINDING_MODE")
    if view.ticket_kind in {"transfer", "fork"}:
        for field in ("PRIMARY_TICKET", "ORIGINAL_OWNER", "RECEIPT_TO"):
            if not view.fields.get(field):
                errors.append(f"missing {field}")
        if view.fields.get("PRIMARY_TICKET") and not re.fullmatch(
            r"T-\d{8}-\d+", view.fields["PRIMARY_TICKET"]
        ):
            errors.append("invalid PRIMARY_TICKET reference")
    systems = list(view.target_systems)
    if view.target_kind != "any" and (not systems or len(systems) != len(set(systems))):
        errors.append("TARGET_SYSTEMS must be non-empty and unique")
    ledger_systems = [str(row.get("system", "")) for row in view.ledger]
    if view.target_kind == "any":
        # ``any`` starts without a fixed target. The first successful claim
        # materialises exactly one execution row, so a systemless
        # ``.via-...`` contract can use the same receipt/completion path as a
        # targeted contract without pretending that a target was known at
        # creation time.
        if len(ledger_systems) > 1 or any(not system for system in ledger_systems):
            errors.append("TARGET_KIND any permits at most one materialized ledger row")
    elif ledger_systems != systems:
        errors.append("SYSTEM_LEDGER must contain exactly one ordered row per target")
    details = _json_value(view.fields, "TARGET_SYSTEM_DETAILS", {})
    if not isinstance(details, dict) or set(details) != set(systems):
        errors.append("TARGET_SYSTEM_DETAILS must match the fixed target snapshot")
    for field in (
        "TARGET_SNAPSHOT_AT", "TARGET_REGISTRY_CHECKED_AT",
        "TARGET_SNAPSHOT_SOURCE", "TARGET_SNAPSHOT_FINGERPRINT",
    ):
        if not view.fields.get(field):
            errors.append(f"missing {field}")
    for field in ("TARGET_SNAPSHOT_AT", "TARGET_REGISTRY_CHECKED_AT"):
        if view.fields.get(field):
            try:
                _utc(view.fields[field])
            except (TypeError, ValueError):
                errors.append(f"invalid {field}")
    signatures = [row.get("receipt", {}).get("signature") for row in view.ledger if row.get("receipt")]
    if any(not signature for signature in signatures) or len(signatures) != len(set(signatures)):
        errors.append("receipt signatures are missing or duplicated")
    if any(row.get("status") not in LEDGER_STATES for row in view.ledger):
        errors.append("invalid SYSTEM_LEDGER state")
    claimed_rows = [row for row in view.ledger if row.get("status") == "claimed"]
    if name.claim:
        claimed_row = next((row for row in claimed_rows if row.get("system") == name.claim), None)
        if view.target_kind != "any" and name.claim not in systems:
            errors.append("claimed host is outside the target snapshot")
        if claimed_row is None:
            errors.append("claimed host lacks a claimed ledger row")
    elif claimed_rows:
        errors.append("ledger contains a claimed row without a filename claim")
    for row in view.ledger:
        if row.get("status") in {"done", "blocked"}:
            receipt = row.get("receipt") or {}
            missing = [field for field in _RECEIPT_FIELDS if not receipt.get(field)]
            if missing:
                errors.append(f"{row.get('system')} receipt lacks actual execution evidence")
    if name.via == "mixed" and set(view.execution_matrix) != set(systems):
        errors.append("via-mixed requires one EXECUTION_MATRIX entry per target")
    if name.via and not view.resolution.get("resolved"):
        reason = view.resolution.get("reason") or "reason-not-recorded"
        errors.append(f"execution binding is unresolved ({reason})")
    if name.via:
        if not view.resolution.get("registry_fingerprint"):
            errors.append("execution resolution lacks registry fingerprint")
        if not view.resolution.get("resolved_at"):
            errors.append("execution resolution lacks resolved_at")
    if path.parent.name == "SOLVED" and not completion_ready(view):
        errors.append("SOLVED is forbidden before every required ledger row is done")
    if (view.binding_expires_at and view.binding_expires_at != "never" and name.via
            and not name.claim
            and _utc(view.binding_expires_at) <= _utc(now)):
        errors.append("expired binding still has a physical via segment")
    return errors


def completion_ready(view: ContractView) -> bool:
    return bool(view.ledger) and all(row.get("status") == "done" for row in view.ledger)


def binding_expires(created_at: datetime | str, ttl: int | str | None = None) -> str:
    if ttl == "never":
        return "never"
    days = DEFAULT_BINDING_TTL_DAYS if ttl is None else int(ttl)
    if days <= 0:
        raise RoutingContractError("binding TTL days must be positive or 'never'")
    return utc_text(_utc(created_at) + timedelta(days=days))


def contract_metadata(*, ticket_kind: str, target_snapshot: Mapping[str, Any],
                      primary_ticket: str, original_owner: str, receipt_to: str,
                      via: str | None = None, binding_mode: str = "required",
                      binding_ttl: int | str | None = None,
                      resolver: Callable[..., Any] | None = None,
                      execution_matrix: Mapping[str, Any] | None = None,
                      created_at: datetime | str | None = None) -> dict[str, Any]:
    """Build the v2 contract fields for one ticket.

    T-20260913-413869403: this used to take a required keyword-only
    ``ticket_id`` that the body never read -- counted, exactly one occurrence
    in the whole function, the signature itself. A REQUIRED parameter makes a
    promise: every reader assumes the ticket's ID ends up in the metadata. It
    did not. That is the same shape as a field nobody reads
    (T-20260830-938608207: the claim lease existed but no write path checked
    it), one level up in the API.

    Not "used" instead of removed, deliberately: the ID already lives in the
    ticket's ``ID:`` field and in the filename, and
    ``canonical_contract_name(ticket_id, metadata)`` takes it separately for
    exactly that reason. Putting it in here as well would be a third home for
    one truth.

    Measured before cutting (2026-09-13): one caller in the repo
    (``ticket_writer.create_routed_ticket``), no re-export through
    ``ticket_mover``/``lib/__init__``, no ``__all__`` listing it, no consumer
    anywhere under ``.MODULES``, and the package is not pip-installed on this
    host. A caller that did pass it gets an immediate, clearly-attributed
    ``TypeError`` -- keyword-only arguments fail loudly, never silently.
    """
    if ticket_kind not in TICKET_KINDS:
        raise RoutingContractError(f"unknown ticket kind: {ticket_kind}")
    if binding_mode not in BINDING_MODES:
        raise RoutingContractError(f"unknown binding mode: {binding_mode}")
    created = utc_text(created_at)
    systems = list(target_snapshot["systems"])
    kind = str(target_snapshot["kind"])
    matrix = {key: dict(value) for key, value in (execution_matrix or {}).items()}
    if via == "mixed" and set(matrix) != set(systems):
        raise RoutingContractError("via-mixed requires one matrix entry per target")
    resolution: dict[str, Any] = {}
    selector = None
    state = "unbound"
    expires_at = ""
    executor = "any"
    model_selection = "self"
    if via:
        if via == "mixed":
            for system, row in matrix.items():
                requested = row.get("selector")
                if not requested:
                    raise RoutingContractError(f"execution matrix entry lacks selector: {system}")
                note = resolve_execution(requested, resolver=resolver)
                row["selector"] = note.get("canonical_selector") or requested
                row["resolution"] = note
            resolution = {
                "requested_selector": "mixed",
                "canonical_selector": "mixed",
                "selector_type": "matrix",
                "model_selection": "mixed",
                "resolved": all(row["resolution"].get("resolved") for row in matrix.values()),
                "claimable": all(row["resolution"].get("claimable") for row in matrix.values()),
                "registry_fingerprint": sorted({
                    row["resolution"].get("registry_fingerprint") for row in matrix.values()
                    if row["resolution"].get("registry_fingerprint")
                }),
                "resolved_at": created,
            }
        else:
            resolution = resolve_execution(via, resolver=resolver)

        # D-20260902-001 Option C (T-20260902-404302359): two required
        # bindings shipped with the resolver's own availability left at
        # host_ready=account_accessible=None -- unproven, not confirmed --
        # and sat unusable in BLOCKED until a human noticed. A required
        # binding must be backed by the resolver explicitly saying both are
        # true; short of that it ships unbound rather than as a "required"
        # contract nothing has actually confirmed can run. Does not cover
        # "mixed" (its resolution carries no per-run availability at all --
        # a different structure, a separate decision) or "preferred"
        # (soft bindings already have their own fallback-reason path).
        availability = resolution.get("availability") or {}
        ungrounded_required = (
            via != "mixed" and binding_mode == "required"
            and resolution.get("resolved")  # a genuinely unresolved selector
            # is a different, pre-existing failure mode (state="unresolved",
            # already reported loudly by contract_errors()) -- this rule
            # targets only the case that actually broke: fully resolved,
            # fully claimable, but never confirmed runnable.
            and not (availability.get("host_ready") is True
                      and availability.get("account_accessible") is True)
        )
        if ungrounded_required:
            logger.error(
                "Refusing required binding for selector %r: host_ready/account_accessible "
                "not confirmed true (availability=%r). Delivering unbound instead.",
                via, availability,
            )
            resolution = {}
        else:
            selector = resolution.get("canonical_selector") or via
            state = "active" if resolution.get("resolved") else "unresolved"
            expires_at = binding_expires(created, binding_ttl)
            executor = "mixed" if via == "mixed" else resolution.get("runner") or "any"
            model_selection = (
                resolution.get("model_selection") or resolution.get("selector_type") or "unresolved"
            )
    return {
        "ROUTING_SCHEMA": ROUTING_SCHEMA,
        "TICKET_KIND": ticket_kind,
        "TARGET_KIND": kind,
        "TARGET_SYSTEMS": systems,
        "TARGET_SYSTEM_DETAILS": target_snapshot.get("details", {}),
        "TARGET_SNAPSHOT_AT": created,
        "TARGET_REGISTRY_CHECKED_AT": target_snapshot["checked_at"],
        "TARGET_SNAPSHOT_SOURCE": target_snapshot["source"],
        "TARGET_SNAPSHOT_FINGERPRINT": target_snapshot["fingerprint"],
        "PRIMARY_TICKET": primary_ticket,
        "ORIGINAL_OWNER": original_owner,
        "RECEIPT_TO": receipt_to,
        "EXECUTOR": executor,
        "MODEL_SELECTION": model_selection,
        "MODEL_SELECTOR": selector or "",
        "BINDING_MODE": binding_mode,
        "BINDING_EXPIRES_AT": expires_at,
        "BINDING_STATE": state,
        "RESOLUTION_NOTE": resolution,
        "EXECUTION_MATRIX": matrix,
        "CLAIMED_BY_HOST": "",
        "CLAIMED_BY_ACTOR": "",
        "CLAIMED_AT": "",
        "CLAIM_LEASE_UNTIL": "",
        "SYSTEM_LEDGER": [
            {"system": system, "status": "pending", "actor": None, "claimed_at": None,
             "receipt": None, "variant": matrix.get(system, {}).get("variant")}
            for system in systems
        ],
    }


def canonical_contract_name(ticket_id: str, metadata: Mapping[str, Any], *, claim: str | None = None) -> str:
    kind = metadata["TARGET_KIND"]
    systems = list(metadata.get("TARGET_SYSTEMS", []))
    target = None if kind == "any" else kind if kind in {"all", "grouped"} else systems[0]
    via = metadata.get("MODEL_SELECTOR") or None
    return _render_name(ticket_id, target, via, claim)


def _require_verified_queue(path: Path | str) -> None:
    """Refuse to write a ticket that does not live in a verified queue (review of ticket-master#54).

    Every contract writer (record_receipt, release_contract, complete_contract, normalize_expired_binding,
    refresh_resolution), ticket_freigabe and status_drift_fixer end in the three write functions below, so the
    check sits there once and runs BEFORE anything is written: no rewrite, no half state, no stray temp file.
    Imported late because ticket_writer imports this module.
    """
    try:
        from .ticket_writer import require_ticket_in_verified_queue
    except ImportError:
        from ticket_writer import require_ticket_in_verified_queue
    require_ticket_in_verified_queue(path)


def _atomic_rewrite(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    _require_verified_queue(path)
    fd, raw_tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(raw_tmp)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _rewrite_then_move(path: Path, text: str, dest_dir: Path | str, new_name: str) -> Path:
    """Rewrite `path` and rename/move it as ONE step: both happen or neither does.

    Writing the new fields first and renaming afterwards left name and content
    disagreeing whenever the rename was refused (duplicate ID, target name taken;
    T-20261129-362471682). So: (1) dry-run the move, which runs every gate a refusal
    can come from, BEFORE a byte is written; (2) if the real move still fails (a race
    after the preflight), take back OUR write, and only ours: the original bytes go back
    only while the source still holds exactly what we wrote (a foreign writer's change,
    the very reason move_ticket aborts with "source changed during move", is never
    overwritten) and the planned target does not already carry it (a failed source.unlink()
    after a completed copy must not turn the source back into a conflicting claim).

    INVARIANT (T-20261129-829897821): move_ticket pulls a drifted STATUS forward when the
    folder changes, so the target may hold bytes other than `text`. The guard above compares
    the target with `text`, so it only recognises "our" completed copy when move_ticket does
    NOT transform. Callers must therefore pass text whose STATUS already names the
    destination (complete_contract writes `STATUS: SOLVED` before moving to SOLVED) or stay
    in their folder (release/claim); then the transform is a no-op. A caller that breaks this
    and then suffers a failed unlink would get the original bytes restored into the source
    next to a completed target. Chosen over comparing against the transformed bytes because
    that would need move_ticket's rewrite result here (a second copy of its logic); the
    invariant is cheap to keep and covered by test_rewrite_then_move_keeps_status_invariant.

    FAIL CLOSED (T-20261129-715321264): the invariant is enforced, not trusted. The same
    `_pull_status_forward` that move_ticket applies is run on `text` first; if it would still
    change anything, RoutingContractError is raised before a byte is written or moved.
    """
    try:
        from .ticket_mover import _lifecycle_dest_cluster, _pull_status_forward, move_ticket
    except ImportError:
        from ticket_mover import _lifecycle_dest_cluster, _pull_status_forward, move_ticket

    planned = move_ticket(path, dest_dir, new_name=new_name, dry_run=True)
    original = path.read_bytes()
    written = text.encode("utf-8")
    pull_cluster = _lifecycle_dest_cluster(path, planned.parent)
    if (pull_cluster is not None and planned.parent.resolve() != path.parent.resolve()
            and _pull_status_forward(written, pull_cluster)[0] != written):
        raise RoutingContractError(
            f"refusing to move {path.name} to {planned.parent.name}: its STATUS does not "
            f"name the destination cluster {pull_cluster!r}; nothing was written or moved")
    _atomic_write_bytes(path, written)
    try:
        return move_ticket(path, dest_dir, new_name=new_name)
    except BaseException:
        if (path.is_file() and path.read_bytes() == written
                and not (planned.is_file() and planned.read_bytes() == written)):
            _atomic_write_bytes(path, original)
        raise


def content_hash(text: str) -> str:
    """Same "sha256:<hex>" format already used for fingerprints/idempotency
    keys elsewhere in this module."""
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_for_update(path: Path | str) -> tuple[str, str]:
    """Read a ticket file for a later compare-and-swap write. Returns
    (text, hash) -- hold the hash, transform the text, then pass both to
    atomic_rewrite_if_unchanged() (T-20260903-965930417)."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    return text, content_hash(text)


def atomic_rewrite_if_unchanged(path: Path | str, new_text: str, expected_hash: str) -> None:
    """Compare-and-swap write: rewrites `path` only if its content still
    hashes to `expected_hash` (from a prior read_for_update()). Otherwise
    raises StaleContentError with the current content, instead of silently
    clobbering a write that landed in the gap between read and write
    (T-20260903-965930417 -- a shared, lock-free ticket tree with no
    protection for exactly this read-modify-write window).

    Content hash, not mtime: on this OneDrive-synced tree mtime is not a
    reliable witness. Sync can touch a file without its content changing,
    and (documented, T-20260903-592302105) can also redirect a write into a
    conflict copy while leaving the canonical file at its OLD mtime AND old
    content -- an mtime check would have reported "unchanged" right there.
    """
    path = Path(path)
    _require_verified_queue(path)  # before the read, so a shadow queue is refused rather than "stale"
    current_text = path.read_text(encoding="utf-8")
    if content_hash(current_text) != expected_hash:
        raise StaleContentError(path, current_text)
    _atomic_rewrite(path, new_text)


def _exclusive_rewrite_move(source: Path, target: Path, text: str) -> Path:
    """Create transformed target exclusively, verify, then remove source."""
    _require_verified_queue(source)
    original = source.read_bytes()
    data = text.encode("utf-8")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(target), flags, 0o644)
    except FileExistsError as exc:
        raise RoutingContractError(f"normalization target already exists: {target}") from exc
    complete = False
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if target.read_bytes() != data:
            raise RoutingContractError("normalization readback failed")
        if source.read_bytes() != original:
            raise RoutingContractError("source changed during normalization")
        complete = True
    finally:
        if not complete and target.exists():
            target.unlink()
    source.unlink()
    return target


def _ledger_rows(view: ContractView) -> list[dict[str, Any]]:
    return [dict(row) for row in view.ledger]


def _binding_for_host(view: ContractView, host: str) -> tuple[str | None, Mapping[str, Any]]:
    if view.fields.get("MODEL_SELECTOR") == "mixed":
        row = view.execution_matrix.get(host, {})
        return row.get("selector"), row.get("resolution", {})
    return view.fields.get("MODEL_SELECTOR") or None, view.resolution


def _binding_claimable(view: ContractView, host: str, runner: str | None,
                       resolver: Callable[..., Any] | None) -> tuple[bool, dict[str, Any]]:
    selector, previous = _binding_for_host(view, host)
    if not selector:
        return True, dict(previous)
    note = resolve_execution(selector, runner=runner, resolver=resolver)
    if view.binding_mode == "preferred":
        # The preferred selector must itself exist, but a different actual
        # runner may take over when the receipt records a fallback reason.
        baseline = resolve_execution(selector, resolver=resolver)
        return bool(baseline.get("resolved")), baseline
    if not note.get("resolved"):
        return False, note
    allowed = note.get("allowed_runners", [])
    if runner and allowed and runner not in allowed:
        return False, note
    if view.binding_mode == "required" and not note.get("claimable"):
        return False, note
    return True, note


def claim_contract(path: Path | str, *, host: str, actor: str, runner: str | None = None,
                   resolver: Callable[..., Any] | None = None,
                   now: datetime | str | None = None, lease_seconds: int = 3600,
                   dry_run: bool = False) -> Path:
    """Acquire a v2 write lease after target, binding and ledger checks.

    With ``dry_run=True`` every read-only gate still runs (contract validity,
    no active claim, the target ledger row is pending, and -- for a non-expired
    binding -- that the execution binding is claimable) plus the queue and
    collision checks of ``move_ticket(dry_run=True)``. The final path the claim
    WOULD take (without the ``.via`` segment of an expired binding) is then
    returned without renaming the file or touching the ledger, so callers can
    preview a claim fail-closed.
    """
    try:
        from .ticket_mover import move_ticket
    except ImportError:
        from ticket_mover import move_ticket

    path = Path(path)
    view = load_contract(path)
    validation = [
        error for error in contract_errors(path, now=now)
        if error != "expired binding still has a physical via segment"
    ]
    if validation:
        raise ClaimDeniedError("invalid routing contract: " + "; ".join(validation))
    if view.name.claim or view.fields.get("CLAIMED_BY_HOST"):
        raise ClaimDeniedError("ticket already has an active claim")
    rows = _ledger_rows(view)
    row = next((item for item in rows if item.get("system") == host), None)
    if view.target_kind != "any" and row is None:
        raise ClaimDeniedError("host is outside the target snapshot")
    if view.target_kind == "any" and row is None:
        if not rows:
            row = {
                "system": host, "status": "pending", "actor": None,
                "claimed_at": None, "receipt": None, "variant": None,
            }
            rows.append(row)
        elif len(rows) == 1 and rows[0].get("status") == "pending" and not rows[0].get("receipt"):
            # A released, evidence-free attempt may be picked up elsewhere;
            # ``any`` never becomes a hidden persistent target binding.
            rows[0].update(system=host, actor=None, claimed_at=None)
            row = rows[0]
        else:
            raise ClaimDeniedError("any-target contract has no open execution row")
    if row is not None and row.get("status") != "pending":
        raise ClaimDeniedError(f"target ledger state is {row.get('status')}, not pending")

    instant = _utc(now)
    expired = bool(view.binding_expires_at and view.binding_expires_at != "never"
                   and _utc(view.binding_expires_at) <= instant)
    active_claim_name = _render_name(view.name.stem, view.name.target, view.name.via, host)
    if dry_run:
        if not expired:
            allowed, note = _binding_claimable(view, host, runner, resolver)
            if not allowed:
                raise ClaimDeniedError(note.get("reason") or "execution binding is not claimable")
        # Same queue, lifecycle and collision gates as the real rename. An
        # expired binding loses its ``.via`` segment in the real claim, so the
        # preview reports (and collision-checks) that final name as well.
        preview = move_ticket(path, path.parent, new_name=active_claim_name, dry_run=True)
        if expired:
            final_name = _render_name(view.name.stem, view.name.target, None, host)
            if final_name != active_claim_name:
                preview = move_ticket(path, path.parent, new_name=final_name, dry_run=True)
        return preview
    if expired:
        # The second rename (dropping the expired .via) must not be refused AFTER the claim is written.
        final_name = _render_name(view.name.stem, view.name.target, None, host)
        if final_name != active_claim_name:  # no .via to drop: there is no second rename
            move_ticket(path, path.parent, dry_run=True, new_name=final_name)
    claimed = move_ticket(path, path.parent, new_name=active_claim_name)
    view = load_contract(claimed)

    selector = view.fields.get("MODEL_SELECTOR") or None
    former: list[Any] = _json_value(view.fields, "FORMER_BINDINGS", [])
    if expired:
        former.append({"selector": selector, "expired_at": utc_text(instant),
                       "resolution": dict(view.resolution)})
        selector = None
        note: dict[str, Any] = {}
        allowed = True
    else:
        allowed, note = _binding_claimable(view, host, runner, resolver)
    if not allowed:
        # Keep the acquired claim fail-closed only long enough to restore the
        # original name. No contract content was changed yet.
        move_ticket(claimed, claimed.parent, new_name=view.name.unclaimed())
        raise ClaimDeniedError(note.get("reason") or "execution binding is not claimable")

    for item in rows:
        if item.get("system") == host:
            item.update(status="claimed", actor=actor, claimed_at=utc_text(instant))
    lease_until = utc_text(instant + timedelta(seconds=lease_seconds))
    updates: dict[str, Any] = {
        "MODEL_SELECTOR": selector or "",
        "BINDING_STATE": "expired-unbound" if expired else ("active" if selector else "unbound"),
        "RESOLUTION_NOTE": note,
        "FORMER_BINDINGS": former,
        "CLAIMED_BY_HOST": host,
        "CLAIMED_BY_ACTOR": actor,
        "CLAIMED_AT": utc_text(instant),
        "CLAIM_LEASE_UNTIL": lease_until,
        "SYSTEM_LEDGER": rows,
    }
    log = f"{utc_text(instant)}  Claim acquired by {actor} on {host}."
    _atomic_rewrite(claimed, update_fields(view.text, updates, log=log))
    if expired:
        final_name = _render_name(view.name.stem, view.name.target, None, host)
        if final_name != claimed.name:  # an already via-less name needs no second rename
            claimed = move_ticket(claimed, claimed.parent, new_name=final_name)
    return claimed


def release_contract(path: Path | str, *, host: str,
                     now: datetime | str | None = None) -> Path:
    """Release only the temporary claim; persistent target/via axes survive.

    Atomic: if the unclaimed name cannot be taken (duplicate ID, name occupied) nothing
    is written and the error propagates, so a retry sees the ticket exactly as it was.
    """
    path = Path(path)
    view = load_contract(path)
    if view.name.claim != host or view.fields.get("CLAIMED_BY_HOST") != host:
        raise ClaimDeniedError("only the current claimed host may release")
    rows = _ledger_rows(view)
    for row in rows:
        if row.get("system") == host and row.get("status") == "claimed":
            row.update(status="pending", actor=None, claimed_at=None)
    updates = {
        "CLAIMED_BY_HOST": "", "CLAIMED_BY_ACTOR": "", "CLAIMED_AT": "",
        "CLAIM_LEASE_UNTIL": "", "SYSTEM_LEDGER": rows,
    }
    return _rewrite_then_move(
        path,
        update_fields(view.text, updates, log=f"{utc_text(now)}  Claim released by {host}."),
        path.parent,
        _render_name(view.name.stem, view.name.target,
                     view.fields.get("MODEL_SELECTOR") or None, None),
    )


def recover_expired_claim(path: Path | str, *, now: datetime | str | None = None) -> Path:
    """Recover a crashed claim only after its absolute lease has expired."""
    view = load_contract(path)
    lease = view.fields.get("CLAIM_LEASE_UNTIL")
    if not view.name.claim or not lease or _utc(lease) > _utc(now):
        raise ClaimDeniedError("claim lease is not expired")
    return release_contract(path, host=view.name.claim, now=now)


def normalize_expired_binding(path: Path | str, *,
                              now: datetime | str | None = None) -> Path:
    """Proactively remove an expired via axis without changing any other axis."""
    path = Path(path)
    view = load_contract(path)
    if view.name.claim or view.fields.get("CLAIMED_BY_HOST"):
        raise ClaimDeniedError("an active claim keeps its binding stable")
    expiry = view.binding_expires_at
    if not view.name.via or not expiry or expiry == "never" or _utc(expiry) > _utc(now):
        return path
    former: list[Any] = _json_value(view.fields, "FORMER_BINDINGS", [])
    former.append({
        "selector": view.fields.get("MODEL_SELECTOR"),
        "expired_at": utc_text(now),
        "resolution": dict(view.resolution),
    })
    text = update_fields(view.text, {
        "MODEL_SELECTOR": "",
        "BINDING_STATE": "expired-unbound",
        "RESOLUTION_NOTE": {},
        "FORMER_BINDINGS": former,
    }, log=f"{utc_text(now)}  Expired execution binding normalized proactively.")
    target = path.with_name(_render_name(view.name.stem, view.name.target, None, None))
    return _exclusive_rewrite_move(path, target, text)


_RECEIPT_FIELDS = (
    "signature", "status", "executed_by", "actual_provider", "actual_model",
    "occurred_at", "evidence",
)


def _require_live_claim(view: ContractView, host: str, *, denial: str,
                        now: datetime | str | None = None) -> None:
    """Gate a write that acts under a claim: right host AND running lease.

    T-20260830-938608207, stage 1 of the seal concept (user decision
    D-20260906-008/E02 of 2026-09-11: the time lease ships on its own, the
    content hash of stage 2 is explicitly NOT commissioned).

    CLAIM_LEASE_UNTIL has existed since routing v2, but nothing ever read it
    on a write path: ``record_receipt`` and ``complete_contract`` only asked
    *who* holds the claim, never *whether it is still running*. A session
    that died hours ago -- token abort, crash, a run that simply stopped --
    kept the right to write half a completion into the ledger.
    ``recover_expired_claim`` could clean such a claim up, but it is a
    janitor someone has to call, not a gate. That made the lease a note.

    Fail-closed on a missing or unreadable lease, not just an expired one:
    ``claim_contract`` always writes one, so a claim without a lease is a
    hand-edited contract, not a legitimate state. Measured against the live
    queue on 2026-09-13 before choosing this: 18 v2 contracts, 2 of them
    claimed, both already in SOLVED and both with an expired lease, none
    claimed-without-lease -- so the strict reading breaks no standing work.

    The boundary is ``<=``, mirroring ``recover_expired_claim``'s ``>``:
    at the instant writing stops being allowed, recovery starts being
    allowed. No gap, no overlap.

    ``release_contract`` is deliberately NOT gated -- an expired holder must
    stay able to hand its claim back (``recover_expired_claim`` releases
    through it), and releasing takes nothing away from anyone.
    """
    if view.name.claim != host or view.fields.get("CLAIMED_BY_HOST") != host:
        raise ClaimDeniedError(denial)
    lease = (view.fields.get("CLAIM_LEASE_UNTIL") or "").strip()
    if not lease:
        raise ClaimDeniedError(
            "claim carries no lease; re-acquire it via claim_contract before writing")
    try:
        expiry = _utc(lease)
    except ValueError:
        raise ClaimDeniedError(f"claim lease is unreadable: {lease!r}") from None
    if expiry <= _utc(now):
        raise ClaimDeniedError(
            f"claim lease expired at {lease}; release it via recover_expired_claim() "
            "and re-acquire the claim before writing")


def record_receipt(path: Path | str, *, host: str, receipt: Mapping[str, Any],
                   now: datetime | str | None = None) -> bool:
    """Idempotently reconcile one transport receipt into the domain ledger."""
    path = Path(path)
    view = load_contract(path)
    _require_live_claim(
        view, host, now=now,
        denial="receipt reconciliation requires the matching claim")
    missing = [field for field in _RECEIPT_FIELDS if not receipt.get(field)]
    if missing:
        raise ReceiptConflictError(f"receipt is missing: {', '.join(missing)}")
    if receipt["status"] not in {"done", "blocked"}:
        raise ReceiptConflictError("transport state is not a domain ledger state")
    rows = _ledger_rows(view)
    signature = receipt["signature"]
    for row in rows:
        existing = row.get("receipt")
        if existing and existing.get("signature") == signature:
            if row.get("system") == host and dict(existing) == dict(receipt):
                return False
            raise ReceiptConflictError("receipt signature already belongs to another payload")
    row = next((item for item in rows if item.get("system") == host), None)
    if row is None or row.get("status") != "claimed":
        raise ReceiptConflictError("target ledger row is not claimed")
    selector, note = _binding_for_host(view, host)
    if selector and view.binding_mode == "required":
        expected_runner = note.get("runner")
        allowed = note.get("allowed_runners", [])
        if expected_runner and receipt["executed_by"] != expected_runner:
            raise ReceiptConflictError("required runner does not match actual execution")
        if allowed and receipt["executed_by"] not in allowed:
            raise ReceiptConflictError("actual runner is outside the required binding")
        expected_models = {value for value in (note.get("model_id"), note.get("registry_name")) if value}
        if expected_models and receipt["actual_model"] not in expected_models:
            raise ReceiptConflictError("required exact model does not match actual execution")
    if selector and view.binding_mode == "preferred" and not receipt.get("fallback_reason"):
        expected = note.get("runner")
        if expected and receipt["executed_by"] != expected:
            raise ReceiptConflictError("preferred fallback requires a reason")
    row.update(status=receipt["status"], actor=receipt["executed_by"], receipt=dict(receipt))
    _atomic_rewrite(path, update_fields(
        view.text, {"SYSTEM_LEDGER": rows},
        log=f"{utc_text(now)}  Receipt {signature} reconciled for {host}."
    ))
    return True


def complete_contract(path: Path | str, *, host: str, solved_dir: Path | str,
                      now: datetime | str | None = None) -> Path:
    """Move to SOLVED only under the last claim and with every receipt done."""
    path = Path(path)
    view = load_contract(path)
    _require_live_claim(
        view, host, now=now,
        denial="completion requires the matching active claim")
    if not completion_ready(view):
        raise ClaimDeniedError("not every required system ledger row is done")
    text = update_fields(view.text, {
        "STATUS": "SOLVED",
        "CLAIMED_BY_HOST": "", "CLAIMED_BY_ACTOR": "", "CLAIMED_AT": "",
        "CLAIM_LEASE_UNTIL": "",
    }, log=f"{utc_text(now)}  Contract completed by final target {host}.")
    target_name = _render_name(view.name.stem, view.name.target,
                               view.fields.get("MODEL_SELECTOR") or None, None)
    return _rewrite_then_move(path, text, solved_dir, target_name)


def refresh_resolution(path: Path | str, *, resolver: Callable[..., Any] | None = None,
                       now: datetime | str | None = None) -> bool:
    """Retry an unresolved Clutch lookup without changing target or claim axes."""
    path = Path(path)
    view = load_contract(path)
    if view.name.claim:
        raise ClaimDeniedError("resolution refresh is forbidden during an active claim")
    selector = view.fields.get("MODEL_SELECTOR")
    if not selector:
        return False
    note = resolve_execution(selector, resolver=resolver)
    state = "active" if note.get("resolved") else "unresolved"
    changed = _json(note) != _json(view.resolution) or state != view.fields.get("BINDING_STATE")
    if changed:
        _atomic_rewrite(path, update_fields(
            view.text, {"RESOLUTION_NOTE": note, "BINDING_STATE": state},
            log=f"{utc_text(now)}  Clutch resolution refreshed: {state}."
        ))
    return changed


def build_route_intent(view: ContractView) -> dict[str, Any]:
    """Return only the ticket-master-to-transport boundary payload."""
    snapshot = {
        "kind": view.target_kind,
        "systems": list(view.target_systems),
        "at": view.fields.get("TARGET_SNAPSHOT_AT"),
        "source": view.fields.get("TARGET_SNAPSHOT_SOURCE"),
        "fingerprint": view.fields.get("TARGET_SNAPSHOT_FINGERPRINT"),
    }
    stable = {
        "ticket_id": view.ticket_id,
        "target_snapshot": snapshot,
        "receipt_to": view.fields.get("RECEIPT_TO"),
    }
    return {
        "route_intent": "ellmos.ticket.route-intent.v1",
        **stable,
        "idempotency_key": "sha256:" + hashlib.sha256(_json(stable).encode("utf-8")).hexdigest(),
    }

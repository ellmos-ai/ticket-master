"""Schema-v2 regression tests for multi-system ticket contracts."""

from __future__ import annotations

import builtins
import json
import logging
import sys
import types
from pathlib import Path
from unittest.mock import Mock

import pytest

LIB = Path(__file__).resolve().parents[1] / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

import routing_contract as rc  # noqa: E402
import ticket_audit  # noqa: E402
import ticket_mover  # noqa: E402
import ticket_note  # noqa: E402
import ticket_writer  # noqa: E402
from queue_helpers import verified_queue  # noqa: E402


REGISTRY = {
    "source": "fixture://systems",
    "checked_at": "2026-08-22T08:00:00Z",
    "systems": {
        "HOST-A": {"active": True, "slot": "laptop"},
        "HOST-B": {"active": True, "slot": "workstation"},
        "MAC-STUDIO": {"active": False, "slot": "mac-studio"},
    },
}


def resolver(selector: str, runner: str | None = None):
    aliases = {"gpt": "codex"}
    canonical = aliases.get(selector, selector)
    profiles = {
        "claude": ("runner", "self", "claude", None, None),
        "codex": ("runner", "self", "codex", None, None),
        "agy": ("runner", "self", "agy", None, None),
        "claude-sonnet": ("family", "family", "claude", None, None),
        "claude-opus": ("family", "family", "claude", None, None),
        "gpt5": ("family", "family", "codex", None, None),
        "openai-gpt-5.6-sol": (
            "exact", "exact", "codex", "openai", "gpt-5.6-sol"
        ),
    }
    resolved = profiles.get(canonical)
    if resolved is None:
        return {
            "requested_selector": selector,
            "canonical_selector": None,
            "selector_type": "unresolved",
            "model_selection": None,
            "resolved": False,
            "claimable": False,
            "runner": None,
            "provider": None,
            "registry_name": None,
            "model_id": None,
            "allowed_runners": [],
            "eligible_models": [],
            "availability": {},
            "reason": "selector-not-in-registry",
            "registry_fingerprint": "sha256:fixture",
            "resolved_at": "2026-08-22T08:00:00Z",
        }
    selector_type, selection, selected_runner, provider, model_id = resolved
    compatible = runner is None or runner == selected_runner
    return {
        "requested_selector": selector,
        "canonical_selector": canonical,
        "selector_type": selector_type,
        "model_selection": selection,
        "resolved": True,
        "claimable": compatible,
        "runner": selected_runner,
        "provider": provider,
        "registry_name": canonical if selector_type == "exact" else None,
        "model_id": model_id,
        "allowed_runners": [selected_runner],
        "eligible_models": [canonical] if compatible else [],
        "availability": {
            "provider_documented": True,
            "provider_api_listed": True,
            "account_accessible": True,
            "runner_compatible": compatible,
            "host_ready": True,
        },
        "reason": None if compatible else "runner-not-compatible",
        "registry_fingerprint": "sha256:fixture",
        "resolved_at": "2026-08-22T08:00:00Z",
    }


class FixedRandom:
    def __init__(self, number: int = 123456789):
        self.number = number

    def randrange(self, *_args, **_kwargs):
        return self.number


def make_contract(
    tmp_path: Path,
    *,
    target_kind: str = "grouped",
    target: str | None = None,
    targets: list[str] | None = None,
    via: str | None = None,
    ticket_kind: str = "fork",
    binding_mode: str = "required",
    binding_ttl: int | str | None = None,
    execution_matrix: dict | None = None,
) -> Path:
    if target_kind == "grouped" and targets is None:
        targets = ["HOST-A", "HOST-B"]
    verified_queue(tmp_path)  # T-20260831-333760321: writers refuse an unverified root
    path = ticket_writer.create_routed_ticket(
        "Mehrsystemprüfung",
        "Prüfe den belegten Anteil je Zielsystem.",
        tickets_dir=tmp_path,
        registry_snapshot=REGISTRY,
        ticket_kind=ticket_kind,
        target_kind=target_kind,
        target=target,
        targets=targets,
        via=via,
        binding_mode=binding_mode,
        binding_ttl=binding_ttl,
        primary_ticket="T-20260822-100000000",
        original_owner="HOST-A",
        receipt_to="T-20260822-100000000",
        execution_matrix=execution_matrix,
        resolver=resolver,
        today="2026-08-22",
        rng=FixedRandom(),
    )
    return Path(path)


def receipt(host: str, signature: str, *, status: str = "done", runner: str = "claude"):
    return {
        "signature": signature,
        "status": status,
        "executed_by": runner,
        "actual_provider": "anthropic" if runner == "claude" else "openai",
        "actual_model": "fixture-model",
        "occurred_at": "2026-08-22T10:00:00Z",
        "evidence": f"receipt://{host}/{signature}",
    }


def test_filename_grammar_keeps_v2_axes_and_legacy_claim_unambiguous():
    parsed = rc.parse_ticket_name(
        "T-20260822-123456789.to-grouped.via-agy.claim-HOST-A.txt"
    )
    assert (parsed.target, parsed.via, parsed.claim) == ("grouped", "agy", "HOST-A")
    exact = rc.parse_ticket_name(
        "T-20260822-123456789.via-openai-gpt-5.6-sol.txt"
    )
    assert exact.via == "openai-gpt-5.6-sol"
    legacy = rc.parse_ticket_name(
        "T-20260731-123456789.LAPTOP-HOST-B.txt"
    )
    assert legacy.legacy_claim == "LAPTOP-HOST-B"
    assert not legacy.is_v2


@pytest.mark.parametrize(
    "name",
    [
        "T-20260822-123456789.claim-HOST-A.to-all.txt",
        "T-20260822-123456789.via-claude.to-all.txt",
        "T-20260822-123456789.to-all.to-grouped.txt",
        "T-20260822-123456789.via-claude.via-codex.txt",
        "T-20260822-123456789.claim-HOST-A.extra.txt",
    ],
)
def test_filename_grammar_rejects_order_duplicates_and_unknown_segments(name):
    with pytest.raises(rc.RoutingContractError):
        rc.parse_ticket_name(name)


def test_user_aliases_normalize_through_system_registry_and_clutch_only():
    name, note = rc.normalize_alias(
        "T-20260822-123456789", ["all", "claude"],
        registry_snapshot=REGISTRY, resolver=resolver,
    )
    assert name == "T-20260822-123456789.to-all.via-claude.txt"
    assert note["registry_fingerprint"] == "sha256:fixture"
    name, _note = rc.normalize_alias(
        "T-20260822-123456789", ["HOST-B", "claude-opus"],
        registry_snapshot=REGISTRY, resolver=resolver,
    )
    assert name == "T-20260822-123456789.to-HOST-B.via-claude-opus.txt"
    name, _note = rc.normalize_alias(
        "T-20260822-123456789", ["gpt"],
        registry_snapshot=REGISTRY, resolver=resolver,
    )
    assert name == "T-20260822-123456789.via-codex.txt"
    for alias, canonical in (
        ("claude", "claude"),
        ("codex", "codex"),
        ("agy", "agy"),
        ("claude-sonnet", "claude-sonnet"),
        ("claude-opus", "claude-opus"),
        ("gpt5", "gpt5"),
        ("openai-gpt-5.6-sol", "openai-gpt-5.6-sol"),
    ):
        name, note = rc.normalize_alias(
            "T-20260822-123456789", [alias],
            registry_snapshot=REGISTRY, resolver=resolver,
        )
        assert name == f"T-20260822-123456789.via-{canonical}.txt"
        assert note["resolved"]
    name, note = rc.normalize_alias(
        "T-20260822-123456789", ["claude-opus-5"],
        registry_snapshot=REGISTRY, resolver=resolver,
    )
    assert name.endswith(".via-claude-opus-5.txt")
    assert not note["resolved"] and not note["claimable"]


def test_public_clutch_resolver_seam_makes_via_ticket_claimable(tmp_path, monkeypatch):
    fake_clutch = types.ModuleType("clutch")
    fake_clutch.resolve_execution_selector = resolver
    monkeypatch.setitem(sys.modules, "clutch", fake_clutch)

    verified_queue(tmp_path)
    path = Path(ticket_writer.create_routed_ticket(
        "Public resolver seam",
        "Claim through the Clutch-owned execution resolver.",
        tickets_dir=tmp_path,
        registry_snapshot=REGISTRY,
        ticket_kind="transfer",
        target_kind="exact",
        target="HOST-B",
        via="codex",
        primary_ticket="T-20260822-100000000",
        original_owner="HOST-A",
        receipt_to="T-20260822-100000000",
        today="2026-08-22",
        rng=FixedRandom(),
    ))

    assert rc.contract_errors(path, now="2026-08-22T09:00:00Z") == []
    claimed = rc.claim_contract(
        path, host="HOST-B", actor="codex", runner="codex",
        now="2026-08-22T09:00:00Z",
    )
    assert claimed.name.endswith(".to-HOST-B.via-codex.claim-HOST-B.txt")


def test_missing_public_resolver_is_loud_and_cause_specific(monkeypatch, caplog):
    real_import = builtins.__import__

    def missing_clutch(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "clutch":
            raise ImportError("simulated missing resolve_execution_selector")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", missing_clutch)
    with caplog.at_level(logging.ERROR, logger=rc.__name__):
        note = rc.resolve_execution("codex")

    assert note["reason"] == "resolver-import-error:ImportError"
    assert "Clutch execution resolver import failed" in caplog.text
    assert "simulated missing resolve_execution_selector" in caplog.text


def test_unresolved_binding_is_distinct_from_unbound_and_denied_loudly(tmp_path, caplog):
    with caplog.at_level(logging.ERROR, logger=rc.__name__):
        unresolved = make_contract(tmp_path / "unresolved", via="not-registered")
    errors = rc.contract_errors(unresolved, now="2026-08-22T09:00:00Z")

    assert "execution binding is unresolved (selector-not-in-registry)" in errors
    assert "selector-not-in-registry" in caplog.text
    with pytest.raises(rc.ClaimDeniedError, match="selector-not-in-registry"):
        rc.claim_contract(
            unresolved, host="HOST-A", actor="codex", runner="codex",
            resolver=resolver, now="2026-08-22T09:00:00Z",
        )

    unbound = make_contract(tmp_path / "unbound", via=None)
    assert not any("execution binding" in error for error in rc.contract_errors(unbound))


def test_target_snapshot_is_fixed_evidence_and_never_a_hardcoded_host_list():
    all_targets = rc.resolve_targets("all", registry_snapshot=REGISTRY)
    assert all_targets["systems"] == ["HOST-A", "HOST-B"]
    assert all_targets["details"]["HOST-A"]["slot"] == "laptop"
    assert all_targets["source"] == "fixture://systems"
    assert all_targets["fingerprint"].startswith("sha256:")
    grouped = rc.resolve_targets(
        "grouped", targets=["HOST-B", "HOST-A"],
        registry_snapshot=REGISTRY,
    )
    assert grouped["systems"] == ["HOST-A", "HOST-B"]
    with pytest.raises(rc.RoutingContractError, match="unknown grouped"):
        rc.resolve_targets("grouped", targets=["INVENTED"], registry_snapshot=REGISTRY)


def test_writer_creates_one_transfer_contract_with_primary_owner_and_ledger(tmp_path):
    path = make_contract(
        tmp_path, target_kind="exact", target="HOST-B",
        ticket_kind="transfer",
    )
    assert path.name == "T-20260822-123456789.to-HOST-B.txt"
    view = rc.load_contract(path)
    assert view.ticket_kind == "transfer"
    assert view.fields["PRIMARY_TICKET"] == "T-20260822-100000000"
    assert view.fields["ORIGINAL_OWNER"] == "HOST-A"
    assert [row["system"] for row in view.ledger] == ["HOST-B"]
    assert rc.contract_errors(path, now="2026-08-22T09:00:00Z") == []

    verified_queue(tmp_path / "all")
    all_path = ticket_writer.create_routed_ticket(
        "All systems", "One circulating contract.", tickets_dir=tmp_path / "all",
        registry_snapshot=REGISTRY, ticket_kind="fork", target_kind="all",
        primary_ticket="T-20260822-100000000", original_owner="HOST-A",
        receipt_to="T-20260822-100000000", today="2026-08-22", rng=FixedRandom(),
    )
    assert Path(all_path).name.endswith(".to-all.txt")
    assert len(rc.load_contract(all_path).ledger) == 2

    cli_root = tmp_path / "cli"
    verified_queue(cli_root)
    registry_path = tmp_path / "systems.json"
    registry_path.write_text(json.dumps(REGISTRY), encoding="utf-8")
    assert ticket_writer._cli([
        "--title", "CLI transfer", "--body", "Targeted through public CLI",
        "--tickets-dir", str(cli_root), "--ticket-kind", "transfer",
        "--target-kind", "exact", "--target", "HOST-B",
        "--systems-registry", str(registry_path),
        "--primary-ticket", "T-20260822-100000000",
        "--original-owner", "HOST-A", "--receipt-to", "T-20260822-100000000",
    ]) == 0
    assert len(list((cli_root / "INBOX").glob("*.to-HOST-B.txt"))) == 1

    request_root = tmp_path / "idempotent"
    verified_queue(request_root)
    kwargs = dict(
        tickets_dir=request_root, registry_snapshot=REGISTRY,
        ticket_kind="fork", target_kind="grouped",
        targets=["HOST-A", "HOST-B"],
        primary_ticket="T-20260822-100000000", original_owner="HOST-A",
        receipt_to="T-20260822-100000000", idempotency_key="gap:req-42",
        today="2026-08-22", rng=FixedRandom(),
    )
    first = ticket_writer.create_routed_ticket("Retry safe", "Same request", **kwargs)
    second = ticket_writer.create_routed_ticket("Retry safe", "Same request", **kwargs)
    assert first == second
    assert len(list((request_root / "INBOX").glob("*.txt"))) == 1
    with pytest.raises(ValueError, match="different routed request"):
        ticket_writer.create_routed_ticket("Retry safe", "Changed body", **kwargs)


def test_wrong_or_done_target_cannot_claim(tmp_path):
    path = make_contract(
        tmp_path, target_kind="exact", target="HOST-B", ticket_kind="transfer"
    )
    with pytest.raises(rc.ClaimDeniedError, match="outside"):
        rc.claim_contract(path, host="HOST-A", actor="codex", now="2026-08-22T09:00:00Z")
    claimed = rc.claim_contract(
        path, host="HOST-B", actor="codex", now="2026-08-22T09:00:00Z"
    )
    rc.record_receipt(claimed, host="HOST-B", receipt=receipt(
        "HOST-B", "sig-one"
    ), now="2026-08-22T09:30:00Z")
    released = rc.release_contract(claimed, host="HOST-B")
    with pytest.raises(rc.ClaimDeniedError, match="done"):
        rc.claim_contract(released, host="HOST-B", actor="again")


def test_claim_release_preserves_routing_suffix_and_rejects_double_claim(tmp_path):
    path = make_contract(tmp_path, via="claude")
    claimed = rc.claim_contract(
        path, host="HOST-A", actor="claude@ASUS", runner="claude",
        resolver=resolver, now="2026-08-22T09:00:00Z",
    )
    assert claimed.name.endswith(".to-grouped.via-claude.claim-HOST-A.txt")
    with pytest.raises(rc.ClaimDeniedError, match="already"):
        rc.claim_contract(claimed, host="HOST-B", actor="other")
    released = rc.release_contract(claimed, host="HOST-A")
    assert released.name.endswith(".to-grouped.via-claude.txt")


def test_systemless_via_contract_materializes_one_any_target_ledger_row(tmp_path):
    path = make_contract(
        tmp_path, target_kind="any", targets=[], ticket_kind="normal", via="claude"
    )
    assert path.name.endswith(".via-claude.txt")
    assert rc.load_contract(path).ledger == ()

    claimed = rc.claim_contract(
        path, host="HOST-A", actor="claude", runner="claude",
        resolver=resolver, now="2026-08-22T09:00:00Z",
    )
    view = rc.load_contract(claimed)
    assert [row["system"] for row in view.ledger] == ["HOST-A"]
    assert rc.contract_errors(claimed, now="2026-08-22T09:30:00Z") == []
    rc.record_receipt(
        claimed, host="HOST-A", receipt=receipt("HOST-A", "sig-any"),
        now="2026-08-22T09:30:00Z",
    )
    solved = rc.complete_contract(
        claimed, host="HOST-A", solved_dir=tmp_path / "SOLVED",
        now="2026-08-22T09:30:00Z",
    )
    assert solved.parent.name == "SOLVED"


def test_any_target_released_without_receipt_can_move_to_another_host(tmp_path):
    path = make_contract(tmp_path, target_kind="any", targets=[], ticket_kind="normal")
    first = rc.claim_contract(path, host="HOST-A", actor="first")
    released = rc.release_contract(first, host="HOST-A")
    second = rc.claim_contract(released, host="HOST-B", actor="second")
    assert [row["system"] for row in rc.load_contract(second).ledger] == ["HOST-B"]


def test_crash_recovery_waits_for_lease_and_preserves_signatures(tmp_path):
    path = make_contract(tmp_path)
    claimed = rc.claim_contract(
        path, host="HOST-A", actor="worker", now="2026-08-22T09:00:00Z",
        lease_seconds=60,
    )
    with pytest.raises(rc.ClaimDeniedError, match="not expired"):
        rc.recover_expired_claim(claimed, now="2026-08-22T09:00:30Z")
    recovered = rc.recover_expired_claim(claimed, now="2026-08-22T09:01:01Z")
    assert ".claim-" not in recovered.name
    assert rc.load_contract(recovered).ledger[0]["status"] == "pending"


def test_partial_receipts_remain_open_and_only_last_target_completes(tmp_path):
    path = make_contract(tmp_path)
    first = rc.claim_contract(path, host="HOST-A", actor="claude")
    assert rc.record_receipt(first, host="HOST-A", receipt=receipt("HOST-A", "sig-a"))
    assert not rc.completion_ready(rc.load_contract(first))
    with pytest.raises(rc.ClaimDeniedError, match="not every"):
        rc.complete_contract(first, host="HOST-A", solved_dir=tmp_path / "SOLVED")
    open_path = rc.release_contract(first, host="HOST-A")
    second = rc.claim_contract(open_path, host="HOST-B", actor="claude")
    rc.record_receipt(second, host="HOST-B", receipt=receipt(
        "HOST-B", "sig-b"
    ))
    solved = rc.complete_contract(second, host="HOST-B", solved_dir=tmp_path / "SOLVED")
    assert solved.parent.name == "SOLVED"
    assert ".claim-" not in solved.name
    assert rc.completion_ready(rc.load_contract(solved))

    blocked_path = make_contract(tmp_path / "blocked")
    blocked_claim = rc.claim_contract(blocked_path, host="HOST-A", actor="claude")
    rc.record_receipt(
        blocked_claim, host="HOST-A",
        receipt=receipt("HOST-A", "sig-blocked", status="blocked"),
    )
    circulating = rc.release_contract(blocked_claim, host="HOST-A")
    next_target = rc.claim_contract(circulating, host="HOST-B", actor="claude")
    assert rc.load_contract(next_target).ledger[0]["status"] == "blocked"


def test_receipt_retry_is_idempotent_but_signature_collision_fails_closed(tmp_path):
    path = make_contract(tmp_path)
    claimed = rc.claim_contract(path, host="HOST-A", actor="claude")
    payload = receipt("HOST-A", "sig-a")
    assert rc.record_receipt(claimed, host="HOST-A", receipt=payload)
    assert not rc.record_receipt(claimed, host="HOST-A", receipt=payload)
    altered = dict(payload, evidence="receipt://different")
    with pytest.raises(rc.ReceiptConflictError, match="signature"):
        rc.record_receipt(claimed, host="HOST-A", receipt=altered)


def test_transport_state_cannot_become_domain_done(tmp_path):
    path = make_contract(tmp_path)
    claimed = rc.claim_contract(path, host="HOST-A", actor="claude")
    with pytest.raises(rc.ReceiptConflictError, match="transport state"):
        rc.record_receipt(
            claimed, host="HOST-A",
            receipt=receipt("HOST-A", "sig-delivered", status="delivered"),
        )


def test_binding_ttl_default_override_and_never():
    assert rc.binding_expires("2026-08-22T00:00:00Z") == "2026-08-29T00:00:00Z"
    assert rc.binding_expires("2026-08-22T00:00:00Z", 2) == "2026-08-24T00:00:00Z"
    assert rc.binding_expires("2026-08-22T00:00:00Z", "never") == "never"


def test_expired_binding_is_removed_only_before_next_successful_claim(tmp_path):
    path = make_contract(tmp_path, via="claude", binding_ttl=1)
    claimed = rc.claim_contract(
        path, host="HOST-A", actor="codex-after-expiry", runner="codex",
        resolver=resolver, now="2026-08-24T00:00:00Z",
    )
    view = rc.load_contract(claimed)
    assert view.fields["BINDING_STATE"] == "expired-unbound"
    assert not view.fields["MODEL_SELECTOR"]
    assert ".via-" not in claimed.name
    assert view.ledger[0]["status"] == "claimed"
    assert all(row["status"] != "done" for row in view.ledger)

    proactive = make_contract(tmp_path / "proactive", via="claude", binding_ttl=1)
    normalized = rc.normalize_expired_binding(
        proactive, now="2026-08-24T00:00:00Z"
    )
    assert ".via-" not in normalized.name
    proactive_view = rc.load_contract(normalized)
    assert proactive_view.fields["BINDING_STATE"] == "expired-unbound"
    assert all(row["status"] == "pending" for row in proactive_view.ledger)


def test_binding_expiry_during_active_claim_does_not_change_that_claim(tmp_path):
    path = make_contract(tmp_path, via="claude", binding_ttl=1)
    claimed = rc.claim_contract(
        path, host="HOST-A", actor="claude", runner="claude",
        resolver=resolver, now="2026-08-22T09:00:00Z",
    )
    assert ".via-claude.claim-HOST-A" in claimed.name
    assert rc.contract_errors(claimed, now="2026-08-24T00:00:00Z") == []
    released = rc.release_contract(claimed, host="HOST-A", now="2026-08-24T00:00:00Z")
    next_claim = rc.claim_contract(
        released, host="HOST-B", actor="codex", runner="codex",
        resolver=resolver, now="2026-08-24T00:00:01Z",
    )
    assert ".via-" not in next_claim.name


def test_required_binding_fails_closed_and_preferred_fallback_is_evidenced(tmp_path):
    required = make_contract(tmp_path / "required", via="claude")
    with pytest.raises(rc.ClaimDeniedError):
        rc.claim_contract(
            required, host="HOST-A", actor="codex", runner="codex",
            resolver=resolver, now="2026-08-22T09:00:00Z",
        )
    preferred = make_contract(
        tmp_path / "preferred", via="claude", binding_mode="preferred"
    )
    claimed = rc.claim_contract(
        preferred, host="HOST-A", actor="codex", runner="codex",
        resolver=resolver, now="2026-08-22T09:00:00Z",
    )
    payload = receipt("HOST-A", "sig-fallback", runner="codex")
    with pytest.raises(rc.ReceiptConflictError, match="fallback requires"):
        rc.record_receipt(claimed, host="HOST-A", receipt=payload,
                          now="2026-08-22T09:30:00Z")
    payload["fallback_reason"] = "preferred runner unavailable"
    assert rc.record_receipt(claimed, host="HOST-A", receipt=payload,
                             now="2026-08-22T09:30:00Z")

    exact = make_contract(tmp_path / "exact", via="openai-gpt-5.6-sol")
    exact_claim = rc.claim_contract(
        exact, host="HOST-A", actor="codex", runner="codex",
        resolver=resolver, now="2026-08-22T09:00:00Z",
    )
    wrong_model = receipt("HOST-A", "sig-exact", runner="codex")
    with pytest.raises(rc.ReceiptConflictError, match="exact model"):
        rc.record_receipt(exact_claim, host="HOST-A", receipt=wrong_model,
                          now="2026-08-22T09:30:00Z")
    wrong_model["actual_model"] = "gpt-5.6-sol"
    assert rc.record_receipt(exact_claim, host="HOST-A", receipt=wrong_model,
                             now="2026-08-22T09:30:00Z")


def test_registry_outage_stays_unresolved_then_recovers_without_substitution(tmp_path):
    def outage(_selector, runner=None):
        raise RuntimeError("provider detail must not leak")

    verified_queue(tmp_path)
    path = ticket_writer.create_routed_ticket(
        "Unresolved", "Wait for registry.", tickets_dir=tmp_path,
        registry_snapshot=REGISTRY, ticket_kind="transfer", target_kind="exact",
        target="HOST-B", via="claude-opus-5",
        primary_ticket="T-20260822-100000000", original_owner="HOST-A",
        receipt_to="T-20260822-100000000", resolver=outage,
        today="2026-08-22", rng=FixedRandom(),
    )
    view = rc.load_contract(path)
    assert view.fields["BINDING_STATE"] == "unresolved"
    assert view.resolution["reason"] == "registry-error:RuntimeError"
    assert "provider detail" not in json.dumps(view.resolution)
    with pytest.raises(rc.ClaimDeniedError):
        rc.claim_contract(
            path, host="HOST-B", actor="claude", runner="claude",
            resolver=outage, now="2026-08-22T09:00:00Z",
        )

    def refreshed(selector, runner=None):
        data = resolver("claude-opus", runner=runner)
        data.update(canonical_selector="claude-opus-5", requested_selector=selector)
        return data

    assert rc.refresh_resolution(path, resolver=refreshed)
    assert rc.load_contract(path).resolution["canonical_selector"] == "claude-opus-5"


def test_required_binding_ships_unbound_without_confirmed_availability(tmp_path):
    """D-20260902-001 Option C (T-20260902-404302359): the two live tickets
    that triggered this rule were fully resolved and claimable -- only
    host_ready/account_accessible were unconfirmed (None). A required
    binding must not ship on that; it is delivered unbound instead."""
    def unconfirmed(selector, runner=None):
        return {
            "requested_selector": selector, "canonical_selector": selector,
            "selector_type": "exact", "model_selection": "exact",
            "resolved": True, "claimable": True, "runner": "clutch",
            "provider": "google", "registry_name": selector,
            "model_id": "gemini-3.1-pro-preview", "allowed_runners": ["clutch"],
            "eligible_models": [selector],
            "availability": {
                "provider_documented": True, "provider_api_listed": True,
                "registry_loaded": True, "selector_registered": True,
                "runner_compatible": True,
                "account_accessible": None, "host_ready": None,
            },
            "reason": None, "registry_fingerprint": "sha256:fixture",
            "resolved_at": "2026-09-02T15:44:33Z",
        }

    verified_queue(tmp_path)
    kwargs = dict(
        tickets_dir=tmp_path, registry_snapshot=REGISTRY, ticket_kind="transfer",
        target_kind="exact", target="HOST-A", via="gemini-pro",
        primary_ticket="T-20260902-100000000", original_owner="HOST-A",
        receipt_to="T-20260902-100000000", resolver=unconfirmed,
        today="2026-09-02", rng=FixedRandom(),
    )
    path = Path(ticket_writer.create_routed_ticket("Unconfirmed", "x", **kwargs))
    view = rc.load_contract(path)
    assert view.fields["BINDING_STATE"] == "unbound"
    assert view.fields["MODEL_SELECTOR"] == ""
    assert view.resolution == {}
    assert ".via-" not in path.name  # filename carries no binding either

    # A "preferred" (soft) binding is unaffected by this rule.
    kwargs["binding_mode"] = "preferred"
    kwargs["rng"] = FixedRandom(987654321)
    preferred = Path(ticket_writer.create_routed_ticket("Unconfirmed 2", "x", **kwargs))
    assert rc.load_contract(preferred).fields["BINDING_STATE"] == "active"


def test_execution_matrix_is_per_target_and_runner_completion_is_not_global(tmp_path):
    matrix = {
        "HOST-A": {"selector": "claude", "variant": "windows-local"},
        "HOST-B": {"selector": "agy", "variant": "workstation-local"},
    }
    path = make_contract(tmp_path, via="mixed", execution_matrix=matrix)
    view = rc.load_contract(path)
    assert set(view.execution_matrix) == set(view.target_systems)
    first = rc.claim_contract(
        path, host="HOST-A", actor="claude", runner="claude", resolver=resolver
    )
    rc.record_receipt(first, host="HOST-A", receipt=receipt("HOST-A", "sig-matrix"))
    assert not rc.completion_ready(rc.load_contract(first))


def test_string_receipt_is_reported_not_crashed(tmp_path):
    """T-20260902-792359826 Nebenbefund: a live ticket had a bare string
    where a SYSTEM_LEDGER row's "receipt" must be an object. load_contract()
    validated row shape but not receipt shape, so contract_errors()/
    ticket_audit.audit() crashed with AttributeError on that single
    malformed file instead of reporting it -- taking the whole queue's audit
    down with it."""
    broken = make_contract(tmp_path)
    text = broken.read_text(encoding="utf-8")
    fields = rc.parse_fields(text)
    ledger = json.loads(fields["SYSTEM_LEDGER"])
    ledger[0]["receipt"] = "not-an-object"
    broken.write_text(rc.update_fields(text, {"SYSTEM_LEDGER": ledger}), encoding="utf-8")

    with pytest.raises(rc.RoutingContractError, match="object receipts"):
        rc.load_contract(broken)
    errors = rc.contract_errors(broken)  # reported, never raised
    assert errors and "object receipts" in errors[0]

    healthy = make_contract(tmp_path / "unaffected")
    report = ticket_audit.audit(tmp_path)  # must not crash on the broken sibling
    assert any("object receipts" in e for e in report["routing_errors"][str(broken)])
    assert str(healthy) not in report["routing_errors"]


def test_unparsable_ledger_json_is_reported_and_rest_of_queue_still_audits(tmp_path):
    """T-20260902-159332830 test (b): SYSTEM_LEDGER that isn't valid JSON at
    all must be a reported finding too, and must not stop audit() from
    covering the rest of the queue."""
    broken = make_contract(tmp_path)
    text = broken.read_text(encoding="utf-8")
    broken.write_text(rc.update_fields(text, {"SYSTEM_LEDGER": "not-json-at-all"}),
                       encoding="utf-8")

    with pytest.raises(rc.RoutingContractError, match="not valid JSON"):
        rc.load_contract(broken)
    errors = rc.contract_errors(broken)  # reported, never raised
    assert errors and "not valid JSON" in errors[0]

    healthy = make_contract(tmp_path / "unaffected")
    report = ticket_audit.audit(tmp_path)  # full queue, one broken file
    assert any("not valid JSON" in e for e in report["routing_errors"][str(broken)])
    assert str(healthy) not in report["routing_errors"]


def test_audit_reports_target_claim_ledger_and_premature_solved_errors(tmp_path):
    path = make_contract(tmp_path)
    root_path = tmp_path / path.name
    path.rename(root_path)
    assert str(root_path) not in ticket_audit.audit(tmp_path)["claimed_in_root"]
    path = root_path
    bad_name = path.with_name(path.name.replace(".txt", ".claim-INVENTED.txt"))
    path.rename(bad_name)
    report = ticket_audit.audit(tmp_path)
    errors = report["routing_errors"][str(bad_name)]
    assert any("claim" in error for error in errors)
    path = bad_name
    text = path.read_text(encoding="utf-8").replace("CLAIMED_BY_HOST: ", "CLAIMED_BY_HOST: INVENTED")
    fields = rc.parse_fields(text)
    ledger = json.loads(fields["SYSTEM_LEDGER"])
    ledger.append(dict(ledger[0]))
    text = rc.update_fields(text, {"SYSTEM_LEDGER": ledger, "PRIMARY_TICKET": ""})
    path.write_text(text, encoding="utf-8")
    solved = tmp_path / "SOLVED" / path.name
    solved.parent.mkdir()
    path.rename(solved)
    errors = ticket_audit.audit(tmp_path)["routing_errors"][str(solved)]
    assert any("outside the target" in error for error in errors)
    assert any("exactly one" in error for error in errors)
    assert any("PRIMARY_TICKET" in error for error in errors)
    assert any("SOLVED" in error for error in errors)


def test_route_intent_boundary_is_stable_and_contains_no_transport_machine(tmp_path):
    view = rc.load_contract(make_contract(tmp_path))
    first = rc.build_route_intent(view)
    second = rc.build_route_intent(view)
    assert first == second
    assert set(first) == {
        "route_intent", "ticket_id", "target_snapshot", "receipt_to", "idempotency_key"
    }
    serialized = json.dumps(first)
    for forbidden in ("queued", "delivered", "retry", "inbox", "outbox", "drop-zone"):
        assert forbidden not in serialized.lower()


def test_real_creation_time_drives_binding_expiry_when_today_is_not_injected(tmp_path):
    created = "2026-08-22T18:45:12Z"
    verified_queue(tmp_path)
    path = ticket_writer.create_routed_ticket(
        "Timed", "Use the actual absolute creation instant.", tickets_dir=tmp_path,
        registry_snapshot=REGISTRY, ticket_kind="normal", target_kind="any",
        via="claude", resolver=resolver, created_at=created, rng=FixedRandom(),
    )
    assert rc.load_contract(path).fields["BINDING_EXPIRES_AT"] == "2026-08-29T18:45:12Z"


def test_v2_release_helper_and_legacy_multi_host_release_stay_distinct(tmp_path):
    verified_queue(tmp_path)
    verified_queue(tmp_path / "v2")
    legacy = tmp_path / "ACTIONABLE" / "T-20260731-123456789.LAPTOP-HOST-B.txt"
    legacy.parent.mkdir()
    legacy.write_text("legacy", encoding="utf-8")
    assert ticket_mover.claim_suffix(legacy.name) == "LAPTOP-HOST-B"
    assert ticket_mover.release_claims(tmp_path, host="LAPTOP") == []
    assert legacy.exists()

    routed = make_contract(tmp_path / "v2")
    claimed = rc.claim_contract(routed, host="HOST-A", actor="worker")
    released = ticket_mover.release_claim(claimed)
    assert ".to-grouped" in released.name and ".claim-" not in released.name


def test_atomic_rewrite_if_unchanged_happy_path(tmp_path):
    verified_queue(tmp_path)  # the write functions check the queue before they write
    path = tmp_path / "T-20260903-000000001.txt"
    path.write_text("STATUS:        INBOX\n", encoding="utf-8")
    text, digest = rc.read_for_update(path)
    rc.atomic_rewrite_if_unchanged(path, text.replace("INBOX", "SOLVED"), digest)
    assert path.read_text(encoding="utf-8") == "STATUS:        SOLVED\n"


def test_atomic_rewrite_if_unchanged_refuses_stale_write(tmp_path):
    verified_queue(tmp_path)  # the write functions check the queue before they write
    """T-20260903-965930417: a foreign writer editing the file between the
    caller's read and its write must not be silently overwritten -- the
    caller gets StaleContentError with the CURRENT content to merge from."""
    path = tmp_path / "T-20260903-000000002.txt"
    path.write_text("STATUS:        INBOX\n", encoding="utf-8")
    text, digest = rc.read_for_update(path)
    path.write_text("STATUS:        SOLVED\n", encoding="utf-8")  # foreign write

    with pytest.raises(rc.StaleContentError) as excinfo:
        rc.atomic_rewrite_if_unchanged(path, text.replace("INBOX", "ACTIONABLE"), digest)
    assert excinfo.value.current_text == "STATUS:        SOLVED\n"
    assert path.read_text(encoding="utf-8") == "STATUS:        SOLVED\n"  # untouched


def test_content_hash_ignores_mtime_and_catches_conflict_copy_scenario():
    """T-20260903-592302105: on this OneDrive tree a redirected write can
    leave the canonical file at its OLD mtime AND old content while a
    conflict copy holds the new content -- content_hash must still tell
    two different texts apart regardless of any timestamp."""
    assert rc.content_hash("a") != rc.content_hash("b")
    assert rc.content_hash("a") == rc.content_hash("a")


def test_move_ticket_with_expected_hash_refuses_stale_content(tmp_path):
    """T-20260903-965930417 item 2: move_ticket's own re-read only guards
    its own call window; expected_hash guards the gap between the caller's
    earlier read (the decision to move) and this call."""
    verified_queue(tmp_path)
    source = tmp_path / "T-20260903-000000003.txt"
    source.write_text("STATUS:        ACTIONABLE\n", encoding="utf-8")
    _, stale_hash = rc.read_for_update(source)
    source.write_text("STATUS:        BLOCKED/lock\n", encoding="utf-8")  # foreign edit

    with pytest.raises(rc.StaleContentError) as excinfo:
        ticket_mover.move_ticket(source, tmp_path / "SOLVED", expected_hash=stale_hash)
    assert excinfo.value.current_text == "STATUS:        BLOCKED/lock\n"
    assert source.exists()  # refused before any write/delete


def test_move_ticket_with_expected_hash_proceeds_when_unchanged(tmp_path):
    verified_queue(tmp_path)
    source = tmp_path / "T-20260903-000000004.txt"
    source.write_text("STATUS:        ACTIONABLE\n", encoding="utf-8")
    _, digest = rc.read_for_update(source)
    target = ticket_mover.move_ticket(source, tmp_path / "SOLVED", expected_hash=digest)
    # expected_hash is only a precondition on the SOURCE (checked before the move);
    # nobody holds a hash of the target. The move now pulls STATUS forward
    # (T-20261129-829897821), so the byte-identity assertion became the new contract.
    assert target.read_text(encoding="utf-8").startswith("STATUS:        SOLVED (seit ")
    assert "ACTIONABLE" not in target.read_text(encoding="utf-8")
    assert not source.exists()


def test_expired_claim_lease_blocks_every_write_but_not_the_release(tmp_path):
    """T-20260830-938608207 stage 1: a dead session must not keep writing.

    Before this gate CLAIM_LEASE_UNTIL was a note -- record_receipt and
    complete_contract asked only WHO holds the claim, never whether the lease
    was still running, so a session killed hours earlier (token abort, crash)
    could still book half a completion.
    """
    path = make_contract(tmp_path, target_kind="exact", target="HOST-A",
                         ticket_kind="transfer")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker",
                                now="2026-08-22T09:00:00Z", lease_seconds=60)
    payload = receipt("HOST-A", "sig-late")

    # Inside the lease both writes are allowed ...
    assert rc.record_receipt(claimed, host="HOST-A", receipt=payload,
                             now="2026-08-22T09:00:30Z")

    # ... and the very instant it expires, neither is.
    with pytest.raises(rc.ClaimDeniedError, match="lease expired"):
        rc.record_receipt(claimed, host="HOST-A",
                          receipt=receipt("HOST-A", "sig-later"),
                          now="2026-08-22T09:01:00Z")
    with pytest.raises(rc.ClaimDeniedError, match="lease expired"):
        rc.complete_contract(claimed, host="HOST-A",
                             solved_dir=tmp_path / "SOLVED",
                             now="2026-08-22T09:01:00Z")

    # The boundary mirrors recover_expired_claim: at exactly the moment
    # writing stops being allowed, recovery starts being allowed. Neither a
    # gap (nobody may act) nor an overlap (both may act) is acceptable here.
    recovered = rc.recover_expired_claim(claimed, now="2026-08-22T09:01:00Z")
    assert ".claim-" not in recovered.name

    # Releasing stays ungated on purpose -- an expired holder must be able to
    # hand the claim back; recover_expired_claim goes through release_contract.
    fresh = make_contract(tmp_path / "release", target_kind="exact",
                          target="HOST-A", ticket_kind="transfer")
    stale = rc.claim_contract(fresh, host="HOST-A", actor="worker",
                              now="2026-08-22T10:00:00Z", lease_seconds=60)
    assert rc.release_contract(stale, host="HOST-A",
                               now="2026-08-25T00:00:00Z")


def test_claim_without_a_readable_lease_is_refused_not_waved_through(tmp_path):
    """A claim carrying no (or an unreadable) lease is a hand-edited state.

    claim_contract always writes a lease, so fail-closed costs nothing:
    measured against the live queue on 2026-09-13 there was no
    claimed-without-lease contract in the whole bestand.
    """
    path = make_contract(tmp_path, target_kind="exact", target="HOST-A",
                         ticket_kind="transfer")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker",
                                now="2026-08-22T09:00:00Z", lease_seconds=60)
    payload = receipt("HOST-A", "sig-handmade")

    for forged, expected in (("", "no lease"), ("not-a-timestamp", "unreadable")):
        text = claimed.read_text(encoding="utf-8")
        claimed.write_text(
            rc.update_fields(text, {"CLAIM_LEASE_UNTIL": forged}),
            encoding="utf-8",
        )
        with pytest.raises(rc.ClaimDeniedError, match=expected):
            rc.record_receipt(claimed, host="HOST-A", receipt=payload,
                              now="2026-08-22T09:00:30Z")
        with pytest.raises(rc.ClaimDeniedError, match=expected):
            rc.complete_contract(claimed, host="HOST-A",
                                 solved_dir=tmp_path / "SOLVED",
                                 now="2026-08-22T09:00:30Z")


def test_contract_metadata_no_longer_takes_an_id_it_never_used(tmp_path):
    """T-20260913-413869403: `ticket_id` war ein PFLICHTparameter, den der
    Rumpf nie las -- nachgezaehlt genau ein Vorkommen, die Signatur selbst.

    Ein Pflichtparameter gibt ein Versprechen: jeder Leser nimmt an, die ID
    lande in den Metadaten. Sie tat es nicht. Derselbe Zuschnitt wie ein Feld,
    das niemand liest (T-20260830-938608207), nur eine Ebene hoeher in der API.
    """
    snapshot = rc.resolve_targets("exact", target="HOST-A", registry_snapshot=REGISTRY)
    metadata = rc.contract_metadata(
        ticket_kind="transfer", target_snapshot=snapshot,
        primary_ticket="T-20260913-100000001",
        original_owner="HOST-A", receipt_to="T-20260913-100000001",
        created_at="2026-09-13T00:00:00Z",
    )
    assert metadata["TARGET_KIND"] == "exact"

    # Die ID steht NICHT in den Metadaten -- deshalb nimmt
    # canonical_contract_name() sie separat entgegen. Sie dort zusaetzlich
    # abzulegen waere ein dritter Ort fuer eine Wahrheit.
    assert not any("T-20260913-100000002" in str(value) for value in metadata.values())
    assert rc.canonical_contract_name("T-20260913-100000002", metadata).startswith(
        "T-20260913-100000002.to-HOST-A")


def test_passing_the_removed_id_fails_loudly_not_silently():
    """Keyword-only: ein Aufrufer, der ihn noch uebergibt, bekommt sofort einen
    eindeutig zuordenbaren TypeError -- kein stilles Ignorieren."""
    with pytest.raises(TypeError, match="ticket_id"):
        rc.contract_metadata(
            ticket_id="T-20260913-100000001",  # type: ignore[call-arg]
            ticket_kind="transfer",
            target_snapshot=rc.resolve_targets(
                "exact", target="HOST-A", registry_snapshot=REGISTRY),
            primary_ticket="T-20260913-100000001",
            original_owner="HOST-A", receipt_to="T-20260913-100000001",
        )


# --- Routing-v2 claim: dry-run preview and the ticket_mover CLI wrapper
#     (claim_contract_current_host), the counterpart --claim-current-host
#     deliberately refuses for v2 tickets. ---

def _make_workstation_self_slot(root: Path) -> None:
    """Minimal self-slot so verify_claim_host accepts HOST-B."""
    snapshots = root / "_config-state" / "snapshots"
    snapshots.mkdir(parents=True)
    (snapshots / "workstation.json").write_text(
        json.dumps({"host": "HOST-B", "slot": "workstation"}),
        encoding="utf-8",
    )
    slot = root / "workstation"
    slot.mkdir()
    (slot / "repos.json").write_text(
        json.dumps({"host": "HOST-B", "slot": "workstation"}),
        encoding="utf-8",
    )


def _actionable_v2_ticket(tmp_path: Path) -> Path:
    """An unbound exact-target routing-v2 ticket sitting in ACTIONABLE."""
    path = make_contract(
        tmp_path, ticket_kind="transfer", target_kind="exact",
        target="HOST-B", via=None, binding_mode="required",
    )
    actionable = tmp_path / "ACTIONABLE"
    actionable.mkdir(exist_ok=True)
    moved = actionable / path.name
    path.rename(moved)
    return moved


def test_claim_contract_dry_run_previews_without_mutation(tmp_path):
    path = _actionable_v2_ticket(tmp_path)
    before = path.read_text(encoding="utf-8")

    preview = rc.claim_contract(
        path, host="HOST-B", actor="ws-actionable@HOST-B",
        dry_run=True, now="2026-08-22T09:00:00Z",
    )

    assert preview.name.endswith(".to-HOST-B.claim-HOST-B.txt")
    assert path.exists(), "dry run must not rename the ticket"
    assert path.read_text(encoding="utf-8") == before
    assert not list(path.parent.glob("*.claim-*")), "dry run must not create a claim file"

    # A real claim after the preview still works and mutates exactly once.
    claimed = rc.claim_contract(
        path, host="HOST-B", actor="ws-actionable@HOST-B",
        now="2026-08-22T09:00:00Z",
    )
    assert claimed.name == preview.name
    assert claimed.exists()
    assert not path.exists()


def test_claim_contract_current_host_claims_v2_after_verification(tmp_path, monkeypatch):
    monkeypatch.setattr(ticket_mover.socket, "gethostname", lambda: "HOST-B")
    monkeypatch.setenv("COMPUTERNAME", "HOST-B")
    _make_workstation_self_slot(tmp_path)
    path = _actionable_v2_ticket(tmp_path)

    claimed = ticket_mover.claim_contract_current_host(
        path, claim_host="HOST-B", sync_root=tmp_path,
        actor="ws-actionable@HOST-B",
    )

    assert claimed.name.endswith(".to-HOST-B.claim-HOST-B.txt")
    assert claimed.exists()
    assert not path.exists()


def test_unbound_any_host_contract_uses_v2_claim_and_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(ticket_mover.socket, "gethostname", lambda: "HOST-B")
    monkeypatch.setenv("COMPUTERNAME", "HOST-B")
    _make_workstation_self_slot(tmp_path)
    path = make_contract(tmp_path, target_kind="any", targets=[], ticket_kind="normal")
    actionable = tmp_path / "ACTIONABLE"
    actionable.mkdir(exist_ok=True)
    path = path.rename(actionable / path.name)
    assert not rc.parse_ticket_name(path.name).is_v2

    with pytest.raises(ticket_mover.HostIdentityError, match="must use claim_contract"):
        ticket_mover.claim_current_host(path, claim_host="HOST-B", sync_root=tmp_path)
    claimed = ticket_mover.claim_contract_current_host(
        path, claim_host="HOST-B", sync_root=tmp_path, actor="worker@HOST-B",
    )
    assert claimed.name.endswith(".claim-HOST-B.txt")
    assert rc.load_contract(claimed).ledger[0]["status"] == "claimed"
    rc.record_receipt(claimed, host="HOST-B", receipt=receipt("HOST-B", "sig-any-host"))
    solved = rc.complete_contract(claimed, host="HOST-B", solved_dir=tmp_path / "SOLVED")
    assert solved.name == path.name
    assert rc.contract_errors(solved) == []
    assert rc.load_contract(solved).ledger[0]["status"] == "done"


def test_claim_contract_cli_reports_file_claim_when_fallback_note_replace_fails(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ticket_mover.socket, "gethostname", lambda: "HOST-B")
    monkeypatch.setattr(ticket_mover.bach_lease, "claim_lease_status",
                        lambda *args, **kwargs: (False, "HTTP 401"))
    _make_workstation_self_slot(tmp_path)
    path = _actionable_v2_ticket(tmp_path)
    ticket_note.update_ticket_note(path, status="ACTIONABLE")
    claimed = path.with_name(f"{path.stem}.claim-HOST-B.txt")
    note_os = Mock(wraps=ticket_note.os)
    note_os.replace.side_effect = PermissionError(13, "Access is denied", None, 5)
    monkeypatch.setattr(ticket_note, "os", note_os)

    try:
        result = ticket_mover._cli([
            "--claim-contract-current-host", str(path), "--host", "HOST-B",
            "--sync-root", str(tmp_path), "--agent", "ws-actionable@HOST-B",
        ])
    finally:
        assert list(path.parent.iterdir()) == [claimed]
        view = rc.load_contract(claimed)
        assert view.fields["CLAIMED_BY_HOST"] == "HOST-B"
        assert json.loads(view.fields["SYSTEM_LEDGER"])[0]["status"] == "claimed"
        assert not rc.contract_errors(claimed)
        content = claimed.read_text(encoding="utf-8")
        assert "STATUS:        ACTIONABLE" in content
        assert "Claim ohne Lease" not in content

    output = capsys.readouterr()
    assert result == 0
    assert output.out == f"CLAIMED: {claimed}\n"
    assert "Fallback VERLAUF note was not written" in output.err
    note_os.replace.assert_called_once()


def test_claim_contract_current_host_dry_run_leaves_ticket_unclaimed(tmp_path, monkeypatch):
    monkeypatch.setattr(ticket_mover.socket, "gethostname", lambda: "HOST-B")
    monkeypatch.setenv("COMPUTERNAME", "HOST-B")
    _make_workstation_self_slot(tmp_path)
    path = _actionable_v2_ticket(tmp_path)

    preview = ticket_mover.claim_contract_current_host(
        path, claim_host="HOST-B", sync_root=tmp_path,
        actor="ws-actionable@HOST-B", dry_run=True,
    )

    assert preview.name.endswith(".claim-HOST-B.txt")
    assert path.exists()
    assert not list(path.parent.glob("*.claim-*"))


def test_claim_contract_current_host_refuses_legacy_ticket(tmp_path, monkeypatch):
    monkeypatch.setattr(ticket_mover.socket, "gethostname", lambda: "HOST-B")
    monkeypatch.setenv("COMPUTERNAME", "HOST-B")
    _make_workstation_self_slot(tmp_path)
    verified_queue(tmp_path)
    actionable = tmp_path / "ACTIONABLE"
    actionable.mkdir(exist_ok=True)
    legacy = actionable / "T-20260827-123456789.txt"
    legacy.write_text("unchanged\n", encoding="utf-8")

    with pytest.raises(ticket_mover.HostIdentityError, match="claim-current-host"):
        ticket_mover.claim_contract_current_host(
            legacy, claim_host="HOST-B", sync_root=tmp_path,
            actor="ws-actionable@HOST-B",
        )

    assert legacy.read_text(encoding="utf-8") == "unchanged\n"


# --- Follow-up to the review of #59: the dry run must take the same gates and
#     report the same path as the real claim, and the CLI must refuse cleanly. ---

def test_claim_contract_dry_run_reports_final_name_for_expired_binding(tmp_path):
    path = make_contract(tmp_path, via="claude", binding_ttl=1)

    preview = rc.claim_contract(
        path, host="HOST-A", actor="codex-after-expiry", runner="codex",
        resolver=resolver, now="2026-08-24T00:00:00Z", dry_run=True,
    )
    assert path.exists()
    assert ".via-" not in preview.name

    claimed = rc.claim_contract(
        path, host="HOST-A", actor="codex-after-expiry", runner="codex",
        resolver=resolver, now="2026-08-24T00:00:00Z",
    )
    assert claimed.name == preview.name


def test_claim_contract_dry_run_refuses_a_name_collision_like_the_real_claim(tmp_path):
    path = _actionable_v2_ticket(tmp_path)
    blocker = path.with_name(
        path.name.replace(".txt", ".claim-HOST-B.txt"))
    blocker.write_text("foreign file\n", encoding="utf-8")

    for dry_run in (True, False):
        with pytest.raises(ticket_mover.TicketCollisionError):
            rc.claim_contract(
                path, host="HOST-B", actor="ws-actionable@HOST-B",
                dry_run=dry_run, now="2026-08-22T09:00:00Z",
            )
    assert path.exists()
    assert blocker.read_text(encoding="utf-8") == "foreign file\n"


def test_claim_contract_dry_run_refuses_an_unverified_queue_like_the_real_claim(tmp_path):
    path = _actionable_v2_ticket(tmp_path)
    outside = tmp_path / "elsewhere" / "ACTIONABLE"
    outside.mkdir(parents=True)
    stray = outside / path.name
    path.rename(stray)

    for dry_run in (True, False):
        with pytest.raises(ValueError, match="verified ticket queue|live ticket queue"):
            rc.claim_contract(
                stray, host="HOST-B", actor="ws-actionable@HOST-B",
                dry_run=dry_run, now="2026-08-22T09:00:00Z",
            )
    assert stray.exists()


@pytest.mark.parametrize("flag", ["--claim-contract-current-host", "--claim-current-host"])
def test_claim_cli_refuses_an_unverified_queue_without_traceback(
        tmp_path, monkeypatch, capsys, flag):
    monkeypatch.setattr(ticket_mover.socket, "gethostname", lambda: "HOST-B")
    monkeypatch.setenv("COMPUTERNAME", "HOST-B")
    _make_workstation_self_slot(tmp_path)
    if flag == "--claim-contract-current-host":
        path = _actionable_v2_ticket(tmp_path)
    else:
        verified_queue(tmp_path)
        (tmp_path / "ACTIONABLE").mkdir(exist_ok=True)
        path = tmp_path / "ACTIONABLE" / "T-20260827-123456789.txt"
        path.write_text("unchanged\n", encoding="utf-8")
    outside = tmp_path / "elsewhere" / "ACTIONABLE"
    outside.mkdir(parents=True)
    stray = outside / path.name
    path.rename(stray)

    code = ticket_mover._cli([
        flag, str(stray), "--host", "HOST-B", "--sync-root", str(tmp_path),
        "--agent", "ws-actionable@HOST-B",
    ])

    assert code == 1
    assert capsys.readouterr().out.startswith("REFUSED:")
    assert stray.exists()


@pytest.mark.parametrize("other", [
    ["--verify-claim-host", "HOST-B"],
    ["--claim-current-host", "T-20260827-123456789.txt"],
    ["--freigabe-status", "T-20260827-123456789.txt"],
])
def test_claim_contract_cli_cannot_be_combined_with_another_operation(tmp_path, other):
    path = _actionable_v2_ticket(tmp_path)

    with pytest.raises(SystemExit) as excinfo:
        ticket_mover._cli([
            "--claim-contract-current-host", str(path), "--host", "HOST-B",
            "--sync-root", str(tmp_path), "--agent", "ws-actionable@HOST-B",
            *other,
        ])

    assert excinfo.value.code == 2
    assert path.exists()
    assert not list(path.parent.glob("*.claim-*"))


def test_release_refused_rename_leaves_claimed_file_byte_identical(tmp_path):
    """T-20261129-362471682: fields used to be released BEFORE the rename was known to work."""
    path = make_contract(tmp_path, via="claude")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker", runner="claude", resolver=resolver)
    before = claimed.read_bytes()
    (claimed.parent / claimed.name.replace(".claim-HOST-A", "")).write_text("occupant", encoding="utf-8")  # unclaimed name is taken
    for _ in range(2):  # a retry must hit the same refusal, not "only the current claimed host may release"
        with pytest.raises(ticket_mover.TicketCollisionError):
            rc.release_contract(claimed, host="HOST-A")
        assert claimed.read_bytes() == before
    assert sorted(p.name for p in tmp_path.glob(".*.tmp")) == []


def test_complete_refused_move_leaves_claimed_file_byte_identical(tmp_path):
    path = make_contract(tmp_path, target_kind="exact", target="HOST-A", targets=None)
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker")
    rc.record_receipt(claimed, host="HOST-A", receipt=receipt("HOST-A", "sig-a"))
    before = claimed.read_bytes()
    solved_dir = tmp_path / "SOLVED"
    solved_dir.mkdir()
    (solved_dir / claimed.name.replace(".claim-HOST-A", "")).write_text("occupant", encoding="utf-8")
    with pytest.raises(ticket_mover.TicketCollisionError):
        rc.complete_contract(claimed, host="HOST-A", solved_dir=solved_dir)
    assert claimed.read_bytes() == before


def test_move_failing_after_preflight_restores_original_bytes(tmp_path, monkeypatch):
    path = make_contract(tmp_path, via="claude")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker", runner="claude", resolver=resolver)
    before = claimed.read_bytes()
    real_move = ticket_mover.move_ticket

    def racing_move(*args, dry_run=False, **kwargs):
        if dry_run:
            return real_move(*args, dry_run=True, **kwargs)
        raise ticket_mover.TicketCollisionError("lost the race")

    monkeypatch.setattr(ticket_mover, "move_ticket", racing_move)
    with pytest.raises(ticket_mover.TicketCollisionError):
        rc.release_contract(claimed, host="HOST-A")
    assert claimed.read_bytes() == before

def test_rollback_never_overwrites_a_foreign_writers_change(tmp_path, monkeypatch):
    """move_ticket aborts with "source changed during move" when someone else edited the source."""
    path = make_contract(tmp_path, via="claude")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker", runner="claude", resolver=resolver)
    real_move = ticket_mover.move_ticket
    foreign = b"foreign writer was here"

    def foreign_edit_move(*args, dry_run=False, **kwargs):
        if dry_run:
            return real_move(*args, dry_run=True, **kwargs)
        Path(args[0]).write_bytes(foreign)
        raise RuntimeError("source changed during move, aborting without deleting it")

    monkeypatch.setattr(ticket_mover, "move_ticket", foreign_edit_move)
    with pytest.raises(RuntimeError, match="source changed"):
        rc.release_contract(claimed, host="HOST-A")
    assert claimed.read_bytes() == foreign


def test_rollback_keeps_source_equal_to_target_when_only_the_unlink_failed(tmp_path, monkeypatch):
    path = make_contract(tmp_path, via="claude")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker", runner="claude", resolver=resolver)
    real_move = ticket_mover.move_ticket

    def copy_then_unlink_fails(*args, dry_run=False, **kwargs):
        planned = real_move(*args, dry_run=True, **kwargs)
        if dry_run:
            return planned
        planned.write_bytes(Path(args[0]).read_bytes())  # copy done and verified ...
        raise PermissionError("source.unlink() refused by a cloud lock")  # ... delete refused

    monkeypatch.setattr(ticket_mover, "move_ticket", copy_then_unlink_fails)
    with pytest.raises(PermissionError):
        rc.release_contract(claimed, host="HOST-A")
    target = claimed.parent / claimed.name.replace(".claim-HOST-A", "")
    assert claimed.read_bytes() == target.read_bytes()  # not a duplicate with a contradicting claim


def test_preflight_runs_before_any_write(tmp_path, monkeypatch):
    path = make_contract(tmp_path, via="claude")
    claimed = rc.claim_contract(path, host="HOST-A", actor="worker", runner="claude", resolver=resolver)
    (claimed.parent / claimed.name.replace(".claim-HOST-A", "")).write_text("occupant", encoding="utf-8")

    def no_write(*_args, **_kwargs):
        raise AssertionError("ticket written although the rename was refused")

    monkeypatch.setattr(rc, "_atomic_write_bytes", no_write)
    with pytest.raises(ticket_mover.TicketCollisionError):
        rc.release_contract(claimed, host="HOST-A")


def test_claim_with_refused_second_rename_writes_nothing(tmp_path):
    """Expired binding: the claim drops .via in a second rename; a taken final name must refuse up front."""
    path = make_contract(tmp_path, via="claude", binding_ttl=1)
    before = path.read_bytes()
    final = path.name.replace(".via-claude", "").replace(".txt", ".claim-HOST-A.txt")
    (path.parent / final).write_text("occupant", encoding="utf-8")
    with pytest.raises(ticket_mover.TicketCollisionError):
        rc.claim_contract(path, host="HOST-A", actor="late", runner="claude",
                          resolver=resolver, now="2026-08-24T00:00:00Z")
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.glob("*claim-HOST-A*")) == [final]


def test_claim_of_expired_binding_without_via_needs_no_second_rename(tmp_path):
    path = make_contract(tmp_path, via="claude", binding_ttl=1)
    normalized = rc.normalize_expired_binding(path, now="2026-08-24T00:00:00Z")
    claimed = rc.claim_contract(normalized, host="HOST-A", actor="late",
                                now="2026-08-24T00:00:00Z")
    assert claimed.name.endswith(".claim-HOST-A.txt") and ".via-" not in claimed.name
    assert rc.load_contract(claimed).fields["CLAIMED_BY_HOST"] == "HOST-A"

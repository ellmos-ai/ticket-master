# Changelog

All notable changes to ticket-master are documented here.

## [Unreleased]

### Preserve file claim results when fallback logging fails (T-20261201-169184935)

- An access error or a transient queue refusal while writing the fallback note could
  abort the claim command after the ticket had already been claimed. Both commands
  now return the claimed path and warn on stderr if the same file still belongs to
  a verified queue. The pending BACH lease marker remains available for backfill.

### BACH lease: lease tasks stay out of the generic worker pool (T-20261129-475993187)

- `bach_lease.BachLeaseClient.acquire`: `POST /api/tasks` sends `bind_repository: false`. Before, the lead bound the
  lease task to its default repository, its generic workers accepted it as ordinary work and ran the ticket title as a
  job; each expired or returned lease handed the ticket to the next worker. Without a binding they refuse it
  (`repository_unverified`). Leads that do not know the field ignore it. Tasks created before this change keep their
  binding. Test: `tests/test_bach_lease.py::test_claim_takes_lease_then_renames_and_is_idempotent`.

### Companion quota floor: unusable `window_minutes` makes a named window unknown (T-20261129-279503568)

- `companion_dispatch._window_kind`: a window that carries `window_minutes` is classified by it alone; when the value is
  present but unusable (string, NaN, inf, bool) the window is unknown and gets the stricter of both floors,
  also when it is named `five_hour`/`5h`. Before, such a window fell back to its name and got the five-hour floor. The name
  decides only when `window_minutes` is absent or `null` (Claude's `five_hour`/`seven_day`). Not reachable from the native
  sources today (follow-up of the review of #91); test cases in `tests/test_companion_model_quota.py`.

### Companion quota floor: the threshold belongs to the window (T-20261129-448157321)

- `auditor_bridge._load_thresholds(path, window="five_hour")`: for `seven_day` it reads `thresholds_seven_day` of the
  budget guard config and, like the hook (`token_budget_guard._load_weekly_thresholds`), falls back per key to the
  weekly defaults 80/97 (`DEFAULT_WEEKLY_THRESHOLDS`), not to the five-hour value. The default call and the audit gate
  (`spar_gate`) are unchanged.
- `companion_dispatch`: a provider window is classified by its measured length. Codex reports `primary`/`secondary`
  with `window_minutes` (today `primary` = 10080, i.e. the weekly window, `secondary` = null): up to 300 minutes uses the
  five-hour floor (`100 - thresholds.sparmodus_used_pct`), 10080 minutes or more the seven-day floor
  (`100 - thresholds_seven_day.sparmodus_used_pct`). The name (`five_hour`/`5h`, `seven_day`/`7d`/`weekly`, as Claude
  reports them) is only used when no usable `window_minutes` is given. A window that cannot be classified and the
  top-level `remaining_percent` are measured against the stricter of both floors (fail-closed; before, they got the
  five-hour floor). With today's config both floors are 80, so nothing changes in practice; the refusal message names
  the seven-day floor when it differs.
- Tests in `tests/test_companion_model_quota.py` (Codex `primary` of 10080 minutes first; 5h 80 / 7d 60; slot order;
  minutes over name; unknown windows and top-level; weekly defaults without a section).

### Companion: Codex child runs in `workspace-write` (T-20261129-312552690, source review A5)

- `companion_dispatch`: the AgentLauncher child of a Codex companion starts with `permission_mode="workspace-write"`
  (writes only in the SDK work tree, network off, no prompts) instead of `restricted`, which started Codex without
  sandbox flags. Other providers stay `restricted`.
- No key for extra writable directories: that is a rights decision that is still open. Writes are limited to the SDK
  work tree and the launcher's standard temp directories (negative control in
  `tests/test_companion_workspace_write.py`, incl. the real launcher argv where `agent_launcher` is importable).
- Docs (DE/EN) describe the mode; `umbruch` is no longer listed
  under "blocked until" in `SESSION_PROFILE.*.md` (#89 review follow-up).

### Session profile: `umbruch` can be cleared per area (T-20261129-312552690)

- `session_profile.AREA_ACTIVATABLE` now includes `umbruch`: since A15 (#87, merged and second-reviewed) it is
  report-only (`umbruch.mode`, rule text) and blocks or publishes nothing, so `active_areas` may name it under
  `runtime_compatibility: pending`. `companion` and `audit` stay rejected per area (they start agents / open source-review
  conditions A10/A11) and remain reachable only through the global `active`. Error text, docs (DE/EN) and tests updated.

### Companion: per-role model and effort (T-20261128-991482286, source review A4)

- New profile field `settings.companion.role_models` (`{taskwriter|tasksolver|maintainer: {"model", "effort"}}`,
  validated in `session_profile`). `dispatch_companion` uses an entry instead of TASKPLAN's model/effort (provider and
  role are still checked against TASKPLAN; without an entry nothing changes). Fail-closed before the attempt: the model
  is `low-medium` and matches the admission; the effort is in the model's `effort_levels` (no `xhigh` for gpt-6-luna) and
  at most the `reasoning_effort` ceiling of its `worker`/`light_worker` tier (higher ceiling if in both; none = stop).
- Matrix hardening (#85 review): a malformed matrix (`tiers`/`providers` as a list, `models` not a list, ...) is a clean
  `ValueError`; docs state that only a tier's `model_id` counts (not `reviewer_model_id` / `alt_model_id`).
- Tests in `tests/test_companion_role_models.py`; the shared matrix fixture now carries `effort_levels` and tier ceilings.

### umbruch: interactive vs automation (T-20261128-991482286, source review A15)

- Prompt (c8) DE/EN: an interactive run executes merge and deploy in the same turn after a publication-linked approval and
  proves it live; an automation run takes only the slow path (PR, second review or bot merge, live with the next regular
  deploy run) and never publishes immediately.
- `session_boot.py --report` returns `umbruch.mode` (`interactive` default; `automation` via `--automation` or
  `TM_AUTOMATION=1`, unclear values count as automation), a mode-specific `rule` and `gate: false`. Information only:
  it blocks and publishes nothing. The former `rule` text moved to `umbruch.approval`.
- The prompt, the report text and the docs now carry the whole rule "publish: interactive immediately, automation slowly":
  scope (repos whose live state comes from their own deploy step from `main`, e.g. `umbruch-website`), "a merge into `main`
  counts there as a delayed publication", and "changes that need approval must not sit open as a mergeable PR before the
  approval; use a branch without a PR or a closed PR". The slow path applies to already approved changes only.
- The report key `umbruch.rule` now carries the mode-specific text; the former text is `umbruch.approval` (no consumer in
  the repo, `~/.claude`, `_control-center` or task-master).
- Tests in `tests/test_umbruch_mode.py` (contract sentences DE/EN, report text, docs).

### Resolver-only run for old companion attempts (T-20261128-991482286)

- New `python lib/session_boot.py --reconcile-companion` (`companion_dispatch.reconcile_attempts`): runs the automatic
  resolver over all unregistered attempts under the dispatch lock and never starts anything (no admission, no TASKPLAN, no
  `AgentLauncher.start`). Same rules and log as the resolver inside `dispatch_companion`, so attempts without an
  `elevated` field are resolved only by an elevated run. Result: `abandoned` / `blocked` per attempt (with hint); one
  blocked attempt does not hide the others.
- The documented way out for old attempts is this command instead of an elevated dispatch (which would have started an
  elevated companion).

### Companion: model class from the role matrix, quota floor (T-20261128-991482286, source review A6/A7)

- `companion_dispatch`: the model class is derived from the canonical role matrix (`models.local.json`, schema 1.x,
  tiers `worker`/`light_worker` = low-medium) instead of the controlling agent's attestation. Unknown/deprecated model,
  model without a tier, unsupported schema, missing or unreadable file stop before the attempt; a contradicting
  admission `model_class` is refused. Path: `TM_MODEL_MATRIX`, `settings.companion.model_matrix`, host-neutral defaults.
- The quota gate uses the audit gate's thresholds (same loader, `sparmodus_used_pct`, default 80): the remaining quota of
  every window must exceed `100 - threshold` percent, otherwise no start.
- Tests in `tests/test_companion_model_quota.py`; the shared test fixture writes a minimal matrix and pins the thresholds.

### Prompt rule "no claim, no start, not even natively" and companion doc follow-ups (T-20261128-309481012)

- Prompt step (c8) DE/EN: a companion may only be started after a successful `--claim-companion` for exactly that session
  ID, on the SDK route and for a native agent spawn alike (source review A9); missing runtime/model/slot/quota now means
  "do not acknowledge and do not start".
- `docs/COMPANION_DISPATCH.de.md` and new `.en.md` summary: the way out for old attempts without an `elevated` field
  (only an elevated resolver run resolves them) and the no-claim-no-start rule.
- Scope: the rule covers only the automatic role companion; an explicit `spawn` from the role menu and the ticket-series
  companion pattern are expressly not affected (second review).
- Contract test pins the rule in both prompt languages and the elevated way out in both docs.

### One source of truth for the audit verdict (T-20261128-309481012, source review A10)

- Boot step (c6) `auditor_bridge.py --check` and the session report (c8) used different `enabled` sources
  (`auditor_bridge.enabled` = disabled vs. forced on = spawn). `auditor_bridge._bridge_config` now takes `enabled` from the
  session profile's effective `audit.enabled` (wish and runtime clearance; invalid profile = disabled) and only falls back
  to `auditor_bridge.enabled` when no profile exists. `report()` no longer forces `enabled=True` and returns the same
  verdict shape (`action: disabled` with a reason instead of `disabled-by-profile`). The `--manual` codeword path is unchanged.
- Prompts DE/EN (c6, c8) describe the single source.

### Companion: automatic resolver for unregistered start attempts (T-20261128-309481012)

- `companion_dispatch`: an attempt with no AgentLauncher registry record and no acceptance evidence no longer blocks every
  later dispatch of the OS user forever (source review A2). Under the dispatch lock it is marked `abandoned` and logged
  (`.companion-reconcile.log`) only if it is older than 15 minutes, names its work dir/cwd, and a complete process scan
  finds no live child created since the attempt (command line carries the dispatch name, or cwd inside the work dir).
  Live, unknown (psutil missing, unreadable own process) or recent state stays blocked: no double start. The claim itself
  is never restarted.
- Elevated children: a process with an unreadable owner created since the attempt makes the scan `unknown` unless the
  attempt was explicitly not elevated (`elevated: false`, recorded at start) or the resolver itself is elevated; records
  without the field count as elevated.
- The reconcile log names the resolver (`resolved_by`: session, pid, host) and is written (O_APPEND, fsync) before the
  attempt is marked `abandoned`; if either write fails the attempt stays blocked.
- The attempt record now follows the start: `launcher-raised`, `start-not-certified`, `ack-unavailable`, `accepted`.
- Tests in `tests/test_companion_reconcile.py`.

### Session profile: per-area activation, secret filter for attention (T-20261128-112752739)

- `session_profile`: optional top-level `active_areas` lifts the global `runtime_compatibility: pending` block for exactly
  the named read-only areas (`approval_routing`, `decision_draw`, `attention`); the requested `enabled` wish
  still has to be true. Profiles without the field behave exactly as before. Unknown names, case variants, duplicates,
  non-string elements and non-list values raise `invalid active_areas` (nothing runs); `companion`, `audit` and `umbruch`
  are rejected on purpose (open source-review conditions) and stay reachable only through the global `active`.
  Effective settings now report `active_areas`.
- `attention_report`: secret-like values (`password=`, `token:`, `api_key=`, `Authorization:`, `Bearer ...`) are replaced
  by `[REDACTED]` before a log line enters the boot report (source review A14).
- Tests for the per-area gate, the companion block, redaction, and `decision_sources` failure/unconfigured paths
  (source review A17). New docs `docs/SESSION_PROFILE.de.md` / `.en.md`.

### Error-body read reset no longer aborts lease calls (T-20261128-853588345)

- `bach_lease._urllib_transport`: a `ConnectionResetError` (or other `OSError`/timeout) while reading an HTTP error body is caught; the status code is returned with an empty body, so 401 stays 401 and `fail_open` keeps working instead of ending in a traceback.

### Lease renewal without queue root and neutral test host names

- `ticket_mover --renew-leases` without a resolvable queue root now exits `1` and renews nothing, instead of skipping the cache hygiene and renewing INBOX/UNKNOWN leases too (#72).
- Tests and README use neutral host names (HOST-A..HOST-D); `.gitignore` conflict-copy patterns keep the real names (#73).

### Confirmed BACH lease releases and explicit reasons (BACH #4221)

- Coordinate all cache writers with a short process lock and compare the current exact capability before updating or removing it; delayed HTTP replies cannot erase a replacement lease or unrelated ticket changes.

- Ticket moves, claim releases and failed claim renames now pass a closed reason code to the BACH lease release.
  The actor stays in the lease's worker identity. Missing context is recorded as `reason_not_provided`;
  the only optional detail is a validated destination cluster, never raw paths, exceptions or credentials.
- A cached capability is cleared only after a matching native release ACK or a correlated native
  `expired` / `stale_fence` denial. Completion guards, unknown 409 responses and malformed success replies keep
  the capability and report a redacted warning. A confirmed invalid lease is not reported as a successful release.
- Existing historical notes remain unchanged. Each host running the release producer must install this update.


### Review follow-ups for the BACH task-lease coupling (T-20261115-529774551)

- `CONTRIBUTING.md`, both READMEs and `SECURITY.md` no longer state `INV-LOCAL-01` / `INV-CLAIM-04` without exception:
  they name the opt-in `bach_lease` coupling (off by default).
- `bach_lease.lead_url`: `http://` is accepted silently for loopback and the 100.64.0.0/10 overlay range (Tailscale);
  any other `http://` host gets a one-line warning that the bearer token travels in clear text (use `https://`).
  It never refuses - the operator decides.
- The task id from the lead's answer (and from the local cache) is validated as a positive integer before it is put into
  a URL path; anything else is "unusable task id" and refuses the claim.
- 409 on the task create call is now a conflict (fail-closed, holder named) like 409 on the lease call; `fail_open` no
  longer skips it.

### Optional BACH task-lease coupling for claims (T-20261115-427953604)

- New `lib/bach_lease.py` (stdlib only) and config section `bach_lease` (`enabled` defaults to `false`; example in
  `config/ticket-master.config.example.json`). With `enabled: true`, `ticket_mover --claim-current-host` /
  `--claim-contract-current-host` take a lease on a task of a central task DB BEFORE the rename: 409 refuses the claim and
  names the holder, an unreachable lead or a missing token refuses it too (fail-closed; `fail_open` is an explicit
  opt-out that never overrides a 409). A failed rename hands the lease back.
- `move_ticket` into SOLVED/BLOCKED/WAITING/PARKED/USER/ACTIONABLE/INBOX and `--release-session` / `release_claim`
  release the lease (`done` / `blocked` / `return`); a move that stays in QUEUED keeps it. A failed release only warns:
  the move stays and the lease expires on its TTL. No cached lease for a ticket means no network call at all.
- `ticket_mover --renew-leases` and every VERLAUF entry written by `ticket_note` renew held leases.
- Only a cache of `lease_id`/`fence` is kept locally (`state_file`, refused inside OneDrive); the task DB is the single
  authority. The token never appears in output, logs or exception messages.
- Note on the invariants: the feature is opt-in. With it disabled the package still makes no network calls
  (INV-LOCAL-01) and uses no database for claims (INV-CLAIM-04); enabling it is a deliberate deviation by the operator.
- `tests/conftest.py` pins `bach_lease.load_config` to "disabled" so a host's real config never leaks into the suite.

### Follow-ups of the queue hardening (T-20261107-165954775, review of #53)

- The queue check now guards every writer that changes an EXISTING ticket, through one helper
  (`ticket_writer.require_ticket_in_verified_queue()`, root rule `ticket_writer.queue_root_of()`): `ticket_mover`
  (`move_ticket`, `release_claim`, `release_claims`, `mark_delegated`, therefore also `--claim-current-host` and the
  routing-v2 `claim_contract`), `ticket_note`, `ticket_freigabe` (`stamp_freigabe_id`, `mark_freigabe`) and the
  idempotent branch of `formalize_informal_entry`. Before, only the writers that create tickets verified their root,
  so a shadow queue that already existed could still be triaged. The other routing-v2 contract writers
  (`record_receipt`, `release_contract`, `complete_contract`, `normalize_expired_binding`, `refresh_resolution`) and
  `status_drift_fixer --apply` do not go through `move_ticket` first; they are checked in the three shared write
  functions of `routing_contract` (`_atomic_rewrite`, `atomic_rewrite_if_unchanged`, `_exclusive_rewrite_move`), before
  anything is written. Before, a shadow ticket was rewritten, or `complete_contract` left `STATUS: SOLVED` in a file
  that stayed where it was (found in review of #54). `ticket_audit` has no write path. The accepted queue
  kinds are unchanged (v1 marker, v2 marker from `--init-queue`, README + `_templates/TICKET.txt` contract; the live
  queue is recognised by the README contract). Tests that build their tickets straight below a temp folder now use
  `QueueTemporaryDirectory` / `verified_queue()` from `tests/queue_helpers.py`.
- `bin/ticket_master.py` reads `TICKET_MASTER_TICKETS_DIR` as well; all writers resolve the queue root in the same
  order: argument, then environment variable, then config.
- `config/ticket-master.config.example.json` and both READMEs no longer teach writing the marker by hand; they name
  `--init-queue`. Two stale README claims are corrected: the config key is `tickets_dir` (the documented `ticket_dir`
  was never read, and its example value `./tickets` is the refused fixture) and there is no config-level `queue_id`
  gate (the `queue_id` lives in the v2 marker).
- `queue_location_problem()` also refuses `<module root>/tickets/<sub>`. Other ancestors are deliberately not checked:
  a queue may live anywhere below a project folder, and the repository's own tests run in `.pytest_temp` inside the
  checkout, i.e. below a module root.

### Queue hardening after the shadow-queue incident (T-20261107-847936256)

- The queue marker is created only by the command `python bin/ticket_master.py --init-queue <path>`. It writes a
  `ticket-master-queue-v2` marker with a `queue_id`, creation time, host and root; a hand-written `v2` marker without a
  valid `queue_id` is rejected. The error of the queue check now names the command instead of explaining how to write
  the marker by hand (that advice turned the mirror's fixture folder into a second live queue on 2026-09-09).
  Existing queues keep working unchanged: the legacy `v1` marker and the README + `_templates/TICKET.txt` contract.
- A folder inside a module/mirror tree is never a queue, with or without marker: the folder or its parent carries
  `ellmos-module.v2.json` or `REPO.pointer.json`, or a path component is `.MODULES`
  (`ticket_writer.queue_location_problem()`, applied by every writer and by `--init-queue`).
- `bin/ticket_master.py` no longer falls back to `<repo>/tickets` (the test fixture) when `tickets_dir` is missing:
  pass `--tickets-dir` or set `"tickets_dir"` in `config/ticket-master.config.json`.

### Pfad B: Bilingual sequence documentation (original PR48, 2026-11-01)

- Preserve the original bilingual sequence diagrams with separate complete Mermaid fences and stage names bound to the canonical workflow prompt.
- Keep the SBOM index date tied to the referenced audited artifact; retain current main inventory, verification counts and version without claiming a new audit.

### Auditor bridge dedup

- `findings_to_tickets` links a finding to a ticket only through the exact `Finding: <id>` line that the bridge itself writes. A ticket that merely mentions the finding ID elsewhere (cross-reference) no longer suppresses creation of a never-delivered measure; this link-key rule remains separate from readback assessment.
- Harden current-readback recognition: a commit hash alone is provenance rather than measurement evidence, while commits paired with an independent count, test, command output or existing artifact remain valid. Local `location=` paths are checked against the configurable `auditor_bridge.location_base` (default: caller working directory); proven missing paths return `needs_readback` with `location not found`, while foreign-host, placeholder, network and foreign-OS paths remain syntax-only.
  A complete SHA-256 clause is independent evidence alongside a commit, while shortened hashes remain provenance only.

### Native session result window

- Preserve event widget identity, focus, fulltext selection and scroll anchors across refresh; start with compact overview/fulltext stages and place fulltext and question actions in one equal-height row.
- Add content-bound, CAS-protected result reads and unread/archive/all filters with matching topics; canonical message receipts remain the only message read authority.
- Add a red session-data action with a packaged generated black database image and an optional pinned, evidence-bound existing Lock-Master adapter without scanning, installation or service startup.

- Add a standalone Tk/ttk session feed, topic/search filters, expandable full results, passive local document links and source-bound skill/token/subagent observations.
- Add one-file versioned JSON projections, cooperative hash/revision-bound atomic producer commands, public schema/example, a usage skill and packaged platform starters. Display never changes ticket acceptance or owns message receipts.
- Add a notification view with canonical Messages-Line read receipts, explicit hash-pinned optional owner installation, idempotent observed-message ingestion, manual/default and policy-gated fulltext-open modes, unread/unknown counts, and user-click HTTPS links. No parallel receipt registry or remote transport is introduced.
- Bind displayed notification identities, threads and timestamps to the canonical owner envelope before status or acknowledgement. Isolate each approved owner import from preloaded module namespaces and reject replacement of its own cached modules.
- T411: Added an optional, one-attempt AgentLauncher SDK companion dispatcher
  bound to the existing session claim and native ACK verifier. Controller
  admissions bind fresh management/quota readbacks, slot classification, the
  configured TASKPLAN role/provider/model and task/lock/scope gates. The
  private profile and installed runtime remain separate activation gates.

### Messages-Line contract foundation

- Add retrievable text Message-Ticket records with stable ticket-style MessageIDs, ThreadIDs and one canonical ReceiptID per message; reuse `ticket_writer.draw_id()` and exclusive file creation.
- Add closed schemas and validators for delivery receipts, disabled-by-default routing modes, GUI-open acknowledgement policy, and provenance-only 24-hour/monthly log sources.
- Add a persistent, idempotent message-acknowledgement ledger that binds channel observations to the same per-message ReceiptID across restart and replay; no transport queue or retry loop is added.
- Keep `.SYNC` transport and system-gap-master reconciliation as the cross-system boundary; document GUI/server adapters as pending.

### Ticketinventur / ticket inventory

- Add a read-only `--ticket-inventory` / `--ticketinventur` entry point with raw source hashes, contiguous section ranges, ancillary/legacy coverage and explicit read failures. No provider starts or archive/status mutations.
- Add the local workflow adapter for complete semantic consolidation, active remainder preservation, reversible native archive moves and separate independent acceptance.
- Traverse queue entries through held no-follow handles, report queue alias conflicts cleanly, and include historical `_logs` files as ancillary evidence.
- Package one shared inventory CLI for source and wheel installs, resolve installed prompts, and expose the inventory library through a public module entry point.
- Close POSIX directory probes when fallback classification excludes cache and root evidence directories.


### Pfad A: Technische Hygiene, Bilingual CONTRIBUTING, CI Lifecycle & Dependabot Guard, Level 1 SBOM Re-Audit & Contract Tests (2026-10-09)

- **Bilinguale CONTRIBUTING Guidelines (EN/DE)**: Deployed canonical `CONTRIBUTING.md` defining development guidelines, Plan D local-first clone setup (`C:\_Local_DEV\repos\ticket-master`), quality gates (`pytest`, `ruff check`, `compileall`, `git diff --check`), unprivileged `RunAsInvoker` mode, all ten governance invariants `INV-LOCAL-01` through `INV-SLA-10`, canonical lock discipline, version freeze rule (`T-20260920-167562623`), and 48-hour security response SLA.
- **Automated Dependabot Lifecycle & Labels Synchronization**: Deployed `.github/dependabot.yml` for automated weekly security and dependency audits across `github-actions` and `pip` ecosystems (Mondays 06:00 Berlin time); extended `.github/labels.yml` with matching labels `dependencies`, `github-actions`, and `python`.
- **Multi-Host Cloud-Sync-, OS- und Lock-Defense in `.gitignore`**: Hardened `.gitignore` with defensive patterns against mixed casing OS metadata (`thumbs.db`, `ehthumbs.db`, `ehthumbs_vista.db`), multi-host identifiers (`*-IDEAPAD-GEI*`), agent task plans (`TASKPLAN_*.md`), and specialized canonical locks (`LOCK.dev.*`, `LOCK.antigravity.*`, `LOCK.bugsearch.*`).
- **Level 1 SBOM Re-Audit Stand 2026-10-09**: Re-audited canonical `THIRD_PARTY_LICENSES.md` and plain-text companion `THIRD_PARTY_LICENSES.txt` to Stand 2026-10-09, confirming zero runtime dependencies (`dependencies = []`), standard library core, unprivileged `RunAsInvoker` execution, Zero-Copyleft guarantee, statutory liability disclaimer (§ 521 BGB Gefälligkeitsrecht), 48h Security Response SLA, full validation of invariants `INV-LOCAL-01` through `INV-SLA-10`, and inclusion of `jsonschema` and `rfc3339-validator` in the direct development dependency tables.
- **PEP 621 Metadata Standardisierung**: Registered `Contributing = "https://github.com/ellmos-ai/ticket-master/blob/main/CONTRIBUTING.md"` in `[project.urls]` in `pyproject.toml`; hardened pytest `norecursedirs` with `.turbo`, `.nyc_output`, `.tox`; preserved strict version freeze discipline (`version = "1.12.0"`) per T-20260920-167562623.
- **RAG-Kontext & Status-Badges-Synchronisation**: Synchronized Shields.io status badges (`Verified-2026--10--09`, `Last--Checked-2026--10--09`, `pytest-666 passed`) across `README.md` and `README_de.md`; updated `llms.txt` context index (Stand 2026-10-09) with updated test count baseline and CONTRIBUTING.md reference; documented full revision in `MARKETING-LOG.txt`.
- **Vertragstest-Erweiterung**: Expanded automated contract test suite in `tests/test_metadata.py` with 8 new contract tests verifying bilingual CONTRIBUTING guidelines, pyproject Contributing URL, Dependabot lifecycle configuration, label parity, extended gitignore lock guards, Level 1 SBOM recency Stand 2026-10-09, and changelog/marketing audit recency.

### Pfad B: Discoverability, Visual Architecture, ASCII 4-View Topology & Level 1 SBOM Stand 2026-10-02 (2026-10-02)

- **Visual Architecture & ASCII Four-View Architectural Topology**: Enriched Section 06 in `README.md` and `README_de.md` with a comprehensive four-view ASCII topology projection covering [VIEW 1: CALLER RUNTIMES, CLI ENTRYPOINTS & INTAKE ADAPTERS], [VIEW 2: TICKET-MASTER SOVEREIGN TRIAGE ENGINE & ROUTING ORCHESTRATOR], [VIEW 3: RUNTIME PERSISTENCE, LIFECYCLE LEDGERS & AUDIT DIRECTORIES], and [VIEW 4: AIR-GAP DEFENSE PERIMETER, RUNASINVOKER & ZERO-EGRESS BOUNDARY] (German [SICHT 1]..[SICHT 4]).
- **18-Punkte Navigationsparität mit reziproken dualen HTML-Ankern**: Preserved complete 18-point dual anchor navigation system (`sec-01`..`sec-18` and slug aliases `1-overview`..`18-license--maintainers`) across English and German documentation.
- **Level 1 SBOM Text-Companion & Re-Audit Stand 2026-10-02**: Re-audited canonical plain-text companion `THIRD_PARTY_LICENSES.txt` and `THIRD_PARTY_LICENSES.md` to Stand 2026-10-02, verifying zero runtime dependencies (`dependencies = []`), standard library core, unprivileged `RunAsInvoker` mode, Zero-Copyleft isolation, statutory liability disclaimer (§ 521 BGB Gefälligkeitsrecht), 48h Security Response SLA, and all ten invariants `INV-LOCAL-01` through `INV-SLA-10`.
- **PEP 621 Metadata Standardisierung**: Registered `Level 1 SBOM`, `Level 1 SBOM (Text)`, and `Plain-Text License` in `[project.urls]` in `pyproject.toml`; preserved strict version freeze discipline (`version = "1.12.0"`) per T-20260920-167562623.
- **RAG-Kontext & Status-Badges-Synchronisation**: Synchronized Shields.io status badges (`Verified-2026--10--02`, `Last--Checked-2026--10--02`, `pytest-658 passed`) across `README.md` and `README_de.md`; updated `llms.txt` context index (Stand 2026-10-02) with 658 verified tests baseline and topology notes; documented full revision in `MARKETING-LOG.txt`.
- **Vertragstest-Erweiterung**: Expanded automated contract test suite in `tests/test_metadata.py` with 5 new tests for ASCII 4-view topology parity EN/DE, PEP 621 Level 1 SBOM endpoints, Level 1 SBOM recency Stand 2026-10-02, and changelog/marketing audit recency.

### Pfad A: Technische Hygiene, CI-Workflow-Härtung (auto-assign, label-sync), Level 1 SBOM (TXT) & Gitignore-Defense (2026-09-28)

- **CI-Lifecycle-Workflows & Concurrency-Härtung**: Deployed `.github/workflows/auto-assign.yml` (`actions/github-script@v7`, `timeout-minutes: 5`, least-privilege `issues: write`, `pull-requests: write`, concurrency `group: ${{ github.workflow }}-${{ github.ref }}`) and `.github/workflows/label-sync.yml` (`EndBug/label-sync@v2`, `timeout-minutes: 5`, least-privilege `issues: write`, concurrency `group: ${{ github.workflow }}-${{ github.ref }}`); added canonical `.github/labels.yml` with 11 standard triage labels from GOVERNANCE.md §4.2; hardened existing `.github/workflows/welcome.yml` and `stale.yml` concurrency groups to `${{ github.workflow }}-${{ github.ref }}` with `cancel-in-progress: true`.
- **Multi-Host Cloud-Sync-, Lock- und Cache-Gitignore-Defense**: Hardened `.gitignore` with defensive patterns against cloud-sync conflict tokens (`*-IDEAPAD*`, `*-IDEAPAD.*`, `*_WORKSTATION*`, `*_WORKSTATION-LG*`, `*-WORKSTATION.*`), OS desktop metadata (`Desktop.ini`, `desktop.ini`, `*.swp`, `*.swo`), multi-agent lock markers (`.automation-lock`), and test runner debug logs (`pytestdebug.log`).
- **Level 1 SBOM Plain-Text Inventory & Canonical NOTICE Update**: Generated canonical plain-text Level 1 SBOM in `THIRD_PARTY_LICENSES.txt` with zero-runtime dependency verification (`dependencies = []`), standard library inventory, unprivileged `RunAsInvoker` mode, Zero-Copyleft guarantee, and confirmation of invariants `INV-LOCAL-01` through `INV-SLA-10`; re-audited `THIRD_PARTY_LICENSES.md` (Stand 2026-09-28); updated `NOTICE` to explicitly cross-reference both `THIRD_PARTY_LICENSES.md` and `THIRD_PARTY_LICENSES.txt`.
- **PEP 621 Standardisierung**: Registered `Third-Party Licenses (Text)` in `[project.urls]` and included `THIRD_PARTY_LICENSES.txt` in `license-files` in `pyproject.toml`; hardened `norecursedirs` with `.hypothesis`; preserved strict version freeze discipline (`version = "1.12.0"`) per T-20260920-167562623.
- **RAG-Kontext & Status-Badges-Synchronisation**: Synchronized verification date badges (`Verified-2026--09--28`, `Last--Checked-2026--09--28`) in `README.md` and `README_de.md`; updated `llms.txt` context index (Stand 2026-09-28) with Level 1 SBOM text entry and updated test baseline; documented audit and governance invariants in `MARKETING-LOG.txt`.
- **Vertragstest-Erweiterung**: Expanded contract test suite in `tests/test_metadata.py` with 6 new automated tests verifying auto-assign and label-sync CI workflows, labels.yml configuration, plain-text Level 1 SBOM inventory, extended gitignore defenses, pyproject plain-text license URL, and changelog/marketing audit recency.

### Pfad B: Discoverability, Visual Architecture, Canonical NOTICE & 20/20 Metadata Saturation (2026-09-26)

- **Kanonische NOTICE-Attributionsdatei**: Added root `NOTICE` file formalizing Lukas Geiger as author, `ellmos-ai` family, and `open-bricks` umbrella; bound via `license-files` and `project.urls.Notice` in `pyproject.toml` and cross-referenced in `THIRD_PARTY_LICENSES.md`.
- **18-Punkte Navigationsparität mit dualen HTML-Ankern**: Implemented reciprocal dual HTML anchor system (`<a id="sec-01"></a>` through `<a id="sec-18"></a>`) across `README.md` and `README_de.md` for consistent cross-language linking and automated contract verification.
- **20/20 PEP 621 Keywords & GitHub Topics Saturation**: Saturated `keywords` in `pyproject.toml` with 20 curated terms matching remote GitHub repository topics (`agent-orchestration`, `ai-agents`, `automation`, `claude`, `claude-code`, `cli`, `cloud-sync`, `codex`, `codex-cli`, `cross-platform`, `developer-tools`, `gemini-cli`, `llm`, `multi-agent`, `multi-system`, `routing`, `task-routing`, `ticket-system`, `triage`, `workflow`).
- **Level 1 SBOM Re-Audit**: Re-audited `THIRD_PARTY_LICENSES.md` (Stand 2026-09-26) with explicit `NOTICE` attribution link, unprivileged `RunAsInvoker` mode, Zero-Copyleft guarantee, and validation of invariants `INV-LOCAL-01` through `INV-SLA-10`.
- **Shields.io Badges & RAG Context Synchronization**: Synchronized status badges across English and German READMEs (`Attribution-NOTICE-blue.svg`, `Verified-2026--09--26-blue.svg`, `Last--Checked-2026--09--26-success.svg`); updated `llms.txt` with latest verification baseline, statutory disclaimer (§ 521 BGB), and NOTICE attribution.
- **Contract Test Suite Expansion**: Added metadata contract tests in `tests/test_metadata.py` verifying canonical NOTICE attribution, 18-point dual HTML anchors `sec-01`..`sec-18`, 20/20 keyword saturation, and audit recency.
- **Strict Version Freeze Discipline**: Retained version `1.12.0` frozen per flotta-wide governance rule T-20260920-167562623.

### Pfad A: Technische Hygiene, CI-Workflow-Härtung, Stale Lifecycle & Multi-Host Gitignore (2026-09-18)

- **CI-Workflow-Bereitstellung & -Härtung**: Added `timeout-minutes: 15` and concurrency control (`cancel-in-progress: true`) to `.github/workflows/tests.yml`; deployed `.github/workflows/stale.yml` (`actions/stale@v9`, daily cron `30 1 * * *`, `timeout-minutes: 10`, concurrency group `stale`) and `.github/workflows/welcome.yml` (`actions/first-interaction@v3`, `timeout-minutes: 5`, concurrency group `welcome`).
- **Multi-Host Cloud-Sync-, Lock- und Cache-Gitignore-Schutz**: Hardened `.gitignore` against cloud sync conflict copies (`*conflicted copy*`, `* (Kopie)*`, `* (Copy)*`, `* (kopie)*`, `* (copy)*`, `*-WORKSTATION*`, `*-ASUS*`, `*-LAPTOP*`, `*-Mac Studio*`, `*-MacBook*`), canonical multi-agent locks (`LOCK`, `LOCK.*`, `LOCK*.txt`, `LOCK.permissions.json`, `LOCK.user.*`, `LOCK.until.*`, `LOCK.condition.*`, `uv.lock`, preserving `!package-lock.json`), and test/coverage caches (`.coverage`, `.coverage.*`, `htmlcov/`, `.hypothesis/`, `.turbo/`, `.nyc_output/`, `.tox/`, `.mypy_cache/`).
- **Pytest-Konfigurationshärtung**: Configured `minversion = "7.0"` and explicit `norecursedirs` in `pyproject.toml` under `[tool.pytest.ini_options]`.
- **Lokales Marketing- & Governance-Log**: Documented technical hygiene audit, invariants, and guardrail additions in `MARKETING-LOG.txt` (2026-09-18).
- **Drittanbieter-Lizenzinventar & Governance-Audit**: Re-audited `THIRD_PARTY_LICENSES.md` (Stand 2026-09-18) confirming 0 runtime dependencies, unprivileged `RunAsInvoker` mode, Zero-Copyleft guarantee, and invariants `INV-LOCAL-01` through `INV-SLA-10`.
- **Vertragstest-Suite-Ausbau**: Added comprehensive contract tests in `tests/test_metadata.py` verifying CI timeouts, concurrency, workflow presence, extended gitignore defenses, pytest configuration, and changelog recency.

### Unicorn Web/Tray Adapter (2026-09-16)

- Added the inert, framework-neutral `lib/unicorn_adapter.py` boundary with
  an accessible public form, preview and receipt-only web dispatch, and shared
  Tray preview/submit helpers. Internal worker, task, claim, model, lock,
  transport and runtime controls remain outside the public surface.

### Trithon/Muschelgrund Phase 0 contracts (T-20260916-735219043)

- Added four closed Draft 2020-12 schemas for the ticket-master → Trithon task
  projection, Trithon → agents-heart dispatch, Trithon → ticket-master outcome
  proposal, and accepted completion → Muschelgrund fact projection.
- Added a leaf-complete `route-intent.v1` mapping and an evidence-labelled map
  of the existing BACH-HERZ-01 assignment seam. Missing capability, budget and
  replay checks remain explicit Phase-3 adapter gates rather than being
  reported as already implemented.
- Added synthetic initial, retry and error fixtures plus contract tests for
  stable idempotency, duplicate receipts, revision/epoch mismatch, rights and
  budget expansion, lifecycle authority and privacy leakage. No Trithon
  runtime, host service, Salt state, push or deployment is included.
- Source distributions and wheels include the schemas, fixtures and Phase-0
  contract guide under `share/ticket-master/`; they are data contracts, not an
  imported runtime package.
- The cross-platform test workflow now installs the repository's declared
  `[dev]` extra, so Draft 2020-12 validation runs on every supported Python/OS
  matrix entry instead of relying on an undeclared host package.
- Independent review hardening binds every ticket/task/dispatch/assignment and
  receipt identifier end to end, resolves Muschelgrund acceptance against the
  ticket-master canon, recomputes privacy and idempotency gates, rejects stale
  publisher sequences, and pins complete outcome tuples plus RFC 3339 checks.

### Trithon/Muschelgrund Phase 1: lokaler Shadow-Modus (2026-09-16)

- Added `lib/trithon_shadow.py`, a standard-library-only, pointer-only SQLite
  projection for explicit route-intent, Phase-0 task-projection, and
  outcome-receipt sources.
- Imports, full rebuilds, checkpoints, task history, receipt reconciliation,
  crash rollback, and concurrent idempotence are covered by focused tests.
- Delivery envelopes require an explicit trusted-publisher allowlist and
  monotonic publisher epoch/sequence checkpoints; future database versions,
  foreign publishers, stale deliveries, and raw mock evidence fail closed.
- The mock executor is synthetic and local; the module never reads ticket
  bodies, mutates ticket status, starts a process, contacts Ollama, or delivers
  transport. Productive BACH/Salt/live-database execution remains outside this
  Phase-1 boundary.

### Pfad B: Discoverability, Target Personas, Comparative Matrix & 18-Point Architecture (2026-09-16)

- **Target Personas & SEO Discovery**: Added 4 target personas (`[PERSONA-01]` Autonomous AI Coding Agent Engineers, `[PERSONA-02]` Multi-Host DevOps Integrators, `[PERSONA-03]` Solo Developers & CLI Power Users, `[PERSONA-04]` Enterprise AI Safety & Governance Officers) with bilingual high-intent SEO queries.
- **10-Dimension Comparative Matrix**: Mapped `ticket-master` against 4 industry alternatives (Traditional Issue Trackers, Cloud AI Agent Platforms, Ad-Hoc Chatbot Prompts, Distributed Task Queues) anchored directly to 10 Governance & Runtime Invariants (`INV-LOCAL-01` through `INV-SLA-10`).
- **18-Point Quick Navigation**: Harmonized `README.md` and `README_de.md` with full reciprocal anchor parity (#1 through #18) and standardized Shields.io status badges.
- **Packaging & PEP 621 Standard**: Added URLs for `Third-Party Licenses`, `Marketing Log`, and `LLM Ready` to `pyproject.toml` and configured `addopts = "-ra -v"` in `[tool.pytest.ini_options]`.
- **Local Marketing Log**: Initialized canonical `MARKETING-LOG.txt` in repository root documenting the Pfad B audit, personas, SEO keywords, invariants, and ecosystem links.
- **License & Security Transparency**: Updated `THIRD_PARTY_LICENSES.md` and `SECURITY.md` with explicit Zero-Copyleft guarantee, unprivileged `RunAsInvoker` user-mode declaration, and the 10 Governance Invariants table.
- **Contract Test Suite Expansion**: Added metadata contract tests in `tests/test_metadata.py` verifying anchor parity, personas, matrix, invariants, and PEP 621 URLs.

### Security & Dependency Audit: Zero-Runtime Architecture, PEP 639 & SLA Hardening (2026-09-13)

- **Third-Party License Inventory**: Added `THIRD_PARTY_LICENSES.md` declaring 100% zero-runtime external dependencies (`dependencies = []` in `pyproject.toml`) and inventorying built-in Python standard library modules, optional `routing-v2` (`clutch-router`), and development tooling (`pytest`, `ruff`, `setuptools`, `build`).
- **PEP 639 Compliance**: Declared `license-files = ["LICENSE", "THIRD_PARTY_LICENSES.md"]` in `pyproject.toml`.
- **Gitignore Hardening**: Added explicit ignore patterns for runtime queue markers (`tickets/.ticket-master-queue`, `**/.ticket-master-queue`), certificate extensions (`*.crt`, `*.cert`), generic tokens/secrets (`*.token`, `*.secret`, `id_rsa*`, `id_ed25519*`), and multi-host sync conflict artifacts (`*-WORKSTATION-LG.*`, `*-ASUS-GEI.*`, `*-LAPTOP.*`, `*.sync-conflict-*`, `*.conflict`, `*.orig`, `*.rej`).
- **Security Policy & SLA Hardening**: Updated `SECURITY.md` to supported version 1.12.x, added standard response SLA (48h initial acknowledgment, 5 business days triage classification, 30 days fix plan), and introduced full bilingual German policy (`## Sicherheitsrichtlinie (Deutsch)`).
- **Automated Contract Tests**: Added `test_third_party_licenses_inventory_and_zero_dependencies`, `test_gitignore_secret_and_credential_patterns`, and `test_security_policy_bilingual_sla_and_version` in `tests/test_metadata.py`.

### Breaking (internal API): `contract_metadata()` no longer takes `ticket_id` (T-20260913-413869403)

- It was a **required** keyword-only parameter that the body never read —
  counted, exactly one occurrence in the whole function: the signature itself.
  A required parameter makes a promise; every reader assumes the ticket's ID
  ends up in the metadata. It did not. Same shape as a field nobody reads
  (T-20260830-938608207, the unchecked claim lease), one level up in the API.
- **Removed rather than used**, deliberately: the ID already lives in the
  ticket's `ID:` field and in the filename, and
  `canonical_contract_name(ticket_id, metadata)` takes it separately for
  exactly that reason. Storing it in the metadata as well would be a third home
  for one truth.
- Measured before cutting: one caller in the repo
  (`ticket_writer.create_routed_ticket`), no re-export through
  `ticket_mover`/`lib/__init__`, no `__all__` listing it, no consumer anywhere
  under `.MODULES`, and the package is not pip-installed on this host. A caller
  that still passes it gets an immediate, clearly-attributed `TypeError` —
  keyword-only arguments fail loudly, never silently. A test pins that.

### The audit reports unknown folders in the queue root (T-20260913-580105077)

- New `non_v1_folders()`, surfaced as `NON-V1-FOLDER` in the human report and
  `non_v1_folders` in `--json`. A `DONE/` folder had appeared in the live queue
  — empty, origin unknown, most likely carried in by cloud sync from another
  host — and nearly took a ticket that belonged in `SOLVED/`.
- **Nothing else catches this.** `ticket_mover` refuses NESTED destinations
  (`USER/decision`) fail-closed, but a FLAT folder with a wrong name is a
  syntactically perfect move target and passes every existing check. A ticket
  landing there is invisible to every triage glob — the same failure as the
  claimed-tickets-in-root finding of T-20260808-03, where a request marked
  "heute" sat unseen for seven days.
- "Known" is `_LIFECYCLE_SUBDIRS` (which already carries the legacy
  `PENDING`/`.USER`) plus any folder prefixed `_` or `.`. **A prefix rule, not
  a curated allow-list:** a list goes stale the moment somebody adds an
  infrastructure folder and then reports it as a finding, which trains readers
  to ignore the check. Measured against the live queue: exactly one finding,
  `DONE`.
- Report-only. An empty folder may be the start of someone else's convention;
  deciding that is not an audit run's business.

### `_unknown_subcategory`'s `cluster` parameter is typed honestly (no behaviour change)

- Annotated `str | None`, because the caller's variable is — not because None
  reaches it. `status_drift`'s first branch (`cluster not in
  _KNOWN_STATUS_CLUSTERS`) catches None and reports `unknown-status` first.
  **Verified on three broken STATUS lines** (empty, `/REVIEW`, `123 ohne
  cluster`): all three come back as `unknown-status`.
- The guard that static analysis suggests here (`if cluster is None: continue`)
  would be dead code **and worse than nothing** — it would stop reporting those
  tickets at all. A regression test now pins that they are reported.

### The agent identity is normalised once, not twice (T-20260913-695955668)

- `resolve_session_provenance()` now splits an already-qualified
  `<agent>@<host>` itself, so both value forms produce the same stamp. Two CLI
  options disagree on which form they want — `ticket_mover --agent` documents
  `claude-code@ASUS-GEI`, `ticket_writer --session-agent` wants the bare name —
  and passing one into the other produced a stamp with **two** `@` separators,
  unparsable for a machine, with nothing failing:
  `SESSION: session_… | control1@ASUS-GEI@ASUS-GEI | 2026-09-13` (really
  produced on 2026-09-13, corrected by hand).
- The split already existed — in `ticket_mover.mark_delegated` only, one level
  above. Moving it into the single function every caller passes through removes
  the copy rather than adding a second one (P-009).
- Refuses instead of guessing where a value means nothing: two different hosts
  asserted at once (a wrong host in an audit trail is worse than a failed
  call), more than one `@`, or an empty half. `SessionProvenanceError` subclasses
  `ValueError`, so `ticket_writer`'s CLI already reported it; `ticket_mover
  --mark-delegated` now catches it too and refuses without writing.
- Host comparison is case-insensitive — `asus-gei` and `ASUS-GEI` are not a
  contradiction.

### Static-analysis noise removed in `resolve_execution()` (no behaviour change)

- The clutch import bound `... as resolver`, rebinding the parameter and
  leaving it typed `Callable | None` for the whole function, so every static
  check reported the call below as a possible call on `None`. It never was: the
  import branch returns on failure, and a resolver that somehow ended up `None`
  is caught by the surrounding `except Exception` and reported as
  `registry-error:TypeError` rather than crashing. **Both verified empirically
  on 2026-09-13** — once with clutch installed (`resolved=True`) and once with
  its import blocked (`resolver-import-error:ImportError`, no crash). The
  warning was noise, but recurring noise costs every reviewer the same
  investigation, so the shape is fixed instead of re-explained: the import now
  binds its own name.

### Usecase-level matching in the domains generator, phase 1b (T-20260913-150720021)

- Each domain in `domains.json` now carries `usecase_skills[]`: skills covering
  a usecase of the BOSS itself that belong to none of its experts, and which
  therefore appeared nowhere in the output. `match_usecase_skills()` is new;
  both prompts gained the lookup as step 2 of the endpoint resolution order.
- **The rule is the strictest of the lot, and measurement is why.** Stages 0-2
  compare a component against an expert NAME or a domain id/label. A usecase is
  a sentence. A first version — any shared token between usecase and skill name
  — produced **1 correct hit and 19 wrong ones** on the live corpus (368
  skills, five bosses), all from generic nouns inside skill names: nine
  `*-care` skills attached to "plan preventive care appointments",
  `genogram-work` and `work-autonomous` to "organize work and schedules",
  `music-composer` to a description mentioning music. Requiring the FULL skill
  name to occur as whole tokens gives **1 hit, 0 false positives, and 0 skills
  whose name occurs verbatim in a usecase without being found**.
- That is exactly the bleed-over the ticket warned about: usecases ARE the
  shared boss description, cut into pieces, and matching against it attaches
  one skill to every sibling (walked back once already in T-20260711-05).
- The ticket's requested global exact-match exclusion is honoured twice: the
  pool is `fuzzy_pool_available` (already excluding every globally
  exact-matched id) and, per domain, every id already resolved as an expert or
  tool endpoint is excluded again. No skill is both.
- Purely additive: regenerated against the live corpus with identical flags,
  every pre-existing field of all five domains is byte-identical to the run
  before the change.
- **The ticket's premise is partly outdated, recorded for the next reader.**
  It names `dossier-briefing`, `location-suche` and `reiseroute` as missing
  endpoints; that TODO note is from 2026-07-04. The first two have since been
  covered by `match_tool_by_stem()` (T-20260818-137943175) as `__tool__:`
  pseudo-experts. `reiseroute` is named by no usecase at all — it corresponds
  to `route_planner.py`, whose stem no skill carries — so phase 1b does not
  reach it either, and it stays in `skill_library_bach_origin_unattached`
  where it is already visible. The one real gap phase 1b closes on today's
  corpus is `skill:assist:kalender`.

### Decision readback gate before escalating to `USER/` (T-20260913-867541218)

- New `lib/decision_readback.py`; `move_ticket()` refuses a move into `USER/`
  when the decision register already answers the ticket. Open since 2026-08-26.
- **The ticket's design question — prompt gate or code gate — is answered as
  code.** A prompt gate binds one agent's discipline; every other consumer of
  `ticket_mover` walks past it. This repo has that lesson on file twice: a
  restriction living only as prose in a system prompt gets walked past by an
  agent that has a shell, and T-20260830-938608207 found the same shape inside
  this module — a lease that existed as a field but was never read on a write
  path. A field nobody reads is a note; a rule nobody enforces is a wish. The
  prompts (both languages) describe the gate; they do not implement it.
- **Strong keys only, never free text.** The register holds 317 entries;
  matching ticket wording against titles would produce a haystack of
  near-misses and train everyone to click past it — which is how a checklist
  dies. Searched: the ticket's own ID, and every `D-YYYYMMDD-NNN` the ticket
  names.
- Three distinct states, and the distinction is the point: `checked` (index
  read, hits carry their status), `unavailable` (an index was *named* and could
  not be read → refuse; naming it means meaning it), `absent` (none named and
  none found → no gate, but the ticket records `UNGEPRUEFT`, never "open").
  This is a public tool and a foreign user has no such register, so blocking
  every escalation would be wrong — silently claiming "open" is the defect.
- An `OFFEN` register entry does **not** block: a question still awaiting the
  user is not an answered one, and blocking on it would make a follow-up
  impossible. It is logged.
- A hit that was read and does not apply is cleared with
  `--acknowledge-decision <D-ID>` (repeatable) and the acknowledgement is
  written into the ticket — naming the ID is the evidence that somebody looked.
- The protocol line is written into the **source** before the copy, so it
  travels in the same atomic move instead of needing a second write at the
  destination, which would break `move_ticket`'s own "source unchanged since
  the copy" guard. `--dry-run` writes nothing.
- The gate fires only on a real escalation into `USER/` — not on the way back
  out, and not on a rename inside `USER/` (which is what `claim_contract` does).
- Verified against the real register (read-only): the teaching case reproduces.
  `--decision-readback` on a ticket naming D-20260731-010 returns it as `DONE`
  from `DECIDED-AND-DONE.md`, titled "ControlRoom-Umbauplan: E1–E9 entschieden
  (Votum des Users)" — the decision that was submitted again as open on
  2026-08-25.
- A sub-decision ID in a ticket now also searches its parent. Tickets write
  `D-20260906-008/E01`; the register indexes the parent `D-20260906-008`.
  Searching only the written form found nothing — a false **negative**, and
  precisely the "not found" this gate exists to stop being mistaken for "open".
  Measured against the live register: the day's own decisions are booked in
  exactly that notation, so without the base key the gate would have been silent
  in the common case. The second reviewer read this point as sound; it was not.
- Whole-key matching, not substring: the old two-digit ID form
  `T-20260808-03` is a literal prefix of the nine-digit
  `T-20260808-031234567`, so a plain `in` test reports a hit on an unrelated
  ticket. A false hit is worse than no gate — it blocks a legitimate escalation
  and teaches the next person to reach for `--acknowledge-decision` without
  reading. Found while writing the review brief, fixed before review, pinned by
  two tests.
- Side finding fixed in the same pass: `config/ticket-writer.config.example.json`
  pointed `decisions-chain` at `_control-center/_DECISIONS/`, a folder that has
  not existed since the 2026-09-06 move to `_control-center/_CONTROL/_DECISIONS`
  (its MOVED stub lists "0 live references" as its removal condition). Corrected
  and the machine-readable index added alongside it.

### Hash-bound single-use approval for `USER/freigabe` (T-20260913-744071825)

- New `lib/ticket_freigabe.py` plus three `ticket_mover.py` flags:
  `--freigabe-status` (read-only), `--stamp-freigabe-id` (assign the ID so the
  user can quote it) and `--mark-freigabe --freigabe-id … --agent …` (record the
  approval). Adopted from ellmos-ai/FolderHome @ f9fdb6a
  (`confirm_master_agent_plan`), read under its judging lock, not copied; the
  origin is carried in the module docstring as the TODO required.
- Fail-closed throughout: a wrong, missing or outdated ID, a second use of the
  same one, or a ticket with no section leaves the file **byte-identical** —
  the same contract `--claim-current-host` follows. Tests assert the bytes, not
  just the exception.
- **The hash source is a dedicated `ZUR FREIGABE` section, not the AUFTRAG
  section.** AUFTRAG was the obvious candidate and does not carry: of the 17
  tickets standing in `USER/freigabe` on 2026-09-13, only 7 have real AUFTRAG
  text, 9 hold the empty placeholder and 1 has no such section. Hashing the
  whole file is worse — every VERLAUF line would invalidate the approval.
- **Existing stock is deliberately not retrofitted** (the open question in the
  ticket). Those 17 keep the formless approval they were filed under; computing
  an ID now would fake a binding that never happened, since the user never saw
  that text under that ID. They report as `legacy` and the CLI refuses to
  pretend. Verified read-only against the live queue: 17/17 `legacy`, every file
  byte-identical after the scan.
- An unfilled `<…>` placeholder counts as *no* text. Otherwise every unfilled
  ticket would carry the same ID — one shared "approval" for arbitrary content.
- Named `--mark-freigabe`, not `--mark-released` as the ticket sketched: in this
  module "release" already means handing back the host claim
  (`release_claim`/`release_contract`/`release_claims`), and a fourth unrelated
  meaning on that word would be a trap. `freigabe` matches the STATUS
  subcategory, which both documentation languages already use untranslated.
- The generated ticket template is **not** given the section — it is added when
  escalating. Both CATEGORIES docs describe the procedure; the queue template
  `tickets/_templates/TICKET.txt` documents the section shape.

### The audit reports undocumented subcategories (T-20260913-204557243)

- `status_drift()` gained an `unknown-subcategory` kind: the token after the
  slash in a STATUS value is checked against the cluster's documented
  vocabulary. Until now only the leading cluster token was compared and
  everything after it counted as "presentation", so a value nobody had ever
  agreed on passed silently.
- **The vocabulary is parsed from `docs/CATEGORIES.de.md`, not copied into the
  module.** A hardcoded list would be a second home for the same truth, and the
  pair drifts the moment the documentation grows. The values are
  language-neutral, so the German table is authoritative and a test pins the
  English one against it — if the table layout ever changes, that test fails
  before a production run does.
- **Report-only, hard.** `status_drift_fixer` is untouched and still repairs
  only `folder-mismatch`/`unknown-status`; the new finds land in NEEDS REVIEW.
  The values are not nonsense — `decision-partial` names a real in-between
  state, `uac-live-abnahme` says precisely what is being waited for. Whether
  the vocabulary should grow or the values should be aligned stays an open
  question; answering it as a side effect of an audit fix would be wrong.
- Free text is not mistaken for a subcategory. A candidate is the single token
  right after the slash, followed by end, `(`, or a separator; anything that
  continues as prose (`SOLVED / Option A vollständig belegt`) is ignored. That
  guard is the lesson of T-20260808-03, where a first audit pass reported 114
  "non-ticket files", about 100 of which were legitimate.
- A cluster missing from the table entirely (legacy `PENDING`/`.USER`) stays
  silent — "undocumented" means "not assessable" there, not "everything wrong".
  A cluster the table marks with an em dash maps to the empty set, which is a
  statement: any value there is a find.
- If the categories document cannot be read, that is said out loud as
  `subcategory-vocabulary-unavailable` rather than silently skipping the check.
- Measured on the live queue: findings go from 71 to 92, all 21 new ones
  `unknown-subcategory`, every other kind unchanged. That is **seven times the
  three deviations the ticket expected** — 17 of them sit in `SOLVED`, a
  cluster documented as having none (`local-only`, `verified`, `read-only`,
  `stage-B1`, …). The vocabulary question is therefore bigger than assumed,
  which is exactly why this change only reports it.

### The claim lease is now enforced, not just recorded (T-20260830-938608207, stage 1)

- `record_receipt()` and `complete_contract()` refuse to write once
  `CLAIM_LEASE_UNTIL` has passed. Both previously checked only *who* held the
  claim — a session killed hours earlier by a token abort or a crash kept the
  right to book half a completion into the ledger. `recover_expired_claim()`
  could clean such a claim up, but it is a janitor someone has to call, not a
  gate; that made the lease a note.
- Both paths go through one helper, `_require_live_claim()`, so the two
  identical host checks stopped being two places to forget the lease in.
- Fail-closed on a missing or unreadable lease too, not just an expired one:
  `claim_contract` always writes one, so its absence means a hand-edited
  contract. Measured before choosing the strict reading — the live queue on
  2026-09-13 held 18 v2 contracts, 2 of them claimed, both already in SOLVED
  with an expired lease, none claimed-without-lease. It breaks no standing work.
- The boundary is `<=`, mirroring `recover_expired_claim`'s `>`: at the instant
  writing stops being allowed, recovery starts being allowed — no gap where
  nobody may act, no overlap where both may.
- `release_contract()` is deliberately NOT gated. An expired holder must stay
  able to hand its claim back (`recover_expired_claim` releases through it),
  and releasing takes nothing away from anyone.
- Three existing tests were silently wall-clock-dependent: they claimed at a
  fixed 2026-08-22 timestamp and then wrote with the real "now". They now pass
  an explicit `now` inside the lease.
- **Stage 2 (the content-hash seal) is explicitly NOT part of this.** User
  decision D-20260906-008/E02 of 2026-09-11 released the time lease on its own
  and did not commission the hash; the open questions on legacy contracts and
  on the behaviour after a refused write stay with the ticket.

### Startup validation: an empty `project_roots` is now audible (tidy-up 2026-09-13)

- `bin/ticket_master.py::config_warnings()` warns on launch when
  `project_roots` is missing, empty, or not a list. GATE 1 anchors tickets to
  projects through that list; empty, it silently loses every anchor and the
  prompt only notices much later, on the first ticket it cannot place.
- Deliberately a warning, not an error: the prompt can still resolve a project
  outside `project_roots[]` through a configured `maps` knowledge source
  (retest finding B2). Blocking the launch would break that documented path.
- The provider half of the long-standing TODO point ("or provider commands are
  not found in PATH") was already implemented as the `shutil.which` guard in
  `launch_provider` and stays a hard error — without the binary nothing runs.
- README fact correction in the same pass: `<HOME>`/`<USER>` in `tickets_dir`
  are resolved in code by `lib/config_paths.py` since T-20260912-206012253, not
  by the agent. Both READMEs still claimed the agent did it for every key, and
  neither mentioned that `_TICKETS` and `TICKETS` are both accepted during the
  rename.

### Paused hosts stay out of `--target-kind all` (T-20260912-311033160)

- `lib/systems_registry.py` now reads the slot state `slot_state_check.py`
  already maintains: a `<sync-root>/<slot>/PAUSIERT.md` marker emits
  `active: false`. Without it every host counted as active, so `all` routed to
  the long-paused `SURFACE-LAPTOP` and a fork ticket would have opened a
  `SYSTEM_LEDGER` row for a machine that is out of service.
- Still nothing is invented: only the positive paused evidence sets the field.
  Absent a marker it stays out and `resolve_targets()` applies its default.
- **"Externally maintained" is not inactive.** A seed carrying `_gepflegt_von`
  merely has no sync actor of its own — `mac-studio` is a 24/7 server, and
  conflating the two would drop the strongest compute host out of routing.
  That is the exact conflation T-20260830-351639684 removed from the vacancy
  watch, and a regression test pins it.
- The marker root defaults to the seed directory's grandparent (canonical
  `<sync-root>/_inventory/systems`); `--sync-root` overrides it.

### System-registry snapshot generator (T-20260912-203012999)

- New `lib/systems_registry.py`: derives the snapshot routing schema v2
  requires (`source` / `checked_at` / `systems`) from the inventory seeds each
  host already maintains. Until now `ticket_writer.py` refused every schema-v2
  ticket with "--systems-registry is required" and nothing produced such a
  file — the only description of the format was a test fixture, so transfer
  and fork tickets were effectively unusable.
- The snapshot is derived, never authored: writing one by hand would fake the
  evidence the routing contract asks for. The existing seeds stay the single
  source (P-009, no parallel register).
- `active` is deliberately not emitted. The seeds do not record it and
  `resolve_targets()` reads it as `value.get("active", True)`; inventing the
  field would turn an absent fact into an asserted one.
- `ticket_writer.py` reads a default path from `TICKET_MASTER_SYSTEMS_REGISTRY`
  (same convention as `TICKET_MASTER_TICKETS_DIR`), so `--systems-registry` no
  longer has to be passed on every call. A missing or non-existent snapshot now
  fails with a message naming the generator instead of passing `None` on.
- Seeds carrying a UTF-8 BOM are read correctly (`surface.json` does; a plain
  utf-8 read raised there).
- Seven tests, pinned against the real `routing_contract` consumer rather than
  a copy of the expected shape, so generator and contract cannot drift apart.

### Usable split children (T-20260912-793529183)

- `lib/ticket_writer.py`: `split_ticket()` / CLI `--split-from` now produces a
  short child that REFERENCES its parent instead of embedding it. Two children
  measured on 2026-09-12 came out at 671 and 766 lines, carrying the parent's
  `STATUS:` lines — which `ticket_audit.py` reads as STATUS drift.
- `--body` is no longer silently discarded when combined with `--split-from`:
  it becomes the child's problem statement, placed ahead of the reference.
  Losing user input without a word was the more damaging half of the bug.
- `PIPELINE` and `PROJEKTORDNER` are inherited from the parent ticket instead
  of defaulting to `<offen>`, so a split child stays in its parent's project.
- The full-copy convention is kept, not removed: `include_origin_text=True`
  (CLI `--split-include-origin`) still embeds the parent's wording
  byte-identical. It is no longer the default because splitting, unlike
  `--from-file`, leaves the source file in place — the precedent
  (T-20260830-167725484, "never rewrite the wording") protects a source that
  is about to be replaced, which is not the case here.

### Delegation marker ownership (T-20260909-537604869)

- `lib/ticket_mover.py` now recognizes only left-aligned standalone
  `DELEGIERT_AN:` fields and the documented left-aligned dated history form
  as live delegation markers. Indented historical quotations no longer hold
  a claim or get overwritten by `--mark-delegated`; updating a real marker
  replaces only its agent token and preserves its prefix, spacing and status
  suffix. Regression fixtures cover quoted-only, standalone, mixed and dated
  forms.

### Informal intake and boot-menu role spawn (T-20260830-145228426, T-20260830-446089912)
- `lib/ticket_writer.py`: new `formalize_informal_entry()` / CLI
  `--from-file [--submitter <name>]` (Entscheid 3A) turns a formless
  `INBOX/` file (no `T-` prefix) into a regular ticket — prepends a header,
  keeps the wording byte-identical in an "ORIGINALTEXT (unveraendert,
  massgeblich)" block, archives the source to `INBOX/_formalisiert/` (never
  deletes it). Idempotent: a source already named by an existing ticket is
  not re-filed. `--title` is no longer required when `--from-file` is set.
- `lib/ticket_audit.py`: `audit()` gains report key `informal_entries`
  (formless `INBOX/` files, no longer counted under `non_ticket_files`) and
  a new `lint()` / CLI `--lint` — required fields (ID/TITEL|TITLE/
  ERSTELLT|CREATED/STATUS), STATUS vocabulary (via
  `parse_lifecycle_status`), and duplicate section headings
  (PROJEKT-ZUORDNUNG/PROBLEMBESCHREIBUNG/LOESUNG pasted in twice). Reports
  only, never repairs. Tests: `tests/test_ticket_writer_from_file.py`,
  `tests/test_ticket_audit_informal_and_lint.py`.
- New `lib/boot_menu.py` (Entscheid 5A): pure data functions for the
  role-spawn menu offered at the end of the boot sequence —
  `parse_mode()` ("<roles>:<instances>" notation plus the aliases
  `3 in 1`/`3in1`/`3x3`/`only1`/`only2`), `list_models()` (`clutch models
  --json`, else a visible fallback to this config's `providers`),
  `self_model()` (a harness self-declaration from `$TM_MODEL`/config, else
  `unknown` — never guessed), `build_spawn_orders()` (unified N:1 and
  one-per-role N:N spawn-order data objects; window vs. supervised-companion
  execution), and `offer()` / CLI `--offer`. Starts no process, window or
  subagent itself. Tests: `tests/test_boot_menu.py`.
- Prompts (DE/EN), STARTUP SEQUENCE: new step (c7) counts and formalizes
  informal entries as part of intake; (c5) gains the role-spawn-menu offer
  (example: `spawn 3:1 sonnet` / `spawn only1 tasksolver`) plus a
  companion-pattern note on supervision, alongside the existing auditor
  codeword. LOGGING section notes that a formless `INBOX/` file awaits
  formalization, not a log entry.

### Fail-closed queue-root identity (T-20260831-333760321)

- `ticket_writer.create()` and `create_routed_ticket()` now validate queue
  identity before any directory creation. A root needs either the exact
  `.ticket-master-queue` v1 marker or an existing contract-bearing `README.md`
  plus `_templates/TICKET.txt`; wrong paths and the bundled fixture fail
  closed instead of growing a parallel `INBOX/` tree.
- Example configs point to an explicit home-directory live queue instead of
  `./tickets`, which remains a read-only repository fixture. EN/DE docs define
  the marker and compatibility contract.
- Regression coverage includes a completely missing path, a fixture-like root
  with only `_templates`, marker-backed queues and the existing README/template
  compatibility path. Combined verification after the informal-intake rebase:
  314 tests plus 13 subtests.

### Booking duty and STATUS drift audit (T-20260830-517795746)
- `lib/ticket_audit.py`: new read-only check `status_drift()` and report key
  `status_drift` — flags `folder-mismatch` (STATUS cluster names another
  lifecycle folder), `unknown-status` (first token is no cluster, e.g.
  `GELOEST`, `/REVIEW`) and `missing-status`; root counts as INBOX, `OPEN` is
  the documented legacy alias. Human output gains a `STATUS-DRIFT` section.
  First live run against the production queue: 130 findings, almost all
  historical `SOLVED/` entries left on `QUEUED`/`PENDING`. Reports only,
  never repairs. Tests: `tests/test_ticket_audit_status_drift.py`.
- Prompts (DE/EN), section LOGGING: booking duty — a status-quo decision
  ("keep as is") is booked like any other answer; recovery after an abort
  is an ID-by-ID reconciliation, not a summary; after every
  `ticket_mover.py` move the STATUS line is updated by the caller (the mover
  does not touch it).

## [1.12.0] — 2026-08-30

### Auditor bridge (`system-auditor` integration)

- New `lib/auditor_bridge.py`: an opt-in bridge to the sibling
  `ellmos-ai/system-auditor` module. Four independently testable functions —
  `detect_auditor()` (presence via CLI-on-PATH or importable package, never a
  guessed path), `due_check()` (asks system-auditor's own `time-token`/
  `next-domain`/`reports` for due-ness — never recomputes its window/rotation
  logic), `spar_gate()` (three-valued sparmodus read: `off`/`on`/`unknown`;
  `unknown` never collapses to `off`), and `findings_to_tickets()` (turns
  `findings/*.md` into draft INBOX tickets, deduplicated on the finding's own
  ID, dry-run by default). Plus a `--check`/`--findings-to-tickets` CLI
  (T-20260830-948243522).
- `config/ticket-master.config(.example).json` gain an `auditor_bridge` block
  (`enabled` defaults to `false`; `min_interval` is cadence documentation
  only and is deliberately NOT consulted by `decide()` — system-auditor's own
  time-grid already governs due-ness, a second cadence store would be the
  parallel standard this ticket's investigation explicitly ruled out).
- `prompts/TICKET-MASTER.de.md` / `.en.md`: new step (c6) runs the bridge's
  `--check` once at boot and spawns a *supervised* system-auditor run on
  `spawn` (collect the result, review findings, `--findings-to-tickets
  --apply`); one visible note (never silence) on `disabled`/`absent`/
  `unknown`. Step (c5)'s short help gains one line for the manual codeword
  (`audit!` by default, `auditor_bridge.codeword`), which spawns regardless
  of the time trigger or due-ness but still respects the sparmodus gate.
- Added `tests/test_auditor_bridge.py` (30 tests: three-valued sparmodus gate
  incl. missing/corrupt state and stale-off override, `due_check()`'s report
  matching, `decide()`'s combination logic with a mocked auditor, and
  `findings_to_tickets()`'s dry-run dedup) — no real subprocess/auditor call.
  Full verification: 275 tests plus 13 subtests.

### TM shorthand + boot short-help

- New optional shorthand notation for the user<->ticket-master chat interaction
  (`in:`/`go:` intake gate, `-> a -> act -> r:<format>` pipeline stages, `-d`
  decision-shot modifier). Free text remains valid at all times; unknown or
  malformed notation is treated as free text, never as an error
  (T-20260825-651477920).
- `prompts/TICKET-MASTER.de.md` / `.en.md`: new step (c5) prints a short,
  one-time help block right before POSITION 0 — the shorthand table plus
  one-liners for `decision-shot`, `work-autonomous`, `/operator` and the
  `sparmodus`/`auto-spar`/`notaus` token-budget family.

### Fail-closed queue ID gate

- Moves to `QUEUED` now refuse a ticket ID that is already present under any
  other canonical flat lifecycle path, including legacy host suffixes and
  routing-v2 filenames. Pre-write and post-write scans preserve the source and
  remove only the newly written target if a visible race is detected
  (T-20260824-422995631).
- Added cross-folder, cross-host, legacy/routing-v2, source-only, non-queue and
  race-collision regressions. Full verification: 238 tests plus 13 subtests.

## [1.11.3] — 2026-08-22

### PEP 639 / SPDX license metadata

- Migrated `project.license` from the deprecated TOML table to the SPDX
  expression `MIT`, declared `license-files = ["LICENSE"]`, and removed only
  the deprecated `License :: OSI Approved :: MIT License` classifier.
- Raised the isolated build backend floor to `setuptools>=77.0.3`, the first
  Setuptools line with PEP 639 support. Metadata tests lock the expression,
  license file and absence of legacy forms (T-20260822-782729681).
- Built wheel and sdist without either Setuptools deprecation warning; both
  archives report `License-Expression: MIT`, list `License-File: LICENSE`,
  contain the license text and omit every `License ::` classifier.

## [1.11.2] — 2026-08-22

### Single-ticket move dry-run

- `python lib/ticket_mover.py <source> <dest-dir> --dry-run` now performs a
  real, non-mutating preview instead of silently executing the move. It keeps
  the same source, lifecycle-path and collision validation, reports
  `WOULD MOVE`, and does not even create the destination directory.
- `--dry-run` is rejected fail-closed with the mutating `--mark-delegated`
  operation. Regression tests prove unchanged source and destination bytes for
  both the normal preview and an occupied target (T-20260822-797239249).
- Full verification: 233 tests plus 13 subtests.

## [1.11.1] — 2026-08-22

### Nested lifecycle audit details

- `ticket_audit.py --json` now adds the structured
  `nested_lifecycle_details` field for every ticket hidden below a lifecycle
  subfolder. Each record contains the source path, the expected flat cluster
  target, and whether that target already exists.
- The existing `nested_lifecycle_tickets` string list remains unchanged for
  backwards-compatible API consumers. Human-readable output includes the same
  source/target/collision evidence, and the audit remains strictly read-only.
- Added collision and no-mutation regressions plus synchronized English/German
  lifecycle documentation (T-20260822-116395676).

## [1.11.0] — 2026-08-22

### Routing contract v2: transfer and multi-system tickets (2026-08-22)

- Added one provider-neutral contract for `normal`, `transfer` and `fork`
  tickets with fixed system-registry target snapshots, a per-system ledger,
  idempotent evidence receipts and an all-targets-done completion predicate.
- Added the unambiguous filename grammar
  `T-ID[.to-<target>][.via-<Clutch selector>][.claim-<HOST>].txt`. Legacy
  `T-ID.<HOST>.txt` files remain opaque legacy claims; target, execution and
  temporary lease are never inferred from one another.
- `lib/routing_contract.py` consumes only Clutch's public selector resolver,
  records its fingerprint/time/evidence and keeps unresolved selectors
  fail-closed. Required/Preferred bindings, a seven-day default TTL, explicit
  `never`, expiry-on-next-claim and per-target execution matrices are covered.
- `ticket_writer.py` now exposes a canonical routed-ticket Library/CLI API;
  `ticket_mover.py` exposes target-aware claim/release/recovery/receipt/final
  completion operations; `ticket_audit.py` reports routing, ledger, receipt and
  premature-SOLVED violations. Open-ticket listings include primary ticket,
  owner, target snapshot and compact ledger state.
- The `.SYNC` boundary remains a pure idempotent `route_intent` with ticket ID,
  target snapshot and receipt destination. No inbox/outbox, offline queue,
  retry loop, drop-zone, transport deduplication or transport lifecycle was
  added to ticket-master.
- Added 29 routing/lifecycle regressions (230 tests total) covering aliases, negative
  grammar cases, wrong-target and double claims, crash recovery, partial and
  duplicate receipts, final completion, TTL/expiry, Required/Preferred
  behavior, registry outage/recovery, execution matrices, audit findings,
  route-intent boundaries and the legacy multi-host suffix.
- Systemless `.via-...` contracts now materialize one execution ledger row on
  their first claim, so they can produce a receipt and reach the normal
  completion predicate. An evidence-free release may move that `any` contract
  to another host without turning it into a hidden target binding.
- The published wheel now contains the stable `lib` API package; the
  `routing-v2` extra pins the compatible Clutch feature line to
  `clutch-router>=0.5,<0.6`.
- Lifecycle moves now reject nested destinations such as `USER/decision`
  before creating a directory; subcategories remain STATUS metadata in the
  flat categories-v1 layout. The read-only audit reports pre-existing nested
  lifecycle tickets without migrating them (T-20260822-116395676).

### Technical Hygiene, CI Matrix & Metadata Parity (2026-08-21)

- **GitHub Actions CI Hardening:** Workflow `.github/workflows/tests.yml` um Multi-OS Matrix (Ubuntu + Windows), Python 3.13 Matrix-Support (`["3.10", "3.11", "3.12", "3.13"]`), pip Dependency-Caching und automatisiertes `ruff check .` Linting gehärtet.
- **PEP 621 Metadata & Classifiers:** `pyproject.toml` um PEP 621 Standard Classifiers (`Operating System :: OS Independent`, `Programming Language :: Python :: 3.13`) und Dokumentations-URL (`Documentation`) erweitert.
- **Automatisierte Paritätstests:** `tests/test_metadata.py` um `test_ci_workflow_integrity()` und `test_pyproject_pep621_metadata()` auf 8 Contract-Tests erweitert (8/8 passed, Gesamt-Suite 201/201 passed, 100% grün).
- **Badges & Discovery:** CI Badge und aktualisierte Python- / Test-Badges in `README.md` und `README_de.md` integriert; `llms.txt` auf Stand 2026-08-21 und 201 verifizierte Tests synchronisiert.

### Documentation and maintenance (2026-08-20)

- One-time project tidy-up closed the already-completed Pytest-integration
  TODO, synchronized the current 199-test result across both README badges and
  `llms.txt`, restored byte-identical code/Mermaid examples in the bilingual
  READMEs, and corrected their Python runtime and smoke-check descriptions.
- Documented the already-implemented domain-generator sources that were still
  missing from the current README/Changelog surface: skill-library frontmatter
  (`--skill-library-dir`) is the primary exact source, the legacy registry is a
  fallback, and `--modules-catalog` supplies standalone modules as a third
  matching source. Unattached BACH-origin skills remain explicitly reported.
- Closed a repository-local privacy gap: runtime tickets in all six additional
  categories-v1 lifecycle directories are now ignored while their `.gitkeep`
  placeholders remain trackable; the smoke suite covers both sides. Its
  Git-specific check now reports a controlled skip in non-Git module projections
  instead of failing merely because `git` is installed globally.

### Bug fixes

- **Ticket templates and current documentation now enforce random IDs
  (T-20260820-593301002).** The canonical template, writer help, audit examples,
  categories-v1 documentation, and both READMEs now use
  `T-YYYYMMDD-#########`, require creation through `lib/ticket_writer.py`, and
  explicitly prohibit copying the template or incrementing IDs manually. A
  regression test keeps these active surfaces synchronized; historical
  changelog entries and legacy filename-grammar fixtures remain readable.

- **`ticket_mover.move_ticket()` refuses a dest_dir that is itself a ticket file path
  (T-20260818-427750316).** Passing the full destination FILE path instead of the
  destination FOLDER (`.../SOLVED/T-....txt` instead of `.../SOLVED`) was not caught by
  `resolve_dest_dir()`'s bare-cluster-name rescue and led `dest_dir.mkdir()` to silently
  create a directory shaped like a ticket filename, nesting the moved ticket one level too
  deep (`SOLVED/T-....txt/T-....txt`) — observed live on a USER→SOLVED move. `move_ticket()`
  now raises `DestinationLooksLikeFileError` before any write when `dest_dir.name` matches
  `TICKET_FILENAME_RE`; the CLI reports it the same way as other refusals
  (`REFUSED: ...`, exit 1). Regression test:
  `test_dest_dir_as_full_ticket_file_path_is_refused`.

### CI compatibility

- Replaced test-only `random.Random` subclasses with minimal scripted RNG
  doubles, avoiding Python 3.10's constructor seeding of the list fixture.

### Discoverability, Badges & Metadata Parity (2026-08-16)

- **Test Suite & Badges:** Test-Badge in `README.md` und `README_de.md` auf 139 Pytest-Tests (100% grün) synchronisiert; PEP 621 `[tool.ruff]` Konfiguration in `pyproject.toml` ergänzt und Ruff-Cleanliness hergestellt.
- **Automatisierte Paritätstests:** Vollständige Metadaten-, Manifest- und Dokumentationsparitätstestsuite in `tests/test_metadata.py` implementiert (6/6 Tests grün).
- **Ökosystem-Vernetzung:** Geschwisterwerkzeuge-Matrix innerhalb der `ellmos-ai`-, `dev-bricks`- und `open-bricks`-Ökosysteme (`clutch`, `coma`, `swarm-ai`, `system-explorer`, `policy-registry`, `sqlite-transit-sync`, `workflowhooker`, `memoryhooker`, `DevCenter`, `CodeBox`, `safe-start-for-codex`, `automation-master`) in beiden Sprachfassungen integriert.
- **Haftungsausschluss:** Standardisierte zweisprachige Haftungs- und Spendenklausel (§ 521 BGB / MIT) verankert.
- **LLM Context:** `llms.txt` auf Stand 2026-08-16 und 139 Tests synchronisiert.

## [1.10.0] — 2026-08-16

### Changed

- **TICKET-WRITER (SIG-TU) ausgekapselt nach `ellmos-ai/system-auditor`.** Eine Rolle, die
  quer ueber alle Policy-, Entscheidungs- und Gedaechtnisspeicher liest, ist kein
  Ticket-Modul -- sie nutzte Tickets nur als Ausgabekanal. Damit ist der
  Verlegungs-Vorbehalt vom 2026-07-31 aufgeloest (dritte Option: eigenstaendiges
  Integrity-Modul).
- `prompts/TICKET-WRITER.de.md` und `.en.md` tragen einen Abloesungs-Hinweis und verweisen
  auf den neuen Rollen-Prompt. Sie bleiben als Herkunftsbeleg liegen; nichts in diesem
  Repository haengt an ihnen.
- README/README_de erklaeren die Trennung und was hier bleibt: Ticketformat, Kategorien,
  Lebenszyklus, IDs und Routing. Der Auditor ist nur noch Konsument einer
  Massnahmen-Senke -- er vergibt keine Ticket-IDs und kennt den Kategorienbaum nicht.

### release_claims: QUEUED wurde blind mitfreigegeben (2026-08-15)

`--release-session` behandelte `QUEUED` und `ACTIONABLE` gleich als
"Arbeitsordner". Falsch: `ACTIONABLE` = sofort umsetzbar, niemand dran ->
Freigabe unbedenklich. `QUEUED` = an einen Agenten uebergeben, Ergebnis
aussteht -> da arbeitet moeglicherweise noch jemand, auch wenn DIESE
Rueckgabe von einem anderen (z. B. gerade beendeten) Prozess desselben
Hosts aufgerufen wird. Ein Dry-Run zeigte real, dass die Rueckgabe ein
Ticket freigegeben haette, an dem ein Subagent aktiv arbeitete
(T-20260815-205002196).

Zwei Sicherungen, kombiniert:
- **Zweistufig:** `QUEUED` wird standardmaessig nur GEMELDET (`HELD`), nicht
  freigegeben. `--include-queued` gibt sie mit frei.
- **DELEGIERT_AN-Vermerk:** `mark_delegated()`/`is_actively_delegated()` --
  ein Ticket mit frischem Vermerk wird NIE freigegeben, auch nicht mit
  `--include-queued`. Frische = Dateiaenderungszeit < 6h
  (`DELEGATION_STALE_AFTER_HOURS`, Sicherheitsnetz gegen einen
  abgestuerzten Worker, der den Marker nie zurueckgenommen hat).

Neue CLI-Flags: `--include-queued`, `--mark-delegated <ticket> --agent
<agent>`. `release_claims()` liefert bei `report_refused=True` jetzt ein
3-Tupel `(freed, refused, held)` statt eines 2-Tupels -- Vertragsbruch,
kein anderer Aufrufer im System betroffen (geprueft). Prompts (DE/EN,
Abschnitte "Ticket-Rueckgabe" und "(e) Sitzungsabschluss") entsprechend
nachgezogen.

### move_ticket: blosser Clustername als Ziel (2026-08-15)

Ein Worker rief `move_ticket(source, "SOLVED")` mit dem blossen Clusternamen auf.
Als relativer Pfad ist das ein Ordner im **aktuellen Arbeitsverzeichnis** — es
entstand `ticket-master/lib/SOLVED/`, und das Ticket verschwand still aus der
Queue. Kein Fehler, keine Warnung: genau die lautlose Fehlablage, gegen die
dieses Modul sonst fail-closed arbeitet.

`resolve_dest_dir()` loest einen relativen Pfad aus genau einem Namensteil jetzt
gegen die **Queue-Wurzel der Quelle** auf, wenn der Name ein bekannter
Lebenszyklus-Ordner ist. Deterministisch (die Quelle bestimmt die Wurzel) und
trifft, was der Aufrufer meinte. Bewusst eng: jeder andere relative Pfad bleibt
relativ, sonst wuerde aus Bequemlichkeit Magie. Neu ausserdem `queue_root()`.
4 Tests (123 gesamt).

### ID-Vergabe: 9-stellige Zufallszahl statt fortlaufender Nummer (2026-08-15)

**Der Anlass ist gemessen, nicht theoretisch.** Am 2026-08-15 legte ASUS-GEI um
18:45 `T-20260815-21` an; um 18:46 legte WORKSTATION-LG einen völlig anderen
Vorgang unter derselben ID an. `os.O_EXCL` und der Abgleich gegen den Bestand
wirken nur **lokal** — bei verzögertem Cloud-Sync sehen zwei Hosts einander
nicht und zählen zwangsläufig auf dieselbe Nummer. Der `<HOST>`-Suffix
verhindert dabei die *Datei*-Kollision, nicht die *ID*-Kollision.

`create()` zieht deshalb jetzt eine **9-stellige Zufallszahl**, gleicht sie
lokal gegen alle Lebenszyklus-Ordner ab und legt exklusiv an; bei Kollision
wird neu gewürfelt statt hochgezählt. Der Abgleich ist ausdrücklich **nicht**
der Schutzmechanismus (er kann den fremden Stand nicht kennen) — die Sicherheit
kommt aus der Größe des Zahlenraums.

**Warum 9 Stellen:** Maßgeblich ist das Geburtstagsparadox, nicht die
Einzelkollision. Bei 35 Tickets am Tag (realer Durchsatz) kollidieren 2 Stellen
mit 99,95 %, 4 Stellen mit 6,4 %, 9 Stellen mit rund 0,000007 % pro Tag.

**Warum kein Host-Kürzel in der ID** (geprüft und verworfen): Der Dateiname
trägt mit dem `<HOST>`-Suffix bereits eine Host-Angabe, und die bedeutet
*Zuständigkeit*. Ein zweites Host-Zeichen in der ID hätte *Herkunft* bedeutet —
zwei Bedeutungen, die sich verwechseln lassen; `T-20260815-A21.WORKSTATION-LG.txt`
liest sich wie ein Widerspruch. Zudem müsste man alle Host-Kürzel kennen, um
eine ID überhaupt zu verstehen.

`create()` nimmt `rng=` (injizierbar wie `today=`) für deterministische Tests.
Neu: `used_numbers()`, `draw_number()`, Konstante `ID_DIGITS`; `_next_number()`
entfällt. **Bestehende kurze IDs bleiben gültig, es wird nichts migriert.**

### Ticket-Rückgabe + gehärtete Dateinamen-Grammatik (2026-08-15)

**Ticket-Rückgabe.** Ein Claim (`T-DATE-NN.<HOST>.txt`) blockierte ein Ticket
dauerhaft für jedes andere System, auch lange nachdem die Sitzung vorbei war —
es gab keinen Weg zurück. Zwei Auslöser geben ihn jetzt frei:

- `ticket_mover.release_claims(base, host=…)` — Sitzungs-Rückgabe beim
  regulären Abschluss, CLI `python lib/ticket_mover.py --release-session
  --host <HOST> --tickets-dir <…> [--dry-run]`. Wirkt **nur** in `QUEUED/`
  und `ACTIONABLE/`; in `SOLVED/USER/BLOCKED/WAITING/PARKED` ist der
  Host-Suffix Herkunft (wer hat gelöst, wer wartet auf wessen Receipt) und
  bleibt stehen. `host` ist Pflicht und wird exakt verglichen — kein
  geratener Maschinenname, damit nie ein fremder Claim fällt.
- **Reaktivierung**: verlässt ein Ticket `BLOCKED`/`WAITING`/`USER`/`PARKED`
  Richtung `ACTIONABLE`, fällt der Claim automatisch in `move_ticket()` —
  entblockte Arbeit ist wieder für jeden Host frei, ohne dass jemand daran
  denken muss. `QUEUED → ACTIONABLE` und `INBOX → ACTIONABLE` bleiben
  ausgenommen.
- `move_ticket(new_name=…)` ergänzt einen fail-closed Rename (Umnummerierung
  bei ID-Kollisionen), `release_claim()` gibt einen einzelnen Claim frei,
  `unclaimed_name()`/`claim_suffix()` sind die gemeinsame Namenslogik.

**Dateinamen-Grammatik.** `TICKET_FILENAME_RE` verlangte vor dem Suffix einen
Punkt und kannte die im Bestand verbreitete Slug-Form
`T-DATE-NN_beschreibung.txt` mit **Unterstrich** nicht. Gemessen am
Live-Bestand: **110 von 277** Ticketdateien unsichtbar, **101** belegte
Datum/Nummer-Paare, die `_next_number` erneut hätte vergeben können und die
`ticket_audit.collect_ids` nicht auf Kollisionen prüfte. Damit war die
Vergabesperre aus T-20260808-03 nur halb wirksam. Der Slug ist jetzt eine
eigene Gruppe — er belegt die Nummer, gehört aber **nicht** zur ID. Datum und
laufende Nummer bleiben Pflicht, die Endung bleibt `.txt`, damit Altlasten wie
`T-41_cleanup.ps1` weiterhin nicht als Tickets gelten. Erkannte Ticketdateien:
**167 → 264**, sichtbare ID-Kollisionen 2 → 5.

Prompts (`TICKET-MASTER.de.md`/`.en.md`): neuer Abschnitt „Ticket-Rückgabe"
und Startsequenz-Schritt „(e) Sitzungsabschluss".

24 neue Tests (`tests/test_ticket_release.py`), Suite 95 → 119 grün.

### Categories-v1 USER marker parity (T-20260815-06)

- Added the already-decided `USER/marker` subcategory to the bilingual
  categories contract, TICKET-MASTER routing, template, and READMEs. The
  contract now distinguishes an autonomously observable `WAITING/marker` from
  a marker that the user must provide or confirm (`USER/marker`).
- Added a strict bilingual lifecycle STATUS parser/validator and round-trip
  regressions in `lib/ticket_writer.py`, including folder-congruence checks.

### Intake lifecycle consistency (T-20260812-06)
- `ticket_writer.create()` and the shared `--intake` CLI now create unclaimed
  tickets in `INBOX/` with `STATUS: INBOX`, matching the binding categories-v1
  contract. `QUEUED/` is reserved for tickets actually handed to a provider or
  sub-agent. The English/German READMEs, TICKET-WRITER prompts, skill overview,
  TODO history, CLI help, and regression assertions were synchronized. Existing
  queue contents are deliberately not migrated.

### Discoverability, Ecosystem Badges & AI Discovery Index Sync (2026-08-14)
- Synchronized `llms.txt` AI Discovery Index timestamp to `2026-08-14` and verified 95 passing Pytest unit tests.
- Integrated `ellmos-ai` Ecosystem and `open-bricks` Umbrella Shields.io badges into `README.md` and `README_de.md`.
- Verified 95/95 Pytest unit tests passing (100% green) and ruff code hygiene clean.

### Maintainer-Verifikation & Audit-Fix (2026-08-10)
- 95 Pytest-Tests, Smoke-Checks 4/4, Ruff, `compileall`, den gemeinsamen
  Prompt-Resolver sowie `--list`/`--intake` lokal verifiziert. Der read-only
  Ticket-Audit meldete danach keine
  Befunde mehr: versionierte `.gitkeep`-Platzhalter in leeren Lebenszyklus-
  Ordnern gelten nicht als Ticket-Clutter.
- Die Audit-Ausnahme ist durch einen Regressionstest abgesichert; Tickets,
  Statusordner und Remote-Zustände wurden nicht verändert. `VERSION` und
  `pyproject.toml` bleiben bei 1.9.0; der Clone hat keinen Tag und bleibt
  `Unreleased` ohne Tag-/Release-Aktion.
- `prompts_dir` is now a repository-bounded runtime setting shared by the
  PowerShell, CMD, and Unix starters. `--list` and `--intake` expose
  deterministic, collision-safe CLI operations without the deprecated shared
  intake log.

### Added

- **Fail-closed ticket move + collision audit (T-20260808-03).** No code path
  existed for moving a ticket between lifecycle folders; moves happened by
  hand, and on 2026-08-08 that silently overwrote a ticket that had lived in
  `SOLVED/` since 2026-08-01 — the write looked normal on readback, the loss
  was only caught because a folder's file count didn't grow. `lib/ticket_mover.py`
  adds `move_ticket()`: atomic exclusive-create (`O_EXCL`) of the destination,
  so a same-named file there is refused rather than overwritten, with a
  compare-before-delete readback of both source and destination before the
  source is removed. Verified empirically (unit test + a live CLI run): a
  move onto an occupied target fails and leaves both files byte-identical to
  before. `lib/ticket_writer.py` gained a matching CLI (`--title/--body/...`)
  so a fresh ID no longer has to be picked by eyeballing the directory — the
  same manual picking, bypassing this module's existing atomic
  exclusive-create, produced the same-minute ID collision between two agents
  on one host that led to this ticket in the first place. `lib/ticket_audit.py`
  is a new read-only health check reproducing the ticket's own 231-ID sweep:
  live ID collisions, claimed tickets sitting in the root/INBOX alias
  (invisible to every status-folder-based triage — one such ticket carried
  same-day urgency and sat unworked for seven days), and non-ticket files in
  the tree. Tuned against the real bestand: an initial version flagged ~100
  legitimate legacy tickets (`T-YYYYMMDD-NN_slug.txt`, pre-dating the current
  bare-ID convention) as false-positive clutter, which would have buried the
  one real find; a broader "looks like a ticket" pattern for the clutter scan
  (kept separate from the strict ID-extraction pattern used for collision
  detection) cut that to 18 genuine anomalies. 26 new tests, including the
  two known production collisions (`T-20260731-02`, `T-20260731-03`)
  reproduced as fixtures. The two existing collisions are NOT renumbered by
  this change — both filenames are externally referenced from other tickets,
  and choosing which reference chain to preserve is a user decision, not an
  automated one.
- **Stage-0 domain-level skill matching in `lib/domains_generator.py`
  (T-20260808-02).** Stages 1 (exact provenance) and 2 (fuzzy keyword/token)
  both compare a component against an EXPERT's own name/description, so
  neither can see a standalone skill that supersedes a WHOLE boss agent
  instead of any one of its named experts (empirically observed: a `buero`
  skill covering all four experts of the `bueroassistent` boss, and a
  `finanz-versicherung` skill covering the `versicherungen` boss, which
  orchestrates zero named experts at all). `match_domain_skill()` adds a
  third pass, restricted to whole-token equality against the domain's own
  `id`/`label` (never free-text description, never substring bridging — see
  the T-20260711-04/-05 regressions this deliberately avoids repeating),
  merged into every expert that lacks a stronger match as `"match":
  "domain"`; a boss with zero orchestrated experts gets a synthetic
  `"__domain__:<boss>"` pseudo-expert instead. Verified against the real
  2026-08-08 corpus: `buero`'s four experts and `versicherung`'s pseudo-expert
  now correctly carry their standalone skills, `gesundheit`'s `health_import`
  gains `claude-skill:gesundheit` as a side effect, and a full diff across
  all five live domains shows zero regressions (no expert lost a match, no
  `"status": "portiert"` expert was touched). 11 new tests in
  `tests/test_domains_generator.py`; `config/domains.example.json`
  documents the new shape. Root-cause note: this closes Befund B of
  T-20260808-02; Befund A (which of two colliding skill-registry schemas is
  canonical) remains an open decision, not implemented here.
- **New role TICKET-WRITER (SIG-TU — System Integrity Guardian with Ticket and
  USMC adapter), T-20260731-20.** Loop-based, read-only integrity sweeps: one
  externally assigned area per run (loop contract with explicit assignment,
  optional external selector, or rotation over `areas[]`), mandatory ABC
  evidence schema per finding (A problem/location, B violated rule, C
  recommendation basis), explicit counterargument + drift verdict
  (unwanted/wanted/no drift), thematic bundling within a run only, dedup duty,
  USMC run logging with local file fallback, and a null-finding protocol (no
  ticket when nothing is found — session report only). Ships as
  `prompts/TICKET-WRITER.de.md` + `prompts/TICKET-WRITER.en.md` with
  `config/ticket-writer.config.example.json`.
- **`<HOME>`/`<USER>` placeholder convention for `ticket-master.config.json`
  (T-20260808-01).** `tickets_dir` and `project_roots[].path` may now use
  `<HOME>` (current user's home directory) and `<USER>` (OS user name)
  instead of a literal, host-specific path — the convention already
  established in `config/ticket-writer.config.example.json`. Needed once a
  config lives in a folder synced across several machines, where a literal
  path only resolves on the host it was written on. Documented in
  `prompts/TICKET-MASTER.de.md` / `.en.md` (agent substitutes the placeholder
  before any file access), `config/ticket-master.config.example.json` (new
  worked example) and both READMEs.
- **Category system v1 (T-20260731-22).** The flat lifecycle
  `ROOT | QUEUED | PENDING | .USER | SOLVED` is superseded by eight clusters
  with subcategories, explicit entry/exit rules and an autonomy loop —
  specified in the new `docs/CATEGORIES.de.md` / `docs/CATEGORIES.en.md`.
  New cluster folders ship in `tickets/` (INBOX, ACTIONABLE, BLOCKED,
  WAITING, USER, PARKED); `PENDING/` and `.USER/` stay readable as legacy
  aliases (no new entries).

### Changed

- **Prompts, template, lib and tests moved to categories v1
  (T-20260731-22).** `prompts/TICKET-MASTER.de.md` / `.en.md` route to
  `USER/` / `BLOCKED/` / `PARKED/` instead of `.USER/` / `PENDING/`; the
  TICKET-WRITER dedup scan covers the new cluster folders;
  `tickets/_templates/TICKET.txt` documents the `CLUSTER[/subcategory]`
  STATUS format; `lib/ticket_writer.py` `_LIFECYCLE_SUBDIRS` counts all v1
  clusters plus the legacy aliases (backwards-compatible; QUEUED/SOLVED
  unchanged); smoke/lib tests cover the new layout. `README.md` /
  `README_de.md` describe the new directory layout and link the spec.

### Documentation & Maintenance

- Replaced the legacy `dev-bricks ticket-master` search phrase with the
  canonical `ellmos-ai ticket-master` identifier in both READMEs and
  `llms.txt`; refreshed the LLM index check date.
- Corrected repository URLs and canonical search identifiers from the former
  `dev-bricks/ticket-master` location to `ellmos-ai/ticket-master`; updated
  `llms.txt` Last-checked to 2026-08-03.
- Synchronized `README_de.md` with the canonical English README: restored all
  sections and configuration fields, aligned heading levels and links, and made
  all code and Mermaid blocks byte-identical across both language versions.
- Updated `llms.txt` Last-checked timestamp to 2026-07-27 and verified Pytest test suite contract (55 passed tests).
- Updated `llms.txt` Last-checked timestamp to 2026-07-26.
- Added standard `pyproject.toml` with PEP 621 metadata and Pytest configuration (`[tool.pytest.ini_options]`).
- Added GitHub Actions test CI workflow (`.github/workflows/tests.yml`).
- Added `> [!NOTE]` callouts referencing `llms.txt` in `README.md` and `README_de.md`.
- Enhanced Shields.io badges in `README.md` & `README_de.md` (Pytest status 55 passed, Python 3.10+, LLM-Ready, Multi-Provider).
- Completed Discoverability & Marketing Audit (Pfad B).

### Security

- Hardened local repository hygiene for additional credential and runtime data
  names: `.pypirc`, password JSON files, recovery-code files and SQLite
  sidecars are now ignored and covered by the smoke-test privacy defaults.

## [1.9.0] — 2026-07-04

### Added

- **System-knowledge layer (Phase 4 of the personal-assistant expansion,
  T-20260704-02).** User framing: what makes the ticket-master a personal
  assistant isn't just routing logic, it's *knowledge about the system it
  routes for* — where things are, what state they're in, what it's capable
  of, and how its user tends to decide. `config/knowledge.json` (schema:
  `config/knowledge.example.json`) lists `knowledge_sources` in four
  categories, each source carrying `kind` (`file` | `command` | `mcp_tool`)
  and `target`:
  - **`maps`** (structural, relatively stable — a control-plane manifest,
    `domains.json`, a project/repo registry, a system inventory): loaded/
    skimmed once at session start.
  - **`state`** (changes during the session — a lock overview, open
    tickets, a task queue): re-checked before EVERY routing decision, not
    just at boot.
  - **`capabilities`** (what the system can do and how to reach it — a
    skill-catalog command/MCP tool, an MCP server inventory, a model
    router): consulted as needed, above all at the ENDPOINT lookup and at
    model selection.
  - **`user_model`** (a preference/decision hint, e.g. a theory-of-mind
    tool): consulted only on genuine borderline calls, never routinely.
  Both prompts (EN/DE) gained a new optional startup step, **(c3) Load
  SYSTEM KNOWLEDGE**, right before going to Position 0, plus the ground
  rule: **trust generated maps over your own memory** — on a conflict
  between what a map says and what you recall from earlier in the session,
  the map wins; if you suspect the map itself is stale, have it regenerated
  rather than trusting memory. `config/knowledge.json` is gitignored and
  site-specific, same pattern as `domains.json`/`urgency.json`.
- Field-naming note: the config uses `when_to_read` (English) rather than a
  German field name, for consistency with every other config file in this
  module (`domains.example.json`, `urgency.example.json`,
  `ticket-master.config.example.json`), all of which use English field
  names regardless of prompt language.

### Fixed (advisor review, T-20260704-02)

- **`_tokenize()` silently split German umlauts/ß out of a word.**
  `[a-zA-Z0-9]+` is ASCII-only, so e.g. `"Fördermittelberater"` tokenized to
  `{"f", "rdermittelberater"}` instead of one token — a stage-2 token-overlap
  match against any non-ASCII expert/skill name was silently lost, no error
  or warning. Fixed to a Unicode-aware `[^\W\d_]+|\d+` (Python's `\w` is
  Unicode-aware by default), verified against umlauts (ö/ü) and ß.
  Re-verified against the real installation: no real BACH expert name in
  this system's boss-agent frontmatter actually contains an umlaut, so
  regenerating `config/domains.json` with the fix produced byte-identical
  output (aside from the `generated_at` timestamp) to the pre-fix run — the
  bug existed but had not yet silently dropped a real match here.
- **Exact-match exclusion (stage 1 → stage 2 pool) is now GLOBAL, not just
  per-boss.** Previously, a skill exact-matched to an expert in one boss
  could still be fuzzy-matched to an unrelated expert in a *different* boss,
  since the exclusion set was recomputed fresh per boss. `build_domains()`
  now reads all bosses' frontmatter up front and computes one global
  exact-match set before any stage-2 matching happens, so a skill claimed
  exactly anywhere is excluded from fuzzy matching everywhere.
- Tests: `TestTokenize` (4 cases: two umlaut variants, ß, digit tokenization
  unaffected), a fuzzy-match regression case with an umlaut expert name, and
  two new `TestBuildDomains` end-to-end cases (same-boss exclusion — the
  explicitly requested regression test — and cross-boss exclusion,
  demonstrating the global-vs-per-boss fix). Full suite: 39/39 green
  (32 → 39).

### Fixed (fresh-agent retest findings B2–B6, T-20260704-02)

A fresh sub-agent ran both user example tickets end to end ("passed with
findings"). Prompt-only fixes (both languages where applicable):

- **B2 — GATE 1 couldn't resolve a project outside `project_roots[]`.**
  Intake and GATE 1 now note that an optional repo/system-inventory `maps`
  source (see the SYSTEM KNOWLEDGE step) can serve as an additional project
  anchor before treating GATE 1 as unconfirmed.
- **B3 — mandatory-read chains weren't assigned to a role.** New rule: a
  project's own mandatory-read chain (e.g. `CLAUDE.md` pointing further) is
  read by the WORKER, not the Master — the Master only passes the
  entry-point pointer in the task (Lean Router principle).
- **B4 — GATE 3's ">10% usage limit" isn't actually queryable.** Weakened
  to an explicit best-effort self-assessment (throttling signals, session
  context) rather than an exact percentage check; harnesses with a real
  queryable source should reference it instead.
- **B5 — the keyword-trigger rule and the "diagnose first" rule looked like
  they could collide.** Made explicit: the keyword rule decides WHEN (now),
  the severity-unclear rule decides WHAT (a diagnosis sub-agent) — together
  they are one instruction (dispatch a diagnosis sub-agent immediately), not
  a conflict.
- **B6 — tooling note for `maps` lookups.** Broad directory scans over
  large/cloud-synced folders can be timeout-prone; use targeted read/grep
  access or a dedicated file tool instead (both prompts, generic; concrete
  tool name in the private instance).
- **B1 (no fix needed):** all real experts currently show `"nicht-portiert"`
  — expected GAP-by-design behaviour until skills are ported, not a bug.

## [1.8.0] — 2026-07-04

### Added

- **Stage-2 (fuzzy) skill matching in `lib/domains_generator.py`
  (T-20260704-02 follow-up).** Stage 1 (`match_standalone_skill`) is a
  strict, exact 1:1 provenance link and misses two real cases: an expert
  that governs a whole skill FAMILY sharing a registry `category` rather
  than a single ported skill, and skills extracted as standalone but never
  registered in the main skill registry. `fuzzy_match_skills()` adds a
  second pass, run only when stage 1 found nothing:
  - `KEYWORD_CATEGORY_HINTS`: a small, curated keyword-stem table, matched
    **only against the expert's own name** (never the boss-level
    description, which is shared verbatim across every expert of the same
    boss and was found, empirically, to leak matches onto unrelated sibling
    experts) — mapping to a registry `category` and/or a set of term-stems
    to substring-match against a component's own id/name/description.
  - Plain token overlap between the expert's name (role-suffix stripped)
    and a component's own id/name/description.
  - Components already claimed by stage 1 for a sibling expert in the same
    boss are excluded from the fuzzy pool, so a skill cannot end up both
    exactly matched to one expert and coincidentally fuzzy-matched to
    another.
  Results are marked `"status": "teilportiert"` / `"match": "fuzzy"` with a
  `"matched_skills"` list (as opposed to `"status": "portiert"` /
  `"match": "exact"` / a single `"standalone_skill"` for stage 1). Verified
  empirically against a real installation: an expert whose own name
  contains a hinted keyword stem correctly resolves to its entire matching
  skill category (double digits of skills), while unrelated experts (no
  matching stem, no token overlap) correctly stay `"nicht-portiert"` — an
  earlier version of this heuristic that also matched on the shared
  boss-level description was found to over-match broadly across a
  100+-skill corpus and was tightened before release.
- **`load_extra_skills()` + `--extra-skills-dir` / `TICKET_MASTER_EXTRA_SKILLS_DIR`:**
  optionally folds a second, independent skill inventory (e.g. a Claude Code
  `~/.claude/skills/` tree) into the stage-2 fuzzy pool — useful when a
  skill was extracted as standalone but is absent from the main registry.
  These entries have no `category`, so they can only match via the
  `KEYWORD_CATEGORY_HINTS` term-substring path or token overlap, never via
  category equality. New `source.extra_skills_dir_provided` /
  `source.extra_skills_scanned` fields in the generated `domains.json`.
- `config/domains.example.json`: schema extended with `match` /
  `matched_skills` per expert, and three illustrative entries (exact /
  fuzzy family / gap).
- **Wording pass across both prompts (EN/DE) and the private instance
  clarifying the routing model (user architecture note, T-20260704-02):**
  `domains.json`'s `experts[]` is provenance/grouping metadata only — the
  gates read the skill field directly (`standalone_skill` /
  `matched_skills`), never the expert name as a routing target; there is
  nothing to "activate". A `"teilportiert"` match equips the worker with
  **all** skills in `matched_skills`, not just the first. Both prompts also
  gained an optional, harness-agnostic note that a domain-appropriate worker
  role/agent type may be selected in addition to the resolved skills, when
  the harness supports predefined roles.
- Tests: `tests/test_domains_generator.py` gained `TestFuzzyMatchSkills` (4
  cases, including the negative case that a generic role suffix alone must
  not cause a false match), `TestLoadExtraSkills` (3 cases), and two new
  `TestBuildDomains` end-to-end cases (category-hint stage-2 match; extra
  skills dir feeding stage 2). Full suite: 32/32 green.

## [1.7.0] — 2026-07-04

### Added

- **Urgency axis (Phase 2 of the personal-assistant expansion,
  T-20260704-02).** `config/urgency.json` (schema:
  `config/urgency.example.json`) maps each domain (from `config/domains.json`)
  to a default deadline — `sofort` / `heute` / `woche` / `backlog` — plus
  escalation rules. This axis is deliberately **decoupled** from the
  5-dimension complexity score in the main prompt (Clarity/Complexity/
  Creativity/Context/Criticality): a ticket can be low-complexity and urgent,
  or high-complexity and not urgent. Both agent prompts (EN/DE) gained a new
  **URGENCY GATE** right after GATE 1: read the domain default, check
  escalation rules (published/production software + a severe bug → `sofort`,
  dispatching a lean diagnosis-only sub-agent first if severity is unclear;
  trigger keywords → `sofort`), optionally consult a configured
  `preference_model_hint.command` on genuine borderline cases, and always ask
  the user instead of guessing on low confidence
  (`low_confidence_policy`). `woche`/`backlog` tickets go to an optional
  `task_db_command` "later" sink instead of spawning a sub-agent.
- **Delegation wiring (Phase 3 of the personal-assistant expansion,
  T-20260704-02).** GATE 1 (intake) now also resolves a `DOMAIN`/`ENDPOINT`
  when `config/domains.json` matches the ticket, in this lookup order: (1)
  `domains.json` itself (`experts[].standalone_skill` when already
  `"portiert"`), (2) skill-registry tools if available
  (`controlcenter_find_skill` MCP tool / a local `skill-finder`-style skill),
  (3) if neither yields a skill despite a domain/usecase match, flag it as a
  **GAP** (`ENDPOINT: GAP — no standalone skill yet (<expert>)`) instead of
  silently falling back — `domains.json`'s `experts[]` is provenance metadata
  only, not a routing hop; the ticket routes directly to the resolved skill.
  Model selection now prefers an
  optional external `router_command` (config field) over the built-in
  score→tier formula, which is downgraded to an explicit **fallback** (used
  only when `router_command` is unset or unreachable) — the duplicated
  scoring logic in the prompt is kept, not removed, since it remains the
  fallback path. A new permission-check step runs before every worker spawn
  in section (B): check the target project for `LOCK*.txt` /
  `LOCK.permissions.json`-style conventions (precedence
  `deny > ask > allow`; user locks are absolute) if such a system is in use.
- New template fields `DOMAIN` / `ENDPOINT` / `URGENCY` in
  `tickets/_templates/TICKET.txt`.
- New config fields `router_command` / `task_db_command` in
  `config/ticket-master.config.example.json` (both optional, default `null`).
- Tests: existing suite re-verified green (23/23) after the prompt/template/
  config additions; no new BACH-specific or absolute-path strings introduced
  (checked against `tests/test_smoke.py`'s anonymisation check).

## [1.6.0] — 2026-07-04

### Added

- **`lib/domains_generator.py` (Phase 1 of the personal-assistant expansion,
  T-20260704-02).** Generates `config/domains.json`, a domains registry that
  maps boss-agent domains to their experts and, where one already exists, the
  matching standalone skill. Reads a boss-agent `SKILL.md` frontmatter
  (`orchestrates.experts`, `description`) and cross-references each expert
  against a skill registry's `components.json`
  (`provenance.origin: bach` / `origin_path`). Experts without a standalone
  counterpart are marked `"status": "nicht-portiert"` (to be closed later via
  a skill-extractor pass). `config/domains.json` is itself BACH-free at
  runtime — the generator only needs BACH access once, at generation time, and
  aborts cleanly (leaving any existing file untouched) if the BACH agents
  directory is not available. Site-specific and gitignored, like
  `config/ticket-master.config.json`; see `config/domains.example.json` for
  the schema. Tests: `tests/test_domains_generator.py`.

## [1.5.0] — 2026-07-04

### Changed

- **Audit trail is now PER TICKET; the shared intake log is deprecated.**
  Back-alignment from the battle-tested private instance of this workflow:
  with several machines appending to one cloud-synced
  `tickets/_logs/INTAKE-TRIAGE-LOG.txt`, sync conflict copies ate log lines.
  The audit/triage trail now lives inside each ticket's own
  `T-….<HOST>.txt` (`STATUS` / `LOG` / `SOLUTION` fields). Trivial,
  immediately verified one-liners get a **minimal** ticket file dropped
  directly into `tickets/SOLVED/` instead of a shared log line.
  Updated: both prompts (decision ladder 3c + LOGGING section), both READMEs,
  `SKILL.md`, `llms.txt`; `logging.intake_log` removed from the config
  example; the `_logs/` file itself is kept as a deprecation stub so legacy
  checkouts and old references do not break.

## [1.4.1] — 2026-07-04

### Fixed

- **`lib/ticket_writer.py`: ticket loss and duplicate IDs prevented.**
  `create()` now opens the target exclusively (`"x"`) and retries with the
  next number on collision — a concurrent creator (second machine, cloud
  sync) can no longer silently overwrite an existing ticket. Ticket numbering
  now scans **all** lifecycle folders (root intake, `QUEUED/`, `PENDING/`,
  `SOLVED/`, `.USER/`) instead of only `QUEUED/`, so a ticket that was moved
  on no longer frees up its ID for reuse.
- **`lib/doc_scanner.py`: `append_entry()` no longer corrupts non-UTF-8
  documents.** Previously a cp1252-encoded `TODO.md` was read with
  `errors="replace"` and written back with U+FFFD replacement characters —
  permanently damaging curated content. Now the read is strict and raises
  `ValueError` with a clear message, leaving the file untouched.
- **`tests/test_smoke.py` had no effect under pytest:** the four checks
  returned booleans, which pytest counts as PASSED regardless of outcome
  (only a `PytestReturnNotNoneWarning`). They are now `check_*` helpers with
  real `test_*` assert wrappers; `python tests/test_smoke.py` still works.
- **Stale references to the pre-1.3.0 log location:** `tests/test_smoke.py`
  (`REQUIRED_PATHS`, gitignore check) and two `.gitignore` lines still
  pointed at `tickets/INTAKE-TRIAGE-LOG.txt`; the file moved to
  `tickets/_logs/` in 1.3.0 — the documented `python tests/test_smoke.py`
  call failed on a correct checkout. Prompt short references (decision
  ladder 3c, EN+DE) now use the full `tickets/_logs/…` path too.
- Version badge (READMEs) and `SECURITY.md` supported-versions table were
  stuck at 1.3.0/1.0.x; `prompts_dir` in the config example is documented
  as reserved (the `bin/` launchers do not read it yet).
- `.gitignore`: ignore local `LOCK*.txt` coordination files.

### Tests

- 7 → 11 green (`py -m pytest tests/`): ID uniqueness across lifecycle
  folders, no-overwrite collision retry, strict-UTF-8 append (reject + happy
  path).

## [1.4.0] — 2026-06-27

### Added

- **`lib/ticket_writer.py`:** user-neutral helper for asynchronous ticket creation — drop an
  unclaimed `T-YYYYMMDD-NN.txt` into `<tickets_dir>/QUEUED/` even when no TICKET-MASTER session
  is running (e.g. from a lock-watcher GUI). `tickets_dir` is required or read from
  `TICKET_MASTER_TICKETS_DIR`; the date is injectable for deterministic tests.
- **`lib/doc_scanner.py`:** scan / create / append the four project control documents
  (`TODO.md`, `AUFGABEN.txt`, `DONE.md`, `DECISIONS.md`) without overwriting curated content;
  `DECISIONS.md` is created in ADR format.
- **`tests/test_lib_helpers.py`** covering both helpers.

### Notes

- Mirrored from the running `_scripts/` instance used by the lock-watcher; this module is the
  user-neutral publishable copy.

## [1.3.0] — 2026-06-19

### Added

- **Cloud-Ready / Multi-System Claim Convention:** When the `tickets/` directory is
  shared across multiple machines via a cloud-synced folder (OneDrive, Dropbox, Google
  Drive), claims are signalled via filename rename — `T-YYYYMMDD-NN.txt` (unclaimed)
  → `T-YYYYMMDD-NN.<HOST>.txt` (claimed). Atomic on NTFS; no lock files needed.
  Documented in both prompts (new `MULTI-SYSTEM CLAIM CONVENTION` section), both
  READMEs (new `Cloud-Ready` sections), `SKILL.md`, and `llms.txt`.
- **`tickets/_logs/` sub-directory:** Audit trail (`INTAKE-TRIAGE-LOG.txt`) moved from
  `tickets/` root into `tickets/_logs/` to keep the ticket queue clean.
  Existing `INTAKE-TRIAGE-LOG.txt` migrated; all references updated (prompts, config
  example, `llms.txt`, READMEs).
- Added README/README_de discovery context and `llms.txt` search notes so the
  project is easier to distinguish from Ticketmaster event APIs, support-ticket
  SaaS, ticket bots, and resale marketplaces.

### Changed

- Both agent prompts: log path updated from `tickets/INTAKE-TRIAGE-LOG.txt` to
  `tickets/_logs/INTAKE-TRIAGE-LOG.txt`.
- `config/ticket-master.config.example.json`: `logging.intake_log` updated to
  `_logs/INTAKE-TRIAGE-LOG.txt`.
- Both READMEs: Ticket Lifecycle section replaced by expanded Directory Layout +
  Cloud-Ready section; version badges bumped to 1.3.0.
- `SKILL.md`: description and body updated to mention Cloud-Ready and `_logs/` path.
- `llms.txt`: description updated; audit trail path corrected; last-checked updated
  to 2026-06-19.

## [1.2.1] — 2026-06-14

### Changed

- README banner: replaced the small centered icon with a full-width banner
  (`assets/banner.svg`) — icon motif plus wordmark and tagline, edge-to-edge.

## [1.2.0] — 2026-06-14

### Changed

- Reframed ticket-master as a **workflow / operating mode** for an AI coding agent
  rather than an autonomous tool that acts on its own. Sharpened the framing in both
  READMEs and `llms.txt` using a canonical description; reworded passages that
  presented the program as the acting subject so that the *agent* performs each step
  by following the prompt.
- Version badges in both READMEs bumped to 1.2.0.

### Added

- `SKILL.md` — Claude Code skill manifest. Instructs the agent to read
  `prompts/TICKET-MASTER.${TM_LANG:-en}.md`, load `config/ticket-master.config.json`,
  and follow the workflow through to Position 0.

## [1.1.1] — 2026-06-14

### Changed

- Logo replaced with a refined version genuinely authored by agy (Gemini 3.5 Pro)
  via the Antigravity CLI (workspace granted with the `--add-dir` flag) — ticket
  with perforation and stub detail plus a masked routing hub branching to three
  nodes (amber accent). Works on light and dark backgrounds.

## [1.1.0] — 2026-06-14

### Added

- Bilingual agent prompts: `prompts/TICKET-MASTER.en.md` (English) and
  `prompts/TICKET-MASTER.de.md` (German) — fully equivalent in content.
- `TM_LANG` environment variable for prompt-language selection in all starters
  (`.sh`, `.bat`, `.ps1`); loads `prompts/TICKET-MASTER.${TM_LANG}.md` and falls
  back to English with a stderr warning if the requested file is missing.
- `default_language` field in `config/ticket-master.config.example.json`.
- Logo (`assets/logo.svg`, agy-designed) embedded at the top of both READMEs.
- i18n roadmap entry in `TODO.md`.

### Changed

- Renamed `prompts/TICKET-MASTER.md` → `prompts/TICKET-MASTER.en.md`.
- Smoke test now checks both prompt languages and an extended anonymisation
  pattern list.
- Version badges in both READMEs bumped to 1.1.0.

## [1.0.0] — 2026-06-14

### Initial Release

- Cross-platform starters: Unix shell (`.sh`), Windows CMD (`.bat`), PowerShell (`.ps1`)
- Provider support: Claude CLI, Codex CLI, agy (Gemini CLI)
- `TM_PROVIDER` and `TM_SKIP_PERMISSIONS` environment variables
- `prompts/TICKET-MASTER.md` — fully anonymised, provider-agnostic agent prompt
  - Lean Router principle and three-bucket context model
  - Companion Pattern for ticket series
  - Decision Ladder (feature/user-only/actionable/bulk)
  - Score formula: `(10 - CLARITY) + COMPLEXITY + CREATIVITY + CONTEXT + CRITICALITY`
  - Processing chain: Intake → GATE1 → Characterise → Score → Candidates (GATE2/3) → Delegate (GATE4 + fallback) → Position 0
  - CHECKPOINT ALPHA (async / project task / user handoff)
- `config/ticket-master.config.example.json` — all fields documented
- `tickets/` — lifecycle directories: `QUEUED/`, `PENDING/`, `SOLVED/`, `.USER/`
- `tickets/_templates/TICKET.txt` — structured ticket template
- `tickets/INTAKE-TRIAGE-LOG.txt` — one-line-per-ticket audit trail
- `tests/test_smoke.py` — structure, JSON validity, anonymisation checks
- English and German documentation (`README.md`, `README_de.md`)

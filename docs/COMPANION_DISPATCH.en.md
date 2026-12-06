# Companion dispatch (English summary)

The German document [`COMPANION_DISPATCH.de.md`](COMPANION_DISPATCH.de.md) is canonical. This page summarizes the
rules that operators and agents need most; on any difference the German text wins.

## Gate and claim

- The companion exists only with a personal session profile that clears it globally
  (`runtime_compatibility: active`, `companion.enabled: true`). `active_areas` cannot clear it
  (see `SESSION_PROFILE.en.md`).
- **Mode of the child.** A Codex companion starts in AgentLauncher mode `workspace-write` (writes only in the SDK work
  tree and the launcher's standard temp directories, network off, no prompts); `restricted` started Codex without
  sandbox flags and is no longer used for it. Other providers keep `restricted`. Additional writable directories are
  not offered (user decision still open): neither `~/.taskplan` nor repositories are writable. Whether Codex really
  enforces the sandbox on Windows is only proven by the supervised test.
- **No successful claim, no start, not even natively.** Neither the SDK route nor a native agent spawn may start a
  companion unless `session_boot.py --claim-companion <ID>` returned `pending` for exactly that session ID. If the
  runtime, the configured model, a free slot or a measured quota readback is missing, nothing is acknowledged and
  nothing is started (prompt step (c8)). The rule covers the **automatic** role companion only; an explicit user
  `spawn` from the role menu and the ticket-series companion pattern are not affected.
- **Model class is derived, not attested.** The companion's model must be `low-medium` according to the canonical role
  matrix `models.local.json` (model-strategy, schema 1.x): only a model listed in tier `worker` or `light_worker` of
  `automation_role_routing` qualifies (a model that is also in a higher tier counts as `high`). Unknown or deprecated
  model, model without a tier, wrong schema, missing or unreadable file all stop before the attempt; an admission
  `model_class` must not contradict the derivation. Path: `TM_MODEL_MATRIX`, else `settings.companion.model_matrix`, else
  the first existing of `~/.claude/skills/model-strategy/`, `~/.codex/skills/model-strategy/`, the OneDrive library
  (`.TOPICS/.AI/.SKILLS/skills/dev/model-strategy/`), each `models.local.json`. Only the `model_id` of a tier's provider
  listing places a model in that tier; `reviewer_model_id` / `alt_model_id` never count. A matrix of the wrong shape
  (e.g. `tiers` or `providers` as a list) stops with a clean `ValueError`.
- **Per-role model and effort (`settings.companion.role_models`).** Optional profile field
  `{taskwriter|tasksolver|maintainer: {"model": "...", "effort": "..."}}` (both non-empty strings, known roles only,
  nothing else). An entry replaces model and effort of the TASKPLAN role profile for this dispatch only (TASKPLAN's
  own model/effort may then be empty); provider and role are still checked against TASKPLAN, and without an entry
  nothing changes. Before any attempt, all fail-closed: the model must be `low-medium` (see above) and match the
  admission's `model`; the effort must be a level in the model's `effort_levels` in the matrix (gpt-6-luna:
  medium/high/max, so `xhigh` is invalid) and at most the tier ceiling `reasoning_effort` of the provider listing in
  `worker` / `light_worker` (a model in both tiers gets the higher ceiling; a tier without a ceiling stops the start).
  Order: low < medium < high < xhigh < max.
- **Quota floor.** The measured remaining quota of every window must exceed `100 - sparmodus_used_pct` percent (default
  80, so more than 20 %), read by the same loader and thresholds file as the audit gate; at or below it nothing starts. The measured
  `window_minutes` decides which window is meant (Codex reports only `primary`/`secondary`; today `primary` = 10080
  minutes, the weekly window): up to 300 minutes uses the five-hour threshold, 10080 or more
  `thresholds_seven_day.sparmodus_used_pct` of that file (a missing section or key falls back to the hook's weekly
  defaults 80/97, not to the five-hour value). The names `five_hour`/`5h` and `seven_day`/`7d`/`weekly` (Claude) count
  only when `window_minutes` is absent; a present but unusable `window_minutes` (string, NaN, inf, bool) makes the window
  unknown. A window that cannot be classified and the top-level `remaining_percent` must
  exceed the stricter of both floors.
- Only the native `companion_ack` verifier turns a start into `accepted`; a launcher exit code or free text does not.
  On `pending-reconcile` inspect the attempt and the registry process; never start the same claim again.

## Automatic resolver for unregistered attempts

An attempt without an AgentLauncher registry record and without acceptance evidence used to block every later dispatch
of the OS user. It is now marked `abandoned` under the dispatch lock only if all of these hold: older than 15 minutes;
it names its work dir and cwd; a complete process scan finds no child of the OS user created since the attempt (dispatch
name on the command line, or cwd inside the work dir). A process with an unreadable owner created since the attempt
makes the scan `unknown` (blocked) unless the attempt recorded `elevated: false` or the resolver itself is elevated.
The reconcile log (`.companion-reconcile.log`, with `resolved_by`: session, pid, host) is written and synced before the
attempt is marked; if either write fails the attempt stays blocked. A resolved attempt frees the slot; its claim is never
restarted.

## Old attempts without `elevated`

Attempts from before the `elevated` field (or with `elevated: null`) count as elevated. A non-elevated resolver cannot
rule out an elevated child of the same account whose owner it cannot read, so it leaves the attempt blocked. **Way out:**
from an elevated session (administrator/root) run the **resolver-only** command
`python -X utf8 lib/session_boot.py --reconcile-companion`. It never starts a companion (no admission, no TASKPLAN, no
`AgentLauncher.start`), applies the same rules and log as the automatic resolver and reports `abandoned` or `blocked`
(with a hint) per attempt. An elevated resolver sees every process and can resolve the attempt after a clean scan. An
elevated **dispatch** is neither needed nor wanted for this: with passing gates it would start an elevated companion. Editing or deleting the attempt by hand is not a way out (no evidence, no log line).

# Companion dispatch (English summary)

The German document [`COMPANION_DISPATCH.de.md`](COMPANION_DISPATCH.de.md) is canonical. This page summarizes the
rules that operators and agents need most; on any difference the German text wins.

## Gate and claim

- The companion exists only with a personal session profile that clears it globally
  (`runtime_compatibility: active`, `companion.enabled: true`). `active_areas` cannot clear it
  (see `SESSION_PROFILE.en.md`).
- **No successful claim, no start, not even natively.** Neither the SDK route nor a native agent spawn may start a
  companion unless `session_boot.py --claim-companion <ID>` returned `pending` for exactly that session ID. If the
  runtime, the configured model, a free slot or a measured quota readback is missing, nothing is acknowledged and
  nothing is started (prompt step (c8)). The rule covers the **automatic** role companion only; an explicit user
  `spawn` from the role menu and the ticket-series companion pattern are not affected.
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

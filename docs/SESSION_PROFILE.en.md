# Session profile: per-area activation (`active_areas`)

The private profile `ticket-master.session-profile.v1` (`~/.config/ticket-master/session-profile.json`, overridable
via `TM_SESSION_PROFILE` or `session_profile_path`) separates two things: the **wish** (`settings.<area>.enabled`)
and the **technical clearance** (`runtime_compatibility`). An area runs only if both hold.

## Areas

`approval_routing`, `decision_draw`, `attention`, `audit`, `companion`, `umbruch`.

## Clearance

| Field | Effect |
|---|---|
| `runtime_compatibility: "pending"` (default) | Every area is off; the wish stays stored. |
| `runtime_compatibility: "active"` | Every requested area is on (unchanged). |
| `active_areas: ["attention", ...]` (optional) | Under `pending`, lifts the block only for the named read-only and report-only areas (`approval_routing`, `decision_draw`, `attention`, `umbruch`). An area then runs if it is named **and** requested in `settings` with `enabled: true`. |

Example: clear the three read-only areas and keep the rest blocked.

```json
{
  "schema": "ticket-master.session-profile.v1",
  "runtime_compatibility": "pending",
  "active_areas": ["approval_routing", "decision_draw", "attention"],
  "settings": { "...": "..." }
}
```

## Fail-closed

- Without `active_areas` a profile behaves exactly as before (`pending` blocks everything).
- `active_areas` must be a list of unique, exactly spelled area names. Unknown names, case variants, duplicates,
  non-strings (including nested lists, objects, numbers) and non-lists are an error (`invalid active_areas`); the profile does not load and nothing runs.
- **Only the three read-only areas and the report-only `umbruch`** (`approval_routing`, `decision_draw`, `attention`,
  `umbruch`) can be cleared per area. `companion` and `audit` are invalid there and reachable only through the global
  `runtime_compatibility: "active"`. Blocked until their conditions from the source review (T-20261128-112752739)
  are met:
  - `companion`: starts agents and needs the AgentLauncher, a work root and a TASKPLAN role model
    (see `COMPANION_DISPATCH.de.md`);
  - `audit`: two conflicting verdicts in one boot, limits only in the prompt (A10/A11);
- `umbruch` is **not** blocked: it can be cleared per area. The publication rule lives in the prompt; since A15 `session_boot.py --report` also names
    `umbruch.mode` (`interactive`/`automation`, `--automation` or `TM_AUTOMATION=1`) as information only, which blocks
    nothing. In repos with their own deploy step a merge into `main` counts as a delayed publication; changes that
    need approval do not sit open as a mergeable PR before the approval (branch without a PR or a closed PR).
    The path is merged and second-reviewed (#87), so `umbruch` may be named in `active_areas`; it is information
    only and never blocks or publishes anything.
- Optional `settings.companion.model_matrix` (path string): location of the role matrix `models.local.json` used to
  derive the companion's model class (see `COMPANION_DISPATCH.en.md`); `TM_MODEL_MATRIX` takes precedence.
- Optional `settings.companion.role_models`: `{taskwriter|tasksolver|maintainer: {"model": str, "effort": str}}`
  (both non-empty strings, known roles only; anything else is an error and the profile is not loaded). Applies to the
  companion dispatch only and replaces model and effort of the TASKPLAN role profile; the values are checked against
  the role matrix before any start (see `COMPANION_DISPATCH.en.md`). The repo never touches the user's profile.
- `active_areas` alone never enables an area the profile did not request.
- The effective state (`session_profile.effective_settings()`, `session_boot.py --report`) reports `active_areas` next
  to `requested` and `settings`.

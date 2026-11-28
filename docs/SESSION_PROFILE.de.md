# Sitzungsprofil: Freigabe je Bereich (`active_areas`)

Das private Profil `ticket-master.session-profile.v1` (`~/.config/ticket-master/session-profile.json`, überschreibbar
per `TM_SESSION_PROFILE` oder `session_profile_path`) trennt zwei Dinge: den **Wunsch** (`settings.<bereich>.enabled`)
und die **technische Freigabe** (`runtime_compatibility`). Ein Bereich läuft nur, wenn beides zutrifft.

## Bereiche

`approval_routing`, `decision_draw`, `attention`, `audit`, `companion`, `umbruch`.

## Freigabe

| Feld | Wirkung |
|---|---|
| `runtime_compatibility: "pending"` (Standard) | Alle Bereiche sind abgeschaltet, der Wunsch bleibt gespeichert. |
| `runtime_compatibility: "active"` | Alle gewünschten Bereiche sind frei (unverändert wie bisher). |
| `active_areas: ["attention", ...]` (optional) | Hebt unter `pending` die Sperre nur für die genannten Bereiche auf. Ein Bereich läuft dann, wenn er genannt **und** in `settings` mit `enabled: true` gewünscht ist. |

Beispiel: Die drei lesenden Bereiche freigeben, den Rest gesperrt lassen.

```json
{
  "schema": "ticket-master.session-profile.v1",
  "runtime_compatibility": "pending",
  "active_areas": ["approval_routing", "decision_draw", "attention"],
  "settings": { "...": "..." }
}
```

## Fail-closed

- Ohne `active_areas` verhält sich ein Profil exakt wie vorher (`pending` sperrt alles).
- `active_areas` muss eine Liste eindeutiger, exakt geschriebener Bereichsnamen sein. Unbekannte Namen,
  Groß-/Kleinvarianten, Duplikate, Nicht-Zeichenketten und Nicht-Listen sind ein Fehler
  (`invalid active_areas`), das Profil wird nicht geladen, nichts läuft.
- **`companion` ist per Bereich nicht freischaltbar.** Er startet Agenten und braucht AgentLauncher, Workroot und ein
  TASKPLAN-Rollenmodell. Er ist nur über das globale `runtime_compatibility: "active"` erreichbar, wie in
  `COMPANION_DISPATCH.de.md` beschrieben.
- `active_areas` allein schaltet nichts ein, was das Profil nicht ohnehin wünscht.
- Der effektive Stand (`session_profile.effective_settings()`, `session_boot.py --report`) nennt `active_areas`
  zusätzlich zu `requested` und `settings`.

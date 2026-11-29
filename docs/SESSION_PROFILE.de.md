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
| `active_areas: ["attention", ...]` (optional) | Hebt unter `pending` die Sperre nur für die genannten lesenden und reinen Auskunftsbereiche auf (`approval_routing`, `decision_draw`, `attention`, `umbruch`). Ein Bereich läuft dann, wenn er genannt **und** in `settings` mit `enabled: true` gewünscht ist. |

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
  Groß-/Kleinvarianten, Duplikate, Nicht-Zeichenketten (auch verschachtelte Listen, Objekte, Zahlen) und
  Nicht-Listen sind ein Fehler
  (`invalid active_areas`), das Profil wird nicht geladen, nichts läuft.
- **Nur die drei lesenden Bereiche und das reine Auskunftsfeld `umbruch`** (`approval_routing`, `decision_draw`,
  `attention`, `umbruch`) sind per Bereich freischaltbar. `companion` und `audit` sind dort ungültig und nur über das globale
  `runtime_compatibility: "active"` erreichbar. Gesperrt bis ihre Auflagen aus dem Source-Review
  (T-20261128-112752739) erfüllt sind:
  - `companion`: startet Agenten und braucht AgentLauncher, Workroot und ein TASKPLAN-Rollenmodell
    (siehe `COMPANION_DISPATCH.de.md`);
  - `audit`: zwei widersprüchliche Verdikte im Boot und Limits nur im Prompt (A10/A11);
- `umbruch` ist **nicht** gesperrt, sondern per Bereich freischaltbar. Die Veröffentlichungsregel steht im Prompt; `session_boot.py --report` nennt seit A15 zusätzlich
    `umbruch.mode` (`interactive`/`automation`, `--automation` oder `TM_AUTOMATION=1`) als reine Auskunft, die nichts
    sperrt. Ein Merge nach `main` gilt bei Repos mit eigenem Deploy-Schritt als verzögerte Veröffentlichung;
    freigabepflichtige Änderungen liegen vor dem Ja nicht als mergebarer PR offen (Branch ohne PR oder
    geschlossener PR). Der Weg ist gemergt und zweitgeprüft (#87); `umbruch` darf deshalb in `active_areas` stehen, es ist
    reine Auskunft und sperrt oder veröffentlicht nichts.
- Optionales Feld `settings.companion.model_matrix` (Pfadzeichenkette): Ort der Rollen-Matrix `models.local.json`
  für die abgeleitete Modellklasse des Companions (siehe `COMPANION_DISPATCH.de.md`); `TM_MODEL_MATRIX` hat Vorrang.
- Optionales Feld `settings.companion.role_models`: `{taskwriter|tasksolver|maintainer: {"model": str, "effort": str}}`
  (beide nicht leere Zeichenketten, nur bekannte Rollen; alles andere ist ein Fehler und das Profil wird nicht
  geladen). Gilt nur für den Companion-Dispatch und ersetzt Modell und Effort des TASKPLAN-Rollenprofils; die Werte
  werden vor jedem Start gegen die Rollen-Matrix geprüft (siehe `COMPANION_DISPATCH.de.md`). Das Profil des Nutzers
  fasst das Repo nicht an.
- `active_areas` allein schaltet nichts ein, was das Profil nicht ohnehin wünscht.
- Der effektive Stand (`session_profile.effective_settings()`, `session_boot.py --report`) nennt `active_areas`
  zusätzlich zu `requested` und `settings`.

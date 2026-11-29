# Begleitrolle: gebundener SDK-Start

Dieser optionale Bedienpfad startet **ein** inneres TASKPLAN-Child einer bereits
laufenden TICKET-MASTER-Sitzung. Der äußere GUI-/TASKPLAN-Rollenstart bleibt
unverändert. `lib/session_boot.py` verwendet die vorhandene Claim-Rotation und
den vorhandenen nativen Registry-/PID-/Geburtszeitprüfer. Der neue Adapter
erkennt freie native Chat-Slots **nicht selbst**: Der steuernde Agent erhebt und
bezeugt den aktuellen Management-, Aufgaben-, Lock- und Quotenstand.

## Voraussetzungen

- Persönliches Profil `ticket-master.session-profile.v1` ist ausdrücklich
  `runtime_compatibility: active` und `companion.enabled: true`. Bei `pending`
  meldet der Befehl `disabled` und startet nichts. `active_areas` (siehe
  `SESSION_PROFILE.de.md`) kann den Companion nicht freischalten; der Name ist dort ungültig.
- Im installierten TASKPLAN ist für die beanspruchte Rolle unter
  `[execution] provider` und `[providers.<provider>.models]` ein konkretes
  Modell konfiguriert; `[providers.<provider>.reasoning_effort]` liefert den
  Aufwand. Leere Codex-Defaults werden nicht geraten. Der Rollenprompt kommt
  ausschließlich über `taskplan.workflows.get_workflow_prompt_path` aus dem
  installierten Paket.
- AgentLauncher samt seinen Pflichtabhängigkeiten ist in **demselben**
  Interpreter installiert. In `ticket-master.config.json` zeigt
  `agent_launcher_work_root` vor dem Claim auf ein vorhandenes privates,
  absolut adressiertes Arbeitsverzeichnis;
  `agent_launcher_registry_dir` ist optional (sonst Nutzerstandard). Die
  Paketinstallation und Profilaktivierung erfolgen getrennt nach Review.
  Fehlt der Workroot oder ist er leer/ungültig, verweigern sowohl der
  öffentliche Claim- als auch der ACK-Pfad einschließlich CLI die Ausführung.
  Ein natives PID-Signal ohne den gepinnten Startintent ist kein ACK.
- **Betriebsart des Kindes.** Ein Codex-Companion startet im AgentLauncher-Modus `workspace-write` (Schreiben nur im
  SDK-Arbeitsbaum und in den Standard-Temp-Verzeichnissen des Launchers, Netz aus, keine Rückfrage); `restricted`
  startete Codex ohne Sandbox-Flags und ist dafür nicht mehr vorgesehen. Andere Provider bleiben bei `restricted`.
  Zusätzliche Schreibverzeichnisse sind nicht vorgesehen (Nutzerentscheidung offen): weder `~/.taskplan` noch
  Repositories sind beschreibbar. Ob Codex die Sandbox unter Windows wirklich durchsetzt, belegt erst der
  beaufsichtigte Test.
  `--report` und ein deaktiviertes Begleitprofil bleiben ohne SDK-Start
  nutzbar; alte profilnahe Claimdateien bleiben für die manuelle
  Reconciliation erhalten, sind aber kein unterstützter Start-/ACK-Pfad.
  Auch ein gespeicherter `accepted`-Claim ist nur mit passendem dauerhaftem
  Startattempt und gebundenem Acceptance-Beleg erneut als Erfolg ausgebbar.
  Unvollständige Altbestände bleiben lesbar und verlangen Reconciliation;
  ein bereits belegter Start benötigt dagegen bei späterem Idempotenzabruf
  keinen erneut laufenden Worker.
- Der Steueragent hat einen konkreten TASKPLAN-Auftrag mit gültigen Task-,
  Lock- und Scope-Gates sowie einen tatsächlich freien niedrigen/mittleren
  Slot und positives Providerbudget frisch geprüft. `max_luna` ist nur eine
  persönliche Obergrenze, keine Slotmessung.

## Einmaliger Ablauf

1. `python -X utf8 lib/session_boot.py --claim-companion <SESSION_ID>` liefert
   `claim_id`, `role` und `dispatch_name`. Ein bereits offener Claim wird
   wiedergegeben. Vor einem weiteren Versuch ist dessen Zustand zu klären.
   Bei konfiguriertem SDK-Workroot liegen Claim, Attempt und Reservation im
   einen kanonischen Datenverzeichnis des aktuellen OS-Nutzers unter
   `.ticket-master-companion/` (Windows: LocalAppData aus der OS-API;
   POSIX: Home aus der Nutzerkennung). Profilpfade, Umgebungsvariablen,
   Registry- und Workroot-Optionen wählen diesen Bereich nicht. Verschiedene
   gültige Workroots mit derselben oder verschiedenen Registries teilen daher
   die laufenden und ungewissen Startversuche. Der Workroot bleibt ein
   getrennter, kanonisch geprüfter SDK-Arbeitspfad. Vorherige profil- oder
   workrootgebundene Ledgers mit Inhalt müssen ausdrücklich reconciliert
   werden; sie werden nicht still als freie Kapazität übergangen.
2. Der Steueragent schreibt einen **privaten** Admission-Beleg. Schema:
   `ticket-master.companion-admission.v1`; Felder `session_id`, `claim_id`,
   `role`, `provider`, `model`, optional `model_class`, `issued_at`,
   `expires_at`, `management`, `agent_classes`, `slot`, `quota`, `task_gate`.
   Zeitstempel sind UTC und höchstens zwei Minuten gültig.
3. `management` enthält `source: collaboration.list_agents`, `checked_at`,
   das gekürzte tatsächliche Readback
   `{"agents":[{"agent_name":"...","agent_status":"running"}]}` und
   `sha256`. `agent_classes` klassifiziert **jeden** gelesenen Agenten als
   `low-medium`, `high` oder `other`; unbekannte Status werden abgelehnt.
   `slot.limit` ist eine positive Ganzzahl bis zur persönlichen Obergrenze.
   Die Klassifikation der **nativen Agenten** ist eine ausdrückliche
   Steueragenten-Attestation, keine aus Namen erratene Klasse.
   **Die Modellklasse des Companions wird nicht attestiert**, sondern aus der
   kanonischen Rollen-Matrix `models.local.json` (model-strategy, Schema 1.x)
   abgeleitet: `low-medium` nur, wenn das konfigurierte Modell des Providers in
   Tier `worker` oder `light_worker` von `automation_role_routing` steht; in
   einem höheren Tier (auch zusätzlich) gilt `high`. Unbekannte Modell-ID,
   veraltetes Modell, Modell ohne Tier, fehlendes Schema 1.x, fehlende oder
   unlesbare Datei: Abbruch vor dem Attempt. Ein im Beleg mitgeliefertes
   `model_class` darf der Ableitung nicht widersprechen. Pfad der Matrix:
   Umgebungsvariable `TM_MODEL_MATRIX`, sonst Profilfeld
   `settings.companion.model_matrix`, sonst (hostneutral) der erste vorhandene von
   `~/.claude/skills/model-strategy/models.local.json`,
   `~/.codex/skills/model-strategy/models.local.json`,
   `~/OneDrive/.TOPICS/.AI/.SKILLS/skills/dev/model-strategy/models.local.json`.
   Nur das `model_id` des Provider-Eintrags eines Tiers stellt ein Modell in
   dieses Tier; `reviewer_model_id` / `alt_model_id` zählen nie. Eine Matrix mit
   falscher Form (z. B. `tiers` oder `providers` als Liste) bricht sauber mit
   `ValueError` ab.
   **Modell und Effort je Rolle (`settings.companion.role_models`).** Optionales
   Profilfeld `{taskwriter|tasksolver|maintainer: {"model": "...", "effort": "..."}}`
   (beide nicht leere Zeichenketten, nur bekannte Rollen, sonst nichts). Ein
   Eintrag ersetzt Modell und Effort des TASKPLAN-Rollenprofils nur für diesen
   Dispatch (TASKPLANs eigene Werte dürfen dann leer sein); Provider und Rolle
   werden weiter gegen TASKPLAN geprüft, ohne Eintrag ändert sich nichts. Vor
   jedem Attempt, alles fail-closed: das Modell muss `low-medium` sein (s. o.) und
   zum `model` im Beleg passen; der Effort muss in den `effort_levels` des Modells
   in der Matrix stehen (gpt-6-luna: medium/high/max, `xhigh` ist ungültig) und
   höchstens der Tier-Obergrenze `reasoning_effort` des Provider-Eintrags in
   `worker` / `light_worker` entsprechen (steht das Modell in beiden Tiers, gilt
   die höhere Grenze; ein Tier ohne Obergrenze stoppt den Start). Ordnung:
   low < medium < high < xhigh < max.
4. `quota` enthält den geprüften `provider`, `checked_at`, ein natives
   `readback` mit `status: OK`, eigenem `checked_at` und positiv gemessenem
   `remaining_percent` oder `windows.<fenster>.remaining_percent` sowie
   `sha256`. **Alle** gelieferten Werte desselben Providerbelegs sind
   wirksame Grenzen: der kleinste gemessene Rest ist maßgeblich; null,
   fehlende oder ungültige Fenster sperren den Start. Zusätzlich gilt die
   **Sparschwelle** des Audit-Gates: Dieselben Werte (`sparmodus_used_pct`,
   Standard 80, aus derselben Schwellen-Datei `token_budget_config.json` bzw.
   `thresholds_path`) bedeuten hier, dass der Rest **mehr als 100 − Schwelle**
   Prozent betragen muss (Standard: über 20 %); bei oder unter der Schwelle gibt
   es keinen Start. Welches Fenster gemeint ist, entscheidet die gemessene Länge
   `window_minutes` (Codex meldet nur `primary`/`secondary`, aktuell `primary` =
   10080 Minuten = Wochenfenster): bis 300 Minuten gilt die 5-Stunden-Schwelle,
   ab 10080 Minuten `thresholds_seven_day.sparmodus_used_pct` derselben Datei
   (fehlt Abschnitt oder Schlüssel, gelten wie im Budget-Hook die Wochen-Defaults
   80/97, nicht der 5-Stunden-Wert). Die Namen `five_hour`/`5h` und
   `seven_day`/`7d`/`weekly` (Claude) zählen nur, wenn `window_minutes` ganz fehlt; ein vorhandenes, aber unbrauchbares
   `window_minutes` (Zeichenkette, NaN, unendlich, Wahrheitswert) macht das Fenster zum unbekannten.
   Ein nicht einordenbares Fenster und das oberste `remaining_percent` müssen die
   strengere der beiden Schwellen überschreiten. `status: OK` allein belegt kein Budget. Ist ein solcher Readback für den Anbieter nicht erhältlich,
   bleibt der Start offen. Beide SHA-256-Werte sind die Hex-Digests von
   `json.dumps(readback, sort_keys=True, separators=(",", ":"),
   ensure_ascii=True).encode("utf-8")`.
5. `task_gate` enthält `status: ready`, die Claim-`role`, `locks: clear`,
   `scope: authorized`, eine konkrete `task_ref` und eine prüfbare `source`
   des aktuellen Selektor-/Aufgabenbelegs. Der Adapter wertet keine freien
   Befehle oder Promptpfade aus diesem Feld aus.
6. `python -X utf8 lib/session_boot.py --dispatch-companion <SESSION_ID>
   --admission-file <PRIVATE_JSON>` führt nach erneuter Prüfung genau einen
   SDK-Startversuch aus. Vor dem Aufruf wird ein exklusiver Attempt-Beleg
   im gemeinsamen OS-Nutzer-Ledger angelegt; dessen Dateilock serialisiert
   auch Starts aus unterschiedlichen Sitzungsprofilordnern. Unter demselben
   Lock werden vorhandene Claims und Attempts mit der AgentLauncher-Registry
   abgeglichen.
   Ein laufender eigener SDK-Child zählt zusätzlich zur nativen Chat-Belegung;
   ein unlesbarer Registryeintrag oder ungewisser Start lässt keinen freien
   Slot entstehen. Die tatsächlichen Management- und Quotenmesszeiten müssen
   nach früheren Startversuchen liegen; ein neues `issued_at` verjüngt keine
   alte Messung. Der SDK-Name ist ausschließlich
   der Claim-`dispatch_name`. Der SDK erhält den zuvor kanonisch aufgelösten
   `agent_launcher_work_root` als seinen Arbeitsort, niemals den OS-Ledgerort.
   Vor `AgentLauncher.start()` werden sein nativer Child-Arbeitsordner
   `work_dir_for(dispatch_name)` und dessen aufgelöster Default-CWD geprüft:
   ein bereits vorhandener Junction-/Symlink-Ausbruch aus dem SDK-Root sperrt
   den Start. Beide Pfade werden im vorhandenen Attempt-Beleg gepinnt. Ein
   ACK verlangt vollständige, übereinstimmende native Registryfelder
   `work_dir` und `cwd` sowie den weiterhin passenden Pfadreadback;
   das zusätzliche `ticket_master_work_root` allein genügt nie. Fehlende
   oder widersprüchliche Felder halten den Claim offen. Die Prüfung ist
   keine allgemeine Garantie gegen Pfadänderungen zwischen Dateisystem-
   Readback und SDK-Start.
   SDK-Aufruf und ACK verwenden denselben vor dem Start festgehaltenen
   Konfigurationsstand; eine nachträgliche Änderung des vom Aufrufer
   übergebenen Dictionaries verschiebt weder Arbeitsort noch ACK. Erst
   `StartResult.ok` plus der **bestehende** `companion_ack`-Registryprüfer
   ergibt `accepted`.

**Automatischer Auflöser für unregistrierte Attempts.** Ein Attempt ohne
AgentLauncher-Registryeintrag und ohne Annahmebeleg sperrte früher jeden
späteren Dispatch des OS-Nutzers dauerhaft. Jetzt wird er unter der
gemeinsamen Reservation als `abandoned` markiert (Felder `abandoned_at`,
`abandoned_reason`, `previous_status` im Attempt, dazu eine Zeile in
`.companion-reconcile.log` im Claim-Ledger), wenn **alle** Bedingungen gelten:
(1) der Attempt ist älter als 15 Minuten (ein Start in Gang hat dann längst
registriert), (2) er trägt seinen `expected_work_dir` und `expected_cwd`,
(3) ein vollständiger, fehlerfreier Prozessscan findet keinen Prozess des
OS-Nutzers, der nach dem Attempt entstanden ist und den Dispatch-Namen in der
Befehlszeile trägt oder im Arbeitsordner läuft. Prozesse mit **unlesbarem
Eigentümer** (geschützt oder erhöht) und Startzeit nach dem Attempt gelten als
unklar (`unknown`, gesperrt), sobald das Kind erhöht gewesen sein könnte: Der
Attempt speichert `elevated` (true/false/null); fehlt die Angabe oder ist sie
true und läuft der Auflöser selbst nicht erhöht, bleibt das ein toter Winkel.
Ein nicht erhöhter Attempt kann kein erhöhtes Kind haben. Lebender, unklarer (psutil
fehlt, eigener Prozess unlesbar) oder jüngerer Zustand bleibt gesperrt, es gibt
nie einen Doppelstart. Das Protokoll nennt, wer aufgelöst hat (`resolved_by`:
Session-ID, pid, Host), und wird synchronisiert geschrieben, **bevor** der Attempt
`abandoned` wird: Es gibt keinen `abandoned`-Attempt ohne Logzeile; scheitert eines
von beiden, bleibt der Attempt gesperrt. Ein `abandoned` Attempt gibt den Slot frei, der Claim
selbst wird trotzdem **nicht** erneut gestartet. Der Attempt-Status folgt dem
Start: `invoked-unknown` → `launcher-raised` | `start-not-certified` |
`ack-unavailable` | `accepted` | `abandoned`.

**Altattempts ohne `elevated`-Feld.** Attempts aus der Zeit vor dem Feld (oder mit
`elevated: null`) zählen als „erhöht“. Ein nicht erhöhter Auflöserlauf kann dann
nicht ausschließen, dass ein erhöhtes Kind des Kontos mit unlesbarem Eigentümer
läuft, und lässt den Attempt gesperrt. **Ausweg:** Aus einer erhöhten Sitzung
(Administrator/root) den **reinen Auflöserlauf** starten:
`python -X utf8 lib/session_boot.py --reconcile-companion`. Er startet nie einen
Companion (kein Admission-Beleg, kein TASKPLAN, kein `AgentLauncher.start`), wendet
dieselben Regeln und dasselbe Log an wie der automatische Auflöser und meldet je
Attempt `abandoned` oder `blocked` (mit Hinweis). Ein erhöhter Auflöser sieht alle
Prozesse und kann den Attempt bei sauberem Scan auflösen. Ein erhöhter
**Dispatch** ist dafür nicht nötig und nicht gewünscht: Er würde bei bestandenen
Gates einen erhöhten Companion starten. Den Attempt von
Hand zu editieren oder zu löschen ist kein Ausweg (kein Beleg, keine Logzeile).

**Kein Start ohne Claim.** Weder der SDK-Pfad noch ein nativer Agent-Spawn darf
einen Companion ohne erfolgreichen `--claim-companion` für genau diese Session-ID
starten (Prompt-Schritt (c8)); fehlt Runtime, Modell, Slot oder Quotenreadback,
wird weder quittiert noch gestartet. Die Regel gilt für den **automatischen**
Rollen-Companion; ein ausdrücklich vom Nutzer im Rollenmenü gewählter `spawn` und
das Companion-Muster für Ticket-Serien sind davon nicht berührt.

`pending-reconcile` bedeutet: Ein Start könnte stattgefunden haben. Den
eigenen Attempt, Claim und AgentLauncher-Registry-/Prozessbeleg prüfen; **kein
zweiter Start desselben Claims**, kein fremder Prozesskill und kein blindes
Löschen. Bei eindeutig fehlgeschlagenem Vorstart kann die zuständige
Steuerung einen neuen, dokumentierten Wiederanlauf planen; die Software
entfernt einen Attempt nie, löst aber einen **nachweislich toten** automatisch
auf (nächster Absatz). Ein späterer Admission-
Beleg muss nach dem vorherigen Startversuch neu gemessen werden. Die
AgentLauncher-Registry wird unter der gemeinsamen Reservation separat gelesen,
weil native Chat-Verwaltung SDK-Prozesse nicht zuverlässig enthält. Nur ein
identitätsgebunden laufender Child wird gezählt; eine nachweislich beendete
PID/Geburtszeitbindung gibt den Platz frei. Unklare Prozesszustände bleiben
gesperrt. Native Chat-Spawns ohne AgentLauncher-Registry werden hier nicht
als Annahme verbucht.

## Späterer isolierter Runtime-Kandidat

Nach unabhängigem Source-GO kann ein ausdrücklich beaufsichtigter Test ein
separates privates Profil mit `runtime_compatibility: active` nutzen. Unter
derselben OS-Nutzerkennung teilt es Claim-/Attemptledger und Reservation mit
dem persönlichen Profil, auch bei einem anderen SDK-Workroot. Ein eigener
Workroot oder eine eigene Registry ist kein isolierender Freislot.
`TM_SESSION_PROFILE` hat Vorrang vor
`session_profile_path` in der Konfiguration; der steuernde Agent muss diesen
Wert für den konkreten Prozess nachweisen. `TASKPLAN_CONFIG` wählt eine
isolierte TASKPLAN-Konfiguration mit explizitem Rollenmodell. Das persönliche
Profil bleibt währenddessen `pending`. Ein isoliertes SDK-Registryverzeichnis
darf keine vorhandene Produktivbelegung verbergen: die Nutzerstandard-Registry
wird zusätzlich geprüft, wenn sie vorhanden ist; bei anderen bekannten
Produktiv-Registryorten oder unbekannter Belegung hält die Steuerung den
Test an. Der aktuelle Code behauptet weder vollständige OS-Belegungssicht
noch Runtime-Wirksamkeit ohne echten Child-, Claim- und PID-/Geburtszeitbeleg.

Die Hashes binden die vom **berechtigten Steueragenten** gelieferten Readbacks
an den Beleg. Sie sind keine Signatur und verleihen einer erfundenen Datei
keine Autorität. Tests mit Fake-SDK und Fake-Readbacks belegen ausschließlich
Codeverhalten; ein Runtime-GO erfordert einen späteren echten, beaufsichtigten
Start in der installierten Zielumgebung.

<img src="assets/banner.png" alt="ticket-master" width="100%">

# ticket-master

Ein plattformübergreifender, multi-provider **Workflow / Betriebsmodus** für einen KI-Coding-Agenten.

ticket-master ist ein Workflow/Betriebsmodus für einen KI-Coding-Agenten, kein Tool,
das eigenständig handelt. Du hältst eine Agenten-Session (**„Position 0"**) in deinem
Terminal offen; sobald dir ein Bug, ein Änderungswunsch oder ein Projektproblem
auffällt, tippst du es einfach ein. Indem der Agent diesem Workflow folgt, nimmt er es
als strukturiertes Ticket auf, ordnet es dem richtigen Projekt zu, bewertet es und
routet es — entweder per Delegation an den besten verfügbaren KI-Provider/Subagenten
für einen Sofort-Fix, oder durch Einpflegen ins projekteigene Task-Management, wenn
Delegation nicht sinnvoll ist. Plattformübergreifend (Windows/macOS/Linux),
multi-provider (Claude Code, Codex, agy/Gemini).

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Attribution: NOTICE](https://img.shields.io/badge/Attribution-NOTICE-blue.svg)](NOTICE)
[![Version](https://img.shields.io/badge/version-1.12.0-blue.svg)](VERSION)
[![CI](https://github.com/open201miles/ticket-master/actions/workflows/tests.yml/badge.svg)](https://github.com/open201miles/ticket-master/actions/workflows/tests.yml)
[![Pytest-Status](https://img.shields.io/badge/pytest-808%20passed-brightgreen.svg)](tests/)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue.svg)](pyproject.toml)
[![Datenschutz](https://img.shields.io/badge/privacy-100%25%20Local--First%20%7C%20Zero--Egress-success.svg)](#sec-05)
[![Sicherheit](https://img.shields.io/badge/security-RunAsInvoker%20%7C%20Non--Elevation-informational.svg)](SECURITY.md)
[![Sicherheits-SLA](https://img.shields.io/badge/security%20SLA-48h%20%2F%205d-blue.svg)](SECURITY.md)
[![Drittanbieter auditiert](https://img.shields.io/badge/third--party-audited%20%7C%200%20Dependencies-success.svg)](THIRD_PARTY_LICENSES.md)
[![Verifiziert](https://img.shields.io/badge/Verified-2026--10--09-blue.svg)](MARKETING-LOG.txt)
[![Letzte Prüfung](https://img.shields.io/badge/Last--Checked-2026--10--09-success.svg)](MARKETING-LOG.txt)
[![Marketing-Log](https://img.shields.io/badge/marketing%20log-active-blueviolet.svg)](MARKETING-LOG.txt)
[![LLM Bereit](https://img.shields.io/badge/llms.txt-ready-purple.svg)](llms.txt)
[![Provider](https://img.shields.io/badge/providers-Claude%20%7C%20Codex%20%7C%20Gemini-orange)](#sec-09)
[![Ecosystem: ellmos-ai](https://img.shields.io/badge/Ecosystem-ellmos--ai-blue.svg)](https://github.com/ellmos-ai)
[![Umbrella: open-bricks](https://img.shields.io/badge/Umbrella-open--bricks-blueviolet.svg)](https://github.com/open-bricks)

---

🇬🇧 [English documentation → README.md](README.md)

> [!NOTE]
> KI-Agenten und RAG-Indexer finden maschinenlesbare Kontextinformationen, Suchbegriffe und Einstiegspunkte in [llms.txt](llms.txt).

**Release-Status:** `v1.12.0` — `VERSION` und `pyproject.toml` melden beide `1.12.0`; dieses Release ergänzt die optionale `system-auditor`-Brücke (`lib/auditor_bridge.py`: Spawn/Skip-Verdikt, Sparmodus-Gate, Findings-zu-Tickets-Dedup) sowie die zuvor unversionierte TM-Kurzsprache/Boot-Kurzhilfe und das fail-closed Queue-ID-Gate. Es folgt auf den PEP-639-/SPDX-Metadaten-Patch `v1.11.3`, die nicht mutierende Einzelticket-`--dry-run`-Vorschau aus `v1.11.2`, das Routing-v2-Release `v1.11.0` und die mit `v1.10.0` getaggte Auskapselung von TICKET-WRITER/SIG-TU nach `open201miles/system-auditor`. Eine gesonderte Veröffentlichung (PyPI, npm, …) wird nicht behauptet.

---

## Schnellnavigation

1. [Überblick](#1-overview)
2. [Kernfunktionen](#2-key-capabilities)
3. [Zielgruppen & Auffindbarkeit](#3-target-personas--discoverability)
4. [Vergleichsmatrix gegenüber Alternativen](#4-comparative-matrix-vs-alternatives)
5. [Governance & Laufzeit-Invarianten](#5-governance--runtime-invariants)
6. [Architektur & Routing-Ablauf](#6-architecture--routing-flow)
7. [Rollen & Auditor-Brücke](#7-roles--auditor-bridge)
8. [Formlose Einreichung & Boot-Menü](#8-informal-intake--boot-menu)
9. [Schnellstart & Starter](#9-quick-start--starters)
10. [Konfiguration & Multi-Host](#10-configuration--multi-host)
11. [Routingvertrag v2 & Score-Formel](#11-routing-contract-v2--score-formula)
12. [Cloud-Ready Multi-System Claim-Konvention](#12-cloud-ready-multi-system-claim-convention)
13. [Personal-Assistant-Ausbau & Delegation](#13-personal-assistant-expansion--delegation)
14. [Test-Suite & Verifikations-Gates](#14-test-suite--verification-gates)
15. [Ökosystem & Geschwisterwerkzeuge](#15-ecosystem--sibling-tools)
16. [Drittanbieter-Lizenzen & Transparenz](#16-third-party-licenses--transparency)
17. [Sicherheitsrichtlinie & SLA](#17-security-policy--sla)
18. [Lizenz & Maintainer](#18-license--maintainers)

---

<a id="sec-01"></a>
<a id="1-overview"></a>
<a id="1-ueberblick"></a>
<a id="ueberblick"></a>
## 1. Überblick

`ticket-master` ist ein prompt-gesteuerter Workflow und Betriebsmodus, der eine aktive KI-Coding-Agenten-Sitzung in eine strukturierte, verlässliche **Position-0-Triage-Konsole** verwandelt. Anstatt als intransparenter, autonomer Hintergrunddienst zu agieren, stattet `ticket-master` den Agenten im Terminal mit systematischen Aufnahme-, Bewertungs-, Zuweisungs- und Routing-Fähigkeiten über den gesamten lokalen Repository-Bestand aus.

Fällt während der Softwareentwicklung ein Bug, ein Refactoring-Bedarf oder eine Feature-Idee auf, wird diese formlos in die geöffnete Sitzung eingetippt. Der Agent strukturiert die Meldung in ein auditiertes Ticket, bewertet die Komplexität über fünf Dimensionen und delegiert die Aufgabe deterministisch an die am besten geeignete Provider-CLI (wie Claude Code, OpenAI Codex oder agy/Gemini) oder pflegt sie in das lokale Taskboard des Zielprojekts ein, falls Kontingente oder Prioritäten einen Aufschub erfordern.

Das System folgt einer strikten Local-First-Philosophie: Sämtliche Warteschlangen, Tickets, Lebenszyklusordner und Audit-Logs verbleiben direkt auf dem lokalen Dateisystem. Die Koordination zwischen mehreren Entwicklungsrechnern erfolgt nahtlos über cloud-synchronisierten Speicher mittels atomarer Datei-Umbenennungen – ohne Datenbankserver, Cloud-Locks oder Hintergrund-Daemons.

---

<a id="sec-02"></a>
<a id="2-key-capabilities"></a>
<a id="2-kernfunktionen"></a>
<a id="kernfunktionen"></a>
## 2. Kernfunktionen

| Kernfunktion | Beschreibung |
|---|---|
| **Schlanke Router-Architektur** | Hält den primären Triage-Agenten reaktionsschnell und schlank; die Code-Ausführung wird an Sub-Agenten delegiert, die kompakt Bericht erstatten. |
| **Score-basiertes 5D-Routing** | Bewertet jedes Ticket über Klarheit, Komplexität, Kreativität, Kontext und Kritikalität zur Bestimmung der passenden Provider-Stufe (Tiers 1–4). |
| **Token-sparendes Companion-Muster** | Fasst Tickets derselben Domäne in einem dedizierten Companion-Subagenten zusammen; Orientierungskosten fallen nur einmalig an. |
| **Atomare Multi-System-Claims** | Multi-Host-sicheres Claim-Verfahren (`.claim-<host>-<ts>`) über atomare Dateisystem-Renames; 0 Datenbank-Abhängigkeiten, 0 Sync-Konflikte. |
| **Deterministische Fallback-Ketten** | Mehrstufig konfigurierte Fallbacks garantieren, dass Aufgaben auch bei Provider-Ausfällen oder Rate-Limits nicht verloren gehen. |
| **Formloser Intake & Formalisierung** | Automatische Erfassung formloser Notizen in `INBOX/` mit zeichengetreuer Aufbewahrung im `ORIGINALTEXT`-Block und sicherer Archivierung. |
| **Auditor-Brücke & Sparmodus-Gate** | Nahtlose Schnittstelle zu `open201miles/system-auditor`; wandelt Prüfbefunde fehlersicher unter Beachtung aktiver Token-Sparstufen in Entwurfstickets um. |
| **Trithon-Shadow-Projektion (Phase 1)** | Erstellt eine lokale, pointer-only SQLite-Projektion mit atomaren Rebuilds, idempotenten Imports, Crash-Recovery und einem No-op-Mock-Executor; Ticketdateien und Produktionslaufzeit bleiben unverändert. |
| **Messages-Line-Vertragskern** | Ergänzt abrufbare Text-Message-Tickets mit stabiler Nachrichten-/Thread-/ReceiptID, ein persistentes Quittungs-Ledger je Nachricht und ein reines Quellenregister; es werden keine Nachrichten versendet und keine Transportqueue angelegt. |
| **0 externe Laufzeit-Abhängigkeiten** | Der Kern läuft vollständig auf der reinen Python-Standardbibliothek (`dependencies = []`); maximale Portabilität und Langlebigkeit. |
| **Unprivilegierte Ausführung** | Läuft standardmäßig im Benutzermodus (`RunAsInvoker`) ohne Administratorrechte, Root-Zugriff oder UAC-Prompts. |

---

<a id="sec-03"></a>
<a id="3-target-personas--discoverability"></a>
<a id="3-zielgruppen--auffindbarkeit"></a>
<a id="zielgruppen--auffindbarkeit"></a>
## 3. Zielgruppen & Auffindbarkeit

`ticket-master` löst Aufgaben-Orchestrierungs-, Triage- und Delegationsherausforderungen für vier primäre Entwickler-Zielgruppen:

| Persona-ID | Zielgruppe | Primärer Bedarf | ticket-master Lösungsarchitektur |
|---|---|---|---|
| `[PERSONA-01]` | **Autonome KI-Coding-Agent-Engineers & Schwarm-Operatoren** | Deterministisches, strukturiertes und token-effizientes Routing von Programmieraufgaben an spezialisierte CLI-Agenten ohne manuelle Kontextübergabe. | „Position 0"-Triage-Konsole, 5-Dimensionen-Scoring (`10 - Clarity + Complexity + Creativity + Context + Criticality`), kompaktes Rückgabeprotokoll und Companion-Wiederverwendung. |
| `[PERSONA-02]` | **Multi-Host & DevOps Automation Engineers** | Serverlose, plattformübergreifende Task-Queue-Verwaltung auf Windows, macOS und Linux ohne fragile Cloud-Lockouts oder Message-Broker. | Cloud-fähige Queue mit atomaren Dateinamen-Claims (`.claim-<host>-<ts>`), 0 externe Broker/Server und fail-closed Queue-Root-Prüfung. |
| `[PERSONA-03]` | **Solo-Entwickler, Maintainer & CLI-Power-User** | Nahtlose Erfassung von Bug-Meldungen und Feature-Gedanken direkt aus dem Terminal ohne Unterbrechung des aktiven Programmierflusses. | Prompt-gesteuerte formlose Notizaufnahme (`--from-file`), byte-identische Erhaltung des Originaltexts in `ORIGINALTEXT` und saubere Projekt-Taskboard-Ablage. |
| `[PERSONA-04]` | **Enterprise AI Safety, Governance & Compliance Officers** | Transparente, lokale Ausführungsgrenzen ohne Datenabfluss, lückenlose Ticket-Historie und verbindliche Lizenz- und Sicherheitszusagen. | 100% Offline-Architektur ohne Netzwerk-Egress, unprivilegierter `RunAsInvoker`-Benutzermodus, 0 Laufzeit-Abhängigkeiten und 48-Stunden Sicherheits-SLA. |

### High-Intent Suchbegriffe

Zur schnellen Auffindbarkeit in Entwickler-Verzeichnissen, Paketmanagern und Dokumentationssystemen:
- `plattformübergreifender Multi-Provider LLM Task-Router für KI-Coding-Agenten`
- `KI-Agenten Triage-Konsole für Claude Codex und Gemini`
- `score-basiertes Prompt-gesteuertes Ticket-Routing für autonome Agenten`
- `cloud-synchronisierte Multi-Host Agenten-Queue mit atomarem Claim-Rename`
- `lokale Zero-Egress Aufgabenverwaltung und Triage für Software-Projekte`
- `Companion-Muster Wiederverwendung von Sub-Agenten zur Token-Ersparnis`
- `formlose Ticketerfassung und automatische Formalisierung per CLI`
- `reine Python Standardbibliothek Task-Router ohne externe Abhängigkeiten`

---

<a id="sec-04"></a>
<a id="4-comparative-matrix-vs-alternatives"></a>
<a id="4-vergleichsmatrix-gegenueber-alternativen"></a>
<a id="vergleichsmatrix-gegenueber-alternativen"></a>
## 4. Vergleichsmatrix gegenüber Alternativen

Die folgende Matrix vergleicht `ticket-master` mit bestehenden Issue-Trackern, Agenten-Plattformen und Task-Queues anhand von 10 technischen Dimensionen, die direkt auf unsere Governance-Invarianten abgestimmt sind:

| Technische Dimension | Governance-Invariante | ticket-master | Traditionelle Issue-Tracker (Jira / Linear / GitHub) | Cloud-KI-Agenten-Plattformen (CrewAI / AutoGPT) | Ad-Hoc Chatbot-Fenster (ChatGPT / Claude Web) | Verteilte Task-Queues (Celery / RabbitMQ) |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| **1. Offline-First & Zero Egress** | `INV-LOCAL-01` | **100% Lokal (Lokale Platte, 0 Telemetrie)** | Niedrig (Zwingendes SaaS/Cloud-Lock-in) | Niedrig (Zentrale Cloud-Telemetrie) | Niedrig (Proprietäre Cloud-Server) | Hoch (Self-hosted) / Niedrig (Cloud) |
| **2. Prompt-Driven Agent Native** | `INV-WORKFLOW-02` | **Position-0-Agenten-Betriebsmodus** | Keine (Statische Web-Formulare/APIs) | Teilweise (Intransparente Daemon-Schleifen) | Gering (Manuelles Copy-Paste im Chat) | Keine (Reine Programmier-APIs/Worker) |
| **3. Score-Basiertes 5D-Routing** | `INV-ROUTING-03` | **Deterministisches 5-Dimensionen-Scoring** | Keine (Manuelle Prioritäts-Labels) | Unvorhersehbar (Ad-Hoc LLM-Routing) | Keine (Nutzer wählt Modell manuell) | Basis (Ganzzahlige Prioritäten/Queues) |
| **4. Atomare Multi-System-Claims** | `INV-CLAIM-04` | **Atomarer Datei-Rename (`.claim-…`)** | DB-Zeilensperren / SaaS-API | Cloud-DB-Sperren / Redis | Keine (Manueller Einzelnutzer) | Broker-verwaltete Consumer-Locks |
| **5. Token-sparendes Companion-Muster** | `INV-COMPANION-05` | **Wiederverwendbare Domänen-Begleiter** | Keine | Gering (Voller Kontext pro Task gesendet) | Keine (Manuelle Neuorientierung) | Keine |
| **6. Formloser Intake & Formalisierung** | `INV-INTAKE-06` | **Byte-erhaltend (`--from-file`)** | Keine (Weist Freitext-Dateien ab) | Gering (Unstrukturierte Prompt-Dumps) | Hoch (Akzeptiert Freitext, kein Schema) | Keine (Erfordert striktes Schema) |
| **7. Auditor-Brücke & Sparmodus** | `INV-AUDITOR-07` | **Fail-Closed Token-Budget-Gate** | Keine | Keine | Keine | Keine |
| **8. Unprivilegierte Ausführung** | `INV-UNPRIV-08` | **Strikter RunAsInvoker (Benutzermodus)** | Entfällt (Webanwendung) | Erfordert oft privilegierte Docker-Rechte | Entfällt (Browser) | Erfordert oft Systemdienst-Rechte |
| **9. 0 Pflicht-Abhängigkeiten** | `INV-PORTABLE-09` | **Reine Python-Standardbibliothek (`[]`)** | Schwere Web-Stacks | Umfangreiche Abhängigkeitsbäume | Entfällt | Schwere Broker-Pakete (Erlang, Redis) |
| **10. Sicherheits-SLA & Multi-OS CI** | `INV-SLA-10` | **48h SLA / Windows & Linux Matrix** | Enterprise-Hersteller-SLA | Community / Inaktiv | Proprietäre AGB-Bedingungen | Open-Source-Community |

---

<a id="sec-05"></a>
<a id="5-governance--runtime-invariants"></a>
<a id="5-governance--laufzeit-invarianten"></a>
<a id="governance--laufzeit-invarianten"></a>
## 5. Governance & Laufzeit-Invarianten

`ticket-master` wird nach zehn unverhandelbaren Governance- und Laufzeit-Invarianten entwickelt und betrieben:

- **`INV-LOCAL-01` (100% Offline & Local-First Zero-Egress):** Sämtliche Tickets, Lebenszyklus-Ordner (`INBOX`, `ACTIONABLE`, `QUEUED`, `BLOCKED`, `WAITING`, `USER`, `PARKED`, `PENDING`, `SOLVED`), Konfigurationen und Audit-Logs verbleiben ausnahmslos auf dem lokalen Dateisystem oder nutzergesteuerten Cloud-Sync-Verzeichnissen. Keine externen Netzwerkaufrufe, keine Telemetrie, kein Datenabfluss. Ausnahme: die Opt-in-Kopplung `bach_lease` (standardmäßig aus, siehe CHANGELOG) spricht mit dem von dir konfigurierten Lead.
- **`INV-WORKFLOW-02` (Prompt-Driven Agent-Native Workflow):** `ticket-master` fungiert als transparenter Arbeitsmodus („Position 0") für KI-Coding-Agenten. Der Agent führt die Schritte anhand strukturierter Prompts aus; keine intransparenten Hintergrund-Daemons übernehmen unüberwachte Eigenaktionen.
- **`INV-ROUTING-03` (Score-Based 5-Dimension Routing):** Jedes Ticket wird objektiv nach fünf Dimensionen bewertet: Klarheit, Komplexität, Kreativität, Kontext und Kritikalität. Das Routing erfolgt anhand von Provider-Fähigkeitsstufen mit deterministischen Fallback-Ketten.
- **`INV-CLAIM-04` (Atomic Multi-System Claim Convention):** Die Koordination zwischen mehreren Entwicklungsknoten basiert ausschließlich auf atomaren Dateisystem-Renames (`.claim-<host>-<ts>`). Keine Datenbankserver, keine Lock-Dateien, keine Cloud-Sync-Blockaden. Ausnahme: die Opt-in-Kopplung `bach_lease` (standardmäßig aus) nimmt zusätzlich vor einem Claim eine Lease auf einer zentralen Task-DB.
- **`INV-COMPANION-05` (Token-Saving Companion Pattern):** Bei Ticket-Serien derselben Domäne wird ein Companion-Subagent gestartet und wiederverwendet. Dadurch fallen Orientierungskosten nur einmal an, was den Token-Verbrauch drastisch reduziert.
- **`INV-INTAKE-06` (Informal Intake & Byte-Preserving Formalization):** Formlose Notizen in `INBOX/` werden durch `ticket_writer.py --from-file` idempotent mit einem Ticket-Header versehen, im `ORIGINALTEXT`-Block zeichengetreu bewahrt und nach `INBOX/_formalisiert/` verschoben, ohne Originale zu löschen.
- **`INV-AUDITOR-07` (Auditor Bridge & Fail-Closed Sparmodus Gate):** Die Brücke zu `open201miles/system-auditor` respektiert aktive Token-Sparmodus-Stufen (`spar_gate`), verhindert unnötige Läufe und wandelt Befunde mit automatischer Deduplizierung in Entwurfstickets um.
- **`INV-UNPRIV-08` (Unprivileged User-Mode Operation — `RunAsInvoker`):** Alle Werkzeuge, Starter und Skripte laufen mit normalen Benutzerrechten ohne UAC-Elevation, Root-Rechte oder administrative Privilegien.
- **`INV-PORTABLE-09` (Zero Mandatory Runtime Dependencies):** Kern und Kommandozeilenwerkzeuge nutzen ausschließlich die Python-Standardbibliothek (`dependencies = []`). Optionale Extras wie `clutch-router` sind sauber isoliert.
- **`INV-SLA-10` (Open-Source Governance & 48h Security SLA):** Freie MIT-Lizenz, offene PEP 621/639 Metadaten, Multi-OS CI-Matrix (Ubuntu, Windows) auf Python 3.10–3.13 und ein verbindliches 48-Stunden-Sicherheits-Reaktionsfenster.

---

<a id="sec-06"></a>
<a id="6-architecture--routing-flow"></a>
<a id="6-architektur--routing-ablauf"></a>
<a id="architektur--routing-ablauf"></a>
## 6. Architektur & Routing-Ablauf

ticket-master ist ein **prompt-gesteuerter Workflow**: Der Agent liest den
TICKET-MASTER-Prompt und folgt ihm. Jeder Schritt unten ist etwas, das der *Agent*
tut, indem er dem Prompt folgt — nichts läuft von selbst.

```
You report a bug or change request
        |
        v
[A] Intake — ticket file created, project assigned (GATE1)
        |
        v
[2-5] Characterise → Score → Match provider → Rank 3 candidates (GATE2)
        |
        v
[B] Delegate to best available provider (GATE4 success check + fallback chain)
        |
   or   v
[C] Write to project task management (usage limit / all unavailable)
        |
        v
Position 0 — waiting for next ticket
```

```mermaid
graph TD
    User([Nutzer meldet Bug / Änderung]) --> Position0[Triage-Konsole: Position 0]
    Position0 --> GATE1{GATE 1: Intake}
    GATE1 -->|Erzeugen via ticket_writer.py| TxtFile[tickets/INBOX/T-YYYYMMDD-#########.txt]
    TxtFile --> GATE2{GATE 2: Charakterisieren & Bewerten}
    GATE2 -->|Score berechnen| Score[Score = 10-Klarheit + Komplexität + Kreativität + Kontext + Kritikalität]
    Score --> Router{Router-Entscheidung}
    
    Router -->|Tier 1-4 & Dringend| GATE4{GATE 4: Delegieren}
    Router -->|Backlog/Geringe Dringlichkeit| TaskDB[Projekt-Taskboard<br>tickets/PARKED/]
    Router -->|Manuelle Übergabe| UserHandoff[Nutzer-Entscheidung<br>tickets/USER/]
    
    GATE4 -->|Erfolg| Solved[tickets/SOLVED/<br>Commit & Verifizieren]
    GATE4 -->|Fehlschlag / Timeout| Fallback[Fallback-Kette<br>Nächster Provider]
    Fallback --> GATE4
```

### End-to-End Triage- & Delegierungs-Sequenzdiagramm

Die Stufen folgen dem [kanonischen Ablauf](prompts/TICKET-MASTER.de.md): GATE 1 bestätigt Projekt-/Endpunktzuordnung; GATE 4 prüft das Ergebnis nach der Delegierung. Primär gilt der konfigurierte Router; die 5-Dimensionen-Bewertung ist ein Fallback.

Das folgende Sequenzdiagramm veranschaulicht den interaktiven Lebenszyklus von der formlosen Meldung über die kanonische Ticket-Prägung, die 5-Dimensionen-Bewertung, die autonome Subagenten-Ausführung über Claude Code, Codex und Gemini, die Testverifikation bis zum finalen Ledger-Abschluss:

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Entwickler / Nutzer
    participant P0 as Position 0 (Triage-Konsole)
    participant Writer as Kanonischer Ticket-Writer
    participant G1 as GATE 1 (Projekt- & Endpunktbestätigung)
    participant G2 as GATE 2 (Gerankte Routing-Kandidaten)
    participant G4 as GATE 4 (Erfolgsprüfung)
    participant FS as Lokales Dateisystem (tickets/)
    participant Sub as Ziel-Agent (Claude / Codex / Gemini)
    participant Git as Projekt-Git-Repository

    Dev->>P0: Problem, Bug oder Feature-Wunsch eingeben
    P0->>Writer: Formalisierung des Intake-Auftrags
    Writer->>FS: Kanonisches Ticket prägen (tickets/INBOX/T-YYYYMMDD-#########.txt)
    FS-->>P0: Ticket angelegt mit byte-erhaltendem Originaltext
    P0->>G1: Projekt und Endpunkt anhand der Steuerungsdatei bestätigen
    G1-->>P0: Projekt und Endpunkt bestätigt
    P0->>G2: Konfigurierten Router oder 5-Dimensionen-Fallback wählen
    G2-->>P0: Gewählter Provider & Fallback-Kette
    alt Sofort-Fix (Stufe 1-4 & dringend)
        P0->>Sub: Delegierung mit Ticket-Kontext
        Sub->>Git: Codeänderungen umsetzen & lokale Tests ausführen
        Sub-->>P0: Ergebnisvorschlag und Testbelege
        P0->>G4: Ergebnis gegen Ticketanforderungen prüfen
        alt Verifikation erfolgreich
            G4-->>P0: Erfolg nach Prüfung der Belege bestätigt
            P0->>FS: Ticket nach tickets/SOLVED/ verschieben
            P0->>Dev: Erfolgsmeldung mit Commit-Hash ausgeben
        else Verifikation fehlgeschlagen oder Timeout
            G4-->>P0: Fehler oder fehlende Belege
            P0->>Sub: Korrektur anfordern oder nur bei Unerreichbarkeit Fallback nutzen
        end
    else Backlog / Geparkt
        P0->>FS: Ticket nach tickets/PARKED/ verschieben (Taskboard)
        P0->>Dev: Geparkt mit Priorität & Begründung
    else Manuelle Übergabe
        P0->>FS: Ticket nach tickets/USER/ verschieben (Wartet auf Nutzerentscheid)
        P0->>Dev: Rückfrage zur Klärung stellen
    end
```

### ASCII-Vier-Sichten-Architekturtopologie

```text
========================================================================================================================
 SICHT 1: AUFRUFER-LAUFZEITEN, CLI-EINTRITTSPUNKTE & INTAKE-ADAPTER
========================================================================================================================
 [ Claude Code ]          [ Codex CLI ]             [ Gemini / agy ]          [ Formlose Notizen / Drop-ins ]
   (CLI-Sitzung)            (CLI-Sitzung)             (CLI-Sitzung)              (tickets/INBOX/raw-note.txt)
         │                        │                         │                                  │
         ▼                        ▼                         ▼                                  ▼
 [ Position 0 Konsole ]   [ Position 0 Konsole ]    [ Position 0 Konsole ]       [ ticket_writer.py --from-file ]
         │                        │                         │                                  │
         └────────────────────────┼─────────────────────────┴──────────────────────────────────┘
                                  │
                                  ▼
   [ lib/unicorn_adapter.py (Web / Tray) ] ───► [ lib/boot_menu.py (--offer / Rollen-Start) ]
                                  │
                                  ▼
========================================================================================================================
 SICHT 2: TICKET-MASTER SOUVERÄNE TRIAGE-ENGINE & ROUTING-ORCHESTRATOR
========================================================================================================================
                                  │
                  ┌───────────────┴───────────────┐
                  ▼                               ▼
       [ GATE 1: Formeller Intake ]     [ GATE 2: Charakterisierung & Bewertung ]
       - Kanonische Ticket-ID Vergabe   - 5-Dimensionale Score-Evaluierung:
         (T-YYYYMMDD-#########)           Score = (10 - Klarheit) + Komplexität +
       - Zeichengetreuer Originaltext             Kreativität + Kontext + Kritikalität
       - Zielprojekt-Zuordnung          - Provider-Fähigkeitsstufen-Matching
                  │                               │
                  └───────────────┬───────────────┘
                                  ▼
       [ GATE 3 & 4: Dispatcher, Fallback-Kette & Delegation ]
       - Direkte Subagenten-Ausführung (Claude Code / Codex / agy)
       - Schwesterbrücke: lib/auditor_bridge.py ─► [ open201miles/system-auditor ]
       - Sparmodus / Token-Budget-Gating (spar_gate: standard / spar / notaus)
       - Optionale Routing v2 Brücke ────────────► [ ellmos-ai/clutch-router ]
                                  │
                                  ▼
========================================================================================================================
 SICHT 3: LAUFZEIT-PERSISTENZ, LEBENSZYKLUS-LEDGER & AUDIT-VERZEICHNISSE
========================================================================================================================
   Lokales Dateisystem Ticket-Lebenszyklus-Ledger (tickets/):
   ┌───────────┐    ┌──────────────┐    ┌───────────┐    ┌───────────┐    ┌───────────┐
   │  INBOX/   ├───►│ ACTIONABLE/  ├───►│  QUEUED/  ├───►│  SOLVED/  │    │  PARKED/  │
   └───────────┘    └──────────────┘    └─────┬─────┘    └───────────┘    └───────────┘
         │                                    │                                 ▲
         ▼                                    ▼                                 │
   ┌───────────┐                        ┌───────────┐                           │
   │  BLOCKED/ │                        │  WAITING/ │                           │
   └───────────┘                        └─────┬─────┘                           │
                                              ▼                                 │
                                        ┌───────────┐                           │
                                        │   USER/   │───────────────────────────┘
                                        └───────────┘ (Manuelle Übergabe / Backlog)
   Multi-Host Koordination:
   - Atomare Dateisystem-Leases: *.claim-<host>-<ts> (0 zentrale Datenbanken / 0 Lock-Dateien)
   - Trithon Shadow-Ledger: lib/trithon_shadow.py ──► [ SQLite-Zeiger-Projektion ]
   - Schemas & Vertrags-Fixtures: contracts/trithon/v1/*.schema.json
========================================================================================================================
 SICHT 4: AIR-GAP SICHERHEITSPERIMETER, RUNASINVOKER & ZERO-EGRESS GRENZE
========================================================================================================================
   [ Sicherheitsperimeter & Governance ]
   - 100% Offline Local-First Speicherung (Kein Netzwerkabfluss / Keine Remote-Telemetrie)
   - Unprivilegierte Ausführung (RunAsInvoker Modus: 0 UAC, 0 Root, normale Benutzerrechte)
   - Zero-Copyleft Garantie (100% permissiver Open-Source Stack: MIT, PSF-2.0)
   - 0 Pflichtabhängigkeiten (Python-Standardbibliothek Kernlaufzeit: dependencies = [])
   - Gesetzlicher Haftungsausschluss (§ 521 BGB Gefälligkeitsrecht)
   - Verbindliche 48-Stunden-Sicherheits-Reaktionsgarantie (security@ellmos.ai, security@open-bricks.org)
========================================================================================================================
```

---

<a id="sec-07"></a>
<a id="7-roles--auditor-bridge"></a>
<a id="7-rollen--auditor-bruecke"></a>
<a id="rollen--auditor-bruecke"></a>
## 7. Rollen & Auditor-Brücke

<p align="center">
  <img src="assets/comics/ticket-master.svg" alt="TICKET-MASTER" width="45%"/>
  &nbsp;&nbsp;
  <img src="assets/comics/ticket-writer.svg" alt="TICKET-WRITER (SIG-TU)" width="45%"/>
</p>

- **TICKET-MASTER**: Schlanker Verkehrsrouter & Dispatcher. Verteilt eingehende Tickets ruhig an Worker-Subagenten oder das projektbezogene Task-Management.
- **TICKET-WRITER („SIG-TU")**: Wächter über Systemintegrität — **ausgekapselt in ein eigenes Modul.** Siehe unten.

### TICKET-WRITER ist jetzt `system-auditor`

Die hier früher enthaltene Audit-Rolle hat ihr eigenes Zuhause:
**[`open201miles/system-auditor`](https://github.com/open201miles/system-auditor)**.

**Warum die Auskapselung?** Eine Rolle, die über *alle* Richtlinien-, Entscheidungs- und Speicherstände eines Systems liest, ist kein Ticket-Modul — Tickets waren für sie nur der Ausgabekanal. Der Auskapselungs-Hinweis in `prompts/TICKET-WRITER.de.md` hielt dies seit 2026-07-31 fest („womöglich kein Ticket-Modul, sondern eine eigene Domäne").

**Was bringt die Trennung?** Der Auditor hat Fähigkeiten entwickelt, die mit Ticket-Handling nichts zu tun haben: Audits tragen vier Dimensionen (Periode, Domäne, System, Auditor). Werden einige fixiert und andere variiert, entstehen **Meta-Audits** — rechnerübergreifend, modellübergreifend (Interrater) und domänenübergreifend. Zwei Rechner, die dieselbe Domäne prüfen, dürfen berechtigt unterschiedliche Befunde liefern; diese Differenz ist das Erkenntnisprodukt und benötigt einen eigenen Lebenszyklus.

**Was bleibt hier?** Alles rund um Tickets: Format, Kategorien, Lebenszyklus, IDs, Routing. Der Auditor ist heute ein reiner **Konsument** — er kennt eine Schnittstelle („Maßnahme erfassen") und erhält eine Referenz zurück.

**Migration:** `prompts/TICKET-WRITER.*.md` bleiben vorerst als historische Nachweise erhalten, als überholt markiert und mit Verweis auf den neuen Rollen-Prompt. Nichts in diesem Repository hängt mehr von ihnen ab.

### Auditor-Brücke (optional, wenn `system-auditor` installiert ist)

`lib/auditor_bridge.py` ist eine schlanke, opt-in Brücke zum Schwestermodul [`system-auditor`](https://github.com/open201miles/system-auditor). Sind beide auf einem Host installiert, kann Schritt **(c6)** des TICKET-MASTER-Prompts beim Start der Sitzung einen System-Auditor-Lauf anstoßen und *überwachen* (zeitgesteuert, standardmäßig aus), ihn überspringen, solange eine Claude-Code-Sparmodus-/Notaus-Stufe aktiv ist, und seine `findings/*.md` in Entwurfstickets in `INBOX/` überführen (`--findings-to-tickets`). Ein Codewort (standardmäßig `audit!`, konfigurierbar über `auditor_bridge.codeword`) löst den Lauf jederzeit manuell aus.

Die Brücke berechnet system-auditor's eigene Intervall- und Rotationslogik nicht nach und führt keinen zweiten Zeitstempel-Speicher — `decide()` befragt lediglich die installierte CLI sowie den Sparmodus-Hook und verknüpft deren Antworten. Alle vier Bausteine (`detect_auditor()`/`due_check()`/`spar_gate()`/`findings_to_tickets()`) sind unabhängige, testbare Funktionen.

```bash
python lib/auditor_bridge.py --check                       # decide()-Ergebnis als JSON
python lib/auditor_bridge.py --check --manual               # Codewort-Pfad (ignoriert due/enabled)
python lib/auditor_bridge.py --findings-to-tickets          # Dry-Run: was WÜRDE angelegt werden
python lib/auditor_bridge.py --findings-to-tickets --apply  # Entwurfstickets tatsächlich anlegen
```

### Kommentierung, Nachträge und aktueller Readback

Jede neue Zeile in `VERLAUF / LOG` folgt dem Format
`YYYY-MM-DD | akteur@host | Aussage — Beleg`. Zustandsaussagen wie **Status**,
**Sperre**, **Hold** oder **abgeschlossen** brauchen einen konkreten Mess- oder
Readback-Beleg. `lib/ticket_audit.py --lint` meldet fehlendes Datum, fehlenden
Akteur und unbelegte Zustandswörter; historische Zeilen werden dabei nicht
überschrieben.

Wenn ein älterer Eintrag nicht mehr gilt, bleibt er am Fundort erhalten und
wird durch einen datierten `NACHTRAG`- oder `SUPERSEDED`-Block mit Ticket,
Akteur und Beleg fortgeschrieben. Ein aktuelles STATUS-Feld allein ersetzt
keinen Readback des zugrunde liegenden Zustands.

---

<a id="sec-08"></a>
<a id="8-informal-intake--boot-menu"></a>
<a id="8-formlose-einreichung--boot-menue"></a>
<a id="formlose-einreichung--boot-menue"></a>
## 8. Formlose Einreichung & Boot-Menü

### Formlose Einreichung (Entscheid 3A)

Eine Datei, die ohne das `T-`-Präfix direkt in `INBOX/` abgelegt wird, ist ein **formloser Eintrag**, kein Müll — `ticket_audit.audit()` führt sie unter `informal_entries`, getrennt von `non_ticket_files`. STARTUP SEQUENCE Schritt **(c7)** formalisiert jede davon über `ticket_writer.py --from-file`: Sie erhält einen Ticket-Header, behält den exakten Wortlaut in einem „ORIGINALTEXT"-Block und wird nach `INBOX/_formalisiert/` verschoben (nie gelöscht). Idempotent — Quellen, die bereits in einem bestehenden Ticket referenziert sind, werden nicht erneut verarbeitet. `--from-file` und `--split-from` können nicht mit Routing-Flags kombiniert werden; ein solcher Aufruf bricht mit einem kontrollierten Fehler ab, da Routing- und Vertragsmetadaten über `--title`/`--body` angelegt werden müssen.

```bash
python lib/ticket_writer.py --from-file tickets/INBOX/eine-notiz.txt --submitter agent-x
python lib/ticket_audit.py tickets --lint   # Pflichtfelder, STATUS-Vokabular, doppelte Blöcke
```

### Unicorn-Web-/Tray-Adapter (Phase 2)

`lib/unicorn_adapter.py` stellt eine kleine, framework-neutrale Grenze für
Web- und Tray-Clients bereit. `GET /unicorn` liefert ein barrierearmes
Formular; `POST /unicorn/preview` liefert ausschließlich die öffentliche
Vorschau; `POST /unicorn/submit` liefert ausschließlich den
`ellmos.unicorn.intake-receipt.v1`-Receipt. Tray-Clients verwenden dieselben
`tray_preview()`- und `tray_submit()`-Funktionen wie der Webpfad.

Der Adapter startet keinen Server und besitzt keine Worker-, Task-, Claim-,
Modell-, Lock-, Transport- oder Runtime-Steuerung. Die Validierung,
ID-Vergabe und Wiederholungs-Idempotenz bleiben im Unicorn-Kern und im
kanonischen Ticket-Writer.

### Boot-Menü Rollen-Angebot (Entscheid 5A)

`lib/boot_menu.py` ist ein reines Datenwerkzeug für das Rollenmenü am Ende der Boot-Sequenz (Schritt (c5)/(c6)) — es startet niemals selbst Prozesse. `--offer` gibt die verfügbaren Rollen, Instanz-Modi (`3:1`/`3:3`/`2:2`/`1:1`, inklusive Aliase `3 in 1`/`only1`/`only2`/`3x3`), die Modellliste (aus `clutch models --json`, sonst Fallback auf die konfigurierten `providers`) und das eigene `self_model()` des Ticket-Masters aus:

```bash
python lib/boot_menu.py --offer
```

---

<a id="sec-09"></a>
<a id="9-quick-start--starters"></a>
<a id="9-schnellstart--starter"></a>
<a id="schnellstart--starter"></a>
<a id="starter-matrix"></a>
## 9. Schnellstart & Starter

```bash
# 1. Repository klonen
git clone https://github.com/open201miles/ticket-master.git
cd ticket-master

# 2. Konfiguration anpassen
cp config/ticket-master.config.example.json config/ticket-master.config.json
# -> Bearbeite config/ticket-master.config.json:
#    - Füge deine Projektverzeichnisse zu project_roots[] hinzu
#    - Stelle sicher, dass die Provider-Befehle mit deinen installierten CLIs übereinstimmen

# 3. Starten (Standard: Claude)
./bin/ticket-master.sh               # Unix/macOS
.\bin\ticket-master.bat              # Windows CMD
.\bin\ticket-master.ps1              # Windows PowerShell
```

Dies startet deinen gewählten CLI-Provider mit dem TICKET-MASTER-Prompt für die ausgewählte Sprache (Standard: Englisch). Der Agent liest den Prompt, orientiert sich auf deinen Projekten und begibt sich in **Position 0** — wartend auf dein erstes Ticket.

### Prompt-Sprache

Der Prompt liegt in zwei gleichwertigen Fassungen vor:
- `prompts/TICKET-MASTER.en.md` (Englisch, Standard)
- `prompts/TICKET-MASTER.de.md` (Deutsch)

Wähle die Sprache über die Umgebungsvariable `TM_LANG`:

```bash
TM_LANG=de ./bin/ticket-master.sh        # Deutscher Prompt
TM_LANG=en ./bin/ticket-master.sh        # Englischer Prompt (Standard)
```

```powershell
$env:TM_LANG = "de"; .\bin\ticket-master.ps1
```

### Starter-Matrix

Die providerneutralen Starter `START.bat` und `start.sh` im Root werden aus `roles[]` von COMA generiert. Die folgende Tabelle führt die direkten, manuell gepflegten Einstiegspunkte auf:

| Starter | Plattform | Standard-Provider | Alternative Provider |
|---------|-----------|-------------------|----------------------|
| `bin/ticket-master.sh` | Unix / macOS / Git Bash | Claude Code | `./bin/ticket-master.sh codex`<br>`./bin/ticket-master.sh agy` |
| `bin/ticket-master.bat` | Windows CMD | Claude Code | `bin\ticket-master.bat codex`<br>`bin\ticket-master.bat agy` |
| `bin/ticket-master.ps1` | Windows PowerShell | Claude Code | `.\bin\ticket-master.ps1 -Provider codex`<br>`.\bin\ticket-master.ps1 -Provider agy` |

### Umgebungsvariablen

| Variable | Werte | Zweck |
|----------|-------|-------|
| `TM_PROVIDER` | `claude`, `codex`, `agy` | Provider-Wahl ohne CLI-Parameter |
| `TM_CONFIG` | `/pfad/zur/config.json` | Pfad zur Konfigurationsdatei |
| `TM_LANG` | `en`, `de` | Prompt-Sprache |
| `TM_DRY_RUN` | `1`, `true` | Vorschau von Befehl und Pfad ohne Ausführung |

---

<a id="sec-10"></a>
<a id="10-configuration--multi-host"></a>
<a id="10-konfiguration--multi-host"></a>
<a id="konfiguration--multi-host"></a>
## 10. Konfiguration & Multi-Host

Die Konfiguration liegt in `config/ticket-master.config.json` (Vorlage: `config/ticket-master.config.example.json`).

### Wichtige Felder

| Feld | Beschreibung | Beispiel |
|---|---|---|
| `project_roots` | Verzeichnisse der vom Agenten betreuten Projekte | `["/home/user/projects", "/home/user/work"]` |
| `tickets_dir` | Pflicht: Wurzel der Live-Ticket-Queue (Argument `--tickets-dir`, dann Umgebungsvariable `TICKET_MASTER_TICKETS_DIR`, dann dieses Feld) | `"<HOME>/ticket-master-data/tickets"` |
| `default_language` | Standardsprache des Prompts | `"de"` |
| `providers` | Befehle zum Aufruf der CLI-Agenten | `{"claude": "claude", "codex": "codex", "agy": "agy"}` |
| `router_command` | Optionaler externer Router-Befehl | `["clutch", "route"]` |
| `task_db_command` | Optionales Task-Management-Ziel für Später/Backlog | `["todo-cli", "add"]` |

### Queue-Root-Identität (Fail Closed)

Eine Queue-Wurzel entsteht einmalig mit `python bin/ticket_master.py --init-queue <pfad>`. Der Befehl schreibt die Marke `.ticket-master-queue` (Format `ticket-master-queue-v2`, mit `queue_id`, Erstellzeit, Host und Wurzel); nur so entsteht die Marke, sie wird also nie von Hand geschrieben. Jeder Schreibvorgang (anlegen, verschieben, Vermerk, Claim und Freigabe des Claims, Delegation, Freigabe) verweigert eine Wurzel ohne gültige Marke. Ausnahme: Eine Queue, die älter ist als die Marke, gilt weiter, wenn ihre Wurzel-`README.md` und `_templates/TICKET.txt` den Ticket-/INBOX-Vertrag nennen; ebenso eine `ticket-master-queue-v1`-Marke. Ein Ordner im Modul- oder Spiegelbaum wird auch mit Marke abgelehnt (neben `ellmos-module.v2.json` oder `REPO.pointer.json`, direkt unterhalb der `tickets/`-Fixture einer solchen Wurzel oder unter `.MODULES`).

### Beispiel `project_roots` mit Platzhaltern

```json
{
  "project_roots": [
    "<HOME>/_Local_DEV/repos",
    "<HOME>/Projekte"
  ],
  "tickets_dir": "<HOME>/ticket-master-data/tickets",
  "default_language": "de"
}
```

`bin/ticket_master.py` ersetzt `<HOME>` durch das Benutzerverzeichnis und `<USER>` durch den Systembenutzernamen.

### Auditierbare CLI (`--list` / `--intake`)

```bash
python bin/ticket_master.py --list                 # Übersicht aller offenen Tickets nach Lebenszyklus
python bin/ticket_master.py --list --json          # Maschinenlesbare JSON-Übersicht
python bin/ticket_master.py --intake "Login-Fix"   # Strukturiertes Ticket via CLI anlegen
python bin/ticket_master.py --init-queue <pfad>    # Geprüfte Ticket-Queue-Wurzel anlegen (einziger Weg, die Queue-Marke zu erzeugen)
```

Das Ticket-Verzeichnis ist Pflicht: `--tickets-dir` übergeben, die Umgebungsvariable `TICKET_MASTER_TICKETS_DIR` setzen oder `"tickets_dir"` in der Konfiguration setzen (in dieser Rangfolge; `bin/ticket_master.py` und die `lib/`-Schreiber lösen es gleich auf). Die Konfiguration ist vorzuziehen: Ein Prozess, der beim Setzen der Variablen schon lief, erbt sie nie. Einen Fallback auf `<repo>/tickets` gibt es nicht; das ist die Test-Fixture, keine Queue. Ein Ordner im Modul- oder Spiegelbaum (neben `ellmos-module.v2.json` oder `REPO.pointer.json` oder unter `.MODULES`) wird nie als Queue akzeptiert, auch nicht mit Marke.

#### Öffentlicher Producer-Vertrag (`--title` / `--body`)

```bash
python lib/ticket_writer.py --title "Speicherleck im Parser" --body "200MB Anstieg bei großen Dateien." --project mein-projekt --urgency sofort
```

### Lokaler Trithon-Shadow-Modus (Phase 1)

`lib/trithon_shadow.py` stellt für die Vorbereitung von Trithon/Muschelgrund
eine host-lokale, pointer-only Projektion bereit. Sie verarbeitet
`ellmos.ticket.route-intent.v1` sowie die geschlossenen Phase-0-Umschläge
`ellmos.trithon.task-projection.v1` und
`ellmos.trithon.outcome-receipt.v1`. In einer ausdrücklich gewählten
SQLite-Datei werden nur Routing-Metadaten, Checkpoints, Aufgabenhistorie und
Transport-Receipts gespeichert. Tickettexte, Prompts, Credentials, rohe
Transkripte, lokale Pfade und ungültige Vertragsfelder werden vor jedem
Schreiben abgewiesen. Imports und vollständige Rebuilds sind transaktional und
idempotent; reine Delivery-Retries werden über ihren stabilen
Idempotenzschlüssel erkannt. Der Mock-Executor protokolliert ausschließlich
ein synthetisches No-op-Ereignis und startet weder Prozesse noch Dateien,
Ollama oder Netzwerkzugriffe. Einen Ticketstatus verändert er nicht.

```bash
python lib/trithon_shadow.py --db /absoluter/pfad/trithon-shadow.sqlite3 \
  --trusted-publisher ticket-master@LOKALER-HOST \
  import --source /absoluter/pfad/route-intent.json
python lib/trithon_shadow.py --db /absoluter/pfad/trithon-shadow.sqlite3 verify
python lib/trithon_shadow.py --db /absoluter/pfad/trithon-shadow.sqlite3 \
  rebuild --source /absoluter/pfad/route-intent.json
python lib/trithon_shadow.py --db /absoluter/pfad/trithon-shadow.sqlite3 \
  reset-checkpoints
```

Die Phase-1-Grenze bleibt bewusst lokal und synthetisch: Kein BACH-Hostdienst,
keine Salt-Aktion, keine Live-Datenbank, kein produktiver Modellaufruf und
keine Transportzustellung werden durch diese Projektion behauptet.
Vertragsumschläge werden nur für ausdrücklich konfigurierte Publisher-IDs
angenommen. Der Reset löscht Quell- und Delivery-Checkpoints, behält aber
Projektion und Historie; eine geänderte stabile Projektion erfordert weiterhin
den ausdrücklich aufgerufenen `rebuild`.

---

<a id="sec-11"></a>
<a id="11-routing-contract-v2--score-formula"></a>
<a id="11-routingvertrag-v2--score-formel"></a>
<a id="routingvertrag-v2--score-formel"></a>
## 11. Routingvertrag v2 & Score-Formel

### Score-Formel

```
SCORE = (10 - CLARITY) + COMPLEXITY + CREATIVITY + CONTEXT + CRITICALITY
```

Jede Dimension wird von 0 bis 10 bewertet. Gesamtbereich: 0–50.

| Score | Tier | Typischer Einsatz |
|-------|------|-------------------|
| 0–8 | Tier 1 | Schnell/günstig — Boilerplate, Formatierung, triviale Korrekturen |
| 9–12 | Tier 2 | Standardfähig — Bugs, Dokumentation |
| 13–28 | Tier 3 | Fähiger Coder/Researcher — komplexe Bugs, Code-Review |
| 29–50 | Tier 4 | Architekt/Reviewer — Design, Beweise, kritische Architekturänderungen |

Ab einem Score von 35 wird ein Advisor-Modell empfohlen.

### Routingvertrag v2: Ziel, Ausführung und Claim sind getrennt

Mehrsystemarbeit verwendet eine umlaufende Vertragsakte und keine kopierten Kindtickets pro Host. Nur Dateien mit `ROUTING_SCHEMA: 2` dürfen die reservierten v2-Segmente verwenden (`T-ID[.to-<ziel>][.via-<Clutch-Selektor>][.claim-<HOST>].txt`):

- `.to-…` ist der unveränderliche Ziel-Snapshot (`any`, `all`, `grouped` oder ein Host-System).
- `.via-…` ist eine Ausführungsbindung über Clutch's öffentlichen Resolver.
- `.claim-…` ist die temporäre Schreiblease.

Jedes Ziel besitzt genau eine `SYSTEM_LEDGER`-Zeile (`pending`, `claimed`, `done` oder `blocked`). Receipts erfassen den tatsächlichen Runner, Provider, Modell, Zeitstempel und Nachweis und werden unter der Lease idempotent abgeglichen. Die Lease wird erzwungen, nicht bloß notiert: `record_receipt` und `complete_contract` verweigern jeden Schreibzugriff, sobald `CLAIM_LEASE_UNTIL` abgelaufen ist. Nur der Inhaber des letzten Claims darf den Kontrakt nach `SOLVED` überführen, wenn jede erforderliche Zeile empirisch `done` ist. `ticket_audit.py` meldet Dateinamen/Metadaten, Ziel-Claim, Ledger, Receipt-Signatur und vorzeitige SOLVED-Verletzungen.

Verantwortungsgrenze: ticket-master besitzt diesen Kontrakt und seinen Lebenszyklus; Clutch verantwortet die Ausführungsauflösung; `.SYNC` transportiert Anfragen und Receipts; system-gap-master übernimmt die systemübergreifende Erkennung und den Abgleich. ticket-master liefert ausschließlich ein idempotentes `route_intent` mit Ticket-ID, fixiertem Ziel-Snapshot und Quittungsziel. Integrationen rufen `ticket_writer.create_routed_ticket(..., idempotency_key=...)` auf; Wiederholungen mit derselben normalisierten Anfrage liefern den bestehenden Kontrakt zurück.

Die Phase-0-Verträge für eine abgeleitete Trithon-Taskprojektion, den
agents-heart-Dispatch, den Outcome-Vorschlag und die kuratierte
Muschelgrund-Projektion liegen unter `contracts/trithon/v1/`. Sie definieren
noch keine Laufzeit. Feldabbildung, Autoritätsgrenzen, Datenschutz-Allowlist und
Gefahrenmodell stehen in
[`docs/TRITHON_PHASE0_CONTRACTS.de.md`](docs/TRITHON_PHASE0_CONTRACTS.de.md).

Der lokale Messages-Line-Kern speichert abrufbare Text-Message-Tickets,
Threads und ein persistentes Quittungs-Ledger je Nachricht. Die
Routing-Konfiguration ist standardmäßig deaktiviert; das
Protokollquellenregister enthält nur Provenienzreferenzen. Nachrichtentexte
werden nicht protokolliert, Audio nicht gespeichert und Transportzustellung
nicht implementiert. Vertrag und offene GUI-/Server-Integrationen stehen in
[`docs/MESSAGES_LINE.de.md`](docs/MESSAGES_LINE.de.md). Der vorhandene
`ticket-master`-CLI-Dispatcher bietet lokale Aktionen für `create`, `list`,
`read`, manuelles `ack`, `config` und `registry` über `--messages-line`.
Er versendet nichts und quittiert nicht automatisch.


### Companion-Muster

Für eine Reihe zusammengehöriger Tickets startet der Master genau einen **Companion-Subagenten** und verwendet ihn wieder. Der Companion orientiert sich einmalig und verarbeitet danach Folgetickets ohne wiederholte Orientierungskosten.

### Fallback-Kette

```
Kandidat 1
    | fail
    v
Kandidat 2
    | fail
    v
Kandidat 3
    | fail
    v
CHECKPOINT ALPHA:
    1. Asynchrone Delegation (Sync-Ordner / Cron)
    2. Projekt-Task-Management (-> BLOCKED/quota oder PARKED/backlog)
    3. Nutzer-Übergabe (-> USER/session)
```

---

<a id="sec-12"></a>
<a id="12-cloud-ready-multi-system-claim-convention"></a>
<a id="12-cloud-ready-multi-system-claim-konvention"></a>
<a id="cloud-ready-multi-system-claim-konvention"></a>
## 12. Cloud-Ready Multi-System Claim-Konvention

### Verzeichnisstruktur

```
tickets/
├── _logs/                      <- DEPRECATED shared intake log (pre-1.5.0)
│   └── INTAKE-TRIAGE-LOG.txt
├── _templates/TICKET.txt       <- Ticket-Vorlage
├── *.txt                       <- Offene Tickets
├── INBOX/                      <- Frisch eingetroffen, noch nicht triagiert
├── ACTIONABLE/                 <- Sofort umsetzbar: kein Blocker, keine Nutzerabhängigkeit
├── QUEUED/                     <- An Provider übergeben, wartet auf Ergebnis
├── BLOCKED/                    <- Extern blockiert (Host-Receipt, Lock, Quota, Abhängigkeit)
├── WAITING/                    <- Zeit- oder markergebunden (Scheduled, Review fällig)
├── USER/                       <- Nutzerabhängig (Entscheidung, Daten, Freigabe, Hardware)
├── PARKED/                     <- Zurückgestellt (Backlog, Aufschub)
├── SOLVED/                     <- Gelöst und empirisch bestätigt
├── PENDING/                    <- LEGACY-Alias (vor v1) — nur lesbar
└── .USER/                      <- LEGACY-Alias (vor v1) — durch USER/ abgelöst
```

Das vollständige Kategorien-Modell (Ein-/Ausgangsregeln, Autonomie-Loop, STATUS-Spiegelung) steht in [docs/CATEGORIES.de.md](docs/CATEGORIES.de.md) ([English](docs/CATEGORIES.en.md)). `WAITING/marker` gilt für einen autonom prüfbaren Marker, `USER/marker` wenn der User diesen Marker liefern oder bestätigen muss.

### Claim-Konvention per Dateiname

| Zustand | Dateiname-Muster | Beispiel |
|---|---|---|
| Unclaimed | `T-YYYYMMDD-#########.txt` | `T-20260619-483920174.txt` |
| Claimed | `T-YYYYMMDD-#########.<HOST>.txt` | `T-20260619-483920174.WORKSTATION.txt` |
| Gelöst | nach `SOLVED/` verschieben | wie bisher |

Neue IDs enthalten neunstellige Zufallszahlen, die ausschließlich über `lib/ticket_writer.py` erzeugt werden.

### Servermodus (Leases zuerst)

Mit `bach_lease.enabled = true` ist die Lease-Instanz (`lib/bach_lease.py`) der kanonische Claim und der Dateisuffix `T-….<HOST>.txt` dient nur der Anzeige:
- **Vor jeder Arbeit mit Lease claimen** — auch bei gerade selbst angelegten Tickets und Fast-Lane-Einzeilern (`ticket_writer.py` → `ACTIONABLE` → `--claim-current-host` → `SOLVED`, holt einen Lease und gibt ihn mit Outcome `done` frei, damit der Lead die Arbeit sieht).
- **Reiner Dateibetrieb nur als Fallback (`fail_open = true`)**, wenn der Lead nicht erreichbar ist oder das Token fehlt: `ticket_mover.py` ergänzt automatisch `YYYY-MM-DD | <worker> | Claim ohne Lease (Fallback Dateibetrieb): <Grund>` in `VERLAUF` und markiert `pending_lease` im Cache. `409` (fremder Holder) ist **nie** ein Fallback und lehnt den Claim immer ab.
- **Beim Boot Backfill ausführen** (holt fehlende/`pending_lease`-Leases in `ACTIONABLE` und `QUEUED` nach; `--renew-leases` räumt zudem inaktive Cache-Einträge auf und führt am Ende den Backfill aus):
  `python lib/ticket_mover.py --backfill-leases --host <HOST> --tickets-dir <tickets_dir>`
  Ohne `--host` prüfen `--renew-leases` und `--backfill-leases` den Live-Host vor jeder Lease-Aktion über eine auffindbare `.SYNC`-Wurzel (`--sync-root` oder `TICKET_MASTER_SYNC_ROOT`) und brechen mit Exitcode `1` ohne Änderungen ab, falls er nicht aufgelöst werden kann. Ebenso bricht `--renew-leases` mit Exitcode `1` ab und verlängert nichts, wenn keine Queue-Wurzel auffindbar ist (`--tickets-dir` oder Konfiguration), weil sich INBOX-/UNKNOWN-Leases dann nicht unterscheiden lassen.

---

<a id="sec-13"></a>
<a id="13-personal-assistant-expansion--delegation"></a>
<a id="13-personal-assistant-ausbau--delegation"></a>
<a id="personal-assistant-ausbau--delegation"></a>
## 13. Personal-Assistant-Ausbau & Delegation

Vier optionale Ebenen erweitern den reinen Ticket-Router zu einer persönlichen Triage-Konsole:

- **Domänen-Map (1.6.0, erweitert 1.8.0):** `lib/domains_generator.py` erzeugt `config/domains.json` als Domänen-Experten-Zuordnung.
- **Dringlichkeitsachse (1.7.0):** `config/urgency.json` bildet Standardfristen ab (`sofort`, `heute`, `woche`, `backlog`). Diese Achse ist von der 5D-Komplexitätsbewertung entkoppelt.
- **Delegations-Verdrahtung (1.7.0, 1.8.0):** Auflösung des passenden Endpunkts, Schutz durch Permission-Prüfung gegen `LOCK*.txt` und Weiterleitung an `task_db_command`.
- **Systemwissen-Ebene (1.9.0):** `config/knowledge.json` strukturiert Wissensquellen in `maps`, `state`, `capabilities` und `user_model`.

Der optionale, an einen Claim gebundene SDK-Start einer einzigen rotierenden
TASKPLAN-Begleitrolle ist im [Bedienvertrag](docs/COMPANION_DISPATCH.de.md)
beschrieben. Er verlangt einen frischen Steueragentenbeleg mit nativen
Management- und Quotenreadbacks, ein konfiguriertes Rollenmodell und ein
aktives privates Sitzungsprofil. Weder ein Launcher-Exitcode noch ein nativer
Chat-Spawn gilt als bestätigte Annahme. TASKPLAN und AgentLauncher bleiben
optionale Integrationen.

---

<a id="sec-14"></a>
<a id="14-test-suite--verification-gates"></a>
<a id="14-test-suite--verifikations-gates"></a>
<a id="test-suite--verifikations-gates"></a>
## 14. Test-Suite & Verifikations-Gates

### Voraussetzungen

- Mindestens ein CLI-basierter LLM-Provider (`claude`, `codex`, `agy`)
- Python 3.10+
- 0 externe Python-Laufzeitabhängigkeiten

### Tests und Qualitätsprüfungen ausführen

```bash
# Vollständige Test-Suite ausführen (529 Tests, 100% grün)
pytest

# Leichtgewichtigen Smoke-Test ausführen
python tests/test_smoke.py

# Linting und Codeformatierung prüfen
ruff check .
```

---

<a id="sec-15"></a>
<a id="15-ecosystem--sibling-tools"></a>
<a id="15-oekosystem--geschwisterwerkzeuge"></a>
<a id="oekosystem--geschwisterwerkzeuge"></a>
## 15. Ökosystem & Geschwisterwerkzeuge

Bestandteil der [ellmos-ai](https://github.com/ellmos-ai) Multi-Agenten-Infrastruktur und des übergeordneten [open-bricks](https://github.com/open-bricks) Open-Source-Ökosystems:

| Werkzeug | Organisation | Beschreibung |
|------|--------------|-------------|
| [clutch](https://github.com/open201miles/clutch) | ellmos-ai | Adaptiver Multi-Modell LLM-Router & Execution Gear |
| [coma](https://github.com/open201miles/coma) | ellmos-ai | Lokale Agenten-Jobdateien und Prozessstart/-status |
| [agent-ops-stack](https://github.com/open201miles/agent-ops-stack) | ellmos-ai | Lädt dieses Repository anhand seines Manifests und meldet die deklarierte Rolle `ticket-routing`; für die Einrichtung gelten die Anweisungen dieses Projekts. |
| [swarm-ai](https://github.com/ellmos-ai/swarm-ai) | ellmos-ai | Schwarmintelligenz und autonomer Konsens-Mechanismus |
| [system-explorer](https://github.com/open201miles/system-explorer) | ellmos-ai | Lokale System- und Hardware-Ressourcenerkennung |
| [policy-registry](https://github.com/open201miles/policy-registry) | ellmos-ai | Einheitliche Agenten-Berechtigungs- und Richtlinien-Engine |
| [sqlite-transit-sync](https://github.com/open201miles/sqlite-transit-sync) | ellmos-ai | Multi-Agenten-Statussynchronisation via SQLite-WAL |
| [workflowhooker](https://github.com/open201miles/workflowhooker) | ellmos-ai | Event-Hooks und Auslöser für Agenten-Workflows |
| [memoryhooker](https://github.com/open201miles/memoryhooker) | ellmos-ai | Transparente Arbeitsgedächtnis-Erfassung via FTS5 |
| [DevCenter](https://github.com/dev-bricks/DevCenter) | dev-bricks | Entwickler-Kontrollzentrum & Repository-Dashboard |
| [CodeBox](https://github.com/dev-bricks/CodeBox) | dev-bricks | Polyglotte Code-Snippet-Verwaltung & Werkbank |
| [safe-start-for-codex](https://github.com/dev-bricks/safe-start-for-codex) | dev-bricks | Sicherer Starter und Berechtigungsisolator für Codex |
| [automation-master](https://github.com/dev-bricks/automation-master) | dev-bricks | Automatisierungs-Orchestrierung und Task-Scheduler |

---

<a id="sec-16"></a>
<a id="16-third-party-licenses--transparency"></a>
<a id="16-drittanbieter-lizenzen--transparenz"></a>
<a id="drittanbieter-lizenzen--transparenz"></a>
## 16. Drittanbieter-Lizenzen & Transparenz

`ticket-master` garantiert vollständige Transparenz in der Software-Lieferkette:

- **0 externe Laufzeitabhängigkeiten:** Der Kern benötigt keine Drittanbieter-Pakete (`dependencies = []` in `pyproject.toml`).
- **Zero-Copyleft-Garantie:** Alle Laufzeit- und Entwicklungskomponenten unterliegen permissiven Lizenzen (MIT, Apache-2.0, PSF); frei von GPL/AGPL.
- **Unprivilegierte Ausführung:** Läuft strikt im Benutzermodus (`RunAsInvoker`).
- Detaillierte Software-Inventare und Lizenztexte sind in [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) und im Nur-Text-Inventar [`THIRD_PARTY_LICENSES.txt`](THIRD_PARTY_LICENSES.txt) einsehbar.

---

<a id="sec-17"></a>
<a id="17-security-policy--sla"></a>
<a id="17-sicherheitsrichtlinie--sla"></a>
<a id="sicherheitsrichtlinie--sla"></a>
## 17. Sicherheitsrichtlinie & SLA

### Haftung / Liability

Dieses Projekt ist eine **unentgeltliche Open-Source-Schenkung** im Sinne der §§ 516 ff. BGB. Die Haftung des Urhebers ist gemäß **§ 521 BGB** auf **Vorsatz und grobe Fahrlässigkeit** beschränkt. Ergänzend gelten die Haftungsausschlüsse der MIT-Lizenz.

Nutzung auf eigenes Risiko. Keine Wartungszusage, keine Verfügbarkeitsgarantie, keine Gewähr für Fehlerfreiheit oder Eignung für einen bestimmten Zweck.

This project is an unpaid open-source donation. Liability is limited to intent and gross negligence (§ 521 German Civil Code). Use at your own risk. No warranty, no maintenance guarantee, no fitness-for-purpose assumed.

### Sicherheitsmeldungen & SLA

- Sicherheitsrelevante Schwachstellen können vertraulich über [GitHub Security Advisories](https://github.com/open201miles/ticket-master/security/advisories/new) oder direkt an den Maintainer gemeldet werden.
- **48 Stunden:** Erste Bestätigung eingegangener Sicherheitsmeldungen.
- **5 Werktage:** Erste Risikobewertung, Schweregrad-Einstufung und Triage.
- Details: [`SECURITY.md`](SECURITY.md).

---

<a id="sec-18"></a>
<a id="18-license--maintainers"></a>
<a id="18-lizenz--maintainer"></a>
<a id="lizenz--maintainer"></a>
## 18. Lizenz & Maintainer

MIT-Lizenz — Copyright (c) 2026 Lukas Geiger. Siehe [LICENSE](LICENSE) und [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

Autor & Maintainer: Lukas Geiger ([github.com/lukisch](https://github.com/lukisch)). Entwicklungs-Setup, Coding-Standards und Beitragsrichtlinien siehe [CONTRIBUTING.md](CONTRIBUTING.md).

## TICKET-MASTER-Agentenstarter

`TICKET-MASTER.bat` startet die Triage-Rolle über TASKPLAN. Windows- und POSIX-Starter sowie die deutschen und englischen TICKET-MASTER-Prompts werden in Wheel und Quellarchiv mitgeliefert. Ein Wheel installiert sie unter `share/ticket-master/` in der aktiven Python-Umgebung. Die bisherige Ticket-CLI bleibt verfügbar. Auf macOS/Linux `bash starters/posix/ticket-master.sh` verwenden.

Aktuellen Quellstand mit `python -m pip install .` und TASKPLAN mit Launcher-Unterstützung installieren. `TM_LANG=de|en` wählt die Sprache. Anbieter, Modell, Arbeitsverzeichnis und erweiterte Berechtigungen kommen aus ausdrücklicher Nutzerkonfiguration. Der Starter verändert keine Berechtigungen und wählt kein persönliches Konto. Er fordert die Boot-Schritte (a) bis (d) und POSITION 0 an; danach wartet die Rolle auf das Ticket des Nutzers. Für eine Vorschau `TASKPLAN_STARTER_DRY_RUN=1` setzen und `--provider codex --model konfiguriertes-modell --effort high --no-probe` übergeben.

## Ticketinventur

`python bin/ticket_master.py --ticketinventur --tickets-dir /pfad/zur/queue` erstellt eine lesende JSON-Quellenmatrix, ohne einen Agenten zu starten. Das Wheel installiert zusätzlich den Befehl `ticket-master`, der auch außerhalb eines Quell-Checkouts funktioniert: `ticket-master --ticketinventur --tickets-dir /pfad/zur/queue`. `ticket-master --help` und `ticket-master --print-prompt` verwenden dieselbe paketierte CLI und die installierten Promptdaten. `--inventory-content` ergänzt private Quelltexte; Berichte gehören außerhalb der beobachteten Queue. Der [lokale Workflow-Adapter](skills/ticket-inventory/SKILL.md) beschreibt vollständige inhaltliche Abdeckung, aktive Rest-Sammeltickets, byteerhaltende reversible Archive und unabhängige Abnahme. Eine erfolgreiche Aufnahme ist weder Archivfreigabe noch Erledigungsnachweis.

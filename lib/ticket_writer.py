r"""
ticket_writer.py — Asynchronous ticket creation for the ticket-master queue.

Lets any tool (e.g. a lock watcher GUI) drop a ticket into the queue even when
no TICKET-MASTER session is running. Draws the 9-digit random component and
writes an unclaimed ticket file T-YYYYMMDD-#########.txt (no <HOST> suffix)
into <tickets_dir>/INBOX/ using the canonical TICKET format
(fields ID/TITLE/STATUS/.../LOG/SOLUTION). New IDs must only be minted through
this helper; callers must never count or choose the numeric component manually.

User-neutral module: the queue root is resolved by
`config_paths.require_tickets_dir()` -- caller argument, then the
TICKET_MASTER_TICKETS_DIR environment variable, then "tickets_dir" in
config/ticket-master.config.json. The current date is
injectable (today=) for deterministic tests/automation. This is the canonical
home of the helper; the running instance lives in the user's _scripts/ mirror.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import random
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

try:  # package import (``from lib import ticket_writer``)
    from .routing_contract import (
        canonical_contract_name,
        contract_metadata,
        normalize_alias,
        parse_fields,
        parse_ticket_name,
        resolve_targets,
        update_fields,
    )
    from .session_provenance import resolve_session_provenance
    from .config_paths import (
        require_tickets_dir,
        resolve_config_path,
        resolve_queue_alias,
        resolve_tickets_dir,
        tm_config,
    )
except ImportError:  # direct script/module import from ``lib`` on sys.path
    from config_paths import (
        require_tickets_dir,
        resolve_config_path,
        resolve_queue_alias,
        resolve_tickets_dir,
        tm_config,
    )
    from routing_contract import (
        canonical_contract_name,
        contract_metadata,
        normalize_alias,
        parse_fields,
        parse_ticket_name,
        resolve_targets,
        update_fields,
    )
    from session_provenance import resolve_session_provenance


def _default_tickets_dir() -> Path | None:
    """Queue-Wurzel ohne expliziten Aufrufer: Umgebung, dann Konfiguration.

    Duenner Alias auf `config_paths.resolve_tickets_dir()` -- die Aufloesung
    liegt dort, weil vier Module im Paket dieselbe Frage stellten und sich
    nicht einig waren (T-20260913-156957497).
    """
    return resolve_tickets_dir()


def _tm_config() -> dict:
    """Alias auf `config_paths.tm_config()` -- siehe dort."""
    return tm_config()


def _default_systems_registry() -> Path | None:
    """Routing schema v2 needs a system-registry snapshot.

    Reihenfolge: Umgebungsvariable, dann `systems_registry` aus
    `config/ticket-master.config.json`. Der Aufrufer hat Vorrang vor beidem
    (``--systems-registry``).

    WARUM DIE KONFIGURATION DAZUKAM (T-20260913-734536498): Die Variable allein
    reicht nicht. Am 2026-09-13 brach hier zweimal ein Transfer-Ticket ab,
    obwohl `TICKET_MASTER_SYSTEMS_REGISTRY` auf Benutzerebene gesetzt WAR -- der
    laufende Prozess hatte sie nur nicht geerbt, weil er vor dem Setzen gestartet
    war. Eine Umgebungsvariable ist damit kein verlaesslicher Traeger fuer einen
    Pfad, den jeder Schreibvorgang braucht; eine Datei neben dem Paket schon.

    Die Beispielkonfiguration fuehrte `systems_registry` bereits, aber NIEMAND
    las den Wert -- ihr eigener Kommentar bat den Menschen, Datei und Variable
    von Hand gleichzuhalten. Genau solche Doppelpflege laeuft auseinander.
    """
    env = os.environ.get("TICKET_MASTER_SYSTEMS_REGISTRY")
    if env:
        return Path(env)
    return resolve_config_path(_tm_config().get("systems_registry"))


_QUEUE_MARKER = ".ticket-master-queue"
_QUEUE_MARKER_VALUE = "ticket-master-queue-v1"  # legacy marker of existing queues
_QUEUE_MARKER_V2 = "ticket-master-queue-v2"  # written by init_queue(): carries a queue_id
_QUEUE_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_INIT_QUEUE_SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "ticket_master.py"

# T-20261107-847936256: a folder inside a module/mirror tree is never a live queue, marker or not.
# On 2026-09-09 the fixture `tickets/` of the ticket-master OneDrive mirror got the marker by hand and
# then took 27 real tickets that were missing from the canonical queue.
_MODULE_ROOT_FILES = ("ellmos-module.v2.json", "REPO.pointer.json")


def queue_location_problem(base: Path | str) -> str | None:
    """Why *base* can never be a live ticket queue, or None if its location is fine.

    A queue home is neither a module/mirror root nor inside a module tree: the folder itself or its
    parent carries ``ellmos-module.v2.json`` / ``REPO.pointer.json`` (the repository's own ``tickets/``
    fixture and its mirrors), or a path component is a ``.MODULES`` tree. A folder directly below a
    ``tickets/`` folder counts as well when that ``tickets/``'s parent is such a root
    (``<module root>/tickets/<sub>``, T-20261107-165954775). Checked on the path as given
    and on its resolved target, so a link cannot smuggle a fixture in.

    Deliberately NOT checked: every other ancestor. A queue may legitimately live somewhere below a
    project folder, and the repository's own tests run in ``.pytest_temp`` inside the checkout, i.e.
    below a module root. The guard targets the known failure (the fixture), not module trees in general.
    """
    given = Path(os.path.abspath(base))
    candidates = [given]
    try:
        resolved = given.resolve()
    except OSError:
        resolved = given
    if resolved != given:
        candidates.append(resolved)
    for path in candidates:
        if any(part.casefold() == ".modules" for part in path.parts):
            return f"{path} lies inside a .MODULES tree (module/mirror), not a queue home"
        folders = [path, path.parent]
        if path.parent.name.casefold() == "tickets":
            folders.append(path.parent.parent)  # <module root>/tickets/<sub>: still inside the fixture folder
        for folder in folders:
            for name in _MODULE_ROOT_FILES:
                if (folder / name).is_file():
                    return (f"{folder} carries {name}, so it is a module/mirror root and its tickets/ "
                            "folder is a fixture, not a queue home")
    return None


def _marker_is_valid(marker: Path) -> bool:
    """v1 (exact legacy value, existing queues) or v2 (written by init_queue(), valid queue_id)."""
    try:
        text = marker.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    if text in {_QUEUE_MARKER_VALUE, _QUEUE_MARKER_VALUE + "\n"}:
        return True
    lines = text.splitlines()
    if not lines or lines[0] != _QUEUE_MARKER_V2:
        return False
    fields = {key.strip(): value.strip() for key, sep, value in (line.partition(": ") for line in lines[1:]) if sep}
    return bool(_QUEUE_ID_RE.fullmatch(fields.get("queue_id", "")))


def _has_legacy_contract(base: Path) -> bool:
    """Queues that predate the marker: root README and _templates/TICKET.txt name the ticket/INBOX contract."""
    try:
        readme_text = (base / "README.md").read_text(encoding="utf-8")
        template_text = (base / "_templates" / "TICKET.txt").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    return (
        base.is_dir()
        and "TICKET" in readme_text.upper()
        and "INBOX" in readme_text.upper()
        and "TICKET" in template_text.upper()
        and "STATUS:" in template_text.upper()
    )


def init_queue(tickets_dir: Path | str) -> Path:
    """Create (or confirm) a verified ticket-queue root. The only way the queue marker comes into being.

    Refuses module/mirror locations (see queue_location_problem). An existing valid queue -- v1/v2 marker or
    the legacy README contract -- is left exactly as it is; an existing but invalid marker is an error, not
    something to overwrite silently. The v2 marker records a queue_id plus creation time, host and root.
    """
    base = resolve_queue_alias(Path(os.path.abspath(tickets_dir)))
    problem = queue_location_problem(base)
    if problem:
        raise ValueError(f"cannot initialise a ticket queue here: {problem}.")
    marker = base / _QUEUE_MARKER
    if marker.is_file() and _marker_is_valid(marker):
        return base
    if _has_legacy_contract(base):
        return base
    if marker.exists():
        raise ValueError(f"{marker} exists but is not a valid queue marker; remove it deliberately, then re-run.")
    base.mkdir(parents=True, exist_ok=True)
    content = "\n".join([
        _QUEUE_MARKER_V2,
        f"queue_id: {uuid.uuid4()}",
        f"created: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"host: {platform.node() or 'unknown'}",
        f"root: {base}",
    ]) + "\n"
    try:
        with open(marker, "x", encoding="utf-8") as handle:  # exclusive: never overwrite
            handle.write(content)
    except FileExistsError:
        if not _marker_is_valid(marker):
            raise ValueError(f"{marker} appeared concurrently and is not a valid queue marker.") from None
    return base


class UnverifiedTicketQueueError(ValueError):
    """The requested path could not be verified as a live ticket queue."""


def require_verified_queue_root(tickets_dir: Path) -> Path:
    """Return *tickets_dir* only when it identifies an intentional queue.

    Writers must never invent the queue root: a wrong ``--tickets-dir`` used
    to create a convincing parallel lifecycle tree.  A dedicated marker is
    the compact contract for new queues.  Existing queues remain compatible
    when both their root README and canonical ticket template identify the
    expected ticket/INBOX structure.

    The root is pulled through ``resolve_queue_alias`` first, so a caller
    still naming the pre-rename queue (``_TICKETS`` vs ``TICKETS``) verifies
    against the directory that actually exists instead of inventing a
    parallel tree next to it -- exactly the failure this function guards
    (T-20260906-387521104).
    """
    base = resolve_queue_alias(tickets_dir)
    problem = queue_location_problem(base)
    if problem:
        raise UnverifiedTicketQueueError(
            f"tickets_dir is not a live ticket queue: {problem}. Use the configured live queue "
            "(\"tickets_dir\" in config/ticket-master.config.json) instead."
        )
    marker = base / _QUEUE_MARKER
    if marker.is_file() and _marker_is_valid(marker):
        return base

    if _has_legacy_contract(base):
        return base

    raise UnverifiedTicketQueueError(
        f"tickets_dir is not a verified ticket queue: {base}. "
        "Refusing to create queue directories. A queue root is created only by the command "
        f'python "{_INIT_QUEUE_SCRIPT}" --init-queue "{base}" '
        "-- never by writing the marker file by hand (a hand-made marker once turned a fixture folder "
        "into a second live queue). A queue that predates the marker is recognised by its root README.md "
        "and _templates/TICKET.txt."
    )


def queue_root_of(ticket: Path | str) -> Path:
    """The queue root a ticket path implies: the parent of its lifecycle folder, else its own folder.

    A ticket in a subcategory folder (``USER/decision/<ticket>``) sits two levels below the root. That
    level only counts when the folder name is a known subcategory of exactly the cluster above it, so an
    arbitrary folder never widens the search (T-20261114-606316257).
    """
    parent = Path(os.path.abspath(ticket)).parent
    lifecycle_upper = {sub.upper() for sub in _LIFECYCLE_SUBDIRS if sub}
    if parent.name.upper() in lifecycle_upper:
        return parent.parent
    cluster = parent.parent
    if parent.name.lower() in LIFECYCLE_SUBCATEGORIES.get(cluster.name.upper(), frozenset()):
        return cluster.parent
    return parent


def require_ticket_in_verified_queue(ticket: Path | str) -> Path:
    """Verified queue root of an EXISTING ticket, or ValueError.

    The one check every writer that changes, moves or claims a ticket calls. Without it a shadow queue that
    already exists (a folder that merely looks like INBOX/ACTIONABLE/...) could still be triaged, because
    only the writers that create tickets verified their root (T-20261107-165954775).
    """
    return require_verified_queue_root(queue_root_of(ticket))


_TICKET_TEMPLATE = """\
==============================================================
TICKET
==============================================================
ID:            {ticket_id}
TITEL:         {title}
ERSTELLT:      {date}
STATUS:        INBOX
PRIORITAET:    {priority}
SESSION:       {session_provenance}

--------------------------------------------------------------
PROJEKT-ZUORDNUNG
--------------------------------------------------------------
PIPELINE:      {pipeline}
PROJEKTORDNER: {project}
FUEHRUNGSDATEI:<noch offen — bei der Triage bestätigen>

--------------------------------------------------------------
PROBLEMBESCHREIBUNG
--------------------------------------------------------------
{body}

--------------------------------------------------------------
AUFGABENCHARAKTERISTIK  (Bearbeitungskette Schritt 2-3)
--------------------------------------------------------------
TYP:           <Bug / Feature / Doku / Recherche / Review / Refactor>
ANFORDERUNGEN: <Klarheit, Komplexität, Kreativität, Kontext, Kritikalität>
SCORE:         <0-50>

--------------------------------------------------------------
MODELL-ROUTING  (Bearbeitungskette Schritt 4-5)
--------------------------------------------------------------
KANDIDAT 1:    <Modell + Aufrufweg>     [LLM-startbar: ja/nein]
KANDIDAT 2:    <Modell + Aufrufweg>     [LLM-startbar: ja/nein]
KANDIDAT 3:    <Modell + Aufrufweg>     [LLM-startbar: ja/nein]
GEWAEHLT:      <Kandidat + Begründung>

--------------------------------------------------------------
AUFTRAG / PROMPT
--------------------------------------------------------------
<Konkreter Arbeitsauftrag inkl. Projekt-Routing + zu lesende Root-Doks.>

--------------------------------------------------------------
VERLAUF / LOG
--------------------------------------------------------------
{date}  Aufgenommen (asynchron via Lock-Watcher-GUI / ticket_writer).

--------------------------------------------------------------
LOESUNG / ERGEBNIS
--------------------------------------------------------------
<Vor Verschieben nach SOLVED ausfüllen.>
==============================================================
session: {session_provenance}
"""


# Alle Orte, an denen Tickets desselben Tages liegen koennen (Kategorien v1,
# docs/CATEGORIES.*.md: Intake im Root/INBOX, dann ACTIONABLE/QUEUED/BLOCKED/
# WAITING/USER/PARKED/SOLVED). Fuer die Nummernvergabe zaehlen sie ALLE —
# sonst entstehen doppelte IDs, sobald ein Ticket weiterverschoben wurde.
# Rueckwaertskompatibilitaet: PENDING und .USER bleiben als Legacy-Aliase
# (Flachmodell vor v1) in der Liste, damit Alt-Bestaende weiter mitzaehlen;
# PENDING-Eingaenge werden bei der Instanz-Migration auf ACTIONABLE/USER/
# BLOCKED/WAITING/PARKED verteilt, .USER wird durch USER abgeloest.
#
# PFLICHT (T-20260808-03): jede deployte Kopie dieser Datei (Modul-Spiegel UND
# die _scripts/-Laufinstanz) MUSS dieselbe Liste tragen. Eine veraltete Kopie
# ohne die Kategorien-v1-Ordner sieht Tickets in ACTIONABLE/BLOCKED/WAITING/
# USER/PARKED nicht und kann eine bereits vergebene Nummer erneut ausgeben —
# genau das war am 2026-08-08 ein Mitverursacher der ID-Kollision, die zu
# diesem Ticket fuehrte.
_LIFECYCLE_SUBDIRS = ("", "INBOX", "ACTIONABLE", "QUEUED", "BLOCKED", "WAITING",
                      "USER", "PARKED", "SOLVED", "PENDING", ".USER")

# Ticket-Dateiname:
#   T-<8-stelliges Datum>-<numerische ID>[_<slug>][.<HOST-oder-Suffix>].txt
# Gruppen: date, number, slug (optional, beschreibend), suffix (optional, Claim).
# Von der Nummernvergabe UND vom Audit (lib/ticket_audit.py) genutzt, damit
# beide garantiert dieselbe Grammatik sehen und nicht auseinanderlaufen.
#
# Die slug-Gruppe kam am 2026-08-15 dazu (Messung am Live-Bestand: 277
# Ticketdateien, davon 110 nicht erkannt, 101 belegte Datum/Nummer-Paare
# unsichtbar). Der Bestand traegt neben "T-DATE-NN[.HOST].txt" verbreitet die
# Form "T-DATE-NN_beschreibung.txt" mit UNTERSTRICH -- fuer das alte Muster,
# das an dieser Stelle einen Punkt verlangte, existierten diese Tickets nicht.
# Die Vergabe konnte deren Nummern daher ein zweites Mal ausgeben, und
# ticket_audit.collect_ids sah eine Kollision zwischen einer Slug- und einer
# Nicht-Slug-Fassung derselben Nummer nicht. Das ist derselbe Defekt wie in
# T-20260808-03, nur eine Ebene tiefer: dort vergaben zwei Agenten dieselbe
# Nummer, hier war eine bereits vergebene Nummer schlicht unsichtbar.
#
# WICHTIG, und der Grund fuer die getrennte Gruppe: Der Slug belegt die
# Nummer, ist aber NICHT Teil der kanonischen ID. Die ID bleibt "T-DATE-NN" --
# sonst waeren "T-20260612-01_alpha.txt" und "T-20260612-01.txt" zwei
# verschiedene Vorgaenge statt einer Kollision.
#
# Die Erweiterung ist bewusst eng: Datumsgruppe und numerische ID-Komponente
# bleiben Pflicht, die Endung bleibt .txt. Damit gelten die Altlasten unter PENDING/
# (T-41_LOESCH-REPORT.txt, T-41_cleanup.ps1, T-41_gnomad_transfer.sh)
# weiterhin NICHT als Tickets -- ein Muster, das Reports und Shell-Skripte
# mitzaehlt, waere schlechter als eines, das ein paar Tickets uebersieht.
TICKET_FILENAME_RE = re.compile(
    r"^T-(?P<date>\d{8})-(?P<number>\d+)"
    r"(?:_(?P<slug>[A-Za-z0-9][\w-]*))?"
    r"(?:\.(?P<suffix>[A-Za-z0-9_-]+))?"
    r"\.txt$"
)


# Canonical categories-v1 contract.  Keep this in one machine-readable place so
# a strict parser does not drift away from docs/CATEGORIES.*.md and the ticket
# template.  ``marker`` intentionally belongs to both WAITING and USER:
# WAITING/marker is autonomously observable, whereas USER/marker requires the
# user to provide or confirm that the marker has occurred (T-20260728-12).
LIFECYCLE_SUBCATEGORIES: dict[str, frozenset[str]] = {
    "INBOX": frozenset(),
    "ACTIONABLE": frozenset(),
    "QUEUED": frozenset(),
    "BLOCKED": frozenset(
        {"host-receipt", "foreign-state", "lock", "quota", "dependency"}
    ),
    "WAITING": frozenset({"scheduled", "review-due", "marker"}),
    "USER": frozenset({"decision", "data", "freigabe", "hardware", "session", "marker"}),
    "PARKED": frozenset({"skip", "backlog", "until-trigger"}),
    "SOLVED": frozenset(),
}
_LEGACY_LIFECYCLE_CLUSTERS = frozenset({"OPEN", "PENDING", ".USER"})
_REQUIRES_SUBCATEGORY = frozenset({"BLOCKED", "WAITING", "USER", "PARKED"})
_STATUS_VALUE_RE = re.compile(
    r"^(?P<cluster>\.USER|[A-Z]+)"
    r"(?:/(?P<subcategory>[a-z][a-z0-9-]*))?"
    r"(?:\s+\((?P<label>seit|since)\s+(?P<since>\d{4}-\d{2}-\d{2})\))?$"
)


class LifecycleStatusError(ValueError):
    """Raised when a STATUS value violates the categories-v1 contract."""


@dataclass(frozen=True)
class LifecycleStatus:
    cluster: str
    subcategory: str | None = None
    since: str | None = None


def parse_lifecycle_status(value: str, *, allow_legacy: bool = True) -> LifecycleStatus:
    """Parse and validate a STATUS value from a ticket.

    Accepted date suffixes are bilingual: ``(seit YYYY-MM-DD)`` and
    ``(since YYYY-MM-DD)``.  The language label is presentation-only, so the
    returned value keeps the ISO date but not the label.
    """

    match = _STATUS_VALUE_RE.fullmatch(value.strip())
    if match is None:
        raise LifecycleStatusError(f"invalid STATUS syntax: {value!r}")
    cluster = match.group("cluster")
    subcategory = match.group("subcategory")
    since = match.group("since")
    if since is not None:
        try:
            date.fromisoformat(since)
        except ValueError as exc:
            raise LifecycleStatusError(f"invalid STATUS date: {since!r}") from exc

    if cluster in _LEGACY_LIFECYCLE_CLUSTERS:
        if not allow_legacy:
            raise LifecycleStatusError(f"legacy STATUS is read-only: {cluster}")
        if subcategory is not None:
            raise LifecycleStatusError(
                f"legacy STATUS does not accept a subcategory: {cluster}/{subcategory}"
            )
        return LifecycleStatus(cluster=cluster, since=since)

    allowed = LIFECYCLE_SUBCATEGORIES.get(cluster)
    if allowed is None:
        raise LifecycleStatusError(f"unknown lifecycle cluster: {cluster}")
    if cluster in _REQUIRES_SUBCATEGORY and subcategory is None:
        raise LifecycleStatusError(f"STATUS {cluster} requires a subcategory")
    if cluster not in _REQUIRES_SUBCATEGORY and subcategory is not None:
        raise LifecycleStatusError(f"STATUS {cluster} does not accept a subcategory")
    if subcategory is not None and subcategory not in allowed:
        raise LifecycleStatusError(
            f"unknown subcategory for {cluster}: {subcategory}"
        )
    return LifecycleStatus(cluster=cluster, subcategory=subcategory, since=since)


def format_lifecycle_status(status: LifecycleStatus, *, language: str = "en") -> str:
    """Render a parsed STATUS value without losing its canonical meaning."""

    # Revalidate constructed dataclass instances before rendering them.
    base = status.cluster
    if status.subcategory is not None:
        base += f"/{status.subcategory}"
    label = "seit" if language == "de" else "since"
    rendered = f"{base} ({label} {status.since})" if status.since else base
    parse_lifecycle_status(rendered)
    return rendered


def validate_lifecycle_status(
    value: str,
    *,
    folder: str | None = None,
    allow_legacy: bool = True,
) -> LifecycleStatus:
    """Validate a STATUS value and optionally its lifecycle-folder mirror."""

    status = parse_lifecycle_status(value, allow_legacy=allow_legacy)
    if folder is None:
        return status
    folder_name = str(folder).strip("/\\") or "INBOX"
    expected = {
        "OPEN": "INBOX",
        "PENDING": "PENDING",
        ".USER": ".USER",
    }.get(status.cluster, status.cluster)
    if folder_name != expected:
        raise LifecycleStatusError(
            f"STATUS {status.cluster} is not congruent with folder {folder_name}"
        )
    return status


def iter_lifecycle_files(base: Path):
    """Iteriert alle ticketfoermigen Dateien in JEDEM Lebenszyklus-Ordner.

    Liefert (pfad, datestr, nummer, suffix_oder_None) je Treffer. Suffix ist
    der Host-/Konfliktanteil vor ".txt" (z. B. "WORKSTATION-LG" bei
    "T-20260808-03.WORKSTATION-LG.txt"), None bei unclaimed Tickets.

    Ein beschreibender Slug ("T-DATE-NN_thema.txt") wird erkannt, aber NICHT
    mitgeliefert: er gehoert nicht zur ID. Fuer die Nummernvergabe zaehlt die
    Datei trotzdem voll mit -- die Nummer ist vergeben, egal wie die Datei
    darueber hinaus benannt ist.
    """
    for sub in _LIFECYCLE_SUBDIRS:
        directory = base / sub if sub else base
        try:
            scan_it = os.scandir(directory)
        except OSError:
            continue
        with scan_it as entries:
            for dir_entry in entries:
                try:
                    if not dir_entry.is_file():
                        continue
                except OSError:
                    continue
                entry = Path(dir_entry.path)
                m = TICKET_FILENAME_RE.match(dir_entry.name)
                if m:
                    yield (entry, m.group("date"), int(m.group("number")),
                           m.group("suffix"))
                    continue
                # Schema v2 may carry three orthogonal suffix axes and exact
                # selectors containing dots.  Its parser is deliberately kept
                # separate from the legacy regex so ``T-ID.<HOST>`` never changes
                # meaning for old callers.
                try:
                    parsed = parse_ticket_name(dir_entry.name)
                except ValueError:
                    continue
                if parsed.is_v2:
                    yield (entry, parsed.date, int(parsed.number), parsed.claim)


# Stellenzahl der Zufallsnummer (Nutzerentscheid 2026-08-15).
ID_DIGITS = 9
_ID_MIN = 10 ** (ID_DIGITS - 1)
_ID_MAX = 10 ** ID_DIGITS - 1

# Reine Schleifenbremse: bei 9 Stellen ist schon der erste Wurf praktisch
# immer frei.
_MAX_DRAWS = 100


def used_numbers(base: Path, datestr: str) -> set[int]:
    """Alle an diesem Datum bereits vergebenen Nummern, ueber alle
    Lebenszyklus-Ordner hinweg (claimed wie unclaimed)."""
    return {number for _path, entry_date, number, _suffix
            in iter_lifecycle_files(base) if entry_date == datestr}


def draw_number(used: set[int], rng=None) -> int:
    """Zieht eine freie 9-stellige Zufallsnummer.

    WARUM ZUFALL STATT HOCHZAEHLEN (Nutzerentscheid 2026-08-15):
    Die Queue liegt in einem cloud-synchronisierten Ordner, den mehrere Hosts
    gleichzeitig benutzen. `os.O_EXCL` beim Anlegen wirkt aber nur LOKAL, und
    ein Abgleich gegen den Bestand sieht nur, was der Cloud-Sync bereits
    zugestellt hat. Zwei Hosts, die kurz nacheinander ein Ticket anlegen,
    ziehen beim Hochzaehlen daher zwangslaeufig dieselbe Nummer -- am
    2026-08-15 real passiert: um 18:45 legte ASUS-GEI T-20260815-21 an, um
    18:46 WORKSTATION-LG einen voellig anderen Vorgang unter derselben ID.
    Der <HOST>-Suffix verhindert dabei die DATEI-Kollision, nicht die
    ID-Kollision.

    Zufall loest genau das: zwei Hosts, die einander nicht sehen koennen,
    ziehen trotzdem verschiedene Nummern. Der Abgleich gegen `used` ist NICHT
    der Schutzmechanismus -- er kann den fremden Stand ja nicht kennen --,
    sondern nur eine lokale Zusatzsicherung. Die eigentliche Sicherheit kommt
    aus der Groesse des Zahlenraums.

    WARUM 9 STELLEN: Der Raum muss das Geburtstagsparadox aushalten, nicht
    nur die Einzelkollision. Bei 35 Tickets am Tag (realer Durchsatz am
    2026-08-15) liegt die Kollisionswahrscheinlichkeit bei 2 Stellen bereits
    bei 99,95 %, bei 4 Stellen noch bei 6,4 %, bei 9 Stellen bei rund
    0,000007 % pro Tag.

    WARUM KEIN HOST-KUERZEL in der Nummer (geprueft und verworfen
    2026-08-15): Der Dateiname traegt mit dem <HOST>-Suffix bereits eine
    Host-Angabe, und die bedeutet ZUSTAENDIGKEIT (wer bearbeitet gerade). Ein
    zweites Host-Zeichen in der ID haette daneben HERKUNFT bedeutet (wer hat
    angelegt) -- zwei Bedeutungen, die sich im Alltag verwechseln lassen;
    "T-20260815-A21.WORKSTATION-LG.txt" liest sich wie ein Widerspruch.
    Ausserdem muesste man die Kuerzel aller Hosts kennen, um eine ID
    ueberhaupt zu verstehen.
    """
    rng = rng or random.SystemRandom()
    for _ in range(_MAX_DRAWS):
        number = rng.randrange(_ID_MIN, _ID_MAX + 1)
        if number not in used:
            return number
    raise RuntimeError(
        f"no free ticket number found after {_MAX_DRAWS} draws "
        f"({len(used)} numbers already taken for this date)")


def draw_id(prefix: str, datestr: str, used: set[int], rng=None) -> str:
    """Mint a dated ID through the canonical ticket ID-number contract.

    Message-Line namespaces reuse the same nine-digit random source as normal
    tickets while retaining their own prefix. The caller still has to create
    the destination exclusively and add a collided number to ``used`` before
    drawing again.
    """
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Z][A-Z0-9]*", prefix):
        raise ValueError("ID prefix must use uppercase ASCII letters and digits")
    if not isinstance(datestr, str) or not re.fullmatch(r"[0-9]{8}", datestr):
        raise ValueError("ID date must use YYYYMMDD")
    try:
        date.fromisoformat(f"{datestr[:4]}-{datestr[4:6]}-{datestr[6:8]}")
    except ValueError as exc:
        raise ValueError("ID date must be a real calendar date") from exc
    return f"{prefix}-{datestr}-{draw_number(used, rng)}"


def create(title: str, body: str, project: str | None = None, priority: str = "mittel",
           pipeline: str = "<offen>", tickets_dir: Path | None = None,
           today: str | None = None, rng=None, session: str | None = None,
           session_agent: str | None = None,
           session_host: str | None = None) -> str:
    """Erzeugt ein unclaimed Ticket in <tickets_dir>/INBOX/. Returns den Pfad.

    tickets_dir wird ueber `config_paths.require_tickets_dir()` aufgeloest
    (Aufrufer > Umgebung > Konfiguration).
    rng ist injizierbar (wie today=) fuer deterministische Tests; ohne Angabe
    wird random.SystemRandom() genutzt."""
    base = require_verified_queue_root(require_tickets_dir(tickets_dir))
    inbox = base / "INBOX"
    inbox.mkdir(parents=True, exist_ok=True)

    date_iso = today or datetime.now().strftime("%Y-%m-%d")
    provenance = resolve_session_provenance(
        session, agent=session_agent, host=session_host, day=date_iso)
    datestr = date_iso.replace("-", "")
    used = used_numbers(base, datestr)
    while True:
        ticket_id = draw_id("T", datestr, used, rng)
        number = int(ticket_id.rsplit("-", 1)[1])
        target = inbox / f"{ticket_id}.txt"
        content = _TICKET_TEMPLATE.format(
            ticket_id=ticket_id, title=title.strip() or "<ohne Titel>",
            date=date_iso, priority=priority, pipeline=pipeline,
            project=project or "<offen>",
            body=body.strip() or "<keine Beschreibung>",
            session_provenance=provenance.value,
        )
        try:
            # Exklusiv anlegen ("x"): schreibt NIE ueber ein bestehendes
            # Ticket. Letzte Sicherung, falls ein paralleler Erzeuger auf
            # DIESEM Host in derselben Millisekunde dieselbe Zahl zieht --
            # dann wird neu gewuerfelt statt ueberschrieben.
            with target.open("x", encoding="utf-8") as fh:
                fh.write(content)
        except FileExistsError:
            used.add(number)
            continue
        return str(target)


_FORMALIZED_SUBDIR = "_formalisiert"


def _archive_informal_source(source: Path, tickets_dir: Path) -> None:
    """Moves a formalized informal entry out of INBOX/, never deletes it."""
    if not source.exists():
        return
    archive_dir = Path(tickets_dir) / "INBOX" / _FORMALIZED_SUBDIR
    archive_dir.mkdir(parents=True, exist_ok=True)
    target = archive_dir / source.name
    if target.exists():
        return  # already archived under this name -- leave both alone
    source.replace(target)


def formalize_informal_entry(
    source: Path, tickets_dir: Path, *, submitter: str | None = None,
    priority: str = "mittel", pipeline: str = "<offen>", project: str | None = None,
    today: str | None = None, rng=None, session: str | None = None,
    session_agent: str | None = None, session_host: str | None = None,
) -> str:
    """Turns one formless INBOX entry (Nutzerentscheid 3A, T-20260830-145228426:
    a file in INBOX/ without the "T-" ticket prefix) into a regular ticket.

    A header is prepended via create(); TITLE is the first non-empty line of
    the source (truncated). The original wording is kept byte-identical in an
    "ORIGINALTEXT (unveraendert, massgeblich)" block -- formalizing means
    putting a head in front, never rewriting the text (precedent:
    T-20260830-167725484). The source file is archived to
    INBOX/_formalisiert/, never deleted.

    Idempotent: if any lifecycle ticket already names this source's filename,
    no second ticket is created -- the existing ticket's path is returned and
    the source is (re-)archived.
    """
    # Verified up front: the idempotent branch below archives the source without ever reaching create().
    tickets_dir = require_verified_queue_root(require_tickets_dir(tickets_dir))
    source = Path(source)
    text = source.read_text(encoding="utf-8")
    marker = source.name

    for entry, _date, _number, _suffix in iter_lifecycle_files(tickets_dir):
        try:
            existing = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if marker in existing:
            _archive_informal_source(source, tickets_dir)
            return str(entry)

    submitter_name = submitter or source.stem
    submitted_at = datetime.fromtimestamp(source.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), marker)
    title = first_line[:120]
    body = (
        f"Formlos eingereicht von {submitter_name} am {submitted_at} "
        f"(Quelle: {marker}).\n\n"
        "--- ORIGINALTEXT (unveraendert, massgeblich) ---\n"
        f"{text}\n"
        "--- ENDE ORIGINALTEXT ---\n"
    )
    ticket_path = create(
        title, body, project=project, priority=priority, pipeline=pipeline,
        tickets_dir=tickets_dir, today=today, rng=rng,
        session=session, session_agent=session_agent, session_host=session_host,
    )
    _archive_informal_source(source, tickets_dir)
    return ticket_path


_ORIGIN_ID_RE = re.compile(r"^T-(?P<date>\d{8})-(?P<number>\d+)")


def split_ticket(
    source: Path, tickets_dir: Path, *, title: str | None = None,
    body: str | None = None, include_origin_text: bool = False,
    priority: str = "mittel", pipeline: str | None = None, project: str | None = None,
    today: str | None = None, rng=None, session: str | None = None,
    session_agent: str | None = None, session_host: str | None = None,
) -> str:
    """Splits one ticket file into a NEW, independently-identified ticket.

    T-20260902-379329038: a real ID collision (two unrelated tickets sharing
    one ID) turned out to be a ticket copied to a second file that kept the
    ORIGINAL's ID instead of ever drawing a new one -- the collision guard in
    create()/create_routed_ticket() only runs when an ID is actually drawn,
    so a plain file copy bypasses it no matter how random the ID space is.
    split_ticket() is the supported way to turn one ticket into two: it
    always goes through create()'s exclusive draw, so the result can never
    collide with the source.

    The origin ticket's ID is recorded as an ORIGIN-TICKET provenance field.

    By default the child only REFERENCES the parent; it does not copy it
    (T-20260912-793529183). The full-copy convention of
    formalize_informal_entry() (precedent T-20260830-167725484: reformatting
    means putting a head in front, never rewriting the text) does not carry
    over here, and the difference is which file survives: formalizing REPLACES
    a formless entry, so the wording has to travel with it, while splitting
    leaves the source untouched (see below) -- the parent keeps its own file,
    so copying it only duplicates queue content. Two concrete costs were
    measured on 2026-09-12: children of 671 and 766 lines carrying the
    parent's STATUS lines, which ticket_audit.py reads as STATUS drift.
    Pass ``include_origin_text=True`` where the embedded wording is actually
    wanted -- the convention stays available, it is just no longer the default.

    ``body`` is the child's own problem statement. Passing it together with a
    split is a combination, never a silent overwrite: it is placed ahead of the
    reference (and ahead of the origin text, if requested).

    ``pipeline`` and ``project`` default to the parent's values, so a split
    child stays in its parent's project instead of landing on "<offen>".

    Does not touch, move, or retire the source file -- callers decide
    separately whether/how the source should change afterwards (this
    ticket's own note: merging or renumbering existing tickets is not a
    unilateral decision when another host's state is involved).
    """
    tickets_dir = require_tickets_dir(tickets_dir)
    source = Path(source)
    text = source.read_text(encoding="utf-8")
    id_match = _ORIGIN_ID_RE.match(source.name)
    origin_id = f"T-{id_match.group('date')}-{id_match.group('number')}" if id_match else source.name

    if title is None:
        title = next((line.strip() for line in text.splitlines() if line.strip()), source.name)[:120]
    parent_fields = parse_fields(text)
    if pipeline is None:
        pipeline = parent_fields.get("PIPELINE") or "<offen>"
    if project is None:
        project = parent_fields.get("PROJEKTORDNER") or None

    parts = [f"Abgespalten von {origin_id} (Quelle: {source.name}).", "",
             f"ORIGIN-TICKET: {origin_id}", ""]
    if body:
        parts += [body.strip(), ""]
    if include_origin_text:
        parts += ["--- ORIGINALTEXT (unveraendert, massgeblich) ---", text,
                  "--- ENDE ORIGINALTEXT ---"]
    else:
        parts.append(
            f"Der vollstaendige Elternkontext steht in {origin_id} und wird hier "
            "bewusst nicht dupliziert (--split-include-origin erzwingt die Kopie)."
        )
    return create(
        title, "\n".join(parts), project=project, priority=priority, pipeline=pipeline,
        tickets_dir=tickets_dir, today=today, rng=rng,
        session=session, session_agent=session_agent, session_host=session_host,
    )


def create_routed_ticket(
    title: str,
    body: str,
    *,
    tickets_dir: Path,
    registry_snapshot: dict,
    ticket_kind: str = "normal",
    target_kind: str = "any",
    target: str | None = None,
    targets: tuple[str, ...] | list[str] | None = None,
    via: str | None = None,
    route_alias: str | None = None,
    binding_mode: str = "required",
    binding_ttl: int | str | None = None,
    primary_ticket: str | None = None,
    original_owner: str | None = None,
    receipt_to: str | None = None,
    execution_matrix: dict | None = None,
    idempotency_key: str | None = None,
    resolver=None,
    project: str | None = None,
    priority: str = "mittel",
    pipeline: str = "<offen>",
    today: str | None = None,
    created_at: datetime | str | None = None,
    rng=None,
    session: str | None = None,
    session_agent: str | None = None,
    session_host: str | None = None,
) -> str:
    """Create one schema-v2 contract through the canonical ID authority.

    ``registry_snapshot`` is an injected, evidence-bearing system inventory;
    this library contains no host list.  ``route_alias`` accepts user-facing
    forms such as ``.all.claude`` or ``.WORKSTATION-LG.claude-opus`` and
    resolves the execution portion only through Clutch's public API.
    """
    base = require_verified_queue_root(require_tickets_dir(tickets_dir))
    inbox = base / "INBOX"
    inbox.mkdir(parents=True, exist_ok=True)
    date_iso = today or datetime.now().strftime("%Y-%m-%d")
    provenance = resolve_session_provenance(
        session, agent=session_agent, host=session_host, day=date_iso)
    datestr = date_iso.replace("-", "")
    if route_alias:
        aliases = [part for part in route_alias.split(".") if part]
        alias_name, _alias_note = normalize_alias(
            "T-00000000-0", aliases,
            registry_snapshot=registry_snapshot, resolver=resolver,
        )
        parsed_alias = parse_ticket_name(alias_name)
        via = parsed_alias.via
        if parsed_alias.target in {"all", "grouped"}:
            target_kind = parsed_alias.target
        elif parsed_alias.target:
            target_kind, target = "exact", parsed_alias.target
        else:
            target_kind = "any"
    snapshot = resolve_targets(
        target_kind, target=target, targets=targets,
        registry_snapshot=registry_snapshot,
    )
    request_payload = {
        "title": title.strip(), "body": body.strip(), "ticket_kind": ticket_kind,
        "target_snapshot": snapshot, "via": via, "binding_mode": binding_mode,
        "binding_ttl": binding_ttl, "primary_ticket": primary_ticket,
        "original_owner": original_owner, "receipt_to": receipt_to,
        "execution_matrix": execution_matrix or {}, "project": project,
        "priority": priority, "pipeline": pipeline,
        "created_at": str(created_at) if created_at is not None else None,
    }
    request_fingerprint = "sha256:" + hashlib.sha256(
        json.dumps(request_payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if idempotency_key:
        matches: list[Path] = []
        for candidate, _date, _number, _suffix in iter_lifecycle_files(base):
            try:
                fields = {
                    match.group(1): match.group(2).strip()
                    for line in candidate.read_text(encoding="utf-8").splitlines()
                    if (match := re.match(r"^([A-Z][A-Z0-9_]*):\s*(.*)$", line.strip()))
                }
            except (OSError, UnicodeError):
                continue
            if fields.get("CREATE_IDEMPOTENCY_KEY") == idempotency_key:
                if fields.get("CREATE_REQUEST_FINGERPRINT") != request_fingerprint:
                    raise ValueError("idempotency key already belongs to a different routed request")
                matches.append(candidate)
        if len(matches) > 1:
            raise ValueError("idempotency key resolves to multiple ticket contracts")
        if matches:
            return str(matches[0])
    used = used_numbers(base, datestr)
    while True:
        number = draw_number(used, rng)
        ticket_id = f"T-{datestr}-{number}"
        if ticket_kind in {"transfer", "fork"}:
            if not primary_ticket or not original_owner or not receipt_to:
                raise ValueError(
                    "transfer/fork requires primary_ticket, original_owner and receipt_to"
                )
        metadata = contract_metadata(
            ticket_kind=ticket_kind,
            target_snapshot=snapshot,
            primary_ticket=primary_ticket or ticket_id,
            original_owner=original_owner or "n/a",
            receipt_to=receipt_to or ticket_id,
            via=via,
            binding_mode=binding_mode,
            binding_ttl=binding_ttl,
            resolver=resolver,
            execution_matrix=execution_matrix,
            created_at=(
                created_at
                if created_at is not None
                else (f"{date_iso}T00:00:00Z" if today else None)
            ),
        )
        metadata["CREATE_IDEMPOTENCY_KEY"] = idempotency_key or ""
        metadata["CREATE_REQUEST_FINGERPRINT"] = request_fingerprint
        target_path = inbox / canonical_contract_name(ticket_id, metadata)
        content = _TICKET_TEMPLATE.format(
            ticket_id=ticket_id,
            title=title.strip() or "<ohne Titel>",
            date=date_iso,
            priority=priority,
            pipeline=pipeline,
            project=project or "<offen>",
            body=body.strip() or "<keine Beschreibung>",
            session_provenance=provenance.value,
        )
        content = update_fields(
            content,
            metadata,
            log=f"{date_iso}  Routing schema v2 contract created through ticket_writer.",
        )
        try:
            with target_path.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
        except FileExistsError:
            used.add(number)
            continue
        return str(target_path)


def _cli(argv: list[str] | None = None) -> int:
    """CLI so any agent gets a collision-free ID in one shell call instead of
    picking the next number by eye (T-20260808-03: exactly that manual
    picking, bypassing this module's atomic exclusive-create, produced a
    same-minute collision between two agents on one host)."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="ticket_writer",
        description=(
            "Atomically create an unclaimed ticket with a 9-digit random ID "
            "(T-YYYYMMDD-#########.txt in INBOX/)."
        ),
    )
    parser.add_argument("--title")
    parser.add_argument("--body", default="")
    parser.add_argument("--project", default=None)
    parser.add_argument("--priority", default="mittel")
    parser.add_argument("--pipeline", default=None)
    parser.add_argument("--tickets-dir", default=None)
    parser.add_argument("--from-file", help="formalize one formless INBOX entry (Entscheid 3A)")
    parser.add_argument("--submitter", default=None, help="with --from-file: submitter name (default: filename)")
    parser.add_argument("--split-from", help="split one existing ticket file into a new, freshly-ID'd ticket")
    parser.add_argument(
        "--split-include-origin", action="store_true",
        help="with --split-from: embed the parent's full wording "
             "instead of only referencing it",
    )
    parser.add_argument("--ticket-kind", choices=("normal", "transfer", "fork"))
    parser.add_argument("--target-kind", choices=("any", "all", "grouped", "exact"))
    parser.add_argument("--target")
    parser.add_argument("--targets", help="comma-separated explicit grouped targets")
    parser.add_argument("--via", help="Clutch execution selector")
    parser.add_argument("--route-alias", help="user alias, e.g. .all.claude")
    parser.add_argument("--binding-mode", choices=("required", "preferred"), default="required")
    parser.add_argument("--binding-ttl", default=None, help="days or explicit 'never'")
    parser.add_argument("--systems-registry", help="JSON system snapshot (required for schema v2)")
    parser.add_argument("--primary-ticket")
    parser.add_argument("--original-owner")
    parser.add_argument("--receipt-to")
    parser.add_argument("--execution-matrix", help="optional JSON file for via-mixed")
    parser.add_argument("--idempotency-key", help="stable caller key for retry-safe creation")
    parser.add_argument("--session", help="creating parent session ID; explicit value wins over provider runtime variables")
    parser.add_argument("--session-agent", help="creating agent identity for the provenance stamp")
    parser.add_argument("--session-host", help="creating host; defaults to authoritative runtime host identity")
    args = parser.parse_args(argv)
    if not args.from_file and not args.split_from and not args.title:
        parser.error("--title is required unless --from-file or --split-from is set")
    # Fail-closed guard: the dispatch chain below evaluates --from-file and
    # --split-from before checking routing flags. Combining routing flags with
    # either mode would silently drop all routing metadata (ticket kind, target,
    # route alias, ledger fields, idempotency key, etc.) and produce an unrouted
    # formless ticket without any warning or error (T-20260913-300971098).
    routing_flags = [
        ("--ticket-kind", args.ticket_kind),
        ("--target-kind", args.target_kind),
        ("--target", args.target),
        ("--targets", args.targets),
        ("--via", args.via),
        ("--route-alias", args.route_alias),
        ("--systems-registry", args.systems_registry),
        ("--primary-ticket", args.primary_ticket),
        ("--original-owner", args.original_owner),
        ("--receipt-to", args.receipt_to),
        ("--execution-matrix", args.execution_matrix),
        ("--binding-ttl", args.binding_ttl),
        ("--idempotency-key", args.idempotency_key),
    ]
    set_routing = [flag for flag, val in routing_flags if val is not None]
    if set_routing and (args.from_file or args.split_from):
        active_modes = [
            flag for flag, val in (("--from-file", args.from_file),
                                   ("--split-from", args.split_from)) if val
        ]
        modes_str = " / ".join(active_modes)
        conflicts = ", ".join(set_routing)
        parser.error(
            f"Routing flags ({conflicts}) cannot be combined with {modes_str}: "
            f"they would be silently ignored because {modes_str} takes precedence. "
            f"Routing and contract metadata (including transfer and fork tickets) "
            f"must be created via --title / --body, not {modes_str}."
        )
    try:
        if args.from_file:
            path = formalize_informal_entry(
                Path(args.from_file),
                tickets_dir=args.tickets_dir,
                submitter=args.submitter, project=args.project,
                priority=args.priority, pipeline=args.pipeline or "<offen>",
                session=args.session, session_agent=args.session_agent,
                session_host=args.session_host,
            )
        elif args.split_from:
            path = split_ticket(
                Path(args.split_from),
                tickets_dir=args.tickets_dir,
                title=args.title, body=args.body, project=args.project,
                include_origin_text=args.split_include_origin,
                priority=args.priority, pipeline=args.pipeline,
                session=args.session, session_agent=args.session_agent,
                session_host=args.session_host,
            )
        elif args.ticket_kind or args.target_kind or args.via or args.route_alias:
            registry_path = (
                Path(args.systems_registry) if args.systems_registry
                else _default_systems_registry()
            )
            if registry_path is None:
                raise ValueError(
                    "--systems-registry is required for routing schema v2. "
                    "Set it on the command line, in TICKET_MASTER_SYSTEMS_REGISTRY, "
                    "or as \"systems_registry\" in config/ticket-master.config.json "
                    "(in that order of precedence). Build a snapshot from your "
                    "inventory seeds: python lib/systems_registry.py "
                    "--systems-dir <seed-dir> --out <file>"
                )
            if not registry_path.is_file():
                raise ValueError(
                    f"system registry snapshot not found: {registry_path}. "
                    "Rebuild it with lib/systems_registry.py --systems-dir <seed-dir>."
                )
            import json

            # utf-8-sig, not utf-8: the generator writes clean UTF-8, but a
            # snapshot touched by a Windows tool can pick up a BOM -- one of
            # the inventory seeds this is derived from already has one, and a
            # plain utf-8 read fails there with an opaque JSONDecodeError.
            registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
            matrix = (
                json.loads(Path(args.execution_matrix).read_text(encoding="utf-8"))
                if args.execution_matrix else None
            )
            raw_ttl = args.binding_ttl
            ttl = raw_ttl if raw_ttl in {None, "never"} else int(raw_ttl)
            path = create_routed_ticket(
                args.title, args.body,
                tickets_dir=args.tickets_dir,
                registry_snapshot=registry,
                ticket_kind=args.ticket_kind or "normal",
                target_kind=args.target_kind or "any",
                target=args.target,
                targets=args.targets.split(",") if args.targets else None,
                via=args.via,
                route_alias=args.route_alias,
                binding_mode=args.binding_mode,
                binding_ttl=ttl,
                primary_ticket=args.primary_ticket,
                original_owner=args.original_owner,
                receipt_to=args.receipt_to,
                execution_matrix=matrix,
                idempotency_key=args.idempotency_key,
                project=args.project,
                priority=args.priority,
                pipeline=args.pipeline or "<offen>",
                session=args.session,
                session_agent=args.session_agent,
                session_host=args.session_host,
            )
        else:
            path = create(
                args.title, args.body, project=args.project, priority=args.priority,
                pipeline=args.pipeline or "<offen>",
                tickets_dir=args.tickets_dir,
                session=args.session, session_agent=args.session_agent,
                session_host=args.session_host,
            )
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(_cli(sys.argv[1:]))

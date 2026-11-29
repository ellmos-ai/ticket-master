# -*- coding: utf-8 -*-
"""Verifikation von ticket_mover: T-20260808-03 verlangt einen EMPIRISCHEN
Beleg, dass ein Verschieben auf ein belegtes Ziel scheitert, nicht nur eine
Codeaenderung. test_move_onto_occupied_target_is_refused_and_survives ist
dieser Beleg."""
import os
import sys
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parent.parent / "lib"
sys.path.insert(0, str(LIB_DIR))

import ticket_mover  # noqa: E402
from queue_helpers import QueueTemporaryDirectory  # noqa: E402


class TestMoveTicket(unittest.TestCase):
    def test_cli_single_move_dry_run_reports_without_mutation(self):
        """T-20260822-797239249: --dry-run muss auch beim Einzelticket
        eine echte Vorschau sein und darf nicht einmal den Zielordner anlegen."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20260822-797239249.HOST-A.txt"
            source.parent.mkdir()
            original = b"DRY-RUN-SOURCE\n"
            source.write_bytes(original)
            dest_dir = base / "USER"
            output = StringIO()

            with redirect_stdout(output):
                result = ticket_mover._cli(
                    [str(source), str(dest_dir), "--dry-run"])

            target = dest_dir / source.name
            self.assertEqual(result, 0)
            self.assertEqual(output.getvalue(), f"WOULD MOVE: {target}\n")
            self.assertTrue(source.is_file())
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(dest_dir.exists())
            self.assertFalse(target.exists())

    def test_cli_single_move_dry_run_refuses_collision_without_mutation(self):
        """Die Vorschau behält die fail-closed Kollisionsprüfung bei und
        verändert weder die Quelle noch ein bereits vorhandenes Ziel."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20260822-797239249.HOST-A.txt"
            source.parent.mkdir()
            source_before = b"SOURCE-BEFORE\n"
            source.write_bytes(source_before)
            dest_dir = base / "USER"
            dest_dir.mkdir()
            target = dest_dir / source.name
            target_before = b"TARGET-BEFORE\n"
            target.write_bytes(target_before)
            output = StringIO()

            with redirect_stdout(output):
                result = ticket_mover._cli(
                    [str(source), str(dest_dir), "--dry-run"])

            self.assertEqual(result, 1)
            self.assertIn("REFUSED:", output.getvalue())
            self.assertTrue(source.is_file())
            self.assertEqual(source.read_bytes(), source_before)
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_bytes(), target_before)

    def test_move_relocates_file(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260808-01.txt"
            source.write_text("CONTENT", encoding="utf-8")
            dest_dir = base / "SOLVED"
            target = ticket_mover.move_ticket(source, dest_dir)
            self.assertEqual(target, dest_dir / "T-20260808-01.txt")
            self.assertTrue(target.is_file())
            self.assertFalse(source.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "CONTENT")

    def test_move_onto_occupied_target_is_refused_and_survives(self):
        """Der Pflichtnachweis aus dem Ticket: ein Verschiebeversuch auf ein
        belegtes Ziel MUSS scheitern -- und zwar so, dass BEIDE Dateien
        unveraendert erhalten bleiben (kein Verlust, keine Vermischung)."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260808-02.txt"
            source.write_text("NEUER VORGANG - darf nicht verloren gehen", encoding="utf-8")
            dest_dir = base / "SOLVED"
            dest_dir.mkdir()
            occupied = dest_dir / "T-20260808-02.txt"
            occupied.write_text("ALTER VORGANG - seit Tagen hier, darf nicht ueberschrieben werden",
                                 encoding="utf-8")

            with self.assertRaises(ticket_mover.TicketCollisionError):
                ticket_mover.move_ticket(source, dest_dir)

            # Exakt der Schaden aus dem Ticket waere hier: occupied veraendert
            # oder source verschwunden. Beides muss ausbleiben.
            self.assertEqual(
                occupied.read_text(encoding="utf-8"),
                "ALTER VORGANG - seit Tagen hier, darf nicht ueberschrieben werden",
            )
            self.assertTrue(source.is_file())
            self.assertEqual(
                source.read_text(encoding="utf-8"),
                "NEUER VORGANG - darf nicht verloren gehen",
            )

    def test_move_to_queued_refuses_same_id_in_another_lifecycle_folder(self):
        """A different suffix must not hide an already visible physical copy."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20260824-422995631.HOST-A.txt"
            source.parent.mkdir()
            source.write_text("SOURCE", encoding="utf-8")
            duplicate = base / "SOLVED" / "T-20260824-422995631.HOST-B.txt"
            duplicate.parent.mkdir()
            duplicate.write_text("OTHER HOST", encoding="utf-8")

            with self.assertRaises(ticket_mover.DuplicateTicketIdError) as caught:
                ticket_mover.move_ticket(source, base / "QUEUED")

            message = str(caught.exception)
            self.assertIn(str(source), message)
            self.assertIn(str(duplicate), message)
            self.assertEqual(source.read_text(encoding="utf-8"), "SOURCE")
            self.assertEqual(duplicate.read_text(encoding="utf-8"), "OTHER HOST")
            self.assertFalse((base / "QUEUED").exists())

    def test_move_to_queued_matches_legacy_and_v2_names_by_canonical_id(self):
        """Slug, host claim and routing-v2 axes are not part of the ticket ID."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = (
                base / "INBOX" /
                "T-20260824-422995631_legacy.HOST-A.txt"
            )
            source.parent.mkdir()
            source.write_text("LEGACY", encoding="utf-8")
            duplicate = (
                base / "USER" /
                "T-20260824-422995631_routed.to-HOST-B."
                "via-claude.claim-HOST-B.txt"
            )
            duplicate.parent.mkdir()
            duplicate.write_text("ROUTING V2", encoding="utf-8")

            with self.assertRaises(ticket_mover.DuplicateTicketIdError):
                ticket_mover.move_ticket(source, base / "QUEUED")

            self.assertTrue(source.is_file())
            self.assertTrue(duplicate.is_file())
            self.assertFalse((base / "QUEUED").exists())

    def test_move_to_queued_succeeds_when_source_is_the_only_id_match(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20260824-422995631.HOST-A.txt"
            source.parent.mkdir()
            source.write_text("ONLY COPY", encoding="utf-8")

            target = ticket_mover.move_ticket(source, base / "QUEUED")

            self.assertEqual(target, base / "QUEUED" / source.name)
            self.assertFalse(source.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "ONLY COPY")

    def test_duplicate_id_does_not_change_non_queued_moves(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20260824-422995631.HOST-A.txt"
            source.parent.mkdir()
            source.write_text("SOURCE", encoding="utf-8")
            duplicate = base / "WAITING" / "T-20260824-422995631.HOST-B.txt"
            duplicate.parent.mkdir()
            duplicate.write_text("WAITING COPY", encoding="utf-8")

            target = ticket_mover.move_ticket(source, base / "SOLVED")

            self.assertEqual(target, base / "SOLVED" / source.name)
            self.assertTrue(target.is_file())
            self.assertTrue(duplicate.is_file())

    def test_duplicate_arriving_during_queued_move_rolls_back_new_target(self):
        """A post-write scan narrows the scan/open race without deleting either copy."""
        import os

        real_open = os.open
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20260824-422995631.HOST-A.txt"
            source.parent.mkdir()
            source.write_text("SOURCE", encoding="utf-8")
            target = base / "QUEUED" / source.name
            duplicate = base / "SOLVED" / "T-20260824-422995631.HOST-B.txt"
            injected = False

            def racing_open(path, flags, *args, **kwargs):
                nonlocal injected
                if Path(path) == target and not injected:
                    duplicate.parent.mkdir()
                    duplicate.write_text("SYNC ARRIVAL", encoding="utf-8")
                    injected = True
                return real_open(path, flags, *args, **kwargs)

            try:
                os.open = racing_open
                with self.assertRaises(ticket_mover.DuplicateTicketIdError):
                    ticket_mover.move_ticket(source, base / "QUEUED")
            finally:
                os.open = real_open

            self.assertTrue(source.is_file())
            self.assertEqual(source.read_text(encoding="utf-8"), "SOURCE")
            self.assertTrue(duplicate.is_file())
            self.assertEqual(duplicate.read_text(encoding="utf-8"), "SYNC ARRIVAL")
            self.assertFalse(target.exists())

    def test_missing_source_raises(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                ticket_mover.move_ticket(base / "does-not-exist.txt", base / "SOLVED")

    def test_dest_dir_created_if_missing(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260808-03.txt"
            source.write_text("x", encoding="utf-8")
            dest_dir = base / "BRAND_NEW_STATUS_DIR"
            self.assertFalse(dest_dir.exists())
            target = ticket_mover.move_ticket(source, dest_dir)
            self.assertTrue(target.is_file())

    def test_dest_dir_as_full_ticket_file_path_is_refused(self):
        """T-20260818-427750316: ein Aufrufer, der dest_dir versehentlich als
        volle Zieldatei statt als Zielordner uebergibt (".../SOLVED/T-....txt"
        statt ".../SOLVED"), erzeugte bisher lautlos einen verschachtelten
        Ordner in Ticket-Dateiform (SOLVED/T-....txt/T-....txt) -- real live
        beobachtet bei einem USER->SOLVED-Move. move_ticket() muss das jetzt
        VOR jeder Schreibaktion erkennen und fail-closed ablehnen: kein
        Zielordner/-datei entsteht, die Quelle bleibt unangetastet."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260818-01.HOST-A.txt"
            source.write_text("CONTENT", encoding="utf-8")
            dest_dir = base / "SOLVED"
            # Der Bedienfehler: volle Zieldatei statt Zielordner.
            bogus_dest = dest_dir / source.name

            with self.assertRaises(ticket_mover.DestinationLooksLikeFileError):
                ticket_mover.move_ticket(source, bogus_dest)

            # Der historische Schaden: dest_dir.name ("T-....txt") wurde als
            # ECHTER ORDNER angelegt und enthielt die Datei ein Level zu tief.
            self.assertFalse(dest_dir.exists(), "SOLVED/ darf gar nicht erst entstehen")
            self.assertTrue(source.is_file())
            self.assertEqual(source.read_text(encoding="utf-8"), "CONTENT")

        # Der korrekte Aufruf (dest_dir = Ordner) muss weiterhin funktionieren --
        # der Guard darf legitime Ziele nicht mit-blockieren.
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260818-02.HOST-A.txt"
            source.write_text("CONTENT", encoding="utf-8")
            dest_dir = base / "SOLVED"
            target = ticket_mover.move_ticket(source, dest_dir)
            self.assertEqual(target, dest_dir / source.name)
            self.assertTrue(target.is_file())
            self.assertFalse(source.exists())

    def test_nested_lifecycle_subcategory_destination_is_refused(self):
        """T-20260822-116395676: USER/decision is STATUS metadata, not a folder."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source_dir = base / "ACTIONABLE"
            source_dir.mkdir()
            source = source_dir / "T-20260822-123456789.txt"
            source.write_text("STATUS: ACTIONABLE\n", encoding="utf-8")

            with self.assertRaises(ticket_mover.NestedLifecycleDestinationError):
                ticket_mover.move_ticket(source, base / "USER" / "decision")

            self.assertTrue(source.is_file())
            self.assertFalse((base / "USER").exists())

    def test_source_changed_during_move_aborts_without_deleting(self):
        """Schuetzt gegen einen fremden Schreiber, der die Quelle waehrend des
        Verschiebens noch aendert: Move bricht ab, Quelle bleibt (im neuen,
        geaenderten Zustand) erhalten, KEIN Ziel wird angelegt."""
        import contextlib
        import os

        real_open = os.open

        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260808-04.txt"
            source.write_text("ORIGINAL", encoding="utf-8")
            dest_dir = base / "SOLVED"

            def flaky_open(path, flags, *args, **kwargs):
                # Simuliert einen fremden Schreiber, der zwischen dem Lesen
                # der Quelle und dem Anlegen des Ziels zuschlaegt.
                if str(path) == str(source):
                    pass
                elif "SOLVED" in str(path):
                    source.write_text("VERAENDERT WAEHREND DES MOVES", encoding="utf-8")
                return real_open(path, flags, *args, **kwargs)

            with contextlib.suppress(Exception):
                os.open = flaky_open
                with self.assertRaises(RuntimeError):
                    ticket_mover.move_ticket(source, dest_dir)
            os.open = real_open

            self.assertTrue(source.is_file())
            self.assertEqual(source.read_text(encoding="utf-8"), "VERAENDERT WAEHREND DES MOVES")
            self.assertFalse((dest_dir / source.name).exists())


class TestStatusMismatchWarning(unittest.TestCase):
    """T-20260902-776693293: 97 of 125 live drift findings are a ticket
    moved to SOLVED whose STATUS line still names its old cluster. The
    prompt-only warning is routinely missed. _status_mismatch_warning still
    computes the copy-ready replacement; since T-20261129-829897821
    move_ticket() applies it itself (TestStatusPulledForward below)."""

    def test_move_with_stale_status_warns_with_dated_replacement(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260830-000000001.txt"
            source.write_text(
                "ID:            T-20260830-000000001\n"
                "STATUS:        ACTIONABLE (seit 2026-08-27) - Freitext\n",
                encoding="utf-8",
            )
            warning = ticket_mover._status_mismatch_warning(source, "SOLVED")
            self.assertIn("STATUS DRIFT", warning)
            today = date.today().isoformat()
            self.assertIn(f"STATUS:        SOLVED (seit {today}) - Freitext", warning)

    def test_move_with_matching_status_is_silent(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260830-000000002.txt"
            source.write_text(
                "ID:            T-20260830-000000002\n"
                "STATUS:        SOLVED (seit 2026-08-27)\n",
                encoding="utf-8",
            )
            stderr = StringIO()
            with redirect_stderr(stderr):
                ticket_mover.move_ticket(source, base / "SOLVED")
            self.assertEqual(stderr.getvalue(), "")

    def test_move_drops_subcategory_in_suggested_replacement(self):
        """T-20260903-778818739 review: a source subcategory names something
        about the SOURCE cluster ('decision' is a way of needing USER
        input) -- carrying it onto the destination produced nonsense like
        'SOLVED/decision'. It must be dropped, not copied."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "T-20260830-000000003.txt"
            source.write_text(
                "ID:            T-20260830-000000003\n"
                "STATUS:        USER/decision (seit 2026-08-30)\n",
                encoding="utf-8",
            )
            warning = ticket_mover._status_mismatch_warning(source, "SOLVED")
            today = date.today().isoformat()
            self.assertIn(f"STATUS:        SOLVED (seit {today})", warning)
            self.assertNotIn("SOLVED/decision", warning)


HEADER = "ID:            {tid}\nTITEL:         x\n"


def _ticket_text(tid, status_line, newline="\n"):
    return (HEADER.format(tid=tid) + status_line + "\nPRIORITAET:    mittel\n").replace("\n", newline)


class TestStatusPulledForward(unittest.TestCase):
    """T-20261129-829897821: the STATUS header follows the folder in the same
    atomic step as the move (15 live tickets drifted after triage)."""

    def _move(self, name, status_line, dest="SOLVED", newline="\n"):
        tmp = QueueTemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        source = base / "ACTIONABLE" / name
        source.parent.mkdir()
        tid = name[:-4]
        source.write_bytes(_ticket_text(tid, status_line, newline).encode("utf-8"))
        err = StringIO()
        with redirect_stderr(err):
            target = ticket_mover.move_ticket(source, base / dest)
        return source, target, err.getvalue()

    def test_drifted_status_is_rewritten_in_the_moved_file(self):
        source, target, err = self._move(
            "T-20261129-000000001.txt",
            "STATUS:        ACTIONABLE (seit 2026-08-27) - Freitext")
        today = date.today().isoformat()
        text = target.read_text(encoding="utf-8")
        self.assertIn(f"STATUS:        SOLVED (seit {today}) - Freitext\n", text)
        self.assertNotIn("ACTIONABLE", text)
        self.assertFalse(source.exists())
        self.assertNotIn("STATUS DRIFT", err)  # nothing left to warn about
        self.assertIsNone(ticket_mover._status_mismatch_warning(target, "SOLVED"))

    def test_matching_qualified_status_is_left_byte_identical(self):
        status = "STATUS:        BLOCKED/quota (gemessen am 2026-11-20) - wartet auf Fenster"
        _source, target, _err = self._move(
            "T-20261129-000000002.txt", status, dest="BLOCKED")
        self.assertEqual(target.read_bytes(),
                         _ticket_text("T-20261129-000000002", status).encode("utf-8"))
        waiting = "STATUS:        WAITING/marker (seit 2026-11-01) — Marker abwarten"
        _s, t2, _e = self._move("T-20261129-000000003.txt", waiting, dest="WAITING")
        self.assertEqual(t2.read_bytes(),
                         _ticket_text("T-20261129-000000003", waiting).encode("utf-8"))

    def test_unparsable_status_is_not_touched(self):
        status = "STATUS:        erledigt"
        _s, target, _e = self._move("T-20261129-000000004.txt", status)
        self.assertEqual(target.read_bytes(),
                         _ticket_text("T-20261129-000000004", status).encode("utf-8"))

    def test_crlf_and_alignment_are_preserved(self):
        _s, target, _e = self._move(
            "T-20261129-000000005.txt",
            "STATUS:        ACTIONABLE (seit 2026-08-27)", newline="\r\n")
        raw = target.read_bytes().decode("utf-8")
        today = date.today().isoformat()
        self.assertIn(f"STATUS:        SOLVED (seit {today})\r\nPRIORITAET", raw)
        self.assertNotIn("\r\r", raw)

    def test_same_folder_rename_never_changes_status(self):
        """claim / release / mark paths stay in their folder: no cluster change, no rewrite."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            folder = base / "ACTIONABLE"
            folder.mkdir()
            status = "STATUS:        INBOX (seit 2026-08-27)"  # drifted, but the folder is unchanged
            source = folder / "T-20261129-000000006.txt"
            expected = _ticket_text("T-20261129-000000006", status).encode("utf-8")
            source.write_bytes(expected)
            claimed = ticket_mover.move_ticket(
                source, folder, new_name="T-20261129-000000006.HOST-A.txt")
            self.assertEqual(claimed.read_bytes(), expected)
            freed = ticket_mover.release_claim(claimed)
            self.assertEqual(freed.read_bytes(), expected)

    def test_foreign_write_during_move_is_never_overwritten(self):
        """The source is never modified by the STATUS rewrite, so a foreign
        edit mid-move survives untouched and no half-written target remains."""
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20261129-000000007.txt"
            source.parent.mkdir()
            source.write_bytes(_ticket_text(
                "T-20261129-000000007", "STATUS:        ACTIONABLE (seit 2026-08-27)").encode())
            foreign = b"FOREIGN WRITER WAS HERE\n"
            real_fsync = os.fsync

            def meddling_fsync(fd):
                real_fsync(fd)
                source.write_bytes(foreign)

            with mock.patch.object(os, "fsync", meddling_fsync):
                with self.assertRaisesRegex(RuntimeError, "source changed during move"):
                    ticket_mover.move_ticket(source, base / "SOLVED")
            self.assertEqual(source.read_bytes(), foreign)
            self.assertFalse((base / "SOLVED" / source.name).exists())

    def test_occupied_target_survives_and_source_is_unchanged(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "ACTIONABLE" / "T-20261129-000000008.txt"
            source.parent.mkdir()
            original = _ticket_text(
                "T-20261129-000000008", "STATUS:        ACTIONABLE (seit 2026-08-27)").encode()
            source.write_bytes(original)
            occupied = base / "SOLVED" / source.name
            occupied.parent.mkdir()
            occupied.write_bytes(b"EXISTING\n")
            with self.assertRaises(ticket_mover.TicketCollisionError):
                ticket_mover.move_ticket(source, base / "SOLVED")
            self.assertEqual(occupied.read_bytes(), b"EXISTING\n")
            self.assertEqual(source.read_bytes(), original)

    def test_duplicate_id_in_queued_refuses_without_mutation(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            original = _ticket_text(
                "T-20261129-000000009", "STATUS:        ACTIONABLE (seit 2026-08-27)").encode()
            source = base / "ACTIONABLE" / "T-20261129-000000009.txt"
            source.parent.mkdir()
            source.write_bytes(original)
            twin = base / "SOLVED" / "T-20261129-000000009_dup.txt"
            twin.parent.mkdir()
            twin.write_bytes(b"TWIN\n")
            with self.assertRaises(ticket_mover.DuplicateTicketIdError):
                ticket_mover.move_ticket(source, base / "QUEUED")
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(twin.read_bytes(), b"TWIN\n")
            self.assertFalse((base / "QUEUED").exists())


class TestReleaseSessionRefusalHint(unittest.TestCase):
    def test_duplicate_id_refusal_prints_repair_hint_and_mutates_nothing(self):
        with QueueTemporaryDirectory() as tmp:
            base = Path(tmp)
            claimed = base / "QUEUED" / "T-20261129-000000010.HOST-A.txt"
            claimed.parent.mkdir()
            claimed.write_bytes(b"CLAIMED\n")
            twin = base / "SOLVED" / "T-20261129-000000010.txt"
            twin.parent.mkdir()
            twin.write_bytes(b"TWIN\n")
            out = StringIO()
            with redirect_stdout(out):
                rc = ticket_mover._cli(["--release-session", "--host", "HOST-A",
                                        "--tickets-dir", str(base), "--include-queued"])
            text = out.getvalue()
            self.assertEqual(rc, 1)
            self.assertIn("REFUSED:", text)
            self.assertIn("HINT:", text)
            self.assertIn("Nothing was changed", text)
            self.assertEqual(claimed.read_bytes(), b"CLAIMED\n")
            self.assertEqual(twin.read_bytes(), b"TWIN\n")

    def test_unrelated_refusal_has_no_hint(self):
        self.assertIsNone(ticket_mover.release_refusal_hint("permission denied"))


if __name__ == "__main__":
    unittest.main()

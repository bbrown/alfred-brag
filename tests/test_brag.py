import csv
import json
import random
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # keep __pycache__ out of workflow/, which ships
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "workflow"))
import brag

TODAY = date(2026, 12, 27)
CATEGORIES = brag.parse_categories("delivery, collaboration, design, company, learning, outside")


def stored(typed, today=TODAY, categories=CATEGORIES):
    day, category, text = brag.parse_input(typed, today, categories)
    return brag.format_entry(day, category or categories[0], text)


class Parsing(unittest.TestCase):
    def test_stored_line(self):
        for typed, line in [
            ("read the Raft paper +storage", "- 2026-12-27 [delivery] read the Raft paper +storage"),
            ("yesterday: demoed search", "- 2026-12-26 [delivery] demoed search"),
            ("fri: demoed search", "- 2026-12-25 [delivery] demoed search"),
            ("sun: demoed search", "- 2026-12-20 [delivery] demoed search"),
            ("12/18 learn: finished the Go course", "- 2026-12-18 [learning] finished the Go course"),
            ("learn 12/18: finished the Go course", "- 2026-12-18 [learning] finished the Go course"),
            ("2026-11-03: ran the launch review", "- 2026-11-03 [delivery] ran the launch review"),
            ("Q3 goals: all four done", "- 2026-12-27 [delivery] Q3 goals: all four done"),
            ("10:30 standup now runs async", "- 2026-12-27 [delivery] 10:30 standup now runs async"),
            ("9/10 customers renewed", "- 2026-12-27 [delivery] 9/10 customers renewed"),
            ("co: shipped it", "- 2026-12-27 [delivery] co: shipped it"),
            ("cut costs +40%, closed #1234 for sam@example.com",
             "- 2026-12-27 [delivery] cut costs +40%, closed #1234 for sam@example.com"),
            ("fixed login =>", "- 2026-12-27 [delivery] fixed login =>"),
            # Beyond the brief's table
            ("FRIDAY Collab: paired", "- 2026-12-25 [collaboration] paired"),
            ("today: a", "- 2026-12-27 [delivery] a"),
            ("12/28: a", "- 2025-12-28 [delivery] a"),
            ("2/29: a", "- 2024-02-29 [delivery] a"),
            ("fri mon: a", "- 2026-12-27 [delivery] fri mon: a"),
            ("learn design: a", "- 2026-12-27 [delivery] learn design: a"),
            ("2/30: a", "- 2026-12-27 [delivery] 2/30: a"),
            ("  two\n lines\tcafe\u0301 ", "- 2026-12-27 [delivery] two lines caf\u00e9"),
        ]:
            with self.subTest(typed):
                self.assertEqual(stored(typed), line)

    def test_rejected(self):
        for typed, message in [
            ("yesterday:", "what you did"),
            ("2027-03-01: launched", "future"),
            ("+checkout #performance", "what you did"),
            ("=> page loads in 1.5s", "what you did"),
            ("", "what you did"),
        ]:
            with self.subTest(typed), self.assertRaisesRegex(brag.BragError, message):
                stored(typed)

    def test_old_year(self):
        self.assertEqual(stored("12/30: closed the migration", date(2027, 1, 2)),
                         "- 2026-12-30 [delivery] closed the migration")

    def test_categories(self):
        self.assertEqual(brag.parse_categories(" Open Source, delivery,, Delivery"),
                         ["open-source", "delivery"])
        self.assertEqual(brag.parse_category("ops", ["ops", "ops-team"]), "ops")
        self.assertIsNone(brag.parse_category("des", ["design", "desk"]))
        for bad in ("", " , ", "r&d"):
            with self.subTest(bad), self.assertRaises(brag.BragError):
                brag.parse_categories(bad)


class Reading(unittest.TestCase):
    def test_fields(self):
        for body, expected in [
            ("cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance",
             dict(text="cached tax lookups with @dana", impact="page loads in 1.5s, was 4s",
                  projects=["checkout"], tags=["performance"], people=["dana"])),
            ("shipped (+checkout) => fewer support tickets",
             dict(text="shipped (+checkout)", impact="fewer support tickets", projects=["checkout"])),
            ("wrote it up: https://example.com/doc#impact #writing",
             dict(text="wrote it up: https://example.com/doc#impact", tags=["writing"],
                  links=["https://example.com/doc#impact"])),
            ("read https://example.com/Go_(game) (and https://example.com/a).",
             dict(text="read https://example.com/Go_(game) (and https://example.com/a).",
                  links=["https://example.com/Go_(game)", "https://example.com/a"])),
            ("mentored @dana's team", dict(text="mentored @dana's team", people=["dana"])),
            ("cut costs +40%, closed #1234 for sam@example.com",
             dict(text="cut costs +40%, closed #1234 for sam@example.com")),
            ("fixed login =>", dict(text="fixed login")),
            ("sped up +Api +api #Go @Dana => faster #go",
             dict(text="sped up +Api +api #Go @Dana", impact="faster",
                  projects=["api"], tags=["go"], people=["dana"])),
        ]:
            line = f"- 2026-12-27 [Delivery] {body}"
            blank = dict(impact="", projects=[], tags=[], people=[], links=[])
            with self.subTest(body):
                self.assertEqual(brag.read_entry(line), {
                    **blank, "date": "2026-12-27", "category": "delivery", "raw": line, **expected})

    def test_note(self):
        good = "- 2026-12-01 [delivery] shipped"
        bad = ["- 2026-02-30 [delivery] impossible date", "* 2026-12-20 [delivery] star bullet",
               "- 2026-12-20 +checkout forgot the category", "-2026-12-20 [delivery] no space",
               "- 2026-12-2 [delivery] short day",
               "- 12/20 [delivery] slashes", "- 2026/12/20 [delivery] slashes"]
        other = ["# Brag 2026", "", "- a plain bullet", "- 9/10 customers renewed", "2026-12-20 a date", "`- YYYY-MM-DD [category] x`"]
        entries, unreadable = brag.read_note("\r\n".join([*other, good, *bad]) + "\r\n")
        self.assertEqual([entry["raw"] for entry in entries], [good])
        self.assertEqual(unreadable, list(enumerate(bad, len(other) + 2)))


class Stats(unittest.TestCase):
    def test_periods(self):
        for typed, start, end in [
            ("", "2026-01-01", "2026-12-27"),
            ("2026", "2026-01-01", "2026-12-31"),
            ("2026-07-01", "2026-07-01", "2026-12-27"),
            ("2026-07-01 2027-06-30", "2026-07-01", "2027-06-30"),
        ]:
            with self.subTest(typed):
                self.assertEqual([day.isoformat() for day in brag.parse_period(typed, TODAY)], [start, end])
        for typed, message in [("2026-07-01 2026-06-30", "before"), ("2027-01-01", "before"),
                               ("2026-02-30", "YYYY-MM-DD"), ("202", "YYYY-MM-DD"), ("0000", "YYYY-MM-DD"),
                               ("2026 2027", "YYYY-MM-DD"), ("a b c", "YYYY-MM-DD")]:
            with self.subTest(typed), self.assertRaisesRegex(brag.BragError, message):
                brag.parse_period(typed, TODAY)

    def test_summary(self):
        entries, _ = brag.read_note(
            "- 2026-10-09 [design] wrote the caching proposal +checkout https://example.com/rfc-12\n"
            "- 2026-12-18 [learning] finished the Go course #go\n"
            "- 2026-12-27 [delivery] cached tax lookups => page loads in 1.5s +checkout #performance\n")
        typo = "- 2026-12-20 +checkout forgot the category"
        summary = brag.summarize(entries, [("Brag 2026", 14, typo)], date(2026, 10, 1), TODAY)
        self.assertEqual(summary, """\
# Brags 2026-10-01 to 2026-12-27

3 entries, 1 with impact

## By category
- delivery: 1
- design: 1
- learning: 1

## By project
- checkout: 2

## By tag
- go: 1
- performance: 1

## By month
- 2026-10: 1
- 2026-11: 0
- 2026-12: 2

## No impact yet
- 2026-10-09 [design] wrote the caching proposal +checkout https://example.com/rfc-12
- 2026-12-18 [learning] finished the Go course #go

## Couldn't read
- Brag 2026, line 14: `- 2026-12-20 +checkout forgot the category`
""")
        self.assertIn("- 2026-12: 0\n- 2027-01: 0", brag.summarize([], [], date(2026, 12, 1), date(2027, 1, 1)))


class RoundTrip(unittest.TestCase):
    def test_random_input(self):
        rng = random.Random(1)
        pieces = list("abzAZ019 .,:;!?()[]{}<>=+#@$%&*/\\|~^_-\"'`’“é\u0301ß漢") + [
            "🎉", "👩‍💻", "\n", "\r\n", "\t", "\x0b", "\x1c", "\x85", "\u00a0", "\u2028", " => ", " +proj",
            " #tag", " @dana", "fri: ", "learn: ", "12/18 design: ", "$HOME", "- 2026-01-01 [x] "]
        accepted = 0
        for _ in range(5000):
            typed = "".join(rng.choices(pieces, k=rng.randint(0, 30)))
            try:
                day, category, text = brag.parse_input(typed, TODAY, CATEGORIES)
            except brag.BragError:
                continue
            accepted += 1
            category = category or CATEGORIES[0]
            line = brag.format_entry(day, category, text)
            with self.subTest(typed):
                self.assertEqual(len(line.splitlines()), 1)
                self.assertEqual(text, " ".join(unicodedata.normalize("NFC", text).split()))
                self.assertTrue(" ".join(unicodedata.normalize("NFC", typed).split()).endswith(text))
                entries, unreadable = brag.read_note(f"# Brag\n\n{line}\n")
                self.assertEqual((len(entries), unreadable), (1, []))
                self.assertEqual((entries[0]["date"], entries[0]["category"], entries[0]["raw"]),
                                 (day.isoformat(), category, line))
                self.assertEqual(brag.ENTRY.match(entries[0]["raw"])[3], text)
        self.assertGreater(accepted, 3000)


A = "- 2026-12-27 [delivery] shipped the first thing"
B = "- 2026-12-27 [design] wrote “quotes”, `ticks`, $HOME, é and 🎉"


def save_from_process(folder, line):
    brag.Store(Path(folder, "notes"), Path(folder, "data")).save(line)


class Storage(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.notes = self.folder / "notes"
        self.notes.mkdir()
        self.store = brag.Store(self.notes, self.folder / "data")
        self.note = self.notes / "Brag 2026.md"
        self.template = brag.TEMPLATE.read_text(encoding="utf-8").replace("{year}", "2026")

    def tearDown(self):
        for path in self.notes.iterdir():
            self.assertRegex(path.name, r"^Brag \d{4}\.md$")

    def content(self):
        return self.note.read_bytes().decode("utf-8")

    def write(self, content):
        self.note.write_bytes(content.encode("utf-8"))

    def missing(self):
        return [record["line"] for record in self.store.missing()]

    def test_new_note(self):
        self.assertTrue(self.template.startswith("# Brag 2026\n") and self.template.endswith("## Log\n\n"))
        self.assertEqual(self.store.save(A), "Saved to Brag 2026")
        self.store.save(B)
        self.assertEqual(self.content(), f"{self.template}{A}\n{B}\n")
        self.store.save("- 2027-01-01 [delivery] new year")
        self.assertTrue((self.notes / "Brag 2027.md").exists())

    def test_invalid_entries_are_not_saved(self):
        for line in ("hello", "- 2026-02-30 [delivery] a", f"{A}\n{B}"):
            with self.subTest(line), self.assertRaises(brag.BragError):
                self.store.save(line)
        self.assertEqual(list(self.notes.iterdir()), [])

    def test_line_endings(self):
        for before, after in [("no newline", "no newline\n"), ("windows\r\n", "windows\r\n"), ("", "")]:
            with self.subTest(before):
                self.write(before)
                self.store.save(A)
                self.assertEqual(self.content(), f"{after}{A}\n")
                self.store.undo(A)
                self.assertEqual(self.content(), after)

    def test_windows_entry_is_present_and_undoable(self):
        self.store.save(A)
        self.write(f"top\r\n{A}\r\nbelow\r\n")
        self.assertEqual(self.missing(), [])
        self.store.undo(A)
        self.assertEqual(self.content(), "top\r\nbelow\r\n")

    def test_same_file_and_attributes(self):
        self.write("x\n")
        subprocess.run(["xattr", "-w", "local.brag.test", "kept", str(self.note)], check=True)
        inode = self.note.stat().st_ino
        for step in (self.store.save, self.store.undo):
            step(A)
            self.assertEqual(self.note.stat().st_ino, inode)
            value = subprocess.run(["xattr", "-p", "local.brag.test", str(self.note)],
                                   check=True, capture_output=True, text=True).stdout
            self.assertEqual(value.strip(), "kept")

    def test_undo(self):
        self.store.save(A)
        self.store.save(A)
        self.write(self.content() + "typed below é\n")
        self.store.undo(A)
        self.assertEqual(self.content(), f"{self.template}{A}\ntyped below é\n")
        self.assertIsNone(self.store.undoable())
        with self.assertRaises(brag.BragError):
            self.store.undo(A)
        self.assertEqual(self.content(), f"{self.template}{A}\ntyped below é\n")
        self.assertEqual(self.missing(), [])

    def test_undo_only_the_entry_shown(self):
        self.store.save(A)
        self.store.save(B)
        with self.assertRaises(brag.BragError):
            self.store.undo(A)
        self.assertIn(A, self.content())

    def test_overwritten_note(self):
        self.store.save(A)
        older = self.content()
        self.store.save(B)
        self.write(older)
        self.assertEqual(self.missing(), [B])
        self.assertIsNone(self.store.undoable())
        self.assertIn("An earlier entry is missing. Type brag to restore it.",
                      self.store.save("- 2026-12-27 [company] another"))
        self.store.restore(B)
        with self.assertRaises(brag.BragError):
            self.store.restore(B)
        self.assertEqual(self.content().count(B), 1)
        self.store.undo(B)
        self.assertNotIn(B, self.content())
        self.assertEqual(self.missing(), [])

    def test_undo_after_restoring_a_duplicate(self):
        self.store.save(A)
        self.store.save(A)
        self.write("")
        self.store.restore(A)
        self.store.undo(A)
        self.assertEqual(self.missing(), [])

    def test_undo_after_a_failed_save_and_a_retry(self):
        self.write("x\n")
        self.note.chmod(0o444)
        with self.assertRaises(PermissionError):
            self.store.save(A)
        self.note.chmod(0o644)
        self.store.save(A)
        self.store.undo(A)
        self.assertEqual(self.missing(), [])

    def test_undoing_one_copy_keeps_the_other_restorable(self):
        self.store.save(A)
        self.store.save(A)
        self.store.undo(A)
        self.write("")
        self.assertEqual(self.missing(), [A])

    def test_period_finds_notes_as_macos_does(self):
        store = brag.Store(self.folder / "other", self.folder / "data", name="Caf\u00e9")
        store.notes_dir.mkdir()
        (store.notes_dir / "cafe\u0301 2026.MD").write_text(A + "\n", encoding="utf-8")
        entries, _ = store.read_period(date(2026, 1, 1), TODAY)
        self.assertEqual([entry["raw"] for entry in entries], [A])

    def test_edited_entry(self):
        self.store.save(A)
        self.write(self.content().replace(A, A + " => faster +checkout"))
        self.assertEqual(self.missing(), [])
        self.assertIsNone(self.store.undoable())

    def test_similar_entry_saved_separately_is_not_an_edit(self):
        first = "- 2026-12-27 [delivery] reviewed the checkout proposal"
        second = "- 2026-12-27 [delivery] reviewed the checkout tests"
        self.store.save(first)
        older = self.content()
        self.store.save(second)
        self.write(older)
        self.assertEqual(self.missing(), [second])

    def test_restore_window_and_damaged_journal(self):
        now = datetime.now(timezone.utc)
        self.store.data_dir.mkdir()
        self.store.journal.write_text("".join(
            json.dumps({"time": (now - timedelta(hours=hours)).isoformat(), "action": "save",
                        "note": "Brag 2026", "line": line}) + "\n"
            for hours, line in [(25, A), (23, B)]) + '{"time": "cut sho', encoding="utf-8")
        self.assertEqual(self.missing(), [B])
        self.store.restore(B)
        self.assertEqual(self.store.undoable()["line"], B)

    def test_failed_save_can_be_restored(self):
        self.write("x\n")
        self.note.chmod(0o444)
        with self.assertRaises(PermissionError):
            self.store.save(A)
        self.note.chmod(0o644)
        self.assertEqual(self.content(), "x\n")
        self.store.restore(A)
        self.assertEqual(self.content(), f"x\n{A}\n")

    def test_parallel_saves(self):
        lines = [f"- 2026-12-27 [delivery] entry {number} é🎉" for number in range(200)]
        with ProcessPoolExecutor(16) as pool:
            list(pool.map(save_from_process, [str(self.folder)] * 200, lines))
        content = self.content()
        self.assertTrue(content.startswith(self.template))
        self.assertEqual(sorted(content[len(self.template):].splitlines()), sorted(lines))
        self.assertEqual(len(self.store.records()), 200)


class Alfred(unittest.TestCase):
    """Runs the script as Alfred does, with stand-ins for the commands that reach the desktop."""

    LINE = ("- 2026-12-27 [delivery] cached tax lookups with @dana"
            " => page loads in 1.5s, was 4s +checkout #performance")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.notes = self.folder / "notes"
        self.notes.mkdir()
        self.note = self.notes / "Brag 2026.md"
        commands = self.folder / "bin"
        commands.mkdir()
        for name, script in [("pbcopy", 'cat > "$OUT/pbcopy"'), ("osascript", 'printf %s "$4" > "$OUT/osascript"'),
                             ("open", 'printf %s "$*" > "$OUT/open"')]:
            (commands / name).write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
            (commands / name).chmod(0o755)
        self.env = {"PATH": f"{commands}:/usr/bin:/bin", "OUT": str(self.folder), "BRAG_TODAY": "2026-12-27",
                    "notes_dir": str(self.notes), "alfred_workflow_data": str(self.folder / "data")}

    def run_brag(self, *args, **env):
        return subprocess.run([sys.executable, brag.__file__, *args], env={**self.env, **env},
                              capture_output=True, encoding="utf-8")

    def rows(self, typed, command="filter", **env):
        result = self.run_brag(command, typed, **env)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return json.loads(result.stdout)["items"]

    def called(self, name):
        path = self.folder / name
        return path.read_text(encoding="utf-8") if path.exists() else None

    def test_entry_rows(self):
        self.note.touch()
        typed = self.LINE.split("] ")[1]
        rows = self.rows(typed)
        self.assertEqual([row["title"] for row in rows],
                         ["Delivery", "Collaboration", "Design", "Company", "Learning", "Outside"])
        self.assertEqual(rows[0], {
            "title": "Delivery",
            "subtitle": "Sun Dec 27 · Brag 2026 · impact: page loads in 1.5s, was 4s · +checkout #performance @dana",
            "arg": self.LINE,
            "variables": {"action": "save"},
            "mods": {"cmd": {"subtitle": "Save, then open Brag 2026 in nvALT", "arg": self.LINE,
                             "variables": {"action": "save", "open": "1"}}}})
        self.assertEqual([row["title"] for row in self.rows("learn: Go")], ["Learning"])
        self.assertEqual(self.rows("a", BRAG_TODAY="2027-01-02")[0]["subtitle"],
                         "Sat Jan 2 · new note: Brag 2027 · no impact yet, add => and what changed")

    def test_messages(self):
        for typed, env, message in [("2027-03-01: a", {}, "future"), ("+a", {}, "what you did"),
                                    ("a", {"notes_dir": "/nowhere"}, "doesn't exist: /nowhere"),
                                    ("", {"notes_dir": ""}, "Choose your notes folder"),
                                    ("a", {"note_name": "Work/Brag"}, "can't contain a slash"),
                                    ("a", {"categories": "r&d"}, "r&d")]:
            with self.subTest(typed, **env):
                [row] = self.rows(typed, **env)
                self.assertIs(row["valid"], False)
                self.assertIn(message, row["title"])

    def test_prefix_alone_is_completed_not_saved(self):
        config = {"categories": "delivery, work"}
        for typed, completions in [
            ("today", ["2026-12-27 delivery: ", "2026-12-27 work: "]),
            ("fri:", ["2026-12-25 delivery: ", "2026-12-25 work: "]),
            ("work", ["work: "]),
            ("Work yesterday", ["2026-12-26 work: "]),
        ]:
            with self.subTest(typed):
                rows = self.rows(typed, **config)
                self.assertEqual([row["autocomplete"] for row in rows], completions)
                self.assertTrue(all(row["valid"] is False and "arg" not in row for row in rows))
        [row] = self.rows("2026-12-26 work: ", **config)
        self.assertEqual((row["title"], row["subtitle"], row["valid"]),
                         ("Type what you did", "Sat Dec 26 · Work", False))
        [row] = self.rows("2026-12-26 work: shipped it", **config)
        self.assertEqual(row["arg"], "- 2026-12-26 [work] shipped it")
        self.assertIn("future", self.rows("2027-03-01", **config)[0]["title"])

    def test_configuration(self):
        row = self.rows("a", note_ext=".txt", note_name="Wins", categories="Open Source")[0]
        self.assertEqual(row["title"], "Open-source")
        self.run_brag("act", row["arg"], action="save", note_ext=".txt", note_name="Wins")
        self.assertIn("[open-source] a\n", (self.notes / "Wins 2026.txt").read_text(encoding="utf-8"))

    def test_save_undo_restore(self):
        self.assertEqual([row["title"] for row in self.rows("")], ["What to type"])
        line = self.rows("wrote \"it's\" `x` $HOME é 🎉")[0]["arg"]
        self.assertEqual(self.run_brag("act", line, action="save").stdout, "Saved to Brag 2026\n")
        saved = self.note.read_text(encoding="utf-8")
        self.assertTrue(saved.endswith("[delivery] wrote \"it's\" `x` $HOME é 🎉\n"))
        rows = self.rows("")
        self.assertEqual([row["title"] for row in rows], ["Open Brag 2026", "Undo last entry", "What to type"])
        self.note.write_text("", encoding="utf-8")
        row = self.rows("")[1]
        self.assertEqual((row["title"], row["arg"]), ("Restore missing entry", line))
        self.run_brag("act", line, action="restore")
        self.assertEqual(self.note.read_text(encoding="utf-8"), line + "\n")
        self.run_brag("act", line, action="undo")
        self.assertEqual(self.note.read_text(encoding="utf-8"), "")
        self.assertIsNone(self.called("osascript"))

    def test_open(self):
        started = time.time()
        self.run_brag("act", self.LINE, action="save", open="1")
        self.assertGreater(time.time() - started, 1.9)  # the note is new
        self.assertEqual(self.called("open"), "nvalt://find/Brag%202026/")
        (self.folder / "open").unlink()
        self.assertEqual(self.run_brag("act", "Brag 2026", action="open").stdout, "")
        self.assertEqual(self.called("open"), "nvalt://find/Brag%202026/")

    def test_stats(self):
        (self.folder / "Downloads").mkdir()
        self.env["HOME"] = str(self.folder)
        self.note.write_text(
            "* 2026-12-20 [delivery] star\n- 2026-12-27 [Delivery] café => +40% speed @dana @lee +api\n"
            "- 2026-11-03 [design] =SUM(1) \"quoted\", with comma\n", encoding="utf-8")
        (self.notes / "Brag 2025.md").write_text(
            "- 2026-01-05 [learning] in the wrong note\n- 2025-12-31 [learning] too old\n"
            "* 2025-12-20 [learning] old typo\n", encoding="utf-8")
        for private in ("Private.md", "Brag 2026 draft.md", "My Brag 2026.md"):
            (self.notes / private).write_text("- 2026-06-01 [delivery] private\n", encoding="utf-8")

        rows = self.rows("", "stats")
        self.assertEqual([(row["title"], row["variables"]["action"]) for row in rows],
                         [("Copy summary", "summary"), ("Export CSV", "csv"), ("Export JSON", "json")])
        self.assertEqual({row["arg"] for row in rows}, {"2026-01-01 2026-12-27"})
        self.assertIn("3 entries", rows[0]["subtitle"])
        self.assertIn("couldn't read 1", rows[0]["subtitle"])
        self.assertIs(self.rows("2026-07-01 2026-06-01", "stats")[0]["valid"], False)

        period = rows[0]["arg"]
        self.assertEqual(self.run_brag("act", period, action="summary").stdout,
                         "Copied the summary of 3 entries\n")
        self.assertIn("- Brag 2026, line 1: `* 2026-12-20 [delivery] star`", self.called("pbcopy"))

        name = "brags-2026-01-01-to-2026-12-27"
        for _ in range(2):
            self.run_brag("act", period, action="csv")
        self.assertEqual(self.called("open"), f"-R {self.folder}/Downloads/{name}-2.csv")
        data = (self.folder / "Downloads" / f"{name}.csv").read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(list(csv.reader(data.decode("utf-8-sig").splitlines())), [
            ["date", "category", "text", "impact", "projects", "tags", "people", "links", "note"],
            ["2026-01-05", "learning", "in the wrong note", "", "", "", "", "", "Brag 2025"],
            ["2026-11-03", "design", "'=SUM(1) \"quoted\", with comma", "", "", "", "", "", "Brag 2026"],
            ["2026-12-27", "delivery", "café", "'+40% speed @dana @lee", "api", "", "dana; lee", "", "Brag 2026"]])

        self.run_brag("act", period, action="json")
        entries = json.loads((self.folder / "Downloads" / f"{name}.json").read_text(encoding="utf-8"))
        self.assertEqual(entries[2], {
            "date": "2026-12-27", "category": "delivery", "text": "café", "impact": "+40% speed @dana @lee",
            "projects": ["api"], "tags": [], "people": ["dana", "lee"], "links": [],
            "raw": "- 2026-12-27 [Delivery] café => +40% speed @dana @lee +api", "note": "Brag 2026"})

    def test_failure_shows_an_alert(self):
        self.note.touch()
        self.note.chmod(0o444)
        line = "- 2026-12-27 [delivery] \"quoted\" é 🎉"
        result = self.run_brag("act", line, action="save")
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.called("pbcopy"), line)
        self.assertIn("Permission denied", self.called("osascript"))
        self.assertIn("on the clipboard", self.called("osascript"))

    def test_failure_to_open_says_the_entry_was_saved(self):
        self.note.touch()
        (self.folder / "bin" / "open").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        self.run_brag("act", self.LINE, action="save", open="1")
        self.assertEqual(self.note.read_text(encoding="utf-8"), self.LINE + "\n")
        self.assertEqual(self.called("osascript"), "The entry was saved. Couldn't open Brag 2026 in nvALT")
        self.assertIsNone(self.called("pbcopy"))


if __name__ == "__main__":
    unittest.main()

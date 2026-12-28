"""Keep a brag document in nvALT, from Alfred."""
import csv
import fcntl
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

# --- Parsing and reading: pure functions, today's date is an argument ---

ENTRY = re.compile(r"^- (\d{4}-\d{2}-\d{2}) \[([A-Za-z0-9-]+)\] (\S.*)$")
IMPACT = re.compile(r"(?:^|\s)=>(?:\s|$)")
MARKER = re.compile(r"(?<![^\s(])([+#@])([^\W\d_][\w-]*)")
LINK = re.compile(r"https?://(?:\([^\s()]*\)|[^\s()])*(?:\([^\s()]*\)|[^\s.,;:!?()\]])")
TRAILING_MARKERS = re.compile(r"(?:(?:^|\s+)[+#][^\W\d_][\w-]*)+$")
# Looser than ENTRY on purpose: catches hand-typed lines that were probably meant as entries.
NEAR_ENTRY = re.compile(r"^\s*[-*+•]\s*(?:\d{4}-\d{1,2}-\d{1,2}(?!\d)|\d{1,4}/[\d/]+\s*\[)")

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class BragError(Exception):
    """Something the user has to know about. The message is shown to them."""


def parse_categories(setting):
    names = ["-".join(name.lower().split()) for name in setting.split(",")]
    names = list(dict.fromkeys(name for name in names if name))
    if not names:
        raise BragError("Add at least one category in the workflow's configuration")
    for name in names:
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise BragError(f"Category “{name}” can only use the letters a-z, digits and hyphens")
    return names


def parse_date_word(word, today):
    """Return the date a word stands for, or None if it isn't a date word."""
    word = word.lower()
    if word == "today":
        return today
    if word == "yesterday":
        return today - timedelta(days=1)
    for number, name in enumerate(WEEKDAYS):
        if word in (name, name[:3]):
            return today - timedelta(days=(today.weekday() - number - 1) % 7 + 1)
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", word):
        try:
            return date.fromisoformat(word)
        except ValueError:
            return None
    if re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}", word):
        month, day = map(int, word.split("/"))
        # Leap days can be up to eight years apart.
        for year in range(today.year, today.year - 9, -1):
            try:
                found = date(year, month, day)
            except ValueError:
                continue
            if found <= today:
                return found
    return None


def parse_category(word, categories):
    word = word.lower()
    if word in categories:
        return word
    matches = [name for name in categories if name.startswith(word)]
    return matches[0] if len(word) >= 3 and len(matches) == 1 else None


def parse_prefix(prefix, today, categories):
    """Return (date, category), either of them None, or None if this isn't a prefix."""
    words = prefix.split()
    if not 1 <= len(words) <= 2:
        return None
    day = category = None
    for word in words:
        found_day = parse_date_word(word, today)
        found_category = None if found_day else parse_category(word, categories)
        if found_day and day is None:
            day = found_day
        elif found_category and category is None:
            category = found_category
        else:
            return None
    return day, category


def parse_input(typed, today, categories):
    """Return (date, category, text). The category is None if none was named."""
    text = " ".join(unicodedata.normalize("NFC", typed).split())
    day = category = None
    prefix, colon, rest = text.partition(":")
    found = parse_prefix(prefix, today, categories) if colon else None
    if found:
        day, category = found
        text = rest.strip()
    day = day or today
    if day > today:
        raise BragError(f"{day} is in the future")
    if not MARKER.sub("", IMPACT.split(text, maxsplit=1)[0]).strip():
        raise BragError("Type what you did")
    return day, category, text


def format_entry(day, category, text):
    return f"- {day.isoformat()} [{category}] {text}"


def read_entry(line):
    """Return an entry's fields, or None if the line isn't an entry."""
    line = line.rstrip("\r\n")
    match = ENTRY.match(line)
    if not match:
        return None
    try:
        date.fromisoformat(match[1])
    except ValueError:
        return None
    body = match[3]
    text, *impact = IMPACT.split(body, maxsplit=1)
    markers = {"+": [], "#": [], "@": []}
    for sign, name in MARKER.findall(body):
        if name.lower() not in markers[sign]:
            markers[sign].append(name.lower())
    return {
        "date": match[1],
        "category": match[2].lower(),
        "text": TRAILING_MARKERS.sub("", text.strip()),
        "impact": TRAILING_MARKERS.sub("", impact[0].strip()) if impact else "",
        "projects": markers["+"],
        "tags": markers["#"],
        "people": markers["@"],
        "links": LINK.findall(body),
        "raw": line,
    }


def read_note(content):
    """Return (entries, unreadable), where unreadable lists (line number, line) of likely typos."""
    entries, unreadable = [], []
    # Not splitlines(): it also splits on characters that can appear inside a line.
    for number, line in enumerate(content.split("\n"), 1):
        line = line.rstrip("\r")
        entry = read_entry(line)
        if entry:
            entries.append(entry)
        elif NEAR_ENTRY.match(line):
            unreadable.append((number, line))
    return entries, unreadable


def parse_period(typed, today):
    """Return the first and last date of the period."""
    words = typed.split()
    try:
        if not words:
            start, end = date(today.year, 1, 1), today
        elif len(words) == 1 and re.fullmatch(r"[0-9]{4}", words[0]):
            start, end = date(int(words[0]), 1, 1), date(int(words[0]), 12, 31)
        elif len(words) <= 2 and all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", word) for word in words):
            start, *rest = map(date.fromisoformat, words)
            end = rest[0] if rest else today
        else:
            raise ValueError
    except ValueError:
        raise BragError("Type a year, a start date, or a start and end date (YYYY-MM-DD)") from None
    if end < start:
        raise BragError(f"The end date, {end}, is before the start date, {start}")
    return start, end


def count_entries(entries):
    return f"{len(entries)} {'entry' if len(entries) == 1 else 'entries'}"


def summarize(entries, unreadable, start, end):
    """Return the period's summary as Markdown. Sections with nothing in them are left out."""
    def ranked(values):
        return [f"- {name}: {count}"
                for name, count in sorted(Counter(values).items(), key=lambda item: (-item[1], item[0]))]

    months = Counter(entry["date"][:7] for entry in entries)
    all_months = [f"{number // 12:04}-{number % 12 + 1:02}"
                  for number in range(start.year * 12 + start.month - 1, end.year * 12 + end.month)]
    with_impact = sum(bool(entry["impact"]) for entry in entries)
    parts = [f"# Brags {start} to {end}", f"{count_entries(entries)}, {with_impact} with impact"]
    for heading, lines in [
        ("By category", ranked(entry["category"] for entry in entries)),
        ("By project", ranked(name for entry in entries for name in entry["projects"])),
        ("By tag", ranked(name for entry in entries for name in entry["tags"])),
        ("By month", [f"- {month}: {months[month]}" for month in all_months]),
        ("No impact yet", [entry["raw"] for entry in entries if not entry["impact"]]),
        ("Couldn't read", [f"- {note}, line {number}: `{line}`" for note, number, line in unreadable]),
    ]:
        if lines:
            parts.append("\n".join([f"## {heading}", *lines]))
    return "\n\n".join(parts) + "\n"


def to_csv(entries):
    fields = ["date", "category", "text", "impact", "projects", "tags", "people", "links", "note"]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(fields)
    for entry in entries:
        values = ["; ".join(value) if isinstance(value, list) else value
                  for value in map(entry.get, fields)]
        # A quote in front keeps spreadsheets from running the value as a formula.
        writer.writerow(["'" + value if value.startswith(("=", "+", "-", "@")) else value for value in values])
    return output.getvalue()


# --- Storage: the year's notes, and a journal that makes undo and restore possible ---

TEMPLATE = Path(__file__).with_name("template.md")


def append_line(path, line):
    """Append a line in a single write, first ending an unfinished last line."""
    data = (line + "\n").encode("utf-8")
    with open(path, "a+b", buffering=0) as file:
        if file.tell():
            file.seek(-1, 2)
            if file.read(1) != b"\n":
                data = b"\n" + data
        if file.write(data) != len(data):
            raise BragError(f"Only part of the line was written to {path.name}")


class Store:
    def __init__(self, notes_dir, data_dir, ext="md", name="Brag"):
        self.notes_dir = Path(notes_dir)
        self.data_dir = Path(data_dir)
        self.ext = ext
        self.name = name
        self.journal = self.data_dir / "journal.jsonl"

    def title(self, year):
        return f"{self.name} {year}"

    def path(self, title):
        return self.notes_dir / f"{title}.{self.ext}"

    @contextmanager
    def lock(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with open(self.data_dir / "lock", "w", encoding="utf-8") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield  # closing the file releases the lock

    def record(self, action, title, line, **extra):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record = {"time": now, "action": action, "note": title, "line": line, **extra}
        append_line(self.journal, json.dumps(record, ensure_ascii=False))

    def records(self):
        try:
            content = self.journal.read_bytes()
        except FileNotFoundError:
            return []
        records = []
        for line in content.split(b"\n"):
            try:
                records.append(json.loads(line))
            except ValueError:
                pass  # blank, or cut short by a crash
        return records

    def content(self, title):
        try:
            return self.path(title).read_bytes().decode("utf-8", "replace")
        except FileNotFoundError:
            return ""

    def lines(self, title):
        return [line.rstrip("\r") for line in self.content(title).split("\n")]

    def year_notes(self):
        """Yield the title and year of every year's note."""
        # macOS ignores case and how accents are stored in file names, so this does too.
        name = unicodedata.normalize("NFC", self.name)
        pattern = re.compile(rf"({re.escape(name)} ([0-9]{{4}}))\.{re.escape(self.ext)}", re.IGNORECASE)
        for file in sorted(os.listdir(self.notes_dir)):
            match = pattern.fullmatch(unicodedata.normalize("NFC", file))
            if match:
                yield match[1], int(match[2])

    def read_period(self, start, end):
        """Return (entries, unreadable) from every year's note, for the period.

        Unreadable lines may have no usable date, so those go by their note's year.
        """
        entries, unreadable = [], []
        for title, year in self.year_notes():
            found, typos = read_note(self.content(title))
            entries += [{**entry, "note": title} for entry in found
                        if start.isoformat() <= entry["date"] <= end.isoformat()]
            if start.year <= year <= end.year:
                unreadable += [(title, number, line) for number, line in typos]
        return sorted(entries, key=lambda entry: entry["date"]), unreadable

    def is_missing(self, title, line, saved_lines):
        """True if the entry is neither in its note nor there in an edited form.

        A line in saved_lines was saved as an entry of its own, so it isn't an edit of this one.
        """
        lines = self.lines(title)
        if line in lines:
            return False
        saved = read_entry(line)
        found = filter(None, (read_entry(other) for other in lines if other not in saved_lines))
        return not any(entry["date"] == saved["date"] and entry["text"].startswith(saved["text"][:20])
                       for entry in found)

    def undoable(self):
        """Return the record that undo would reverse, or None."""
        records = self.records()
        if records and records[-1]["action"] != "undo":
            last = records[-1]
            if last["line"] in self.lines(last["note"]):
                return last
        return None

    def missing(self):
        """Return the latest record of each entry from the last 24 hours that restore would add again."""
        latest = {}
        for record in self.records():
            key = record["note"], record["line"]
            if record["action"] != "undo":
                latest[key] = record
            elif not record.get("left"):  # other copies are still worth restoring
                latest.pop(key, None)
        saved_lines = {line for _, line in latest}
        since = datetime.now(timezone.utc) - timedelta(hours=24)
        return [record for key, record in latest.items()
                if datetime.fromisoformat(record["time"]) >= since
                and self.is_missing(*key, saved_lines)]

    def _add(self, action, title, line):
        self.record(action, title, line)  # first, so a failure from here on can be restored
        path = self.path(title)
        if not path.exists():
            template = TEMPLATE.read_text(encoding="utf-8")
            year = title.rsplit(" ", 1)[1]
            with open(path, "x", encoding="utf-8", newline="") as file:
                file.write(template.replace("{year}", year))
        append_line(path, line)
        if self.lines(title)[-2:] != [line, ""]:
            raise BragError(f"The entry isn't at the end of {title}")

    def save(self, line):
        entry = read_entry(line)
        if not entry:
            raise BragError("That isn't a valid entry")
        line, title = entry["raw"], self.title(entry["date"][:4])
        with self.lock():
            self._add("save", title, line)
            message = f"Saved to {title}"
            if self.missing():
                message += ". An earlier entry is missing. Type brag to restore it."
        return message

    def restore(self, line):
        with self.lock():
            record = next((r for r in self.missing() if r["line"] == line), None)
            if not record:
                raise BragError("That entry isn't missing any more")
            self._add("restore", record["note"], line)
        return f"Restored to {record['note']}"

    def undo(self, line):
        with self.lock():
            record = self.undoable()
            if not record or record["line"] != line:
                raise BragError("That entry can't be undone any more")
            title = record["note"]
            # In place: replacing the file would drop its creation date and Finder tags.
            with open(self.path(title), "r+b") as file:
                lines = file.read().split(b"\n")
                target = line.encode("utf-8")
                copies = [i for i, found in enumerate(lines) if found.rstrip(b"\r") == target]
                index = copies[-1]
                # Counted in the note, because the journal also has saves that failed.
                self.record("undo", title, line, left=len(copies) - 1)
                file.seek(sum(len(before) + 1 for before in lines[:index]))
                file.write(b"\n".join(lines[index + 1:]))
                file.truncate()
        return f"Removed from {title}"


# --- Alfred: rows, actions and configuration ---

PATTERN = "brag [when] [category]: what I did => impact +project #tag @person"
ALERT = """on run argv
    display alert (item 1 of argv) message (item 2 of argv) as critical
end run"""


def setting(name, default=""):
    return os.environ.get(name, "").strip() or default


def current_day():
    override = setting("BRAG_TODAY")
    return date.fromisoformat(override) if override else date.today()


def open_store():
    notes_dir = setting("notes_dir")
    if not notes_dir:
        raise BragError("Choose your notes folder in the workflow's configuration")
    if not Path(notes_dir).is_dir():
        raise BragError(f"The notes folder doesn't exist: {notes_dir}")
    data_dir = setting("alfred_workflow_data")
    if not data_dir:
        raise BragError("alfred_workflow_data isn't set")
    name = setting("note_name", "Brag")
    if "/" in name:
        raise BragError(f"The note name can't contain a slash: {name}")
    return Store(notes_dir, data_dir, setting("note_ext", "md").lstrip("."), name)


def message_row(title, subtitle=""):
    return {"title": title, "subtitle": subtitle, "valid": False}


def action_row(title, subtitle, action, arg):
    return {"title": title, "subtitle": subtitle, "arg": arg, "variables": {"action": action}}


def day_label(day):
    return f"{day:%a %b} {day.day}"


def prefix_rows(typed, today, categories):
    """Return rows for a date or category with no entry after it yet, or None if there's more.

    Return on these rows fills in the prefix, so the entry can be finished, instead of saving.
    """
    prefix, colon, rest = typed.partition(":")
    found = None if rest.strip() else parse_prefix(prefix, today, categories)
    if not found:
        return None
    day, category = found
    if day and day > today:
        raise BragError(f"{day} is in the future")
    label = day_label(day or today)
    if category and colon:
        return [message_row("Type what you did", f"{label} · {category.capitalize()}")]
    return [{**message_row(name.capitalize(), f"{label} · press Return, then type what you did"),
             "autocomplete": f"{day} {name}: " if day else f"{name}: "}
            for name in ([category] if category else categories)]


def entry_row(store, day, category, text):
    line = format_entry(day, category, text)
    entry = read_entry(line)
    note = store.title(day.year)
    markers = [sign + name for sign, field in (("+", "projects"), ("#", "tags"), ("@", "people"))
               for name in entry[field]]
    subtitle = " · ".join(filter(None, [
        day_label(day),
        note if store.path(note).exists() else f"new note: {note}",
        f"impact: {entry['impact']}" if entry["impact"] else "no impact yet, add => and what changed",
        " ".join(markers),
    ]))
    row = action_row(category.capitalize(), subtitle, "save", line)
    # A modifier's variables replace the row's, so action is repeated.
    row["mods"] = {"cmd": {"subtitle": f"Save, then open {note} in nvALT", "arg": line,
                           "variables": {"action": "save", "open": "1"}}}
    return row


def filter_rows(typed):
    store = open_store()
    today = current_day()
    if typed.strip():
        categories = parse_categories(setting(
            "categories", "delivery, collaboration, design, company, learning, outside"))
        unfinished = prefix_rows(typed, today, categories)
        if unfinished:
            return unfinished
        day, category, text = parse_input(typed, today, categories)
        return [entry_row(store, day, name, text) for name in ([category] if category else categories)]
    rows = []
    note = store.title(today.year)
    if store.path(note).exists():
        rows.append(action_row(f"Open {note}", "Open the note in nvALT", "open", note))
    last = store.undoable()
    if last:
        rows.append(action_row("Undo last entry", last["line"], "undo", last["line"]))
    for record in store.missing():
        rows.append(action_row("Restore missing entry", record["line"], "restore", record["line"]))
    return rows + [message_row("What to type", PATTERN)]


def stats_rows(typed):
    store = open_store()
    start, end = parse_period(typed, current_day())
    entries, unreadable = store.read_period(start, end)
    subtitle = f"{count_entries(entries)} · {start} to {end}"
    if unreadable:
        subtitle += f" · couldn't read {len(unreadable)}, see the summary"
    return [action_row(title, subtitle, action, f"{start} {end}") for title, action in [
        ("Copy summary", "summary"), ("Export CSV", "csv"), ("Export JSON", "json")]]


def print_rows(make_rows, typed):
    try:
        rows = make_rows(typed)
    except BragError as error:
        rows = [message_row(str(error))]
    except Exception as error:
        rows = [message_row("Something went wrong", f"{type(error).__name__}: {error}")]
    print(json.dumps({"items": rows}))


def open_note(store, title):
    # Until nvALT has seen a new file, the link only fills its search field.
    age = time.time() - store.path(title).stat().st_birthtime
    time.sleep(min(2, max(0, 2 - age)))
    if subprocess.run(["open", f"nvalt://find/{quote(title, safe='')}/"]).returncode:
        raise BragError(f"Couldn't open {title} in nvALT")


def export(content, extension, encoding, start, end):
    """Write a new file to Downloads, show it in Finder and return its name."""
    number = 1
    while True:
        suffix = f"-{number}" if number > 1 else ""
        path = Path.home() / "Downloads" / f"brags-{start}-to-{end}{suffix}.{extension}"
        try:
            with open(path, "x", encoding=encoding, newline="") as file:
                file.write(content)
            break
        except FileExistsError:
            number += 1
    subprocess.run(["open", "-R", str(path)])
    return path.name


def act_on_period(store, action, arg):
    start, end = parse_period(arg, current_day())
    entries, unreadable = store.read_period(start, end)
    if action == "summary":
        copy(summarize(entries, unreadable, start, end))
        return f"Copied the summary of {count_entries(entries)}"
    if action == "csv":
        name = export(to_csv(entries), "csv", "utf-8-sig", start, end)  # the mark is for Excel
    else:
        name = export(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", "json", "utf-8", start, end)
    return f"Exported {count_entries(entries)} to {name}"


def change_note(action, line):
    """Save, restore or undo a line. If that fails, put it on the clipboard so it isn't lost."""
    try:
        store = open_store()
        change = {"save": store.save, "restore": store.restore, "undo": store.undo}[action]
        print(change(line), flush=True)
    except Exception as error:
        try:
            copy(line)
            rescue = "The entry is on the clipboard."
        except Exception:
            rescue = f"The entry couldn't be copied to the clipboard:\n{line}"
        raise BragError(f"{error}\n\n{rescue}") from error


def act(arg):
    action = setting("action")
    if action in ("save", "restore", "undo"):
        change_note(action, arg)
        if action == "save" and setting("open") == "1":
            store = open_store()
            try:
                open_note(store, store.title(arg[2:6]))
            except Exception as error:
                raise BragError(f"The entry was saved. {error}") from error
    elif action == "open":
        open_note(open_store(), arg)
    elif action in ("summary", "csv", "json"):
        print(act_on_period(open_store(), action, arg))
    else:
        raise BragError(f"Unknown action: {action}")


def copy(text):
    # Without a UTF-8 locale, which Alfred doesn't set, pbcopy garbles accents.
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True,
                   env={**os.environ, "LC_ALL": "en_US.UTF-8"})


def report_failure(error):
    """Show an alert, not a notification: Focus modes hide those."""
    subprocess.run(["osascript", "-e", ALERT, "Brag ran into a problem", str(error)],
                   stdout=subprocess.DEVNULL)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    command, arg = (sys.argv[1:] + ["", ""])[:2]
    if command == "filter":
        print_rows(filter_rows, arg)
    elif command == "stats":
        print_rows(stats_rows, arg)
    elif command == "act":
        try:
            act(arg)
        except Exception as error:
            report_failure(error)
            return 1
    else:
        return "usage: brag.py filter|stats|act [text]"


if __name__ == "__main__":
    sys.exit(main())

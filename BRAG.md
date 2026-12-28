# Brag: an Alfred workflow for my brag document

Build an Alfred 6 workflow that keeps a [brag document](https://jvns.ca/blog/brag-documents/) in nvALT 3.1.1. I type `brag` and a sentence about something I did. The workflow adds it as one structured line to that year's note, in a format that's easy to read, fix by hand and analyze later.

When I type this in Alfred:

```
brag cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance
```

the note `Brag 2026` gains this line:

```
- 2026-12-27 [delivery] cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance
```

## How to work on this

1. Read the whole brief before writing any code.
2. Work through the milestones in order. After each one, run the tests, tell me what you built and wait for my go-ahead.
3. If something here turns out to be wrong on this Mac, stop and tell me instead of working around it.
4. Test against temporary folders, never my real notes. In my notes folder, open only notes named `Brag <year>`. The rest are private.

## Decisions already made

- **Approach:** one Python script behind an Alfred Script Filter, with a live preview of what will be saved.
- **Storage:** nvALT keeps my notes as plain text files, so the script writes to the year's file directly. Only the link that opens a note is specific to nvALT.
- **Format:** one line per entry.
- **Year:** it comes from the date of the work, not the day I typed it. An entry for December 30 typed on January 2 goes in the old year's note.
- **Included:** backdating, undo, open, restore, stats, and CSV and JSON export.
- **Left out:** AI steps, forms, reminders, and editing old entries from Alfred. I'll edit entries in nvALT.

## What I type

```
brag [when] [category]: what I did => impact +project #tag @person
```

Only "what I did" is required.

| Part | Rule |
|---|---|
| **Prefix** | The text before the first colon, if it's one or two words and each is a date word or a category (at most one of each, in either order). Otherwise there's no prefix, and the whole text is the entry. |
| **Date word** | `today`, `yesterday`, a weekday (`fri` or `friday`, meaning the most recent one before today), `12/18` (month/day, the most recent one that isn't in the future) or `2026-12-18`. With no date word, the date is today. |
| **Category** | A full category name, or any unambiguous start of one with at least three letters (`learn`, `collab`). |
| **Impact** | Everything after the first `=>` that stands alone between spaces. If nothing follows it, there's no impact yet. |
| **Markers** | `+project`, `#tag` and `@person`, anywhere in the text. The name starts with a letter, and the marker follows a space, an opening parenthesis or the start of the text. So `+40%`, `#1234` and `sam@example.com` are ordinary text. |

Ignore case when matching. Before parsing, collapse all whitespace, including newlines, to single spaces, and normalize the text to NFC.

Show a message in Alfred instead of saving when the date is in the future, or when nothing is left once markers and impact are taken out.

### Categories

I can change this list in the workflow's configuration. The first one is the default.

| Category | For |
|---|---|
| `delivery` | Projects I shipped or moved forward |
| `collaboration` | Mentoring, reviews, unblocking other people |
| `design` | Proposals, design work, documentation |
| `company` | Hiring, process, culture, events |
| `learning` | Skills, courses, books |
| `outside` | Talks, writing, open source |

## What gets stored

**The note** is `Brag <year>.md` in my notes folder. nvALT shows it as `Brag <year>`. Create a missing year's note from `template.md`:

```markdown
# Brag {year}

To add an entry by hand, copy this pattern:
`- YYYY-MM-DD [category] what I did => impact +project #tag @person`

## Goals

## Log

```

Keep the blank line at the end of the template, so the first entry starts a new list.

**Each entry** is one line at the end of the note: `- <date> [<category>] <text>`. The text is what I typed after the prefix, with the markers left in place.

Read impact and markers out of the line whenever they're needed, and don't store them anywhere else. The note is the only source of truth, so an entry I add or fix by hand in nvALT works exactly like one from Alfred.

Use the same patterns for the preview and for reading notes:

```python
ENTRY  = r"^- (\d{4}-\d{2}-\d{2}) \[([A-Za-z0-9-]+)\] (\S.*)$"  # strip the line ending first
IMPACT = r"(?:^|\s)=>(?:\s|$)"                                   # split the text at the first match
MARKER = r"(?<![^\s(])([+#@])([^\W\d_][\w-]*)"
LINK   = r"https?://(?:\([^\s()]*\)|[^\s()])*(?:\([^\s()]*\)|[^\s.,;:!?()\]])"
```

Reading an entry gives these fields:

| Field | Value |
|---|---|
| `date`, `category` | As stored, with the category in lowercase |
| `text`, `impact` | The words before and after `=>`. Remove any `+project` and `#tag` markers at the very end of each. Keep `@person` and anything mid-sentence, so the sentence still reads properly. |
| `projects`, `tags`, `people` | Marker names in lowercase, without duplicates |
| `links` | Web addresses in the entry |
| `raw` | The whole line |

I'll write other things in the note too, so skip lines that aren't entries. A line that starts with a bullet and a date but doesn't match `ENTRY`, or has an impossible date, is probably a typo. So is a bullet with a slash date and a category, such as `- 12/20 [delivery]`. List it in `bragstats` so it isn't lost.

## In Alfred

### `brag` followed by text

Show one row per category, in the configured order, so Return saves to the default and I can pick another row instead. If the prefix names a category, show only that row.

```json
{"items": [{
  "title": "Delivery",
  "subtitle": "Sun Dec 27 · Brag 2026 · impact: page loads in 1.5s, was 4s · +checkout #performance @dana",
  "arg": "- 2026-12-27 [delivery] cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance",
  "variables": {"action": "save"},
  "mods": {"cmd": {
    "subtitle": "Save, then open Brag 2026 in nvALT",
    "arg": "- 2026-12-27 [delivery] cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance",
    "variables": {"action": "save", "open": "1"}
  }}
}]}
```

- `arg` is the finished line, so what I see is what gets saved. The save step only checks it against `ENTRY`.
- With no impact, the subtitle says `no impact yet, add => and what changed` in that spot. This is a nudge. I can still save.
- If the entry will create a note, the subtitle says `new note: Brag 2027` instead of the note's name.
- Leave out `uid`, so Alfred keeps the rows in order.
- Show messages, such as a date in the future, as a single row with `valid` set to `false`.

### `brag` on its own

| Row | Shown when | What it does |
|---|---|---|
| Open Brag 2026 | This year's note exists | Opens `nvalt://find/Brag%202026/` |
| Undo last entry | The last thing I did was save or restore an entry, and it's still in its note, unchanged | Removes that line |
| Restore missing entry | An entry saved in the last 24 hours is gone from its note and I didn't undo it (one row each) | Adds it again |
| What to type | Always, as the last row | Shows the pattern. Return does nothing. |

For Undo and Restore, `arg` is the entry's line, so the script acts on exactly what the row showed.

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `notes_dir` | None, required | My nvALT notes folder (folder picker) |
| `note_ext` | `md` | The default file extension in nvALT's Notes settings |
| `note_name` | `Brag` | The note's title before the year |
| `categories` | `delivery, collaboration, design, company, learning, outside` | Comma-separated, default first. Convert to lowercase, with hyphens for spaces. |

If `notes_dir` doesn't exist, show a single row that says so.

### Objects and commands

Two Script Filters, `brag` and `bragstats`, feed one Run Script, which feeds one Post Notification.

| Command | Called by | Does |
|---|---|---|
| `python3 brag.py filter "$1"` | `brag` | Prints rows as JSON |
| `python3 brag.py stats "$1"` | `bragstats` | Prints rows as JSON |
| `python3 brag.py act "$1"` | Run Script | Does what the `action` variable says (`save`, `open`, `undo`, `restore`, `summary`, `csv` or `json`) and prints the notification text |

- Set the language to `/bin/zsh --no-rcs` with input as `argv`. Never put `{query}` in a script.
- Make the argument optional, turn off "Alfred filters results", and have each keystroke stop the previous run.
- If the keyword has a "with space" option, turn it on, so typing `bragstats` doesn't trigger `brag`.
- Show no notification when the script prints nothing.

## Saving safely

Save in this order:

1. Take a lock (`fcntl.flock`) on a file in the folder named by `alfred_workflow_data`.
2. Add a record to `journal.jsonl` in that folder: time, action (`save`, `restore` or `undo`), note and line. An undo also records how many copies of the line are left. Do this before touching the note.
3. Create the note from the template if it doesn't exist.
4. Append the line and a newline in a single write. If the note doesn't end with a newline, start that write with one.
5. Read the note back and check that the entry is its last line.
6. Print a short confirmation for the notification.

If any step fails, copy the line to the clipboard and show an alert with the reason. Don't use a notification for this, because Focus modes hide them. Pass the message to `osascript` as an argument, so quotes in it can't break the script.

- **Change the note in place.** Don't write a temporary file and rename it over the note. That replaces the file, which drops its creation date and its Finder tags, where nvALT writes note tags. For undo, rewrite from the removed line onward and cut the file to its new length.
- **Put nothing else in the notes folder.** nvALT can import stray files there as notes.
- **Set UTF-8 explicitly** for every file and for stdout. Alfred doesn't load my shell settings.
- **Wait two seconds before opening a note you just created.** Until nvALT has seen the new file, the title only lands in its search field, where Return would create a second note.

### When nvALT overwrites an entry

nvALT reloads a note that changes on disk, unless I have unsaved typing in that same note. Then its own copy wins and the new entry is lost. nvALT saves 2.7 seconds after the last keystroke, so this should be rare. Don't try to prevent it. Make it recoverable:

- An entry is **present** if its exact line is in the note. It's **edited** if the note has an entry with the same date whose text starts with the same 20 characters. Otherwise it's **missing**.
- Offer Undo only for a present entry, and Restore only for a missing one.
- If a save finds that an earlier entry is missing, add this to the notification: `An earlier entry is missing. Type brag to restore it.`

## Stats and export

| I type | Period |
|---|---|
| `bragstats` | This year so far |
| `bragstats 2026` | All of 2026 |
| `bragstats 2026-07-01` | That date until today |
| `bragstats 2026-07-01 2027-06-30` | Between the two dates, both included |

Read every `Brag <year>` note and filter by each entry's own date. Show three rows, with the number of entries in the subtitle and the period's start and end dates as `arg`:

- **Copy summary** puts the summary below on the clipboard.
- **Export CSV** and **Export JSON** write a file to `~/Downloads` named after the period, such as `brags-2026-01-01-to-2026-12-27.csv`, and show it in Finder. If the name is taken, add a number.

JSON has every field listed above, plus `note`. CSV has the same fields without `raw`. In the CSV:

- Join lists with `; `.
- Start the file with a UTF-8 byte-order mark, so Excel shows accents correctly.
- Put `'` in front of any value that starts with `=`, `+`, `-` or `@`, so a spreadsheet doesn't read it as a formula.

The summary looks like this:

```markdown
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
```

Sort counts from high to low, then by name. Include months with no entries, because a gap usually means something I forgot to write down.

## Project layout and constraints

Create the project in the current folder:

```
workflow/            everything that ships in the workflow
  info.plist
  brag.py
  template.md
tests/test_brag.py
build.sh             checks info.plist with plutil, then zips the contents of workflow/ into dist/Brag.alfredworkflow
README.md
```

- **Standard library only.** Support Python 3.9 and later.
- **Three separate parts in `brag.py`:** parsing and reading (pure functions that take today's date as an argument), storage, and Alfred output.
- **Fast.** `filter` runs on every keystroke. Aim for under 100 ms on this Mac, and measure it.
- **Testable from the terminal.** The commands behave the same there as in Alfred. `BRAG_TODAY=2027-01-02` overrides today's date.
- **Bundle ID:** `net.billbrown.brag`. Alfred only sets `alfred_workflow_data` when there is one, and doesn't create the folder. Keep the ID the same, so importing a new build updates the workflow.
- **No network access.** Entries can describe confidential work.

## Milestones

| | Build | Done when |
|---|---|---|
| **0** | Nothing yet. Run the checks below. | You've told me the results, and I've confirmed the notes folder |
| **1** | Parsing and reading | Parsing, reading and round-trip tests pass |
| **2** | Save, undo and restore | Storage tests pass |
| **3** | The `brag` keyword, configuration and package | I've imported it, and by-hand checks 1 to 6 pass |
| **4** | `bragstats` | Stats tests and by-hand check 7 pass |
| **5** | README | It covers setup, what to type, configuration, privacy, and how to build and test |

The README's privacy section should say that:

- entries sit unencrypted on disk, in the notes and in the workflow's journal
- nvALT uploads them if Simplenote sync is on
- Alfred can keep what I type if persistent Query History is on

### Milestone 0 checks

1. **Python.** Run `PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin python3 --version`. That's the PATH Alfred uses. If there's no Python 3.9 or later, ask me before installing anything.
2. **nvALT.** Ask me for its notes folder and default file extension, and to confirm that "Store and read notes on disk as" is set to Plain Text Files. Then check whether a `Brag <year>` note already exists with any extension. Ask before touching it.
3. **Workflow file format.** The Alfred help pages listed below don't describe `info.plist`. Copy its structure from an installed workflow that has a Script Filter, a Run Script and a Post Notification. Installed workflows are in `Alfred.alfredpreferences/workflows`, usually under `~/Library/Application Support/Alfred`. Read them, but don't change them. If none has all three objects, ask me to add them to a blank workflow so you can read that. Don't guess at keys.
4. **Permissions.** If the notes folder is in Documents, iCloud Drive or Dropbox, macOS may ask me to give Alfred access. The terminal's access doesn't cover Alfred, so make sure milestone 3 includes a save from Alfred itself.

## Tests

### Parsing

Today is Sunday, December 27, 2026, and the default category is chosen unless the text names another.

| Typed after `brag` | Stored line |
|---|---|
| `read the Raft paper +storage` | `- 2026-12-27 [delivery] read the Raft paper +storage` |
| `yesterday: demoed search` | `- 2026-12-26 [delivery] demoed search` |
| `fri: demoed search` | `- 2026-12-25 [delivery] demoed search` |
| `sun: demoed search` | `- 2026-12-20 [delivery] demoed search` |
| `12/18 learn: finished the Go course` | `- 2026-12-18 [learning] finished the Go course` |
| `learn 12/18: finished the Go course` | `- 2026-12-18 [learning] finished the Go course` |
| `2026-11-03: ran the launch review` | `- 2026-11-03 [delivery] ran the launch review` |
| `Q3 goals: all four done` | `- 2026-12-27 [delivery] Q3 goals: all four done` |
| `10:30 standup now runs async` | `- 2026-12-27 [delivery] 10:30 standup now runs async` |
| `9/10 customers renewed` | `- 2026-12-27 [delivery] 9/10 customers renewed` |
| `co: shipped it` | `- 2026-12-27 [delivery] co: shipped it` |
| `cut costs +40%, closed #1234 for sam@example.com` | `- 2026-12-27 [delivery] cut costs +40%, closed #1234 for sam@example.com` |
| `fixed login =>` | `- 2026-12-27 [delivery] fixed login =>` |
| `yesterday:` | Rejected: no text |
| `2027-03-01: launched` | Rejected: future date |
| `+checkout #performance` | Rejected: only markers |
| `=> page loads in 1.5s` | Rejected: only impact |

With today set to January 2, 2027, `12/30: closed the migration` becomes `- 2026-12-30 [delivery] closed the migration` and goes in `Brag 2026`.

### Reading

| Text in the entry | `text` | `impact` | Markers and links |
|---|---|---|---|
| `cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance` | `cached tax lookups with @dana` | `page loads in 1.5s, was 4s` | project `checkout`, tag `performance`, person `dana` |
| `shipped (+checkout) => fewer support tickets` | `shipped (+checkout)` | `fewer support tickets` | project `checkout` |
| `wrote it up: https://example.com/doc#impact #writing` | `wrote it up: https://example.com/doc#impact` | none | tag `writing`, link `https://example.com/doc#impact` |
| `mentored @dana's team` | `mentored @dana's team` | none | person `dana` |
| `cut costs +40%, closed #1234 for sam@example.com` | `cut costs +40%, closed #1234 for sam@example.com` | none | none |
| `fixed login =>` | `fixed login` | none | none |

### Round trip

Feed in a few thousand random strings of letters, punctuation, quotes, backticks, accents, emoji and newlines. Everything that's accepted must be stored as one line and read back with the same date, category and text.

### Storage, in a temporary folder

- A new note starts with the template, and entries follow in the order I saved them.
- Notes that lack a final newline or use Windows line endings still work.
- Saving and undoing keep the same file (inode) and its extended attributes. Check these with the `xattr` command, because Python's `os.setxattr` isn't available on macOS.
- Undo keeps anything typed below the removed entry, removes one copy of a duplicate, and doesn't run twice.
- After an older copy of the note is written over the new one, the entry counts as missing. Restore adds it back once, and Undo can then remove it.
- An entry I've added to by hand is neither missing nor undoable.
- 200 saves from parallel processes all arrive intact.
- The notes folder contains only `Brag <year>` notes afterwards.

### Stats

- Each period in the table above gives the right dates. An end date before the start date shows a message.
- An entry in the wrong year's note counts under its own date.
- `[Delivery]` typed by hand counts as `delivery`.
- Lines with an impossible date, a `*` bullet or no category appear under "Couldn't read".

### By hand, with me

1. With nvALT open on this year's note, save an entry. It appears within a few seconds.
2. With nvALT closed, save an entry. It's there when nvALT opens.
3. Save an entry containing quotes, an apostrophe, `$HOME`, backticks, é and 🎉. The note has exactly that text.
4. Tag the note in nvALT, then save an entry. The tag is still there.
5. Type in the note in nvALT, and within two seconds paste and save an entry. If the entry disappears, `brag` on its own offers to restore it.
6. Make the year's note read-only and save an entry. An alert appears, and the line is on the clipboard.
7. Export a CSV and open it in a spreadsheet. Accents and entries starting with `+` look right.

## Facts already checked

Checked on December 27, 2026. Rely on these unless this Mac shows otherwise.

**nvALT 3.1.1**, from [its source code at the release commit](https://github.com/ttscoff/nv/tree/bceb771cb53e05628f25c827e0913780e02b865b):

- It reloads files that change in the notes folder [after about a second](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/NotationDirectoryManager.m#L130-L131), [unless that note has unsaved typing](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/NotationDirectoryManager.m#L365-L398).
- It saves [2.7 seconds after the last keystroke, or 15 seconds after the first at the latest](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/NotationController.m#L1076-L1106).
- It imports [`md`, `txt`, `text`, `utf8` and `taskpaper` files](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/NotationPrefs.m#L257) as notes.
- It reads [UTF-8 files without a byte-order mark](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/NSString_NV.m#L602-L651).
- It writes note tags [as Finder tags](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/CHANGELOG.md?plain=1#L779).
- Its [URL commands](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/AppController_Importing.m#L161-L290) can find or create a note, and its [AppleScript dictionary](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/Notation.sdef) adds only `search`. Neither can add text to an existing note.
- Searching for `#performance` [finds it in a note's text as well as its tags](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/TagSearch.m#L120-L124), so the markers are searchable as typed.
- The default notes folder is [`~/Library/Application Support/Notational Data`](https://github.com/ttscoff/nv/blob/bceb771cb53e05628f25c827e0913780e02b865b/NotationFileManager.m#L394-L410).

**Alfred 6**, from its help pages:

- [Input as `argv`](https://www.alfredapp.com/help/workflows/inputs/script-filter/) needs no escaping. `{query}` does.
- [Rows without a `uid`](https://www.alfredapp.com/help/workflows/inputs/script-filter/json/) stay in the script's order. A modifier's `variables` replace the row's instead of adding to them, so repeat `action` there.
- [Scripts don't load shell settings](https://www.alfredapp.com/help/workflows/advanced/understanding-scripting-environment/), and use the PATH in milestone 0.
- [`alfred_workflow_data`](https://www.alfredapp.com/help/workflows/prepopulated-environment-variables/) needs a bundle ID, and the folder isn't created for you.
- [Configuration values](https://www.alfredapp.com/help/workflows/workflow-configuration/) always arrive as strings, in environment variables.

## Alternatives considered

- **Alfred objects only** (keyword, then Write Text File). No code to maintain, but it saves only the date and raw text, with no categories, checks, backdating or undo.
- **AI fills in the fields** (`claude -p` with `--json-schema`). No markers to type, but it takes seconds per entry, needs a network, can vary between runs, and sends every entry off this Mac. If I want AI at review time, the JSON export is the place to start.
- **One block or table row per entry.** Blocks are easier to read but take several lines each, and a stray edit can break one. Table rows are hard to read and edit in nvALT.
- **A form built with Alfred 6's UI toolkit.** It would replace free typing with fields to fill in.

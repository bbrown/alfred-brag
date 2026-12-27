# Brag

An Alfred 6 workflow that keeps a [brag document](https://jvns.ca/blog/brag-documents/) in nvALT. Type `brag` and a sentence about something you did, and it's added as one line to that year's note.

```
brag cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance
```

adds this to `Brag 2026`:

```
- 2026-12-27 [delivery] cached tax lookups with @dana => page loads in 1.5s, was 4s +checkout #performance
```

## Setup

You need Alfred 6 with the Powerpack, nvALT 3.1.1 and Python 3.9 or later.

1. In nvALT's Notes settings, set "Store and read notes on disk as" to Plain Text Files.
2. Download `Brag.alfredworkflow` from the [latest release](https://github.com/bbrown/alfred-brag/releases/latest) and open it. To build it yourself, run `./build.sh`, then `open dist/Brag.alfredworkflow`.
3. Choose your notes folder when Alfred asks for it.
4. Save an entry. If macOS asks whether Alfred can access the folder, allow it.

## What to type

```
brag [when] [category]: what I did => impact +project #tag @person
```

Only "what I did" is required.

| Part | What works |
|---|---|
| When | `today`, `yesterday`, `fri` or `friday` (the last one before today), `12/18` (month/day, the last one that isn't in the future), `2026-12-18`. The default is today. |
| Category | A category's name, or the start of one with at least three letters, such as `learn`. Without one, pick a row. |
| Impact | Everything after `=>`, with a space on each side. |
| Markers | `+project`, `#tag` and `@person`, anywhere. Names start with a letter. |

The date and category go before the first colon, in either order: `brag fri learn: finished the Go course`.

You can also build the entry in steps: type a date, such as `brag today`, and press Return on a category. That fills in `2026-12-27 delivery: ` for you to finish. A date or category on its own is never saved.

If you type the whole entry yourself, the colon matters: `yesterday: demoed search` is dated yesterday, but `yesterday demoed search` is saved under today.

Return saves the entry. ⌘Return saves it and opens the note. An entry goes in the note for the year the work was done.

### `brag` on its own

- **Open** this year's note.
- **Undo** the last entry, if it's still in its note, unchanged.
- **Restore** an entry saved in the last 24 hours that's gone from its note. nvALT can overwrite a new entry if you were typing in the same note when you saved it. Entries you delete by hand are offered too, and you can ignore those.

If saving fails, an alert says why and the entry is copied to the clipboard.

### Editing by hand

Edit, add or delete entries in nvALT whenever you like. The note is the only source of truth, so lines you type in the same format count too. Other text in the note is ignored.

### `bragstats`

| Type | Period |
|---|---|
| `bragstats` | This year so far |
| `bragstats 2026` | All of 2026 |
| `bragstats 2026-07-01` | That date until today |
| `bragstats 2026-07-01 2027-06-30` | Between the two dates, both included |

Choose a row to copy a Markdown summary, or to export CSV or JSON to Downloads. The summary lists entries with no impact yet, and lines that look like entries but couldn't be read. Those lines are included by their note's year.

In the CSV, values that start with `=`, `+`, `-` or `@` get a `'` in front, so a spreadsheet doesn't run them as formulas.

## Cookbook

These examples use the default categories, and today is Sunday, December 27, 2026.

### Saving entries

| To record | Type | Saved as |
|---|---|---|
| Something you just did | `brag fixed the flaky login test` | `- 2026-12-27 [delivery] fixed the flaky login test` |
| Something with a result | `brag cached search results => p95 is 200ms, was 900ms +search #performance` | `- 2026-12-27 [delivery] cached search results => p95 is 200ms, was 900ms +search #performance` |
| Friday's work, on Sunday | `brag fri: shipped the new checkout +checkout` | `- 2026-12-25 [delivery] shipped the new checkout +checkout` |
| Something from weeks ago | `brag 11/3: ran the launch review` | `- 2026-11-03 [delivery] ran the launch review` |
| Helping someone | `brag collab: paired with @lee on their first deploy => they now ship alone` | `- 2026-12-27 [collaboration] paired with @lee on their first deploy => they now ship alone` |
| A document, with its link | `brag design: wrote the caching proposal https://example.com/rfc-12 +checkout` | `- 2026-12-27 [design] wrote the caching proposal https://example.com/rfc-12 +checkout` |
| Interviews | `brag comp: interviewed 4 candidates with @dana => 1 hire #hiring` | `- 2026-12-27 [company] interviewed 4 candidates with @dana => 1 hire #hiring` |
| A course, on a given day | `brag 12/18 learn: finished the Go course #go` | `- 2026-12-18 [learning] finished the Go course #go` |
| A talk | `brag yesterday out: spoke at the Python meetup => 60 people #speaking` | `- 2026-12-26 [outside] spoke at the Python meetup => 60 people #speaking` |
| Praise, word for word | `brag @sam said "best launch we've had" +checkout #praise` | `- 2026-12-27 [delivery] @sam said "best launch we've had" +checkout #praise` |

### Other tasks

- **Build an entry in steps:** type `brag yesterday`, press Return on a category, then finish the sentence.
- **Add the result later:** open the note with `brag`, and add `=> what changed` to the end of the line, before any markers.
- **Fix the entry you just saved:** type `brag`, choose Undo last entry, and type it again. For older entries, edit the note.
- **Find everything about a topic:** search nvALT for a marker, such as `#performance`.
- **Prepare for a quarterly review:** type `bragstats 2026-10-01 2026-12-31`, copy the summary, and paste it into a new note.
- **Fill in missing results:** copy the summary, and work through its "No impact yet" list.
- **Spot what you forgot to write down:** look for months with a low count or 0 under "By month", then add entries with a date, such as `brag 11/12: …`.
- **List one project's entries:** export JSON, then filter it with [jq](https://jqlang.org):

  ```sh
  jq -r '.[] | select(.projects | index("checkout")) | .raw' ~/Downloads/brags-2026-01-01-to-2026-12-27.json
  ```

## Configuration

| Setting | Variable | Default | Meaning |
|---|---|---|---|
| Notes folder | `notes_dir` | None, required | Where nvALT keeps your notes |
| File extension | `note_ext` | `md` | The default extension in nvALT's Notes settings |
| Note name | `note_name` | `Brag` | The note's title before the year |
| Categories | `categories` | `delivery, collaboration, design, company, learning, outside` | Separated by commas, default first. Use a-z, digits and hyphens; spaces become hyphens. |

New notes start from `workflow/template.md`. A note that already exists is only added to.

## Privacy

The workflow never uses the network itself, but entries can still be read or copied elsewhere:

- They sit unencrypted on disk, in your notes and in the workflow's journal, `~/Library/Application Support/Alfred/Workflow Data/net.billbrown.brag/journal.jsonl`. The journal keeps every entry you save, even after you undo it or delete it from the note.
- nvALT uploads them if Simplenote sync is on.
- iCloud, Dropbox or a similar service uploads them if your notes folder is inside one.
- Alfred can keep what you type if persistent Query History is on.

Deleting the journal is safe. You lose only the option to undo or restore earlier entries.

## Build and test

```sh
python3 tests/test_brag.py   # uses temporary folders, never your notes
./build.sh                   # checks info.plist and builds dist/Brag.alfredworkflow
```

The build also puts this README in the package, as a file and as the text under "About this Workflow" in Alfred.

There are no dependencies outside Python's standard library. Open the built file to update the installed workflow; your settings are kept.

To try the commands in a terminal, set the variables Alfred would set, using a scratch folder:

```sh
export notes_dir="$(mktemp -d)" alfred_workflow_data="$(mktemp -d)"
python3 workflow/brag.py filter "fri learn: finished the Go course"
action=save python3 workflow/brag.py act "- 2026-12-18 [learning] finished the Go course"
BRAG_TODAY=2027-01-02 python3 workflow/brag.py stats "2026"
```

`BRAG_TODAY` overrides today's date.

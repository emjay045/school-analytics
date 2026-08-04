# School Analytics

A personal learning diagnostic tool: ingests grades, assignments, calendar events, and Obsidian vault notes, then generates a local analytics dashboard.

Made by me for my own classes. It answers one question: am I actually learning this, or just writing it down?

Built with zero external dependencies for the core: `pathlib`, `json`, `re`, `datetime`, `csv`. No pip installs needed. (Calendar auth pulls in the google client libs, but everything else is stdlib.)

## Features

- **Grade ingestion** from Infinite Campus, either from an `_Ingest.md` note or piped via stdin
- **Assignment ingestion** from Google Classroom
- **Calendar fetch/add** via Google Calendar
- **Vault analysis** over an Obsidian school vault: note counts, study materials, concept coverage, weak spots (classes with notes but no study), and cross-class concepts
- **Dashboard generation** as a single self-contained HTML file with Chart.js visualizations

## Usage

```bash
python analytics.py <command>
```

| Command | Description |
|---------|-------------|
| `chat-ingest grades` | Pipe grade data via stdin and ingest |
| `chat-ingest assignments` | Pipe assignment data via stdin and ingest |
| `sync-vault` | Scan vault: notes, concepts, study gaps, cross-class links |
| `calendar` | Fetch upcoming events (requires auth first run) |
| `calendar-add 'Summary\|2026-07-29T14:32:00\|2026-07-29T15:00:00\|[calendar]'` | Add a calendar event |
| `build` | Generate the analytics dashboard |
| `open` | Build the dashboard and open it in a browser |

Legacy ingest mode (reads from `_Ingest.md` instead of stdin):

```bash
python analytics.py ingest grades
python analytics.py ingest assignments
```

## Layout

- `analytics.py` — CLI entry point and dashboard renderer
- `sources/` — ingest modules:
  - `infinite_campus.py` — grade parsing
  - `google_classroom.py` — assignment parsing
  - `calendar.py` — Google Calendar read/write
  - `vault.py` — Obsidian vault analysis
- `dashboard/` — generated HTML output
- `data/` — JSON store (grades, assignments, calendar events, vault insights)

## Configuration

- Copy `config.example.json` to `config.json` and set `vault_path` to your Obsidian vault root. Or skip the file and use `export SCHOOL_VAULT=/path/to/vault` or `--vault <path>` per run.
- `timezone` in `config.json` defaults to `America/Denver`; change it if you're elsewhere.
- Calendar auth stores a local `token.json` on first run (kept out of git via `.gitignore`).

## First run

The core (grades, assignments, dashboard) needs only Python stdlib. The calendar command additionally needs the google client libs:

```bash
pip install -r requirements.txt
```

Then point it at your vault and check it sees your classes:

```bash
cp config.example.json config.json   # edit vault_path
python analytics.py sync-vault
```

If the vault layout is wrong, `sync-vault` will print exactly which folders it looked for instead of silently returning zeros. Expected structure:

```
<Vault>/
  01 Classes/<ClassName>/
    Notes/          # .md notes
    Study/          # .md study materials
  03 Museum/
  05 Tags/
  06 Concepts/
```

Grades/assignments can be piped in without any vault setup:

```bash
echo "| class | assignment | score |" | python analytics.py chat-ingest grades
```

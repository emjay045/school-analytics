import os
import sys
import json
import webbrowser
import datetime
from pathlib import Path
from sources.vault import VaultReader
from sources.infinite_campus import GradeIngest
from sources.google_classroom import AssignmentIngest
from sources.calendar import CalendarReader

# school analytics. made by me. tracks my classes, grades, and study habits.
# it's not perfect but it tells me where i'm slacking, which is the point. <3

# settings live in config.json (copy config.example.json and edit it).
# falls back to the SCHOOL_VAULT env var, then a ./school_vault folder next to this file.
CONFIG_PATH = Path(__file__).parent / "config.json"
DATA_PATH = Path(__file__).parent / "data"
DASHBOARD_DIR = Path(__file__).parent / "dashboard"
DEFAULT_VAULT = Path(__file__).parent / "school_vault"

def _load_config():
    cfg = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            print("config.json looks broken. ignoring it.")
    return cfg

CONFIG = _load_config()
VAULT_PATH = Path(os.environ.get("SCHOOL_VAULT") or CONFIG.get("vault_path") or DEFAULT_VAULT)
TIMEZONE = CONFIG.get("timezone", "America/Denver")
INGEST_NOTE = VAULT_PATH / "04 Meta/Analytics/_Ingest.md"
COURSE_REGISTRY = VAULT_PATH / "04 Meta/Course Registry.md"

DATA_PATH.mkdir(parents=True, exist_ok=True)
DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)

def _warn_vault():
    # called from main() so a fresh install doesn't fail silently.
    if not VAULT_PATH.exists():
        print(f"vault path not found: {VAULT_PATH}")
        print("  set it in config.json (vault_path), export SCHOOL_VAULT, or pass --vault <path>")
        print("  or run `python analytics.py setup` to scaffold it automatically (see README 'First run').")

def _load_json(path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return []

def _merge_rows(existing, new_rows, key_fields):
    # pasting the same table twice shouldn't double your rows. merge by key fields
    # (class + assignment), and if a newer row has a real score, it wins over the old one.
    merged = {tuple(str(r.get(k, "")).lower() for k in key_fields): r for r in existing}
    for r in new_rows:
        key = tuple(str(r.get(k, "")).lower() for k in key_fields)
        old = merged.get(key)
        if old and old.get("pct") is not None and r.get("pct") is None:
            continue  # new row is a dud, keep the old score
        merged[key] = r
    return list(merged.values())

VAULT_FOLDERS = ("01 Classes", "03 Museum", "05 Tags", "06 Concepts", "04 Meta/Analytics")

COURSE_REGISTRY_TEMPLATE = """# Courses

Fill this in with your real schedule so ingest can map grades to classes.

## Period 1

Class: 
Teacher: 
Room: 
Email: 

## Period 2

Class: 
Teacher: 
Room: 
Email: 
"""

INGEST_TEMPLATE = """# Analytics Data Ingest

Paste grade and assignment tables here, then run:

- `analytics.py ingest grades` (or `chat-ingest grades`)
- `analytics.py ingest assignments` (or `chat-ingest assignments`)

## Grades

| Class | Assignment | Score | Possible | Date |
|-------|-----------|-------|----------|------|
| Algebra | Unit 1 Test | 42 | 50 | 25-Jul |

## Assignments

| Class | Assignment | Due | Status | Notes |
|-------|-----------|-----|--------|-------|
| Algebra | Essay 2 | 01-Aug | Not started | |
"""

def cmd_setup():
    # takes a fresh clone from zero to running. creates config.json if it's missing,
    # then scaffolds the vault folder structure so sync-vault and the dashboard work.
    global VAULT_PATH, INGEST_NOTE, COURSE_REGISTRY
    created = []

    # 1. config.json: if there's no config, no env var, and no --vault flag, make one
    # that points at a local ./school_vault folder so the tool works with zero setup.
    # VAULT_PATH is already resolved above (config > env > --vault > default), so if
    # the user passed --vault we keep using their path instead of the default.
    if not CONFIG_PATH.exists() and not os.environ.get("SCHOOL_VAULT"):
        cfg = {"vault_path": str(VAULT_PATH), "timezone": "America/Denver"}
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        created.append(f"config.json (vault_path={VAULT_PATH})")

    # 2. the vault itself
    try:
        VAULT_PATH.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Could not create vault at {VAULT_PATH}: {e}")
        print("  Is the drive mounted? Fix vault_path in config.json and retry.")
        return

    # 3. the folder skeleton the scanner expects
    for sub in VAULT_FOLDERS:
        d = VAULT_PATH / sub
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)
            created.append(str(d.relative_to(VAULT_PATH)))

    # 4. Course Registry template
    if not COURSE_REGISTRY.exists():
        COURSE_REGISTRY.write_text(COURSE_REGISTRY_TEMPLATE, encoding="utf-8")
        created.append("04 Meta/Course Registry.md")

    # 5. _Ingest.md template
    if not INGEST_NOTE.exists():
        INGEST_NOTE.write_text(INGEST_TEMPLATE, encoding="utf-8")
        created.append("04 Meta/Analytics/_Ingest.md")

    if created:
        print("Created:")
        for c in created:
            print(f"  - {c}")
    else:
        print("Everything is already set up.")

    print(f"\nVault: {VAULT_PATH}")
    print("Next steps:")
    print("  1. python analytics.py doctor       # sanity check")
    print("  2. python analytics.py sync-vault   # scan notes")
    print("  3. python analytics.py open         # dashboard")
    print("To track a class, make a folder like 01 Classes/Algebra with Notes/ and Study/ inside.")

def cmd_ingest_grades():
    # grades come in as a pasted table in _Ingest.md. this chomps it and stores it.
    if not INGEST_NOTE.exists():
        print("No _Ingest.md found.")
        return
    text = INGEST_NOTE.read_text(encoding="utf-8")
    grades = GradeIngest.parse(text, COURSE_REGISTRY)
    before = _load_json(DATA_PATH / "grades.json")
    merged = _merge_rows(before, grades, ("class", "assignment"))
    (DATA_PATH / "grades.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
    INGEST_NOTE.write_text("", encoding="utf-8")
    new = len(merged) - len(before)
    print(f"Ingested {len(grades)} grade rows ({new} new, {len(grades) - new} already known).")

def cmd_ingest_assignments():
    # same thing but for google classroom assignments
    if not INGEST_NOTE.exists():
        print("No _Ingest.md found.")
        return
    text = INGEST_NOTE.read_text(encoding="utf-8")
    assignments = AssignmentIngest.parse(text, COURSE_REGISTRY)
    before = _load_json(DATA_PATH / "assignments.json")
    merged = _merge_rows(before, assignments, ("class", "title"))
    (DATA_PATH / "assignments.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
    INGEST_NOTE.write_text("", encoding="utf-8")
    new = len(merged) - len(before)
    print(f"Ingested {len(assignments)} assignments ({new} new, {len(assignments) - new} already known).")

def cmd_sync_vault():
    # scan the whole vault, figure out where i actually study vs where i just take notes
    vault = VaultReader(VAULT_PATH)
    stats = vault.analyze()
    (DATA_PATH / "vault_insights.json").write_text(json.dumps(stats, indent=2, default=str), encoding="utf-8")
    print(f"Vault synced: {stats['total_notes']} notes, {stats['total_study']} study materials, {len(stats['weak_spots'])} weak spots.")

def _grade_summary(grades):
    # turn the raw grade rows into per-class numbers. one row per class, averaged.
    by_class = {}
    for g in grades:
        c = g.get("class", "")
        pct = g.get("pct")
        if not c:
            continue
        row = by_class.setdefault(c, {"total": 0, "count": 0, "latest": None})
        if pct is not None:
            row["total"] += pct
            row["count"] += 1
            row["latest"] = pct  # file is in ingest order, so last one seen is the latest
    out = []
    for c, r in by_class.items():
        out.append({
            "class": c,
            "avg": round(r["total"] / r["count"], 1) if r["count"] else None,
            "count": r["count"],
            "latest": r["latest"],
        })
    return out

def _grade_verdict(avg, notes, study):
    # the whole point: does my effort match my outcome?
    if avg is None:
        return ("", "")
    if avg >= 80 and study == 0:
        return ("coasting", "ok")       # doing fine without studying. fine for now, risky later
    if avg < 70 and study > 0:
        return ("effort not paying off", "warn")
    if avg < 70:
        return ("not studying enough", "warn")
    return ("", "")

def cmd_build():
    # the whole dashboard is one big html blob. chart.js does the heavy lifting.
    vault = VaultReader(VAULT_PATH)
    stats = vault.analyze()
    grades = _load_json(DATA_PATH / "grades.json")
    assignments = _load_json(DATA_PATH / "assignments.json")
    html = _render_html(stats, grades, assignments)
    (DASHBOARD_DIR / "index.html").write_text(html, encoding="utf-8")
    print("Dashboard built at dashboard/index.html")

def cmd_open():
    # build it and yeet it into the browser. as_uri() gives a proper file:// url so
    # this opens the same on windows, mac, and linux instead of a bare path.
    cmd_build()
    webbrowser.open((DASHBOARD_DIR / "index.html").as_uri())
    print("Opened in browser.")

def _render_html(stats, grades, assignments):
    classes = stats.get("class_names", [])
    cls_data = stats.get("classes", {})
    weak = stats.get("weak_spots", [])
    cross = stats.get("cross_class_concepts", [])

    grade_summ = _grade_summary(grades)

    note_counts = [cls_data.get(c, {}).get("note_count", 0) for c in classes]
    study_counts = [cls_data.get(c, {}).get("study_count", 0) for c in classes]
    concept_counts = [len(cls_data.get(c, {}).get("concepts", [])) for c in classes]
    class_labels_json = json.dumps(classes)
    note_data_json = json.dumps(note_counts)
    study_data_json = json.dumps(study_counts)
    concept_data_json = json.dumps(concept_counts)

    weak_rows = ""
    for w in weak:
        # "notes but no study" = i'm only on the surface level of this class
        weak_rows += f"<tr><td>{w['class']}</td><td>{w['problem']}</td><td>{w['notes']} notes, 0 study</td></tr>\n"

    cross_rows = ""
    for c in cross[:10]:
        # concepts that show up in more than one class. those are the ones that click everywhere.
        cls_list = ", ".join(c["classes"])
        cross_rows += f"<tr><td>{c['concept']}</td><td>{cls_list}</td></tr>\n"

    grade_rows = ""
    for g in grade_summ:
        # merge each class's grade numbers with its study stats, then decide if effort matches outcome
        cls_study = cls_data.get(g["class"], {})
        notes = cls_study.get("note_count", 0)
        study = cls_study.get("study_count", 0)
        avg = g["avg"]
        avg_txt = f"{avg:.0f}%" if avg is not None else "-"
        verdict, vcls = _grade_verdict(avg, notes, study)
        vbadge = f'<span class="badge badge-{vcls}">{verdict}</span>' if verdict else ""
        grade_rows += (
            f"<tr><td>{g['class']}</td>"
            f"<td>{avg_txt}</td>"
            f"<td>{g['count']} graded</td>"
            f"<td>{notes}</td>"
            f"<td>{study}</td>"
            f"<td>{vbadge}</td></tr>\n"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>School Analytics</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
  *,*::before,*::after{{margin:0;padding:0;box-sizing:border-box}}
  body{{font-family:system-ui,-apple-system,sans-serif;background:#0f1117;color:#e1e4e8;padding:32px;min-height:100vh}}
  h1{{font-size:28px;font-weight:700;margin-bottom:4px;color:#f0f2f5}}
  .subtitle{{color:#8b949e;font-size:14px;margin-bottom:32px}}
  .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin-bottom:32px}}
  .card{{background:#1a1d26;border-radius:12px;padding:20px;border:1px solid #2d3140}}
  .card .val{{font-size:32px;font-weight:700;color:#f0f2f5}}
  .card .lbl{{font-size:13px;color:#8b949e;margin-top:4px}}
  .card .sub{{font-size:12px;color:#484f5e;margin-top:2px}}
  .section{{margin-bottom:32px}}
  .section h2{{font-size:18px;font-weight:600;margin-bottom:16px;color:#f0f2f5}}
  .chart-row{{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-bottom:32px}}
  @media(max-width:900px){{.chart-row{{grid-template-columns:1fr}}}}
  .chart-box{{background:#1a1d26;border-radius:12px;padding:24px;border:1px solid #2d3140}}
  .chart-box h3{{font-size:14px;font-weight:500;margin-bottom:12px;color:#8b949e}}
  .chart-box canvas{{max-height:280px}}
  table{{width:100%;border-collapse:collapse;font-size:14px}}
  th{{text-align:left;padding:10px 12px;color:#8b949e;font-weight:500;border-bottom:1px solid #2d3140;font-size:13px}}
  td{{padding:10px 12px;border-bottom:1px solid #1c1f2a}}
  .badge{{display:inline-block;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:500}}
  .badge-warn{{background:#3d1f00;color:#ffa657}}
  .badge-ok{{background:#003820;color:#56d364}}
  .empty{{color:#484f5e;text-align:center;padding:24px;font-size:13px}}
  .footer{{text-align:center;color:#484f5e;font-size:12px;margin-top:48px;padding-top:24px;border-top:1px solid #1c1f2a}}
</style>
</head>
<body>
  <h1>School Analytics</h1>
  <p class="subtitle">Learning diagnostic &mdash; what do you actually understand?</p>

  <div class="grid">
    <div class="card"><div class="val">{stats['total_notes']}</div><div class="lbl">Notes</div></div>
    <div class="card"><div class="val">{stats['total_study']}</div><div class="lbl">Study Materials</div></div>
    <div class="card"><div class="val">{len(classes)}</div><div class="lbl">Classes</div></div>
    <div class="card"><div class="val">{stats['total_concepts']}</div><div class="lbl">Concepts</div></div>
    <div class="card"><div class="val">{len(weak)}</div><div class="lbl">Weak Spots</div><div class="sub">Classes with notes but no study</div></div>
  </div>

  <div class="chart-row">
    <div class="chart-box">
      <h3>Notes vs Study Material by Class</h3>
      <canvas id="coverageChart"></canvas>
    </div>
    <div class="chart-box">
      <h3>Concept Web — Cross-Class Connections</h3>
      <canvas id="conceptChart"></canvas>
    </div>
  </div>

  <div class="section">
    <h2>Weak Spots <span class="badge badge-warn">{len(weak)} need attention</span></h2>
    <table>
      <thead><tr><th>Class</th><th>Issue</th><th>Details</th></tr></thead>
      <tbody>
{weak_rows if weak_rows else '        <tr><td colspan="3" class="empty">No weak spots detected. Study materials exist for all classes with notes.</td></tr>'}
      </tbody>
    </table>
  </div>

  <div class="section">
    <h2>Cross-Class Concepts</h2>
    <table>
      <thead><tr><th>Concept</th><th>Appears In</th></tr></thead>
      <tbody>
{cross_rows if cross_rows else '        <tr><td colspan="2" class="empty">No cross-class concepts detected yet. Concepts will appear here as notes are added.</td></tr>'}
      </tbody>
    </table>
  </div>

  <div class="section">
    <h2>Grade Correlation <span class="badge badge-ok">grades vs effort</span></h2>
    <table>
      <thead><tr><th>Class</th><th>Avg Grade</th><th>Graded</th><th>Notes</th><th>Study</th><th>Read</th></tr></thead>
      <tbody>
{grade_rows if grade_rows else '        <tr><td colspan="6" class="empty">No grades tracked. Paste your IC grade table and I\'ll correlate it with your study data.</td></tr>'}
      </tbody>
    </table>
  </div>

  <div class="footer">
    School Analytics &mdash; data lives in the <code>data/</code> folder next to this project<br>
    The goal is diagnosis, not bookkeeping.
  </div>

<script>
new Chart(document.getElementById('coverageChart'), {{
  type: 'bar',
  data: {{
    labels: {class_labels_json},
    datasets: [
      {{label: 'Notes', data: {note_data_json}, backgroundColor: '#58a6ff', borderRadius: 4}},
      {{label: 'Study', data: {study_data_json}, backgroundColor: '#3fb950', borderRadius: 4}}
    ]
  }},
  options: {{responsive:true, maintainAspectRatio:true,
    plugins:{{legend:{{labels:{{color:'#8b949e',font:{{size:12}}}}}}}},
    scales: {{y:{{beginAtZero:true, grid:{{color:'#2d3140'}}, ticks:{{color:'#8b949e',stepSize:1}}}},
              x:{{grid:{{display:false}}, ticks:{{color:'#8b949e'}}}}}}}}
}});

new Chart(document.getElementById('conceptChart'), {{
  type: 'doughnut',
  data: {{
    labels: {json.dumps(classes)},
    datasets: [{{data: {concept_data_json}, backgroundColor: ['#58a6ff','#3fb950','#d2a8ff','#f0883e','#e34f4f','#79c0ff','#ff7b72']}}]
  }},
  options: {{responsive:true, maintainAspectRatio:true, plugins:{{legend:{{position:'right',labels:{{color:'#8b949e',font:{{size:12}}}}}}}}}}}}
}});
</script>
</body>
</html>"""

def cmd_calendar():
    cal = CalendarReader()
    if not cal.service:
        print("Calendar not available.")
        return
    # pulls the next 30 days so i can see what's actually coming at me
    events = cal.get_all_events(days=30)
    (DATA_PATH / "calendar_events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
    print(f"Fetched {len(events)} upcoming events across all calendars.")
    if events:
        now = datetime.date.today()
        for e in events[:20]:
            start = e["start"][:10] if e["start"] else "?"
            dt = e["start"]
            cal_name = e.get("calendar", "")
            try:
                d = datetime.datetime.fromisoformat(dt).date()
                days_off = (d - now).days
            except:
                days_off = 0
            tag = "TODAY" if days_off == 0 else f"+{days_off}d" if days_off > 0 else "PAST"
            print(f"  [{tag}] {start} - {e['summary']} ({cal_name})")

def cmd_chat_ingest(mode="grades"):
    # this one reads from stdin, so you can pipe grades straight from a chat instead of the note.
    # mode defaults to grades, pass 'assignments' if that's what you're throwing at it
    text = sys.stdin.read()
    if not text.strip():
        print("No input received.")
        return
    if mode == "grades":
        grades = GradeIngest.parse(text, COURSE_REGISTRY)
        merged = _merge_rows(_load_json(DATA_PATH / "grades.json"), grades, ("class", "assignment"))
        (DATA_PATH / "grades.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
        print(f"Ingested {len(grades)} grade rows.")
    elif mode == "assignments":
        assignments = AssignmentIngest.parse(text, COURSE_REGISTRY)
        merged = _merge_rows(_load_json(DATA_PATH / "assignments.json"), assignments, ("class", "title"))
        (DATA_PATH / "assignments.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
        print(f"Ingested {len(assignments)} assignments.")
    else:
        print(f"Unknown mode: {mode}")

def cmd_doctor():
    # install self-check. runs a bunch of existence checks and prints a checklist
    # so a fresh setup knows what's missing instead of guessing.
    checks = []

    # 1. config source
    if CONFIG_PATH.exists():
        checks.append(("OK", f"config.json found ({CONFIG_PATH})"))
    elif os.environ.get("SCHOOL_VAULT"):
        checks.append(("OK", "no config.json, using SCHOOL_VAULT env var"))
    elif VAULT_PATH == DEFAULT_VAULT:
        checks.append(("WARN", "no config.json, no SCHOOL_VAULT, no --vault: using ./school_vault"))
    else:
        checks.append(("OK", "vault path provided (config/env/flag)"))

    # 2. vault
    if VAULT_PATH.exists():
        checks.append(("OK", f"vault found ({VAULT_PATH})"))
        for sub in ("01 Classes", "03 Museum", "05 Tags", "06 Concepts", "04 Meta/Analytics"):
            if (VAULT_PATH / sub).exists():
                checks.append(("OK", f"  vault/{sub} present"))
            else:
                checks.append(("WARN", f"  vault/{sub} MISSING (run 'python analytics.py setup')"))
        if not (VAULT_PATH / "04 Meta/Course Registry.md").exists():
            checks.append(("WARN", "  vault/04 Meta/Course Registry.md MISSING (run 'python analytics.py setup')"))
    else:
        checks.append(("FAIL", f"vault not found ({VAULT_PATH}); run 'python analytics.py setup'"))

    # 3. data dir + calendar secrets
    if DATA_PATH.exists():
        checks.append(("OK", f"data dir present ({DATA_PATH})"))
    else:
        checks.append(("WARN", "data dir missing (it gets created on first run)"))

    try:
        from sources.calendar import SECRET_PATH, TOKEN_PATH, HAS_GOOGLE
    except ImportError:
        HAS_GOOGLE = False
    if not HAS_GOOGLE:
        checks.append(("WARN", "google libs not installed (run pip install -r requirements.txt for calendar)"))
    else:
        if not SECRET_PATH.exists():
            checks.append(("WARN", "client_secret.json missing (calendar auth needs it; see README 'Calendar setup')"))
        elif TOKEN_PATH.exists():
            checks.append(("OK", "token.json present (calendar authed)"))
        else:
            checks.append(("OK", "client_secret.json present, token.json will be created on first calendar run"))

    for status, msg in checks:
        print(f"  [{status:<4}] {msg}")

    fails = [c for c in checks if c[0] == "FAIL"]
    warns = [c for c in checks if c[0] == "WARN"]
    print()
    if fails:
        print(f"{len(fails)} blocking issue(s) to fix before the tool is usable.")
    elif warns:
        print(f"{len(warns)} warning(s) to review, but the core should run.")
    else:
        print("Everything looks good. Happy diagnosing. <3")

def main():
    # nothing fancy here, just command dispatch. i'm bad at writing parsers so it's all if/elif.
    global VAULT_PATH, INGEST_NOTE, COURSE_REGISTRY
    args = sys.argv[1:]
    if "--vault" in args:
        i = args.index("--vault")
        if i + 1 < len(args):
            VAULT_PATH = Path(args[i + 1])
            INGEST_NOTE = VAULT_PATH / "04 Meta/Analytics/_Ingest.md"
            COURSE_REGISTRY = VAULT_PATH / "04 Meta/Course Registry.md"
            del args[i:i + 2]
        else:
            print("--vault needs a path after it")
            return
    if len(args) < 1:
        print("Usage: analytics.py <command>")
        print("  Commands:")
        print("    setup               - First-run scaffold: config.json + vault folders + templates")
        print("    chat-ingest [mode]  - Pipe in IC grades (mode=grades) or GC assignments (mode=assignments)")
        print("    sync-vault          - Scan vault: notes, concepts, study gaps, cross-class links")
        print("    calendar            - Fetch upcoming events (requires auth first run)")
        print("    calendar-add        - Add an event: summary|YYYY-MM-DDTHH:MM|YYYY-MM-DDTHH:MM|[calendar]")
        print("    build               - Generate learning analytics dashboard")
        print("    open                - Build dashboard and open in browser")
        print("    doctor              - Check the install: config, vault, data, calendar auth")
        print("")
        print("  Legacy (use _Ingest.md instead of piping):")
        print("    ingest grades       - Parse grade table from _Ingest.md")
        print("    ingest assignments  - Parse assignment table from _Ingest.md")
        print("")
        print("  Options:")
        print("    --vault <path>      - Override the vault location for this run")
        _warn_vault()
        return
    if args and args[0] not in ("doctor", "setup"):
        _warn_vault()
    cmd = args[0]
    sub = args[1] if len(args) > 1 else ""
    if cmd == "setup":
        cmd_setup()
    elif cmd == "ingest":
        if sub == "grades":
            cmd_ingest_grades()
        elif sub == "assignments":
            cmd_ingest_assignments()
        else:
            print("Usage: analytics.py ingest <grades|assignments>")
    elif cmd == "calendar":
        cmd_calendar()
    elif cmd == "calendar-add":
        parts = " ".join(args[1:]).split("|")
        if len(parts) >= 3:
            cal = CalendarReader()
            eid = cal.create_event(
                summary=parts[0].strip(),
                start_dt=parts[1].strip(),
                end_dt=parts[2].strip(),
                calendar=parts[3].strip() if len(parts) > 3 else "primary",
                timezone=TIMEZONE,
            )
            print(f"Event created: {eid}" if eid else "Failed")
        else:
            print("Usage: analytics.py calendar-add 'Summary|2026-07-29T14:32:00|2026-07-29T15:00:00|[calendar]'")
    elif cmd == "chat-ingest":
        cmd_chat_ingest(args[1] if len(args) > 1 else "grades")
    elif cmd == "sync-vault":
        cmd_sync_vault()
    elif cmd == "build":
        cmd_build()
    elif cmd == "open":
        cmd_open()
    elif cmd == "doctor":
        cmd_doctor()
    else:
        print(f"Unknown command: {cmd}")

if __name__ == "__main__":
    main()

# and that's the whole thing. if an AI is setting this up for you, make sure it reads the VAULT_PATH
# before running anything, or it'll dump data into the wrong folder. thx for checking it out. <3

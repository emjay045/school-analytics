import re
from pathlib import Path

# turns the pasted Infinite Campus grade table into a list of dicts.
# if infinite campus changes its format this is the first thing to break.

class GradeIngest:
    @staticmethod
    def parse(text, course_registry_path=None):
        lines = text.strip().split("\n")
        grades = []
        in_table = False
        headers = []
        for line in lines:
            if line.startswith("|") and not line.startswith("|---"):
                # skip the markdown separator row, grab the real header row
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if not in_table:
                    headers = cells
                    in_table = True
                    continue
                row = {}
                for i, h in enumerate(headers):
                    if i < len(cells):
                        row[h.lower()] = cells[i]
                if "assignment" in row and "score" in row:
                    # score comes in as "17/20" or similar, split it apart
                    try:
                        score = float(row["score"].split("/")[0].strip()) if "/" in row["score"] else None
                        possible = float(row["score"].split("/")[1].strip()) if "/" in row["score"] else None
                    except (ValueError, IndexError):
                        score = None
                        possible = None
                    pct = (score / possible * 100) if (score is not None and possible and possible > 0) else None
                    grades.append({
                        "class": row.get("class", ""),
                        "assignment": row.get("assignment", ""),
                        "score": score,
                        "possible": possible,
                        "pct": round(pct, 1) if pct is not None else None,
                        "date": row.get("date", ""),
                    })
                elif len(cells) >= 2:
                    # some pastes come through as just "class | percentage" with no assignment name.
                    # treat that as the class overall.
                    cls = cells[0].strip()
                    pct_str = cells[1].strip().replace("%", "")
                    try:
                        pct = float(pct_str)
                    except ValueError:
                        pct = None
                    grades.append({
                        "class": cls,
                        "assignment": "Overall",
                        "score": pct,
                        "possible": 100,
                        "pct": pct,
                        "date": "",
                    })
        return grades

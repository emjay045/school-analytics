from pathlib import Path

# assignment ingest, basically the same markdown-table logic as grades.
# google classroom's export is a bit looser so this one's more forgiving on column names.

class AssignmentIngest:
    @staticmethod
    def parse(text, course_registry_path=None):
        lines = text.strip().split("\n")
        assignments = []
        in_table = False
        headers = []
        for line in lines:
            if line.startswith("|") and not line.startswith("|---"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if not in_table:
                    headers = cells
                    in_table = True
                    continue
                row = {}
                for i, h in enumerate(headers):
                    if i < len(cells):
                        row[h.lower()] = cells[i]
                # the column for the assignment name varies ("assignment" vs "title"),
                # so just accept whichever one is there
                if "assignment" in row or "title" in row:
                    assignments.append({
                        "class": row.get("class", ""),
                        "title": row.get("assignment") or row.get("title", ""),
                        "due": row.get("due", "") or row.get("date", ""),
                        "status": row.get("status", ""),
                        "notes": row.get("notes", ""),
                    })
        return assignments

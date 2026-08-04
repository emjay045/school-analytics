from pathlib import Path
import re

# walks my obsidian vault and turns it into numbers that mean something.
# folders are organized as 01 Classes / 03 Museum / 05 Tags / 06 Concepts, so this
# only works if you keep that structure. i do. you probably won't.

class VaultReader:
    def __init__(self, vault_path):
        self.vault = Path(vault_path)

    def analyze(self):
        classes_dir = self.vault / "01 Classes"
        tags_dir = self.vault / "05 Tags"
        concepts_dir = self.vault / "06 Concepts"
        museum_dir = self.vault / "03 Museum"

        # if the vault isn't shaped the way this expects, don't just silently return zeros.
        # say what's missing so a fresh setup isn't a mystery.
        missing = []
        for d in (classes_dir, tags_dir, concepts_dir, museum_dir):
            if not d.exists():
                missing.append(d)
        if missing:
            print(f"vault {self.vault} doesn't have the folders i expect:")
            for d in missing:
                print(f"  - {d}  (missing)")
            print("  create them, or your numbers will all be zero.")

        class_data = {}
        total_notes = 0
        total_tags = 0
        total_concepts = 0
        museum_count = 0
        all_concepts = []
        cross_class = {}

        if classes_dir.exists():
            for cls in sorted(classes_dir.iterdir()):
                if cls.is_dir():
                    notes = []
                    study = []
                    notes_dir = cls / "Notes"
                    study_dir = cls / "Study"
                    if notes_dir.exists():
                        notes = [f.stem for f in notes_dir.iterdir() if f.suffix == ".md"]
                    if study_dir.exists():
                        study = [f.stem for f in study_dir.iterdir() if f.suffix == ".md"]
                    concepts = self._extract_concepts_from_folder(notes_dir)
                    all_concepts.extend([(cls.name, c) for c in concepts])
                    for c in concepts:
                        # any concept that shows up in two classes becomes a "cross-class" link
                        cross_class.setdefault(c, []).append(cls.name)
                    class_data[cls.name] = {
                        "notes": notes,
                        "study": study,
                        "note_count": len(notes),
                        "study_count": len(study),
                        "concepts": concepts,
                    }
                    total_notes += len(notes)

        if tags_dir.exists():
            for cls in tags_dir.iterdir():
                if cls.is_dir():
                    total_tags += len([f for f in cls.iterdir() if f.suffix == ".md"])

        if concepts_dir.exists():
            for cls in concepts_dir.iterdir():
                if cls.is_dir():
                    total_concepts += len([f for f in cls.iterdir() if f.suffix == ".md"])

        if museum_dir.exists():
            museum_count = len([f for f in museum_dir.iterdir() if f.is_dir()])

        cross_class_list = [{"concept": c, "classes": cls_list}
                           for c, cls_list in cross_class.items()
                           if len(cls_list) > 1]

        weak_spots = []
        for cls_name, data in class_data.items():
            # having notes but zero study material is the whole thing this project is about.
            # that's a class i'm only writing down instead of actually learning.
            if data["note_count"] > 0 and data["study_count"] == 0:
                weak_spots.append({
                    "class": cls_name,
                    "problem": "No study material generated",
                    "notes": data["note_count"],
                })

        return {
            "classes": class_data,
            "class_names": sorted(class_data.keys()),
            "total_notes": total_notes,
            "total_tags": total_tags,
            "total_concepts": total_concepts,
            "museum_count": museum_count,
            "cross_class_concepts": cross_class_list,
            "weak_spots": weak_spots,
            "total_study": sum(d["study_count"] for d in class_data.values()),
        }

    def _extract_concepts_from_folder(self, folder):
        # grabs concepts from a frontmatter-ish line like "concepts: [x, y, z]".
        # regex is ugly but the notes aren't consistent enough for anything smarter.
        concepts = set()
        if not folder.exists():
            return list(concepts)
        pattern = re.compile(r"(?i)concepts?\s*:\s*\[([^\]]+)\]")
        for f in folder.iterdir():
            if f.suffix == ".md":
                text = f.read_text(encoding="utf-8", errors="ignore")
                m = pattern.search(text)
                if m:
                    for item in m.group(1).split(","):
                        c = item.strip().strip("\"'").strip("- ")
                        if c:
                            concepts.add(c)
        return list(concepts)

"""Write the static mutant patch set from mutants_def.py.

Every mutant is a committed unified diff under mutants/. Nothing is generated at
run time by the scoring harness, so the mutant set is identical for all suites.
"""
import difflib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import mutants_def

ROOT = pathlib.Path(__file__).resolve().parent
SOURCE = (ROOT / "pricing.py").read_text()


def build():
    text = SOURCE
    rows = []
    for group, table in (("behaviour", mutants_def.BEHAVIOUR), ("equivalent", mutants_def.EQUIVALENT)):
        for mutant_id, mutant_class, old, new in table:
            count = text.count(old)
            if count != 1:
                raise SystemExit(f"{mutant_id}: anchor matched {count} times")
            mutated = text.replace(old, new, 1)
            diff = "".join(
                difflib.unified_diff(
                    text.splitlines(keepends=True),
                    mutated.splitlines(keepends=True),
                    fromfile="a/pricing.py",
                    tofile="b/pricing.py",
                    n=3,
                )
            )
            (ROOT / "mutants").mkdir(exist_ok=True)
            (ROOT / "mutants" / f"{mutant_id}.patch").write_text(diff)
            (ROOT / "mutants" / f"{mutant_id}.py").write_text(mutated)
            rows.append({"id": mutant_id, "group": group, "class": mutant_class,
                         "anchor": old, "replacement": new})
    (ROOT / "mutants" / "index.json").write_text(json.dumps(rows, indent=1))
    return rows


if __name__ == "__main__":
    rows = build()
    print(json.dumps({"mutants": len(rows),
                      "behaviour": sum(1 for r in rows if r["group"] == "behaviour"),
                      "equivalent": sum(1 for r in rows if r["group"] == "equivalent")}))

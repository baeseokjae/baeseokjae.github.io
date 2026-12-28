"""Kill harness: score each suite against the identical static mutant set.

Kill rule is the test process exit status only. Each run gets a fresh directory
containing one mutated pricing.py and one suite file; the tree is never mutated
in place. Every (suite, mutant) pair is executed twice.
"""
import ast
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import trace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = pathlib.Path(__file__).resolve().parent
WORK = pathlib.Path(os.environ["TMPDIR"]) / "matrix-work"
SUITES = {
    "human": "suite_human.py",
    "ai": "suite_ai.py",
    "ai_edited": "suite_ai_edited.py",
}
REPEATS = 2
PY = sys.executable


def run_suite(module_dir, suite_name, suite_file):
    start = time.perf_counter()
    proc = subprocess.run([PY, "-m", "unittest", suite_name], cwd=module_dir,
                          env={**os.environ, "PYTHONPATH": str(module_dir)},
                          capture_output=True, text=True)
    return {"rc": proc.returncode, "seconds": round(time.perf_counter() - start, 3),
            "tail": " ".join(proc.stderr.strip().splitlines()[-1:])[:200]}


def measure_coverage(suite_path):
    script = f"""
import sys, trace, unittest, io
sys.path.insert(0, {str(ROOT)!r})
tracer = trace.Trace(count=1, trace=0)
def run():
    loader = unittest.TestLoader()
    suite = loader.discover({str(ROOT)!r}, pattern={suite_path.name!r})
    runner = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0)
    runner.run(suite)
tracer.runfunc(run)
counts = tracer.results().counts
hit = sorted({{line for (path, line), n in counts.items() if path.endswith('pricing.py') and n}})
print(json_dump(hit) if False else __import__('json').dumps(hit))
"""
    proc = subprocess.run([PY, "-c", script], capture_output=True, text=True, cwd=str(ROOT))
    if proc.returncode != 0:
        raise SystemExit(proc.stderr[-800:])
    return json.loads(proc.stdout)


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    import make_mutants
    make_mutants.build()  # regenerate the mutant set from mutants_def.py + patches
    module_source = (ROOT / "pricing.py").read_text()
    tree = ast.parse(module_source)
    statement_lines = sorted({node.lineno for node in ast.walk(tree) if isinstance(node, ast.stmt)})
    mutants = json.loads((ROOT / "mutants" / "index.json").read_text())

    suites = {}
    for key, filename in SUITES.items():
        path = ROOT / filename
        covered = measure_coverage(path)
        suites[key] = {
            "file": filename,
            "assertions": sum(1 for n in ast.walk(ast.parse(path.read_text()))
                              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                              and n.func.attr.startswith("assert")),
            "test_methods": sum(1 for n in ast.walk(ast.parse(path.read_text()))
                                if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")),
            "covered_statement_lines": len(covered),
            "statement_layer": "ast stmt line numbers in pricing.py",
            "line_coverage_pct": round(100.0 * len(covered) / len(statement_lines), 1),
            "suite_source_lines": len(path.read_text().splitlines()),
        }

    baseline = {}
    for key, filename in SUITES.items():
        base_dir = WORK / "baseline" / key
        base_dir.mkdir(parents=True)
        (base_dir / "pricing.py").write_text(module_source)
        shutil.copy(ROOT / filename, base_dir / filename)
        runs = [run_suite(base_dir, Path(filename).stem, filename) for _ in range(REPEATS)]
        baseline[key] = runs

    matrix = {}
    for key, filename in SUITES.items():
        matrix[key] = []
        for mutant in mutants:
            cells = []
            for repeat in range(REPEATS):
                cell_dir = WORK / f"{key}-{mutant['id']}-{repeat}"
                cell_dir.mkdir(parents=True)
                (cell_dir / "pricing.py").write_text((ROOT / "mutants" / f"{mutant['id']}.py").read_text())
                shutil.copy(ROOT / filename, cell_dir / filename)
                cells.append(run_suite(cell_dir, Path(filename).stem, filename))
            matrix[key].append({
                "id": mutant["id"], "group": mutant["group"], "class": mutant["class"],
                "outcomes": ["killed" if c["rc"] != 0 else "survived" for c in cells],
                "returncodes": [c["rc"] for c in cells],
                "seconds": [c["seconds"] for c in cells],
                "stderr_tail": cells[0]["tail"],
            })

    result = {"module": {"path": "pricing.py", "lines": len(module_source.splitlines()),
                         "statement_lines": len(statement_lines),
                         "decision_points": sum(1 for n in ast.walk(tree)
                                                if isinstance(n, (ast.If, ast.For, ast.While, ast.ExceptHandler)))},
              "python": sys.version.split()[0], "runner": "unittest (stdlib)",
              "mutants": {"behaviour": sum(1 for m in mutants if m["group"] == "behaviour"),
                          "equivalent": sum(1 for m in mutants if m["group"] == "equivalent")},
              "suites": suites, "baseline": baseline, "matrix": matrix,
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (ROOT / "results.json").write_text(json.dumps(result, indent=1) + "\n")

    summary = {}
    for key in SUITES:
        behaviour = [m for m in matrix[key] if m["group"] == "behaviour"]
        equiv = [m for m in matrix[key] if m["group"] == "equivalent"]
        killed_all = [m["id"] for m in behaviour if all(o == "killed" for o in m["outcomes"])]
        killed_any = [m["id"] for m in behaviour if any(o == "killed" for o in m["outcomes"])]
        flaky = [m["id"] for m in behaviour if len(set(m["outcomes"])) > 1]
        equiv_killed = [m["id"] for m in equiv if any(o == "killed" for o in m["outcomes"])]
        summary[key] = {
            "killed_all_repeats": len(killed_all),
            "killed_any_repeat": len(killed_any),
            "applicable": len(behaviour),
            "mutation_score_pct_all_repeats": round(100.0 * len(killed_all) / len(behaviour), 1),
            "flaky": flaky,
            "equivalent_controls": len(equiv),
            "equivalent_killed": equiv_killed,
            "survivors": sorted(m["id"] for m in behaviour if m["id"] not in killed_any),
            "survivor_classes": sorted({m["class"] for m in behaviour if m["id"] in
                                        (m["id"] for m in behaviour if m["id"] not in killed_all)}),
            "coverage_pct": suites[key]["line_coverage_pct"],
            "assertions": suites[key]["assertions"],
            "test_methods": suites[key]["test_methods"],
            "baseline_runtime_s": round(sum(r["seconds"] for r in baseline[key]) / REPEATS, 3),
        }
    (ROOT / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()

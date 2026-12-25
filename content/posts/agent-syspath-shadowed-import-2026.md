---
title: "The Import That Came From the Repo: How python -m and python script.py Disagree About Which json to Load (2026)"
date: 2026-12-23T15:36:00+00:00
lastmod: 2026-12-23T15:36:00+00:00
description: "One checkout, one correct directory, two commands: python -m tools.runner loaded the repo's own json.py while python tools/runner.py loaded the stdlib. A 17-cell matrix on CPython 3.12.3 records sys.path[0], the file each shape really imported, and the AttributeError that names the call site instead of the shadow."
draft: false
tags:
  - python sys.path
  - python -m
  - module shadowing
  - import resolution
  - agent tooling
  - python packaging
  - cpython
cover:
  image: /images/agent-syspath-shadowed-import-2026.png
  alt: "Cover diagram titled 'Which json did you import?' showing python -m tools.runner resolving repo/json.py with MARKER REPO-SHADOW-json and no dumps, beside python tools/runner.py resolving /usr/lib/python3.12/json/__init__.py with dumps present; sys.path[0] reads repo for the module arm and repo/tools for the script arm."
  caption: "Same repository, same working directory: only the invocation shape changes sys.path[0] and the file that answers import json. Built from the 17-cell matrix reported in the article."
  relative: false
  hidden: false
images:
  - /images/agent-syspath-shadowed-import-2026.png
schema: schema-agent-syspath-shadowed-import-2026
---

From a repository root, `python -m tools.runner` imported the repository's own `json.py`. Running `python tools/runner.py` in the same checkout, with the same files on disk, imported the standard library's `json` instead. Both commands exited 0, both directories existed, and no line of code changed between them — only the shape of the command.

This is not the same failure as a harness that reports a directory it never entered. In the earlier [cwd experiment](/posts/agent-shell-cwd-state-leak-2026/) the declared directory was wrong, and a relative write landed somewhere else; here the directory is right in every arm, and the only variable is how CPython is invoked. That single choice decides what `sys.path[0]` contains, and therefore which file answers an ordinary `import json`.

## The rule, in one table

CPython's command-line reference states the rule in three separate places, which is why it is easy to know two thirds of it. For `-m`: "the current directory will be added to the start of `sys.path`". For `-c`: "the current directory will be added to the start of `sys.path` (allowing modules in that directory to be imported as top level modules)". For a script path: "the directory containing that file is added to the start of `sys.path`" ([Python command line](https://docs.python.org/3/using/cmdline.html)). The module tutorial says the same thing from the other end: the script's directory goes "at the beginning of the search path, ahead of the standard library path" ([The module search path](https://docs.python.org/3/tutorial/modules.html#the-module-search-path)).

The same rule is listed in one place on the `sys` page, shape by shape: "python -m module command line: prepend the current working directory", "python script.py command line: prepend the script's directory", and for "python -c code and python (REPL) command lines: prepend an empty string, which means the current working directory". With `-P`, `-I` or `PYTHONSAFEPATH`, the same page says `sys._path0` "is None and sys.path is left unchanged" ([sys](https://docs.python.org/3/library/sys.html)). That name is the internal name for the entry; the command-line reference describes the same override as `-P`, added in 3.11 ([Python command line](https://docs.python.org/3/using/cmdline.html)). The `sys` page marks `sys._path0` itself as added in 3.15.3, so the version-independent observable is `sys.path[0]`, which is what every cell here reads (the 3.12.3 build measured here also exposes `sys._path0`, empty for the `-c` shape).

| Invocation | First `sys.path` entry | What wins a name collision |
|---|---|---|
| `python tools/runner.py` | the script's directory, `tools/` | files in `tools/` |
| `python runner.py` from `tools/` | `tools/` | files in `tools/` |
| `python -m tools.runner` | the working directory | files in the working directory |
| `python -c 'import json'` | the working directory (`''`) | files in the working directory |
| interactive interpreter | the working directory | files in the working directory |
| `venv/bin/depcheck` | the script's directory, `venv/bin` | files in `venv/bin` |
| any of the above plus `-P`, `-I` or `PYTHONSAFEPATH=1` | nothing is prepended | the stdlib and `site-packages` |

An installed console script is the same script rule in disguise: the wrapper in `venv/bin` is the script, so its own directory becomes the first entry and the directory you happen to stand in is not on the path ahead of the library.

## The measured matrix

The fixture was a repository containing `json.py` with `MARKER = "REPO-SHADOW-json"` and nothing else, a `depkit.py` shadowing the name of an installed package, `tools/runner.py`, and a probe that reads `json.__file__`, `getattr(json, "MARKER", None)`, `hasattr(json, "dumps")`, the installed or repository `depkit` marker, and `sys.path[0]` verbatim. A clean virtual environment (`venv --without-pip`, CPython 3.12.3, Linux x86_64) held a synthetic `depkit` package in its `purelib` and a hand-written `venv/bin/depcheck` console script. Every child process had all `PYTHON*` variables removed and only the arm's own environment applied, so no arm depended on `PYTHONPATH`.

Seventeen matrix cells ran three times each, and every cell was byte-identical across its repetitions. An eighteenth arm, recorded separately, captures the failure shape. The representative cells:

| Arm | Shape, cwd | `json.__file__` | Marker | `dumps` | `sys.path[0]` |
|---|---|---|---|---|---|
| A1 | `python repo/tools/runner.py`, cwd parent | `/usr/lib/python3.12/json/__init__.py` | none | True | `repo/tools` |
| A2 | `python runner.py`, cwd `repo/tools` | `/usr/lib/python3.12/json/__init__.py` | none | True | `repo/tools` |
| A3 | `python -m tools.runner`, cwd repo root | `repo/json.py` | `REPO-SHADOW-json` | False | `repo` |
| A4 | `python -m tools.runner`, cwd `repo/tools` | `/usr/lib/python3.12/json/__init__.py` | none | True | `repo/tools` |
| A5 | `python -c 'import cwdprobe'`, cwd repo root | `repo/json.py` | `REPO-SHADOW-json` | False | `''` |
| B1 | `-P -m tools.runner`, cwd repo root | `/usr/lib/python3.12/json/__init__.py` | none | True | `/usr/lib/python312.zip` |
| C1 | `-I -m tools.runner`, cwd repo root | `/usr/lib/python3.12/json/__init__.py` | none | True | `/usr/lib/python312.zip` |
| D1 | `PYTHONSAFEPATH=1 python -m tools.runner` | `/usr/lib/python3.12/json/__init__.py` | none | True | `/usr/lib/python312.zip` |
| E1 | `venv/bin/depcheck`, cwd repo root | `/usr/lib/python3.12/json/__init__.py` | none | True | `venv/bin` |

The `depkit` column moved with the same split. In A3 and A5 the imported `depkit` was `REPO-SHADOW-depkit`; in A1, A2, A4, B1, C1, D1 and E1 it was `INSTALLED-depkit`. One invocation shape, two collisions, both resolved by path order rather than by anything in `import` itself.

The `-P`, `-I` and `PYTHONSAFEPATH=1` arms report `/usr/lib/python312.zip` as the first entry — a placeholder for "the stdlib zip, if one exists", not a real file on this host. That value is the observable form of "no prepend": the current directory or the script directory is simply absent from the front of the path.

## Exit 0 is not the same as correct

The `-m` arm exited 0. It never called `json.dumps`, so the shadow's missing attributes caused no error; it printed the marker and finished. A test that only asserts its own happy path can therefore run against the wrong module and stay green. The failure appears later, at the first call site that expects a real stdlib function:

```text
Traceback (most recent call last):
  File "<string>", line 1, in <module>
AttributeError: module 'json' has no attribute 'dumps'
```

That traceback came from `python -c 'import json; json.dumps({"a": 1})'` in the repository root, exit code 1. It names the call site and the attribute. It does not name `repo/json.py`, because the import succeeded; the module it imported was simply not the one the code meant. The reader's instinct is to look for a broken library install, while the file that caused the error is in the working directory and was never opened.

The silent version is worse in a different way. If the shadow defines the handful of names the code actually uses — a `loads`, a `dumps`, a constant — nothing raises, the wrong implementation returns a plausible value, and the test that was supposed to catch it is the test that passes. The only evidence left is the path in `module.__file__`.

## Why the harness moves the result

The same commit can be green in one place and broken in another because each harness picks a different shape and a different directory:

- **`-m` from the root.** The shape used in the opening example, and the one that puts the repository root first. `python -m tools.runner` needs `tools` to be importable from the working directory: a regular package with `tools/__init__.py`, or a namespace package ([import system](https://docs.python.org/3/reference/import.html#namespace-packages)), which works without one (re-checked 2026-12-23: deleting `tools/__init__.py` still ran `-m tools.runner`, imported `repo/json.py`, exited 0).
- **`-m` from inside the package.** Arm A4 shows the escape: the same module, invoked with `cwd=repo/tools`, gets `tools/` as the prepended entry and the repo-root `json.py` is no longer ahead of the stdlib. The invocation is identical; the working directory is not.
- **A console script.** `venv/bin/depcheck` prepends `venv/bin`, so running the installed command from the repository root does not see the repository shadow at all (E1). A CI job that calls the installed entry point and a developer who calls `-m` are running different import graphs.
- **A tail `.pth` entry.** The fixture also carried a `rockb_editable.pth` file pointing at the repository root, as a stand-in for an editable install. `site` documents `.pth` contents as "additional items (one per line) to be appended to `sys.path`" ([site](https://docs.python.org/3/library/site.html)); in these arms the entry landed after the stdlib and `site-packages`, so arm F1 — `-c` from outside the repository — still imported the stdlib. A tail entry makes repository modules importable; it cannot put them ahead of the stdlib, so an editable install is not by itself a shadowing risk. This cell is a path-ordering observation, not a clean editable-install measurement.
- **An inherited `PYTHONSAFEPATH=1`.** The host used for this run exports `PYTHONSAFEPATH=1` to its own shells. The first fixture attempt inherited it and every arm reported the stdlib, including the `-m` arms that shadow on a clean environment. The effect was not absent; it was switched off by an environment variable the harness set before the command was written. That is worth knowing in both directions: a harness may hide the bug, and the same repository may behave differently under a harness that does not.
- **A different `cwd` in a tool call.** A wrapper that pins the child's working directory to the workspace root, or to the repository root, changes which of the two shapes is in play without changing the command string. The earlier [cwd experiment](/posts/agent-shell-cwd-state-leak-2026/) covers the case where the pinned directory is not the declared one; this one covers the case where the directory is right and the command shape still disagrees.

The [argv and environment limit](/posts/agent-tool-argv-env-size-limit-2026/) and the [workspace path boundary](/posts/agent-workspace-path-boundary-2026/) are the other two places where a tool call's environment, rather than its text, decides what the process does. The [newline normalisation](/posts/agent-write-newline-normalization-2026/) case is the same family for file content.

## The cheap guard: read `__file__`

One assertion at the import site turns a silent substitution into a startup failure. Compare the resolved file against the prefix that is allowed to provide that module:

```python
import json
import sys
from pathlib import Path

origin = Path(json.__file__).resolve()
allowed = Path(sys.base_prefix, "lib").resolve()
assert origin.is_relative_to(allowed), f"json came from {origin}, not the stdlib"
```

For a third-party dependency, swap the allowed prefix for the environment's `site-packages` (or the specific distribution's location from `importlib.metadata`). The point is not the exact prefix; it is that the assertion names the file that was actually imported, so the traceback starts at the real cause. It costs one `Path.resolve()` per guarded module and works on every Python 3 version that has [`is_relative_to`](https://docs.python.org/3/library/pathlib.html#pathlib.PurePath.is_relative_to), added in 3.9; use `str(origin).startswith(...)` before that.

A second, cheaper habit covers modules you cannot edit: log `sys.path[0]` and the `__file__` of the module you care about once per run, in the same place you log the command line. If the log says `repo/json.py`, the run is already suspect, whatever the exit code says.

## When `-P` is the right hammer

`-P` removes the prepend without touching anything else; `-I` is the heavier form, since isolated mode implies `-P`, ignores all `PYTHON*` environment variables and also skips the user site directory ([Python command line](https://docs.python.org/3/using/cmdline.html)). `-P` requires 3.11; `-I` dates from 3.4, so on older interpreters it is the only one of the two available.

They also cost something real: with no prepend, `python -m tools.runner` can no longer import the `tools` package from the checkout, and a source-tree workflow that relies on `PYTHONPATH` stops working. `-P` is the right guard for a deployed console script or a CI step that should import only installed code. For a development loop that runs from the checkout, the `__file__` assertion is usually the better trade: keep the convenient shape, but make a wrong resolution loud.

## Reproduce it in ten lines

The following is the smallest version of arm A1/A3/A5. It was run on 2026-12-23 on CPython 3.12.3, Linux x86_64, with `PYTHONPATH` and `PYTHONSAFEPATH` removed, and produced the paths and markers in the table above. It is a private local author check, not a downloadable dataset; the commands are the fixture.

```bash
mkdir -p /tmp/shadow/tools && cd /tmp/shadow
printf 'MARKER = "REPO-SHADOW-json"\n' > json.py
printf 'import json, sys\nprint(json.__file__, getattr(json, "MARKER", None), repr(sys.path[0]))\n' > tools/runner.py
touch tools/__init__.py

env -u PYTHONPATH -u PYTHONSAFEPATH python3 tools/runner.py   # stdlib/json/__init__.py None '.../tools'
env -u PYTHONPATH -u PYTHONSAFEPATH python3 -m tools.runner  # .../json.py REPO-SHADOW-json '...'
env -u PYTHONPATH -u PYTHONSAFEPATH python3 -P -c 'import json; print(json.__file__)'  # stdlib
```

If the `-m` line does not print your `json.py`, check the environment before doubting the mechanism: an exported `PYTHONSAFEPATH` or a `PYTHONPATH` can remove or reorder the prepend.

## Checklist for agent tooling

- Pick one invocation shape and use it everywhere: agent tool, CI step, and local script should not disagree between `-m` and a console script.
- Never name a repository file after a stdlib module or an installed dependency. `json.py`, `types.py`, `queue.py`, `logging.py` and `random.py` are the usual collisions, but any shared name behaves the same way.
- Log `sys.path[0]` and `module.__file__` for the module under test at least once per run.
- Assert the resolved origin for modules where a substitution would be expensive to debug.
- Treat an inherited `PYTHONSAFEPATH=1` as part of the environment you record, not as a constant.
- Prefer `-P` for installed entry points and the assertion for source checkouts; `-I` is for when the environment itself is untrusted.

## Limits

One interpreter version (CPython 3.12.3) on Linux x86_64; no Windows or macOS measurement, and no second version to test whether a version split changes the result. The `depkit` package and its console script were synthesized in the virtual environment rather than installed from an index, so the claim is about path ordering, not about any specific package. The `.pth` entry was present in the single environment used by every arm, which makes arm F1 a path-ordering observation rather than a clean editable-install cell; it cannot reorder anything ahead of the stdlib, and `sys.path[0]` was read directly per arm, so the A1/A2 versus A3/A5 contrast is unaffected. None of this is new CPython behaviour — the command-line reference describes it, and `-P` alone dates from 3.11 — and no claim is made here about how common the collision is in other repositories.

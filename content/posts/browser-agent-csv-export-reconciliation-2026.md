---
title: "Did Your Browser Agent Export Every Selected Row?"
description: "Check a browser agent’s CSV against IDs saved before download. Catch missing rows and duplicates even when the row count matches."
date: 2026-12-29T00:25:57Z
draft: false
tags: ["browser agents", "CSV", "Python", "data validation"]
schema: schema-browser-agent-csv-export-reconciliation-2026
cover:
  image: /images/browser-agent-csv-export-reconciliation-2026.png
  alt: "Four selected IDs beside four CSV records. The CSV repeats 0102 where the selection shows 0108."
  relative: false
  hidden: false
  hiddenInSingle: false
---

Compare the IDs in the CSV with the IDs you saved from the browser selection **before download**. A row count alone would have cleared the file in the cover image. It has four records for four checked boxes, but an importer would see `0102` twice and never see `0108`.

If the agent brought back only a file and a screenshot saying “4 selected,” hold the import. You can count the records, but you can't tell which four belong there.

## Save the selection across pages

Save the raw source of the [two-page mock](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/selection.html) as `selection.html` and open it locally in your browser. On page 1, `0017` and `0024` are checked. Click **Page 2** to see `0102` and `0108` checked. Return to page 1 and the original checks are still there. The [browser observations](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/browser-selection.json) record that round trip in headless Chrome.

For a small, fixed list like this, read each checked row's stable ID on every page, then confirm the list against the intended selection. Save it as a [manifest](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/expected-ids.json), a separate file that stays with this export attempt:

```json
["0017", "0024", "0102", "0108"]
```

“Select all matching” needs a different check. For example, [AG Grid's server-side selection model](https://www.ag-grid.com/javascript-data-grid/server-side-model-selection/) allows selection of rows the grid hasn't loaded. Ask the application for an authorized list of IDs from the same saved selection, including any exclusions. If all you have is a filter and today's results, you can't reconstruct yesterday's selection from them.

When choosing a tool, follow the [browser agent comparison's advice on testing your own tasks](/posts/ai-browser-agents-comparison-2026/). Give each candidate a two-page selection and ask it to show the checked IDs before it clicks Export. Can you inspect the first page's choices after the agent has moved on?

## Two wrong files passed the count check

A Python client read the checked IDs from the static HTML and closed the manifest before requesting any CSV. Each link served a prepared file independent of the checkboxes. All six local HTTP transfers returned 200 and the advertised number of bytes. This tested the handoff check, not a browser download manager or a commercial agent.

| File or condition | Record count | Missing | Extra | Decision |
|---|---|---|---|---|
| [Shuffled rows](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/exports/shuffled.csv) | 4, passes | None | None | Release for membership |
| [Page 2 only](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/exports/visible-only.csv) | 2, fails | `0017`, `0024` | None | Hold |
| [Duplicate](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/exports/duplicate.csv) | 4, passes | `0108` | `0102` | Hold |
| [Wrong filter](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/exports/wrong-filter.csv) | 4, passes | `0017`, `0108` | `0092`, `17` | Hold |
| Shuffled file without manifest | 4, no comparison | Unknown | Unknown | Hold |
| [Unclosed quote](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/exports/malformed.csv) | Invalid CSV | Unknown | Unknown | Hold |

The wrong-filter file shows why IDs should stay as text. Both `17` and `0017` appear in the mock, but only `0017` is checked. Converting them to integers would hide that substitution.

There's a second counting trap in the good file. The note for `0017` spans two lines inside quotes. Counting lines after the header gives five, even though there are only four records. [Python's CSV reader](https://docs.python.org/3.12/library/csv.html) returns strings by default. Open the file with `newline=''` so the parser handles the embedded line break.

## Check a file before import

Save [reconcile.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/reconcile.py), the manifest and the duplicate CSV in one directory. Run this with Python 3.12:

```sh
python3 reconcile.py duplicate.csv expected-ids.json
```

Look for `count_match: true` alongside `status: mismatch`. The checker reports one missing `0108` and one extra `0102`. Deleting the duplicate would still leave you short a row. Check the selection and export scope, then request a replacement file.

The checker uses [Counter subtraction](https://docs.python.org/3.12/library/collections.html#collections.Counter) in both directions. Each subtraction keeps only positive differences, so a second copy of a selected ID appears in the extra list. Moving a row changes neither count.

```python
from collections import Counter

expected, actual = Counter(expected_ids), Counter(actual_ids)
missing = sorted((expected - actual).elements())
extra = sorted((actual - expected).elements())
```

The script expects a UTF-8, comma-separated file with exactly one `record_id` column, consistent row widths and nonblank IDs. Each selected ID must identify one output row. If an order exports as several line items, capture unique line-item IDs instead. An order ID alone won't tell you which item disappeared.

To replay the [six recorded cases](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/results.json), put [run_fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-csv-export-reconciliation-2026/run_fixture.py) beside the checker and `selection.html`. Save the five linked CSVs under `exports/` with their original names. On Linux, run the following in that directory with a fresh output path:

```sh
PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 python3 run_fixture.py ./trial
```

## When to release the CSV

Allow the import on membership grounds only for `match` (exit 0) **and** a complete manifest tied to that export. The script can't tell if someone copied only page 2 into a perfectly valid JSON list. If both the capture and the export skip page 1, they will agree.

Hold `mismatch` (1) for investigation. For `unknown` (2), recover independent selection evidence or repeat the selection and export together. For `invalid_csv` (3), check the file and its format before trying again.

Even a match leaves the other columns unchecked. A file with yesterday's balances under today's selected IDs would pass. If the next system relies on those balances, verify them against the required snapshot separately.

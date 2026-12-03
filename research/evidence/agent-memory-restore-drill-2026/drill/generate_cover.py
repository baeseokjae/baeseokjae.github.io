#!/usr/bin/env python3
"""Draw the article cover straight from drill/results.json (no paid generator).

One panel, one row per rebuild path, two bars per row: recall@3 (blue) and
top-1 (orange). The namespace-dropped row shows a full blue bar next to a
short orange one, which is the article's point.

The canvas is 720 px wide on purpose: at a 340-360 px mobile article width the
image scales by about 0.5, so the 26 px row labels stay near 13 CSS px instead
of shrinking to 4-5 px on a 1240 px canvas.
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[3] / "static/images/agent-memory-restore-drill-2026.png"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

W, H = 720, 780
BG = (255, 255, 255)
INK = (24, 30, 38)
MUTED = (95, 105, 118)
BLUE = (52, 92, 172)
ORANGE = (198, 126, 32)
BAD = (176, 58, 46)
GRID = (228, 232, 238)

LABELS = {
    "baseline": "baseline",
    "control_text_reexport": "control re-embed",
    "A_text_only_no_reembed": "A: no re-embed",
    "B1_crossmodel_into_768_table": "B1: wrong width",
    "B2_rebuilt_at_384_other_model": "B2: rebuilt 384",
    "C_namespace_dropped": "C: no namespace",
}

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)
f_title = ImageFont.truetype(BOLD, 27)
f_sub = ImageFont.truetype(FONT, 16)
f_lab = ImageFont.truetype(BOLD, 26)
f_val = ImageFont.truetype(BOLD, 24)
f_leg = ImageFont.truetype(FONT, 18)
f_tick = ImageFont.truetype(FONT, 14)
f_note = ImageFont.truetype(FONT, 15)

res = json.loads((HERE / "results.json").read_text())
scen = {s["scenario"]: s for s in res["scenarios"]}
order = ["baseline", "control_text_reexport", "A_text_only_no_reembed",
         "B1_crossmodel_into_768_table", "B2_rebuilt_at_384_other_model",
         "C_namespace_dropped"]

d.text((24, 20), "Agent memory restore drill", font=f_title, fill=INK)
d.text((24, 56), "20 facts, 2 namespaces, 10 probes", font=f_title, fill=INK)
d.text((24, 100), "Local Ollama, exact cosine scan. Each bar counts probes out of 10.",
       font=f_sub, fill=MUTED)

# Legend
d.rectangle([24, 138, 46, 156], fill=BLUE)
d.text((54, 136), "recall@3: correct record in top 3", font=f_leg, fill=INK)
d.rectangle([24, 165, 46, 183], fill=ORANGE)
d.text((54, 163), "top-1: first answer correct", font=f_leg, fill=INK)

bar_x, bar_w = 296, 300
row_top, row_gap = 208, 78
bar_h, bar_offset = 24, 32

for g in range(0, 11, 5):
    gx = bar_x + int(bar_w * g / 10)
    d.line([(gx, row_top - 12), (gx, row_top + row_gap * 5 + 52)], fill=GRID, width=1)
    d.text((gx - 7, row_top + row_gap * 5 + 60), str(g), font=f_tick, fill=MUTED)

for i, name in enumerate(order):
    s = scen[name]
    y = row_top + i * row_gap
    d.text((24, y + 24), LABELS[name], font=f_lab, fill=INK)
    for j, (key, colour) in enumerate((("recall_at_3_count", BLUE),
                                       ("top1_correct_count", ORANGE))):
        value = s[key]
        by = y + j * bar_offset
        if value is None:
            continue
        wpx = int(bar_w * value / 10)
        fill = BAD if (name == "C_namespace_dropped" and key == "top1_correct_count") else colour
        d.rectangle([bar_x, by, bar_x + max(wpx, 3), by + bar_h], fill=fill)
        d.text((bar_x + bar_w + 12, by - 1), f"{value}/10", font=f_val, fill=INK)
    if name == "B1_crossmodel_into_768_table":
        d.text((bar_x, y + 4), "ValueError: table is 768-dim,", font=f_leg, fill=ORANGE)
        d.text((bar_x, y + 26), "the encoder returned 384 floats", font=f_leg, fill=ORANGE)

d.text((24, 690), "Scenario A: 20 rows imported, 0 with vectors, no exception raised.", font=f_note, fill=MUTED)
d.text((24, 714), "Scenario C: right record still in the top 3; the wrong workspace answers first in 6 of 10.", font=f_note, fill=MUTED)
d.text((24, 738), "Measured 2026-12-03 by drill/drill.py; per-probe ranks in drill/results.json.", font=f_note, fill=MUTED)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT)
print(OUT, img.size)

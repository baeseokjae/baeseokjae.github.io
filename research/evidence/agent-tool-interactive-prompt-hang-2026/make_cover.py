#!/usr/bin/env python3
"""Render the cover for agent-tool-interactive-prompt-hang-2026.

Every value drawn comes from matrix.csv in this directory: the shape and mode
labels, and each cell's recorded outcome (blocked to the budget, exit 0 with
empty output, or exit 6 ENXIO). No number is invented and no product is
measured. Run with an interpreter that has Pillow:

    python3 make_cover.py ../../../../static/images/agent-tool-interactive-prompt-hang-2026.png
"""
import csv
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, "cover.png")

F = "/usr/share/fonts/truetype/dejavu/"
f_title = ImageFont.truetype(F + "DejaVuSans-Bold.ttf", 44)
f_sub = ImageFont.truetype(F + "DejaVuSans.ttf", 22)
f_row = ImageFont.truetype(F + "DejaVuSans-Bold.ttf", 22)
f_cell = ImageFont.truetype(F + "DejaVuSansMono-Bold.ttf", 20)
f_small = ImageFont.truetype(F + "DejaVuSansMono.ttf", 17)
f_foot = ImageFont.truetype(F + "DejaVuSans.ttf", 18)

W, H = 1600, 1000
INK = (24, 32, 44)
GREY = (96, 106, 120)
RED = (176, 24, 24)
AMBER = (168, 108, 0)
BLUE = (32, 74, 150)
LINE = (206, 212, 220)
MARGIN = 64

SHAPES = [("S1_inherited", "S1  inherited fd 0"),
          ("S2_held_pipe", "S2  held pipe"),
          ("S3_devnull", "S3  /dev/null"),
          ("S4_tty_devnull", "S4  tty + /dev/null"),
          ("S5_tty_terminal", "S5  tty + terminal")]
MODES = [("stdin", "reads stdin"), ("bashread", "bash read"), ("devtty", "opens /dev/tty")]

rows = list(csv.DictReader(open(os.path.join(HERE, "matrix.csv"))))
first = {}
for r in rows:
    first.setdefault((r["shape"], r["mode"]), r)


def verdict(r):
    if r["still_running_at_budget"] == "True":
        return "blocked %s s" % r["elapsed_s"][:4], RED
    if r["exit_code"] == "0":
        return "exit 0, %s B" % r["stdout_bytes"], AMBER
    return "exit %s  ENXIO" % r["exit_code"], BLUE


img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, 10], fill=INK)

d.text((MARGIN, 56), "The tool call that waits forever", font=f_title, fill=INK)
d.text((MARGIN, 112), "5 stdin shapes x 3 commands x 5 trials, one Linux host, 2.0 s budget per trial",
       font=f_sub, fill=GREY)

x0 = MARGIN + 300
colw = (W - MARGIN - x0) // 3
y = 170
for i, (_, label) in enumerate(MODES):
    d.text((x0 + i * colw + 14, y), label, font=f_row, fill=INK)
y += 40
d.line([MARGIN, y, W - MARGIN, y], fill=LINE, width=2)
y += 16

for skey, slabel in SHAPES:
    d.text((MARGIN, y + 10), slabel, font=f_row, fill=INK)
    for i, (mkey, _) in enumerate(MODES):
        text, colour = verdict(first[(skey, mkey)])
        cx = x0 + i * colw
        d.rounded_rectangle([cx, y, cx + colw - 18, y + 46], radius=8,
                            fill=colour, outline=None)
        d.text((cx + 14, y + 13), text, font=f_cell, fill="white")
    y += 62

y += 8
d.line([MARGIN, y, W - MARGIN, y], fill=LINE, width=2)
y += 22
legend = [("blocked to the budget, zero bytes anywhere", RED),
          ("exit 0 with empty output", AMBER),
          ("exit 6, No such device or address", BLUE)]
for text, colour in legend:
    d.rounded_rectangle([MARGIN, y + 4, MARGIN + 26, y + 26], radius=5, fill=colour)
    d.text((MARGIN + 40, y + 4), text, font=f_foot, fill=GREY)
    y += 36

d.text((MARGIN, H - 96), "Same prompt, three descriptors: the harness never looked at fd 0.",
       font=f_sub, fill=INK)
d.text((MARGIN, H - 58), "Fixture output, not a product survey. Linux 7.0.0-1020-oracle aarch64, CPython 3.12.13, bash.",
       font=f_small, fill=GREY)

os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
img.save(OUT, "PNG", optimize=True)
print(OUT, os.path.getsize(OUT))

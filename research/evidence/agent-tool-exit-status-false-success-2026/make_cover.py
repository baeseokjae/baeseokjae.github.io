#!/usr/bin/env python3
"""Render the cover for agent-tool-exit-status-false-success-2026.

Every value drawn comes from status_matrix_result.json (same directory): the
row names, the true exit status and each shape's reported return code. No
number is invented and no product is measured.
"""
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = json.load(open(os.path.join(HERE, "status_matrix_result.json")))["rows"]
TRUE_STATUS = None  # read from the bare row below

F = "/usr/share/fonts/truetype/dejavu/"
f_title = ImageFont.truetype(F + "DejaVuSans-Bold.ttf", 46)
f_sub = ImageFont.truetype(F + "DejaVuSans.ttf", 23)
f_small = ImageFont.truetype(F + "DejaVuSans.ttf", 20)
f_row = ImageFont.truetype(F + "DejaVuSans-Bold.ttf", 21)
f_mono = ImageFont.truetype(F + "DejaVuSansMono.ttf", 17)
f_monob = ImageFont.truetype(F + "DejaVuSansMono-Bold.ttf", 18)
f_foot = ImageFont.truetype(F + "DejaVuSans.ttf", 18)

W, H = 1600, 1000
INK = (24, 32, 44)
GREY = (96, 106, 120)
RED = (183, 28, 28)
GREEN = (27, 94, 32)
LINE = (208, 214, 222)
MARGIN = 64

by = {r["shape"]: r for r in ROWS}
TRUE_STATUS = by["bare"]["reported_returncode"]

LABEL = {
    "pipe_tee": ("tee", "cmd 2>&1 | tee log.txt"),
    "pipe_tail": ("tail", "cmd 2>&1 | tail -5"),
    "pipe_head": ("head", "cmd 2>&1 | head -1"),
    "pipe_grepc": ("grep -c", "cmd 2>&1 | grep -c Traceback"),
    "background": ("background", "cmd &"),
    "or_true": ("|| true", "cmd || true"),
    "semicolon_echo": ("; echo", "cmd; echo done"),
    "set_e_pipe": ("set -e + pipe", "set -e; cmd 2>&1 | tee"),
    "timeout_wrap": ("timeout wrap", "timeout 30 bash -c 'cmd | tee'"),
    "venv_prefix_pipe": ("venv prefix + pipe", "VENV=... cmd 2>&1 | tee"),
    "bare": ("bare", "cmd"),
    "redirect_all": ("redirect both", "cmd > log.txt 2>&1"),
    "redirect_stdout_only": ("stdout only", "cmd > log.txt"),
    "pipefail_pipe": ("pipefail", "set -o pipefail; cmd | tee"),
    "piped_in_pipefail_subshell": ("pipefail in bash -c", "bash -c 'set -o pipefail; cmd | tee'"),
    "subprocess_no_shell": ("no shell", "subprocess.run([...])"),
}
FALSE = [k for k in LABEL if by[k]["ok_rule_marks_success"]]
CORRECT = [k for k in LABEL if not by[k]["ok_rule_marks_success"]]
assert len(FALSE) == 10 and len(CORRECT) == 6, (len(FALSE), len(CORRECT))

img = Image.new("RGB", (W, H), (255, 255, 255))
d = ImageDraw.Draw(img)

d.text((MARGIN, 46), "One failed step, sixteen wrapper shapes", font=f_title, fill=INK)
d.text((MARGIN, 106), "The step exits 3 every time. What the harness is told depends on the wrapper.",
       font=f_sub, fill=GREY)
d.text((MARGIN, 140), "Measured fixture: 16 shapes x 1 command that exits 3. Red = harness rule ok = (exit == 0) marks it successful.",
       font=f_small, fill=GREY)

col_w = (W - 2 * MARGIN - 40) // 2
row_h = 84
top = 190
order = FALSE + CORRECT


def cell(x, y, shape, index):
    r = by[shape]
    name, cmd = LABEL[shape]
    ok = r["ok_rule_marks_success"]
    d.rounded_rectangle([x, y, x + col_w, y + row_h - 10], radius=10, outline=LINE, width=2)
    d.text((x + 16, y + 12), name, font=f_row, fill=INK)
    d.text((x + 16, y + 42), cmd, font=f_mono, fill=GREY)
    badge = f"exit {r['reported_returncode']}"
    tag = "ok" if ok else "fail"
    bw = d.textlength(badge, font=f_monob)
    tw = d.textlength(tag, font=f_small)
    d.text((x + col_w - 20 - bw, y + 12), badge, font=f_monob, fill=RED if ok else GREEN)
    d.text((x + col_w - 20 - bw - tw - 12, y + 14), tag, font=f_small, fill=RED if ok else GREEN)


for i, shape in enumerate(order):
    col = i // 8
    row = i % 8
    cell(MARGIN + col * (col_w + 40), top + row * row_h, shape, i)

# boundary between the two blocks: below the 8th red cell in column 1 and
# below the 2nd red cell in column 2, where the six correct shapes begin.
lx = MARGIN + col_w + 20
d.line([lx, top - 8, lx, H - 118], fill=(226, 230, 236), width=2)
d.line([MARGIN, top + 2 * row_h - 3, MARGIN + col_w, top + 2 * row_h - 3], fill=(226, 230, 236), width=2)

y_foot = H - 100
d.text((MARGIN, y_foot), f"True exit status in every row: {TRUE_STATUS}.  10 of 16 shapes reported 0; 6 reported {TRUE_STATUS}.",
       font=f_small, fill=INK)
d.text((MARGIN, y_foot + 28),
       "Fixture output from research/evidence/agent-tool-exit-status-false-success-2026/status_matrix_result.json - GNU bash 5.2.21, aarch64, 2026-12-04.",
       font=f_foot, fill=GREY)
d.text((MARGIN, y_foot + 54),
       "Shell and wrapper semantics only: no coding agent, harness or vendor product was run for this figure.",
       font=f_foot, fill=GREY)

out = os.path.join(HERE, "..", "..", "..", "static", "images",
                   "agent-tool-exit-status-false-success-2026.png")
img.save(os.path.abspath(out), optimize=True)
print("wrote", out, img.size)

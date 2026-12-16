#!/usr/bin/env python3
"""Render the article cover from results.json: live rows the export never copied.

First-party PIL chart, no network, no generated imagery. Values are read from
the same results.json the article cites, so the cover cannot drift from it.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = (14, 21, 30)
ACCENT = (232, 92, 72)
MUTED = (150, 165, 180)
LIGHT = (233, 238, 243)
DARK = (76, 82, 90)
W, H = 1200, 630
OUT = "static/images/agent-memory-offset-pagination-export-2026-presentation.png"


def font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def wrap(text, fnt, max_width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if fnt.getlength(trial) <= max_width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def main():
    results = Path(sys.argv[1] if len(sys.argv) > 1 else
                   "research/evidence/agent-memory-offset-pagination-export-2026/results.json")
    summary = json.loads(results.read_text())["summary"]

    def missing(scenario, arm):
        return summary[f"{scenario}|{arm}"]["missing_live_total"] / summary[f"{scenario}|{arm}"]["n"]

    panels = [
        ("One 100-row delete after page 1", "S1_single_delete", 100),
        ("A 100-row delete after every page", "S2_delete_each_page", 1400),
    ]
    arms = ["A", "B", "C"]
    labels = {
        "A": "A  OFFSET, autocommit",
        "B": "B  keyset (id > last)",
        "C": "C  one read transaction",
    }

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 44), "Live facts the export never copied", font=font(40, True), fill=LIGHT)
    d.text((60, 100),
           "5,000-row facts table, page size 100, WAL, 20 trials per arm. Mean rows live at the",
           font=font(21), fill=MUTED)
    d.text((60, 128),
           "end of the run that no page ever returned and no delete ever removed.",
           font=font(21), fill=MUTED)

    for i, (heading, scenario, scale) in enumerate(panels):
        x0 = 60 + i * 550
        d.text((x0, 190), heading, font=font(22, True), fill=LIGHT)
        base = 470
        for j, arm in enumerate(arms):
            y = 232 + j * 76
            value = missing(scenario, arm)
            bar = max(2, int(420 * value / scale))
            colour = ACCENT if value else DARK
            d.rounded_rectangle([x0, y, x0 + bar, y + 44], radius=4, fill=colour)
            d.text((x0 + 6, y + 10), labels[arm], font=font(20, True if value else False),
                   fill=BG if value else LIGHT)
            d.text((x0 + bar + 12, y + 10), f"{value:,.0f}", font=font(22, True), fill=LIGHT)

    d.line([60, 512, 1140, 512], fill=DARK, width=1)
    foot_font = font(19)
    footer = [
        "Arm A lost 100 live rows in 20 of 20 single-delete trials with exit code 0, while its row count still matched the 4,900 live rows.",
        "First-party fixture: SQLite 3.45.1, Python 3.12.3, one host, local file. Local fixture, not vendor data and not a benchmark.",
    ]
    y = 528
    for line in footer:
        for part in wrap(line, foot_font, 1080):
            d.text((60, y), part, font=foot_font, fill=MUTED)
            y += 26

    out = Path(OUT)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="PNG", optimize=True)
    print("wrote", out, img.size)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Render the cover for agent-file-watch-inode-swap-2026.

Deterministic: DejaVu fonts at fixed sizes, integer coordinates, no randomness,
no network, no external asset. Every string drawn is a literal in STRINGS.
Every number printed is a value recorded in raw-2026-12-21.json for this run:
6 of 6 inode-replacing file-path arms dead, 12 of 12 directory arms alive,
one IN_Q_OVERFLOW with 24,576 of 32,768 creates lost, ENOSPC at 95,817 watches
with max_user_watches 95,876 and 13 GB free.

Usage: python3 make_cover.py
"""

import os

from PIL import Image, ImageDraw, ImageFont

SLUG = "agent-file-watch-inode-swap-2026"
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = "/usr/share/fonts/truetype/dejavu/"

BG = (14, 17, 22)
FG = (232, 236, 241)
DIM = (140, 150, 162)
RED = (226, 96, 86)
GREEN = (108, 196, 132)
AMBER = (226, 176, 84)
PANEL = (24, 29, 36)
RULE = (58, 66, 78)

STRINGS = [
    "Atomic Saves Kill the Watch",
    "inotify on ext4 \u00b7 kernel 7.0.0-1020-oracle \u00b7 24 arms, 96 writes",
    "WATCH SHAPE",
    "EVENTS AFTER THE FIRST",
    "FILE PATH  +  inode-replacing save",
    "dead: IN_IGNORED, then 0 watches",
    "PARENT DIR  +  same save",
    "alive: IN_MOVED_TO, 1 watch held",
    "6 / 6 dead",
    "12 / 12 alive",
    "6 of 6 file-path arms died on write 1 and heard nothing on writes 2-4.",
    "12 of 12 directory arms delivered on all four writes.",
    "WATCH BUDGET: ENOSPC at 95,817 of 95,876 watches, 13 GB still free",
    "EVENT QUEUE: 1 IN_Q_OVERFLOW, 24,576 of 32,768 creates never reported",
    "measured on one host, one filesystem, non-root \u00b7 fixture output, not a vendor benchmark",
]


def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def main():
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    f_title = font("DejaVuSans-Bold.ttf", 52)
    f_sub = font("DejaVuSans.ttf", 22)
    f_hdr = font("DejaVuSans-Bold.ttf", 17)
    f_row = font("DejaVuSans-Bold.ttf", 23)
    f_meta = font("DejaVuSans.ttf", 21)
    f_small = font("DejaVuSans.ttf", 18)
    f_big = font("DejaVuSans-Bold.ttf", 34)

    d.text((64, 52), STRINGS[0], font=f_title, fill=FG)
    d.text((64, 120), STRINGS[1], font=f_sub, fill=DIM)
    d.line((64, 160, W - 64, 160), fill=RULE, width=2)

    # table header
    d.text((64, 182), STRINGS[2], font=f_hdr, fill=DIM)
    d.text((470, 182), STRINGS[3], font=f_hdr, fill=DIM)
    d.line((64, 210, W - 64, 210), fill=RULE, width=1)

    rows = [
        (226, STRINGS[4], STRINGS[5], RED, STRINGS[8]),
        (312, STRINGS[6], STRINGS[7], GREEN, STRINGS[9]),
    ]
    for top, left, right, colour, verdict in rows:
        d.rectangle((64, top - 12, W - 64, top + 62), fill=PANEL)
        d.rectangle((64, top - 12, 70, top + 62), fill=colour)
        d.text((88, top), left, font=f_row, fill=FG)
        d.text((470, top + 2), right, font=f_meta, fill=colour)
        d.text((W - 64 - d.textlength(verdict, font=f_big), top - 2), verdict, font=f_big, fill=colour)

    d.line((64, 400, W - 64, 400), fill=RULE, width=1)
    d.text((64, 418), STRINGS[10], font=f_small, fill=DIM)
    d.text((64, 444), STRINGS[11], font=f_small, fill=DIM)

    d.text((64, 490), STRINGS[12], font=f_meta, fill=AMBER)
    d.text((64, 522), STRINGS[13], font=f_meta, fill=AMBER)

    d.text((64, H - 54), STRINGS[14], font=f_small, fill=(104, 112, 124))

    out = os.path.abspath(os.path.join(HERE, "..", "..", "..", "static", "images", SLUG + ".png"))
    img.save(out, optimize=True)
    print(out)


if __name__ == "__main__":
    main()

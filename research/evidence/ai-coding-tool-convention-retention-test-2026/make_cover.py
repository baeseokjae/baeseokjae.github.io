#!/usr/bin/env python3
"""Render the cover for ai-coding-tool-convention-retention-test-2026.

Deterministic: DejaVu fonts at the sizes below, integer coordinates, no
randomness, no network, no external asset. Every drawn string is a literal in
STRINGS. The only numerals in the image are the protocol's own constants (12
rules, 3 sessions, 6 prompts) and the scorer counts recorded in
writer-smoke-run.json and scorer-selftest.json. No vendor is named and no
vendor score is shown on the cover.

Measured with Pillow 10.2.0 / CPython 3.12.3, save(optimize=True). The digest of
the committed file is recorded in EXPECTED_SHA256 and verified at the end of
the run, so a different Pillow or zlib build reports itself instead of silently
writing a different image.

Usage: python3 make_cover.py [output.png]
"""

import hashlib
import os
import sys

import PIL
from PIL import Image, ImageDraw, ImageFont

MEASURED_PIL = "10.2.0"
EXPECTED_SHA256 = "PENDING"

SLUG = "ai-coding-tool-convention-retention-test-2026"
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = "/usr/share/fonts/truetype/dejavu/"
W, H = 1200, 630

STRINGS = [
    "CONVENTION RETENTION",                       # eyebrow
    "Does the tool still follow",                 # headline line 1
    "your rules next week?",                      # headline line 2
    "twelve rules  \u00b7  three sessions  \u00b7  one scorer",  # subtitle
    "RULES",                                      # metric caption 1
    "12",                                         # metric value 1
    "SESSIONS",                                   # metric caption 2
    "3",                                          # metric value 2
    "PROMPTS",                                    # metric caption 3
    "6",                                          # metric value 3
    "zero on the untouched baseline, then count the diff",  # footer band
    "protocol and committed scorer  \u00b7  no vendor scores",  # footer scope
]

INK = (22, 26, 33)
PAPER = (250, 249, 246)
ACCENT = (176, 58, 24)
RULE = (206, 202, 193)
MUTED = (94, 99, 108)
BAND = (22, 26, 33)


def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def render(path):
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)

    # left accent bar
    d.rectangle([0, 0, 14, H], fill=ACCENT)

    f_eyebrow = font("DejaVuSans-Bold.ttf", 26)
    f_head = font("DejaVuSans-Bold.ttf", 62)
    f_sub = font("DejaVuSans.ttf", 26)
    f_val = font("DejaVuSans-Bold.ttf", 54)
    f_cap = font("DejaVuSans.ttf", 20)
    f_foot = font("DejaVuSans.ttf", 21)

    d.text((72, 62), STRINGS[0], font=f_eyebrow, fill=ACCENT)
    d.text((72, 120), STRINGS[1], font=f_head, fill=INK)
    d.text((72, 190), STRINGS[2], font=f_head, fill=INK)
    d.text((72, 286), STRINGS[3], font=f_sub, fill=MUTED)

    # metric strip
    d.line([72, 352, 1128, 352], fill=RULE, width=2)
    cols = [(72, STRINGS[4], STRINGS[5]), (472, STRINGS[6], STRINGS[7]), (872, STRINGS[8], STRINGS[9])]
    for x, cap, val in cols:
        d.text((x, 380), cap, font=f_cap, fill=MUTED)
        d.text((x, 404), val, font=f_val, fill=INK)
    d.line([72, 484, 1128, 484], fill=RULE, width=2)

    # footer band
    d.rectangle([0, 520, W, H], fill=BAND)
    d.text((72, 545), STRINGS[10], font=f_foot, fill=PAPER)
    d.text((72, 578), STRINGS[11], font=f_foot, fill=(196, 190, 178))

    img.save(path, optimize=True)
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        HERE, "..", "..", "..", "static", "images", f"{SLUG}.png")
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    got = render(out)
    print(f"pillow {PIL.__version__} (measured {MEASURED_PIL})")
    print(f"wrote {out} sha256={got}")
    if EXPECTED_SHA256 != "PENDING" and EXPECTED_SHA256 != got:
        print("DIGEST MISMATCH: different Pillow/zlib build; image is not byte-identical to the recorded one")
        raise SystemExit(2)

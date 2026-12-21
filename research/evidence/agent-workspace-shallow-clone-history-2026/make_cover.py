#!/usr/bin/env python3
"""Render the cover for agent-workspace-shallow-clone-history-2026.

Deterministic: standard Library fonts at the sizes below, integer coordinates,
no randomness, no network and no external asset. Every string that appears in
the image is a literal in the STRINGS list; every number printed is a value
recorded in matrix_raw.json for this fixture (rev-list --count HEAD 12 in the
full arm and 1 in the four shallow arms; 11 questions with a silent wrong
value, 4 loud questions across 11 question/arm cells, 1 pipeline row; and
git rev-parse --is-shallow-repository true x 4 / false x 1).

Rerunning it on the recorded environment reproduces the committed PNG
byte-for-byte: Pillow 10.2.0, zlib from CPython 3.12, save(optimize=True).
The digest of the committed file is recorded in EXPECTED_SHA256 and checked at
the end of the run, so a different Pillow or zlib build reports itself instead
of silently writing a different image.

Usage: python3 make_cover.py
"""

import hashlib
import os
import sys

import PIL
from PIL import Image, ImageDraw, ImageFont

# Pillow version this image was measured with. A different version may rasterise
# text or deflate the PNG differently; the digest check below catches that.
MEASURED_PIL = "10.2.0"
EXPECTED_SHA256 = "483bf4c9c26b848d841192c07d74ae5ad287995f903ad2a62b1eb999a993bc17"

SLUG = "agent-workspace-shallow-clone-history-2026"
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = "/usr/share/fonts/truetype/dejavu/"

# ---- every drawn string, in draw order ----------------------------------
STRINGS = [
    "Eleven Answers, One Commit",                                                # 0  title
    "One fixture repo, five clone shapes, sixteen history questions  \u00b7  git 2.43.0",  # 1  subtitle
    "COMMITS THE WORKSPACE ACTUALLY HOLDS",                                      # 2  card-strip caption
    "full",                                                                      # 3  arm label
    "depth1",                                                                    # 4  arm label
    "ci",                                                                        # 5  arm label
    "pr",                                                                        # 6  arm label
    "pr_all",                                                                    # 7  arm label
    "commits",                                                                   # 8  count unit
    "12",                                                                        # 9  full arm rev-list --count HEAD
    "1",                                                                         # 10 shallow arms rev-list --count HEAD
    "11",                                                                        # 11 silent rows
    "questions answered exit 0 with a value that differs from the full clone",    # 12
    "4",                                                                         # 13 loud questions
    "questions failed loudly \u2014 11 question/arm rows, exit 128 or 1",         # 14
    "pipeline row: fatal on stderr, prints 0, exit 0",                            # 15
    "git rev-parse --is-shallow-repository",                                      # 16 footer command
    "true  \u00d7 4 shallow arms",                                               # 17 footer result
    "false  \u00d7 full clone only",                                             # 18 footer result
    "measured on one fixture \u00b7 no model, no network",                        # 19 footer scope
]

W, H = 1200, 675
BG = (13, 17, 23)        # canvas
INK = (230, 237, 243)    # primary text
GREY = (139, 148, 158)   # secondary text
DIM = (110, 118, 129)    # captions
GOLD = (210, 153, 34)    # shallow arms, loud failures
GREEN = (63, 185, 80)    # full arm, silent answers
CARD = (22, 27, 34)      # card fill
RULE = (48, 54, 61)      # divider

F = {
    "title": ImageFont.truetype(FONTS + "DejaVuSans-Bold.ttf", 46),
    "sub": ImageFont.truetype(FONTS + "DejaVuSansMono.ttf", 19),
    "caption": ImageFont.truetype(FONTS + "DejaVuSansMono.ttf", 15),
    "arm": ImageFont.truetype(FONTS + "DejaVuSansMono-Bold.ttf", 21),
    "count": ImageFont.truetype(FONTS + "DejaVuSans-Bold.ttf", 40),
    "unit": ImageFont.truetype(FONTS + "DejaVuSansMono.ttf", 15),
    "row_number": ImageFont.truetype(FONTS + "DejaVuSans-Bold.ttf", 30),
    "row_text": ImageFont.truetype(FONTS + "DejaVuSansMono.ttf", 21),
    "foot": ImageFont.truetype(FONTS + "DejaVuSansMono.ttf", 18),
}

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

# gold rule across the top
d.rectangle([0, 0, W - 1, 5], fill=GOLD)

d.text((70, 58), STRINGS[0], font=F["title"], fill=INK)
d.text((70, 122), STRINGS[1], font=F["sub"], fill=GREY)
d.text((70, 196), STRINGS[2], font=F["caption"], fill=DIM)

# five clone arms: label, rev-list --count HEAD, unit
ARMS = [
    (STRINGS[3], STRINGS[9], GREEN),   # full   -> 12
    (STRINGS[4], STRINGS[10], GOLD),   # depth1 -> 1
    (STRINGS[5], STRINGS[10], GOLD),   # ci     -> 1
    (STRINGS[6], STRINGS[10], GOLD),   # pr     -> 1
    (STRINGS[7], STRINGS[10], GOLD),   # pr_all -> 1
]
for index, (label, count, accent) in enumerate(ARMS):
    x = 70 + 216 * index
    d.rounded_rectangle([x, 224, x + 194, 324], radius=10, fill=CARD, outline=accent, width=2)
    d.text((x + 18, 238), label, font=F["arm"], fill=accent)
    d.text((x + 18, 268), count, font=F["count"], fill=INK)
    d.text((x + 132, 282), STRINGS[8], font=F["unit"], fill=DIM)

# three result rows: number, then the sentence
d.text((70, 372), STRINGS[11], font=F["row_number"], fill=GREEN)
d.text((128, 378), STRINGS[12], font=F["row_text"], fill=INK)
d.text((70, 430), STRINGS[13], font=F["row_number"], fill=GOLD)
d.text((128, 436), STRINGS[14], font=F["row_text"], fill=INK)
d.text((70, 488), STRINGS[10], font=F["row_number"], fill=GOLD)
d.text((128, 494), STRINGS[15], font=F["row_text"], fill=INK)

# footer: the one question that reports the workspace condition
d.line([70, 552, 1130, 552], fill=RULE, width=1)
d.text((70, 572), STRINGS[16], font=F["foot"], fill=GREY)
d.text((70, 602), STRINGS[17], font=F["foot"], fill=GOLD)
d.text((70, 628), STRINGS[18], font=F["foot"], fill=GREEN)
d.text((631, 628), STRINGS[19], font=F["foot"], fill=DIM)

out = os.path.abspath(os.path.join(HERE, "..", "..", "..", "static", "images", SLUG + ".png"))
img.save(out, optimize=True)

data = open(out, "rb").read()
digest = hashlib.sha256(data).hexdigest()
print("Pillow %s (measured with %s)" % (PIL.__version__, MEASURED_PIL))
print("wrote %s (%d bytes, %dx%d)" % (out, len(data), W, H))
print("sha256 %s" % digest)
if digest != EXPECTED_SHA256:
    sys.exit(
        "digest differs from the committed cover (%s). Text rasterisation or PNG "
        "deflate changed in this environment; the image is still written but is not "
        "the published one." % EXPECTED_SHA256
    )
print("digest matches the committed cover byte-for-byte")

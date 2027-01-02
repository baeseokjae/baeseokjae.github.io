---
title: "Why a browser agent clicks beside the target"
description: "A screenshot point aimed at A1 hit B2. Use the crop origin and final image size to map the click to CSS pixels, or capture again if the page moved."
date: 2027-01-01
draft: false
slug: "browser-agent-screenshot-css-coordinate-check"
tags: ["Browser agents", "Chromium", "Browser automation", "Screenshots"]
schema: "schema-browser-agent-screenshot-css-coordinate-check"
cover:
  image: /images/browser-agent-screenshot-css-coordinate-check.png
  hidden: false
  hiddenInSingle: false
  alt: "On the 2× grid, sending image point (240, 160) directly hit B2. Mapping it to (120, 80) CSS pixels hit the intended A1."
---

The center of button A1 was at `(240, 160)` in a screenshot. Send those numbers straight to Chromium and the click lands on B2, one column right and one row down. The screenshot had twice as many pixels along each axis as the browser viewport. A1 was at `(120, 80)` in the units the mouse expected.

Before changing the agent's prompt, check what happens to the point after the agent picks it. **Map the point if you know which part of the current viewport the image represents. If the page moved after capture, discard the point and take a new screenshot.**

## Why dividing by two stopped working

The [Chrome DevTools Protocol mouse command](https://raw.githubusercontent.com/ChromeDevTools/devtools-protocol/master/pdl/domains/Input.pdl) takes CSS pixels measured from the top left of the main frame's viewport. [Playwright's mouse](https://playwright.dev/docs/api/class-mouse) uses the same units, but its [screenshot scale option](https://playwright.dev/docs/api/class-page#page-screenshot-option-scale) lets you choose CSS or device pixels. Check what your runner actually sends to the model before dividing by the device pixel ratio (DPR).

Consider a second target, B2. The runner cut an 800 × 520 pixel region out of the same size 2× screenshot and resized it to 300 × 260 pixels. B2's marker appeared at `(135, 100)` in that final image. Using that point directly hit A1. Dividing by two gave `(67.5, 50)`, just outside A1's left edge. Neither method accounted for where the crop began.

The crop started 60 CSS pixels from the left and 60 from the top of the viewport. It covered 400 × 260 CSS pixels. Each horizontal image pixel therefore represented 400/300 CSS pixels, while the vertical scale was one to one. Convert each distance first, then add the origin:

```text
x = 60 + 135 × 400 / 300 = 240
y = 60 + 100 × 260 / 260 = 160
```

That put the pointer at B2's center. The pair `(240, 160)` now meant a position in the viewport, not a location in the original PNG.

## Screenshot calibration card

Save the final image dimensions and the viewport rectangle it depicts alongside each frame. For an upright image without padding, measure `(u, v)` from the image's top-left edge. Use the crop's left and top offsets in viewport CSS pixels, or zero for both on a full viewport capture.

```text
x = left + u × cropWidthCSS  / imageWidthPx
y = top  + v × cropHeightCSS / imageHeightPx
```

| What you can verify | What to do before clicking |
| --- | --- |
| The full viewport still matches the image. | Use the point unchanged at 1:1. Divide by DPR only if both image-to-CSS ratios equal DPR. |
| You know the crop origin, its CSS size and the resized image dimensions. | Apply the two equations and check the live target. |
| The page scrolled, the target moved or an overlay appeared after capture. | Wait for the page to settle and capture again. Locate the target in the new image. |
| The transformation is unknown or the live hit disagrees. | Stop. Get a viewport capture with known geometry or use a verified element directly. |

For a button you can identify reliably by its role and name, an element action avoids this conversion. If you're deciding how much control to give the runner, the [browser-agent comparison for supervised sessions and code-driven exports](/posts/ai-browser-agents-comparison-2026/) covers that choice.

## Scrolling before capture vs. moving after it

After a scroll of 80 CSS pixels, a fresh viewport screenshot placed A2 at `(120, 80)` in viewport units. The mapped click hit A2. Adding the scroll distance would have counted it twice: the new picture already showed the scrolled page.

In a separate trial, the grid moved 120 CSS pixels right **after** capture. The image dimensions hadn't changed. The old B2 point now fell on A2, so the runner recorded the hit test and withheld the click. A fresh trial with the grid already shifted found B2 at `(360, 160)`.

## Replay the button grid

Save the [inert grid](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-screenshot-css-coordinate-check/grid.html) as `grid.html` and the [replay script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-screenshot-css-coordinate-check/replay.mjs) as `replay.mjs` in one directory. With Node.js and Chromium on your path, run this there using a writable scratch directory:

```sh
TMPDIR="$(mktemp -d)" node replay.mjs my-trace.json
```

The [recorded trace](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/browser-agent-screenshot-css-coordinate-check/results.json) used headless Chromium 159.0.8154.112 and Node.js v24.24.0 on Linux, with a 640 × 420 CSS pixel viewport. The script read a colored center marker from the image. It checked the expected center separately against the button's [bounding rectangle](https://drafts.csswg.org/cssom-view/#dom-element-getboundingclientrect). No model chose the points.

Each cell shows the button under the candidate point according to [elementFromPoint](https://drafts.csswg.org/cssom-view/#dom-document-elementfrompoint), followed by the horizontal and vertical error in CSS pixels relative to the live target center. “None” means the hit had no button ancestor.

| Frame → target | Raw | Divide by DPR | Mapped |
| --- | --- | --- | --- |
| 1× → A1 | A1 (0, 0) | A1 (0, 0) | A1 (0, 0) |
| 2× → A1 | B2 (+120, +80) | A1 (0, 0) | A1 (0, 0) |
| Resized crop → B2 | A1 (−105, −60) | None (−172.5, −110) | B2 (0, 0) |
| After scroll → A2 | B3 (+120, +80) | A2 (0, 0) | A2 (0, 0) |
| Stale → B2 | C4 (+120, +160) | A2 (−120, 0) | A2 (−120, 0) |
| Fresh → B2 | None (+360, +160) | B2 (0, 0) | B2 (0, 0) |

On the five stable frames, all 15 hit tests agreed with the button events, including two probes that reached no button. Only the inert grid received deliberately wrong clicks. On a live page, treat a mismatch as a reason to stop. Even a matching hit test can't guarantee that the page will stay still until the click arrives.

This replay isolates the coordinate conversion on one desktop grid. It doesn't measure agent accuracy or establish a mapping for full-page screenshots, nested frames, pinch zoom or operating-system mouse input.

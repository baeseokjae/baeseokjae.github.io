---
title: "Ollama chat returns 413 with two images: Will they fit together?"
description: "Measure the JSON body before resizing either image. A Python calculator shows when to split independent requests and how much space a comparison needs."
date: 2027-01-01T06:24:28+00:00
lastmod: 2027-01-01T06:24:28+00:00
draft: false
tags: ["Ollama", "Vision", "HTTP", "Python"]
schema: schema-ollama-image-json-body-limit
cover:
  image: /images/ollama-image-json-body-limit.png
  alt: "At a 300-byte test gateway limit, the 230-byte single-image chat body reached the upstream stub. The 365-byte pair returned HTTP 413."
  hidden: false
  hiddenInSingle: false
---

If one image goes through and two return HTTP 413, **compare the entire JSON body with the gateway’s byte limit**. Split the request if you need a separate caption for each image. If you need to know what changed between two screenshots, keep both in the same request.

In a loopback test, two 98-byte inputs looked small enough for a 300-byte limit. One took 230 bytes as chat JSON and reached the upstream server. Together they took 365 bytes. The test gateway returned 413 without forwarding the pair. I used synthetic bytes and a stub server, so 300 bytes is a setting I chose, not an Ollama default.

## How much smaller does the second image need to be?

Keep the first input at 98 bytes. With the same prompt and a 300-byte cap, the calculator gives the second input **48 bytes at most**. The pair was 65 bytes over budget, but the second file only needs to shrink by 50 bytes because its base64 string shrinks too.

| Inputs in bytes | JSON bytes | Decision at 300 bytes |
|---|---:|---|
| 98 alone | 230 | Send each independent caption separately. |
| 98 + 98 | 365 | Reduce the pair for a joint comparison. |
| 98 + 49 | 301 | Still one byte over. |
| 98 + 48 | 297 | Both fit with three bytes left. |

The last two rows are calculations. The first two went through the test gateway. For real screenshots, crop irrelevant margins or re-encode a copy, then check that you can still read the detail you want to compare. If you can’t, ask the operator to review the route’s limit.

Save [the offline Python calculator](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-image-json-body-limit/budget.py) as `budget.py`. Run this example with Python 3.12, then substitute your own model name, prompt and cap in bytes. Replace both size arguments with `--image before.png --image after.png` to use local file sizes. The calculator reads file metadata and sends nothing.

```sh
python3 budget.py --model gemma4 --prompt 'Read 猫.' \
  --cap-bytes 300 --raw-bytes 98 --raw-bytes 98
```

Expect `predicted_body_bytes` of 365 and `headroom_bytes` of −65. The model name is just a string in this calculation. The short prompt keeps the measurement repeatable. Changing it to a comparison question changes the budget.

## Count each image separately

Check the [Ollama integration guide’s native and OpenAI-compatible routes](/posts/ollama-api-local-llm-integration-developer-guide-2026/) before using the calculator. It models one user message in [native `/api/chat`](https://docs.ollama.com/api/chat.md) with `stream` set to `false`. [Ollama’s REST vision example](https://docs.ollama.com/capabilities/vision.md) puts base64 strings in the message’s `images` array.

First serialize the request with `"images":["",""]`. Those empty strings keep the quotes and comma in the count. For `Read 猫.` the resulting JSON takes 101 bytes. Each 98-byte input adds 132 bytes under [the base64 padding rules](https://www.rfc-editor.org/rfc/rfc4648.html#section-4), giving `101 + 132 + 132 = 365`.

For each file of `n` bytes, add `4 * ((n + 2) // 3)` bytes. Rounding once for the combined file sizes can undercount. Two 97-byte inputs need 264 base64 bytes, while encoding 194 bytes as one string would take only 260.

| Bytes per input | Base64 per input | One image, JSON | Two images, JSON |
|---:|---:|---:|---:|
| 96 | 128 | 226 | 357 |
| 97 | 132 | 230 | 365 |
| 98 | 132 | 230 | 365 |

Trimming both inputs from 98 to 97 saves nothing on the wire. Trimming both to 96 saves eight bytes. The prompt matters too: switching from `Read 猫.` to `Read A.` cuts two bytes from every JSON total in the table, even though both prompts have seven characters.

The calculator uses compact UTF-8 JSON without ASCII escaping or compression. If your client includes earlier messages, options or different spacing, count the final body it sends. In Python, use `len(body)` on the encoded bytes, not the character count of the JSON string. Log the length rather than the image data.

## Did the gateway forward the pair?

[HTTP 413](https://www.rfc-editor.org/rfc/rfc9110.html#name-413-content-too-large) means the responding server considers the request content too large. The status alone won’t tell you which server refused it. To isolate that decision, I sent the same 365-byte body through a loopback gateway to a second listener and changed only the gateway limit.

| Limit in bytes | Gateway read | HTTP status | Upstream received |
|---|---:|---:|---|
| 364 | 365 | 413 | No request |
| 365 | 365 | 204 | 365 bytes |
| 366 | 365 | 204 | 365 bytes |
| No limit | 365 | 204 | 365 bytes |

The gateway read the full body even when it rejected the request. At exactly the limit it forwarded the bytes unchanged. The stub’s 204 confirms receipt only. Neither listener decoded an image or ran a model.

To repeat the test, save [the loopback script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-image-json-body-limit/measure.py) beside `budget.py` and run `python3 measure.py > local.csv`. Compare it with [all 72 recorded requests](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-image-json-body-limit/requests.csv). The script uses two temporary ports on `127.0.0.1` and stops if the predicted and received lengths disagree, the wrong status comes back or the upstream gets unexpected bytes.

If your measured body already fits, match the failing request’s ID across gateway and upstream logs. Check which route handled it and which hop recorded a local rejection. If the upstream received the request and returned 413, check its limit before shrinking the images again. Changing the model’s context window won’t help a request the gateway never forwards.

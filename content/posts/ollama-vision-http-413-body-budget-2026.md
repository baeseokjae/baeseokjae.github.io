---
title: 'Ollama vision HTTP 413: How big can the image be?'
description: 'Calculate how many image bytes fit under an Nginx body limit, check which server returned 413, and decide whether to trim the prompt or resize the image.'
date: 2026-12-30T12:24:19+00:00
lastmod: 2026-12-30T12:24:19+00:00
draft: false
tags: ["Ollama", "Nginx", "HTTP 413", "Python", "Base64"]
schema: schema-ollama-vision-http-413-body-budget-2026
cover:
  image: /images/ollama-vision-http-413-body-budget-2026.png
  alt: 'With the same 6,084 synthetic image bytes, the short prompt yields 8,191 JSON bytes and the long prompt 9,579, across an example 8,192-byte limit.'
  hidden: false
  hiddenInSingle: false
---

Under an 8,192-byte Nginx body limit, **6,084 image bytes** fit with the short prompt below. Keep the image and switch to the longer prompt, and the JSON body grows from 8,191 to 9,579 bytes. You could keep every pixel by cutting 1,387 bytes from the rest of that request.

Those are offline measurements with synthetic bytes. No server received the requests. Before editing a prompt or recompressing a photo, check which server returned HTTP 413.

## Did Nginx reject the upload?

Match the failed request to the host, path and time in your logs. Check the effective [client_max_body_size](https://nginx.org/en/docs/http/ngx_http_core_module.html#client_max_body_size) for that location, including settings inherited from `server` or `http`. The documented default is `1m`. A value of `0` disables this check, so don't enter it as a zero-byte budget.

Compare the byte length of the final, uncompressed JSON body with that limit. For a fixed-length upload, look for a matching `client intended to send too large body` entry in the Nginx error log. That message and an over-limit body identify the [local size check in Nginx 1.28.0](https://raw.githubusercontent.com/nginx/nginx/release-1.28.0/src/http/ngx_http_core_module.c).

If [the upstream status](https://nginx.org/en/docs/http/ngx_http_upstream_module.html#var_upstream_status) for the same request shows 413, follow it to the next server and check its limit. A missing upstream status alone doesn't identify the culprit. If the body you measured fits, verify the route and what the client actually sent before changing any limit.

## Calculate the file size before base64

Check the [Ollama API guide to native and OpenAI-compatible endpoints](/posts/ollama-api-local-llm-integration-developer-guide-2026/) if you're unsure which route your client uses. This calculation uses [native POST /api/generate](https://docs.ollama.com/api/generate.md) with one base64 string in the top-level `images` array. Don't reuse these byte counts for chat messages or data URLs.

Start with the exact JSON your client sends, replacing only the image string with an empty string. Keep the quotes and brackets. This compact UTF-8 example takes 79 bytes without a trailing newline:

```json
{"model":"gemma4","prompt":"Describe this image.","images":[""],"stream":false}
```

Call that length `E` and the finite body limit `C`, both in bytes. [Standard padded base64](https://www.rfc-editor.org/rfc/rfc4648.html#section-4) turns each group of up to three file bytes into four characters. With no line breaks or extra JSON escaping of those characters, each character costs one byte.

```python
body_bytes = E + 4 * ((file_bytes + 2) // 3)
max_file_bytes = None if C < E else 3 * ((C - E) // 4)
```

If `E` exceeds the cap, even the empty request is too large. If fewer than four bytes remain, no nonempty image fits. In the short example, 8,113 bytes remain. Only 8,112 can go to base64, enough for 6,084 file bytes.

## Check your own prompt

Save the [Python calculator](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-vision-http-413-body-budget-2026/budget.py) as `budget.py` and run it locally with Python 3.12. Supply the file size in bytes after any resizing but before base64 encoding. Replace the model and prompt with your values.

```sh
python3 budget.py --cap-bytes 8192 --raw-bytes 6084 \
  --model gemma4 --prompt 'Describe this image.'
```

Expect `max_raw_image_bytes` of 6,084 and `predicted_body_bytes` of 8,191. The calculator uses compact JSON with `ensure_ascii=False`. If your client adds options, spaces or Unicode escapes, measure its own serialized body instead. Count bytes after UTF-8 encoding, not characters in the prompt.

For the longer case, the script repeats `猫の画像を説明してください。` followed by a newline 32 times. The prompt takes 1,376 UTF-8 bytes. JSON turns each newline into two characters (`\n`), bringing the full empty-image request to 1,467 bytes.

The table uses two illustrative [Nginx sizes](https://nginx.org/en/docs/syntax.html#size). The [1.28.0 parser](https://raw.githubusercontent.com/nginx/nginx/release-1.28.0/src/core/ngx_parse.c) multiplies `k` by 1,024 and `m` by 1,048,576. All sizes below are bytes. The final column shows the body after adding **one file byte** to the maximum.

| Cap | Prompt | Max file | Body at max | Body at max + 1 |
|---|---|---:|---:|---:|
| 8k (8,192) | Short | 6,084 | 8,191 | 8,195 |
| 8k (8,192) | Long | 5,043 | 8,191 | 8,195 |
| 16k (16,384) | Short | 12,228 | 16,383 | 16,387 |
| 16k (16,384) | Long | 11,187 | 16,383 | 16,387 |

At the short 8k boundary, 6,082, 6,083 and 6,084 file bytes all produce the same 8,191-byte body. Each additional byte replaces padding until the group is full. Byte 6,085 starts a new group, so the body jumps by four.

To reproduce the table, save [measure.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-vision-http-413-body-budget-2026/measure.py) beside the calculator and run `python3 measure.py > local.csv`. Compare it with the [boundary CSV](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-vision-http-413-body-budget-2026/boundary.csv). Predicted and serialized lengths matched in all 20 rows. The fit column compares lengths only. The synthetic inputs don't test image decoding or inference.

## Trim the prompt or resize the image?

For the 9,579-byte request, the encoded image alone takes 8,112 bytes. That leaves **80 bytes for everything else**. If a short instruction still does the job, the 79-byte example fits with one byte to spare. If you need the full long prompt, resize or re-encode the image to at most 5,043 bytes and check that the details you need are still legible.

For variable prompts, reserve room for the longest request you support and check the final body before sending. If both image detail and instructions are essential, ask the operator to review a finite limit for that route. Once the request reaches the model, use the [vision tag, projector and image-token checks](/posts/local-vlm-tag-projector-image-token-cost-2026/) if it ignores the image. Increasing the model context won't change an Nginx body limit.

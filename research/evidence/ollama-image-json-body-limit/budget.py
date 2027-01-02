#!/usr/bin/env python3
"""Size an uncompressed native Ollama /api/chat JSON body (no network)."""

import argparse
import base64
import json
from pathlib import Path


def serialize(model, prompt, image_strings):
    payload = {"model": model, "messages": [{"role": "user", "content": prompt,
                                            "images": list(image_strings)}], "stream": False}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def body_from_bytes(model, prompt, images):
    return serialize(model, prompt, (base64.b64encode(image).decode("ascii") for image in images))


def byte_budget(model, prompt, lengths, cap):
    lengths = tuple(lengths)
    if any(n < 0 for n in lengths) or (cap is not None and cap < 0):
        raise ValueError("lengths and cap must be nonnegative")
    envelope = len(serialize(model, prompt, [""] * len(lengths)))
    payload = sum(4 * ((n + 2) // 3) for n in lengths)
    total = envelope + payload
    return {"envelope_bytes": envelope, "base64_bytes": payload,
            "predicted_body_bytes": total, "cap_bytes": cap,
            "headroom_bytes": None if cap is None else cap - total,
            "fits": cap is None or total <= cap}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--cap-bytes", type=int, required=True)
    sizes = parser.add_mutually_exclusive_group(required=True)
    sizes.add_argument("--raw-bytes", type=int, action="append", help="repeat once per image")
    sizes.add_argument("--image", type=Path, action="append", help="stat each file; repeat per image")
    args = parser.parse_args()
    try:
        lengths = args.raw_bytes if args.raw_bytes is not None else [f.stat().st_size for f in args.image]
        result = byte_budget(args.model, args.prompt, lengths, args.cap_bytes)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"raw_image_lengths": lengths, **result}, indent=2))


if __name__ == "__main__":
    main()

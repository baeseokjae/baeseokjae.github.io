"""Offline byte budget for one padded-base64 image in native Ollama /api/generate."""

import argparse
import base64
import json

MODEL = 'gemma4'
SHORT_PROMPT = 'Describe this image.'


def body_bytes(model: str, prompt: str, raw: bytes) -> bytes:
    payload = {
        'model': model,
        'prompt': prompt,
        'images': [base64.b64encode(raw).decode('ascii')],
        'stream': False,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def predicted_size(raw_bytes: int, envelope_bytes: int) -> int:
    return envelope_bytes + 4 * ((raw_bytes + 2) // 3)


def max_image_bytes(cap_bytes: int, envelope_bytes: int) -> int | None:
    if cap_bytes < envelope_bytes:
        return None
    return 3 * ((cap_bytes - envelope_bytes) // 4)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cap-bytes', type=int, required=True,
                        help='effective finite cap in bytes (e.g. 8k = 8192); not Nginx 0')
    parser.add_argument('--model', default=MODEL)
    parser.add_argument('--prompt', default=SHORT_PROMPT)
    parser.add_argument('--raw-bytes', type=int, help='optional unencoded image size in bytes')
    args = parser.parse_args()
    if args.cap_bytes <= 0:
        parser.error('--cap-bytes must be positive; Nginx 0 disables its size check')
    if args.raw_bytes is not None and args.raw_bytes < 0:
        parser.error('--raw-bytes must be nonnegative')
    envelope = len(body_bytes(args.model, args.prompt, b''))
    maximum = max_image_bytes(args.cap_bytes, envelope)
    result = {
        'cap_bytes': args.cap_bytes,
        'empty_image_envelope_bytes': envelope,
        'max_raw_image_bytes': maximum,
        'fits_any_positive_image': maximum is not None and maximum > 0,
    }
    if args.raw_bytes is not None:
        body = predicted_size(args.raw_bytes, envelope)
        result.update(raw_image_bytes=args.raw_bytes, predicted_body_bytes=body,
                      fits_body_cap=body <= args.cap_bytes)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

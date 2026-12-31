"""Generate and verify the boundary CSV; no I/O except writing CSV to stdout."""

import base64
import csv
import json
import sys

from budget import MODEL, SHORT_PROMPT, body_bytes, max_image_bytes, predicted_size

CAPS = {'8k': 8192, '16k': 16384}
PROMPTS = {'short': SHORT_PROMPT, 'multibyte': '猫の画像を説明してください。\n' * 32}
FIELDS = ('nginx_example_cap', 'cap_bytes', 'prompt_case', 'prompt_codepoints',
          'prompt_utf8_bytes', 'empty_image_envelope_bytes', 'case',
          'max_raw_image_bytes', 'raw_image_bytes', 'raw_mod_3', 'padding_bytes',
          'base64_bytes', 'predicted_body_bytes', 'actual_body_bytes',
          'slack_bytes', 'fits_body_cap')


def main() -> None:
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(FIELDS)
    for cap_label, cap in CAPS.items():
        shared = max_image_bytes(cap, len(body_bytes(MODEL, SHORT_PROMPT, b'')))
        for prompt_case, prompt in PROMPTS.items():
            envelope = len(body_bytes(MODEL, prompt, b''))
            maximum = max_image_bytes(cap, envelope)
            for case, n, expected in [
                ('max_minus_2', maximum - 2, True),
                ('max_minus_1', maximum - 1, True),
                ('max', maximum, True),
                ('max_plus_1', maximum + 1, False),
                ('shared_short_max', shared, prompt_case == 'short'),
            ]:
                raw = (bytes(range(256)) * ((n + 255) // 256))[:n]
                body = body_bytes(MODEL, prompt, raw)
                decoded = json.loads(body)
                encoded = decoded['images'][0]
                predicted = predicted_size(n, envelope)
                padding = len(encoded) - len(encoded.rstrip('='))
                assert padding == (-n) % 3
                assert base64.b64decode(encoded, validate=True) == raw
                assert decoded == {'model': MODEL, 'prompt': prompt, 'images': [encoded], 'stream': False}
                assert predicted == len(body)
                assert (len(body) <= cap) == expected
                writer.writerow((cap_label, cap, prompt_case, len(prompt), len(prompt.encode('utf-8')),
                                 envelope, case, maximum, n, n % 3, padding, len(encoded),
                                 predicted, len(body), cap - len(body), str(expected).lower()))


if __name__ == '__main__':
    main()

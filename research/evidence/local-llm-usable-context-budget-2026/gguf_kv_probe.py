"""Offline, little-endian GGUF metadata reader. Does not verify tensor data."""
import argparse
import json
import struct
from pathlib import Path

GIB = 1 << 30
FORMATS = dict(enumerate('BbHhIif?'))
FORMATS.update({10:'Q', 11:'q', 12:'d'})


def parse(f):
    def take(n):
        if n > (64 << 20) - f.tell():
            raise ValueError('metadata exceeds 64 MiB limit')
        data = f.read(n)
        if len(data) != n:
            raise ValueError('truncated GGUF metadata; use the complete file')
        return data

    def num(fmt):
        return struct.unpack('<'+fmt, take(struct.calcsize('<'+fmt)))[0]

    def string():
        return take(num('Q'))

    def value(t):
        if t in FORMATS:
            return num(FORMATS[t])
        if t == 8:
            return string()
        if t == 9:
            subtype, count = num('I'), num('Q')
            if subtype in FORMATS:
                take(count * struct.calcsize('<'+FORMATS[subtype]))
            elif subtype == 8 and count <= 2000000:
                for _ in range(count):
                    string()
            else:
                raise ValueError('unsupported or oversized array')
            return None  # arrays are not valid scalar dimensions
        raise ValueError('unknown metadata type')

    if take(4) != b'GGUF':
        raise ValueError('not GGUF')
    version, tensors, count = num('I'), num('Q'), num('Q')
    if version not in (2, 3) or count > 100000:
        raise ValueError('expected little-endian v2/v3 with <=100000 fields')
    m = {}
    for _ in range(count):
        k = string().decode()
        if k in m:
            raise ValueError('duplicate metadata key')
        m[k] = value(num('I'))
    arch = m.get('general.architecture')
    if arch not in (b'qwen3', b'qwen3moe', b'llama', b'gpt-oss') or m.get('split.count', 1) != 1:
        raise ValueError('unsupported architecture or split file')
    p = arch.decode()+'.'
    def field(k):
        x = m.get(p+k)
        if type(x) is not int or x <= 0:
            raise ValueError('missing or nonuniform '+p+k)
        return x
    ft = m.get('general.file_type')
    if type(ft) is not int or ft < 0:
        raise ValueError('missing file type')
    return dict(version=version, architecture=arch.decode(), tensors=tensors, file_type=ft,
                cap=field('context_length'), layers=field('block_count'),
                heads=field('attention.head_count'), kv_heads=field('attention.head_count_kv'),
                key=field('attention.key_length'), value=field('attention.value_length'),
                sliding_window=m.get(p+'attention.sliding_window', 0))


def cost(m):
    if m['heads'] % m['kv_heads'] or m['key'] % 32 or m['value'] % 32:
        raise ValueError('unsupported head grouping or q8_0 block width')
    n = m['layers'] * m['kv_heads'] * (m['key'] + m['value'])
    return {'f16':2*n, 'q8_0':34*(n//32)}


def budget(size, card, reserve, rate, cap, trial):
    if type(size) is not int or size <= 0 or card <= 0 or reserve < 0 or trial <= 0:
        raise ValueError('need positive size, card, trial and nonnegative reserve')
    left = int((card-reserve)*GIB)-size
    raw = max(0, left)//rate
    return dict(cache_gib=max(0,left)/GIB, raw_tokens=raw, capped_tokens=min(cap,raw),
                trial_tokens=trial, trial_margin_gib=(left-rate*trial)/GIB, above_cap=trial>cap)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('path', type=Path)
    ap.add_argument('--card', type=float, default=24)
    ap.add_argument('--reserve', type=float, default=1)
    ap.add_argument('--trial', type=int, default=16384)
    args = ap.parse_args()
    try:
        with args.path.open('rb') as f:
            m = parse(f)
            end = f.tell()
        size = args.path.stat().st_size
        if not m['tensors'] or size <= end:
            raise ValueError('no tensors')
        out = dict(header=m, file_bytes=size, assumption='one sequence, full retention, not measured',
                   card_gib=args.card, reserve_gib=args.reserve)
        for dtype, rate in cost(m).items():
            out[dtype] = dict(bytes_per_token=rate, mib_per_1000=rate*1000/2**20,
                              **budget(size,args.card,args.reserve,rate,m['cap'],args.trial))
        print(json.dumps(out, indent=2))
    except (ValueError, OSError, OverflowError) as exc:
        ap.error(str(exc))


if __name__ == '__main__':
    main()

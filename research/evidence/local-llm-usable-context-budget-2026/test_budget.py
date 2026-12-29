"""Synthetic metadata only. The fixtures are not runnable models."""
import io
import struct
import unittest
import runpy
from pathlib import Path
table = runpy.run_path(str(Path(__file__).with_name('kv_budget_table.py')))
parse, cost, budget, build = table['probe']['parse'], table['cost'], table['budget'], table['build']


def fixture(version, width=128):
    def string(s):
        return struct.pack('<Q',len(s))+s
    fields = {b'general.architecture':b'qwen3', b'general.file_type':15,
              b'qwen3.block_count':36, b'qwen3.context_length':32768,
              b'qwen3.attention.head_count':32, b'qwen3.attention.head_count_kv':8,
              b'qwen3.attention.key_length':width, b'qwen3.attention.value_length':128}
    data = struct.pack('<4sIQQ', b'GGUF',version,1,len(fields)+1)
    data += string(b'tokens')+struct.pack('<IIQ',9,8,1)+string(b'a')
    for k,v in fields.items():
        data += string(k)+(struct.pack('<I',8)+string(v) if isinstance(v,bytes) else struct.pack('<II',4,v))
    return data+b'fixture'


class Test(unittest.TestCase):
    def test_versions(self):
        for v in (2,3):
            m = parse(io.BytesIO(fixture(v)))
            self.assertEqual((m['version'],m['file_type'],m['cap']), (v,15,32768))
            self.assertEqual(cost(m), {'f16':147456,'q8_0':78336})

    def test_bad_inputs(self):
        for data in (fixture(4), fixture(3)[:-9],fixture(3,0),fixture(2).replace(b'qwen3',b'other')):
            with self.assertRaises(ValueError):
                parse(io.BytesIO(data))
        with self.assertRaises(ValueError):
            cost(parse(io.BytesIO(fixture(3,127))))
        for size in (None,0,-1):
            with self.assertRaises(ValueError):
                budget(size,24,1,147456,32768,16384)

    def test_caps(self):
        rows = build(1)['models']
        self.assertEqual([r['cards'][24]['f16']['capped_tokens'] for r in rows.values()],
                         [32768,18821,32768,131072,63245])
        self.assertEqual(rows['Qwen3-32B']['cards'][8]['f16']['raw_tokens'],0)


if __name__ == '__main__':
    unittest.main()

"""Offline regeneration from pinned, decoded public metadata (not model weights)."""
import argparse
import json
from pathlib import Path
import runpy
probe = runpy.run_path(str(Path(__file__).with_name('gguf_kv_probe.py')))
budget, cost = probe['budget'], probe['cost']

OVERHEAD_GIB = 1
CARDS = [8, 12, 16, 24, 48, 64]
INPUTS = {'Qwen3-8B': {'url': 'https://huggingface.co/bartowski/Qwen_Qwen3-8B-GGUF/resolve/0b69f75b7472688e6808490aa2b85efdb81b5ce7/Qwen_Qwen3-8B-Q4_K_M.gguf',
              'config_url': 'https://huggingface.co/Qwen/Qwen3-8B/raw/b968826d9c46dd6066d109eabc6255188de91218/config.json',
              'config_sha256': 'f7c4eadfbbf522470667b797a3c89be2524832d2d599797248dc304fff447c30',
              'config': {'num_hidden_layers': 36,
                         'num_attention_heads': 32,
                         'num_key_value_heads': 8,
                         'head_dim': 128,
                         'max_position_embeddings': 40960,
                         'sliding_window': None},
              'header': {'version': 3,
                         'architecture': 'qwen3',
                         'tensors': 399,
                         'file_type': 15,
                         'cap': 32768,
                         'layers': 36,
                         'heads': 32,
                         'kv_heads': 8,
                         'key': 128,
                         'value': 128,
                         'sliding_window': 0},
              'file_bytes': 5027784224,
              'lfs_sha256': '54fffa050078e984116639c83dfb64b5aa6d4cd474e018b076777c632bbccccd',
              'prefix_bytes': 12582912,
              'prefix_sha256': '1a3c10eaff6fb802d4b5588e3de68b62b8fe4757d45ae529e0f76abe16fd52dd'},
 'Qwen3-32B': {'url': 'https://huggingface.co/bartowski/Qwen_Qwen3-32B-GGUF/resolve/533fbb1ae5f2ce96c9171acc169e1f68f9352eca/Qwen_Qwen3-32B-Q4_K_M.gguf',
               'config_url': 'https://huggingface.co/Qwen/Qwen3-32B/raw/9216db5781bf21249d130ec9da846c4624c16137/config.json',
               'config_sha256': '97e295b63283935788fac5e4f8860862a56d4089538cafc93f0431f2ebe483bb',
               'config': {'num_hidden_layers': 64,
                          'num_attention_heads': 64,
                          'num_key_value_heads': 8,
                          'head_dim': 128,
                          'max_position_embeddings': 40960,
                          'sliding_window': None},
               'header': {'version': 3,
                          'architecture': 'qwen3',
                          'tensors': 707,
                          'file_type': 15,
                          'cap': 32768,
                          'layers': 64,
                          'heads': 64,
                          'kv_heads': 8,
                          'key': 128,
                          'value': 128,
                          'sliding_window': 0},
               'file_bytes': 19762149696,
               'lfs_sha256': 'e41ec56ddd376963a116da97506fadfccb50fb402bb6f3cb4be0bc179a582bd6',
               'prefix_bytes': 12582912,
               'prefix_sha256': 'a772372077397e811d323a2b7aaee76461048240557b724ed15988f4e20b6e8b'},
 'Qwen3-30B-A3B': {'url': 'https://huggingface.co/bartowski/Qwen_Qwen3-30B-A3B-GGUF/resolve/46f17e079cba70b04390bef39b57d2783e9fd015/Qwen_Qwen3-30B-A3B-Q4_K_M.gguf',
                   'config_url': 'https://huggingface.co/Qwen/Qwen3-30B-A3B/raw/ad44e777bcd18fa416d9da3bd8f70d33ebb85d39/config.json',
                   'config_sha256': '2850ddb3bf7aecad20b611e2d44f3077fc8193f4827c93beddd4c02ad63c2297',
                   'config': {'num_hidden_layers': 48,
                              'num_attention_heads': 32,
                              'num_key_value_heads': 4,
                              'head_dim': 128,
                              'max_position_embeddings': 40960,
                              'sliding_window': None},
                   'header': {'version': 3,
                              'architecture': 'qwen3moe',
                              'tensors': 579,
                              'file_type': 15,
                              'cap': 32768,
                              'layers': 48,
                              'heads': 32,
                              'kv_heads': 4,
                              'key': 128,
                              'value': 128,
                              'sliding_window': 0},
                   'file_bytes': 18632184480,
                   'lfs_sha256': 'a015794bfb1d69cb03dbb86b185fb2b9b339f757df5f8f9dd9ebdab8f6ed5d32',
                   'prefix_bytes': 12582912,
                   'prefix_sha256': '87afc15dc1cea5200511fa5883853784bd216ba2a437d461c361111ee4146a69'},
 'gpt-oss-20b': {'url': 'https://huggingface.co/unsloth/gpt-oss-20b-GGUF/resolve/d449b42d93e1c2c7bda5312f5c25c8fb91dfa9b4/gpt-oss-20b-Q4_K_M.gguf',
                 'config_url': 'https://huggingface.co/openai/gpt-oss-20b/raw/6cee5e81ee83917806bbde320786a8fb61efebee/config.json',
                 'config_sha256': '3a2a26ded679375b7928ddeca59764df7cea83220c1961035f6d6e232659e9ce',
                 'config': {'num_hidden_layers': 24,
                            'num_attention_heads': 64,
                            'num_key_value_heads': 8,
                            'head_dim': 64,
                            'max_position_embeddings': 131072,
                            'sliding_window': 128},
                 'header': {'version': 3,
                            'architecture': 'gpt-oss',
                            'tensors': 459,
                            'file_type': 15,
                            'cap': 131072,
                            'layers': 24,
                            'heads': 64,
                            'kv_heads': 8,
                            'key': 64,
                            'value': 64,
                            'sliding_window': 128},
                 'file_bytes': 11624759488,
                 'lfs_sha256': 'c27536640e410032865dc68781d80a08b98f8db5e93575919af8ccc0568aeb4f',
                 'prefix_bytes': 33554432,
                 'prefix_sha256': '35cf36493ad0b4b42767bcc8984c2d795f7f31a451c84af07aeb4028b17d00d6'},
 'Mistral-Small-3.1-24B': {'url': 'https://huggingface.co/unsloth/Mistral-Small-3.1-24B-Instruct-2503-GGUF/resolve/d63ca9416f5db4f54a78145fb9a025317a57289f/Mistral-Small-3.1-24B-Instruct-2503-Q4_K_M.gguf',
                           'config_url': 'https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503/raw/6422280d08bb8453a133c022ef110d6fdef41559/config.json',
                           'config_sha256': 'ce3ec410cac74da358f786c574b73b6624c50c8bb876bcb628f06500fe07adcc',
                           'config': {'num_hidden_layers': 40,
                                      'num_attention_heads': 32,
                                      'num_key_value_heads': 8,
                                      'head_dim': 128,
                                      'max_position_embeddings': 131072,
                                      'sliding_window': None},
                           'header': {'version': 3,
                                      'architecture': 'llama',
                                      'tensors': 363,
                                      'file_type': 15,
                                      'cap': 131072,
                                      'layers': 40,
                                      'heads': 32,
                                      'kv_heads': 8,
                                      'key': 128,
                                      'value': 128,
                                      'sliding_window': 0},
                           'file_bytes': 14333910592,
                           'lfs_sha256': '6d670773c3908584349d41a5048d1472226b593c881fd394e8ac196c802e81e2',
                           'prefix_bytes': 12582912,
                           'prefix_sha256': '4b35392e7a655364cd795c0e1a3440df7f2a0e7c26d24a6f9ac8fba1f7fc54f5'}}


def build(reserve):
    rows = {}
    for name, item in INPUTS.items():
        m, c = item['header'], item['config']
        pairs = [('layers','num_hidden_layers'), ('heads','num_attention_heads'),
                 ('kv_heads','num_key_value_heads'), ('key','head_dim'), ('value','head_dim')]
        if any(m[a] != c[b] for a,b in pairs) or m['sliding_window'] != (c['sliding_window'] or 0):
            raise ValueError('geometry mismatch: '+name)
        rate = cost(m)
        rows[name] = dict(item, bytes_per_token=rate, cards={
            card:{kind:budget(item['file_bytes'],card,reserve,n,m['cap'],16384)
                  for kind,n in rate.items()} for card in CARDS})
    return dict(reserve_gib=reserve, assumption='full retention, one sequence, not measured', models=rows)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--reserve',type=float,default=OVERHEAD_GIB)
    ap.add_argument('--output',type=Path,default=Path(__file__).with_suffix('.json'))
    args = ap.parse_args()
    args.output.write_text(json.dumps(build(args.reserve),indent=2)+'\n', encoding='utf-8')

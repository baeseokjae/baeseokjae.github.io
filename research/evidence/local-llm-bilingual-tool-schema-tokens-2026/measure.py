"""Bilingual tool-schema token fixture for local-llm-bilingual-tool-schema-tokens-2026.

Deterministic, offline: tokenizer files only (no weights, no inference).
Corpus arms: identical tool schema + system prompt in both arms; 12 user turns and
4 mixed code+Chinese turns, each with an English and a semantically parallel Chinese
rendering that keeps the same ASCII identifiers (paths, flags, symbols).
"""
import hashlib
import json
import sys

TOOLS_A = '''{
  "type": "object",
  "properties": {
    "path": {"type": "string", "description": "Path relative to the repository root."},
    "mode": {"type": "string", "enum": ["read", "write", "append"], "description": "How to open the file."},
    "max_bytes": {"type": "integer", "description": "Stop after this many bytes."}
  },
  "required": ["path", "mode"]
}'''

TOOLS_B = '''{
  "type": "object",
  "properties": {
    "query": {"type": "string", "description": "Literal text or regular expression to search for."},
    "glob": {"type": "string", "description": "Restrict the search to files matching this glob."},
    "case_sensitive": {"type": "boolean", "description": "Match case when true."},
    "context_lines": {"type": "integer", "description": "Lines of context around each match."}
  },
  "required": ["query"]
}'''

TOOLS_C = '''{
  "type": "object",
  "properties": {
    "command": {"type": "string", "description": "Shell command to run in the workspace."},
    "cwd": {"type": "string", "description": "Working directory; defaults to the workspace root."},
    "timeout_s": {"type": "integer", "description": "Kill the command after this many seconds."},
    "env": {"type": "object", "description": "Extra environment variables."}
  },
  "required": ["command"]
}'''

SCHEMA = json.dumps({
    "tools": [
        {"name": "read_file", "description": "Read a text file from the repository. Use before editing anything.", "parameters": json.loads(TOOLS_A)},
        {"name": "search_files", "description": "Search file contents or find files by name.", "parameters": json.loads(TOOLS_B)},
        {"name": "run_command", "description": "Run a shell command and return stdout and stderr.", "parameters": json.loads(TOOLS_C)},
    ]
}, ensure_ascii=False, indent=2)

SYSTEM_PROMPT = (
    "You are a coding agent working inside a single repository. You have three tools: "
    "read_file, search_files and run_command. Read before you write. Prefer the smallest edit "
    "that satisfies the request. Never invent file paths, symbols or APIs; if a symbol is not "
    "in the repository, say so. After any change run the narrowest test that covers it and "
    "report the command and its output. If a command fails because of the environment rather "
    "than the code, say that plainly instead of working around it. Keep replies short: state "
    "what you changed, what you ran, and what is still unverified. Do not commit, push, or "
    "rewrite history unless you are asked to. Do not read or print files that look like secrets "
    "(.env, credentials, key material). When the context window is nearly full, summarise the "
    "state of the work in a few lines, keep the file paths that matter, and continue from that "
    "summary rather than repeating the earlier transcript. Tool calls must be valid JSON that "
    "matches the declared schema exactly; if a tool result is truncated, re-read the smallest "
    "part you need instead of guessing the missing content. Ask a question only when the answer "
    "changes which command you would run next."
)

TURNS = [
    ("The build fails on the release branch after the dependency bump. Can you check package-lock.json?",
     "依赖升级之后，release 分支上的构建失败了。你能看一下 package-lock.json 吗？"),
    ("Rename the field user_id to account_id in src/models/user.py and update the tests.",
     "把 src/models/user.py 里的字段 user_id 改名为 account_id，并同步更新测试。"),
    ("Why does the health check at /api/health return 503 when the database pool is full?",
     "数据库连接池满了的时候，/api/health 的健康检查为什么会返回 503？"),
    ("Add a retry with exponential backoff around the call to fetch_orders in workers/sync.py.",
     "在 workers/sync.py 里给 fetch_orders 的调用加上指数退避的重试。"),
    ("The log line in the payment worker prints the card number; strip it before we ship.",
     "支付相关的 worker 日志会打印卡号，上线之前先把它去掉。"),
    ("Our staff mix Chinese and English in task requests. Which compact local models should we run on a 16 GB card?",
     "我们团队在任务请求里中英文混着写。16 GB 显卡上应该跑哪些小参数的本地模型？"),
    ("Summarize what changed in the last three commits on the scheduler module.",
     "总结一下调度模块最近三个提交改了什么。"),
    ("Write a migration that adds an index on created_at to the orders table.",
     "写一个迁移，给 orders 表加上 created_at 的索引。"),
    ("The tests pass locally but fail in CI with a timeout on test_checkout_flow.",
     "本地测试都过了，但 CI 里 test_checkout_flow 会超时失败。"),
    ("Explain why the queue consumer drops messages when the replica restarts.",
     "副本重启的时候队列消费者为什么会丢消息，解释一下。"),
    ("Reduce the Docker image size for the api service without breaking the build.",
     "在不破坏构建的前提下，把 api 服务的 Docker 镜像体积降下来。"),
    ("Draft a short changelog entry for the new export endpoint.",
     "为新的导出接口写一段简短的更新日志。"),
]

MIXED = [
    ("Run `npm run build --workspace=web` first, then paste the first error from `dist/report.txt`.",
     "先运行 `npm run build --workspace=web`，然后把 `dist/report.txt` 里的第一个报错贴出来。"),
    ("In `config/agent.yaml` the key `num_ctx` is 8192; raise it only after you check the KV cache usage.",
     "`config/agent.yaml` 里的 `num_ctx` 现在是 8192；先确认 KV cache 占用之后再往上调。"),
    ("The `tool_call` JSON comes back truncated when the request has Chinese text; log the raw response from `ollama serve`.",
     "请求里带中文的时候，`tool_call` 的 JSON 会返回不完整；把 `ollama serve` 的原始响应打出来看看。"),
    ("Update the `README.md` table: model name, parameter count, and the context length we actually tested.",
     "更新 `README.md` 里的表格：模型名、参数量，还有我们实际测过的上下文长度。"),
]


# ASCII payload blocks a user would paste with the request (error log, stack trace,
# diff hunk, config excerpt). Identical in both arms, so they carry no language signal.
BLOBS = [
"""npm ERR! code ERESOLVE
npm ERR! ERESOLVE unable to resolve dependency tree
npm ERR! While resolving: web@0.9.4
npm ERR! Found: react@18.3.1
npm ERR! node_modules/react
npm ERR!   react@"18.3.1" from the root project
npm ERR! Could not resolve dependency:
npm ERR! peer react@"^17.0.2" from chart-kit@2.8.0
npm ERR! node_modules/chart-kit
npm ERR!   chart-kit@"*" from the root project
npm ERR! Fix the upstream dependency conflict, or retry
npm ERR! this command with --force or --legacy-peer-deps
npm ERR! to accept an incorrect dependency resolution.""",
"""Traceback (most recent call last):
  File "/srv/api/app/main.py", line 84, in health
    pool = await acquire(timeout=2.0)
  File "/srv/api/app/db.py", line 57, in acquire
    raise PoolTimeout("connection pool exhausted")
asyncpg.exceptions.TooManyConnectionsError: connection pool exhausted
  File "/srv/api/app/routes/orders.py", line 121, in list_orders
  File "/srv/api/app/db.py", line 63, in fetch
  File "/srv/api/app/models/order.py", line 34, in from_row""",
"""--- a/workers/sync.py
+++ b/workers/sync.py
@@ -18,9 +18,13 @@ def fetch_orders(client, since):
-    resp = client.get("/orders", params={"since": since})
-    return resp.json()
+    for attempt in range(3):
+        resp = client.get("/orders", params={"since": since}, timeout=10)
+        if resp.status_code < 500:
+            return resp.json()
+        sleep(2 ** attempt)
+    raise RuntimeError("orders endpoint unavailable")""",
"""server:
  num_ctx: 8192
  num_batch: 512
  num_thread: 6
  flash_attention: true
  keep_alive: 30m
  max_loaded_models: 1
  env:
    OLLAMA_HOST: 127.0.0.1:11434
    OLLAMA_FLASH_ATTENTION: "1"
    OLLAMA_KV_CACHE_TYPE: q8_0
runtime:
  gpu_layers: 32
  tensor_split: [0.7, 0.3]""",
]

WINDOWS = [4096, 8192, 16384, 32768]
MIXES = [0.0, 0.25, 0.5, 0.75, 1.0]


def corpus_hashes():
    blob_parts = [SCHEMA, SYSTEM_PROMPT]
    for en, zh in TURNS + MIXED:
        blob_parts += [en, zh]
    blob_parts += BLOBS
    blob = "\n\x1e\n".join(blob_parts).encode("utf-8")
    return hashlib.sha256(blob).hexdigest(), len(blob)


def count(tok, text):
    return len(tok.encode(text).ids)


def fit_turns(overhead, turn_counts, window):
    """Turns that fit when the frozen corpus is cycled (no arbitrary 16-turn cap)."""
    used = overhead
    k = 0
    while True:
        c = turn_counts[k % len(turn_counts)]
        if used + c > window:
            break
        used += c
        k += 1
    return k, used


def main():
    from tokenizers import Tokenizer

    files = {
        "qwen2.5-instruct": sys.argv[1],
        "llama-3.2-3b-instruct": sys.argv[2],
        "gemma-2-9b-it": sys.argv[3],
    }
    corpus_sha, corpus_bytes = corpus_hashes()
    out = {
        "generated_at_utc": sys.argv[4],
        "corpus_sha256": corpus_sha,
        "corpus_bytes": corpus_bytes,
        "turns": {"user_turns": len(TURNS), "mixed_turns": len(MIXED)},
        "tokenizers": {},
    }
    for name, path in files.items():
        tok = Tokenizer.from_file(path).compile()
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        schema_tokens = count(tok, SCHEMA)
        system_tokens = count(tok, SYSTEM_PROMPT)
        overhead = schema_tokens + system_tokens
        per_turn = []
        for idx, (en, zh) in enumerate(TURNS):
            b = BLOBS[idx % len(BLOBS)]
            e, z = count(tok, en + "\n\n" + b), count(tok, zh + "\n\n" + b)
            per_turn.append({"i": idx + 1, "en": e, "zh": z, "zh_over_en": round(z / e, 4)})
        mixed = []
        for idx, (en, zh) in enumerate(MIXED):
            b = BLOBS[idx % len(BLOBS)]
            e, z = count(tok, en + "\n\n" + b), count(tok, zh + "\n\n" + b)
            mixed.append({"i": idx + 1, "en": e, "zh": z, "zh_over_en": round(z / e, 4)})
        prose = []
        for idx, (en, zh) in enumerate(TURNS + MIXED):
            e, z = count(tok, en), count(tok, zh)
            prose.append({"i": idx + 1, "en": e, "zh": z, "zh_over_en": round(z / e, 4)})
        prose_en = sum(p["en"] for p in prose)
        prose_zh = sum(p["zh"] for p in prose)
        en_total = sum(t["en"] for t in per_turn) + sum(t["en"] for t in mixed)
        zh_total = sum(t["zh"] for t in per_turn) + sum(t["zh"] for t in mixed)
        en_seq = [t["en"] for t in per_turn] + [t["en"] for t in mixed]
        zh_seq = [t["zh"] for t in per_turn] + [t["zh"] for t in mixed]
        fits = {}
        for w in WINDOWS:
            en_k, en_used = fit_turns(overhead, en_seq, w)
            zh_k, zh_used = fit_turns(overhead, zh_seq, w)
            fits[str(w)] = {"en_turns_fit": en_k, "zh_turns_fit": zh_k,
                            "en_tokens_used": en_used, "zh_tokens_used": zh_used,
                            "delta_turns": en_k - zh_k}
        en_avg = en_total / (len(TURNS) + len(MIXED))
        zh_avg = zh_total / (len(TURNS) + len(MIXED))
        mix_8k = {}
        for p in MIXES:
            cost = (1 - p) * en_avg + p * zh_avg
            mix_8k[f"{int(p*100)}pct_zh"] = {
                "avg_tokens_per_turn": round(cost, 2),
                "turns_fit_8k": int((8192 - overhead) // cost) if cost else None,
            }
        out["tokenizers"][name] = {
            "file_sha256": sha,
            "file_bytes": len(open(path, "rb").read()),
            "vocab_size": tok.get_vocab_size(),
            "schema_tokens": schema_tokens,
            "system_prompt_tokens": system_tokens,
            "overhead_tokens": overhead,
            "turns": per_turn,
            "mixed": mixed,
            "prose_only": prose,
            "prose_aggregate": {"en_tokens": prose_en, "zh_tokens": prose_zh,
                                "zh_over_en": round(prose_zh / prose_en, 4)},
            "aggregate": {"en_tokens": en_total, "zh_tokens": zh_total,
                          "zh_over_en": round(zh_total / en_total, 4),
                          "avg_en_per_turn": round(en_avg, 2), "avg_zh_per_turn": round(zh_avg, 2)},
            "fits": fits,
            "mix_8k": mix_8k,
        }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

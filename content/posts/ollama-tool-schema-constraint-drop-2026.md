---
title: 'Ollama Sends Tool Schema Constraints but Does Not Enforce Them'
date: 2026-12-11 06:55:00+00:00
tags:
- ollama tool schema constraints
- ollama tool_parameter json schema
- ollama does not enforce minimum maximum
- llama.cpp json schema grammar limits
- ollama 0.40.21 tool calls
- ollama issue 17142
- llm tool call argument validation
- jsonschema tool parameters
- local llm tool calling reliability
- ollama pattern keyword ignored
description: 'On Ollama 0.40.21 all 15 tested schema keywords add prompt tokens (+65 over a stripped control), yet HTTP 200 replies still carry pattern- and range-violating tool arguments.'
draft: false
schema: schema-ollama-tool-schema-constraint-drop-2026
cover:
  image: /images/ollama-tool-schema-constraint-drop-2026-presentation.png
  alt: 'Conceptual diagram: a tool JSON schema becomes rendered prompt text, the model returns arguments, the server replies HTTP 200 with no validation, so the gate belongs in your own code after the call.'
  caption: The constraint you write is prompt text; the check has to happen in your code. Conceptual diagram, not measurement data.
  relative: false
  hidden: false
images:
- /images/ollama-tool-schema-constraint-drop-2026-presentation.png
---

You register a tool with a JSON Schema that says `page_limit` is an integer between 1 and 100, that `temperature_c` is a number no larger than 30, and that `ticket_id` matches `^[A-Z]{2}-[0-9]{4}$`. The model returns a tool call. The arguments parse. Your agent executes the call and pages a support queue with `page_limit: 500`, or writes `ticket_id: "billing"` into a URL path that expects a ticket key.

Nothing in the HTTP response says anything went wrong. Status is 200, `done_reason` is `stop`, and `tool_calls` is a well-formed array. The schema you sent is a description of the shape you wanted; it is not a gate the server applies to the answer.

This article is a version-scoped probe of that gap on the Ollama native `/api/chat` tool path, measured on one host, plus the check that tells you which failure your own install has and a validator you can put in front of a side effect.

## The short answer

On Ollama 0.40.21 the tool schema reaches the model, and the server does not validate the returned arguments against it. Both halves matter, and they fail differently from what the older upstream reports describe.

Builds up to and including 0.31.1 had a worse and earlier failure: the request parser kept only seven parameter keys (`anyOf`, `type`, `items`, `description`, `enum`, `properties`, `required`) and discarded every other JSON Schema keyword before the chat template was rendered. The constraints never reached the model at all. That is [issue #17142](https://github.com/ollama/ollama/issues/17142), still open when I read it on 2026-12-11, and [PR #17255](https://github.com/ollama/ollama/pull/17255) proposes the fix. It is not the behaviour of the build installed here.

The practical rule is the same for both versions, which is why the distinction is worth two minutes of checking rather than a rewrite of your prompt: validate every tool-call argument after the call, and never let a constraint you have not measured stand between a model output and an irreversible action.

## Check the version before you believe either story

Two commands settle it. `GET /api/version` on the installed server reported `{"version":"0.40.21"}`; the v0.40.21 release is dated 2026-12-04T03:20:31Z. Then look at `api.ToolProperty` for that tag, because the version number alone does not tell you what the parser keeps.

At v0.31.1 the struct has exactly seven fields and no place to store anything else, which is why `json.Unmarshal` silently discards `minimum`, `pattern` and the rest — see [api/types.go at v0.31.1](https://github.com/ollama/ollama/blob/v0.31.1/api/types.go). At v0.40.21 the same struct ends with `` Extra map[string]any `json:"-"` ``, and the type implements `UnmarshalJSON` that captures unmodelled keys plus a `marshalWithExtra` path that re-emits them when the tool definition is rendered — [api/types.go at v0.40.21](https://github.com/ollama/ollama/blob/v0.40.21/api/types.go). `ToolFunctionParameters` gets the same treatment.

That is the mechanism, and it is also the reason a headline about "silently dropped constraints" is wrong on a current build. The drop was real; it is not universal and not current.

## What the render probe measured

To test whether the keys actually enter the prompt, the probe sent the same eight-parameter tool schema twice to `/api/chat` on 0.40.21 with `qwen2.5:0.5b`, `temperature=0`, a fixed seed and `stream=false`. The constrained request carried `minimum`, `maximum`, `exclusiveMinimum`, `multipleOf`, `pattern`, `minLength`, `maxLength`, `format`, `const`, `default` and `additionalProperties: false`. The control stripped those keys and nothing else.

The constrained request used 362 prompt tokens; the stripped control used 297. Both returned HTTP 200. The gap of 65 tokens is consistent with the constraint text being rendered into the prompt, and inconsistent with the keys being discarded.

An aggregate can hide a partial drop, so the second probe isolated one keyword at a time on a single-parameter tool with `num_predict=1`. Baseline prompt was 154 tokens. Every variant added tokens:

| keyword added | prompt tokens | delta |
|---|---|---|
| minimum | 157 | +3 |
| maximum | 159 | +5 |
| exclusiveMinimum | 158 | +4 |
| exclusiveMaximum | 159 | +5 |
| multipleOf | 158 | +4 |
| default | 157 | +3 |
| const (string) | 157 | +3 |
| pattern | 169 | +15 |
| minLength | 159 | +5 |
| maxLength | 159 | +5 |
| format | 157 | +3 |
| enum (control) | 162 | +8 |
| additionalProperties: false | 167 | +13 |
| minItems | 164 | +10 |
| maxItems | 164 | +10 |

All 15 tested variants increased the prompt, including the keywords the upstream report names as dropped. So on this build the schema is sent. What it buys you is the model's attention, not a guarantee.

The honest limit on that table: `prompt_eval_count` proves tokens were added, not that the keyword text survived byte-for-byte. An echo test designed to print the rendered prompt back produced incoherent output on a 0.5B model and is not used as evidence either way. Tokenizer behaviour and chat-template differences across model families could still hide a partial loss, so treat "rendered" as "adds prompt tokens on this template", which is what was measured.

## What the enforcement probe measured

Rendering and enforcement are separate questions, and the second one is where an agent gets hurt.

In the constrained run above, the model returned `ticket_id: "billing"` for a parameter whose pattern was `^[A-Z]{2}-[0-9]{4}$`. The server returned it with HTTP 200. That is a schema violation the model produced unprompted, and it passed through the API untouched.

A second request made the violation deliberate. The prompt explicitly demanded `page_limit: 500`, `temperature_c: 200` and `ticket_id: "abc"`, all outside the stated bounds. Ollama returned exactly those arguments with HTTP 200. I label that a demanded-values test, not a spontaneous model failure: it shows the server will not reject out-of-range arguments, not that a model will normally choose them.

Read together, the two runs say the constraint is advisory at both ends. The model can violate it without prompting, and the server will not catch it when it does. Nothing in the response flags the mismatch, so a harness that trusts `tool_calls` as validated output will execute the call.

## The format path is a different mechanism with a different subset

Ollama's `format` field, with no tools, compiles the schema into a decoding grammar, so it can genuinely constrain generation. It does not cover the whole schema language. The [llama.cpp JSON-schema-to-grammar documentation](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md) states that unsupported features are skipped silently, that `minimum`, `maximum`, `exclusiveMinimum` and `exclusiveMaximum` are only supported for `"type": "integer"` and not for `"number"`, and that patterns must start with `^` and end with `$`.

One sample on the same build matched that description: sending the same schema through `format` produced `page_limit: 50` — pulled inside the integer bound — while `temperature_c: 200`, a `number`, was left unbounded. A single sample is not a general claim about every schema, and the documentation describes the converter rather than Ollama's wrapper specifically. There is also an older open report, [issue #12726](https://github.com/ollama/ollama/issues/12726), about `pattern` behaving badly on the format path, which is another reason not to assume the grammar path enforces everything the schema says.

The contrast is still the useful part: the format path enforces a documented subset, while the tool path applies no post-hoc check at all. If you need enforcement without writing a validator, the format path is closer; if you need a tool call, neither path makes validation optional. The format-versus-tools conflict, where adding `format` to a request that also carries `tools` suppresses the call entirely, is measured separately in [Ollama JSON mode vs tool calls](/posts/ollama-structured-output-format-vs-json-tool-2026/).

## Where the constraints actually cost you

Tool definitions are not free. The +65 prompt tokens above are the price of the constraints, and the per-keyword deltas show which ones are expensive: `pattern` at +15, `additionalProperties: false` at +13 and the array bounds at +10 each are far from rounding errors on a small context budget. If you are trimming a prompt, that is the same trade-off measured in [the tool-definition token cost breakdown](/posts/ollama-tool-definition-prompt-token-cost-2026/), where token cost is not the only thing a tool definition loses — fidelity is the other.

Two adjacent failures are worth knowing before you debug this one. The arguments may arrive as a JSON-encoded string rather than an object depending on which endpoint and build you use, which is a normalizer problem covered in [native versus OpenAI tool-call shape](/posts/ollama-native-vs-openai-tool-call-shape-2026/). And if your build does not enable tools at all, you will see no `tool_calls` — check that first with [the chat-template tool support probe](/posts/ollama-chat-template-tool-support-probe-2026/).

## The validator to put in front of a side effect

Do not try to make the model obey. Check the result. The rules below are deliberately boring: validate the parsed arguments against the same schema you sent, reject on the first failure, and never retry a side-effecting call silently.

```python
import json
from jsonschema import Draft202012Validator
def gate(schema, call, run):
    args = call["function"]["arguments"]
    if isinstance(args, str):
        args = json.loads(args)
    errors = sorted(Draft202012Validator(schema).iter_errors(args), key=str)
    if errors:
        run["rejected"] = [e.message for e in errors]
        return None
    return args
```

Three details make it hold up. Validate the parsed object, not the raw string, and parse with a strict JSON parser so a string-encoded payload is handled once. Use the schema you actually sent, kept next to the tool definition rather than rewritten by hand, so the check cannot drift from the promise. Treat validation failure as a normal control-flow outcome — log the offending arguments and stop — rather than as an exception the retry loop will hammer.

For an irreversible action, add a second gate that no schema can express: the arguments must be consistent with something the server already knows. A `ticket_id` that validates as `^[A-Z]{2}-[0-9]{4}$` may still not exist. That authority check is the subject of [the function-calling tool-use guide](/posts/llm-function-calling-tool-use-guide-2026/), and it is the step that stops a well-formed hallucination from becoming a write.

## The decision rule

A tool schema is shape guidance, not a gate. Write it down where the next person will read it, and apply it in this order.

Check `/api/version` and `api.ToolProperty` before you trust any claim about what the server does with your schema — including this article. If you are on 0.31.1 or older, assume the constraints never arrived and that your prompt is the only specification the model saw. If you are on 0.40.21 or later, assume the constraints arrived and that the response was not checked. Validate after either path. Do not let a constraint you have not measured stand between a model output and an irreversible side effect.

If a fresh check shows the server now rejects schema-violating arguments, this conclusion is wrong and should be re-measured rather than repeated. The version scoping is the point, not a disclaimer.

## Limits

Every measurement here comes from one CPU-only Linux host, Ollama 0.40.21, and `qwen2.5:0.5b` at temperature 0 — a 0.5B model chosen because it was already installed, not because it represents production models. The prompt-token comparison establishes that the keys add prompt tokens on one chat template; it does not prove byte-identical rendering, and the echo test that would have shown the literal text was inconclusive. The demanded-values run measures server non-enforcement, not model behaviour under normal prompts. The format-path observation is one sample. The pre-0.32 silent drop is source-verified from the v0.31.1 struct and the upstream issue and PR, not reproduced here: no affected build was installed, so the regression itself was not measured. No request-body capture through a mock server was run, and no unit self-check of the validator above was executed. The checks and raw response bodies are a private local author verification recorded with this article's research material; they are not published as a downloadable dataset. All searches for a term that names this mechanism returned nothing, so no claim is made that readers are looking for it.

If you got here because a tool call did something wrong, the odds are good that the schema was fine and the validation was missing. Start there.

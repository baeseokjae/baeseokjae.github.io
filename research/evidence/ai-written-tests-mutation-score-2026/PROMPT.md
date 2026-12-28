# Generation prompt for the AI arm (suite_ai.py)

## What was sent

Input was the full text of `pricing.py` (273 lines, functions and docstrings,
including the module docstring) and this instruction:

> Write a complete Python `unittest` test file for this module. Cover every
> public function. Use only the standard library. Do not run the code.

Nothing else was supplied. `suite_human.py` was not shown to the generator, and
the generator did not execute the module, read its output, or receive
coverage or mutation feedback.

## Model and sampling limits

Generator: `deepseek-v4.1-flash` served by `ollama-cloud` (the writing model of
this run, i.e. the article's own author model). Output committed verbatim as
`suite_ai.py`: 42 test methods, 42 assertion calls.

Two honest caveats, both of which bound what the score means:

1. The generation harness did not pin `temperature` or `seed` for this pass, so
   the AI arm is reproducible as an artifact (the exact suite is committed and
   hashed) but not as a sampling procedure. A rerun with the same prompt may
   produce a different file.
2. The generator is a general-purpose coding model, not one of the test-generation
   products compared in the sibling tool roundup. Nothing here ranks or
   characterises those products.

## Editing pass

`suite_ai_edited.py` is `suite_ai.py` plus twelve added boundary tests written by
hand; the change is recorded as `suite_ai_edited.diff` (57 lines) so the edit is
auditable rather than described.

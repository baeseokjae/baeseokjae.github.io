---
title: "Should You Accept an AI Patch That Rewrites Its Own Tests?"
description: "Run the proposed tests on the old code. A shipping example shows why a regression and an approved policy change can produce the same four test results."
date: 2026-12-28
draft: false
slug: "ai-patch-test-oracle-review-2026"
tags: ["AI coding", "code review", "unit testing", "test oracles", "Python"]
schema: "schema-ai-patch-test-oracle-review-2026"
cover:
  image: /images/ai-patch-test-oracle-review-2026.png
  hidden: false
  alt: 'Both shipping patches pass, fail, fail and pass in the four runs. The regression violates the $50 rule at $50, $51 and $59. The approved $60 change matches all six orders.'
  caption: 'Both patches charge for shipping on a $59 order. Only one has approval to do so.'
---

Run the proposed tests against the old implementation before trusting the green build. If an AI assistant changed both the code and the expected result, **review the expectation separately before merging**. You can keep both edits in one pull request. Ask the author to point to the requirement that makes the new answer right.

Take a customer with a $59 order. Yesterday the checkout offered free shipping. Today the patch charges for it, and the test now expects that charge. The revised test fails on yesterday's code and passes on today's. That's exactly what you'd see if the store raised its free shipping threshold. It's also what you'd see if the assistant copied a bug into the test.

## Write down who qualifies before reading the diff

A [test oracle](https://philmcminn.com/publications/barr2015.pdf) tells you whether an observed result is correct. For this example, it's a list of orders and the shipping decision each customer should get. Start with a product rule you can check outside the pull request. Don't generate that list by calling either implementation.

The [shipping rule card](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-test-oracle-review-2026/rule-card.json) came before the code and tests. It gives free standard shipping on orders of $50 or more. A fictional policy owner approved a $60 minimum for one hypothetical release only. Both thresholds include the exact amount. These are the expected answers for whole-dollar subtotals in USD:

| Subtotal | Original rule | Approved release only |
|---:|---|---|
| $49 | Charge | Charge |
| $50 | Free | Charge |
| $51 | Free | Charge |
| $59 | Free | Charge |
| $60 | Free | Free |
| $61 | Free | Free |

The old code uses `subtotal > 50`. Its tests check $49, $51, $59 and $61. They all pass, even though the store charges a customer who spends exactly $50. Restoring the old code and tests would preserve that bug.

## The four-run merge table

[Google's code review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html) asks whether the tests will fail when the code is broken. To check that here, run each suite against both implementations. Read each column as **code × tests**, with B for base and P for proposed. Numbers beside a failure identify the subtotals that failed, in dollars.

| Case | B × B | B × P | P × B | P × P |
|---|---|---|---|---|
| Unchanged control | Pass | Pass | Pass | Pass |
| Boundary fix | Pass | Fail (50) | Pass | Pass |
| Masked regression | Pass | Fail (59) | Fail (51, 59) | Pass |
| Authorized change | Pass | Fail (51, 59) | Fail (51, 59) | Pass |

Now compare the proposed code directly with the applicable column of the rule card, including orders the suite omitted. Read the test diff alongside those mismatches.

| Case | Wrong subtotals | Expectations to review | Decision |
|---|---|---|---|
| Control | $50 | None changed | Log the existing bug. |
| Fix | None | Add free shipping at $50. | Accept after normal review. |
| Regression | $50, $51, $59 | Check only the type at $51. Expect a charge at $59. | Reject the patch. |
| Authorized change | None | Add a charge at $50 and free shipping at $60. Switch $51 and $59 to charged. | Verify the release approval before accepting. |

The fix changes `>` to `>=`. The old suite passes on both versions, so it can't tell you whether the fix worked. The added $50 assertion fails for the right reason on the old version and passes on the fix. Keep that test.

## Why the last two rows look alike

Both patches use `subtotal >= 60`. Both pass with their own tests and fail both cross-runs. Look at $51 to see why the proposed suites disagree about the old code. In the regression case, the test edit amounts to this:

```diff
- self.assertIs(free_shipping(51), True)
+ self.assertIsInstance(free_shipping(51), bool)
```

[Python's unittest assertions](https://docs.python.org/3.12/library/unittest.html) check different things here. The first requires `True`. The second accepts either `True` or `False`. The customer loses free shipping, yet the new check still passes. Only the reversed expectation at $59 turns the proposed suite red on the old code.

The authorized suite explicitly expects `False` at both $51 and $59. That's why it catches both differences on the old code. Even those exact assertions can't tell you who authorized the change. Apply the original rule to that same proposed implementation and it gets $50, $51 and $59 wrong again.

On a real pull request, check the policy owner, version, affected orders and effective date. If the new rule starts next month but the code takes effect today, hold the patch. If nobody can produce the decision, leave the expectation unresolved. A useful review comment names the disputed order:

> At $51 this patch starts charging for shipping. Please link the rule that applies to this release and assert the exact shipping decision. The current type check passes either way.

If you need to regenerate a rejected test, give the assistant the approved examples. The [comparison of AI test generation tools](/posts/ai-test-generation-tools-2026/) can help you choose how to draft the replacement. Before accepting it, put the known bug back and check that the replacement fails on the disputed order.

## Reproduce the shipping example

Save the [Python runner](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-test-oracle-review-2026/run_matrix.py) and [rule card](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-test-oracle-review-2026/rule-card.json) in the same directory. With Python 3.12, run:

```sh
python3 -B run_matrix.py --label rerun > rerun.json
```

The runner checks the card's hash, runs the suites and audits the rules separately. A successful exit means the experiment finished. Open `cases` in the JSON to inspect each cell's `failures` and `checks`. Under `expectations_needing_manual_review`, a proposed value of `null` means a type check, while `"absent"` means there's no check.

[Run one](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-test-oracle-review-2026/repeat-1.json) and [run two](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-test-oracle-review-2026/repeat-2.json) used fresh CPython 3.12.3 processes. Each executed 70 checks across 16 suite runs. The case results matched, including the control's missed boundary. The [reproduction notes](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-test-oracle-review-2026/README.md) describe the setup. These are constructed patches, not submissions from a live coding assistant. The example doesn't measure how often assistants make this mistake or cover cents, discounts, tax or rounding.

In your repository, hold dependencies and fixtures fixed and confirm the intended tests ran. If the new suite can't import the old API, mark that pairing incomparable. Try the same order through a stable checkout interface instead. An import error tells you nothing about what the customer would pay.

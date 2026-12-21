---
cover:
  image: /images/cursor-bugbot-review-2026.png
  alt: Cover graphic for this Cursor Bugbot review of pull-request checking, the rule model and the CodeQL migration question
  relative: false
date: 2026-05-03 18:04:28+00:00
description: 'Bugbot''s documented default checks and rule model, the CodeQL-to-Bugbot steps Cursor does and does not document, and why no migration timeline exists.'
draft: false
schema: schema-cursor-bugbot-review-2026
tags:
- cursor
- code-review
- ai-security
- bugbot
- pull-requests
- codeql
- migration
title: 'Cursor Bugbot Review 2026: What It Flags, the CodeQL-to-Bugbot Migration Path and the Timeline'
lastmod: '2026-12-21T00:37:00+00:00'
---

Bugbot reviews the pull-request diff and reports bugs, security issues and code-quality problems, with an explanation and a suggested fix for each finding. Everything a buyer needs to decide on it follows from how that sentence is scoped, and the documentation answers the procurement questions unevenly: coverage is partly built in and partly written as rules, rollout is one access grant on GitHub but a per-repository toggle on four other hosts, and Bugbot is not a CodeQL replacement. The migration question is the one the vendor simply does not answer, so this page answers it in two halves - the steps Cursor documents, and the steps you have to design yourself.

This page is a documentation review with a pilot design attached. No CodeQL analysis and no Bugbot review were executed for it, and every performance figure below is attributed to Cursor rather than reproduced here.

## What Bugbot flags by default, and what needs a rule

| Check | Status in Cursor's documentation | What the buyer has to do |
|---|---|---|
| Bugs in the changed code | Documented default | Nothing beyond enabling the repository |
| Security issues | Documented default | Nothing beyond enabling the repository |
| Code-quality problems | Documented default | Nothing beyond enabling the repository |
| Test regressions | Not documented as a built-in detector | Write a rule; Cursor's own example is "Require tests for backend changes" |
| House style conventions | Not documented as a built-in detector | Repository rules or a project `.cursor/BUGBOT.md` |
| Dependency CVEs, secret scanning | Not documented on the pages reviewed | Keep whatever tooling already covers them |
| Licence checks on dependency files | Built-in License Scan, but it runs only when a rule fires - not a default | Write the rule; Cursor's example blocks GPL-2.0, GPL-3.0 and AGPL-3.0 |

The documentation names three review categories - "identifies bugs, security issues, and code quality problems" is the exact phrasing retrieved on 2026-12-21 - and stops there. It publishes no per-category detection rate and does not enumerate which vulnerability classes the security category covers, so read the first three rows as intent plus output format, not as a measured precision claim. The licence row is the one place where a scan is built in rather than inferred from a category: Cursor's own rule example fires when a pull request touches `package.json`, `pnpm-lock.yaml`, `yarn.lock`, `requirements.txt`, `go.mod` or `Cargo.toml`, runs the built-in License Scan over the changed dependencies, and raises a blocking Bug titled "Disallowed license detected" naming the offending packages, versions and licences. Nothing on the page says that scan runs without a rule, so budget for writing it. The test-regression row decides most pilot scopes: if a team expects Bugbot to notice that a backend change arrived without tests, that behaviour has to be configured, and Cursor's published example shows a blocking Bug raised when files under `server/`, `api/` or `backend/` change without matching test files.

## The rule model: rule text, a settings file and a shared switch

Cursor's summary sentence names three rule levels - team rules, repository rules and a project-level `.cursor/BUGBOT.md` - and the same page carries two further entries: learned rules, generated from pull requests as they are merged or closed, and manual rules created per repository in the dashboard. The merge behaviour is stated plainly: "When Team Rules, repository rules, and project rule files all apply, Bugbot merges them into one review-rules block." When several of them apply, the documented order of inclusion is Team Rules, then project `.cursor/BUGBOT.md` files (including nested ones), then learned rules, then manual rules, with each rule truncated at 30,000 characters and the merged block capped at 100,000. The practical consequence is a shared switch: learned and manual rules apply only while the organisation's Automatically Learn Rules setting is on, so turning learning off also stops manual rules from applying. Azure DevOps has no such switch and keeps hand-written repository rules. Learning is not free either - each learning run counts toward Bugbot usage like a review.

Two details from the live documentation matter more than they look. First, the rule table is on request rather than on every run: comment `bugbot run verbose=true` or `cursor review verbose=true` on a pull request, and "Bugbot posts a table of every rule included in that run and flags any that were truncated or omitted." That table is the only way to know whether the rule you wrote for a CodeQL class actually reached the reviewer, so a coverage audit needs a verbose run on the pull request with the resulting table kept alongside it. Second, a linked `.md` file "counts as its own rule with its own 30,000-character limit", so splitting guidance across linked files buys room inside the 100,000-character combined cap - but every linked path is loaded once, so a shared file included by two rules is counted once, not twice.

The settings file is separate from the rule text: `.cursor/config/bugbot.yaml` is read only from the pull request's base branch, capped at 64 KB, and versioned (`version: 1`). Its documented keys are `triggers.drafts`, `triggers.frequency` (`everyPush` or `oncePerPr`), `review.effort` (`low`, `default`, `high`, `smart`), `review.smartPrompt`, `review.incremental`, `prSummary.mode` (`disabled`, `description`, `comment`), `prSummary.riskScore` and `autofix.mode` (`disabled`, `newBranch`, `existingBranch`), so the file - not only the dashboard - decides whether a PR summary is posted, whether a risk score appears and whether reviews are incremental.

Because the YAML is read from the base branch, a pull request that adds the config does not govern itself; it takes effect on the next pull request. And `autofix.mode` in the file can lower the dashboard's Autofix setting but not raise it, so the file is a restriction channel, not an override channel. Documented precedence for settings in that file - a different list from the rule-text order above - runs personal overrides, then repository YAML, then team or organisation dashboard settings. The documentation does not describe what happens when two rule sources give contradictory instructions, so keep one owner per level.

## Onboarding: what connecting a repository actually does

There is no published onboarding duration in any primary source reviewed here, so this section counts steps and admin dependencies instead of quoting hours.

The GitHub path is a grant-and-go flow: connecting turns Bugbot on for the repositories the connector is allowed to grant, and reviews begin on the next pull request. The documented trap is administrative - repositories stay off when someone who is not a team admin connects an enterprise team. On GitLab, Bitbucket, Azure DevOps and Origin, Bugbot is enabled per repository, so the default end state after a connection is "off until toggled" rather than "on for everything granted".

A practical rollout therefore has five steps: connect the source-control account with an admin who can grant scope; confirm which repositories are actually enabled; add team rules for the checks that are not default (tests above all); decide whether the YAML file or the dashboard owns frequency and effort; and settle the CI question in the section below. The step count is the same for one repository and for fifty. What changes at fifty is who holds the grant and whether the per-repository toggle is scripted or clicked.

## Rollout at organisation scale

| Layer | Scope | Documented mechanism |
|---|---|---|
| Rule text | Team or organisation | Team rules in the dashboard; one copy governs every enabled repository |
| Enablement | Per repository on GitLab, Bitbucket, Azure DevOps and Origin; granted scope on GitHub | Repository toggle or access grant |
| Review behaviour | Per repository | `.cursor/config/bugbot.yaml` on the base branch |

The standard is central, the enablement is not, and the dependency sits with whoever can grant repository access. A team that cannot get an admin to grant scope can write every rule it likes and still see no reviews. Two hosts carry qualifiers in the same table: Azure DevOps Services is a public beta for Bugbot, and Bitbucket Data Center gets automatic reviews only on Teams and Enterprise - no `bugbot run`, no `cursor review`, no Autofix - so neither is a first-class target for a review workflow that depends on manual re-runs.

## Can Bugbot replace CodeQL? Three products, three jobs

Comparisons fail here by treating one product as the whole of Cursor's review line. There are three distinct jobs, and only one of them overlaps CodeQL's at-rest role.

| Product | Trigger | Output | Where the result lives |
|---|---|---|---|
| Bugbot | Pull request opened or updated; manual `cursor review` or `bugbot run` comment | Review comments with explanations and fix suggestions; a `Cursor Bugbot` check on GitHub | The pull request thread |
| Security Review (Security Reviewer agents) | Git-based Automations triggers, including pull request and merge request events | Built-in security checks that can be enabled per check, plus custom instructions and custom threat models; requires Cloud Agents | The pull request |
| Vulnerability Remediation | Run over code that is already merged | Scans merged code and patches what it finds, rather than commenting on a diff | Cursor-side remediation, not a pull-request thread |
| CodeQL / code scanning | Schedule or repository events such as a push | Code-scanning alerts, with SARIF interop for third-party tools | GitHub's alert database and security tab |

So the honest answer to "can Bugbot replace CodeQL" is no, and the honest follow-up is that Bugbot is the wrong product to compare. Bugbot sees a diff, comments on it, and its documented API covers triggering reviews and reading per-review analytics; no SARIF output, alert store or alert lifecycle appears on the Bugbot or Security Review pages. Host coverage differs by product, which is easy to miss: Security Review supports repositories on Origin, GitHub, GitLab and Bitbucket Cloud, while Bugbot is also listed for Bitbucket Data Center (Teams and Enterprise, automatic reviews only, with no `bugbot run`, `cursor review` or Autofix) and for Azure DevOps Services as a public beta.

## The migration path Cursor documents: one step, then silence

This is the question the page exists to answer, so here is the answer without hedging. Cursor's Bugbot documentation, fetched at HTTP 200 on 2026-12-21, contains the string "CodeQL" zero times, "migration" zero times, "cutover" zero times and "timeline" zero times. The word "Bugbot" appears 548 times in the same capture when counted case-insensitively. This is not a case of guidance buried in a subsection: there is no interop page, no supported-import statement, no deprecation order and no parallel-run instruction anywhere in the product documentation for Bugbot.

What the documentation does support, in the order a team would do it:

| Step | Documented? | What the source actually says |
|---|---|---|
| 1. Inventory the CodeQL queries the security team reports on | No - CodeQL never appears | Use GitHub's query-pack and language documentation; the unit is a query class, not a finding category |
| 2. Translate each query class into rule text, a repository rule or a `.cursor/BUGBOT.md` entry | Partly | The rule model is documented in full, including merge order and the per-rule and combined character caps |
| 3. Enable Bugbot per repository (grant scope on GitHub) | Yes | One access grant on GitHub; a per-repository toggle on GitLab, Bitbucket, Azure DevOps and Origin |
| 4. Run both tools in parallel for an agreed period | No | Nothing in the Bugbot documentation discusses running alongside another analyser |
| 5. Define cutover criteria and retire the CodeQL gate | No | No cutover criteria, no deprecation guidance, no statement about alert history |
| 6. Export CodeQL alert history for the audit trail | On the GitHub side only | GitHub documents REST endpoints to build automated reports over code-scanning alerts and to upload SARIF from offline tools |

Steps 1 and 6 are GitHub work, not Cursor work, and that is the structural finding: the only fully documented parts of a CodeQL-to-Bugbot migration are the parts that happen before and after Cursor is involved. Step 2 is the one genuine bridge, and it is a translation exercise, not an import. Step 3 is documented but is a different kind of claim - it tells you how to turn Bugbot on, not how to leave CodeQL.

The practical implication is that "migration path" is a misleading frame for what Cursor offers. Nothing in the documentation suggests Bugbot is a destination for CodeQL's alert database. What a team can actually do is additive: keep CodeQL as the scheduled, whole-codebase analyser that owns the alert lifecycle, and add Bugbot as a diff-level reviewer with rule text tuned to the classes the team cares about. That is a supported configuration per repository. It is not a migration, and calling it one is what makes planning go wrong.

## The timeline: why the honest answer is "not documented"

There is no vendor-published timeline, no estimated duration and no phased schedule for replacing CodeQL with Bugbot. Not a range, not a typical engagement - nothing. The word "timeline" does not appear in the Bugbot documentation at all, and the one page that carries dated performance claims is a product changelog about review speed, not about migrations.

That leaves four timing questions a plan needs answered, and the documentation answers none of them:

| Question a plan needs | Documented answer | Where the constraint actually comes from |
|---|---|---|
| How long must both tools run in parallel before cutover? | None | Your own alert-volume comparison; GitHub's alert data is the only ground truth available |
| When is the rule set "complete" enough to retire the old gate? | None | Whether a verbose run's rule table lists every rule you wrote untruncated |
| How long does per-repository enablement take at your scale? | None | How many hosts and repositories; the toggle is documented, the effort is not |
| What happens to historical alerts after cutover? | None | GitHub's retention and export endpoints, not Cursor's documentation |

The defensible way to build the missing timeline is to derive it from two things the documentation does give you. The first is the per-run rule table, which you get by commenting `bugbot run verbose=true` or `cursor review verbose=true` on the pull request: a rule that is truncated at 30,000 characters or omitted by the 100,000-character combined cap silently narrows what Bugbot reviewed, and a parallel run whose purpose is coverage comparison is worthless if the rules were clipped. Treat "every intended rule appears untruncated in the verbose table you requested" as the gate before you compare findings, not after. The second is the base-branch read of `.cursor/config/bugbot.yaml`, which means a configuration change lands one pull request late; a parallel-run window that starts the day the config merges is one pull request short.

Anything beyond that - a week count, a sprint count, a "two-week parallel run" convention - would be invented. This page does not invent it. If you need a number for a plan, the number has to come from your own pilot's finding volume, and the pilot section below defines what to count.

## Translating three CodeQL classes into Bugbot rule text: three verdicts

The obvious objection to the section above is "the translation is just prose, so write it". That is half true, and the half that is false is the half that matters. To make the difference concrete, three defect classes were written out as they appear in a CodeQL query pack, and each was paired with the rule text a team would actually write for Bugbot.

| Planted defect | CodeQL class it maps to | Bugbot rule text a team would write | Verdict |
|---|---|---|---|
| SQL string built by concatenation | `js/sql-injection` | "Reject any SQL string built by concatenation or template interpolation in src/**; require parameterized queries or the pool's query(text, values) form." | Pattern-expressible only |
| Literal secret in source | `js/hardcoded-credentials` | "Never allow a literal secret in source; every credential must be read from process.env and listed in the deployment secret store." | Expressible |
| Imported symbol never used | `js/unused-import` | No rule needed | Covered by the documented default category |

The verdicts are documentation-scoped, and the distinction is worth stating precisely because it is easy to overclaim. Bugbot's documented rule model is instruction text merged into a review-rules block; nothing in the documentation describes a data-flow engine, a taint-tracking model or interprocedural reach. A prose rule can name a prohibited shape - "no concatenated SQL in this directory" - and a reviewer reading a diff can act on that. What the rule cannot do is assert reachability: `js/sql-injection` fires when tainted data flows from a source to a sink across function boundaries, and that property is a query result, not a sentence. So the first row is a real gap in kind, not in effort. The second row is expressible because the prohibited shape is local and lexical, which is also why Cursor's own rule examples can cover literal secrets. The third row is the opposite failure mode: teams write a rule for something the documented default category already covers, then conclude the rule is what caught it.

Two cautions on reading that table. It records whether a defect class can be named in rule prose; it does not record whether Bugbot detects any of the three, and no such claim is made here. The three source files and the rule texts were checked in a private author-side pass with no analyser run - no CodeQL CLI invocation, no database build, no Bugbot review - so the table is a mapping exercise an independent reviewer can repeat by reading the documentation, not a measurement.

If you extend the exercise to your own queries, the class that will hurt is whichever one relies on path-sensitivity or on a build-time fact. A rule can say "no `eval`"; a rule cannot say "this string reaches this sink after two hops through a helper that takes it as a parameter". Sort your CodeQL query inventory along that line before deciding what Bugbot replaces, because the split is where the plan's real cost sits.

## What to keep on the CodeQL side during a parallel run: exports and alert history

If the migration is additive rather than substitutive, the parallel run has a concrete deliverable: a record of what the existing gate found that the new reviewer did not.

GitHub documents the mechanism. Its code-scanning REST endpoints exist so that an organisation can "create automated reports for the code scanning alerts in an organization or upload analysis results generated using offline code scanning tools", and the same API surface includes endpoints to upload and query SARIF data. That is enough to pull alert history on a schedule and to keep feeding results from other tools into the same view. What it does not tell you is retention policy for your plan, org-level permission boundaries for the token that pulls alerts, or how your accepted-risk decisions are recorded - none of which were exercised here, and all of which are worth confirming before the first export runs.

The shape of the parallel-run ledger is simple: for each pull request in the window, the alerts CodeQL raised, the findings Bugbot posted, and the overlap. Report the three counts separately rather than as a ratio. A percentage with no denominator discipline hides the case that matters most - a class CodeQL catches and no rule text covers - which is exactly the case a migration plan has to price.

## Monorepos: where the two tools' scopes actually differ

Monorepo questions usually collapse into "which is more accurate", which cannot be answered from documentation. The scoping difference can be. CodeQL analyses a database built from the whole codebase and evaluates queries over it, so a cross-package data flow is inside one analysis. Bugbot reviews a pull-request diff, so the relevant scope is the change plus whatever context the review prompt carries. On GitHub, enablement is by granted scope; on the other four hosts it is a per-repository toggle, which in a monorepo means one toggle for the whole tree rather than per package.

Three practical consequences, all of them documented rather than measured. Rule text that says "src/**" means the monorepo root unless you qualify it per package, so a single team rule written for one service will be applied to every package the repository enables. The 100,000-character combined cap is shared across the rules that apply to that repository, so in a monorepo with many packages' guidance files the cap is a real budget, not a formality. And the per-run rule table - requested with a verbose comment on the pull request - is the only signal that a package's rules were clipped, which is why keeping the table from a verbose run is cheap insurance.

None of this settles whether Bugbot is adequate for a monorepo. It does settle that "compare them on monorepos" has to be asked as two questions - what a whole-codebase query sees, and what a diff-scoped rule set says about it - because the two tools are not answering the same question.

## Multi-repository billing: usage, not seats

Bugbot moved to usage-based billing for Teams and Individual plans, announced on 2026-05-11, with existing customers transitioning at their first renewal after 2026-06-08. The familiar $40 per seat per month figure therefore describes only contracts that had not yet renewed when the change was published; quoting it as the current price is a factual error.

Cursor reports an average run cost of $1.00 to $1.50 depending on pull-request size and complexity. That is an average with no published distribution and no repository-size bands, so multi-repository spend is arithmetic over a stated range, not a quote:

- Assumption 1: 25 engineers, four pull-request updates per engineer per working day, 20 working days: 2,000 runs per month.
- Assumption 2: one run per update, no skipped runs, no discount.
- Result: 2,000 x $1.00 to $1.50 = **$2,000 to $3,000 per month**, before any effort or frequency change.

Change either assumption and the total moves linearly. Setting `triggers.frequency: oncePerPr` cuts the run count per pull request; pull requests above the default review-size limit are skipped and record no review usage, so large-PR-heavy repositories bill less than the arithmetic suggests. Effort is itself a billing control: Cursor reports that `high` effort finds 35% more bugs than `default` while the resolution rate stays at 80%, measured on internal runs with no sample size or confidence interval published, and effort levels are documented as available on usage-based plans only. Treat the 35% as a supplier claim and do not convert it into cost per fixed bug.

A parallel run doubles this line in the obvious way, and that is the cost of the migration question having no vendor answer: the window during which both tools bill is set by your own coverage comparison, not by a published schedule.

## What to measure in a pilot

Use the [review scorecard](/research/content-quality-batch2-2026-10/review-scorecard.csv) and keep two change sets apart: ordinary pull requests, and a controlled set with an answer key the reviewer never receives.

| Measure | Definition |
|---|---|
| Finding precision | Confirmed valid findings / reviewed findings |
| Known-defect recall | Detected seeded defects / all seeded defects |
| Accepted fixes | Changes a reviewer verified and kept |
| Review burden | Time checking findings, including false positives |
| Cost per accepted fix | Billed pilot spend / accepted fixes |

If a one-repository pilot consumes 120 runs at $1.25, spend is $150; with 30 accepted fixes that is $5 per accepted fix before reviewer time. With no accepted fixes, report the spend and zero fixes rather than a finite ratio. Run the same measurements against the existing review process, otherwise the pilot cannot show what Bugbot added beyond tests, static analysis and human review.

For the migration decision specifically, add one column: whether each finding is also present in the CodeQL alert set for the same commit. That single flag turns the pilot into the parallel-run ledger described above, and it is the only evidence that can justify retiring the old gate.

## The CI gate question

On GitHub the check is named `Cursor Bugbot`, and its default conclusion is neutral when Bugbot reports findings. Requiring that status therefore does not block a merge on unresolved findings by itself. A stricter behaviour exists as `fail-on-unresolved-issues`, described conditionally: "If fail-on-unresolved-issues behavior is available for your organization, enable it to make unresolved findings produce a failing status." Do not assume it is enabled in your plan, and verify it in the account before writing a policy that depends on it.

This matters for the migration answer: if your CodeQL gate blocks merges and your Bugbot check is neutral, a switch to Bugbot alone silently removes the block. Keep CodeQL required until you have decided, explicitly, whether the replacement gate blocks or advises.

## Verdict

**Adopt Bugbot now** if the repositories are on GitHub, pull-request volume is high enough that reviewers are the bottleneck, and the team will write at least the test-regression rule the product does not ship. **Run it alongside CodeQL, not instead of it,** if the security programme depends on alert lifecycles, SARIF export, historical alert retention or an audit trail, because none of those is documented for Bugbot and no vendor migration path exists to plan against. **Run a pilot** if hosts are GitLab, Bitbucket, Azure DevOps or Origin, where enablement is per repository, Azure DevOps Services is a public beta and Bitbucket Data Center is automatic-reviews-only. Treat "replace CodeQL with Bugbot" as an unanswerable question in the current documentation, and put the decision in front of whoever owns the audit trail rather than in front of the review-tooling owner.

## Revision note and sources

**Updated December 21, 2026.** This refresh answers the migration question the page previously inventoried as a gap: it adds the documented-versus-undocumented step table, the explicit statement that no vendor timeline exists with the term counts that support it, the three-defect rule-translation table, the alert-export paragraph, and the monorepo scoping section. The coverage matrix, rule model, onboarding, billing and pilot sections are retained, with the rule-limit and per-run rule-table details added from the current documentation. Re-reading the security pages also produced one correction rather than an addition: the product formerly described here as Vulnerability Scanner is published as Vulnerability Remediation, the pre-merge product is now Security Review with Security Reviewer agents on Automations, and the source-control support matrix has changed - Security Review covers Origin, GitHub, GitLab and Bitbucket Cloud, while Azure DevOps Services is a Bugbot public beta and Bitbucket Data Center is automatic-reviews-only on Teams and Enterprise. The publication date is unchanged; this is a refresh of the same URL.

All product statements were checked against these pages on 2026-12-21. The captures were hashed locally for the review record; this article publishes no downloadable evidence files, and the three-defect table above is complete as printed - the rule texts are in the article, not behind a link.

- [Bugbot documentation](https://cursor.com/docs/bugbot)
- [Security Review and Security Reviewer agents](https://cursor.com/docs/security-agents)
- [CodeQL query packs](https://docs.github.com/en/code-security/concepts/code-scanning/codeql/query-packs)
- [Code scanning REST API](https://docs.github.com/rest/code-scanning/code-scanning)
- [Bugbot changelog, June 2026](https://cursor.com/changelog/bugbot-updates-june-2026)
- [Bugbot billing change announcement, 2026-05-11](https://cursor.com/blog/may-2026-bugbot-changes)
- [GitHub: About code scanning](https://docs.github.com/en/code-security/code-scanning/introduction-to-code-scanning/about-code-scanning)

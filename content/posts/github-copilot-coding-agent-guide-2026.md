---
title: 'GitHub Copilot Coding Agent Guide 2026: GA Date, Plan Limits and the Issue-to-PR Workflow, Verified'
description: 'GitHub''s Copilot coding agent has been generally available since September 25, 2025, and current docs call it Copilot in the cloud. Dated per-plan AI-credit allowances, the legacy premium-request rates, and the issue-to-PR workflow, retrieved 2026-12-21.'
date: 2026-04-27 14:13:59+00:00
lastmod: '2026-12-21T12:30:00+00:00'
draft: false
schema: schema-github-copilot-coding-agent-guide-2026
tags:
- github-copilot
- ai-coding-agent
- background-agent
- github-actions
- developer-tools
cover:
  image: /images/github-copilot-coding-agent-guide-2026.png
  alt: 'GitHub Copilot Coding Agent Guide 2026: Autonomous Background Task Agent'
  relative: false
images:
- /images/github-copilot-coding-agent-guide-2026.png
---

You assign a GitHub Issue to Copilot, the agent opens a draft pull request in its own development environment, and when it is done it requests a review from you; if the change is wrong you leave a comment and it iterates. That loop is the whole product, and its availability history fits in one sentence: public preview on May 19, 2025 for Copilot Pro+ and Copilot Enterprise, general availability on September 25, 2025 for all paid Copilot subscribers. Everything else on this page is the dated detail behind that sentence, checked against GitHub's own pages on 2026-12-21.

## The short answer

| Question | Answer as of 2026-12-21 |
|---|---|
| When did the coding agent become generally available? | September 25, 2025, for all paid Copilot subscribers |
| What is it called now? | "Copilot cloud agent" in the billing reference; "Copilot in the cloud" for the experience on GitHub.com and GitHub Mobile |
| Which plans can use it? | All plans, including Copilot Free, subject to organization and enterprise policies |
| What is a plan's monthly allowance? | GitHub AI Credits: Pro 1,500 total, Pro+ 7,000, Max 20,000, Business 1,900 per user, Enterprise 3,900 per user |
| What happens past the allowance? | Business and Enterprise shared pools: "usage beyond the pool is charged at $0.01 USD per AI credit" (plans page) |
| Where is the official documentation? | https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github |

The rest of this article is the evidence for those cells, plus what the pages do not say. Where GitHub is silent — how many premium requests or AI credits a typical task burns, or the date AI-credit billing took effect for organizations and enterprises — this page says so instead of estimating.

## What the agent actually does

The generally-available changelog entry describes the product in one paragraph: the agent is "our asynchronous, autonomous developer agent", it opens a draft pull request and works in the background in its own development environment, it does this "through the power of GitHub Actions", and when it finishes it requests a review from you. You ask for changes by leaving comments on the pull request. Tasks GitHub lists for it are implementing features, fixing bugs, addressing technical debt, improving test coverage and updating documentation.

There are several entry points, and the changelog names three: assigning an issue to Copilot, the agents panel available on every page on GitHub, and the "Delegate to coding agent" button in Visual Studio Code. For Copilot Business and Copilot Enterprise, an administrator has to enable the agent from the "Policies" page before anyone can use it — a gate that appeared in the preview announcement as well and has not gone away.

The agent does not need a local checkout. In the current documentation's description of agentic work, Copilot "can research a repository, plan changes, and implement them in the background", editing files and running tests and linters "in a cloud development environment, rather than your local IDE". The same paragraph notes that computer use is available in that environment, for example to check how a change looks and behaves.

## Availability timeline, with dates

Three dates matter, and one of them is about billing rather than availability:

- 2025-05-19 — public preview, for Copilot Pro+ and Copilot Enterprise. Enterprise administrators had to enable the new coding-agent policy first. Using the agent consumed GitHub Actions minutes and Copilot premium requests "starting from entitlements included with your plan".
- June 4, 2025 — preview billing changed: "Starting June 4th, Copilot coding agent will use one premium request per model request the agent makes. This is a preview feature, and may be changed in the future." The sentence gives no year; 2025 is implied by the May 19, 2025 post it sits in, so treat the day as documented and the year as inferred from the post date.
- 2025-09-25 — general availability for all paid Copilot subscribers, per the changelog entry that carries that date in its own header and its article metadata.

Nothing in the pages reviewed dates free-plan availability. The plans page states that "Copilot in the cloud is available on all plans, including Copilot Free, subject to applicable organization and enterprise policies", which is a statement about the present, not a date. Readers who need the month the Free plan gained access will not find it here, and this article does not guess one.

## The name changed; the product did not

Two older names are still in circulation, and the current pages use neither consistently. The billing reference is titled "Requests in GitHub Copilot (legacy)" and its consumption table has a row for "Copilot cloud agent". The concept page that used to describe the coding agent at `/en/copilot/concepts/agents/cloud-agent/about-cloud-agent` now redirects to "GitHub Copilot on GitHub.com and GitHub Mobile", which introduces "the new Copilot in the cloud experience" and then says the article "explains both the newer Copilot in the cloud experience and the older Copilot cloud agent plus Copilot Chat experience".

So there are three labels for one capability: coding agent (the searched term, and the name in the 2025 changelog), cloud agent (the billing and session vocabulary), and Copilot in the cloud (the surface). GitHub documents no deprecation of "coding agent" and dates no rename, so treat the terms as interchangeable rather than sequential. Old deep links into the coding-agent path may land on the consolidated page instead of the section they promised.

## Plan allowances, dated

The plans page carries two tables that answer different questions, and they are easy to conflate. The overview table gives a plan's monthly price and either a base credit figure (individuals) or a per-user total (organizations). The individual-plans table splits the individual allowance into a base amount and a flex allotment. Both were read on 2026-12-21; neither table carries a publication date, so the date below is our retrieval date, not GitHub's effective date.

| Plan | Price per month (USD) | Base credits | Flex allotment | Total monthly AI credits |
|---|---|---|---|---|
| Copilot Pro | 10 | 1,000 | 500 | 1,500 |
| Copilot Pro+ | 39 | 3,900 | 3,100 | 7,000 |
| Copilot Max | 100 | 10,000 | 10,000 | 20,000 |

For organizations, the same page quotes a monthly fee per granted seat and a per-user total: Copilot Business at $19 per granted seat per month with "Total per user per month: 1,900", and Copilot Enterprise at $39 per granted seat per month with "Total per user per month: 3,900". Copilot access — the option for eligible enterprises that does not use Business or Enterprise seats — costs $0 for users who hold a GitHub Enterprise Cloud license or $10 per user per month as Copilot Standalone, and has "no included allowance" because usage is metered from the first call. The page also states plainly that "Copilot is not currently available for GitHub Enterprise Server."

Three structural facts sit behind those rows. Business and Enterprise "include a shared pool of AI credits", and the same paragraph prices the overflow: "These licenses contribute credits to a shared pool, and usage beyond the pool is charged at $0.01 USD per AI credit." That rate is scoped to the organizational shared pool exactly as the page scopes it — it is not stated there as a per-credit price for individual Pro, Pro+ or Max plans, and this article does not extend it to them. Copilot access cannot coexist with Business or Enterprise seats in one enterprise, and organizations inside an enterprise cannot pick a different billing model.

## What a task costs, in the unit GitHub documents

The legacy billing reference is the only page reviewed that prices a session rather than a credit. There, "Copilot cloud agent uses one premium request per session, multiplied by the model's rate", a session begins when you prompt Copilot to undertake a task, and "each real-time steering comment made during an active session uses one premium request per session, multiplied by the model's rate". The same table prices Copilot code review at 13 premium requests per pull-request review or per in-IDE review, and a dated note above it reads: "Starting June 1, 2026, Copilot code review will have a model multiplier of 13." Premium requests on the legacy model were 300 per month on Pro and 1,500 per month on Pro+, with additional requests at $0.04 each; billing for them began on 2025-06-18 for paid plans on GitHub.com and 2025-08-01 on GHE.com, and Spark and cloud-agent requests moved to dedicated SKUs on 2025-11-01.

Read that page's own title before using its numbers in a budget: it says "(legacy)", and the plans page it no longer matches prices every paid plan in GitHub AI Credits. The page bounds itself in its opening callout — "This article only applies to Copilot Pro and Copilot Pro+ subscribers on an existing annual plan who remained on legacy premium request-based billing after June 1, 2026" — so June 1, 2026 is the cut-over date the legacy unit is scoped against for those annual subscribers. What the pages reviewed still do not give is an effective date for AI-credit billing on Business or Enterprise, a conversion rate between premium requests and AI credits, or a per-task consumption figure. A reader planning spend should take the credit totals from the plans page, add the $0.01 per-credit overflow rate where they run a shared pool, and treat any per-task request figure as an estimate they have to measure on their own account.

That last point is worth being blunt about. The previous version of this article quoted "20-50 premium requests" for a complex task. No page reviewed states a per-task request count, and model rates multiply the base request, so a single number cannot be right across models. GitHub's documentation links readers to usage-monitoring pages — "Monitor AI credits usage" among them — rather than publishing a per-task figure, and that is the honest way to budget.

## Three environments, one session model

The current documentation reduces the moving parts to three: a client (web, the GitHub Copilot app, an IDE, GitHub Mobile, or the CLI), a session (the conversation and the activity), and an environment (where the work executes). It lists exactly three environment choices: Cloud, which is a cloud sandbox; GitHub Actions-based; and Remote, a connection to a custom environment.

The comparison table on that page is the most useful thing on it for anyone choosing, because it separates the two mainstream options on five axes:

| Dimension | GitHub Actions-based | Cloud sandbox |
|---|---|---|
| Session continuity | Sessions are only available on the GitHub website | Sessions can be shared and resumed across clients |
| Repository scoping | Requires a repository; changes are made only in that single repository context | Sessions can span repositories in one organization |
| Chat data retention | 28 days | Life of the account |
| Custom environments | Supports Actions-specific custom compute, network and setup configuration, and self-hosted runners | Honors repository and organization firewall allowlists, but no custom compute, Actions-specific setup steps or self-hosted runners |
| Customizations and tool sharing | Supports custom instructions, MCP servers, and content exclusions | Supports custom instructions, dotfiles personalization, repository and personal MCP servers, connectors, and content exclusions with one configuration across all cloud sandboxes |

GitHub adds an unsourced performance note: "Initial performance testing on GitHub indicates that sessions in cloud sandboxes completed execution faster on average than GitHub Actions-based sessions." No sample size, task set or figure is given, so read it as a directional claim from the vendor rather than a benchmark. The page also states that cloud and Actions compute draw on "the same monthly GitHub account allowance, separate from AI credits" — a second meter running beside the credit meter, and one that is easy to miss when you budget only for credits.

## Access rules and the limits that are actually documented

Access is ordinary GitHub permissioning with two wrinkles. Available features depend on plan and on organization policies, and repository owners or administrators "can disable Copilot for particular repositories, even when your plan and policies otherwise allow you to use it". Without write access to a repository, a Copilot session is read-only. Viewing organization data or sessions requires meeting the organization's single sign-on requirements, and session logs "do not replace your own review and testing".

The older version of this page asserted that the agent ignores content exclusions, that it is confined to GitHub-hosted repositories, and that it cannot ask clarifying questions. The current environment comparison lists content exclusions as supported in both Actions-based sessions and cloud sandboxes, so the exclusion claim is contradicted by the page reviewed here and has been removed rather than softened. The hosting claim stands only in the weak form GitHub states: Copilot is not available on GitHub Enterprise Server, and the agent works against GitHub repositories. The "cannot ask" point is not addressed in any page reviewed, so it is not repeated as fact.

What is not documented anywhere in these five pages: a concurrency limit on simultaneous sessions, a per-repository cap on agent-initiated pull requests, and a rollout schedule for any plan or region. Each of those is a question this article cannot answer, and pretending otherwise is how a guide stops being useful.

## Re-checking this in five minutes

The audit is mechanical, which is the point of dating every number. Open the five URLs in the verification block below and search each for these strings; if a string is gone or the number beside it changed, the corresponding section of this article is stale.

- GA entry: "generally available for all paid Copilot subscribers", and the header date "September 25, 2025".
- Plans page: "Total monthly AI credits", "Total per user per month: 1,900", "Total per user per month: 3,900", "available on all plans, including Copilot Free", and "charged at $0.01 USD per AI credit".
- Legacy billing page: "one premium request per session", "13 premium requests are consumed", "model multiplier of 13", "after June 1, 2026", "300 per month", "1500 per month", "$0.04/request".
- Copilot-on-GitHub page: "Sessions can be shared and resumed across clients", "Data is retained for 28 days", "Data is retained for the life of the account".
- Redirect check: request the old `/en/copilot/concepts/agents/cloud-agent/about-cloud-agent` path and confirm it still lands on the consolidated page.

Record the retrieval timestamp next to each hit. A docs page can change the same day you cite it, and "current" without a timestamp is not a claim anyone can audit.

## What this page verified, and when

All five sources below were retrieved on 2026-12-21 (UTC) in a single pass; quotations were copied from the fetched page text, not from memory or from other articles.

- https://github.blog/changelog/2025-09-25-copilot-coding-agent-is-now-generally-available — the GA date, the "all paid Copilot subscribers" scope, the draft-PR-and-review loop, the three entry points, the Business/Enterprise policy gate.
- https://github.blog/changelog/2025-05-19-github-copilot-coding-agent-in-public-preview/ — preview availability for Pro+ and Enterprise, Actions-minutes and premium-request consumption, the June 4th billing note.
- https://docs.github.com/en/copilot/get-started/plans — plan prices, base and flex credits, per-seat totals, the $0.01 per-credit shared-pool overflow rate, Copilot access pricing, "available on all plans, including Copilot Free", the GitHub Enterprise Server exclusion.
- https://docs.github.com/en/copilot/reference/copilot-billing/request-based-billing-legacy/copilot-requests — legacy request consumption per feature, the June 1, 2026 legacy-billing boundary and code-review multiplier note, legacy Pro and Pro+ allowances, the $0.04 rate, the 2025-06-18 and 2025-11-01 dates.
- https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github — client/session/environment vocabulary, the three environment options, the Actions-versus-cloud-sandbox comparison, access rules, the rename from the coding-agent concept page.

Two of those addresses are the pages GitHub currently serves, not the paths originally cited: the premium-request page now resolves to the request-based-billing-legacy path, and the coding-agent concept page resolves to the consolidated Copilot-on-GitHub page. Both redirects were observed on 2026-12-21. The two changelog links are the addresses GitHub's own posts were published under, but they now 301 to `blog.github.com` — they resolve, they just move the host in your address bar.

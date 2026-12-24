---
cover:
  alt: 'Copilot Agent Mode in the IDE: settings, policy and when to delegate'
  image: /images/github-copilot-agent-mode-2026.png
  relative: false
date: 2026-04-21 07:21:53+00:00
lastmod: '2026-12-23T18:25:11Z'
description: 'Copilot agent mode in the IDE is a local loop bounded by command approval and admin policy; delegating to a cloud session returns a pull request. Where the documented controls end, what a seat is billed in AI credits, and how to choose between them. Checked 2026-12-23.'
draft: false
schema: schema-github-copilot-agent-mode-2026
tags:
- github-copilot
- ai-coding
- agent-mode
- developer-tools
- developer-productivity
title: 'Copilot Agent Mode in the IDE: settings, policy and when to delegate'
---

Copilot now gives you two different ways to hand work to a model, and they fail in different places. Agent mode inside your editor is a local loop: Copilot decides which files to change, streams the edits, proposes terminal commands, and by default you approve each command before it runs. Delegation is the other direction: you hand a task to a cloud session, it works in its own environment, and a pull request comes back for review. The first is bounded by an approval gate you can see; the second is bounded by review after the fact. Everything below is about the first case — the editor loop — and about the two things a feature list will not tell you: which controls actually constrain it, and what it charges to your seat.

## The two surfaces, side by side

| Dimension | Agent mode in the IDE | Delegated cloud session |
|---|---|---|
| Where the work happens | Your editor, on your machine or a remote/Dev Container target | Its own environment: cloud sandbox, GitHub Actions-based, or remote |
| What you get back | Edits you watch, plus terminal commands you confirm | A pull request you review |
| Command approval | Required by default; an administrator or your editor settings can loosen it | No in-loop command approval; you review the diff afterwards |
| Repository scope | The workspace you have open | One repository (Actions-based) or across repositories in one organization (cloud sandbox) |
| Session continuity | Tied to that editor session | Shareable and resumable across clients in a cloud sandbox; website-only in the Actions-based environment |

The distinction matters because the safety story people tell themselves — "the agent can only touch what I can see" — is only true on the left column. On the right, the containment is the pull request and your branch protection, not a live approval prompt.

## Which chat modes you get depends on your IDE

GitHub documents chat modes one IDE at a time, and the five sections on that single page do not agree with each other. In the Visual Studio Code section, Copilot Chat runs in Ask, Agent, or Plan mode, switched from the agents dropdown at the bottom of the chat view. The JetBrains section is the outlier: its agent picker lists six entries — Agent, Ask, Plan and Edit modes, plus Copilot CLI and custom agents — which is four chat modes, one more than VS Code. Visual Studio documents two, Ask and Agent, and adds that chat modes are available in Visual Studio 17.14 and later; plan mode is not among them. Eclipse and Xcode document a different pair, agent mode and plan mode, and name no ask mode. Plan mode is the cheapest defence against a wrong turn wherever it is offered: asking for the plan first costs one turn and lets you reject the approach before any file changes. See [asking Copilot questions in your IDE](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/chat-with-copilot/chat-in-ide).

The page states its own limit in the "Using edit mode" section: edit mode is only available in Visual Studio Code and JetBrains IDEs. That is why the four-mode list in the legacy billing reference — ask, edit, agent, and plan — is not stale residue to be explained away; it names a mode some readers do see, depending on the editor they use. The practical consequence is narrow but real: a screenshot from one IDE showing a mode that another IDE's section does not name is not evidence that the second user is missing a setting, and the reverse is not evidence of a broken install. Check the mode selector in your own editor before assuming a colleague sees the same menu, and read the [legacy billing page](#what-a-seat-is-actually-billed-for) only for the exception it still governs.

## What bounds the agent inside your editor

The operative control is command approval, and GitHub states the default plainly in [using agent mode in your IDE](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/use-copilot-agents/use-agent-mode): you review the changes, and by default you approve commands before they run. It also states the caveat in the same paragraph — your administrator, or your own editor settings, may allow some commands to run automatically. So the gate exists, but it is configuration, not an invariant. If you have ever watched an agent run a test command without asking, that was a setting, not a bug.

The second control is availability. If the Agent option is missing from your mode selector, an enterprise or organization administrator may have disabled agent mode for your IDE. On Business and Enterprise plans that switch lives in the same policy surface that governs which Copilot features and models licensed users can reach, and organization owners cannot override a decision an enterprise owner has already fixed to a specific value. The mechanics are on [managing Copilot policies for your organization](https://docs.github.com/en/copilot/how-tos/administer-copilot/manage-for-organization/manage-policies) and, for the per-IDE surface list, on [Copilot in your IDE](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-in-ides).

What this means in practice: a team lead who assumes "our policy blocks that" should verify it against the enterprise-level setting, because an organization-level toggle may be inert. And a developer on a personal plan has no administrator at all — their only boundary is their own editor configuration and their willingness to read a diff.

## Content exclusion is a guardrail with published gaps

This is the claim most often mis-stated in secondary write-ups, so here is the scope in GitHub's own terms. Content exclusion is not a filesystem security boundary and cannot guarantee prevention of every form of file access. It is a guardrail for the tools GitHub controls, and it is not guaranteed to be respected by third-party MCP servers or clients. For an agent in an IDE, it prevents the agent from reaching excluded files through Copilot tools and screens identifiable file paths in commands and scripts before they run, but it might not detect indirect file access. It also does not currently apply to symbolic links or to repositories on remote filesystems.

Two further constraints follow from the same page at [content exclusion](https://docs.github.com/en/copilot/concepts/context/content-exclusion). First, the feature is scoped to Copilot Business and Copilot Enterprise; it is configured by repository administrators, organization owners, and enterprise owners. A solo subscriber on Pro or Pro+ has no exclusion control at all, which is a real gap rather than a setting they have not found yet. Second, an indirect read — a build script that globs a directory, a generated file that inlines a config — is exactly the case the documentation declines to promise coverage for. If excluded material must never reach a model, the dependable control is not having it in the workspace the agent can reach.

A separate filter is easy to conflate with this one. Copilot can suggest code matching public repositories, and whether a match is blocked or shown with matching-code detail depends on the policy on your account or organization. In the section on [references to matching public code](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-in-ides), GitHub characterises matches to public code as typically occurring in less than one percent of inline suggestions, and notes that the public-code index excludes private repositories and code hosted outside GitHub. That figure is GitHub's own description of inline completions, not a property of agent-mode edits, and it should not be carried across.

## What a seat is actually billed for

Copilot usage is now measured in GitHub AI credits, where 1 AI credit equals $0.01 USD. All individual plans, Copilot Free included, carry a monthly AI credit allowance that varies by plan, and for each paid plan that allowance is composed of fixed base credits plus a variable flex allotment. The published paid-plan allowances are:

| Plan | Price per month | Base credits | Flex allotment | Total monthly credits |
|---|---|---|---|---|
| Copilot Pro | $10 USD | 1,000 | 500 | 1,500 |
| Copilot Pro+ | $39 USD | 3,900 | 3,100 | 7,000 |
| Copilot Max | $100 USD | 10,000 | 10,000 | 20,000 |

Copilot Free and Copilot Student have allowances too, but the billing page does not publish their credit amounts or say whether they split into base and flex, so they are not in the table above.

Included credits do not carry over: unused credits are forfeited and the allowance resets at 00:00:00 UTC on the first day of the month, regardless of your subscription billing date. Features that call a model draw on the same allowance across surfaces — chat, CLI, cloud agent, Spaces, Spark, and third-party coding agents. Agent mode is in that set, and the agent-mode page repeats the same line under every IDE tab: each prompt you enter consumes GitHub AI credits. The tables and the reset rule come from [usage-based billing for individuals](https://docs.github.com/en/copilot/concepts/billing/usage-based-billing-for-individuals).

What is not billed is worth as much attention: code completions and next edit suggestions are not charged in AI credits and remain unlimited on all paid plans. The consequence is a budgeting fact that surprises people — the inline completion you use all day is not what erodes your allowance; the agent loop is, because a single task can involve multiple model calls as it plans, edits, reads results, and iterates. GitHub documents that multiplier as a general property of agentic features and publishes no per-task figure, so any article quoting a number of credits or requests for "a typical agent task" is estimating, not citing. This page does not.

There is one live exception to the credit model. If you are a Copilot Pro or Pro+ subscriber on an existing annual plan who stayed on request-based billing after 1 June 2026, premium requests still govern, and the counting rule is narrow: for agentic features only the prompts you send count, so actions the agent takes autonomously — tool calls and the like — do not. Chat uses one premium request per prompt multiplied by the model's rate, and the page's own list for Copilot Chat in an IDE is ask, edit, agent, and plan modes. If you are not in that cohort, that page does not apply to you. The exact scope is on [copilot requests under legacy billing](https://docs.github.com/en/copilot/reference/copilot-billing/request-based-billing-legacy/copilot-requests).

## A decision table for local versus delegated work

This table is a synthesis, not a measurement: every row restates something the linked GitHub pages say about each surface, and nothing in it was benchmarked.

| Question to ask yourself | If yes, stay in the IDE | If yes, delegate to the cloud |
|---|---|---|
| Can I review this while it happens? | Yes — you can redirect mid-run, which requires being present | No — you would rather review a finished diff later |
| How reversible is a wrong turn? | Cheap to undo; you approve commands before they run | Expensive; you want a branch and a PR as the containment |
| Do I know what "done" means? | Roughly — you want to steer toward it | Precisely — clear acceptance criteria can be written up front |
| Does it need my machine's state? | Yes: local services, credentials, a running stack | No — a clean environment is fine or better |
| Does it span repositories? | No | Yes, and you accept a cross-repo session in an org's cloud sandbox |

One caveat on the environment choice before you delegate: the three cloud environments are not interchangeable. The Actions-based environment keeps sessions on the website and retains chat data for 28 days, while a cloud sandbox lets sessions be shared and resumed across clients and retains data for the life of the account. Cloud sandboxes also honour repository and organization firewall allowlists but do not support custom compute, Actions-specific setup steps, or self-hosted runners. Those differences are documented on [about the coding agent](https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-coding-agent). GitHub also states that its initial performance testing showed cloud sandboxes completing faster on average than Actions-based sessions — that is a vendor statement about its own environments, not an independent comparison.

## When delegation is the right call

Delegate when the work is specifiable without a conversation: a scoped bug with a reproduction, a dependency bump, a test-coverage gap, a documentation update. Stay local when the work is a conversation — when you would change your mind after seeing the first diff, or when the value is in watching how the change lands. The pattern that holds up is to use the editor loop to find the shape of the fix, then hand the mechanical remainder to a cloud session with the acceptance criteria you just learned.

If you are making that hand-off for the first time, the issue-to-pull-request mechanics — what triggers a session, how it reports back, and how to steer it with comments — are covered in the [Copilot coding agent walkthrough](/posts/github-copilot-coding-agent-guide-2026/). This page deliberately stops at the decision, because the two workflows have different review models and mixing the instructions is how people end up expecting a live approval prompt in a cloud session that does not have one.

## Pre-flight checklist before you turn the agent loose

- Confirm the policy, not the menu: check whether agent mode is enabled at the level that actually governs you, since an organization setting can be overridden by an enterprise one.
- Write down what exclusion covers and what it does not — indirect reads, third-party MCP servers, symlinks, and remote filesystems are outside the promise.
- Decide whether command auto-approval is on, and for whom. If you cannot answer that question, treat the approval gate as open.
- Check the allowance before a heavy day, and remember that completions are free while agent turns are not.

## What changed in this revision

This page previously described a different product surface and is corrected here rather than silently rewritten. Removed as unsupported: the claim that a typical agent task consumes 10–50 premium requests; the assertion that inline-only usage leaves 80% of Copilot's value unused; third-party adoption figures about user counts and Fortune 100 penetration; a quoted share of generated Python containing security weaknesses; cross-tool benchmark percentages; and the $0.04 per-request overage price as a general model. Corrected: chat-mode lists differ by IDE rather than forming one three-mode surface — the VS Code section documents Ask, Agent, and Plan; the JetBrains agent picker lists Agent, Ask, Plan and Edit modes alongside Copilot CLI and custom agents, with the page's note that edit mode is available only in VS Code and JetBrains IDEs; Visual Studio documents Ask and Agent only, available in version 17.14 and later; and Eclipse and Xcode document agent and plan mode — so the earlier blanket claim that Edit is not a selectable mode is wrong for two of these IDEs; billing is measured in AI credits for current plans, with premium requests surviving only as a legacy exception; and delegated cloud work is three environments rather than Actions only. The earlier statement that the coding agent ignores content exclusion is withdrawn — the documentation states the opposite for agents in the IDE, CLI, and the Copilot app, while declining to promise coverage for third-party MCP servers and indirect access.

## What this page does not claim

No agent session was run and no credits were spent to produce this page, so there is no measurement of per-task cost, no timing comparison, and no test of whether an approval gate can be bypassed in a given configuration. All evidence is first-party GitHub documentation checked on 2026-12-23, listed above by section. Business and Enterprise per-seat credit allowances are not stated on the billing page used here and are therefore not asserted. Menu paths and mode-selector wording change between releases and editor versions, so the directions above describe the control rather than a pixel position. Where the documentation is inconsistent — three modes in the VS Code section, four chat modes alongside Copilot CLI and custom agents in the JetBrains picker, two in Visual Studio (Ask and Agent) and two in Eclipse and Xcode (agent and plan), and a four-mode list in the legacy billing reference — each wording is reported against the IDE it describes instead of being flattened into one product truth.

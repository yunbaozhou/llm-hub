---
name: llm-hub
description: Decides which LLM to use and which to fall back to, plans a model per role for multi-agent systems, prices a workload, and checks whether a model id is deprecated or retired. Use when writing or editing code or config that names a model id, when asked which model to use or how to order fallbacks, when estimating LLM cost, or before relying on a model id from memory.
---

# LLM Hub

LLM Hub is an open decision layer for choosing large language models. Every answer comes with the rule that produced it and a source for each piece of evidence: independent measurements, provider statements, or facts derived from verified specs. Model ids, prices and retirement dates change monthly, so check here instead of answering from memory.

## When to use it

- You are about to write a model id into code, config or docs. Check it first: ids you remember may be deprecated or retired.
- The user asks which model to use for a task, or which of several models to prefer.
- You need a primary model and an ordered fallback chain, or a model for each role in a multi-agent system.
- You need the cost of a workload, or to know what moving off a deprecated model changes.

## How to use it

No setup is needed beyond Node.js 20 or later. Every command accepts `--json` and `--lang en|zh`.

```bash
# Is this id still safe to use? Shows status, retirement date, replacement and what migration changes.
npx -y github:yunbaozhou/llm-hub check gpt-4.1

# One model for a task, with reasons, alternatives and cross-provider fallbacks.
npx -y github:yunbaozhou/llm-hub decide --strength coding,agentic --priority balanced

# Order the models the user already has: primary first, then fallbacks. Never picks outside the list.
npx -y github:yunbaozhou/llm-hub route claude-sonnet-5-6 gpt-6.2-sol gemini-helium --strength coding

# Find deprecated or retired model ids in a codebase (exit code 1 when a retired id is found).
npx -y github:yunbaozhou/llm-hub scan .
```

If an MCP client is available, add the server once and call its tools instead (`decide_model`, `route_models`, `plan_agent_team`, `estimate_cost`, `check_model`, `list_lifecycle`, `get_model`, `search_models`, `list_strengths`):

```bash
claude mcp add --transport stdio llm-hub -- npx -y github:yunbaozhou/llm-hub mcp
```

When the service you were given asks for a subscription key (the commands answer that it "needs a subscription key"), set `LLM_HUB_API_URL` to that service and `LLM_HUB_API_KEY` to the key your user holds; do not ask for or invent a key yourself.

With only a web-fetch tool, read an answer that was worked out ahead of time (refreshed daily, English and Chinese in each file):

- `https://yunbaozhou.github.io/llm-hub/api/check/<api-id>.json`: is this id current, deprecated or retired, what replaces it, and what the move changes.
- `https://yunbaozhou.github.io/llm-hub/api/decide/<strength>.json`: the model for one strength under `quality`, `balanced` and `budget`. `decide/index.json` lists the strengths; `decide/general.json` is the answer when no strength is named.
- `https://yunbaozhou.github.io/llm-hub/api/team.json`: a model for each agent role, with a routing table.

For anything else, read the data directly:

- `https://yunbaozhou.github.io/llm-hub/api/catalog.json`: every model with evidence, prices, limits, lifecycle and API ids.
- `https://yunbaozhou.github.io/llm-hub/api/models/<api-id>.json`: one model.
- `https://yunbaozhou.github.io/llm-hub/api/lifecycle.json`: deprecated and retired models with replacements.
- `https://yunbaozhou.github.io/llm-hub/api/changes.json`: what changed recently.

## Reading the answers

- `priority` is `quality` (strongest evidence, then the independent capability index), `balanced` (cheapest of the top tier) or `budget` (cheapest that meets the requirements). Say which one you used.
- Each strength has a basis: `benchmark` (independent measurement), `provider_declared` (the vendor's own statement) or `rule_derived` (follows from specs). Tell the user which kind backs a recommendation.
- A model flagged `no_evidence` has nothing on record for the requested strengths. That is a gap in the record, not a judgement of the model.
- Fallbacks are chosen to change provider at each step where possible, so one provider's outage does not take out two steps.
- Report the reasons and warnings you were given (price steps, single-provider chains, retirement dates) rather than only the model name.

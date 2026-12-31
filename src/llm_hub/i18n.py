"""Interface text in two languages.

Chinese is the source language. Templates write the Chinese string and pass it through
``t``; ``ENGLISH`` maps each source string to its English text. A missing entry falls
back to the source, so a page never breaks; ``tests/test_i18n.py`` scans the templates
and fails on a missing entry instead.

Two conventions keep the table flat:

- A value may be a ``(one, other)`` pair when the English wording depends on ``count``.
- The same Chinese word sometimes needs two English forms (模型 is "Models" in the menu
  and "Model" above a table column). Such a call passes ``context`` and is stored under
  ``"source|context"``.

The browser has its own table in ``static/texts.js``; the tests keep shared entries equal.
"""

import re
from collections.abc import Callable
from typing import Any

from markupsafe import Markup, escape

LANGUAGES = ("zh", "en")
CJK = re.compile(r"[\u2e80-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")

ENGLISH: dict[str, str | tuple[str, str]] = {
    # --- Punctuation that joins translated pieces -----------------------------
    "、": ", ",
    "，": ", ",
    "；": "; ",
    "　": " ",
    "{label}：{value}": "{label}: {value}",
    "（{count}）": " ({count})",
    # --- Navigation and page frame --------------------------------------------
    "选型": "Decide",
    "算成本": "Cost",
    "配编队": "Team",
    "排主备": "Route",
    "查下线": "Lifecycle",
    "模型": "Models",
    "对比": "Compare",
    "接入": "Connect",
    "厂商": "Providers",
    "变更": "Changes",
    "试试：": "Try: ",
    "重构一个大型代码库": "Refactor a large codebase",
    "从扫描的发票里抽取字段，量很大，要便宜": "Extract fields from scanned invoices, high volume, low cost",
    "联网查资料，写一份有出处的报告": "Research the web and write a report with citations",
    "客服聊天机器人，回答要快": "A customer-support chatbot that answers fast",
    "偏好投票": "preference votes",
    "使用会话": "usage sessions",
    # --- Answers worked out ahead of time ----------------------------------------
    "算好的答案，只会取网页的智能体也能用：这个模型 ID 还能不能用、何时下线、官方替代，以及换过去会变什么": (
        "An answer worked out ahead of time, usable by an agent that can only fetch a URL: "
        "whether this model id is still safe to call, when it retires, the official "
        "replacement, and what moving to it changes"
    ),
    "算好的答案：某项长处在质量优先、均衡、省钱优先下各选哪个模型，附理由、证据和备用。{index} 列出全部": (
        "Answers worked out ahead of time: the model for one strength under quality, balanced "
        "and budget, with reasons, evidence and fallbacks. {index} lists them all"
    ),
    "算好的答案：每个智能体角色用哪个模型，附路由表": (
        "An answer worked out ahead of time: a model for each agent role, with a routing table"
    ),
    # --- Command line ------------------------------------------------------------
    "命令行：一条命令，不用部署": "Command line: one command, nothing to deploy",
    "只需要 Node 20 以上。命令行读取本站每天发布的目录文件，用和页面相同的规则在你的机器上计算；不需要 Python，也不需要运行任何服务。": (
        "Needs only Node 20 or later. The command line reads the catalog file this site "
        "publishes every day and applies the same rules as the pages, on your machine. "
        "No Python and no service to run."
    ),
    "这个 ID 还能用吗，换到替代型号会变什么": (
        "Is this id still safe to call, and what does moving to its replacement change"
    ),
    "说出任务和月预算，得到一个模型": "Name the task and a monthly budget, get one model",
    "给自己手里的模型排主备，并写成网关配置": (
        "Order the models you have, and write the order as gateway configuration"
    ),
    "找出代码里已废弃或已下线的模型 ID": "Find deprecated or retired model ids in your code",
    "用法": "Usage",
    "说明": "Description",
    "把主备顺序写成 LiteLLM、OpenRouter、Vercel AI SDK、Portkey、LangChain 或 Pydantic AI 的配置。按惯例拼出来的模型 ID 会被点名，提示使用前确认。排主备和配编队的页面上也能选": (
        "Writes the order as configuration for LiteLLM, OpenRouter, Vercel AI SDK, Portkey, "
        "LangChain or Pydantic AI. Model ids built by convention are named, so you can check "
        "them before use. The Route and Team pages offer the same choice"
    ),
    "输出 JSON，或改用中文。每个命令都支持": "Prints JSON, or answers in Chinese. Every command takes both",
    "在 CI 里扫描仓库，发现已下线的模型 ID 就让检查失败：{uses}。可以设置提前多少天开始报错": (
        "Scans the repository in CI and fails the check when a retired model id is found: "
        "{uses}. You can set how many days ahead of a retirement it starts failing"
    ),
    "智能体技能": "Agent skill",
    "仓库里的 {file} 告诉编码智能体什么时候该来查：写下模型 ID 之前、选模型的时候、估算成本的时候": (
        "{file} in the repository tells a coding agent when to look here: before writing a "
        "model id, when choosing a model, when estimating cost"
    ),
    "零部署（npx，stdio，读取本站每天发布的目录）": (
        "Nothing to deploy (npx, stdio, reads the catalog this site publishes daily)"
    ),
    "{decide} 和 {route} 还接受月预算上限 {budget}；{route} 接受 {export}，把顺序写成网关配置；{check} 返回的 {migration} 说明换到替代型号后价格、上限和能力的变化；{cost} 返回的 {warnings} 提醒价格台阶。": (
        "{decide} and {route} also take a monthly budget cap, {budget}. {route} takes "
        "{export} to write the order as gateway configuration. {check} returns {migration}: "
        "what moving to the replacement changes in price, limits and abilities. {cost} "
        "returns {warnings} when a workload sits on a price step."
    ),
    "{routes} 和 {teams} 加上 {export} 时，同时返回可以直接粘贴的配置；{decisions} 和 {routes} 接受 {budget}；{check} 返回 {migration}。": (
        "With {export}, {routes} and {teams} also return configuration ready to paste. "
        "{decisions} and {routes} take {budget}. {check} returns {migration}."
    ),
    # --- Export and migration ----------------------------------------------------
    "配置格式": "Configuration format",
    "通用 JSON": "Plain JSON",
    "查看换到替代型号会有哪些变化": "See what moving to the replacement changes",
    # --- Change history ---------------------------------------------------------
    "目录的变更记录：哪个模型新增、移除、被废弃、公布了下线日期或替代、调了价格或上下文窗口，按日期排列，可用 Atom 订阅。": (
        "The catalog's change history: models added, removed or deprecated, retirement "
        "dates and replacements announced, prices and context windows changed. Ordered by "
        "date, with an Atom feed."
    ),
    "哪个模型新增了、被废弃了、公布了下线日期、调了价格或上下文窗口，按日期记在这里。每次构建站点，都把新目录和已经发布的目录逐个模型比对，不一样的地方记成一条。": (
        "Models added or deprecated, retirement dates announced, prices and context windows "
        "changed, recorded here by date. Each build of the site compares the new catalog with "
        "the published one, model by model, and records every difference as one entry."
    ),
    "（Atom 订阅）": " (Atom feed)",
    "全部记录": "Every entry",
    "共 {total} 条，新的在前，最多保留最近 {limit} 条。价格是第一档每百万 tokens 的价格；分数、长处和核验日期的变化不记。": (
        "{total} entries, newest first; the latest {limit} are kept. Prices are per million "
        "tokens on the first tier. Changes to scores, strengths and verification dates are "
        "not recorded."
    ),
    "变了什么": "What changed",
    "之前": "Before",
    "之后": "After",
    "不再收录": "No longer listed",
    "未公布": "Not announced",
    "变更记录": "Change history",
    "还没有记录到变更": "No changes recorded yet",
    "记录从下一次包含变更的构建开始。那次构建发现模型新增、移除、状态变化、公布下线日期或替代、调价、调整上下文窗口，就会在这里留下一条。": (
        "The record starts with the next build that finds a change: a model added or removed, "
        "a status change, a retirement date or replacement announced, a price or context "
        "window changed."
    ),
    "这个服务没有配置变更记录": "This service has no change history configured",
    "变更记录是静态站点构建时生成的文件。把一份 {file}（例如 {example}）的本地路径写进环境变量 {variable}，这里就会列出其中的记录。数据库里逐字段的增量变更，可以直接调用 {endpoint}。": (
        "The change history is a file written when the static site is built. Put the local "
        "path of a {file} (for example {example}) in the environment variable {variable} and "
        "its entries are listed here. For field-level changes in the database, call {endpoint}."
    ),
    "变更记录：模型新增、移除、状态变化、下线日期、官方替代、价格和上下文窗口的变化，每条带变更前后的值，新的在前": (
        "Change history: models added and removed, status changes, retirement dates, official "
        "replacements, price and context-window changes, each with the value before and "
        "after, newest first"
    ),
    "同一份变更记录的 Atom 订阅源": "The same change history as an Atom feed",
    "API 与 MCP": "API and MCP",
    "跳到正文": "Skip to content",
    "主导航": "Main navigation",
    "切换深浅色": "Switch between light and dark",
    "深色": "Dark",
    "浅色": "Light",
    "{count} 个模型待对比": "{count} selected to compare",
    "并排对比": "Compare side by side",
    "清空": "Clear",
    "该用哪个大模型，直接给你答案：选型、算成本、给多智能体配模型、检查模型是否下线。每条理由都有出处，智能体可以通过数据文件、MCP 和 REST 直接使用。": (
        "Which large language model to use, answered: pick a model, price a workload, "
        "staff a multi-agent team, and check whether a model has been retired. Every "
        "reason links to its source. Agents can use it through data files, MCP and REST."
    ),
    "这是静态站点：选型、成本、编队和对比都在你的浏览器里计算；REST 与 MCP 接口需要运行完整服务。": (
        "This is a static site. Decisions, costs, teams and comparisons are computed in "
        "your browser. The REST and MCP interfaces need the full service running."
    ),
    "长处只来自三类依据：独立实测、厂商官方说明、已核验规格的规则推导。本站不做自评打分。": (
        "Strengths come from three kinds of evidence only: independent measurements, "
        "provider statements, and rules applied to verified specs. This site assigns no "
        "scores of its own."
    ),
    "独立数据来自 {source}、{arena} 和 {metr}，均按 {license} 使用，每天同步。": (
        "Independent data comes from {source}, {arena} and {metr}, each used under {license} "
        "and synced daily."
    ),
    # --- Shared labels ----------------------------------------------------------
    "复制": "Copy",
    "复制 API ID": "Copy API ID",
    "加入对比": "Add to compare",
    "未收录": "Not recorded",
    "未说明": "Not stated",
    "不限": "No limit",
    "全部": "All",
    "上下文": "Context",
    "每百万 tokens": "Per million tokens",
    "入": "in",
    "出": "out",
    "核验": "Verified",
    "价格未收录": "Price not recorded",
    "暂无长处记录": "No strengths recorded",
    "另有：": "Also: ",
    "另 {count} 项": "{count} more",
    "长处": "Strengths",
    "长处|field": "Strength",
    "厂商|field": "Provider",
    "模型|column": "Model",
    "来源": "Sources",
    "来源|column": "Source",
    "输入": "Input",
    "输出": "Output",
    "最大输出": "Max output",
    "接口特性": "API features",
    "权重": "Weights",
    "最近核验": "Last verified",
    "官方建议改用": "Recommended replacement",
    "需要 JavaScript 来计算": "This page needs JavaScript to calculate",
    "也可以调用接口：{call}。": "You can also call the API: {call}.",
    "也可以调用接口：{call}，或 MCP 工具 {tool}。": (
        "You can also call the API: {call}, or the MCP tool {tool}."
    ),
    # --- Evidence legend ----------------------------------------------------------
    "在独立机构的公开评测里，排在有实测的在售模型前三分之一。": (
        "Ranks in the top third of measured, in-service models in an independent public evaluation."
    ),
    "出自厂商官方文档的定位或说明。": "Stated in the provider's official documentation.",
    "由已核验的规格按固定规则得出，规则写在说明里。": (
        "Follows from verified specs by a fixed rule. The rule is given in the note."
    ),
    # --- Decide (home) ------------------------------------------------------------
    "该用哪个模型，直接给你答案": "Which model to use, answered",
    "该用哪个模型，": "Which model to use,",
    "直接给你答案。": "answered.",
    "说出要做的事和你看重什么，这里给出一个选择、选它的理由，以及出问题时的备用方案。每条理由都能点开来源。": (
        "Describe the task and what matters to you. You get one model, the reasons it was "
        "picked, and fallbacks for when it fails. Every reason links to its source."
    ),
    "用一句话描述任务（可选）": "Describe the task in one sentence (optional)",
    "例如：从扫描的发票图片里抽取字段，量很大，要便宜": (
        "For example: extract fields from scanned invoice images, high volume, keep it cheap"
    ),
    "或者直接选（可多选）": "Or pick strengths directly (one or more)",
    "看重什么": "What matters most",
    "上下文不少于": "Context at least",
    "只看开放权重": "Open weights only",
    "必须能看图": "Must read images",
    "按我的用量算成本，设预算上限": "Price it for my workload and set a budget cap",
    "每次请求输入 tokens": "Input tokens per request",
    "每次请求输出 tokens": "Output tokens per request",
    "每月请求数": "Requests per month",
    "输入中命中缓存的比例 %": "Cached share of input, %",
    "每月预算上限（美元）": "Monthly budget cap (USD)",
    "不填时按参考用量比价：每月 1,000 次请求，每次输入 3,000、输出 1,000 tokens。": (
        "Left blank, prices use the reference workload: 1,000 requests a month, each with "
        "3,000 input and 1,000 output tokens."
    ),
    "查看结果": "Show results",
    "当前旗舰": "Current flagships",
    "{count} 个模型有相关证据，按命中项数和证据强弱排列。": (
        "{count} model has evidence for these strengths.",
        "{count} models have evidence for these strengths, ordered by how many they match "
        "and how strong the evidence is.",
    ),
    "还没有选任务。下面按独立综合指数和核验时间列出近期核验过的模型。": (
        "No task chosen yet. Below are recently verified models, ordered by the independent "
        "capability index and verification date."
    ),
    "没有模型同时满足这些条件": "No model meets all of these conditions",
    "去掉一项长处或放宽约束再试。": "Remove a strength or relax a constraint, then try again.",
    "答案是怎么来的": "How the answer is reached",
    "这里不给模型打分。先看哪些模型对你要的长处有证据，再按你看重的东西在它们之间选；证据相同时，看 Epoch AI 的独立能力指数。圆点的墨色深浅就是证据强弱；没有圆点表示目录里没有证据，不代表模型做不到。": (
        "Models are not scored here. First come the models with evidence for the strengths "
        "you need; the choice among them follows what matters to you. When evidence is "
        "equal, Epoch AI's independent capability index decides. A darker dot means "
        "stronger evidence. No dot means the catalog has no evidence, not that the model "
        "cannot do it."
    ),
    "让智能体自己来问": "Let agents ask for themselves",
    "同一套规则通过 MCP、REST 和一份可直接下载的目录文件提供。智能体可以要一个答案、给一支多智能体队伍配模型，或者在调用前检查某个模型 ID 是否还有效。": (
        "The same rules are available over MCP, REST and a catalog file you can download. "
        "An agent can ask for one answer, staff a multi-agent team, or check that a model "
        "ID is still valid before calling it."
    ),
    "整份目录（JSON，可离线决策）": "Whole catalog (JSON, decide offline)",
    "本地 MCP（stdio，自带数据）": "Local MCP (stdio, ships its own data)",
    "查看全部工具与接口": "See all tools and endpoints",
    "收录 {providers} 家厂商的 {versions} 个模型版本，其中 {fresh} 个在近一年内核验过且仍在服务。最近核验：{date}。": (
        "{versions} model versions from {providers} providers. {fresh} were verified in the "
        "past year and are still in service. Last verified: {date}."
    ),
    # --- Cost -----------------------------------------------------------------------
    "填入一次请求的大小和每月的请求量，看同一份工作在每个模型上要花多少钱。按请求长度和日期自动套用对应的价格档位。": (
        "Enter the size of one request and how many you send a month to see what the same "
        "work costs on each model. The price tier for the request size and date is applied "
        "automatically."
    ),
    "命中缓存的输入比例 %": "Cached share of input, %",
    "只看有这项长处的": "Only models with this strength",
    "全部模型": "All models",
    # --- Team -----------------------------------------------------------------------
    "多智能体系统里让每个角色都用最贵的模型，是成本失控最快的方式。选出你的角色，这里给每个角色配一个模型和跨厂商的备用模型，并生成可以直接粘贴的路由表。": (
        "Giving every role in a multi-agent system the most expensive model is the fastest "
        "way to lose control of cost. Pick your roles. Each one gets a model and fallbacks "
        "from other providers, plus a routing table you can paste."
    ),
    "队伍里有哪些角色": "Roles on the team",
    "按角色默认": "Default per role",
    "全部质量优先": "Quality first for all",
    "全部均衡": "Balanced for all",
    "全部省钱优先": "Budget first for all",
    "默认下，规划和审查看质量，编码、研究、写作求均衡，抽取和摘要求省钱。": (
        "By default, planning and review go for quality; coding, research and writing are "
        "balanced; extraction and summarizing go for budget."
    ),
    "只用开放权重模型": "Open-weight models only",
    "只从我有的模型里配": "Use only the models I have",
    "每行一个或用逗号分隔。留空时从整个目录里选。": (
        "One per line, or separated by commas. Leave empty to choose from the whole catalog."
    ),
    # --- Route ----------------------------------------------------------------------
    "你手里已经有一组模型：公司批准的、网关里配好的、自己有密钥的。把它们贴进来，说出任务，这里告诉你先用哪个、出问题时依次回退到哪个，以及清单里哪些已经不能用了。只在你给的模型里排，不会推荐清单以外的。": (
        "You already have a set of models: approved by your company, configured in your "
        "gateway, or ones you hold keys for. Paste them in and describe the task. You get "
        "which one to call first, the order to fall back in, and which entries can no "
        "longer be used. Only your models are ordered; nothing outside the list is "
        "recommended."
    ),
    "我能用的模型（每行一个，或用逗号分隔。API ID、网关写法如 {example}、模型名都可以）": (
        "Models I can use (one per line, or separated by commas; API IDs, gateway "
        "spellings such as {example}, and model names all work)"
    ),
    "每一步回退尽量换一家厂商": "Change provider at each fallback step where possible",
    # --- Lifecycle ------------------------------------------------------------------
    "模型平均一年多就会被废弃。输入你正在用的模型 ID，看它是否还有效、什么时候下线、官方建议换成什么。": (
        "Models are deprecated after a little over a year on average. Enter a model ID you "
        "use to see whether it is still valid, when it retires, and what the provider "
        "recommends instead."
    ),
    "模型 ID 或名称": "Model ID or name",
    "例如 gpt-4.1 或 claude-3-7-sonnet": "For example gpt-4.1 or claude-3-7-sonnet",
    "检查": "Check",
    "即将下线": "Retiring soon",
    "厂商已公告、下线日期还没到。今天是 {today}。": (
        "Announced by the provider, with a retirement date still ahead. Today is {today}."
    ),
    "下线日期": "Retirement date",
    "还剩": "Time left",
    "{count} 天": ("{count} day", "{count} days"),
    "没有已公告的下线": "No retirements announced",
    "目录里的在售模型目前都没有下线日期。": (
        "No in-service model in the catalog has a retirement date."
    ),
    "已经下线": "Retired",
    "按下线时间从近到远。画像页保留，可以查到当时的规格。": (
        "Most recent first. Profile pages are kept, so the specs at the time can still be "
        "looked up."
    ),
    "日期未公布": "Date not published",
    # --- Models list ----------------------------------------------------------------
    "默认只列近一年内核验过、且没有下线的模型。已下线和更早的记录保留为历史，可以勾选后一并查看。": (
        "By default this lists models verified in the past year that have not been "
        "retired. Retired models and older records are kept as history; tick the box to "
        "include them."
    ),
    "名称或 API ID": "Name or API ID",
    "例如 gpt-6.2-sol": "For example gpt-6.2-sol",
    "包含历史记录": "Include history",
    "筛选": "Filter",
    "{count} 个模型": ("{count} model", "{count} models"),
    "按最近发布或核验的时间排列。": "Ordered by most recent release or verification.",
    "分页": "Pages",
    "上一页": "Previous",
    "第 {page} 页": "Page {page}",
    "下一页": "Next",
    "没有匹配的模型": "No models match",
    "换一个更短的关键词，或勾选「包含历史记录」。": (
        "Try a shorter keyword, or tick “Include history”."
    ),
    # --- Model profile --------------------------------------------------------------
    "{name} 擅长什么": "What {name} is good at",
    "发布于 {date}": "Released {date}",
    "发布日期未收录": "Release date not recorded",
    "厂商已停止提供这个模型（{date} 下线）。": (
        "The provider no longer serves this model. It was retired on {date}."
    ),
    "厂商已停止提供这个模型。": "The provider no longer serves this model.",
    "厂商已宣布废弃这个模型，将于 {date} 下线。新项目不要再选它。": (
        "The provider has deprecated this model and will retire it on {date}. Do not choose "
        "it for new projects."
    ),
    "厂商已宣布废弃这个模型。新项目不要再选它。": (
        "The provider has deprecated this model. Do not choose it for new projects."
    ),
    "官方建议改用 {model}。": "The provider recommends {model} instead.",
    "这条记录超过一年没有重新核验，价格、可用性和生命周期可能已经变化。请以厂商当前文档为准。": (
        "This record has not been re-verified for over a year. Price, availability and "
        "lifecycle may have changed. Check the provider's current documentation."
    ),
    "{count} 条，每条都能点开来源核对。": (
        "{count} strength, with a source you can open and check.",
        "{count} strengths, each with a source you can open and check.",
    ),
    "查看所依据的规格来源": "See the spec source",
    "还没有长处记录": "No strengths recorded yet",
    "目录里只有这个模型的基础规格，没有可引用的长处证据。": (
        "The catalog has this model's basic specs only, and no citable evidence of strengths."
    ),
    "规格与价格": "Specs and pricing",
    "上下文窗口": "Context window",
    "模型能力": "Capabilities",
    "参数量": "Parameters",
    "（激活 {size}）": " ({size} active)",
    "每百万 tokens，{currency}": "Per million tokens, {currency}",
    "档位": "Tier",
    "缓存输入": "Cached input",
    "厂商价格页": "provider pricing page",
    "来源：{link}，核验于 {date}": "Source: {link}, verified {date}",
    "没有找到可核对的官方价格。": "No official price was found to check against.",
    "基准成绩": "Benchmark results",
    "原样记录公开成绩，并注明是独立机构还是厂商自己测的。": (
        "Published scores, recorded as reported and marked as independent or run by the provider."
    ),
    "基准": "Benchmark",
    "设置": "Setting",
    "成绩": "Score",
    "测试方": "Run by",
    "发布": "Published",
    "默认": "Default",
    "独立机构": "Independent",
    "厂商自测": "Provider",
    "怎么调用": "How to call it",
    "同一个模型在不同渠道的 API ID 不一样，按你用的渠道取。": (
        "The same model has a different API ID on each channel. Use the one for your channel."
    ),
    "渠道": "Channel",
    "API 模型 ID": "API model ID",
    "类型": "Type",
    "操作": "Actions",
    "字段出处": "Field sources",
    "{count} 个字段有逐项来源记录。": (
        "{count} field has its source recorded.",
        "{count} fields have their sources recorded one by one.",
    ),
    "展开全部字段来源": "Show all field sources",
    "字段": "Field",
    "取值": "Value",
    "机器可读：": "Machine-readable: ",
    "{name} 的其他模型": "Other models from {name}",
    # --- Compare --------------------------------------------------------------------
    "最多并排四个模型。每一格显示该模型在这一项上最强的那条证据，空格表示没有证据。": (
        "Up to four models side by side. Each cell shows the model's strongest evidence "
        "for that row. An empty cell means no evidence."
    ),
    "添加模型": "Add a model",
    "选择一个模型": "Choose a model",
    "移除 {name}": "Remove {name}",
    "移除": "Remove",
    "更新对比": "Update comparison",
    "没有证据": "No evidence",
    "规格": "Specs",
    "价格（每百万 tokens，首档）": "Price (per million tokens, first tier)",
    "数据": "Data",
    "没有找到：{names}": "Not found: {names}",
    "选两个以上的模型开始对比": "Pick at least two models to compare",
    "GPT-6.2 Sol、Claude Sonnet 5.6 与 Gemini 3.8 Flash": (
        "GPT-6.2 Sol, Claude Sonnet 5.6 and Gemini 3.8 Flash"
    ),
    "从上面的下拉框添加，或在任意模型旁点「对比」。也可以直接看一组示例：{example}。": (
        "Add models from the list above, or select “Compare” next to any model. Or open an "
        "example: {example}."
    ),
    # --- Providers ------------------------------------------------------------------
    "{count} 家模型开发商。近一年核验过旗舰模型的排在前面。": (
        "{count} model developers. Those with flagship models verified in the past year come first."
    ),
    "{count} 个近期核验": "{count} verified recently",
    "共 {count} 个版本": ("{count} version in total", "{count} versions in total"),
    "{name} 的模型": "{name} models",
    "官网": "Website",
    "最近核验：{date}": "Last verified: {date}",
    "当前模型": "Current models",
    "近一年内核验过，且没有下线。": "Verified in the past year and not retired.",
    "没有近期核验的模型": "No recently verified models",
    "这家厂商的记录都来自一年前，见下方历史记录。": (
        "Every record for this provider is over a year old. See the history below."
    ),
    "历史记录": "History",
    "已下线，或超过一年未重新核验。可用性和价格可能已变化。": (
        "Retired, or not re-verified for over a year. Availability and prices may have changed."
    ),
    "这家厂商的数据取自以下页面。": "This provider's data comes from these pages.",
    # --- Errors ---------------------------------------------------------------------
    "没有这个页面": "Page not found",
    "请求没有完成": "The request did not complete",
    "地址可能写错了，或者这个模型不在目录里。": (
        "The address may be wrong, or this model is not in the catalog."
    ),
    "服务返回了 {status}。稍后再试一次。": "The service returned {status}. Try again shortly.",
    "查找模型": "Find a model",
    "回到选型": "Back to Decide",
    # --- Connect (developers) -------------------------------------------------------
    "网页上的每一个答案，程序和智能体都能原样取到：要一个模型、算一笔成本、给一支队伍配模型、检查一个 ID 是否还有效。全部只读，返回 JSON，每条结论都带规则和来源。": (
        "Every answer on these pages is available to programs and agents in the same form: "
        "ask for one model, price a workload, staff a team, or check that an ID is still "
        "valid. Everything is read-only and returns JSON, and each conclusion carries its "
        "rule and sources."
    ),
    "数据文件：零依赖的底座": "Data files: a base with no dependencies",
    "整份目录是一个 JSON 文件，随站点发布，每天更新，不需要密钥，可跨域读取。多个智能体读同一份文件，就有了同一套事实。": (
        "The whole catalog is one JSON file, published with the site and updated daily. It "
        "needs no key and allows cross-origin requests. Agents that read the same file "
        "work from the same facts."
    ),
    "文件": "File",
    "内容": "Contents",
    "全部模型：长处与来源、独立实测、价格档位、上下文、生命周期、各渠道的 API ID，以及角色、规则文本等词表": (
        "All models: strengths with sources, independent measurements, price tiers, "
        "context, lifecycle and API IDs per channel, plus vocabularies such as roles and "
        "rule texts"
    ),
    "单个模型，{id} 直接用 API 模型 ID，例如 {example}": (
        "One model. {id} is the API model ID, for example {example}"
    ),
    "已废弃和已下线的模型、下线日期、官方建议的替代": (
        "Deprecated and retired models, retirement dates and the replacements providers recommend"
    ),
    "长处维度、依据类型和基准的定义": (
        "Definitions of strength dimensions, evidence types and benchmarks"
    ),
    "决策引擎本身（无依赖，浏览器和 Node 通用）。配合目录文件，可以完全离线地得到和本站相同的答案": (
        "The decision engine itself (no dependencies, runs in browsers and Node). With the "
        "catalog file it gives the same answers as this site, fully offline"
    ),
    "从上面的地址下载": "download it from the address above",
    "只在自己有的模型里排主备": "order a primary and fallbacks among your own models only",
    "MCP：给智能体用": "MCP: for agents",
    "接上之后，智能体可以自己问「这个任务该用哪个模型」「这支队伍怎么配」「这个 ID 还能用吗」。本地接法自带数据，不依赖任何在线服务。": (
        "Once connected, an agent can ask for itself which model fits a task, how to staff "
        "a team, and whether an ID still works. The local setup ships its own data and "
        "depends on no online service."
    ),
    "远程接入（Streamable HTTP）": "Remote (Streamable HTTP)",
    "本地运行（stdio，首次启动自动载入数据）": "Local (stdio, loads its data on first start)",
    "工具": "Tool",
    "做什么": "What it does",
    "主要参数": "Main parameters",
    "给出一个模型、选它的规则和理由、更便宜或证据更强的替代，以及跨厂商的备用顺序": (
        "One model, the rule and reasons behind it, an alternative that is cheaper or has "
        "stronger evidence, and fallbacks from other providers in order"
    ),
    "模型范围已经定了（手里有密钥的、网关里配好的）：先用哪个，依次回退到哪个。只在给定的模型里排，并指出其中已下线、不认识或不满足硬性要求的": (
        "For a fixed set of models (ones you hold keys for or have configured in a "
        "gateway): which to call first and the order to fall back in. Only the given "
        "models are ordered, and any that are retired, unknown or fail a hard requirement "
        "are pointed out"
    ),
    "给多智能体队伍的每个角色配模型，返回可直接加载的路由表；传 {models} 时只从你有的模型里配": (
        "A model for each role in a multi-agent team, returned as a routing table you can "
        "load. Pass {models} to use only the models you have"
    ),
    "同一份用量在各模型上的月成本，自动套用价格档位": (
        "Monthly cost of one workload on each model, with price tiers applied automatically"
    ),
    "一个模型 ID 是否还有效、何时下线、官方建议换成什么": (
        "Whether a model ID is still valid, when it retires and what the provider "
        "recommends instead"
    ),
    "下线日历：即将下线和已经下线的模型": (
        "Lifecycle calendar: models retiring soon and models already retired"
    ),
    "按任务或长处列出有证据的候选，并说明排序规则": (
        "Candidates with evidence for a task or for strengths, with the ranking rule explained"
    ),
    "一个模型的完整画像：长处与来源、独立实测、API ID、上下文、价格": (
        "One model's full profile: strengths with sources, independent measurements, API "
        "IDs, context and price"
    ),
    "（API ID、slug 或目录 ID）": " (API ID, slug or catalog ID)",
    "并排比较 2 到 4 个模型，附长处矩阵": (
        "Two to four models side by side, with a strengths matrix"
    ),
    "按名称、API ID、厂商或长处查找": "Find models by name, API ID, provider or strength",
    "列出全部长处维度、依据类型和基准": ("All strength dimensions, evidence types and benchmarks"),
    "最近的目录变更，用来增量同步": "Recent catalog changes, for incremental sync",
    "另有资源 {strengths}、{model} 和提示模板 {prompt}。所有工具都接受 {lang}（{en} 或 {zh}）。": (
        "There are also the resources {strengths} and {model}, and the prompt template "
        "{prompt}. Every tool accepts {lang} ({en} or {zh})."
    ),
    "REST：给程序用": "REST: for programs",
    "这个站点是静态的，下面的接口需要自己运行服务（一条 Docker 命令，见 GitHub 说明）；数据文件和 MCP 本地接法不需要。给智能体读的索引在 {llms}。": (
        "This site is static. The endpoints below need you to run the service yourself "
        "(one Docker command, see the README on GitHub). The data files and the local MCP "
        "setup do not. The index for agents is at {llms}."
    ),
    "OpenAPI 定义": "OpenAPI definition",
    "完整的参数和字段类型见 {openapi}。给智能体读的索引在 {llms}。": (
        "For every parameter and field type, see the {openapi}. The index for agents is at {llms}."
    ),
    "接口": "Endpoint",
    "用途": "Purpose",
    "一个答案。{task} 或 {strength}，加 {priority}（{values}）和可选的用量": (
        "One answer. Pass {task} or {strength}, plus {priority} ({values}) and an optional workload"
    ),
    "给你自己的模型排主备。{models} 传逗号分隔的模型 ID（最多 50 个），加 {task} 或 {strength}、{priority}。返回 {primary}、{fallbacks}、{excluded}，以及沿用你写法的 {routing}": (
        "Orders your own models into a primary and fallbacks. Pass {models} as "
        "comma-separated model IDs (up to 50), plus {task} or {strength}, and {priority}. "
        "Returns {primary}, {fallbacks} and {excluded}, plus {routing} in your own spelling"
    ),
    "按角色配模型，{roles} 传逗号分隔的角色 ID，返回 {routing} 路由表；加 {models} 时只从这些模型里配": (
        "A model per role. Pass {roles} as comma-separated role IDs. Returns the {routing} "
        "table. Add {models} to use only those models"
    ),
    "用量在各模型上的月成本，从便宜到贵": (
        "Monthly cost of a workload on each model, cheapest first"
    ),
    "检查一个模型 ID：{current}、{deprecated}、{retired}、{unverified} 或 {unknown}": (
        "Checks a model ID: {current}, {deprecated}, {retired}, {unverified} or {unknown}"
    ),
    "下线日历": "Lifecycle calendar",
    "整份目录，和上面的数据文件相同": "The whole catalog, the same as the data file above",
    "为任务推荐模型。{task} 是自由文本，{strength} 是逗号分隔的长处 ID": (
        "Recommends models for a task. {task} is free text; {strength} is comma-separated "
        "strength IDs"
    ),
    "模型画像。{id} 可以直接用 API 模型 ID，例如 {example}": (
        "Model profile. {id} can be the API model ID, for example {example}"
    ),
    "并排比较，{models} 传 2 到 4 个": (
        "Side-by-side comparison. {models} takes two to four model IDs"
    ),
    "精简的模型卡片列表，可按 {q}、{provider}、{strength} 过滤": (
        "A compact list of model cards. Filter by {q}, {provider} or {strength}"
    ),
    "长处维度、依据类型与基准的定义": (
        "Definitions of strength dimensions, evidence types and benchmarks"
    ),
    "带字段级证据的完整版本记录，游标分页": (
        "Full version records with field-level evidence, paginated by cursor"
    ),
    "增量变更": "Incremental changes",
    "试一下": "Try it",
    "重构大型代码库": "refactor a large codebase",
    "发送请求": "Send request",
    "四个角色的队伍": "A team of four roles",
    "给我的四个模型排主备": "Route my four models",
    "gpt-4.1 还能用吗": "Is gpt-4.1 still valid",
    "每月十万次请求的成本": "Cost of 100,000 requests a month",
    "Claude Opus 5.6 画像": "Claude Opus 5.6 profile",
    "两个模型对比": "Compare two models",
    "长处定义": "Strength definitions",
    "尚未发送": "Nothing sent yet",
    "响应会显示在这里。": "The response appears here.",
    "读懂返回值": "Reading the response",
    "两个字段决定一条信息能不能直接用。": (
        "Two fields tell you whether a piece of information can be used as it is."
    ),
    "{benchmark} 独立实测排在前三分之一；{declared} 厂商官方说明；{derived} 由规格按固定规则推导。每条都带 {url}。": (
        "{benchmark} ranks in the top third of independent measurements; {declared} is "
        "stated by the provider; {derived} follows from specs by a fixed rule. Each one "
        "carries an {url}."
    ),
    "{fresh} 180 天内核验；{aging} 一年内；{stale} 超过一年，只当历史看。推荐接口默认不返回 {stale}。": (
        "{fresh} means verified within 180 days; {aging} within a year; {stale} over a "
        "year ago, to be read as history only. Recommendation endpoints leave out {stale} "
        "by default."
    ),
    "每个决策都返回得出它的规则（{rule}）和逐条理由（{explanation}），以及完整的候选顺序 {ranking}。没有任何自评分数：先比证据，再比 Epoch AI 的独立能力指数，要省钱时比你这份用量的成本。": (
        "Every decision returns the rule that produced it ({rule}), its reasons one by one "
        "({explanation}) and the full candidate order ({ranking}). There is no score of "
        "our own: evidence is compared first, then Epoch AI's independent capability "
        "index, and when budget matters, the cost of your workload."
    ),
    "备用模型一律来自其他厂商，避免一家出故障时主备一起失效。": (
        "Fallbacks always come from other providers, so one outage cannot take out the "
        "primary and its fallbacks together."
    ),
    "Epoch Capabilities Index，独立机构 Epoch AI 的综合能力标尺，数据按 CC BY 4.0 开放，本站每天同步。{null} 表示还没有实测。": (
        "The Epoch Capabilities Index, a composite capability scale from the independent "
        "organization Epoch AI. The data is open under CC BY 4.0 and synced here daily. "
        "{null} means not measured yet."
    ),
    "缺失": "Missing values",
    "查不到的值返回 {null}，不会补全。空的长处列表表示没有证据，不表示模型不擅长。": (
        "A value that cannot be found is returned as {null} and never filled in. An empty "
        "strengths list means no evidence, not that the model is weak at it."
    ),
    "长处 ID": "Strength IDs",
    "传给 {strength} 或 {strengths} 的取值。": "Values to pass as {strength} or {strengths}.",
    "名称": "Name",
    "含义": "Meaning",
    "有证据的模型": "Models with evidence",
    # --- Provider descriptions (the catalog stores them in Chinese) -------------------
    "专注企业级基础模型与长上下文架构，为复杂知识工作提供模型和开发平台。": (
        "Builds enterprise foundation models and long-context architectures, with models "
        "and a developer platform for complex knowledge work."
    ),
    "阿里云大模型平台，围绕通义千问提供推理、开发工具与企业部署能力。": (
        "Alibaba Cloud's model platform. Offers inference, developer tools and enterprise "
        "deployment around Qwen."
    ),
    "AWS 的生成式 AI 模型体系，Nova 系列覆盖文本、多模态与云服务集成。": (
        "AWS's generative AI models. The Nova family covers text, multimodal input and "
        "integration with cloud services."
    ),
    "成立于 2021 年的 AI 安全公司，由前 OpenAI 研究人员创办，研发 Claude 系列模型。": (
        "AI safety company founded in 2021 by former OpenAI researchers. Develops the "
        "Claude models."
    ),
    "百度智能云的大模型平台，以文心系列提供理解、生成与企业应用能力。": (
        "Baidu AI Cloud's model platform. The ERNIE family covers understanding, generation "
        "and enterprise applications."
    ),
    "通过火山引擎提供豆包大模型与企业级生成式 AI 开发和部署服务。": (
        "Offers the Doubao models and enterprise generative AI development and deployment "
        "through Volcano Engine."
    ),
    "面向企业场景构建语言模型，重点覆盖检索、智能体与多语言工作负载。": (
        "Builds language models for enterprise use, with a focus on retrieval, agents and "
        "multilingual workloads."
    ),
    "数据与 AI 平台厂商，研发 DBRX 等开放模型并提供企业模型开发与治理能力。": (
        "Data and AI platform company. Develops open models such as DBRX and offers "
        "enterprise model development and governance."
    ),
    "中国 AI 研究机构，以高效、开放权重模型和较低推理成本受到关注。": (
        "Chinese AI research lab known for efficient open-weight models and low inference cost."
    ),
    "Google DeepMind 研发 Gemini 系列，将多模态基础模型连接到开发平台和 Google 产品生态。": (
        "Google DeepMind develops the Gemini family and connects its multimodal foundation "
        "models to developer platforms and Google products."
    ),
    "以 Granite 系列服务企业级生成式 AI，覆盖开放模型、治理与混合云部署。": (
        "Serves enterprise generative AI with the Granite family, covering open models, "
        "governance and hybrid cloud deployment."
    ),
    "LG 集团的人工智能研究机构，研发 EXAONE 系列多语言与推理模型。": (
        "LG Group's AI research institute. Develops the EXAONE multilingual and reasoning models."
    ),
    "通过 Llama 系列推动开放权重模型生态，覆盖研究、开发与规模化部署。": (
        "Advances the open-weight model ecosystem with the Llama family, from research and "
        "development to deployment at scale."
    ),
    "研发 Phi 系列小型语言模型，并通过 Azure 提供广泛的模型服务能力。": (
        "Develops the Phi small language models and serves a wide range of models through Azure."
    ),
    "研发文本、语音、图像与视频模型，并面向开发者和企业提供多模态 API。": (
        "Develops text, speech, image and video models, and offers multimodal APIs to "
        "developers and enterprises."
    ),
    "成立于 2023 年的法国 AI 公司，提供开放权重模型、商用模型与企业部署方案。": (
        "French AI company founded in 2023. Offers open-weight models, commercial models "
        "and enterprise deployment."
    ),
    "中国 AI 公司，以 Kimi 为核心研发长上下文和混合专家模型，并提供开放平台服务。": (
        "Chinese AI company. Develops long-context and mixture-of-experts models around "
        "Kimi and runs an open platform."
    ),
    "围绕 Nemotron 等模型开放权重、训练数据集与训练方案，并提供生成式 AI 加速平台。": (
        "Publishes weights, training datasets and training recipes for models such as "
        "Nemotron, and offers an accelerated platform for generative AI."
    ),
    "ChatGPT 与 GPT 系列的开发者，专注大规模语言模型，并提供通用、多模态与推理模型平台。": (
        "Developer of ChatGPT and the GPT models. Focuses on large language models and "
        "offers a platform of general-purpose, multimodal and reasoning models."
    ),
    "以混元系列提供文本、多模态与推理模型，并接入腾讯云企业服务生态。": (
        "Offers text, multimodal and reasoning models in the Hunyuan family, connected to "
        "Tencent Cloud's enterprise services."
    ),
    "阿联酋技术创新研究院，研发 Falcon 系列开放权重、多语言基础模型。": (
        "The Technology Innovation Institute in the UAE. Develops the Falcon open-weight, "
        "multilingual foundation models."
    ),
    "以 Solar 系列和文档智能技术为核心，提供企业级语言模型与 API 服务。": (
        "Offers enterprise language models and APIs built around the Solar family and "
        "document intelligence."
    ),
    "面向企业知识工作研发 Palmyra 系列模型，并提供智能体与应用开发平台。": (
        "Develops the Palmyra models for enterprise knowledge work, with a platform for "
        "building agents and applications."
    ),
    "以 Grok 系列研发通用推理模型，并面向实时信息与开发者场景提供服务。": (
        "Develops general-purpose reasoning models in the Grok family, serving real-time "
        "information and developer use."
    ),
    "以 GLM 系列为核心，提供通用模型、多模态能力与企业级开发平台。": (
        "Offers general-purpose models, multimodal capabilities and an enterprise developer "
        "platform built around the GLM family."
    ),
    "{name} 官方模型目录与版本元数据。": "Official model catalog and version metadata for {name}.",
    # --- Subscription ----------------------------------------------------------
    "这个服务每次启动和每天检查时，会把目录和上一次比较：发现模型新增、移除、状态变化、公布下线日期或替代、调价、调整上下文窗口，就在这里留下一条。要从已有的记录开始，把一份 {file} 的本地路径写进环境变量 {variable}。": "Every time this service starts, and once a day, it compares the catalog with the last time: a model added or removed, a status change, a shutdown date or replacement announced, a price change or a different context window leaves an entry here. To start from an existing record, put the local path of a {file} in the environment variable {variable}.",
    "我的模型": "My models",
    "订阅|verb": "Subscribe",
    "这些模型都走同一个接口地址（网关）": "All of these go through one endpoint (a gateway)",
    "把你正在用的模型 ID 全部贴进来，这里只说和它们有关的事：哪些要下线、什么时候、换成什么；价格和状态最近变了什么；有没有更新或更便宜又不更弱的型号。把这个页面的地址存下来，下次打开就是最新的结果。": "Paste the ID of every model you use. This page reports only what concerns them: which are shutting down, when, and what to move to; what changed lately in price and status; and whether a later model, or a cheaper one that is no weaker, exists. Bookmark the address of this page and it opens on the latest result.",
    "我在用的模型（每行一个，或用逗号分隔。API ID、网关写法、模型名都可以）": "Models I use (one per line or comma-separated; an API ID, a gateway's spelling or a name all work)",
    "只看这一天之后的变化（可选）": "Only changes after this day (optional)",
    "有变化时主动告诉我": "Tell me when something changes",
    "{pricing}后可以把这份清单保存在服务端。每天检查一次，只在有新情况时发一份简报到你的 Webhook 或邮箱：新的下线公告、下线前 30 天和 7 天的提醒、调价、出现更合适的型号。": "{pricing} to keep this list on the server. It is checked once a day, and a briefing goes to your webhook or mailbox only when there is news: a new shutdown notice, a reminder 30 and 7 days before a shutdown, a price change, a better option appearing.",
    "让智能体或定时任务自己来查：每次带上上一次查看的日期，就只会得到新的变化。": "Let an agent or a scheduled job ask for itself: pass the date of the last look each time and only newer changes come back.",
    "我在用的这些模型，有什么需要处理、最近变了什么": "For the models I use: what needs action and what changed lately",
    "在本机用自己的密钥实测：能不能通、首字多快、能否调用工具（先只列出请求和估算费用）": "Test them from this machine with your own key: reachable, time to first token, tool calls (first it only lists the requests and the estimated cost)",
    "按导出的真实用量，算换到有同等依据的模型能省多少": "From an export of real usage: what moving to a model that is no weaker on record would save",
    "把在用的模型 ID 全部传进来：哪些要处理、从某天起变了什么、有没有更新或更便宜又不更弱的型号": "Pass every model ID in use: which need action, what changed since a date, and whether a later model or a cheaper one that is no weaker exists",
    "按各模型的真实用量，算换到有同等依据的模型后的月成本（只在 npx 版里）": "From real usage per model, the monthly cost after moving to a model that is no weaker on record (npx server only)",
    "npx 版没有 {names}。{route} 还接受 {endpoints}（哪些模型走同一个接口地址）和 {unreachable}（实测不通的模型）。": "The npx server lacks {names}. {route} also takes {endpoints} (which models share an endpoint) and {unreachable} (models that did not answer when tested).",
    "只看你在用的模型：{models} 传逗号分隔的 ID，{since} 传上次查看的日期。返回每个模型需要处理的事和记录到的变化，{attention} 为真表示有事要处理": "Only the models you use: {models} takes comma-separated IDs, {since} the date of your last look. Returns what needs action and the recorded changes for each model; {attention} is true when something needs action",
    "保存在用的模型清单和通知方式（{webhook} 或 {email}）。每天检查一次，有新情况时推送一份简报；需要订阅密钥": "Saves the list of models in use and how to be told ({webhook} or {email}). Checked once a day; a briefing is pushed when there is news. Needs a subscription key",
    "有变化时主动通知": "Told when something changes",
    "自己打开「我的模型」页面查看": "Open the My models page yourself",
    "保存清单，有新情况时推送到 Webhook 或邮箱": "Save the list; news is pushed to a webhook or mailbox",
    "订阅": "Subscription",
    "订阅|nav": "Pricing",
    "年度订阅": "Annual subscription",
    "网页上的每一个答案，程序和智能体都能原样取到：要一个模型、算一笔成本、给一支队伍配模型、检查一个 ID 是否还有效。全部只读，返回 JSON，每条结论都带规则和来源。通过 API 和 MCP 调用需要 {pricing} 的密钥；网页上的查询免费。": "Every answer on the pages is available to programs and agents as it stands: get one model, price a workload, staff a team, check whether an ID is still valid. Everything is read-only JSON, and each conclusion carries its rule and source. Calls through the API and MCP need a key from an {pricing}; queries on the pages are free.",
    "密钥：每次请求都带上": "The key: send it with every request",
    "订阅后会收到一个密钥。REST、MCP 和命令行用同一个，放在 {header} 请求头里。密钥只保存在你的服务端。": "A subscription comes with one key. REST, MCP and the command line share it; it goes in the {header} header. Keep it on your server only.",
    "这个密钥还能用多久，用了多少": "How long this key still works and how much it has been used",
    "响应": "Response",
    "没有带密钥，或密钥无效": "No key was sent, or the key is not valid",
    "订阅已到期或已取消，续费后原密钥继续可用": "The subscription has ended or was cancelled; after renewal the same key works again",
    "超过每分钟的调用上限，稍后重试": "Over the per-minute limit; try again shortly",
    "每个响应都带的到期日": "The end date, sent with every response",
    "只需要 Node 20 以上。命令行用你的密钥从本站取数据，用和页面相同的规则在你的机器上计算。先设置这两个环境变量：": "All it needs is Node 20 or later. The command line fetches the data from this site with your key and applies the same rules as the pages on your machine. Set these two environment variables first:",
    "接上之后，智能体可以自己问「这个任务该用哪个模型」「这支队伍怎么配」「这个 ID 还能用吗」。两种接法都用订阅密钥。": "Once connected, an agent can ask for itself which model a task needs, how to staff a team, and whether an ID still works. Both ways of connecting use the subscription key.",
    "远程接入（Streamable HTTP，带密钥）": "Remote (Streamable HTTP, with the key)",
    "本机进程（npx，stdio，用密钥取数据）": "Local process (npx, stdio, fetches data with the key)",
    "每个请求都要带密钥。": " Every request needs the key.",
    "整份目录：全部模型的长处与来源、独立实测、价格档位、生命周期和各渠道的 API ID": "The whole catalog: every model's strengths with sources, independent measurements, price tiers, lifecycle and API IDs per channel",
    "发出请求的这个密钥：方案、到期日、剩余天数和用量": "The key that made the request: plan, end date, days left and usage",
    "密钥": "Key",
    "密钥只用于这一次请求，不会保存。": "The key is used for this request only and is not stored.",
    "同一套规则通过 API 和 MCP 提供给程序和智能体，按年订阅。智能体可以要一个答案、给一支多智能体队伍配模型，或者在调用前检查某个模型 ID 是否还有效。网页上的查询免费。": "The same rules are offered to programs and agents through the API and MCP, on an annual subscription. An agent can ask for one answer, staff a multi-agent team, or check a model ID before calling it. Queries on the pages are free.",
    "REST（带订阅密钥）": "REST (with the subscription key)",
    "MCP（Streamable HTTP，同一个密钥）": "MCP (Streamable HTTP, the same key)",
    "网页上的查询全部免费，不用注册。让程序或智能体通过 API、MCP 来查，需要订阅。只有一种方案：按年。": "Every query on the pages is free, with no sign-up. Letting a program or an agent ask through the API or MCP takes a subscription. There is one plan: by the year.",
    "两种用法": "Two ways to use it",
    "网页": "Pages",
    "价格": "Price",
    "免费": "Free",
    "联系我们获取报价": "Contact us for a quote",
    "谁来用": "Who uses it",
    "人，在浏览器里": "People, in a browser",
    "程序和智能体": "Programs and agents",
    "能做什么": "What it does",
    "选型、算成本、配编队、排主备、查下线、对比，以及每个模型的画像": "Decide, cost, team, route, lifecycle check, compare, and a profile of every model",
    "同样的答案，以 JSON 返回；另有整份目录、变更记录和模型画像接口": "The same answers as JSON, plus the whole catalog, the change history and model profiles",
    "怎么接": "How to connect",
    "打开网页": "Open the site",
    "REST 接口 {v1}、MCP 端点 {mcp}、命令行": "The REST API at {v1}, the MCP endpoint at {mcp}, the command line",
    "调用频率": "Rate",
    "按正常浏览的节奏": "At the pace of normal browsing",
    "每个密钥每分钟 {limit} 次": "{limit} requests a minute per key",
    "期限": "Term",
    "一年，到期前续费顺延一年": "One year; renewing before the end adds another year",
    "怎么订阅": "How to subscribe",
    "这个部署没有开启订阅，API 和 MCP 可以直接调用。": "This deployment has subscriptions switched off: the API and MCP can be called directly.",
    "联系 {contact}，说明用途并完成付款。": "Write to {contact}, say what you will use it for, and pay.",
    "联系站点管理员，说明用途并完成付款。": "Write to the site's administrator, say what you will use it for, and pay.",
    "收到一个 API 密钥。它只发一次，请保存在服务端，不要写进代码仓库。": "You receive one API key. It is sent once: keep it on your server and out of your repository.",
    "每次请求带上 {header} 请求头。REST 和 MCP 用同一个密钥。": "Send the {header} header with every request. REST and MCP use the same key.",
    "需要知道的": "Good to know",
    "到期": "When it ends",
    "到期后接口返回 {code}，并说明到期日。续费后原来的密钥继续可用，不用换。每个响应的 {header} 头里都有到期日。": "After the end date the API answers {code} and names the date. Once renewed, the same key works again; nothing to replace. Every response carries the end date in the {header} header.",
    "密钥泄露或丢失": "A leaked or lost key",
    "联系我们换一个新密钥，旧密钥立即失效，订阅期限不变。": "Ask us for a new key. The old one stops working at once and the term stays the same.",
    "数据来源": "Where the data comes from",
    "每条结论都带依据和来源链接：独立实测（Epoch AI、Arena，CC BY 4.0）、厂商官方说明、已核验规格的规则推导。": "Every conclusion carries its basis and a link to the source: independent measurements (Epoch AI and Arena, CC BY 4.0), provider statements, or rules derived from verified specs.",
    "网页会不会收费": "Will the pages cost anything",
    "不会。网页查询只限制过于频繁的自动抓取。": "No. Page queries are limited only against automated scraping.",
}


def text(source: str, lang: str, context: str | None = None, count: Any = None) -> str:
    """The interface string for ``source`` in ``lang``, before placeholders are filled."""
    if lang != "en":
        return source
    entry = ENGLISH.get(f"{source}|{context}" if context else source, source)
    if isinstance(entry, tuple):
        return entry[0] if count == 1 else entry[1]
    return entry


def translator(lang: str) -> Callable[..., str]:
    """``t`` for templates: the source string in Chinese, its English text in English.

    Keyword arguments fill ``{placeholders}``. The text is escaped and the values are
    escaped unless they are markup already, so a template can pass a link it built.
    """

    def translate(source: str, /, context: str | None = None, **values: Any) -> str:
        chosen = text(source, lang, context, values.get("count"))
        return Markup(escape(chosen)).format(**values) if values else chosen

    return translate


def provider_description(description: str | None, name: str, lang: str) -> str | None:
    """A provider's description in the page language.

    The catalog holds one description per provider, written in Chinese. English pages
    show its translation; a description that is not Chinese is shown as it is, and an
    untranslated Chinese one gives way to a generic English line.
    """
    if lang != "en" or not description:
        return description
    english = ENGLISH.get(description)
    if isinstance(english, str):
        return english
    if not CJK.search(description):
        return description
    return text("{name} 官方模型目录与版本元数据。", lang).format(name=name)

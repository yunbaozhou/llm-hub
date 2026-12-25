# 找到第一批用户：发布材料

这份文件给仓库所有者用。里面的帖子都需要用你自己的账号发，所以只准备了草稿，没有替你发。草稿里只写了能在网站上当场验证的事实，没有用户数、好评这类目前不存在的东西。

## 先做三件事（各一分钟）

1. **打开一次网站，点任意一个答案下面的「告诉我们」**，确认它打开的是填好页面地址的 Issue 表单。这是第一批用户反馈的入口。
2. **在 GitHub 仓库页面右侧 About 里填上描述、网址和话题**，内容见下面「仓库信息」一节。现在的描述还是旧定位，网址和话题是空的；这些设置只有仓库所有者能改。
3. **决定要不要开 Discussions**。Issue 适合「这个答案不对」，Discussions 适合「我想这样用」。不开也可以。

## 要找的人

按「痛得最具体」排序，前两类最值得先找：

| 人群 | 他们的问题 | 给他们看的入口 |
| --- | --- | --- |
| 在用 GPT-4.1、GPT-4o 等即将下线型号的团队 | 2027-01-14 下线，替代型号贵了还是便宜了、哪些能力变了 | `/lifecycle/?model=gpt-4.1`，或 `npx -y github:yunbaozhou/llm-hub check gpt-4.1` |
| 用 LiteLLM、OpenRouter、Portkey 等网关的人 | 主备顺序凭感觉写 | `/route/`，粘贴自己的模型清单，选配置格式 |
| 用 Claude Code、Cursor 等编码智能体的人 | 智能体凭记忆写出过期的模型 ID | `skills/llm-hub/SKILL.md`、README 里那段可以贴进 `AGENTS.md` 的文字、`llm-hub scan` |
| 搭多智能体系统的人 | 每个角色用哪个模型 | `/team/`、`api/team.json` |

## 草稿

### Show HN（英文）

标题：

```
Show HN: LLM Hub – which model to use, with the evidence behind each answer
```

正文：

```
I kept writing fallback chains by gut feel and finding out about model retirements when calls
started failing, so I built a small decision layer on top of public data.

You describe the task (or pick strengths), and it returns one model, the reasons, a cheaper and
a stronger alternative, and cross-provider fallbacks. Every reason is labelled as an independent
measurement, a provider statement, or a fact derived from specs, and links to its source. There
is no proprietary score.

Things it does that I could not find elsewhere in one place:

- Order the models you already have (your keys, your gateway) and export the result as LiteLLM,
  OpenRouter, Vercel AI SDK, Portkey, LangChain or Pydantic AI configuration.
- For a deprecated model, say what moving to the replacement changes: price per token, monthly
  cost, context and output limits, inputs and features lost or gained.
- Warn when a request sits on a price step (for example a long-context tier).
- `npx -y github:yunbaozhou/llm-hub scan .` finds deprecated or retired model ids in a codebase;
  there is a GitHub Action for CI.

It runs as a static site: the catalog is one JSON file and the rules are one dependency-free JS
file, so the same answers are available in the browser, from npx, over MCP, and as plain JSON
files for agents that can only fetch a URL.

Independent data comes from Epoch AI's Benchmarking Hub and Arena's open leaderboard dataset
(both CC BY 4.0). Preference votes are labelled as such and never presented as task accuracy.

What it does not do: per-request routing, failover, live latency. Gateways do that well.

Known gaps: coverage is still growing, and several strengths (writing, multilingual, speed)
have only provider statements behind them, which the pages say plainly.

Site: https://yunbaozhou.github.io/llm-hub/en/
Code: https://github.com/yunbaozhou/llm-hub

I would like to hear where an answer is wrong. Each answer has a link that opens an issue with
the page address filled in.
```

### Reddit（r/LocalLLaMA、r/LLMDevs，英文）

标题：

```
I built a tool that orders your own model list into primary + fallbacks and exports LiteLLM / OpenRouter config, with sources for every reason
```

正文用 Show HN 的前三段，加一句：`Open-weight models are included, and there is an "open weights only" switch.` 这两个版块反感推广腔，先回答别人的问题再贴链接效果更好。

### V2EX / 即刻 / 少数派（中文）

标题：

```
做了一个「该用哪个大模型」的决策工具：给一个答案，每条理由都能点开来源
```

正文：

```
起因是两件事：主备模型的顺序一直凭感觉写；模型下线了才发现要迁移，替代型号还更贵。

它做的事情很具体：

1. 说出任务（或者点选长处），给你一个模型、选它的理由、更便宜和更强的替代、跨厂商的备用。
   每条理由标明是独立实测、厂商声明还是规格推导，都能点开来源。没有自评打分。
2. 把你手里已有的几个模型排出主备顺序，直接生成 LiteLLM、OpenRouter、Vercel AI SDK、Portkey、
   LangChain、Pydantic AI 的配置。
3. 输入在用的模型 ID，告诉你还能用多久、官方替代是谁、换过去单价和月成本变多少、哪些能力没了。
4. 一条命令扫描代码里已废弃或已下线的模型 ID，可以放进 CI：
   npx -y github:yunbaozhou/llm-hub scan .

整个站是静态的：目录是一个 JSON，规则是一个零依赖的 JS，浏览器、npx、MCP 用的是同一份。
只会取网页的智能体可以直接读算好的答案文件。

不做的事：按请求实时路由、故障切换、实时延迟。这些网关已经做得很好。

目前的不足也写在页面上：收录的模型还在补；写作、多语言、低延迟这些维度只有厂商自己的说法。

网站：https://yunbaozhou.github.io/llm-hub/
代码：https://github.com/yunbaozhou/llm-hub

最想听到的是「这个答案不对」。每个答案下面有一个链接，点开就是填好页面地址的 Issue。
```

### X / 微博（短）

```
GPT-4.1 retires on 2027-01-14. What does moving to the replacement change in price and limits?

npx -y github:yunbaozhou/llm-hub check gpt-4.1

Same answer on the web, with sources: https://yunbaozhou.github.io/llm-hub/en/lifecycle/?model=gpt-4.1
```

发之前先自己运行一遍，确认输出和帖子说的一致。下线日期过了以后这条就不能用了。

## 可以登记的目录

| 目录 | 需要什么 | 状态 |
| --- | --- | --- |
| 官方 MCP Registry | `server.json` 加一个发布产物（npm 包或镜像）；纯 Git 仓库不被接受 | 需要先发布到 npm，要你的 npm 账号 |
| PulseMCP、Glama、mcp.so、Smithery | 仓库地址，一段介绍 | 用下面「一句话介绍」 |
| awesome-mcp-servers | 一个 PR，在合适的分类下加一行 | 用下面「一句话介绍」 |
| LiteLLM、Portkey 的社区频道 | 不是登记，是在有人问主备怎么排时回答 | 手动 |

一句话介绍（英文）：

```
LLM Hub: decides which LLM to use and which to fall back to, with a source for every reason. Tools: decide_model, route_models, plan_agent_team, estimate_cost, check_model. No install: npx -y github:yunbaozhou/llm-hub mcp
```

## 怎么知道有没有人用

- **GitHub → Insights → Traffic**：访问量、来源网站、克隆次数（`npx github:` 每次安装都会克隆，所以克隆次数大致反映命令行使用量）。只有仓库所有者能看。
- **带 `answer-feedback` 标签的 Issue**：有人点了「告诉我们」。
- 网站没有装任何统计。要不要装（例如不记个人信息的 GoatCounter、Plausible）由你决定，装的话需要你的账号。

## 仓库信息

- 描述：`Which LLM to use, with the evidence behind each answer: decide, cost, team, route, lifecycle. Web, JSON, REST, MCP and npx.`
- 网址：`https://yunbaozhou.github.io/llm-hub/en/`
- 话题：`llm`, `model-selection`, `mcp`, `mcp-server`, `ai-agents`, `llm-routing`, `litellm`, `openrouter`, `model-deprecation`, `benchmarks`

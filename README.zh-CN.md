# LLM Hub

[![CI](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml)
[![MIT 许可](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

**该用哪个模型，直接给你答案，每条理由都有出处。** LLM Hub 是模型决策层：说出任务和看重的东西，得到一个模型、选它的规则、更便宜或更强的替代，以及出问题时的备用。人在网页上用，智能体通过数据文件、MCP 和 REST 用，背后是同一套规则。

[English](README.md) · [在线使用](https://yunbaozhou.github.io/llm-hub/) · [快速启动](#快速启动) · [接入智能体](#接入智能体) · [REST 接口](#rest-接口) · [演进记录](docs/evolution-log.md)

不用安装就能试（需要 Node 20 以上）：

```sh
npx -y github:yunbaozhou/llm-hub check gpt-4.1 --lang zh        # 这个 ID 还能用吗，换过去会变什么
npx -y github:yunbaozhou/llm-hub decide --task "重构一个大型代码库" --lang zh
```

发现哪个答案不对？[告诉我们](https://github.com/yunbaozhou/llm-hub/issues/new?template=answer_feedback.yml)。网站上每个答案下面都有同一个入口，会自动带上页面地址。

![选型台：选择「代码工程」和「长程智能体」后给出一个答案、理由、替代和备用](docs/screenshots/home.png)

网页有中文和[英文](https://yunbaozhou.github.io/llm-hub/en/)两个版本。数据文件、接口、MCP 工具和命令行都可以用任一种语言回答。

## 它解决的五件事

| | 问题 | 做法 |
| --- | --- | --- |
| **选** | 模型太多，榜单只说谁最强，不说我的任务用谁 | [选型台](https://yunbaozhou.github.io/llm-hub/)给出一个答案和理由，可选质量优先、均衡或省钱优先 |
| **算** | 单价比不出真实花费，分档、缓存、币种都会改变结果 | [算成本](https://yunbaozhou.github.io/llm-hub/cost/)按你的用量和适用档位算出每个模型的月成本，踩到或接近价格台阶时给出提醒 |
| **配** | 多智能体系统让每个角色都用最贵的模型 | [配编队](https://yunbaozhou.github.io/llm-hub/team/)给每个角色单独配模型，生成带跨厂商备用的路由表 |
| **排** | 模型范围已经定了（有密钥的、网关里配好的），主备顺序全凭感觉写 | [排主备](https://yunbaozhou.github.io/llm-hub/route/)只在你给的模型里排出首选和回退顺序，指出其中已下线或不认识的，并直接生成 LiteLLM、OpenRouter、Vercel AI SDK、Portkey、LangChain、Pydantic AI 的配置 |
| **换** | 模型一年多就被废弃，下线前才发现要迁移 | [查下线](https://yunbaozhou.github.io/llm-hub/lifecycle/)输入在用的 ID，得到状态、下线日期、官方替代，以及换过去会变什么：单价、月成本、上限、失去的输入类型和接口能力 |

答案怎么来的：先保留在售、近期核验过、满足硬约束的模型；优先有更多、更强证据的；证据相同时看 Epoch AI 的独立能力指数；要省钱时按你这份用量比价。备用模型一律来自其他厂商。规则是公开的纯函数，[Python](src/llm_hub/catalog/engine.py) 和 [JavaScript](src/llm_hub/static/engine.js) 各一份，由同一组用例保证结果一致。

## 它和排行榜有什么不同

LLM Hub 不给模型打分。每条长处只来自三类依据，并且都链接到原始来源：

| 标记 | 依据 | 含义 |
| --- | --- | --- |
| ● | `benchmark` 基准实测 | 在独立机构的公开评测里，排在有实测的在售模型前三分之一 |
| ○ | `provider_declared` 厂商声明 | 厂商官方文档里的定位或说明 |
| ◌ | `rule_derived` 规格推导 | 由已核验的规格按固定规则得出，阈值写在说明里 |

没有标记表示目录里没有这方面的证据，不代表模型做不到。每条记录还带新鲜度：超过一年未核验的记录会明确提示，并且默认不参与推荐。

**当前数据**：17 家厂商的 82 个在售模型，另有历史记录供查询和迁移。独立数据来自 [Epoch AI Benchmarking Hub](https://epoch.ai/benchmarks)（任务实测）和 [Arena 的开放排行榜数据集](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset)（偏好投票和真实智能体会话，页面上有标注），均为 CC BY 4.0，每天自动同步；厂商说明和价格来自官方文档，核验日期见每条记录。覆盖范围和已知缺口见[数据指南](docs/flagship-data.md)。价格和可用性变化很快，下单前请以厂商文档为准。

<details>
<summary>更多截图</summary>

**配编队**：每个角色一个模型、理由和跨厂商备用，附可直接粘贴的路由表。

![配编队页面](docs/screenshots/team.png)

**算成本**：同一份用量在每个模型上的月成本，从便宜到贵。

![算成本页面](docs/screenshots/cost.png)

**查下线**：输入在用的模型 ID，得到状态、下线日期和替代。

![查下线页面](docs/screenshots/lifecycle.png)

**排主备**：只在你给的模型里排出首选和回退顺序。

![排主备页面](docs/screenshots/route.png)

**模型画像**：长处与来源、规格、分档价格、各渠道的 API ID。

![GPT-6.3 Astra 的画像页](docs/screenshots/profile.png)

**并排对比**：每一格是该模型在这一项上最强的那条证据。

![三个模型的对比表](docs/screenshots/compare.png)

**接入**：数据文件、MCP 和 REST 的说明（深色模式）。

![开发者页的试用台](docs/screenshots/developers.png)

<img src="docs/screenshots/mobile.png" width="320" alt="手机上的选型台">

</details>

## 快速启动

需要 Git 和 [uv](https://docs.astral.sh/uv/)，Python 3.12 或更高版本。下面的命令会创建本地 SQLite 数据库并载入内置数据，不需要任何厂商密钥。

```sh
git clone https://github.com/yunbaozhou/llm-hub.git
cd llm-hub
uv sync --locked --extra dev
uv run alembic upgrade head
uv run llm-hub init-db
uv run uvicorn llm_hub.main:app --reload
```

打开 <http://127.0.0.1:8000/>。`init-db` 可以重复执行。从旧版本升级的数据库先运行 `uv run alembic upgrade head`。

| 页面 | 路径 |
| --- | --- |
| 按任务选型 | `/` |
| 模型目录与画像 | `/models`、`/models/{slug}` |
| 并排对比 | `/compare?models=gpt-6.2-sol,claude-sonnet-5-6` |
| 厂商 | `/providers` |
| API 与 MCP 说明、试用台 | `/developers` |
| 维护后台 | `/admin` |

## 接入智能体

**命令行（只需要 Node 20 以上，不用部署）。** 和网页同一套规则，读取本站每天发布的目录，在你的机器上计算：

```sh
npx -y github:yunbaozhou/llm-hub check gpt-4.1 --lang zh     # 这个 ID 还能用吗，换过去会变什么
npx -y github:yunbaozhou/llm-hub decide --task "重构大型代码库" --budget 50 --lang zh
npx -y github:yunbaozhou/llm-hub route claude-sonnet-5-6 gpt-6.2-sol gemini-helium --strength coding --export litellm
npx -y github:yunbaozhou/llm-hub scan .                      # 找出代码里已废弃或已下线的模型 ID

# 照看已经在用的模型
npx -y github:yunbaozhou/llm-hub brief gpt-4.1 claude-sonnet-5-6 --since 2026-12-01   # 有什么要处理、变了什么
npx -y github:yunbaozhou/llm-hub doctor --base-url https://gateway.example/v1 --key-env GATEWAY_KEY gpt-6.2-sol glm-5.3
npx -y github:yunbaozhou/llm-hub route gpt-6.2-sol glm-5.3 --same-endpoint            # 同一个网关是同一个故障点
npx -y github:yunbaozhou/llm-hub savings usage.csv                                    # 按真实用量算能省多少
```

每个命令都支持 `--json` 和 `--lang zh`。扫描器也是一个 GitHub Action，发现已下线的 ID 就让检查失败（详见 [`bin/README.md`](bin/README.md)）：

```yaml
- uses: yunbaozhou/llm-hub@main
  with:
    fail-within-days: 30
```

编码智能体可以加载 [`skills/llm-hub/SKILL.md`](skills/llm-hub/SKILL.md)，它说明什么时候该来查：写下模型 ID 之前、选模型的时候、估算成本的时候。

也可以把下面这段贴进你自己仓库的 `AGENTS.md` 或 `CLAUDE.md`：

```md
## 模型 ID
- 写入或修改模型 ID 之前，先运行 `npx -y github:yunbaozhou/llm-hub check <id> --lang zh`。
  它报告已废弃或已下线的 ID 不要用，改用它给出的替代型号。
- 需要选模型时，运行 `npx -y github:yunbaozhou/llm-hub decide --task "<这段代码做什么>" --lang zh`，
  并把它给出的理由写进提交说明。
```

**数据文件（零依赖）。** 整份目录是一个 JSON 文件，随站点发布，每天更新，不需要密钥：

```text
https://yunbaozhou.github.io/llm-hub/api/catalog.json          全部模型、证据、价格、生命周期、角色与规则文本
https://yunbaozhou.github.io/llm-hub/api/models/{api-id}.json  单个模型
https://yunbaozhou.github.io/llm-hub/api/lifecycle.json        下线日历
https://yunbaozhou.github.io/llm-hub/api/check/{api-id}.json   算好的答案：这个 ID 还能不能用、换成什么、换过去会变什么
https://yunbaozhou.github.io/llm-hub/api/decide/{strength}.json  算好的答案：质量优先、均衡、省钱优先下各选哪个
https://yunbaozhou.github.io/llm-hub/api/team.json             算好的答案：每个智能体角色用哪个模型
https://yunbaozhou.github.io/llm-hub/api/changes.json          变更记录：模型新增、移除、废弃、调价
https://yunbaozhou.github.io/llm-hub/feed.xml                  同一份变更记录的 Atom 订阅源
https://yunbaozhou.github.io/llm-hub/static/engine.js          决策引擎，配合目录文件可离线复算全部答案
```

**MCP。**

什么都不用装，以 stdio 运行，读取已发布的目录：

```json
{
  "mcpServers": {
    "llm-hub": { "command": "npx", "args": ["-y", "github:yunbaozhou/llm-hub", "mcp"] }
  }
}
```

服务启动后，MCP 端点是 `http://127.0.0.1:8000/mcp`（Streamable HTTP）：

```json
{
  "mcpServers": {
    "llm-hub": { "type": "http", "url": "http://127.0.0.1:8000/mcp" }
  }
}
```

也可以不启动网页服务，直接以 stdio 运行。首次启动会自动载入内置数据：

```json
{
  "mcpServers": {
    "llm-hub": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/yunbaozhou/llm-hub", "llm-hub", "mcp"]
    }
  }
}
```

| 工具 | 用途 |
| --- | --- |
| `decide_model` | 一个答案：模型、规则、理由、替代和跨厂商备用 |
| `route_models` | 给你自己的一组模型排主备：先用哪个，依次回退到哪个；不会选清单以外的；传 `export` 时同时返回网关配置 |
| `plan_agent_team` | 给多智能体队伍的每个角色配模型，返回路由表；可限定只用你有的模型 |
| `estimate_cost` | 同一份用量在各模型上的月成本 |
| `check_model` | 一个模型 ID 是否还有效、何时下线、换成什么，以及换过去会变什么 |
| `list_lifecycle` | 下线日历 |
| `recommend_models` | 按任务或长处列出候选，可加上下文、模态、开放权重、价格等硬约束 |
| `get_model` | 一个模型的完整画像，`model` 可以直接传 API ID |
| `compare_models` | 2 到 4 个模型并排比较，附长处矩阵 |
| `search_models` | 按名称、API ID、厂商或长处查找 |
| `list_strengths` | 长处维度、依据类型和基准的定义 |
| `list_changes` | 最近的目录变更 |
| `review_models` | 在用的模型：哪些要处理、某天之后变了什么、有没有更新或更便宜又不更弱的型号 |
| `estimate_savings` | 按各模型的真实用量，算换到有同等依据的模型后的成本（只在 npx 版里） |

所有工具只读，接受 `lang`（`en` 或 `zh`）。npx 版没有 `recommend_models` 和 `compare_models`。另有资源 `llmhub://strengths`、`llmhub://models/{model}` 和提示模板 `choose_model`。

## REST 接口

```sh
# 这个任务该用哪个模型？
curl "http://127.0.0.1:8000/v1/decisions?task=重构大型代码库&priority=balanced&lang=zh"

# 我手里这几个模型，先用哪个、回退到哪个？
curl "http://127.0.0.1:8000/v1/routes?models=claude-sonnet-5-6,gpt-6.2-sol,gemini-helium&strength=coding&lang=zh"

# 四个角色的队伍怎么配？
curl "http://127.0.0.1:8000/v1/teams?roles=planner,coder,reviewer,extractor&lang=zh"

# 我在用的模型还能用多久？
curl "http://127.0.0.1:8000/v1/check?model=gpt-4.1&lang=zh"

# 某个模型擅长什么？直接用 API ID 查
curl "http://127.0.0.1:8000/v1/models/claude-opus-5-6/profile?lang=zh"

# 两个候选差在哪？
curl "http://127.0.0.1:8000/v1/comparisons?models=gpt-6.2-sol,grok-4.7&lang=zh"
```

| 接口 | 用途 |
| --- | --- |
| `GET /v1/decisions` | 一个答案。`priority` 取 `quality`、`balanced`、`budget`，可带用量 |
| `GET /v1/routes` | 给你自己的模型排主备，返回 `primary`、`fallbacks`、`excluded` 和 `routing`；加 `export=litellm`（或 `openrouter`、`vercel`、`portkey`、`langchain`、`pydantic-ai`）同时返回可粘贴的配置 |
| `GET /v1/teams` | 按角色配模型，返回 `routing` 路由表；`models` 限定可用模型 |
| `GET /v1/costs` | 用量在各模型上的月成本 |
| `GET /v1/check`、`/v1/lifecycle` | 检查模型 ID，附 `migration` 迁移说明；下线日历 |
| `GET /v1/catalog` | 整份目录，和数据文件相同 |
| `GET /v1/recommendations` | 为任务列出候选。返回值里的 `method` 说明排序规则 |
| `GET /v1/models/{id}/profile` | 模型画像：长处与来源、API ID、上下文、价格、新鲜度 |
| `GET /v1/comparisons` | 并排比较 |
| `GET /v1/models` | 精简的模型卡片，可按 `q`、`provider`、`strength` 过滤 |
| `GET /v1/strengths` | 长处维度、依据类型与基准的定义 |
| `GET /v1/model-versions`、`/v1/model-versions/{id}` | 带字段级证据的完整记录，游标分页 |
| `GET /v1/providers`、`/v1/channels`、`/v1/model-families`、`/v1/offerings` | 厂商、渠道、家族和调用项 |
| `GET /v1/changes` | 增量变更 |

推荐按「命中的长处数量、证据强弱、时间」排序，没有自评分数。自由文本 `task` 通过固定关键词映射到长处，映射结果在 `query.interpreted_from_task` 里返回。查不到的值返回 `null`。参数和字段类型见 [OpenAPI 定义](http://127.0.0.1:8000/v1/openapi.json)，给智能体读的索引在 `/llms.txt`。

## 数据来源与维护

- **旗舰画像**放在 `src/llm_hub/data/flagships/`，每家厂商一个 JSON 文件，写明核验日期和来源。新增或修正模型见[数据指南](docs/flagship-data.md)。
- **变更记录**：每次构建都把新目录和已发布的目录逐个模型比对，把不一样的地方（新增、移除、状态、下线日期、官方替代、价格、上下文窗口）记进 `api/changes.json`、Atom 订阅源和[变更页](https://yunbaozhou.github.io/llm-hub/changes/)。
- **数据维护手册**：补录新模型、处理下线、复核到期记录的完整流程写在 [`ops/data-maintenance.md`](ops/data-maintenance.md)，任何编码智能体或人都可以照着执行；`scripts/maintenance_gate.py` 在推送前把关。
- **独立实测**：GitHub Actions 每天下载 Epoch AI 的开放基准数据和 Arena 的开放排行榜数据集，匹配到目录里的模型并提交，随后重新发布站点；只收录许可允许再分发的数据。
- **每日巡检与下架标准**：GitHub Actions 每天查找新发布的模型、到期需要复核的记录和临近下线的型号，汇总成一个 Issue；废弃和下线日期一到自动生效。规则见[数据运营](docs/data-operations.md)。
- **自动采集**：调度器定期检查已登记的官方来源，流水线在发布前校验变更；空批次或数量异常减少的批次进入隔离区，单次抓取缺失不会让模型下线。按厂商标识设置 JSON 格式的 `LLM_HUB_PROVIDER_API_KEYS` 可接入受支持的模型列表接口。
- **可选导入**：[AI Release Tracker 导入](docs/aireleasetracker/README.md)、[原生 API 标识](docs/api-model-codes/README.md)、[数据审计记录](docs/data-completeness/README.md)。

## 部署与配置

需要 PostgreSQL、Redis、API、Celery 工作进程和调度器时，把 [.env.example](.env.example) 复制为 `.env`，替换占位值后运行 `docker compose up --build`。默认 Compose 配置用于本地开发。

| 设置 | 用途 |
| --- | --- |
| `LLM_HUB_PUBLIC_BASE_URL` | 页面示例和 `llms.txt` 里显示的对外地址 |
| `LLM_HUB_REQUIRE_API_KEY` | 要求 `/v1` 和 `/mcp` 携带订阅密钥（`X-API-Key`，或 `Authorization: Bearer`）。不设置时：生产环境要求，其他环境开放 |
| `LLM_HUB_SUBSCRIPTION_PRICE`、`LLM_HUB_SUBSCRIPTION_CONTACT` | `/pricing` 页面显示的年费和购买联系方式 |
| `LLM_HUB_WEB_RATE_LIMIT_PER_MINUTE` | 页面自身查询的限流，按访问者地址计 |
| `LLM_HUB_BOOTSTRAP_API_KEY` | 初始化只读 API 密钥 |
| `LLM_HUB_MCP_ALLOWED_HOSTS` | 允许访问 `/mcp` 的主机名，JSON 列表。对外部署时建议设置 |
| `LLM_HUB_ADMIN_API_KEY` | [维护后台](http://127.0.0.1:8000/admin)的独立密钥 |
| `LLM_HUB_CURSOR_SECRET` | 签名分页游标 |

生产环境需设置 `LLM_HUB_ENVIRONMENT=production`，使用随机游标密钥，替换开发凭据。请勿把密钥提交到仓库。

### 照看已经在用的模型

- **`brief`**（页面 `/watch`，接口 `GET /v1/briefing`，MCP 工具 `review_models`）：传入在用的模型 ID，只报告和它们有关的事——废弃和下线的日期与替代型号、某天之后记录到的价格和状态变化、同厂商分数更高且价格相近的新型号、分数不低且便宜两成以上的型号、在用厂商新发布的模型。
- **`doctor`**：在你的机器上用你自己的密钥实测——能不能通、首字多快、能否调用工具。默认只列出将发送的请求和估算费用，加 `--run` 才发送；密钥从环境变量读取，不会打印或保存。共用一个接口地址的模型会被指出，`route --health` 可以直接使用这份报告。
- **`route`**：说明每个模型按规则本来排第几、是什么让它换了位置（回退要换厂商；告诉它哪些模型共用接口地址时，也要换地址），并列出三种取向下的顺序。
- **`savings`**：读取导出的用量，算同样的工作换到有同等依据的模型要花多少。比较的是依据和公开价格，候选模型在你的任务上是否一样好，需要你自己验证。

`doctor` 和 `savings` 完全在本机运行。

### 网页免费，API 与 MCP 按年订阅

以服务方式运行时，目录数据留在后端：页面把表单发给服务，只拿回这次答案要展示的内容；`/v1` 和 `/mcp` 需要订阅密钥。只有一种方案：一年。付款在服务之外完成，用 `llm-hub subscription create|renew|cancel|new-key|list` 或管理接口记账。

```bash
cp deploy/.env.example deploy/.env    # 域名、密钥、价格、联系方式
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

客户端发送 `X-API-Key`；命令行和 npx 版 MCP 读取 `LLM_HUB_API_URL` 与 `LLM_HUB_API_KEY`。运营手册见 [docs/subscription-service.md](docs/subscription-service.md)，包括怎样把静态站点改成跳转，以及这套机制挡不住什么。

## 参与贡献

请阅读[贡献指南](CONTRIBUTING.md)和[行为准则](CODE_OF_CONDUCT.md)。发现问题、建议新功能或更正模型数据时，请使用 [Issue 模板](https://github.com/yunbaozhou/llm-hub/issues/new/choose)。安全漏洞请按[安全政策](SECURITY.md)私下报告。

项目设计见[产品方案](docs/product-requirements.md)和[技术方案](docs/technical-design.md)。人工维护范围以[维护补充说明](docs/manual-maintenance-addendum.md)为准。

## 许可证

项目原创代码和文档采用 [MIT 许可证](LICENSE)。厂商图标、商标、字体和外部资料的来源与权利说明见[第三方声明](THIRD_PARTY_NOTICES.md)。

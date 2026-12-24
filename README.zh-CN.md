# LLM Hub

[![CI](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml)
[![MIT 许可](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

**每个大模型擅长什么，都有出处。** LLM Hub 把各家模型的长处、API ID、上下文和价格整理成一份带证据的资料：人可以按任务选型、看画像、并排对比，智能体可以通过 MCP 和 REST 直接查询。

[English](README.md) · [在线演示](https://yunbaozhou.github.io/llm-hub/) · [快速启动](#快速启动) · [接入智能体](#接入智能体mcp) · [REST 接口](#rest-接口) · [参与贡献](CONTRIBUTING.md)

![首页：选择「代码工程」和「长程智能体」后，按证据列出候选模型](docs/screenshots/home.png)

## 它和排行榜有什么不同

LLM Hub 不给模型打分。每条长处只来自三类依据，并且都链接到原始来源：

| 标记 | 依据 | 含义 |
| --- | --- | --- |
| ● | `benchmark` 基准实测 | 有公开发布的评测成绩，注明独立机构还是厂商自测 |
| ○ | `provider_declared` 厂商声明 | 厂商官方文档里的定位或说明 |
| ◌ | `rule_derived` 规格推导 | 由已核验的规格按固定规则得出，阈值写在说明里 |

没有标记表示目录里没有这方面的证据，不代表模型做不到。每条记录还带新鲜度：超过一年未核验的记录会明确提示，并且默认不参与推荐。

**当前数据**：11 家厂商的 24 个在售旗舰模型，核验于 2026-12-24；另有 2025-05 的 80 条历史记录。覆盖范围、来源和已知缺口见[数据指南](docs/flagship-data.md)。价格和可用性变化很快，下单前请以厂商文档为准。

<details>
<summary>更多截图</summary>

**模型画像**：长处与来源、规格、分档价格、各渠道的 API ID。

![GPT-6.3 Astra 的画像页](docs/screenshots/profile.png)

**并排对比**：每一格是该模型在这一项上最强的那条证据。

![三个模型的对比表](docs/screenshots/compare.png)

**API 与 MCP**：接入说明和可直接发请求的试用台（深色模式）。

![开发者页的试用台](docs/screenshots/developers.png)

<img src="docs/screenshots/mobile.png" width="320" alt="手机上的模型画像页">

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

## 接入智能体（MCP）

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
| `recommend_models` | 按任务或长处推荐模型，可加上下文、模态、开放权重、价格等硬约束 |
| `get_model` | 一个模型的完整画像，`model` 可以直接传 API ID |
| `compare_models` | 2 到 4 个模型并排比较，附长处矩阵 |
| `search_models` | 按名称、API ID、厂商或长处查找 |
| `list_strengths` | 长处维度、依据类型和基准的定义 |
| `list_changes` | 最近的目录变更 |

所有工具只读，接受 `lang`（`en` 或 `zh`）。另有资源 `llmhub://strengths`、`llmhub://models/{model}` 和提示模板 `choose_model`。

## REST 接口

```sh
# 这个任务该用哪个模型？
curl "http://127.0.0.1:8000/v1/recommendations?task=重构大型代码库&limit=3&lang=zh"

# 某个模型擅长什么？直接用 API ID 查
curl "http://127.0.0.1:8000/v1/models/claude-opus-5-6/profile?lang=zh"

# 两个候选差在哪？
curl "http://127.0.0.1:8000/v1/comparisons?models=gpt-6.2-sol,grok-4.7&lang=zh"
```

| 接口 | 用途 |
| --- | --- |
| `GET /v1/recommendations` | 为任务推荐模型。返回值里的 `method` 说明排序规则 |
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
- **每日巡检与下架标准**：GitHub Actions 每天查找新发布的模型、到期需要复核的记录和临近下线的型号，汇总成一个 Issue；废弃和下线日期一到自动生效。规则见[数据运营](docs/data-operations.md)。
- **自动采集**：调度器定期检查已登记的官方来源，流水线在发布前校验变更；空批次或数量异常减少的批次进入隔离区，单次抓取缺失不会让模型下线。按厂商标识设置 JSON 格式的 `LLM_HUB_PROVIDER_API_KEYS` 可接入受支持的模型列表接口。
- **可选导入**：[AI Release Tracker 导入](docs/aireleasetracker/README.md)、[原生 API 标识](docs/api-model-codes/README.md)、[数据审计记录](docs/data-completeness/README.md)。

## 部署与配置

需要 PostgreSQL、Redis、API、Celery 工作进程和调度器时，把 [.env.example](.env.example) 复制为 `.env`，替换占位值后运行 `docker compose up --build`。默认 Compose 配置用于本地开发。

| 设置 | 用途 |
| --- | --- |
| `LLM_HUB_PUBLIC_BASE_URL` | 页面示例和 `llms.txt` 里显示的对外地址 |
| `LLM_HUB_REQUIRE_API_KEY` | 要求 `/v1` 和 `/mcp` 请求携带 `X-API-Key`（MCP 也接受 `Authorization: Bearer`）。开启后网页上的试用台无法附带密钥，会返回 401 |
| `LLM_HUB_BOOTSTRAP_API_KEY` | 初始化只读 API 密钥 |
| `LLM_HUB_MCP_ALLOWED_HOSTS` | 允许访问 `/mcp` 的主机名，JSON 列表。对外部署时建议设置 |
| `LLM_HUB_ADMIN_API_KEY` | [维护后台](http://127.0.0.1:8000/admin)的独立密钥 |
| `LLM_HUB_CURSOR_SECRET` | 签名分页游标 |

生产环境需设置 `LLM_HUB_ENVIRONMENT=production`，使用随机游标密钥，替换开发凭据，并在服务或网关启用认证。请勿把密钥提交到仓库。

## 参与贡献

请阅读[贡献指南](CONTRIBUTING.md)和[行为准则](CODE_OF_CONDUCT.md)。发现问题、建议新功能或更正模型数据时，请使用 [Issue 模板](https://github.com/yunbaozhou/llm-hub/issues/new/choose)。安全漏洞请按[安全政策](SECURITY.md)私下报告。

项目设计见[产品方案](docs/product-requirements.md)和[技术方案](docs/technical-design.md)。人工维护范围以[维护补充说明](docs/manual-maintenance-addendum.md)为准。

## 许可证

项目原创代码和文档采用 [MIT 许可证](LICENSE)。厂商图标、商标、字体和外部资料的来源与权利说明见[第三方声明](THIRD_PARTY_NOTICES.md)。

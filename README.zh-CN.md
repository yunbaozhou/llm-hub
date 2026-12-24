# LLM Hub

[![CI](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/yunbaozhou/llm-hub/actions/workflows/ci.yml)
[![MIT 许可](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)

LLM Hub 是一个可追溯的大模型版本目录。你可以按厂商、模型名称或 API ID 查找具体版本，核对上下文窗口、调用特性和生命周期，也可以通过只读 JSON API 同步变更。

[English](README.md) · [在线演示](https://yunbaozhou.github.io/llm-hub/) · [快速启动](#快速启动) · [查询示例](#查询示例) · [版本发布](https://github.com/yunbaozhou/llm-hub/releases) · [参与贡献](CONTRIBUTING.md)

**Alpha 预览阶段** · [只读演示](https://yunbaozhou.github.io/llm-hub/)收录 25 家厂商的 80 个模型版本。搜索 `gpt-4.1-mini`，展开结果即可查看 API ID 及各字段的来源。示例数据核验于 `2025-05-08`，当前可用性和价格请以厂商最新文档为准。

![本地模型目录，展示筛选条件、API ID、上下文窗口和发布日期](docs/screenshots/catalog.png)

<details>
<summary>查看更多本地应用截图</summary>

**厂商目录**支持按地区和国家筛选，方便查看每家厂商收录的版本。

![厂商索引及地区筛选](docs/screenshots/providers.png)

**API 工作台**可以发送请求并检查本地 FastAPI 服务返回的 JSON。

![深色模式下的厂商查询和实际 API 响应](docs/screenshots/api.png)

**移动端目录**

<img src="docs/screenshots/mobile.png" width="320" alt="移动端深色模式下的模型搜索和筛选">

</details>

以上截图来自本地运行的完整应用。GitHub Pages 演示在浏览器内执行搜索和筛选。要使用厂商详情、交互式 API 或定时采集，请运行完整应用。

## 快速启动

安装 Git 和 [uv](https://docs.astral.sh/uv/)，使用 Python 3.12 或更高版本。以下命令在新检出的项目中创建 SQLite 数据库并加载示例数据，无需厂商密钥。

```sh
git clone https://github.com/yunbaozhou/llm-hub.git
cd llm-hub
uv sync --locked --extra dev
uv run alembic upgrade head
uv run llm-hub init-db
uv run uvicorn llm_hub.main:app --reload
```

打开[模型目录](http://127.0.0.1:8000/)、[厂商索引](http://127.0.0.1:8000/providers)或 [API 工作台](http://127.0.0.1:8000/api)。可以重复执行 `init-db`。

## 查询示例

查找支持工具调用的 OpenAI 模型版本，按发布日期倒序排列。

```sh
curl "http://127.0.0.1:8000/v1/model-versions?provider=openai&offering_feature=tool_calling&sort=-release_date&limit=10"
```

结果位于 `data`。若 `page.has_more` 为真，保持筛选条件和排序不变，将 `page.next_cursor` 作为下一次请求的 `cursor`。使用结果中的模型 `id` 可进一步查询调用渠道和字段证据。

| 接口 | 用途 |
| --- | --- |
| `GET /v1/providers`、`GET /v1/channels` | 查询模型开发商及服务渠道 |
| `GET /v1/model-families` | 查询模型家族 |
| `GET /v1/model-versions` | 按厂商、生命周期、模态或能力筛选版本 |
| `GET /v1/model-versions/{id}` | 查看指定版本、调用渠道及字段证据 |
| `GET /v1/offerings` | 查询不同渠道的 API ID、接口特性和价格 |
| `GET /v1/changes` | 获取增量变更 |

`capabilities` 描述模型本身的能力，`features` 描述特定渠道提供的接口特性。尚未核验的能力保留为未知。参数、错误响应和字段类型见 [OpenAPI 定义](http://127.0.0.1:8000/v1/openapi.json)。

## 数据来源

调度器定期检查已登记的来源。采集器保留原始快照，流水线在发布前校验变更。空批次或数量异常减少的批次会进入隔离区。单次抓取缺失不会让模型下线。

- 按厂商标识设置 JSON 格式的 `LLM_HUB_PROVIDER_API_KEYS`，即可接入受支持的模型列表接口。文档监控保留来源证据。
- [AI Release Tracker 导入](docs/aireleasetracker/README.md)是可选步骤，导入内容标记为第三方证据。只有持有原始快照时才需要运行 `uv run llm-hub import-airelease <snapshot-directory>`。
- [原生 API 标识](docs/api-model-codes/README.md)记录模型版本与调用码的对应关系。[数据审计记录](docs/data-completeness/README.md)解释缺失值与冲突的处理规则。

## 本地服务与配置

如需 PostgreSQL、Redis、API、Celery 工作进程和调度器，将 [.env.example](.env.example) 复制为 `.env`，替换占位值后运行 `docker compose up --build`。默认 Compose 配置用于本地开发。

| 设置 | 用途 |
| --- | --- |
| `LLM_HUB_REQUIRE_API_KEY` | 要求目录请求携带 `X-API-Key`，也会影响浏览器请求 |
| `LLM_HUB_BOOTSTRAP_API_KEY` | 初始化只读 API 密钥 |
| `LLM_HUB_ADMIN_API_KEY` | 本地 Python 启动时为[维护后台](http://127.0.0.1:8000/admin)配置独立密钥 |
| `LLM_HUB_CURSOR_SECRET` | 签名分页游标 |

生产环境需设置 `LLM_HUB_ENVIRONMENT=production`，使用随机游标密钥，替换开发凭据，并在服务或网关启用认证。请勿将密钥提交到仓库。

早期开发数据库采用扁平能力数组，没有到当前结构的迁移路径。请先备份旧数据，再使用新数据库。

## 参与贡献

请阅读[贡献指南](CONTRIBUTING.md)和[行为准则](CODE_OF_CONDUCT.md)。发现问题、建议新功能或更正模型数据时，请使用 [Issue 模板](https://github.com/yunbaozhou/llm-hub/issues/new/choose)。安全漏洞请按[安全政策](SECURITY.md)私下报告。

项目设计见[产品需求](docs/product-requirements.md)和[技术方案](docs/technical-design.md)。人工维护范围以[维护补充说明](docs/manual-maintenance-addendum.md)为准。

## 许可证

项目原创代码和文档采用 [MIT 许可证](LICENSE)。厂商图标、商标和外部资料的来源与权利说明见[第三方声明](THIRD_PARTY_NOTICES.md)。

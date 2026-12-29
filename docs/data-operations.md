# 数据运营：定期更新、下架标准与新模型收录

本文回答三个问题：数据靠什么保持最新，模型按什么标准下架，厂商发布新模型后多久进系统。

## 1. 每天自动发生的事

| 时间（UTC） | 动作 | 在哪里 |
| --- | --- | --- |
| 01:17 | **目录巡检**：找新发布、到期复核、临近下线，再读一遍登记的官方页面、把记录的数字和页面对照，汇总到一个 Issue | `.github/workflows/catalog-watch.yml` |
| 01:47 | **重建在线演示**：让按日期生效的下线和新鲜度变化反映到 GitHub Pages | `.github/workflows/ci.yml` |
| 每天 | **生命周期策略**：到期的废弃、下线自动生效 | Celery 任务 `llm_hub.tasks.apply_lifecycle`（完整部署时） |
| 每 15 分钟 | **来源监控**：检查已登记的官方来源是否变化 | Celery 任务 `scan_due_sources`（完整部署时） |

巡检产生的 Issue 带 `catalog-watch` 标签，标题是「Catalog watch: models to add, re-verify or retire」。有待办时每天更新正文，全部处理完自动关闭。

本地随时可以跑同一份巡检：

```sh
uv run llm-hub watch            # 联网读取发现索引
uv run llm-hub watch --offline  # 只看到期复核和临近下线
```

## 2. 新模型收录

**目标**：厂商发布后 **48 小时内**进入目录。

流程分两步，职责分开：

1. **发现（自动）**。巡检每天读取一个公开的模型索引（OpenRouter 的模型列表），找出 60 天内新出现、且目录里没有的模型，只看已关注的厂商。索引只是线索，不当作事实来源。
2. **收录（需要核对）**。对每个候选，打开厂商自己的模型页和价格页，按[数据指南](flagship-data.md)写入 `src/llm_hub/data/flagships/`，运行测试，合并到 `main`。合并后在线演示自动更新。

第二步需要读文档、转述定位，目前由人或定时运行的智能体完成。巡检 Issue 就是它的待办清单。

关注的厂商在 `pipeline/release_watch.py` 的 `WATCHED_PROVIDERS` 里。要新增厂商，在那里加一行映射。

配置了厂商密钥（`LLM_HUB_PROVIDER_API_KEYS`）的完整部署，还会通过官方模型列表接口发现新 ID，走原有的采集流水线。

## 3. 定期复核

在售模型的记录**每 45 天**至少对照一次官方来源。超过 45 天未复核的会出现在巡检 Issue 的「Records due for re-verification」里，按厂商和上次核验日期分组。

复核时逐项对照价格、上下文、模态和定位，然后把数据文件顶部的 `verified_at` 改成当天。没有变化也要改日期，它记录的是「这天确认过」。

| 距上次核验 | 新鲜度 | 处理 |
| --- | --- | --- |
| 45 天内 | `fresh` | 正常 |
| 45 到 180 天 | `fresh` | 进入复核待办 |
| 180 到 365 天 | `aging` | 界面照常显示，仍在复核待办中 |
| 超过 365 天 | `stale` | **归档**：不进默认列表，不参与推荐，画像页顶部提示 |

## 4. 下架标准

模型的生命周期状态只由两件事改变：**厂商公告**和**日期到期**。从页面上消失不算下线。

| 情况 | 状态 | 系统行为 |
| --- | --- | --- |
| 厂商宣布废弃，废弃日期已到 | `deprecated` | 不再参与推荐；画像页提示下线日期和官方替代型号；仍在目录中 |
| 厂商宣布的下线日期已到，或厂商明确写明已停止服务 | `retired` | **归档**：不参与推荐，不进默认列表和对比候选；画像页保留并提示替代型号；接口仍可查询 |
| 超过一年没有复核，也没有下线证据 | 状态不变，新鲜度 `stale` | **归档**，但不改写生命周期事实 |
| 从厂商页面上消失，没有公告 | 不变 | 进入复核待办，查到公告后再处理 |

归档不是删除。历史记录、字段证据和变更事件都保留，接口加 `include_stale=true` 可以查到。

### 怎么登记一条下线公告

在 `src/llm_hub/data/lifecycle/<厂商>.json` 里加一条，注明来源页面：

```json
{
  "provider": "openai",
  "verified_at": "2026-12-24",
  "source": {"name": "OpenAI API deprecations", "url": "https://developers.openai.com/api/docs/deprecations"},
  "price_source": {"name": "OpenAI API pricing", "url": "https://developers.openai.com/api/docs/pricing", "verified_at": "2026-12-25"},
  "notices": [
    {"model": "gpt-4.1", "status": "deprecated", "deprecated_at": "2026-10-14", "retirement_at": "2027-01-14", "replaced_by": "gpt-6-luna",
     "price": {"currency": "USD", "input": 2, "cached_input": 0.5, "output": 8}}
  ]
}
```

- `model` 是目录里的原生 API 模型 ID。
- `status` 写公告当时的状态。写了 `retirement_at` 之后不用再回来改：日期一到，系统自动转为 `retired`，并记录一条 `lifecycle_changed` 变更事件。
- `replaced_by` 写厂商建议的替代型号的 API ID。目录里有这个型号时，画像页会直接链接过去。
- `price` 可选：厂商定价页仍在公布的价格（每百万 tokens）。写了它，迁移说明才能算出换到替代型号是贵了还是便宜了。它只补空缺：有精选画像的模型用画像里的价格。写 `price` 时文件顶部要有 `price_source`，其中的 `verified_at` 是核对价格的日期，和公告的核对日期分开记。

然后运行：

```sh
uv run llm-hub lifecycle   # 应用公告和到期日期，打印发生的变化
```

`init-db` 也会执行同样的步骤。

### 本次已处理的下线

按 2026-12-24 的官方公告处理了 15 个历史型号：

- **Anthropic**：Claude 3.7 Sonnet、3.5 Sonnet、3.5 Haiku、3 Opus、3 Haiku，全部已下线。
- **OpenAI**：GPT-4.1 nano、o4-mini、o3 已下线；GPT-4.1、GPT-4.1 mini、GPT-4o、GPT-4o mini 已废弃，2027-01-14 下线（届时自动转为已下线）。
- **Google**：Gemini 2.0 Flash、2.0 Flash-Lite 已停止服务。
- **Mistral AI**：Pixtral Large 已下线。

其余历史记录没有查到公告，仍按「超过一年未复核」归档。

## 5. 变更怎么被看到

- 接口：`GET /v1/changes?event_type=lifecycle_changed`，或 MCP 工具 `list_changes`。
- 临近下线：巡检 Issue 的「Retirements ahead」提前 60 天列出，并给出替代型号。
- 画像页：废弃和下线的模型在页面顶部提示，并链接到替代型号。

## 独立实测的每日同步

`.github/workflows/measurements.yml` 每天 00:41 UTC 运行，目录数据或同步代码变化时也会运行：

1. 下载 Epoch AI 的开放基准数据包（`https://epoch.ai/data/benchmark_data.zip`，CC BY 4.0），只允许访问 `epoch.ai`。
2. `llm-hub sync-measurements` 把其中的模型匹配到目录记录：先按 API ID，再按名称；带日期的快照只匹配同日期或不带日期的记录，同一模型取成绩最好的档位。
3. 结果写入 `src/llm_hub/data/measurements/epoch.json`。只有成绩或清单变化时才提交，提交后重新发布站点。
4. 数据包里 Epoch 已实测而目录没有的近期模型写入 `leads`，并出现在每日巡检的「Measured independently but missing here」一节，按指数从高到低排列。

目前读取这些文件。前五个是 Epoch AI 自己运行或合成的数据，最后一个是 Epoch 收录的 METR 数据（CC BY 4.0，已停更）：

| 基准 | 文件 | 对应长处 |
| --- | --- | --- |
| Epoch Capabilities Index | `eci_scores.csv` | 综合智能，同时是证据相同时的决胜指标 |
| MirrorCode | `mirrorcode.csv` | 代码工程 |
| FrontierMath Tiers 1-3 | `frontiermath_tiers_1_3_v2.csv` | 复杂推理 |
| SimpleQA Verified | `simpleqa_verified.csv` | 事实可靠 |
| Furniture Assembly | `furniture_assembly.csv` | 视觉理解 |
| METR 任务时长 | `metr_time_horizons_external.csv` | 长程智能体 |

同一个命令随后读取 **Arena 的开放排行榜数据集**（Hugging Face `lmarena-ai/leaderboard-dataset`，CC BY 4.0），结果写入 `src/llm_hub/data/measurements/arena.json`。只允许访问 `datasets-server.huggingface.co`，只取每个榜单 `overall` 类别最新一次发布：

| 榜单 | 数据集子集 | 对应长处 | 这个数字是什么 |
| --- | --- | --- | --- |
| Arena agent index | `agent_capability` | 长程智能体 | 根据真实使用会话估算（`usage`） |
| Search Arena | `search` | 联网检索 | 盲测偏好投票评分（`preference`） |
| Vision Arena | `vision` | 视觉理解 | 盲测偏好投票评分 |
| WebDev Arena | `webdev` | 代码工程 | 盲测偏好投票评分 |

Arena 的数字不是任务正确率。每个基准在 `domain/strengths.py` 里用 `method` 标明是 `task`、`preference` 还是 `usage`；由后两类得出的长处，说明里会写明「不是任务正确率」。同一个模型在同一维度上既有任务实测又有偏好评分时，长处引用任务实测。下载失败，或某个榜单突然一个模型都匹配不上（说明数据格式变了），都不会覆盖上一次的文件。要增加一个榜单：登记基准，在 `pipeline/arena.py` 的 `BOARDS` 里加一行。

数据包里以 `_external` 结尾的文件是 Epoch 从其他项目收集的，各自保留原许可，逐一确认许可前不读取。要增加一个基准：在 `domain/strengths.py` 的 `_BENCHMARKS` 里登记，在 `pipeline/measurements.py` 的 `MEASURES` 里加一行，`llm-hub sync-measurements --describe` 会打印数据包里每个文件的列名。

基准长处的授予规则：某个基准上有实测的在售模型里，排名前三分之一（至少 3 个）的模型获得该维度的「基准实测」长处。

本地手动运行（需要能访问 epoch.ai）：

```bash
uv run llm-hub sync-measurements            # 下载、匹配、写入
uv run llm-hub sync-measurements --check    # 只报告，不写文件
uv run llm-hub sync-measurements --archive benchmark_data.zip --describe
```

## 维护任务的逻辑在仓库里

补录新模型、处理下线、复核到期记录的完整流程写在 [`ops/data-maintenance.md`](../ops/data-maintenance.md)，带例子的演示在 [`ops/agent-tutorial.md`](../ops/agent-tutorial.md)，官方页面采集的说明在 [`data-collection.md`](data-collection.md)。它是唯一依据：定时任务的提示词只有一句「克隆仓库，阅读并严格执行这份手册」，所以换一个平台执行时不需要搬运任何逻辑，要调整流程也只改这一个文件。

确定性的部分是命令，不依赖执行者的判断：

| 步骤 | 命令 |
| --- | --- |
| 生成待办清单 | `uv run llm-hub watch --json worklist.json --markdown worklist.md` |
| 核对官方页面 | `uv run llm-hub collect --json var/collect.json --markdown var/collect.md` |
| 推送前把关 | `uv run python scripts/maintenance_gate.py` |

把关脚本检查三件事：改动只落在 `data/flagships`、`data/lifecycle` 和 `docs/evolution-log.md`；数据文件能完整载入一个全新的数据库；全部测试通过。任何一项不通过都以非零状态退出。

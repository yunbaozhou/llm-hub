# 数据运营：定期更新、下架标准与新模型收录

本文回答三个问题：数据靠什么保持最新，模型按什么标准下架，厂商发布新模型后多久进系统。

## 1. 每天自动发生的事

| 时间（UTC） | 动作 | 在哪里 |
| --- | --- | --- |
| 01:17 | **目录巡检**：找新发布、到期复核、临近下线，汇总到一个 Issue | `.github/workflows/catalog-watch.yml` |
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
  "notices": [
    {"model": "gpt-4.1", "status": "deprecated", "deprecated_at": "2026-10-14", "retirement_at": "2027-01-14", "replaced_by": "gpt-6-luna"}
  ]
}
```

- `model` 是目录里的原生 API 模型 ID。
- `status` 写公告当时的状态。写了 `retirement_at` 之后不用再回来改：日期一到，系统自动转为 `retired`，并记录一条 `lifecycle_changed` 变更事件。
- `replaced_by` 写厂商建议的替代型号的 API ID。目录里有这个型号时，画像页会直接链接过去。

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

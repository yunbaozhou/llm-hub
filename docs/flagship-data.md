# 旗舰模型数据指南

`src/llm_hub/data/flagships/` 下每个 JSON 文件对应一家厂商，记录该厂商当前在售的旗舰或主力模型。`llm-hub init-db` 会读取这些文件并写入目录，可以重复执行。

## 本批数据的范围

各厂商文件各自写明核验日期（目前在 2026-12-24 到 2026-12-25 之间）。共 11 家厂商、36 个模型。

| 厂商 | 模型 | 主要来源 |
| --- | --- | --- |
| OpenAI | GPT-6.3 Astra、GPT-6.2 Sol、GPT-6.1 Terra、GPT-6 Luna | developers.openai.com 各模型页 |
| Anthropic | Claude Fable 5.2、Opus 5.6、Sonnet 5.6、Haiku 5.5 | platform.claude.com 模型总览 |
| Google | Gemini 4 Carbon、Gemini 4 Neon、Gemini 3.8 Flash、Gemini 3.5 Flash-Lite | Gemini API 价格页 |
| xAI | Grok 4.7、Grok 4.3 | docs.grok.com 模型页与价格页 |
| DeepSeek | DeepSeek V4.1 Flash、DeepSeek V4 Pro | api-docs.deepseek.com 模型与价格 |
| 阿里云 | Qwen4-Max、Qwen3.7-Plus、Qwen3.8-Flash | 百炼通义千问计费页 |
| 月之暗面 | Kimi K3 | kimi.com 价格说明、Kimi 开放平台 |
| 智谱 | GLM-5.4 | 阿里云百炼的 glm-5.4 模型页（渠道来源） |
| MiniMax | MiniMax M3 | minimax.io M3 模型页 |
| Mistral AI | Mistral Large 4 | docs.mistral.ai 模型页 |
| Meta | Muse Spark 1.3 | developer.meta.com 模型页 |

独立实测不写在这些文件里：它们来自 Epoch AI Benchmarking Hub（CC BY 4.0），由每日任务同步到 `src/llm_hub/data/measurements/epoch.json`，见[数据运营](data-operations.md)。条款限制转载的榜单（例如 Artificial Analysis）只能作为核对线索，不能录入。厂商自测成绩目前只收录了 MiniMax 公布的 BrowseComp。

### 已知缺口

- **没有收录**：Amazon Nova 2、字节豆包、Cohere、Microsoft、百度、腾讯等。本轮没有取到可逐项核对的官方页面，宁可不收。它们在 2025-05 的历史记录仍然保留。
- **字段留空**：多数模型的发布日期官方页面没有写，记为 `null`；Gemini 4 Carbon、Neon 等的上下文窗口和模态在价格页上没有，记为 `null`；GLM-5.4、MiniMax M3 的官方价格没有取到。
- **需要复核**：Google 的 Gemini 4 命名在 11 月初的模型页是 Argon，12 月的价格页是 Carbon、Neon、Helium、Hydrogen。这里以价格页为准，没有收录 Argon。
- **会过期**：Gemini 3.8 Flash 的价格在 2027-01-01 调整，两档都已记录；DeepSeek 按高峰和非高峰计价。

2025-05-08 核验的 80 条旧记录超过一年未复核，接口里 `freshness.state` 为 `stale`，推荐接口默认不返回。其中 15 条已按厂商的下线公告更新了生命周期状态和替代型号，见[数据运营](data-operations.md)；其余没有查到公告，状态未改。

## 文件格式

```json
{
  "provider": {"slug": "openai", "name": "OpenAI", "headquarters": "United States", "website": "https://openai.com"},
  "verified_at": "2026-12-24",
  "sources": {
    "docs": {"name": "OpenAI API model pages", "url": "https://…", "kind": "official"},
    "epoch": {"name": "Epoch AI Benchmarking Hub", "url": "https://epoch.ai/benchmarks", "kind": "independent"}
  },
  "defaults": {"weight_access": "closed", "features": ["tool_calling"]},
  "models": [
    {
      "id": "gpt-6.2-sol",
      "name": "GPT-6.2 Sol",
      "family": "GPT-6",
      "doc_url": "https://…/gpt-6.2-sol",
      "summary": {"en": "…", "zh": "…"},
      "context_window": 1050000,
      "max_output_tokens": 128000,
      "input_modalities": ["text", "image"],
      "pricing": {"currency": "USD", "tiers": [{"name": "standard", "input": 2, "cached_input": 0.1, "output": 10}]},
      "strengths": [{"dimension": "coding", "en": "…", "zh": "…"}],
      "benchmarks": [{"benchmark": "aa-intelligence-index-v5.1", "score": 54, "setting": "max", "reported_by": "independent", "source": "aa", "published_at": "2026-12-18"}]
    }
  ]
}
```

要点：

- `sources.docs` 必填，是该文件的主要官方来源。`kind` 取 `official`、`official_channel`（官方云平台的模型页）或 `independent`（第三方评测机构）。
- `defaults` 里的字段会被每个模型继承，模型自己写了就覆盖。
- `id` 是原生渠道的 API 模型 ID。需要别的渠道或别名时用 `offerings_extra`，渠道在文件顶层的 `extra_channels` 里声明。
- `strengths` 只写厂商自己说过的话，用自己的语言转述，中英文各一句。默认引用 `doc_url`；写了 `source` 就引用那个来源。
- `benchmarks` 原样记分数。`reported_by` 是 `independent` 还是 `provider`，必须和所引用来源的 `kind` 一致，测试会检查。
- 查不到的字段不要写，不要估计。

## 长处是怎么来的

| 依据 | 来自 | 谁写 |
| --- | --- | --- |
| `provider_declared` | 数据文件里的 `strengths` | 人工转述厂商文档 |
| `rule_derived` | 已核验的规格 | `catalog/strength_rules.py` 自动生成 |
| `benchmark` | 数据文件里的 `benchmarks` | 同一基准下收录不少于 3 个模型时，前 3 名自动获得该基准对应维度的长处 |

当前的规格规则：上下文不少于 100 万 tokens 记「长上下文」；最大输出不少于 10 万记「长输出」；输入含图片记「视觉理解」；输入含音频或视频记「音视频理解」；权重开放记「开放权重」；首档价格不高于 $0.5 / $2.5（人民币按 7 折算为 ¥3.5 / ¥17.5）记「性价比」。阈值写在生成的说明文字里。

改了数据文件或规则后运行：

```sh
uv run llm-hub init-db          # 重新载入并重建推导结果
uv run pytest tests/test_strengths.py
```

## 新增一个模型的步骤

1. 打开厂商官方的模型页和价格页，记下 URL。
2. 在对应厂商文件的 `models` 里加一项。只填页面上能找到的字段。
3. 用自己的话写中英文 `summary` 和 `strengths`，每条长处对应页面上的一句定位。
4. 有公开基准成绩时加到 `benchmarks`，并在 `sources` 里登记出处。新基准要先在 `domain/strengths.py` 的 `_BENCHMARKS` 里注册。
5. 把文件顶部的 `verified_at` 改成当天。
6. 运行上面的两条命令。

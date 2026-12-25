# 旗舰模型数据指南

`src/llm_hub/data/flagships/` 下每个 JSON 文件对应一家厂商，记录该厂商当前在售的旗舰或主力模型。`llm-hub init-db` 会读取这些文件并写入目录，可以重复执行。

## 本批数据的范围

各厂商文件各自写明核验日期。共 17 家厂商、94 个模型，包括仍在售的上一代型号（标为旧版的不参与推荐）。

| 厂商 | 数量 | 模型 | 官方来源（域名） | 核验日期 |
| --- | --- | --- | --- | --- |
| OpenAI | 16 | GPT-6.3 Astra、GPT-6.2 Sol、GPT-6.1 Terra、GPT-6 Luna、GPT-6.2 Astra、GPT-6 Astra、GPT-6.1 Sol、GPT-6 Sol、GPT-5.6 Sol、GPT-5.6 Terra、GPT-5.6 Luna、GPT-5.5、GPT-5.5 Pro、GPT-5.4、GPT-5.4 Pro、GPT-5.4 mini | developers.openai.com、help.openai.com | 2026-12-25 |
| Anthropic | 13 | Claude Fable 5.2、Claude Opus 5.6、Claude Sonnet 5.6、Claude Haiku 5.5、Claude Opus 5.5、Claude Fable 5.1、Claude Sonnet 5.5、Claude Fable 5、Claude Opus 5、Claude Opus 4.8、Claude Sonnet 5、Claude Sonnet 4.6、Claude Haiku 4.5 | platform.claude.com | 2026-12-25 |
| Google | 11 | Gemini 4 Carbon、Gemini 4 Neon、Gemini Helium、Gemini 4 Hydrogen、Gemini 3.8 Flash、Gemini 3.5 Flash-Lite、Gemini 3.6 Flash、Gemini 3.1 Pro Preview、Gemini 3 Flash Preview、Gemini 3.1 Flash-Lite、Gemini 4 Argon | ai.google.dev、aistudio.google.com | 2026-12-25 |
| xAI | 7 | Grok 4.7、Grok 4.3、Grok 4.6、Grok 4.5、Grok 4.20、Grok 4.20 (Non-Reasoning)、Grok 4.20 Multi-Agent Beta | docs.grok.com | 2026-12-25 |
| Meta | 9 | Muse Spark 1.3、Muse Wonder、Muse Ember 1.1、Muse Ember、Muse Spark 1.2、Muse Spark 1.1、Muse Spark Open、Muse Glimmer 1.5、Muse Glimmer 1.0 | dev.meta.ai、developer.meta.com、research.meta.ai | 2026-12-25 |
| Amazon | 5 | Amazon Ergo、Amazon Nova 2 Lite、Amazon Nova Pro、Amazon Nova Lite、Amazon Nova Micro | aws.amazon.com、docs.aws.amazon.com | 2026-12-25 |
| Mistral AI | 7 | Mistral Large 4、Mistral 5 Flash、Mistral 5 Nano、Mistral Small 4、Ministral 3 (14B)、Ministral 3 (8B)、Ministral 3 (3B) | docs.mistral.ai、mistral.ai | 2026-12-25 |
| Cohere | 4 | Command A+、Command A、Command A Reasoning、Command R7B | docs.cohere.com | 2026-12-25 |
| Perplexity | 1 | Sonar | docs.perplexity.ai | 2026-12-25 |
| Thinking Machines Lab | 2 | Inkling 2 Small、Inkling 2 Mini | thinkingmachines.ai、tinker-docs.thinkingmachines.ai | 2026-12-25 |
| Reflection AI | 1 | Beam 1.0 | developers.reflection.ai、huggingface.co、reflection.ai | 2026-12-25 |
| DeepSeek | 2 | DeepSeek V4.1 Flash、DeepSeek V4 Pro | api-docs.deepseek.com | 2026-12-24 |
| Alibaba Cloud | 4 | Qwen4-Max、Qwen3.7-Plus、Qwen3.8-Flash、Qwen4-35B-A3B | help.aliyun.com、huggingface.co | 2026-12-25 |
| Tencent | 3 | Hy4、Hy4.1 flash、Hy3 | cloud.tencent.com、huggingface.co、www.tencent.com | 2026-12-25 |
| Moonshot AI | 2 | Kimi K3、Kimi K3.1 Pro | platform.kimi.com、www.kimi.com | 2026-12-24 |
| Zhipu AI | 4 | GLM-5.4、GLM-5.3、GLM-5.3-Flash、GLM-5.3-FlashX | docs.bigmodel.cn、huggingface.co | 2026-12-25 |
| MiniMax | 3 | MiniMax M3、MiniMax M4、MiniMax M3.1 Flash | huggingface.co、minimax.io、platform.minimax.io | 2026-12-25 |

独立实测不写在这些文件里：它们来自 Epoch AI Benchmarking Hub（CC BY 4.0），由每日任务同步到 `src/llm_hub/data/measurements/epoch.json`，见[数据运营](data-operations.md)。条款限制转载的榜单（例如 Artificial Analysis）只能作为核对线索，不能录入。厂商自测成绩目前只收录了 MiniMax 公布的 BrowseComp。

### 已知缺口

- **没有收录**：字节豆包、百度文心、Microsoft MAI、Kimi K3.2 Flash（官方说明尚未在开放平台上线）、GPT-Ada（只对少数公司开放，没有公开的 API ID）。没有取到可逐项核对的官方页面的，宁可不收。
- **价格缺失**：Amazon Nova 各型号（定价页的表格没有取到）、Command A+ 和 Command A Reasoning（官方只写了限流内免费）、Beam 1.0、只发布权重的 Muse Spark Open、Muse Glimmer 和 Inkling 2。没有价格的模型不参与比价。
- **字段留空**：多数模型的发布日期官方页面没有写，记为 `null`；Gemini 4 Carbon、Neon 等的上下文窗口和模态在价格页上没有，记为 `null`；GLM-5.4、MiniMax M3 的官方价格没有取到。
- **需要复核**：Google 现在的显示名是 Gemini Carbon、Neon、Hydrogen，文件里仍写作 Gemini 4 Carbon 等，API ID 没有变；Gemini 4 Argon 已于 2026-12-15 关停，作为已下线记录保留，用来回答「这个 ID 还能不能用」。Anthropic 的弃用页把 Claude Opus 5.5 等列为 Active，各自的模型页写的是 Active (legacy)，这里按模型页记为旧版。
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

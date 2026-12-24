# 官方资料补充审计（2026-10-22）

## 厂商官网与 API 文档补充（第三批）

本批已直接写入 **174 项模型字段或能力标签、70 项原生接口功能、5 个历史 API ID**。核对来源包括 Anthropic 独立版本文档和发布公告、Google Gemini API 文档和更新日志、Amazon Nova 官方规格表、Mistral 官网，以及厂商官方账号发布的模型卡。新增抓取 55 个官方 URL，其中 51 个返回 HTTP 200；空壳页面、无关版本和证据不足的内容没有用于补值。另复用了前两批保存的官方原文。

| 补充内容 | 写入数量 |
| --- | ---: |
| 多语言、推理能力标签 | 68 |
| 输入 / 输出模态 | 28 / 20 |
| 模型类型 | 15 |
| 激活参数 / 总参数 | 9 / 1 |
| 许可证名称 | 7 |
| 最大输出长度 | 20 |
| 厂商声明的用途 | 6 |
| 工具调用、结构化输出、缓存、批处理、流式、微调等接口功能 | 70 |
| 原生渠道历史 API ID | 5 |

68 个能力标签覆盖新增的 43 个原先没有任何能力标签的模型，另一些用于补充已经具有另一种标签的模型。许可证写入包含将 3 项笼统占位值替换为具体许可证；因此许可证空缺减少 4 项。

新增 API ID 为 `claude-3-5-sonnet-20240620`、`gemini-1.5-pro-002`、`gemini-1.5-flash-002`、`gemini-1.5-flash-8b-001`、`gemini-2.0-pro-exp-02-05`。Claude ID 有官方退休依据，状态为 retired；4 个 Google ID 由官方历史发布记录确认，状态保守保留 unknown，不能据此认为当前可调用。未将可变别名的当前参数套入旧版，也未创建其他渠道来冒充厂商原生 API。

接口功能只关联文档中明确列出的原生渠道 ID；不向同名云渠道复制。预览功能没有改成 supported，已有不支持声明不会被覆盖。Claude 输出上限采用该版本普通同步接口的规格，不采用 Batch API 的 300K Beta 上限；Google 的输入上限没有直接转成统一上下文长度，条件式长输出也没有压缩成一个数值。

用途保持现有 `{id, basis}` 数据结构，依据为 provider_declared。保留 7 项非空用途列表，未用较短列表覆盖；另保留 1 项 Claude API ID 所属版本冲突。每项新事实都保留官方 URL、原文和抓取时间；模型字段、接口功能及 API ID 均保留字段证据和变更事件。本批新增 394 条字段证据，其中 220 条用于已有值的官方佐证及接口关联。原始响应和哈希位于 raw/2026-10-22；事实和实际写入报告分别见 official-round3-facts.json、official-round3-applied.json。

本批后仍有 **137 个模型没有能力标签、147 个没有 API ID**；其他逐字段缺失数与逐模型清单见实际写入报告的 after 节点。这些缺口包含家族级发布、只有权重的模型、尚未建立可靠版本对应关系的记录以及无法从现有资料确认的字段；不能统一判定为“厂商没有公布”，也不能为了消除空值而推测。

验证：49 项测试通过；本批脚本和测试的 Ruff 检查通过，采集器通过 F/I 检查（该文件已有一处与本批无关的长行）；再次试运行新增字段、接口功能、API ID、字段证据均为 0。verify_official_round3.py 以只读方式检查 SQLite 完整性、外键、503 条事实的快照证据，以及当前 321 条模型记录的真实 API 序列化结构。写入前备份为 llm_hub.pre-official-round3-20261022.db。没有修改数据库结构或公开 API，没有提交或推送。

```text
python docs/data-completeness/official_round3.py
python docs/data-completeness/official_round3.py --apply
python docs/data-completeness/official_round3.py
python docs/data-completeness/verify_official_round3.py
```

以下为前两批记录，其数量为对应批次完成时的历史统计。

## 多站点交叉补充（第二批）

用户进一步授权使用综合信息网站后，抓取 models.dev、OpenRouter 模型 API、LiteLLM 公开模型目录，并结合第一批已保存的官方文档核对。本批已直接写入 **209 项字段或能力标签、24 个原生渠道 API ID**，没有增加数据库字段或改变公开 API。

字段明细：模型类型 75、输入模态 32、输出模态 55、推理能力 36、最大输出长度 11。新建 API 提供项中，22 个来自 Mistral、Kimi 官方历史表，状态为 retired；另 2 个由 models.dev 原生厂商目录和 LiteLLM 原生厂商记录共同确认，状态为 unknown，不保证当前可调用。新 ID 类型使用 channel，不声称其一定为不可变快照。已有 API 不重绑定，也没有将聚合平台 ID 填入原生渠道。

规则：只匹配厂商范围内的准确 ID（允许大小写和排版连字符差异），或目录明确给出的 canonical_model_id；一旦明确指向另一个新版本，旧别名不能用于补充旧版。第三方字段至少需要两个不同目录一致，目录之间可能共享上游资料，因此仅标为 medium，并不声称它们的作者或上游完全独立。聚合平台的输出限制不作为模型通用限制。模态按集合比较；明确冲突不写入，推理支持的正反声明冲突也不写入。生成式模型类型依据两个目录明确的文本生成输出作确定性推导。

第三方 Source 使用 third_party_catalog，证据与事件为 medium，推理能力的 basis 为 editorial；官方历史接口证据为 high。此次新增 957 条字段证据，其中 748 条用于保留额外佐证（其余随新字段写入）。所有来源原始响应、SHA-256、抓取时间保存在 raw/2026-10-22/catalogs；官方接口的原文保存在上级 raw/2026-10-22。记录级证据、模型匹配、目录分歧、已有值冲突和逐模型缺失清单见 cross-catalog-facts.json、cross-catalog-applied.json。

本批后仍有 **180 个模型版本没有能力标签、152 个没有 API ID**。这些数量包含没有原生 API 的权重版本、模型家族级发布记录，以及尚不能准确匹配版本的记录，不能据此推定它们都应当填入调用码。参数未公开、能力未明确声明等字段继续保留空值。

本批验证：44 项测试通过，相关脚本及测试的 Ruff 检查通过；再次试运行新增字段、API ID、佐证均为 0。verify_catalogs.py 另检查数据库完整性、外键、证据可信度及来源分类。数据库写入前保留 llm_hub.pre-cross-catalogs-20261022.db 本地备份，未提交或推送。

```text
python docs/data-completeness/collect_catalogs.py
python docs/data-completeness/cross_catalogs.py
python docs/data-completeness/cross_catalogs.py --apply
python docs/data-completeness/cross_catalogs.py
python docs/data-completeness/verify_catalogs.py
```

以下为第一批记录。

范围为当前数据库中的 25 家厂商、321 条模型版本，以及模型家族、渠道、接口和价格记录。厂商基础字段没有空值；此结论不等于这些既有字段已逐项重新核实。

本批整理 337 条官方资料事实，实际写入 240 项字段或能力标签：许可证 82、模型类型 28、总参数 17、激活参数 28、能力标签 37、最大输出长度 45、上下文长度 1、输出模态 2。许可证数量包含将笼统的 Open Weight/Open Source 替换为官方许可证名称。保留 7 处既有非空数据冲突，详情见 applied-report.json。

每条新写入记录保留官方 URL、抓取时间、原文片段、字段证据及变更事件。原始响应和可读文本保存在 raw/2026-10-22，manifest.json 含响应状态及原始文件 SHA-256。原始文件与数据库仅保存在本地，不纳入提交。

仅在厂商官方文档或官方账号模型卡中能准确对应具体版本时补值。没有从模型名称推算参数，不将当前别名套用到历史发布版本，不把示例生成长度当作输出限制，也没有将分模式的激活参数压缩成单一数值。未公开的参数、没有宣布的退役日期、仅发布权重而没有原生 API 的模型，允许保持空值。

本批没有新增 API ID。尚缺 API ID、能力标签的版本数量和逐模型缺失字段清单，以及家族、渠道、接口、价格各列的空值统计，均见 applied-report.json 的 after 节。空值统计包含可选字段，不代表每项都能或应该填入。

执行方式（项目根目录，使用项目虚拟环境，并设置 PYTHONPATH=src）：

```text
python docs/data-completeness/collect_sources.py --proxy http://127.0.0.1:7897
python docs/data-completeness/build_facts.py
python docs/data-completeness/enrich_catalog.py
python docs/data-completeness/enrich_catalog.py --apply
```

不带 --apply 的命令仅试运行，事务会回滚。写入前校验快照哈希、来源注册和原文片段；写入使用事务，并创建本地 SQLite 备份。执行后再次试运行，结果为 330 条无需变更、7 条冲突保留、0 条新增写入，确认幂等。

验证：40 项 pytest 测试通过；补数据脚本、API 数据导入模块及相关测试的 Ruff 检查通过。没有修改数据库结构或公开 API，也没有提交或推送。

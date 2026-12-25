# 演进记录

每一轮迭代结束都在这里复盘：做了什么、怎么验证的、哪里不够、下一轮做什么。下一轮的范围只从上一轮的「不够」里来。

## 定位

LLM Hub 是**模型决策层**：把「该用哪个模型」这个判断从人和智能体手里接过来，给出一个答案、得出答案的规则和每一条证据的出处。

它解决四个反复出现的问题：

| 问题 | 现状里的痛点 | 这里的做法 |
| --- | --- | --- |
| 选 | 模型太多、更新太快，榜单只回答「谁最强」，不回答「我的任务用谁」 | 说出任务和看重的东西，得到一个模型、理由、替代和备用 |
| 算 | 按 token 单价比不出真实花费，分档、缓存、币种都会改变结果 | 填入用量，按适用档位算出每个模型的月成本 |
| 换 | 模型平均一年多就被废弃，下线前才发现要迁移 | 输入在用的 ID，得到状态、下线日期和官方替代 |
| 配 | 多智能体系统让每个角色都用最贵的模型，成本失控 | 每个角色单独决策，生成带跨厂商备用的路由表 |

它同时是**多智能体的数据底座**：同一份目录文件、同一个决策引擎，通过静态 JSON、MCP 和 REST 三种方式提供，智能体之间用的是同一套事实。

三条不变的约束：

1. 不做自评打分。结论只来自独立实测、厂商官方说明、已核验规格的规则推导，每条都带出处。
2. 规则公开且可复算。决策引擎是纯函数，Python 和 JavaScript 各一份，由同一组用例保证结果一致。
3. 数据的许可必须干净。只收录许可允许再分发的独立数据，别人才能放心在上面搭东西。

## 第 1 轮：能力情报层

**做了什么。** 把项目从「模型目录」改成「每个模型擅长什么，都有出处」：18 个长处维度、三类依据、24 个主流旗舰的画像、任务选型页、画像页、对比页，REST 与 MCP 各一套。

**验证。** 64 个测试通过；官方 MCP 客户端走通 Streamable HTTP 和 stdio；全新克隆可以启动；线上 Pages 部署成功。

**不够。**

- 页面给的是「候选列表」，用户还得自己判断，等于没有解决问题。
- 数据靠人工录入，没有更新机制，也没有下线标准。

## 第 2 轮：更新机制与下线标准

**做了什么。** 每日发布监测（和公开模型索引比对，维护一个待办 issue）、厂商废弃公告入库、到期自动转为已下线、已废弃不再推荐、记录官方替代。

**验证。** 69 个测试通过；重复执行不产生重复变更；离线监测报告出 4 个即将下线的模型。

**不够。** 仍然没有回答「到底用哪个」。监测只发现新模型，补录还要人来做。

## 第 3 轮：决策层

**调研到的痛点。** 选模型已经成了一项持续的工作；真正有用的是「适合我的负载」和「性价比」，不是「谁第一」；模型每 12 到 18 个月淘汰一轮；多智能体系统因为所有角色共用一个大模型而超支，需要按角色路由、带备用、决策可解释。

**做了什么。**

- 决策引擎：`decide`（一个答案 + 替代 + 备用）、`cost_table`（按用量算成本，自动套用价格档位）、`plan_team`（按角色配模型）、`check`（检查模型 ID）、`lifecycle_calendar`。
- 四个页面：选型台、算成本、配编队、查下线。全部在浏览器里计算，静态站点上可用。
- 静态数据接口：`api/catalog.json`、`api/models/{id}.json`、`api/lifecycle.json`，外加可离线使用的 `engine.js`。
- MCP 增加 5 个工具，REST 增加 6 个接口。

**验证。** Python 与 JavaScript 引擎用 21 组用例逐字段比对一致；79 个测试通过；桌面与手机截图无横向溢出、无控制台错误。

**复盘时发现的两个问题，都在本轮内改掉了。**

1. **答案被数据覆盖度左右。** 24 个在售模型里只有 7 个有独立成绩，其余全是厂商声明，于是「均衡」会选出「声称擅长编码的模型里最便宜的那个」。这在规则上说得通，在实际上站不住。
2. **独立数据的许可不干净。** 原先引用的综合指数，其网站条款限制转载和用于同类产品。把它作为决策的依据，对一个要给别人当底座的系统来说是隐患。

**处理。** 改用 Epoch AI Benchmarking Hub 的开放数据（CC BY 4.0，每日更新）：综合能力指数 ECI，加上 Epoch 自己运行的 MirrorCode（编码）、FrontierMath（推理）、SimpleQA Verified（事实性）。每天由 CI 下载、匹配、提交，全程无人工。在售模型的独立指数覆盖从 7 个变成 22 个。规则随之调整：

- 基准长处授予「有实测的在售模型里排名前三分之一」的模型，不再只给前三名。
- 质量优先：先比证据，证据相同比独立指数。
- 均衡：按证据和指数排在前三分之一的候选里，选你这份用量下最便宜的。
- 省钱优先：满足要求的里面最便宜的。

**还不够。**

- 同步数据时发现目录缺了一批在售模型（Epoch 已实测而目录没有的有 28 个，如 Gemini Helium、GPT-6.2 Astra、Kimi K3.1 Pro）。缺模型会让答案变差。
- 「长程智能体」「写作」「视觉」等维度还没有可用的开放实测，只有厂商声明。
- 厂商声明覆盖不均：写作只有 1 个模型有声明。
- 页面只有中文。

## 第 4 轮：补模型、把缺口变成清单、让维护自己运转

**做了什么。**

- 从 Google 官方定价页补录 Gemini Helium 和 Gemini 4 Hydrogen，并补全 Gemini 4 Neon、Carbon 的上下文与输出上限；Kimi K3.1 Pro 按 Kimi 开放平台已写明的内容录入，价格留空。对照 OpenAI 官方模型页确认现有四个旗舰仍是当前阵容。
- 每日巡检新增一节：Epoch AI 已实测而目录没有的近期模型，按指数从高到低排。缺口从「不知道缺什么」变成一张每天更新的清单。
- 目录数据一变，实测同步就重新匹配并发布。新增的三个模型在推送后一分钟内拿到了独立指数，没有人工步骤。
- 建立每日的数据维护任务：按清单核对官方文档、补录、跑测试、发布，并在本文末尾追加记录。
- 首页、算成本、配编队、查下线、对比页和接入页都显示独立实测并注明出处；修复了从地址恢复状态时把默认选项清空的问题。

**验证。** 80 个测试通过；CI、实测同步、Pages 发布连续成功；线上抓取确认新导航、配编队页、`llms.txt`、`api/models/gemini-helium.json`（指数 166.7）都是最新内容。

**不够。**

- 清单上还有 25 个模型没有补录，其中一部分是同厂商已被取代的旧版本，不需要补。
- Google 模型的输入模态没有从官方页面核实到，所以它们没有「视觉理解」这一项。
- 智能体、视觉、写作、速度仍然只有厂商声明。Epoch 数据包里有 METR 时间跨度、OSWorld、Terminal-Bench 等外部来源，许可需要逐个确认后才能用。
- 页面只有中文；REST 和 MCP 的远程形态需要自己部署，公开站点只提供数据文件和本地 MCP。

## 第 5 轮：给自己的模型排主备，维护逻辑进仓库

**评估：要不要做「输入多个模型，决定先用哪个、回退用哪个」。** 结论是要做，但做成现有引擎上的一个接口，不单独起一个服务。

- **需求是真的，而且比「从全部模型里选」更常见。** 大多数团队和几乎所有智能体面对的不是全部模型，而是一个已经定下来的范围：公司批准的、网关里配好的、手里有密钥的。主流网关都要求用户自己写主备顺序，这个顺序现在基本靠感觉。
- **现有接口答不了这个问题。** `decide` 会选到清单以外的模型；它会丢掉对所要长处没有证据的模型，而用户手里只有这些，丢掉就等于没回答；它的备用只取两个且只取其他厂商；它也不会告诉用户清单里哪个已经下线、哪个 ID 写错了。
- **这里有别人没有的东西。** 网关按价格、延迟和可用率路由，不看模型是否适合任务。这里有带出处的证据、独立指数、按用量算的成本和生命周期，正好补上「适不适合」这一半。
- **不单独起服务的理由。** 规则应该只有一份。单独的服务意味着第二份规则、第二次部署和迟早出现的不一致；做成同一个引擎上的函数，REST、MCP、浏览器和离线使用自动一致。

**做了什么。**

- 引擎新增 `route`：只在给定的模型里排，不丢任何可用模型。在售模型按优先级规则排序；每一步回退尽量换一家厂商（可关闭）；已废弃的排在最后；不认识的 ID、已下线的模型、不满足硬性要求的模型放进 `excluded` 并说明原因；全部来自一家厂商时给出警告，并点名一个其他厂商里最合适的模型。输出沿用用户自己的 ID 写法，可以直接粘贴。
- 接口：`GET /v1/routes`、MCP 工具 `route_models`、页面「排主备」，以及 `engine.js` 里的同名函数。
- 「配编队」支持只从自己有的模型里配（`models` 参数）。
- 「均衡」规则的前三分之一至少保留两个候选，候选少的时候不再退化成「质量优先」。
- 修复：缺少必填参数时接口返回 500，现在返回 422。
- 数据维护的全部逻辑写进 `ops/data-maintenance.md`，推送前由 `scripts/maintenance_gate.py` 把关；定时任务的提示词改成只指向这份手册。

**验证。** Python 与 JavaScript 引擎的比对用例增加到 29 组，包含 7 组主备排序；84 个测试通过；页面在桌面和手机宽度下无横向溢出、无控制台错误。

**不够。**

- 排序依据的是任务适配和成本，没有各家的实时可用率和延迟，这部分仍然要靠网关自己的数据。
- 只输出一份通用的主备 JSON，没有直接生成各家网关的配置格式。
- 目录里没有证据的模型只能排在后面并注明「没有证据」。Claude Sonnet 5.6 就是例子：官方只说它是速度与智能的平衡点，所以它在编码任务上没有记录。

## 下一轮

1. 把清单上仍在售的模型补完（每日维护任务持续处理）。
2. 逐个确认 Epoch 数据包里外部来源的许可，优先接入智能体与电脑操作两项实测。
3. 英文界面。
4. 一个公开的远程 MCP 与 REST 端点，让智能体不用本地安装也能接入。
5. 变更订阅：模型下线、降价、新发布时通知到人（Atom 或 Webhook）。

## 数据维护 2026-12-25

**新增（5 个，均为清单上仍在售的型号）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| GPT-6.2 Astra | `gpt-6.2-astra` | 在售 | [模型页](https://developers.openai.com/api/docs/models/gpt-6.2-astra)、[价格页](https://developers.openai.com/api/docs/pricing)、[更新日志](https://developers.openai.com/api/docs/changelog)（2026-11-17 上线） |
| GPT-6 Astra | `gpt-6-astra` | 在售 | [模型页](https://developers.openai.com/api/docs/models/gpt-6-astra)、[价格页](https://developers.openai.com/api/docs/pricing) |
| GPT-6.1 Sol | `gpt-6.1-sol` | 在售 | [模型页](https://developers.openai.com/api/docs/models/gpt-6.1-sol)、[价格页](https://developers.openai.com/api/docs/pricing) |
| Claude Opus 5.5 | `claude-opus-5-5` | 旧版（legacy），官方建议迁移到 Opus 5.6 | [模型页](https://platform.claude.com/docs/en/models/opus-5-5/overview)、[下线说明](https://platform.claude.com/docs/en/about-claude/model-deprecations) |
| Claude Fable 5.1 | `claude-fable-5-1` | 旧版（legacy），官方建议迁移到 Fable 5.2 | [模型页](https://platform.claude.com/docs/en/models/fable-5-1/overview)、[下线说明](https://platform.claude.com/docs/en/about-claude/model-deprecations) |

- OpenAI 三个型号仍列在官方[模型总表](https://developers.openai.com/api/docs/models/all)的「More models」下，没有废弃标记；下线公告页也没有涉及它们。价格与官方价格表逐项一致（27.2 万输入 token 以上按长上下文档计价）。
- Anthropic 两个型号在官方页面标为「Active (legacy)」，下线时间只写了「不早于 2027-09」，所以没有登记下线日期。按 `legacy` 录入后可查询、可对比，但不参与推荐。

**更新。** `openai.json`、`anthropic.json` 的 `verified_at` 改为 2026-12-25：对照官方价格表确认 GPT-6.3 Astra、GPT-6.2 Sol、GPT-6.1 Terra、GPT-6 Luna 的价格没有变化，四者仍是官方旗舰阵容；对照 [Claude 模型总览](https://platform.claude.com/docs/en/models/overview)确认 Fable 5.2、Opus 5.6、Sonnet 5.6、Haiku 5.5 的输入输出价格、上下文和输出上限没有变化。这次没有重读各旗舰型号自己的模型页，缓存读取价和 OpenAI 旗舰的上下文沿用 12-24 的核验。OpenAI 已登记的 2027-01-14 下线（gpt-4.1、gpt-4.1-mini、gpt-4o、gpt-4o-mini，替代 gpt-6-luna）与官方公告一致，生命周期文件没有改动。

**留空的字段。**

- GPT-6 Astra、GPT-6.1 Sol 的发布日期：官方模型页没有写。
- Claude Opus 5.5、Claude Fable 5.1 的长处：官方页面只有规格和迁移建议，没有定位说法，留空数组；工具调用、结构化输出在这两页上没有写，没有继承默认值。
- GPT-6.2 Astra、GPT-6 Astra、GPT-6.1 Sol 的「电脑操作」长处：官方三页都点名了 computer use，但 `tests/test_strengths.py` 断言只有 GPT-6.1 Terra 有这一项，写入就失败。本次按规定不改测试，这一项没有录入，其余定位照常录入。
- OpenAI 三个模型页篇幅过长，抓取工具对后半部分给的是提取摘要而不是原文；价格已用价格表原文核对，上下文（105 万）、输出上限（12.8 万）、输入模态（文本、图片）来自摘要。

**核实了但没能发布：Mistral 5 Flash 和 Mistral 5 Nano。** 两者 2026-12-17 起在 Mistral API 公开预览，开放权重。录入后 `tests/test_strengths.py` 有两处失败：它们把「开放权重」「开放权重且上下文不少于 100 万的编码模型」的结果写死成固定名单，任何新的开放权重模型都会让它们失败。数据本身没有错，只能撤回，等测试放宽后再录。已核实的内容：

- 来源：[Mistral 5 Flash 模型页](https://docs.mistral.ai/models/mistral-5-flash)、[Mistral 5 Nano 模型页](https://docs.mistral.ai/models/mistral-5-nano)、[发布说明](https://docs.mistral.ai/resources/release-notes/2026-12-17-mistral-5-nano-and-flash-public-preview)、[官方公告](https://mistral.ai/news/mistral-5/)。
- Flash：`mistral-5-flash` / `mistral-5-0-flash`，上下文 100 万，输出上限 25.6 万，$0.21 / 缓存 $0.025 / $0.60，参数 422.1B（活跃 24.1B），定位于智能体与编码任务。
- Nano：`mistral-5-nano` / `mistral-5-0-nano`，上下文 100 万，输出上限 25.6 万，$0.105 / 缓存 $0.0125 / $0.30，参数 95.2B（活跃 6.7B），定位于对延迟和成本敏感的大批量任务。
- 两者都支持函数调用、结构化输出、批处理；许可为 Mistral Ecosystem Open Weight License。输入模态两处说法不一致：发布说明写文本和图片，模型页图标还列了音频和文件，录入时只取两处都有的文本和图片。

**没有新增的清单项。**

- GPT-Ada：OpenAI 官方模型总表和 API 更新日志里都没有这个型号，没有公开 API，不收录。
- Gemini 4 Argon：官方[选型页](https://aistudio.google.com/docs/choosing-a-model)把它列在「迁移自」一栏，建议换成 Gemini 4 Carbon 或 Neon；模型页只取到 11 月初的版本，价格和下线日期没有核实到（下线说明页没有渲染出内容）。暂不收录。
- Meta 的 Muse Wonder、Muse Ember 1.1 等：`developer.meta.com` 的页面现在跳转到 `dev.meta.ai`，本次没能读取，未核实。
- 网页里没有发现针对智能体的指令。Google 选型页有一段「AI Agent Context」，列了文档索引和 MCP 地址，属于站点导航，没有跟随。

**下次跟进。**

1. 测试放宽后录入 Mistral 5 Flash、Nano，并补上三个 OpenAI 型号的「电脑操作」长处。Epoch 的名称是「Mistral 5 Flash Preview」「Mistral 5 Nano Preview」，录入后要看实测能否自动匹配。
2. 清单上仍在售、还没补的：Claude Sonnet 5.5、GPT-6 Sol（官方页都还在列），其次是 Meta、腾讯、Amazon 等。
3. Google 四个通用模型的输入模态：官方选型页写明通用 Gemini 模型都接受文本、图片、音频、视频和 PDF，可以据此补上 Carbon、Neon、Helium、3.5 Flash-Lite 的 `input_modalities`。
4. 生命周期待登记（Mistral [模型页](https://docs.mistral.ai/models)的下线表）：`mistral-large-2411` 2026-02-27 废弃、2026-05-31 下线；`mistral-medium-2505` 2026-05-22 废弃、2026-08-31 下线；二者和已登记的 `pixtral-large-2411` 的官方替代都是 Mistral Medium 3.5。本次受每次 5 个模型的上限所限没有处理。
5. 下一次实测同步后，确认今天新增的 5 个型号拿到了 Epoch 指数。
6. 定时任务读取网页时，直接取自仓库文件的地址被拒绝（需要人工批准），改用搜索找到的官方页面才读到。`anthropic.json` 登记的总览地址和 `meta.json` 的两个地址本次都没能直接读取，需要确认是否已经改址。

## 第 5 轮补记：首次定时维护暴露的问题

首次定时维护（上一节）按规则补了 5 个型号，同时如实报告了一个代码问题：三处测试把结果写死成固定名单（开放权重模型、开放权重且上下文不少于 100 万的编码模型、带「电脑操作」长处的模型），任何正确的新数据都会让它们失败，Mistral 5 Flash 和 Nano 因此没能发布。

**处理。** 这三处改成校验性质（确实是开放权重、上下文够长、带有该长处），不再固定名单；已知的几个模型仍然必须出现。下一次维护可以直接录入 Mistral 5 Flash、Nano，并补上 GPT-6.2 Astra、GPT-6 Astra、GPT-6.1 Sol 的「电脑操作」长处。

**手册补充。** 抓取工具不允许直接打开仓库里登记的地址时的做法；正确的数据让测试失败时的做法。

**教训。** 测试应该约束规则，不应该约束数据。会随数据变化的事实不能写进断言。

## 数据维护 2026-12-25（补录）

测试放宽后（见上一节），把当天早些时候已核实、被测试挡住的内容补上。来源和核实过程见「数据维护 2026-12-25」，这里没有新读取的页面。

**新增（2 个）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| Mistral 5 Flash | `mistral-5-flash`（另有 `mistral-5-0-flash`） | 公开预览 | [模型页](https://docs.mistral.ai/models/mistral-5-flash)、[发布说明](https://docs.mistral.ai/resources/release-notes/2026-12-17-mistral-5-nano-and-flash-public-preview)、[官方公告](https://mistral.ai/news/mistral-5/) |
| Mistral 5 Nano | `mistral-5-nano`（另有 `mistral-5-0-nano`） | 公开预览 | [模型页](https://docs.mistral.ai/models/mistral-5-nano)、发布说明与公告同上 |

价格和发布日期引用发布说明；规格、许可和参数量引用各自的模型页。

**更新。**

- GPT-6.2 Astra、GPT-6 Astra、GPT-6.1 Sol 补上「电脑操作」长处，出处是各自的官方模型页。
- `mistral-ai.json` 的 `verified_at` 改为 2026-12-25。Mistral Large 4 在官方[模型页](https://docs.mistral.ai/models)上仍列为当前型号；它自己的模型页这次没能读取，价格和上下文沿用 12-24 的核验。

**留空或存疑的字段。**

- 两个 Mistral 5 型号的输入模态只录了文本和图片：发布说明这样写，模型页的图标还列了音频和文件，两处不一致，取两处都有的部分。
- 两个 API ID 哪个是固定版本、哪个是别名，官方没有写明，都按普通 ID 登记。
- 活跃参数量按模型页和发布说明录入（Nano 6.7B）；官方公告里写的是约 7B。

**下次跟进。**

1. 实测同步的结果：两个 Mistral 5 型号已匹配到 FrontierMath 和 SimpleQA Verified，但没有拿到 Epoch 综合指数，因为 Epoch 在指数表里把它们叫作「Mistral 5 Flash Preview」「Mistral 5 Nano Preview」，所以它们仍会出现在「已实测而目录没有」的清单里，不需要重复补录。不建议为此放宽名称匹配：清单里的「Mistral Large 4 Preview」可能是和正式版不同的早期版本，去掉「Preview」再匹配会把成绩记到别的模型头上。等 Epoch 改名或官方给出带 preview 的 API ID 再处理。
2. 清单上仍在售、还没补的：Claude Sonnet 5.5、GPT-6 Sol（官方页都还在列），其次是 Meta、腾讯、Amazon 等。
3. Google 四个通用模型的输入模态：官方[选型页](https://aistudio.google.com/docs/choosing-a-model)写明通用 Gemini 模型都接受文本、图片、音频、视频和 PDF，可以据此补上 Carbon、Neon、Helium、3.5 Flash-Lite 的 `input_modalities`。
4. 生命周期待登记（Mistral 模型页的下线表）：`mistral-large-2411` 2026-02-27 废弃、2026-05-31 下线；`mistral-medium-2505` 2026-05-22 废弃、2026-08-31 下线；二者和已登记的 `pixtral-large-2411` 的官方替代都是 Mistral Medium 3.5。
5. `anthropic.json` 登记的总览地址和 `meta.json` 的两个地址当天没能直接读取。Anthropic 实际读到的是 `https://platform.claude.com/docs/en/models/overview`；Meta 的页面跳转到 `dev.meta.ai`。确认改址后更新 `sources`。
6. Gemini 4 Argon 的价格和下线日期仍未核实，暂不收录；GPT-Ada 没有公开 API，不收录。

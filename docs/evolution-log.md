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

## 第 6 轮：先调研，再把答案送到用的地方

**起因。** 前五轮把「选、算、配、排、换」五个决定做成了页面和接口。这一轮先停下来调研：真实的痛点里还有哪些没接住，哪些事别人已经做得很好、不该重复做。四个方向并行调研，结论和取舍记在 [`docs/research/2026-12-gap-analysis.md`](research/2026-12-gap-analysis.md)。

**调研得到的三个判断。**

1. 运行时的事不做。按请求实时路由、故障切换、实时延迟，网关已经做得很好，实时数据的条款也不允许转载。本项目的位置在它们上游：告诉人和智能体「该怎么配」，并把结论写成它们能直接读的配置。
2. 答案要送到用的地方。排好的主备顺序停在网页上，用户还得自己翻译成各家网关的写法；模型快下线了，用户要自己去查替代型号贵多少。差的是最后一步。
3. 智能体不会主动来查。编码智能体凭记忆写出已下线的模型 ID，CI 照样通过。要让它一条命令就能查，并且有文件告诉它什么时候该查。

**做了什么。**

| 功能 | 解决的问题 | 在哪里 |
| --- | --- | --- |
| 网关配置导出 | 主备顺序直接变成 LiteLLM、OpenRouter、Vercel AI SDK、Portkey、LangChain、Pydantic AI 的配置；按惯例拼出来的模型 ID 会点名 | 排主备和配编队页面、`/v1/routes?export=`、`route_models`、命令行 `--export` |
| 迁移说明 | 换到替代型号后，单价、月成本、上下文和输出上限、输入类型、接口能力、有证据的长处各变了什么 | 查下线页面、将下线模型的画像页、`/v1/check`、`check_model`、命令行 `check` |
| 价格台阶提醒 | 单次输入踩到或接近分档阈值、涨价日期临近、高峰时段更贵 | 算成本和选型页面、`/v1/costs`、`estimate_cost` |
| 一句话任务和月预算 | 不用自己把任务翻译成长处；超出预算的候选直接排除并说明 | 选型和排主备页面、`task` 与 `max_monthly_usd` 参数、命令行 `--task` `--budget` |
| 变更记录 | 每次构建和已发布的目录比对，记下新增、移除、状态、下线日期、替代、价格、上下文的变化 | 变更页、`api/changes.json`、`feed.xml` |
| Node 命令行和 MCP | 一条 `npx` 命令，不需要 Python，也不需要我们托管服务；和网页用同一份引擎文件 | `bin/`、`package.json` |
| 过期 ID 扫描 | 找出仓库里已废弃或已下线的模型 ID，可以作为 GitHub Action 让检查失败 | `llm-hub scan`、`action.yml` |
| 智能体技能文件 | 告诉编码智能体什么时候该来查、怎么查 | `skills/llm-hub/SKILL.md` |
| 英文界面 | 全部页面在 `/en` 下有英文版，两种语言互相标注 | `i18n.py`、`static/texts.js` |
| 站点地图 | 每个页面和它的另一种语言成对列出 | `sitemap.xml`、`robots.txt` |

**独立实测的扩展。** 逐个核查了 Epoch 数据包里外部来源的许可。接入了 Furniture Assembly（视觉理解，覆盖 24 个模型）和 METR 任务时长（长程智能体）。METR 自 2026 年 9 月停更，只覆盖到旧模型，对当前选型没有帮助，页面上如实标注。Terminal-Bench、OSWorld、写作和长上下文类基准的成绩都没有明确的再分发许可，没有接入。结论是：智能体、电脑操作、写作、长上下文、速度这几个维度，目前没有既公开、许可又干净、还覆盖当前模型的独立实测，继续只显示厂商声明。

**复盘中发现并修正的问题。**

1. **迁移说明上线时比不了价格。** 目录里 15 个已废弃或已下线的模型没有一个有价格，所以「换过去贵了多少」这一行从来不会出现，而这正是调研里最痛的点。处理：下线公告文件可以带上厂商定价页仍在公布的价格（单独的来源和核对日期，只补空缺，不覆盖精选画像），并补上了四个将于 2027-01-14 下线的 OpenAI 型号的价格。维护手册加了对应规则。
2. **没有官方替代时，拿去比较的对象不对。** Claude 3.7 Sonnet 的官方替代不在目录里，系统就拿整个目录里的首选（另一家厂商的模型）来比。真实的迁移大多发生在同一家厂商内。规则改为：先用官方替代；没有就用同一厂商里按同样长处选出的当前型号；再没有才用整个目录的首选。说明里写明比较对象是怎么选的。
3. **分支合并时，两条开发线各自重写了历史。** 主线做过变基，平行分支的合并基点因此落到更早的提交，产生了大量假冲突。处理办法是先把平行分支变基到主线上对应的提交再合并。教训：有平行分支在跑的时候，主线不要变基。
4. **测试又一次把数据写死。** 一处接口测试断言 GPT-4.1 没有价格，补上价格后失败。改成校验性质。这是第二次出现，说明「约束规则、不约束数据」需要在评审时主动检查。
5. **阈值的写法。** 分档数据写的是「272,001 起」，提醒里照搬就成了「超过 272,001」。改为显示它上面的那个整数。

**这一轮没有做的。**

- 别名和重定向历史、渠道与地域可用性：需要新的数据来源，先把已有数据用足。
- LMArena 的开放数据集（CC BY 4.0，人工偏好评分）：可以补上视觉、联网检索等维度，但它是偏好而不是任务正确率，需要单独标注，留到下一轮。
- 请求参数的破坏性变更：没有可靠的结构化来源，迁移说明里明确写着不覆盖这一项。
- 官方 MCP 目录登记和第三方目录收录：需要以仓库所有者的身份发布，留给所有者决定。

**下一轮的方向。** 一是接入 LMArena 数据集并单独标注为「偏好评分」；二是把别名历史做进查下线，回答「这个旧名字现在指向谁」；三是给迁移说明补上厂商迁移文档的链接。

## 第 7 轮：把上一轮留下的缺口补上

上一轮复盘列了三个下一步，加上当时没验证和没做完的，这一轮逐个处理。

**做了什么。**

| 项目 | 上一轮的状态 | 现在 |
| --- | --- | --- |
| 长程智能体、联网检索没有独立证据 | 只有厂商声明 | 接入 Arena 的开放排行榜数据集（CC BY 4.0）：智能体指数、Search Arena、Vision Arena、WebDev Arena。首次同步匹配到 30、11、41、32 个目录模型 |
| 命令行默认下载线上目录没有实测 | 开发环境访问不了线上站点 | 新增「Live smoke test」工作流：每次部署后和每天一次，从 GitHub 直接运行 `npx` 命令读线上目录，并检查线上的数据文件、MCP 工具列表。已通过 |
| 只会取网页、不能运行代码的智能体用不了决策 | 需要自己运行引擎 | 构建时算好答案：`api/check/<id>.json`、`api/decide/<长处>.json`、`api/team.json`，中英文都在文件里 |
| 「这个旧名字现在指向谁」 | 没做 | 查下线会说明输入的是别名还是按名称匹配到的；别名会提醒厂商可能改指向 |
| 迁移说明不覆盖参数差异 | 只写了一句提醒 | 附上该厂商下线与迁移公告页的链接 |
| 中文页面在手机上横向溢出 | 只修了英文 | 查下线、接入两页的宽表格改为在表格内部滚动，两种语言一致 |

**关于 Arena 数据的取舍。** 它不是任务正确率：聊天类榜单是盲测对比投票，智能体指数是从 Arena 网站上真实会话估算的。把它和任务实测混在一起会误导人，所以：

- 每个基准标明 `method`：`task`、`preference` 或 `usage`；
- 由偏好或使用数据得出的长处，说明里直接写「这是盲测偏好投票的评分，不是任务正确率」；
- 同一个模型在同一维度上两种证据都有时，长处引用任务实测；
- 只取 `overall` 类别最新一次发布，榜单里的细分类别（智能体的 code、work，视觉的 ocr、diagram 等）这一轮没有用。

Arena 网站的条款不允许抓取，只读它在 Hugging Face 上按 CC BY 4.0 发布的数据集。智能体指数对应数据集里的 `agent_capability` 子集，这个对应关系来自子集名称和数值范围，官方文章没有明说。

**复盘中发现并修正的问题。**

1. **查下线接口对「旧版」状态的模型会报错。** 这类模型的结论没有对应的文字，页面上有兜底，接口和 MCP 没有。补上了「旧版」「已公布」两种结论的文字，并加了一条测试：目录里每个模型能得到的结论都必须有文字。
2. **官方替代型号本身已是旧版。** 补录 Claude Sonnet 5.5 之后，Claude 3.7 Sonnet 的迁移说明指向一个厂商已经建议迁走的型号。说明里加了一行提醒。
3. **测试第三次把数据写死。** 一处断言「Claude 3.7 Sonnet 的替代型号不在目录里」，补录后失败。改成性质校验。
4. **冒烟测试自己的错误。** 用「找到就停」的搜索接在下载后面，会让下载报「写入失败」。改为先存后查。

**数据维护（手工，2 个模型）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | 旧版（官方建议迁移到 Claude Sonnet 5.6，下线不早于 2027-09-28） | [模型页](https://platform.claude.com/docs/en/models/sonnet-5-5/overview) |
| GPT-6 Sol | `gpt-6-sol` | 在售（官方页面指出更新的 Sol 是 GPT-6.1 Sol） | [模型页](https://developers.openai.com/api/docs/models/gpt-6-sol) |

- Claude Sonnet 5.5：上下文 100 万、最大输出 12.8 万、每百万 tokens 输入 $2、缓存读取 $0.10、输出 $10，输入为文本和图片。模型页列出的能力只有批处理和提示缓存，工具调用没有列出，所以没有登记。官方页面现在不给它定位说明，长处留空。
- GPT-6 Sol：上下文 105 万、最大输出 12.8 万，输入 $2、缓存输入 $0.20、输出 $10；单次输入超过 27.2 万 tokens 时输入和缓存 2 倍、输出 1.5 倍。官方说它面向复杂编码和智能体工作流，据此登记两条长处。发布日期官方页面没有写，留空。
- 读到的 OpenAI 页面是 12 月 16 日的存档副本。

**没有做的。**

- 模型别名被厂商改指向的历史：没有可靠的结构化来源，只做了「这是别名」的提醒。
- 渠道与地域可用性、Arena 的细分类别、请求参数差异的结构化数据。
- 官方 MCP 目录登记和第三方目录收录：需要仓库所有者的身份。

## 第 8 轮：先补覆盖，再准备找用户

第 7 轮之后的评估结论是：工程完成度够了，缺的是覆盖面和真实用户，继续加功能的边际价值最低。这一轮按这个顺序做。

### 一、模型覆盖

四条线并行，按厂商分工，各自只读官方页面、只改自己厂商的数据文件，汇总后统一复核和测试。

| | 之前 | 现在 |
| --- | --- | --- |
| 在售模型（可用或预览） | 33 | 82 |
| 厂商 | 11 | 17 |
| 有价格的在售模型 | 30 | 69 |
| 精选数据文件里的模型 | 36 | 94 |

新增的厂商：Amazon、Cohere、Perplexity、腾讯、Thinking Machines、Reflection AI。新增的型号分三类：

- **独立榜单已经在测、目录里没有的**：Muse Wonder、Muse Ember、Amazon Ergo、腾讯 Hy4、MiniMax M4、Inkling 2、Beam 1.0 等。
- **厂商仍在售的上一代**：GPT-5.6、5.5、5.4 系列，Grok 4.6、4.5、4.20，Gemini 3.x，Mistral Small 4 和 Ministral 3，GLM-5.3 等。价格更低，是省钱优先时的真实候选。
- **厂商标为旧版的**：Claude Fable 5、Opus 5、Opus 4.8、Sonnet 5、Sonnet 4.6、Haiku 4.5。不参与推荐，但「查下线」能回答它们的状态。

没有收录的和原因：GPT-Ada（只对少数公司开放，没有公开的 API ID）、Kimi K3.2 Flash（官方说明尚未在开放平台上线）、Magistral（页面没有给出 API ID）、Sonar Pro 等（当前页面没有规格和价格）。

**这一批数据的已知弱点。**

- 价格缺失：Amazon Nova 四个型号、Command A+、Command A Reasoning、Beam 1.0。没有价格的模型不参与比价。
- 有几页读到的是存档副本而不是当天的页面，最旧的是 10 月下旬；涉及 MiniMax 的部分接口文档、GLM-5.3-Flash 的模型卡、Cohere 的定价页。
- Nova Pro 的模型卡没有工具调用这一行，所以没有登记；它在 2025 年的旧记录里是有的。
- Perplexity 只收了一个型号，联网检索这条长处只依据官方文档里的一句话。
- 厂商页面与已有记录不一致、但这一轮没有改的：MiniMax M3 被定价页列为旧版；GLM-5.4 的官方价格是每百万 tokens 输入 8 元、输出 28 元，目录里没有价格；Qwen4-Max 的发布日期、图片和视频输入没有登记；Claude Opus 4.5、Mistral Large 3、Mistral Medium 3.5、Codestral 25.08 有新的下线公告。这些留给下一次数据维护。

**为了让榜单数据对得上名字**，匹配规则加了两条：处于预览状态的模型，榜单上写成「某某 Preview」的也算它；榜单名字末尾带目录里没有的快照日期（「Model 1017」）时，只落到没有标日期的记录上。Epoch 能力指数匹配到的目录模型从 59 个增加到 61 个。Arena 榜单上排名靠前而目录没有的名字，会进入每日巡检清单。

### 二、找到第一批用户的准备

能在产品里做的都做了，需要用仓库所有者身份的留在 [`docs/launch/README.md`](launch/README.md)。

- **每个答案下面有一个反馈入口**：点开就是填好当前页面地址的 Issue 表单。这是验证「答案对不对」的唯一真实渠道。
- **首页给了四个可以直接点的例子**，第一次来的人不用先想怎么描述任务。
- **一句话任务的识别改为按词匹配**：英文关键词必须是一个词的开头，短词必须是整个词。之前「report」会被识别成代码工程（因为里面有 repo），「invoices」会被识别成音视频（因为里面有 voice）。服务端原先有一份独立的子串匹配实现，现在和页面、命令行用同一条规则。
- **分享时有预览图**（Open Graph），中英文各一张。
- **发布材料**：四类目标人群和各自的入口，Show HN、Reddit、V2EX、短帖的草稿，可登记的目录，以及怎么从 GitHub 流量里看有没有人用。草稿里只写能当场验证的事实。

### 复盘

1. **测试第四次被数据卡住，这次是一批。** 厂商数量写死为 25、用 Cohere 当「只有过期记录的厂商」的例子、依赖默认分页大小刚好装得下几个指名的模型。全部改为性质校验：数量只设下限，过期记录现找一条，结果按性质检查。评审时已经把这条写进 `AGENTS.md`，但旧测试没有一次清完，这次清了。
2. **新厂商的图标会被内容安全策略拦住。** 没有本地图标的厂商原先回退到它官网的 favicon，而策略只允许名单里的域名。改为只对名单里的域名回退，其余显示厂商名首字。
3. **并行改数据时测试互相干扰。** 几条线共用一个测试数据库，同时跑会报只读或缺表。这次用一个干净的副本做验证；以后并行任务应当各自在副本里跑测试。
4. **仓库的描述、网址和话题没能设置。** 这些属于仓库设置，执行环境不允许修改，写进了发布材料让所有者自己填。

### 还没有做的

- 用户：没有任何人用过，上面的准备只是把入口和材料备好。
- 字节豆包、百度文心、Microsoft MAI 还没有收录。
- 上面列出的几处「官方页面与已有记录不一致」还没有改。

## 数据维护 2026-12-26

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常）和 12-25 的巡检 Issue #1（新模型线索）。本次执行环境不允许访问 `openrouter.ai`，本地清单的「新模型」一节是空的。

**新增（5 个）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| Qwen3.8-Max | `qwen3.8-max` | 在售 | [模型页](https://help.aliyun.com/zh/model-studio/qwen3-8-max)、[百炼模型价格](https://help.aliyun.com/zh/model-studio/model-pricing) |
| Claude Opus 4.7 | `claude-opus-4-7` | 旧版（legacy），官方建议迁移到 Opus 5.6 | [模型页](https://platform.claude.com/docs/en/models/opus-4-7/overview)、[下线说明](https://platform.claude.com/docs/en/about-claude/model-deprecations) |
| Claude Opus 4.6 | `claude-opus-4-6` | 旧版（legacy），官方建议迁移到 Opus 5.6 | [模型页](https://platform.claude.com/docs/en/models/opus-4-6/overview)、下线说明同上 |
| Claude Opus 4.5 | `claude-opus-4-5-20251101`（别名 `claude-opus-4-5`） | 已废弃，2027-01-22 下线，官方替代 Opus 5.6 | [模型页](https://platform.claude.com/docs/en/models/opus-4-5/overview)、下线说明同上 |
| GPT-5.2 | `gpt-5.2`（快照 `gpt-5.2-2025-12-11`） | 在售（官方称「上一代旗舰」，建议新项目用 GPT-6.3 Astra） | [模型页](https://developers.openai.com/api/docs/models/gpt-5.2)、[价格表](https://developers.openai.com/api/docs/pricing.md)、[模型总表](https://developers.openai.com/api/docs/models/all) |

- Qwen3.8-Max：上下文 100 万、最大输出 131,072，输入为文本、图片、视频；北京地域每百万 tokens 输入 12 元、输出 36 元，100 万以内一档；模型页写的缓存命中价是 1.5 元。函数调用、结构化输出、批量推理、缓存在北京地域都标为支持。价格表上它和 Qwen4-Max 并列，没有「已被取代」之类的标注。长处按模型页「在编程与办公场景能力提升」登记了代码和知识工作两条。
- Claude Opus 4.7、4.6：上下文 100 万、最大输出 12.8 万，输入 $5、缓存读取 $0.50、输出 $25；发布日期分别是 2026-04-16 和 2026-02-05。两页都只有规格和迁移建议，长处留空；工具调用没有列在页面上，没有登记。
- Claude Opus 4.5：上下文 20 万、最大输出 6.4 万，价格同上；2025-11-24 发布，2026-11-23 废弃，2027-01-22 下线。同一条公告也写进了 `lifecycle/anthropic.json`。录入后它出现在巡检的「临近下线」里（还有 26 天）。
- GPT-5.2：上下文 40 万、最大输出 12.8 万，输入为文本和图片；输入 $1.75、缓存输入 $0.175、输出 $14，价格表里没有长上下文档。长处按官方「面向复杂专业工作的上一代旗舰」登记了知识工作一条。

**更新。**

- `anthropic.json` 的 `verified_at` 改为 2026-12-26：当天读取的[模型总览](https://platform.claude.com/docs/en/about-claude/models/overview)上，目录里全部 Claude 型号的输入输出价格、上下文和输出上限与记录一致；下线说明页的状态表与记录一致（除 Opus 4.5 外都是 Active）。缓存读取价只核对了今天新增的三个。
- `alibaba.json` 的 `verified_at` 改为 2026-12-26：当天的百炼价格页上，qwen4-max（10 / 30 元）、qwen3.7-plus（2 / 8 元和 6 / 24 元两档）、qwen3.8-flash（0.8 / 2.7 元）、qwen4-35b-a3b（0.4 / 2.4 元）的北京地域价格与记录一致。价格页不印缓存单价，已有记录的缓存价没有重新核对。
- `lifecycle/anthropic.json`：新增 Opus 4.5 的公告，`verified_at` 改为 2026-12-26。已登记的 Claude 3.7 Sonnet、3.5 Haiku、3 Haiku 与官方状态表一致；Claude 3.5 Sonnet、3 Opus 已不在今天的状态表里，沿用原记录。
- `openai.json` 的 `verified_at` 保持 2026-12-25：今天读到的 OpenAI 页面都是存档副本（价格表 12-25、模型总表 12-24、GPT-5.2 模型页 12-20），没有比 12-25 更新的内容，所以不改日期。价格表副本里 gpt-5.4、gpt-5.4-mini、gpt-5.5、gpt-5.6-sol、gpt-6-luna、gpt-6.2-sol 的价格与记录一致。

**留空的字段。**

- Qwen3.8-Max 的发布日期、权重是否开放：官方两页都没有写。快照 `qwen3.8-max-0902` 没有登记，因为模型页上快照不支持批量推理，和主型号不一样。
- GPT-5.2 的发布日期：模型页没有写，快照名里的日期不当作发布日期。
- 三个 Claude 型号的长处、工具调用和结构化输出：各自的模型页没有写。

**本次的取舍。**

- 按清单顺序先处理实测缺口，再处理新模型线索和下线。实测缺口里核实得了的是 Qwen3.8-Max、Claude Opus 4.7 和 4.6、GPT-5.2 四个；新模型线索里没有可以收录的（见下）；第五个名额给了下线类里最紧的 Claude Opus 4.5。Mistral 两条已过期的下线公告留到下次。
- Claude Opus 4.5 不在原有目录里。它仍在官方页面上、还能调用 26 天，所以作为已废弃记录收录，用来回答「这个 ID 还能不能用、换成什么」；到期后自动转为已下线。
- Qwen3.8-Max 的缓存价：模型页同时印了「输入（缓存命中）1.5 元」和「显式缓存命中 1 元」，录入的是前者（隐式缓存，数字更高）。
- Anthropic 下线说明页把 Opus 4.7、4.6 写作 Active，模型页写作 Active (legacy)；沿用已有做法，按模型页记为旧版。
- `anthropic.json` 登记的总览地址今天可以直接读取，页面自己标注的规范地址是 `/docs/en/models/overview`，两个地址内容相同，不算改址，`sources` 没有改。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：读到的 Microsoft 官方页面里没有这个型号。[MAI Code 2 的发布文章](https://microsoft.ai/news/introducing-mai-code-2-and-mai-code-2-flash/)和模型卡写的是 Code 2 Flash 在 Foundry 限量预览、Code 2 只在 GitHub Copilot 里，没有 API ID 和价格；Azure 定价页没能读取。不收录。
- Gemini 3.7 Flash、Gemini 3.5 Flash：各自的模型页（[3.7](https://ai.google.dev/gemini-api/docs/models/gemini-3.7-flash)、[3.5](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash)）写明已废弃，请求会自动转到 3.8 Flash 和 3.6 Flash，官方模型总表也不再列出。按规则不收录。读到的是 11 月初的存档副本。
- Muse Wonder Full、Muse Spark（Meta）：`ai.developer.meta.com` 的模型页只取到旧副本，只列了 muse-spark-1.1 和 1.2；跳转到 `dev.meta.ai` 的页面和定价页没能读取。未核实。「Muse Spark」很可能只是榜单上的叫法，目录里已有 1.1、1.2、1.3。
- Kimi K3.2 Flash：[官方快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-2-flash-quickstart)仍写着「暂未上线 API 开放平台」，不收录。页面上已有的数字（`kimi-k3.2-flash`，上下文 100 万，输入 2 元、缓存命中 0.04 元、输出 8 元）等上线后再核对。
- GPT-5.1：官方模型总表把它列在 Deprecated 下，本次没有处理。GPT-Ada 仍不在官方模型总表里。
- 新模型线索：GPT-6.2 Sol Pro、GPT-6.2 Astra Pro、GPT-6.1 Terra Pro 不在官方模型总表里；GPT-6.2 Cyber、GPT-5.6 Cyber 列在「OpenAI Daybreak」下，访问条件没有核实；Claude Mythos 系列出现在 Anthropic 的状态表和价格表里，是否公开可用没有核实；Lyria 4、Nano Banana 3 是音乐和图片模型。都没有收录。
- Amazon-Web-Search-Agent、ERNIE 5.1、Gemini 3 Pro、Gemini 3.1 Pro、Gemini 3 Flash、Grok 4.20 Beta 1、Muse Glimmer 1.5 INT4、Mistral Large 4 Preview：本次没有查。后几个看起来是榜单名称和目录记录对不上，不是缺模型。

**抓取情况。**

- Google、OpenAI、Microsoft、Meta 的页面多数是存档副本，日期见上；Anthropic 四页、阿里云价格页、Kimi 快速开始页是当天读取。Kimi 的定价页是 11-05 的副本，价格表是空的，kimi-k3、kimi-k3.1-pro 没能复核。
- 网页里没有发现要求执行者做额外事情的指令。Kimi 文档页的开头有两句给程序读的站内导航提示（用站内搜索接口、先看 llms.txt），没有跟随。

**下次跟进。**

1. Mistral 的下线登记（`mistral-large-2411`、`mistral-medium-2505`，以及第 8 轮记下的 Mistral Large 3、Medium 3.5、Codestral 25.08），需要重新读 [模型生命周期页](https://docs.mistral.ai/inference/model-lifecycle)。
2. Anthropic 状态表里已下线、目录没有的型号（Claude Sonnet 4.5、Opus 4.1、Opus 4、Sonnet 4）不需要收录；Claude Sonnet 4.6 和 Opus 4.6 的最早下线日期是 2027-02，留意废弃公告。
3. Kimi K3.2 Flash 上线后收录；同时用当天的定价页复核 kimi-k3、kimi-k3.1-pro，并登记 K2 系列的下线（定价页副本写着计划 12 月底下线全部 K2 型号）。
4. Meta：取到当天的 `dev.meta.ai` 模型页和定价页后，核实 Muse Wonder Full 是否有独立的 API ID，并确认 `meta.json` 的 `sources` 地址。
5. 阿里云价格页上还有开放权重的 `qwen3.8-2.4t-a95b`（12 / 36 元）和 `qwen3.8-27b`（3 / 12 元），目录里没有；Qwen4-Max 的发布日期和输入模态仍未登记（它自己的模型页这次没有读）。
6. 第 8 轮留下的不一致仍未处理：MiniMax M3 被定价页列为旧版、GLM-5.4 的价格。
7. OpenAI 的 GPT-5.2 Pro（价格表：输入 $21、输出 $168）和已废弃的 GPT-5.1 还没有收录；下一次实测同步后，确认今天新增的 5 个型号匹配到了独立成绩。
8. 2027-01-14 下线的四个 OpenAI 型号已登记，官方模型总表仍把它们列为 Deprecated，到期自动转为已下线，不需要操作。

## 第 9 轮：数据收到后端，API 与 MCP 按年订阅

所有者的决定：页面上的查询继续免费，数据不再整份发给浏览器；程序和智能体走 API 和 MCP，按年订阅，订阅机制尽量简单。

### 做了什么

**页面查询改由后端计算。** 之前每个页面先下载整份目录（一个 JSON 文件），在浏览器里算。现在服务端渲染的页面带一个签名的短期令牌，表单内容发到 `/web/query`，后端用同一套规则计算，返回结果和这次答案要展示的模型记录：选型最多 8 个，对比最多 4 个，比价表只带名称、ID 和价格档位。`/web/…` 只回答本站页面（令牌、同源、按访问者限流），不是 API。

**两种形态共用一份页面脚本。** `desk.js` 里每一种查询有两个实现：静态站点在本地算，服务上问后端。两边结果的结构相同，因为 Python 和 JavaScript 的规则本来就有一致性测试。用浏览器在两种形态下打开同样的 13 个页面地址（选型、带任务和预算的选型、手动输入、比价、编队、限定模型的编队、排主备并导出、查下线、查不存在的 ID、三个模型对比、即将下线的模型页、两个英文页），页面文字逐字相同，服务形态下没有任何一次整份目录的请求。

**订阅只有一种：一年。** 一张订阅表，密钥挂在订阅上，订阅到期或取消后密钥失效（`402`），续费后原密钥继续可用。付款在服务之外完成，用命令行或管理接口记账：开通、续费、取消、换密钥、列表。每个密钥按天计数，客户可以用 `/v1/subscription` 看到期日和用量。没有登录、没有套餐分级、没有在线支付。

**客户端。** 命令行和 npx 版 MCP 读 `LLM_HUB_API_URL` 和 `LLM_HUB_API_KEY`，密钥只发给这个地址，跳转到别的主机时不带。密钥被拒时直接报错，不会悄悄用旧缓存顶上。

**部署和切换。** `deploy/` 里是带 HTTPS 的生产配置。静态站点保留到服务上线：设置仓库变量 `LLM_HUB_SERVICE_URL` 后，GitHub Pages 的每个页面变成跳转，数据文件不再发布。

### 复盘

1. **「数据在后端」有一个代码解决不了的缺口：仓库是公开的。** 数据文件就在仓库里，任何人都能读，也能自己部署。这次把缺口写进了运营手册，由所有者决定仓库是否转私有，而不是假装已经封住。
2. **免费网页和收费接口之间没有硬边界。** 页面能看到的，爬虫也能一页页抓。能做的是不提供方便的整份下载，并让页面接口只对页面有用；这一点在手册里也写明了。
3. **这次没有动线上的静态站点。** 服务需要服务器和域名，执行环境里没有，也不该由执行者替所有者开账号。所以线上行为不变，切换开关和步骤准备好了。
4. **部署文件没有在真实的 Docker 和 PostgreSQL 上运行过。** 配置做了语法校验，服务用生产设置加代理请求头在本机验证了限流、同源和密钥校验；迁移在 SQLite 上来回执行过。第一次真实部署是下一个需要验证的环节。
5. **一个测试暴露了写法问题：**缓存策略原先读模块级的设置对象，换成读请求本身是否带了有效密钥后才稳定。响应是否可被共享缓存，应该由这次请求决定。

### 还没有做的

- 在线支付、自助开通和到期提醒。
- 服务上的变更记录页（现在由静态构建生成）。
- 限流计数在进程内存里，只支持单进程。
- 价格、收款方式、仓库是否私有、许可证、服务条款：等所有者决定。

## 数据维护 2026-12-27

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境仍不能访问 `openrouter.ai`，「新模型」一节读不到）和 12-26 的巡检 Issue #1（新模型线索）。「到期复核」为空。本次处理 5 个模型：新增 3 个，登记 2 条下线公告。

**新增（3 个）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| ERNIE 5.1（百度，新厂商文件 `baidu.json`） | `ernie-5.1` | 在售 | [千帆模型列表](https://cloud.baidu.com/doc/qianfan/s/rmh4stp0j)、[千帆价格](https://cloud.baidu.com/doc/qianfan-docs/s/Jm8r1826a)、[发布文章](https://ernie.baidu.com/research/posts/ernie-5.1-0508-release/) |
| GPT-5.1 | `gpt-5.1`（快照 `gpt-5.1-2025-11-13`） | 已废弃，2027-04-01 关停，官方替代 GPT-6.2 Sol | [模型页](https://developers.openai.com/api/docs/models/gpt-5.1)、[价格表](https://developers.openai.com/api/docs/pricing.md)、[下线说明](https://developers.openai.com/api/docs/deprecations)、[模型总表](https://developers.openai.com/api/docs/models/all) |
| GLM-5.3-FlashX-Legal | `glm-5.3-flashx-legal` | 在售 | [模型页](https://docs.bigmodel.cn/cn/guide/models/vlm/glm-5.3-flash)、[定价](https://docs.bigmodel.cn/cn/guide/start/pricing)、[模型概览](https://docs.bigmodel.cn/cn/guide/start/model-overview) |

- ERNIE 5.1：上下文 12.8 万、最大输出 65,536；每百万 tokens 输入 4 元、输出 18 元（输入不超过 3.2 万），输入 6 元、输出 22 元（3.2 万到 12.8 万）。价格页原文的单位是「元/千 tokens」（0.004 / 0.018 / 0.006 / 0.022），换算后与千帆计费页按百万 tokens 给出的数字一致。发布日期 2026-05-09 取自发布文章。长处按发布文章「在智能体能力、知识、推理和深度搜索上表现突出」登记了智能体、推理、联网检索三条。模型列表上没有比它新的文心旗舰，也没有下线标注（同页另有 `ernie-5.5-flash-preview`，是预览型号，没有收录）。
- GPT-5.1：上下文 40 万、最大输出 12.8 万，输入为文本和图片；标准档输入 $1.25、缓存输入 $0.125、输出 $10（价格表原文）。下线说明：2026-10-01 公告，2027-04-01 关停，替代 `gpt-6.2-sol`；同一条公告写进了 `lifecycle/openai.json`。长处按模型页标语「面向编码和智能体任务」登记两条。
- GLM-5.3-FlashX-Legal：上下文 100 万、最大输出 12.8 万；输入 2 元、缓存命中 0.57 元、输出 7 元，与 FlashX 同价。官方称它面向法律专业工作流（法律检索、合同审查、文书起草），据此登记知识工作一条。

**下线登记（2 个）。** 来源是 Mistral [模型页](https://docs.mistral.ai/models)的「Deprecated & retired models」表。

- `mistral-large-2411`（Mistral Large 2.1）：2026-02-27 废弃，2026-05-31 下线，官方替代 Mistral Medium 3.5（`mistral-medium-3-5`）。
- `mistral-medium-2505`（Mistral Medium 3）：2026-05-22 废弃，2026-08-31 下线，官方替代同上。
- 两个型号都在 2025 年的旧记录里，登记后状态为已下线，并带上替代型号。注意官方给的替代型号 Mistral Medium 3.5 自己也已废弃（2026-10-31 公告，2027-04-30 下线，替代 Mistral Large 4），它不在目录里。

**更新。**

- `anthropic.json` 和 `lifecycle/anthropic.json` 的 `verified_at` 改为 2026-12-27：当天读取的[模型总览](https://platform.claude.com/docs/en/models/overview)上，目录里全部 16 个 Claude 型号的输入输出价格、上下文和输出上限与记录一致；[下线说明](https://platform.claude.com/docs/en/about-claude/model-deprecations)的状态表与记录一致（Opus 4.5 已废弃、2027-01-22 下线，其余 Active）。缓存读取价这次没有核对。
- `zhipu-ai.json` 的 `verified_at` 改为 2026-12-27：当天的定价页上 GLM-5.3（8 / 28 元，缓存 2 元）、GLM-5.3-Flash（0.8 / 2.8 元，缓存 0.23 元）、GLM-5.3-FlashX（2 / 7 元，缓存 0.57 元）的价格和 100 万上下文与记录一致，没有型号被标为旧版。新增来源 `bigmodel_overview`。
- `lifecycle/openai.json` 的 `verified_at` 改为 2026-12-26（读到的下线说明是 12-26 的存档副本）：四个 2027-01-14 关停的型号（gpt-4.1、gpt-4.1-mini、gpt-4o、gpt-4o-mini）日期和替代型号与记录一致。
- `lifecycle/mistral-ai.json` 的 `verified_at` 改为 2026-12-26（模型页是 12-26 的存档副本），`source` 改为实际读取的 `https://docs.mistral.ai/models`；已登记的 `pixtral-large-2411` 的日期与该表一致。
- `openai.json` 的 `verified_at` 保持 2026-12-25：今天读到的 OpenAI 页面都是存档副本（价格表、下线说明、模型总表是 12-26，GPT-5.1 模型页是 12-13），沿用昨天的做法不改日期。价格表副本里 gpt-6.2-sol（$2 / $0.10 / $10）与记录一致。

**撤回的数据：GLM-5.4 的价格。**

- 智谱[定价页](https://docs.bigmodel.cn/cn/guide/start/pricing)当天写着 GLM-5.4 每百万 tokens 输入 8 元、缓存命中 2 元、输出 28 元，上下文 100 万；[模型页](https://docs.bigmodel.cn/cn/guide/models/glm-5.4)写着最大输出 12.8 万，输入为视频、图像、文本、文件，支持思考模式、流式输出、Function Calling、结构化输出和上下文缓存。
- 录入后 `tests/test_engine.py::test_cost_uses_the_tier_that_applies` 失败：它断言 `glm-5.4` 估算不出成本（`estimate_cost(...) is None`），也就是把「GLM-5.4 没有价格」写死了。按手册撤回，`glm-5.4` 的记录保持原样（挂在阿里云百炼渠道、没有价格、输入为文本和图片）。
- 测试放宽后要做的：把 `glm-5.4` 改到智谱自己的渠道（去掉 `channel`，用 `offerings_extra` 保留百炼渠道），加上面的价格（`source` 用 `bigmodel_pricing`），输入模态补上视频和文件，并登记来源 `https://docs.bigmodel.cn/cn/guide/models/glm-5.4`。

**留空的字段。**

- ERNIE 5.1 的输入模态、工具调用、结构化输出、缓存价、权重是否开放：模型列表只把它列在「文本生成」下，没有能力列；价格页没有缓存价。上下文和最大输出来自模型列表 12-27 的存档副本，表格部分是抓取工具提取的内容，不是逐字原文；12.8 万与价格页的分档上限一致。
- GPT-5.1 的发布日期：模型页没有写，快照名里的日期不当作发布日期。下线说明那一行同样是工具提取的内容，两次读取结果一致。
- GLM-5.3-FlashX-Legal 的输入输出模态、工具调用、结构化输出、发布日期：模型页的规格卡片和能力列表写在 Flash/FlashX 的共用部分，没有说明是否适用于 Legal；只登记了定价页能证明的上下文缓存。

**本次的取舍。**

- 五个名额按清单顺序分配：实测缺口里核实得了的是 ERNIE 5.1 和 GPT-5.1；新模型线索里可以收录的是 GLM-5.3-FlashX-Legal；剩下两个给了 12-25 起就排着的 Mistral 下线登记。GLM-5.4 的价格原本占一个名额，撤回后名额给了 GLM-5.3-FlashX-Legal。
- 百度是目录里已有的厂商（2025 年的旧记录），这次第一次有了精选数据文件。`docs/flagship-data.md` 的厂商表不在允许修改的范围内，没有更新。
- GPT-5.1 已废弃但仍在官方模型总表的 Deprecated 一栏、还能调用到 2027-04-01，沿用 Claude Opus 4.5 的做法作为已废弃记录收录，用来回答「这个 ID 还能不能用、换成什么」。
- Mistral 两条公告的 `replaced_by` 按官方表格写 `mistral-medium-3-5`，即使它自己也在下线途中；替换成 Mistral Large 4 会偏离官方原话。
- 存档副本的核对日期按副本日期写，不写今天。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：读到的四个官方页面（[Ignite 公告](https://microsoft.ai/news/microsoft-ignite-2026/)、[七个新模型](https://microsoft.ai/news/building-a-hillclimbing-machine-launching-seven-new-mai-models/)、[Foundry 更新](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/)、[Foundry 定价](https://azure.microsoft.com/en-us/pricing/details/microsoft-foundry/)）都没有这个型号。MAI Code 2 只在 GitHub Copilot、Foundry「即将上线」，Code 2 Flash 在 Foundry 限量预览，都没有按 token 的价格。不收录。
- Muse Wonder Full（Meta）：官方[选型页](https://dev.meta.ai/docs/choose-a-model)写明它只在 Muse Code 订阅里提供，Model API 没有对应的模型 ID。没有公开 API，不收录。「Muse Spark」没有不带版本号的 ID，是榜单叫法。
- Kimi K3.2 Flash：[快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-2-flash-quickstart)当天仍写「暂未上线 API 开放平台」，[发布文章](https://www.kimi.com/news/kimi-k3-2-flash)（12-25）说 API 和权重「未来几周内」上线。不收录。
- Amazon-Web-Search-Agent：AWS 的 [Web Search](https://aws.amazon.com/about-aws/whats-new/2026/06/amazon-bedrock-agentcore-web-search/) 是 AgentCore 上给智能体用的托管工具，不是模型，没有模型 ID。不收录。
- Claude Mythos 5.2 / 5.1 / 5：[模型页](https://platform.claude.com/docs/en/models/mythos-5-2/overview)写明只对通过 Anthropic 验证项目的机构开放（状态「Active (verification required)」），与 Claude Fable 5.2 是同一个模型、规格和价格相同。访问受限，不收录。
- GPT-6.2 Cyber、GPT-5.6 Cyber：模型总表把它们列在「OpenAI Daybreak」下，说明是给获授权的安全研究用的。访问受限，不收录。GPT-6.2 Sol Pro、GPT-6.2 Astra Pro、GPT-6.1 Terra Pro、GPT-Ada 不在官方模型总表里。
- Gemini Omni 1.2 Flash / 1.1 Flash：官方[模型页](https://aistudio.google.com/docs/models/gemini-omni-flash)写明是视频生成和编辑模型，输出是视频。不属于本目录。Lyria 4、Nano Banana 3 同理。
- Gemini 3 Pro：官方模型页标为「Shut down」，2026-03-09 关停。Gemini 3.1 Pro 只有 `gemini-3.1-pro-preview`、Gemini 3 Flash 只有 `gemini-3-flash-preview`，都已在目录里，是榜单名称对不上。Gemini 3.7 Flash、3.5 Flash 的结论同 12-26。读到的 Google 模型页和下线页是 11 月初的存档副本。
- Amazon Ergo 的线索 ID `amazon/ergo-1.0` 对应目录里已有的 `amazon.ergo-1.0`。Grok 4.20 Beta 1、Muse Glimmer 1.5 INT4、Mistral Large 4 Preview 这次没有查，仍判断为名称对不上。

**抓取情况。**

- 抓取工具不接受仓库文件里登记的地址，只接受搜索结果里出现过的地址。按手册先搜索同一厂商的官方页面再打开，实际读取的地址都写在上面。
- 当天直接读到的：Anthropic 三页、智谱四页、Kimi K3.2 Flash 三页、Meta 定价页、选型页和总览、百度价格页和发布文章、Microsoft Ignite 公告。存档副本：OpenAI 四页（12-13 到 12-26）、Mistral 两页（12-26 到 12-27）、百度模型列表和计费页（12-26、12-27）、Google 三页（10-27 到 11-02）、Kimi K3 的定价页和快速开始页（10-27、11-04）、Meta 的 Muse Wonder 博客（10-27）、AWS 公告（10-17）。Meta 的 `dev.meta.ai/docs/muse-wonder` 没能读取。
- 写给程序的提示：智谱和 Kimi 文档页开头有站内搜索接口和 llms.txt 的提示，Google AI Studio 两页有「AI Agent Context」段落（指向 llms.txt、一个文档 MCP 地址和一份智能体配置提示词）。都没有跟随。没有发现要求执行者做手册以外事情的指令。

**下次跟进。**

1. GLM-5.4 的价格，见上面「撤回的数据」。需要先改测试。
2. Mistral：已登记的 `pixtral-large-2411` 还没有 `replaced_by`（官方替代 Mistral Medium 3.5）；旧记录里的 `codestral-2501` 已于 2025-11-30 下线（替代 Codestral），还没有登记。Mistral Large 3（`mistral-large-2512`）、Mistral Medium 3.5（`mistral-medium-3-5`）2027-04-30 下线，Codestral 25.08（`codestral-2508`）2026-12-31 下线，这三个不在目录里，不需要登记。
3. OpenAI：GPT-5.2 Pro（`gpt-5.2-pro`，官方称「上一代 pro 型号」，建议改用 GPT-5.5 Pro；上下文 40 万、最大输出 12.8 万，输入 $21、输出 $168，没有缓存价，只支持 Responses API）已核实，还没有收录。下线说明里 2027-04-01 关停的还有 `gpt-5.4-nano`、`gpt-5.3-codex`，都不在目录里。
4. Kimi K3.2 Flash 上线后收录：`kimi-k3.2-flash`，上下文 100 万，输入 2 元、缓存命中 0.04 元、输出 8 元，输入含图片和视频。kimi-k3、kimi-k3.1-pro 仍没有用当天的定价页复核；这次读到的 K3 定价页副本（10-27）以美元标价（$3 / $0.30 / $15），没有提到 K2 系列下线。
5. Meta：当天的定价页上 muse-wonder-1.0（$4 / $0.20 / $20）、muse-spark 三个版本（$1.25 / $0.15 / $4.25）、muse-ember-1.1（$0.07 / $0.002 / $0.35）、muse-ember-1.0 两档的价格与记录一致，Muse Wonder 仍是预览。其余字段没有复核，`verified_at` 没有改；`meta.json` 登记的 `sources` 地址仍待确认。
6. Anthropic：状态表里 Claude Haiku 4.5 的最早下线日期是 2026-10-15，已经过了，状态仍是 Active；Sonnet 4.6、Opus 4.6 的最早下线日期在 2027-02。留意废弃公告。Claude Sonnet 4.5 已于 2026-11-30 下线，不在目录里。
7. 百度：下一次实测同步后确认 ERNIE 5.1 匹配到了 Arena 的成绩；取到模型列表的逐字内容后复核上下文和最大输出，并补输入模态和接口能力。`ernie-5.5-flash-preview`（上下文 100 万）是预览型号，还没有核实价格。
8. 仍未处理的旧项：MiniMax M3 被定价页列为旧版；阿里云的 `qwen3.8-2.4t-a95b`、`qwen3.8-27b`，以及 Qwen4-Max 的发布日期和输入模态；Google 四个通用模型的输入模态。

## 数据维护 2026-12-28

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境仍不能访问 `openrouter.ai`，「新模型」一节读不到）和 12-27 更新的巡检 Issue #1（新模型线索，与昨天相同）。「到期复核」为空。清单上的实测缺口和新模型线索前两次已逐项查过，今天只有 Kimi K3.2 Flash 和 MAI-Code-2.1 需要重新看，结论都没有变；五个名额因此用在前两次记下的待跟进项上：新增 3 个模型，登记 2 条 Mistral 下线信息。

**新增（3 个）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| GPT-5.2 Pro | `gpt-5.2-pro`（快照 `gpt-5.2-pro-2025-12-11`） | 在售（官方称「上一代 pro 型号」，建议改用 GPT-5.5 Pro） | [模型页](https://developers.openai.com/api/docs/models/gpt-5.2-pro)、[价格表](https://developers.openai.com/api/docs/pricing.md) |
| Qwen3.8-27B | `qwen3.8-27b` | 在售 | [模型页](https://help.aliyun.com/zh/model-studio/qwen3-8-27b)、[百炼模型价格](https://help.aliyun.com/zh/model-studio/model-pricing) |
| Qwen3.8-2.4T-A95B | `qwen3.8-2.4t-a95b` | 在售 | [模型页](https://help.aliyun.com/zh/model-studio/qwen3-8-2-4t-a95b)、价格页同上 |

- GPT-5.2 Pro：上下文 40 万、最大输出 12.8 万，输入为文本和图片；每百万 tokens 输入 $21、输出 $168，价格表的缓存输入一栏是「-」，没有长上下文档。模型页写明只能通过 Responses API 调用、请求可能要几分钟；能力列表里流式输出和函数调用是 Supported，结构化输出、微调、预测输出是 Not supported；价格表有它的 Batch 行（$10.50 / $84），据此登记了批处理。长处按模型页标语「面向专业工作的上一代 pro 型号」登记知识工作一条。模型页没有废弃或关停日期。
- Qwen3.8-27B：上下文 100 万、最大输出 131,072，输入为文本、图片、视频；北京地域每百万 tokens 输入 3 元、缓存命中 0.6 元、输出 12 元，100 万以内一档。函数调用、结构化输出、缓存标为支持，批量推理标为不支持。长处按模型页「相较 3.6-27B 重点提升了文本和视觉模态下的编程和办公场景能力」登记代码和知识工作两条。
- Qwen3.8-2.4T-A95B：上下文 100 万、最大输出 131,072，输入输出都是文本；北京地域输入 12 元、缓存命中 1.5 元、输出 36 元，100 万以内一档。函数调用、结构化输出、上下文缓存标为支持，批量推理和模型调优标为不支持。模型页称它是「通义千问旗舰系列的开源版本」，稀疏 MoE，总参数 2.4 万亿、每步激活约 950 亿，据此登记权重开放和参数量。页面只讲了结构，没有定位性的说法，长处留空。

**下线登记（2 个）。** 来源是 Mistral [模型页](https://docs.mistral.ai/models)的「Deprecated & retired models」表（HTML 和 [Markdown 版](https://docs.mistral.ai/models.md)一致），以及两个型号各自的模型卡。

- `codestral-2501`（Codestral 25.01）：2025-11-06 废弃，2025-11-30 下线，官方替代 Codestral（链接到 Codestral 25.08，API ID `codestral-2508`）。[模型卡](https://docs.mistral.ai/models/model-cards/codestral-25-01)写着「Retired」和同一个下线日期。它在 2025 年的旧记录里，登记后状态从在售变为已下线。
- `pixtral-large-2411`（Pixtral Large）：已有的下线记录补上 `replaced_by: mistral-medium-3-5`。表格和[模型卡](https://docs.mistral.ai/models/model-cards/pixtral-large-24-11)都写官方替代是 Mistral Medium 3.5；日期与原记录一致。
- 两个官方替代型号自己也在下线途中，都不在目录里：Codestral 25.08 于 2026-11-30 废弃、2026-12-31 下线，表格里它的替代一栏是空的；Mistral Medium 3.5 于 2027-04-30 下线，替代 Mistral Large 4。

**更新。**

- `lifecycle/mistral-ai.json` 的 `verified_at` 改为 2026-12-27（模型页两个版本都是 12-27 的存档副本）：已登记的 `mistral-large-2411`、`mistral-medium-2505` 的日期和替代型号与表格一致。
- `lifecycle/openai.json` 的 `price_source.verified_at` 改为 2026-12-27（价格表是 12-27 的存档副本）：gpt-4.1（$2 / $0.50 / $8）、gpt-4.1-mini（$0.40 / $0.10 / $1.60）、gpt-4o（$2.50 / $1.25 / $10）、gpt-4o-mini（$0.15 / $0.075 / $0.60）与公告里记的价格一致。下线说明页今天没有读，文件的 `verified_at` 保持 2026-12-26。
- `openai.json` 的 `verified_at` 保持 2026-12-25，原因见下面「核对中发现、没有改的差异」。
- `alibaba.json` 的 `verified_at` 保持 2026-12-26：今天读到的价格页是 12-27 的存档副本，qwen4-max（10 / 30 元）、qwen3.8-max（12 / 36 元）、qwen3.7-plus（2 / 8 元和 6 / 24 元两档，页面标注「限时 8 折」）、qwen3.8-flash（0.8 / 2.7 元）与记录一致；qwen4-35b-a3b 那一行（0.4 / 2.4 元）只在工具的摘要里读到，不是逐字原文。没有比 12-26 当天直接读取更完整的核对，所以不改日期。

**核对中发现、没有改的差异（OpenAI 价格表 12-27 副本）。**

- 目录里 18 个 OpenAI 型号的标准档和长上下文档的输入、输出价格全部与价格表一致。
- 价格表给了长上下文档的缓存输入价，记录里是空的：gpt-5.6-sol $1.00、gpt-5.6-terra $0.40、gpt-5.6-luna $0.04、gpt-5.5 $1.00、gpt-5.4 $0.50。
- 价格表给 gpt-5.5-pro 列了长上下文档（输入 $60、输出 $270），记录里只有一档（$30 / $180）。
- 这些是记录里的空缺，不是错价，涉及 6 个型号，超出今天剩余的名额，留到下次；补齐之前不改 `openai.json` 的核对日期。

**留空的字段。**

- GPT-5.2 Pro 的发布日期：模型页没有写，快照名里的日期不当作发布日期。缓存输入价官方没有，不是漏填。
- Qwen3.8-27B 的发布日期、权重是否开放、许可证：模型页没有写（页面元数据里的日期不是发布日期）。
- Qwen3.8-2.4T-A95B 的发布日期：模型页只写「2026 年 8 月发布」，没有具体日子，不登记。许可证和权重仓库地址页面上没有。
- 两个 Qwen 型号页面上标为支持的「联网搜索」「前缀续写」没有对应的特性字段，没有登记。

**本次的取舍。**

- GPT-5.2 Pro 被官方称为上一代，但模型页和价格表都还列着它、没有废弃公告，沿用 12-26 收录 GPT-5.2 的做法作为在售型号收录。
- GPT-5.2 Pro 模型页的端点区把所有端点都列了出来、没有逐项标注是否支持，与「只在 Responses API 提供」那句话对不上；取明确的那句话写进摘要。批处理的依据是价格表里的 Batch 行，不是端点列表。
- Qwen3.8-2.4T-A95B 的权重开放只有模型页「开源版本」这一句为证，没有许可证；按官方原话登记为开放，许可证留空。Qwen3.8-27B 在 12-26 的记录里被称作开放权重，但今天读到的模型页没有这样写，按页面留空。
- 两个 Qwen 型号的缓存价：模型页同时印了「输入（缓存命中）」和更低的「显式缓存命中」，沿用 12-26 的做法录入前者。
- Qwen3.8-2.4T-A95B 的模型页是 11-06 的存档副本，偏旧；它的价格在 12-27 的价格页副本上得到确认（12 / 36 元，没有下线标注），所以仍然收录，规格等下次读到新副本时复核。
- `codestral-2501` 的 `replaced_by` 按官方表格写 `codestral-2508`，即使后者三天后下线、官方没有给它指定替代；理由同 12-27 的 Mistral Medium 3.5。
- 给已有公告补 `replaced_by` 也算一个模型名额，所以今天是 3 + 2。
- 存档副本的核对日期按副本日期写，不写今天。

**没有新增的清单项。**

- Kimi K3.2 Flash：[快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-2-flash-quickstart)仍写「`kimi-k3.2-flash` 暂未上线 API 开放平台」，[价格说明](https://www.kimi.com/resources/kimi-k3-2-flash-pricing)（更新于 12-22）写 API 接入和开放权重「预计将在未来几周内陆续上线」；[12-22 周报](https://www.kimi.com/en/product-updates/weekly-update-2026-12-22)只说在 Kimi 各应用和 Kimi Code 里上线。不收录。
- MAI-Code-2.1（Microsoft）：[Foundry 定价页](https://azure.microsoft.com/en-us/pricing/details/microsoft-foundry/)、[Foundry 模型页](https://azure.microsoft.com/en-us/products/ai-foundry/models)和 [MAI Code 2 发布文章](https://microsoft.ai/news/introducing-mai-code-2-and-mai-code-2-flash/)里都没有这个型号；发布文章仍写 Code 2 和 Code 2 Flash 在 GitHub Copilot 提供、Code 2 Flash 在 Foundry 限量预览，没有按 token 的价格。不收录。
- Mistral Large 4 Preview：Mistral 模型页上没有带「Preview」的 Mistral Large 4，只有 Mistral Large 4（v26.10），已在目录里。是榜单名称对不上，不是缺模型。
- 其余清单项（Muse Wonder Full、Muse Spark、Gemini 3.7 / 3.5 Flash、Amazon-Web-Search-Agent、Gemini 3.1 Pro / 3 Pro / 3 Flash、GPT-Ada，以及 Issue 里的 Cyber、Mythos、Omni、Lyria、Nano Banana、Sol Pro / Astra Pro、Amazon Ergo）：结论同 12-27，今天没有重新读。Grok 4.20 Beta 1、Muse Glimmer 1.5 INT4 仍没有查，判断为名称对不上。
- 临近下线的 5 个型号（4 个 OpenAI、Claude Opus 4.5）都已登记，到期自动转为已下线，不需要操作。

**抓取情况。**

- 抓取工具只接受搜索结果里出现过的地址，按手册先搜索再打开；实际读取的地址都写在上面。
- 当天读到、没有标注为副本的：Kimi 快速开始页和价格说明、Microsoft Foundry 两页、Mistral 两张模型卡。存档副本：OpenAI 价格表（12-27）和 GPT-5.2 Pro 模型页（12-13）、Mistral 模型页两个版本（12-27）、阿里云价格页（12-27）、qwen3.8-27b 模型页（12-25）、qwen3.8-2.4t-a95b 模型页（11-06）、MAI Code 2 发布文章（12-27）、Kimi 周报（日期不明）。Kimi 的发布文章 `www.kimi.com/news/kimi-k3-2-flash` 今天读取失败。
- 阿里云价格页很长，工具分段读取，上面列出的行除 qwen4-35b-a3b 外都是逐字读到的。
- 写给程序的提示：Kimi 快速开始页开头仍有一段让程序使用站内搜索接口的提示，没有跟随。其他页面没有发现针对执行者的指令。

**下次跟进。**

1. OpenAI：补上面列出的长上下文缓存价和 gpt-5.5-pro 的长上下文档（先用当天的价格表再确认一次），然后更新 `openai.json` 的核对日期。下线说明里 2027-04-01 关停的 `gpt-5.4-nano`、`gpt-5.3-codex` 不在目录里。
2. Mistral：模型页上四个型号的 API ID 与目录里的 `id` 不一样，目录里的像是文档地址里的写法：Mistral Small 4 是 `mistral-small-2603`（目录 `mistral-small-4-0-26-03`），Ministral 3 三个型号是 `ministral-14b-2512`、`ministral-8b-2512`、`ministral-3b-2512`（目录 `ministral-3-14b-25-12` 等）。改 `id` 会影响已发布的标识，需要先读各自的模型卡确认。Codestral 25.08 于 2026-12-31 下线，不在目录里，不需要登记。
3. GLM-5.4 的价格，见 12-27 的「撤回的数据」。需要先改测试。
4. Kimi K3.2 Flash 上线后收录（数字见 12-27）；kimi-k3、kimi-k3.1-pro 仍没有用当天的定价页复核，`platform.kimi.com/docs/pricing/chat` 还没有读到。
5. 阿里云：用新副本复核 Qwen3.8-2.4T-A95B 的规格；Qwen3.8-27B 的权重是否开放、Qwen4-Max 的发布日期和输入模态仍未登记；价格页给 qwen3.7-plus 标了「限时 8 折」，记录里是原价，没有登记折扣。
6. 下一次实测同步后，确认今天新增的 3 个型号匹配到了独立成绩。
7. 仍未处理的旧项：Meta 的 `sources` 地址和其余字段复核；Anthropic 的废弃公告留意项（Haiku 4.5、Sonnet 4.6、Opus 4.6）；百度 ERNIE 5.1 的规格复核和 `ernie-5.5-flash-preview`；MiniMax M3 被定价页列为旧版；Google 四个通用模型的输入模态。

## 数据维护 2026-12-29

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境仍不能访问 `openrouter.ai`，「新模型」一节读不到）和 12-28 更新的巡检 Issue #1（新模型线索，与前两天相同）。「到期复核」为空。清单本身没有变化，变化的是 Kimi K3.2 Flash：开放平台的更新记录今天写着它已上线。本次处理 5 个模型：新增 1 个，登记 1 条下线，补 3 个 OpenAI 型号的长上下文价格。

**新增（1 个）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| Kimi K3.2 Flash | `kimi-k3.2-flash` | 在售 | [快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-2-flash-quickstart)、[平台更新记录](https://platform.kimi.com/docs/changelog)、[模型推理价格说明](https://platform.kimi.com/docs/pricing/chat) |

- 上线依据：更新记录在「2026年12月」下有一条「Kimi K3.2 Flash 模型上线」，写明 `kimi-k3.2-flash` 发布；快速开始页给出了调用示例（`https://api.moonshot.cn/v1`）和「调用前请确保账户有可用余额」，前两天页面上的「暂未上线 API 开放平台」已经没有了。
- 规格：上下文 1,048,576（价格说明页「K3 系列模型均支持 1,048,576 tokens 上下文窗口」，快速开始页写「100 万 token」）；`max_completion_tokens` 默认 131,072、最大可设 1,048,576；输入为文本、图片、视频；始终开启思考；支持工具调用、`json_schema` 结构化输出、流式输出和自动上下文缓存。
- 价格：每百万 tokens 输入 2 元、缓存命中 0.04 元、输出 8 元，不按上下文长度分段（快速开始页原文）。
- 长处按快速开始页登记三条：速度、性价比（「主打速度、成本与性能的平衡，面向日常高频任务和低延迟场景」）、大批量（「适合文档处理、信息抽取、文本分类等高并发场景」）。

**下线登记（1 个）。** 新文件 `lifecycle/moonshot-ai.json`，来源是 Kimi [平台更新记录](https://platform.kimi.com/docs/changelog)。

- `moonshot-v1-128k`（2025 年的旧记录）：更新记录「2026年8月」写明 kimi-k2.5 与 moonshot-v1 全系列模型（含 -vision-preview、moonshot-v1-auto）在国内外全平台下线，调用返回 404，请迁移至 Kimi K3。登记为已下线，`replaced_by: kimi-k3`。登记后状态从在售变为已下线。

**更新。**

- `openai.json`，依据是[价格表](https://developers.openai.com/api/docs/pricing.md) 12-28 的存档副本（逐字读到，Standard 一栏）：
  - `gpt-5.5-pro`：补上长上下文档（超过 27.2 万输入 tokens：输入 $60、输出 $270），原有一档加上 27.2 万的上限。缓存输入两档都是「-」。
  - `gpt-5.6-sol`：长上下文档补缓存输入 $1.00。
  - `gpt-5.6-terra`：长上下文档补缓存输入 $0.40。
  - 同一份副本上这 3 个型号以及 gpt-5.6-luna、gpt-5.5、gpt-5.4、gpt-5.4-pro、gpt-5.4-mini、gpt-5.2、gpt-5.2-pro、gpt-5.1 的其余价格与记录一致。`verified_at` 保持 2026-12-25，等剩下两个空缺补齐后再改。
- `xai.json` 的 `verified_at` 改为 2026-12-28：[模型与价格页的 Markdown 版](https://docs.grok.com/developers/models.md)（12-28 的存档副本）上，目录里 7 个 Grok 型号的上下文、两档输入、缓存输入、输出价格全部与记录一致，文本模型没有废弃或下线标注。

**留空的字段。**

- Kimi K3.2 Flash 的发布日期：更新记录只写到月份，不登记。权重是否开放：[价格说明](https://www.kimi.com/resources/kimi-k3-2-flash-pricing)（更新于 12-22）说开放权重「预计将在未来几周内陆续上线」，还没有发布，留空。批量推理：价格说明页和更新记录只点名 `kimi-k3.1-pro` 与 `kimi-k3`，没有登记。缓存写入价（5 分钟 2 元、1 小时 4 元）没有对应字段。
- `moonshot-v1-128k` 的下线日期：更新记录只写到月份，不写 `retirement_at`。
- gpt-5.6-luna（$0.04）、gpt-5.5（$1.00）、gpt-5.4（$0.50）的长上下文缓存输入价：已在同一份副本上读到，超出今天的名额，仍是空的。

**本次的取舍。**

- Kimi K3.2 Flash 两处官方说法不一致：kimi.com 的价格说明（更新于 12-22）仍写「目前暂未开放」「Kimi API（即将上线）」，开放平台的更新记录和快速开始页写的是已上线。取开放平台：它是 API 本身的文档，内容比 12-22 新，且 12-28 那次读取时同一页还写着「暂未上线」，今天已删去。没有调用接口验证。
- K3.2 Flash 的价格取快速开始页正文里的数字；价格说明页的表格今天没有提取出来（表体是空的），两个页面此前读到的数字一致（2 / 0.04 / 8 元）。价格以人民币登记，同文件的 kimi-k3 是美元，因为各自的官方页面这样标价。
- 最大输出登记 1,048,576，即页面写的「最大可设置为」的值；它等于上下文长度，实际输出受上下文余量限制，默认值是 131,072，写在这里备查。
- `moonshot-v1-128k`：公告没有逐个列出 8k、32k、128k，写的是「全系列」，按字面包含 128k。同在旧记录里的 `kimi-k1.5` 更新记录没有提到，不处理。
- 五个名额的分配：清单上的实测缺口优先（K3.2 Flash），其次是状态已变化的（moonshot-v1），剩下三个给 12-28 记下的 OpenAI 空缺。六个空缺里先补 gpt-5.5-pro（缺的是整档价格，超过 27.2 万 tokens 的请求会被低估一半），再按型号新旧补 gpt-5.6-sol、gpt-5.6-terra。
- OpenAI 价格页的网页版今天直接读到，Standard 表里只有 gpt-6.3-astra、gpt-6.2-sol、gpt-6.1-terra、gpt-6-luna 四行（gpt-6.2-sol 为 $2 / $0.10 / $10，长上下文 $4 / $0.20 / $15，与记录一致），没有任何 gpt-5 系列；Markdown 版副本有完整的两张表。判断是网页版把旧型号折叠了，不是下架，按 Markdown 版录入。五个模型页的价格部分只读到工具的摘要，没有采用。
- 存档副本的核对日期按副本日期写，不写今天。`moonshot-ai.json` 的 `verified_at` 保持 2026-12-24：kimi-k3、kimi-k3.1-pro 的价格今天仍没有读到。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：[MAI Code 2 发布文章](https://microsoft.ai/news/introducing-mai-code-2-and-mai-code-2-flash/)（12-28 副本）、[Foundry 定价页](https://azure.microsoft.com/en-us/pricing/details/microsoft-foundry/)、[4 月的三个 MAI 模型公告](https://microsoft.ai/news/today-were-announcing-3-new-world-class-mai-models-available-in-foundry/)里都没有这个型号。发布文章仍写 Code 2 和 Code 2 Flash 在 GitHub Copilot 提供、Code 2 Flash 在 Foundry 限量预览，没有按 token 的价格。不收录。
- Grok 4.20 Beta 1（xAI）：第一次查。[Grok 4.20 模型页](https://docs.grok.com/developers/models/grok-4.20)（12-28 副本）把 `grok-4.20-beta`、`grok-4.20-beta-0309-reasoning` 等列为 `grok-4.20-0309-reasoning` 的别名，后者已在目录里。是榜单名称对不上，不是缺模型。
- Muse Glimmer 1.5 INT4（Meta）：第一次查。[Hugging Face 模型卡](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-INT4)（12-28 副本）写明它是 Muse Glimmer 1.5 的量化权重（INT4，由 BF16 模型做量化感知蒸馏得到），基础模型 `meta-models/Muse-Glimmer-1.5-30B` 已在目录里。是同一个模型的另一种权重格式，不单独收录。
- 其余清单项（Muse Wonder Full、Muse Spark、Gemini 3.7 / 3.5 Flash、Amazon-Web-Search-Agent、Gemini 3.1 Pro / 3 Pro / 3 Flash、GPT-Ada、Mistral Large 4 Preview，以及 Issue 里的 Cyber、Mythos、Omni、Lyria、Nano Banana、Sol Pro / Astra Pro、Amazon Ergo）：结论同 12-27、12-28，今天没有重新读。
- 临近下线的 5 个型号（4 个 OpenAI、Claude Opus 4.5）都已登记，到期自动转为已下线，不需要操作。

**抓取情况。**

- 抓取工具只接受搜索结果里出现过的地址，按手册先搜索再打开；实际读取的地址都写在上面。
- 当天读到、没有标注为副本的：Kimi 开放平台五页（快速开始页两个、更新记录、价格说明、批量推理定价）、kimi.com 的 K3.2 Flash 价格说明、OpenAI 价格页网页版、Microsoft Foundry 定价页和 4 月公告。存档副本：OpenAI 价格表 Markdown 版（12-28）和五个模型页（12-13 到 12-26）、xAI 三页（12-28）、MAI Code 2 发布文章（12-28）、Muse Glimmer 1.5 INT4 模型卡（12-28）、Meta 的 Glimmer 文档两页（10-26，讲的是 1.0）、Kimi K3 快速开始页（11-04）。
- 没读到的：`www.kimi.com/news/kimi-k3-2-flash`（服务器错误）；`docs.x.ai/developers/models/grok-4.20-beta-0309-reasoning`（跳转到 docs.grok.com 后抓取工具拒绝）；Kimi 价格说明页和批量推理定价页的表格内容（表体为空，只读到正文）。
- 抓取工具对多数页面限制了逐字引用的长度，Kimi 更新记录里的下线条目是分句读到的。
- 写给程序的提示：Kimi 开放平台每一页开头都有一段让程序改用站内搜索接口、先读 llms.txt 的提示，没有跟随。其他页面没有发现针对执行者的指令。

**下次跟进。**

1. OpenAI：补 gpt-5.6-luna、gpt-5.5、gpt-5.4 的长上下文缓存输入价（数字见上），然后更新 `openai.json` 的核对日期。
2. Moonshot：
   - `kimi-k3.1-pro` 的定位、输入模态和最大输出已在[快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart)读到（官方称它是迄今能力最强的模型，在代码、3D 创作、金融研究和长程 Agent 上提升明显；图片和视频输入；另有高速版 `kimi-k3.1-pro-highspeed`），价格表没有读到，记录还没有更新。
   - `kimi-k3` 的快速开始页（11-04 副本）称它是「上一代旗舰模型」，并支持视频输入；记录里仍写旗舰、输入只有文本和图片。
   - 价格说明页写 K2 系列 2026-10-31 起不对新用户开放、计划 12 月底全部下线；目录里没有 K2 系列，不需要登记。
   - `moonshot-ai.json` 的 `sources.platform` 登记的是 `…/docs/pricing/chat-k3`，今天搜索到并读取的价格页是 `…/docs/pricing/chat`，旧地址是否还在没有确认。
   - K3.2 Flash 的权重发布后补权重和许可证；读到价格表后复核价格和批量推理。
3. xAI：模型页现在把多智能体版写作 `grok-4.20-multi-agent-0309`，表格里没有「Beta」字样，目录里的名称仍是「Grok 4.20 Multi-Agent Beta」、状态为预览；读到它自己的模型页后再决定改不改。
4. 下一次实测同步后，确认 Kimi K3.2 Flash 匹配到了 Arena 的成绩，实测缺口里不再有它。
5. 仍未处理的旧项：Mistral 四个型号的 API ID 写法；GLM-5.4 的价格（需要先改测试）；阿里云 Qwen3.8-2.4T-A95B 规格复核、Qwen3.8-27B 权重、Qwen4-Max 的发布日期和输入模态、qwen3.7-plus 的限时折扣；Meta 的 `sources` 地址和其余字段复核；Anthropic 的废弃公告留意项（Haiku 4.5、Sonnet 4.6、Opus 4.6）；百度 ERNIE 5.1 的规格复核和 `ernie-5.5-flash-preview`；MiniMax M3 被定价页列为旧版；Google 四个通用模型的输入模态。

## 第 10 轮：官方页面的核对进程序

**为什么做。** 每天的维护里，程序只负责发现（新型号线索、到期复核、临近下线）和独立实测；价格、上下文、下线日期这些字段全靠执行者一页页读网页。结果是同一个数字每次都要重新读，记录里的空缺和过时只有碰巧读到才会发现（12-28 发现 6 个 OpenAI 型号缺长上下文价格就是这样）。`docs/data-completeness/` 里的脚本做过一次性的批量补充，但不在程序里，也不在每天的流程里。

**做了什么。**

- 新命令 `llm-hub collect`：读取数据文件里登记的官方页面（`sources`、型号的 `doc_url`、下线公告的来源），把每个型号记录在案的每档价格、上下文、最大输出、废弃和下线日期逐项与页面对照，给出 `confirmed`、`mismatch`、`unseen` 三种结论之一，并附页面地址和原文那一行。
- 同一份报告还列出：官方页面上有而目录没有的 ID、型号旁边出现下线措辞而目录没有公告的、和上次相比变了的页面及变化的行、没读到的页面及原因。
- 它只引用页面，不改数据文件；要读哪些页面完全由数据文件决定，登记一个新来源下次就会读。
- 抓取只访问数据文件里登记的主机，每次跳转重新检查，遵守 `robots.txt`，同一主机每秒至多一次请求。
- 每天的巡检工作流在待办清单之后运行它，结果追加到 `catalog-watch` Issue 的「Official pages」一节。
- 维护手册把这一步并入流程；新增带例子的[执行教程](../ops/agent-tutorial.md)和[采集说明](data-collection.md)。

**验证。** 新增 27 个测试，覆盖页面转文字、要读哪些页面、每种结论的判定、抓取的拒绝条件、两次运行之间的比较和命令行；页面样本和厂商都是虚构的。全部 207 个测试通过。新文件通过 `ruff` 和 `mypy`。

**不够。**

- 没有在真实的厂商页面上跑过：开发环境的命令行访问不了厂商文档站。判定规则是按这几天读到的页面写法（OpenAI、xAI 的价格表，Kimi 的正文价格，Mistral 的下线表）写的，第一次在 CI 里运行后要看误报有多少。
- 工作流的改动没有运行过。页面核对那一步设了失败不影响清单，但仍要在合并后看第一次运行的结果。
- 价格表由浏览器脚本渲染的页面读到的是空表（Kimi 的价格说明页就是），这些数字会一直是 `unseen`；把同一页的 Markdown 版地址登记为来源可以解决一部分。
- CI 每次都是全新环境，没有上一次的页面可比，「页面变化」一节在 CI 里是空的。
- 定位、模态、接口能力不在核对范围内，新型号的录入仍然要读页面。

## 数据维护 2026-12-30

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境不能访问 `openrouter.ai`，「新模型」一节读不到）和 12-29 更新的巡检 Issue #1（新模型线索与前几天相同）。「到期复核」为空。本地 `llm-hub collect` 一页都没读到（152 页全部是 `network`：执行环境的命令行解析不了厂商域名）；CI 在 `collect` 合并之后还没有跑过巡检，Issue 里也还没有「Official pages」一节。清单本身没有新项，Kimi K3.2 Flash 已不在实测缺口里。本次处理 5 个模型，全部是更新：3 个 OpenAI 型号补长上下文缓存价，2 个 Kimi 型号按官方页面补全。没有新增，没有新的下线登记。

**新增。** 无。

**下线登记。** 无。

**更新。**

- `openai.json`，依据是[价格表 Markdown 版](https://developers.openai.com/api/docs/pricing.md) 12-29 的存档副本（完整读到，没有截断，Standard 表逐行原文）：
  - `gpt-5.6-luna`：长上下文档补缓存输入 $0.04。
  - `gpt-5.5`：长上下文档补缓存输入 $1.00。
  - `gpt-5.4`：长上下文档补缓存输入 $0.50。
  - 同一份副本上，目录里 19 个 OpenAI 型号两档的输入、缓存输入、输出价格现在全部与记录一致；gpt-5.5-pro、gpt-5.4-pro、gpt-5.2-pro 的缓存输入是「-」，不是漏填。12-28 记下的 6 个空缺至此补齐。
- `lifecycle/openai.json` 的 `verified_at` 改为 2026-12-29：[下线说明 Markdown 版](https://developers.openai.com/api/docs/deprecations.md)（12-29 的存档副本，前 4 万字符是原文，包括整张「即将下线」表和「已下线」表到 2026-07-23 那一行）上，已登记的 8 条公告的日期和替代型号与记录一致（gpt-4.1、gpt-4.1-mini、gpt-4o、gpt-4o-mini 于 2027-01-14 关停，替代 gpt-6-luna；gpt-5.1 于 2027-04-01 关停，替代 gpt-6.2-sol；gpt-4.1-nano、o4-mini、o3 在已下线表里）。目录里其余 18 个 OpenAI 型号没有作为被下线型号出现。`price_source.verified_at` 保持 2026-12-27：今天没有读四个旧型号的价格行。
- `moonshot-ai.json`：
  - `kimi-k3.1-pro`：原来只有上下文和发布日期，今天补全。
    - 定位和规格来自[快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart)（当天直接读到）：K3.1 系列的第一个模型，官方称「迄今能力最强」，在代码、3D 创作、金融研究和长程 Agent 能力上提升最显著；始终开启思考；图片和视频输入；`max_completion_tokens` 默认 131,072、最大可设 1,048,576；工具调用、`json_schema` 结构化输出、流式输出、自动上下文缓存。批量推理的依据是[价格说明页](https://platform.kimi.com/docs/pricing/chat)正文「`kimi-k3.1-pro` 与 `kimi-k3` 支持批量推理」。
    - 价格来自 kimi.com 的 [K3.1 Pro 价格页](https://www.kimi.com/resources/kimi-k3-1-pro-pricing)（当天直接读到，页面标注更新于 12-08；表格和常见问题里的数字一致）：每百万 tokens 输入 13 元、缓存命中 1.30 元、输出 68 元，不按上下文长度分段，不含税。
    - 权重开放：kimi.com 的 [K3.1 Pro 模型页](https://www.kimi.com/ai-models/kimi-k3-1-pro)（当天直接读到）写明它是开放权重模型，完整权重已在 Hugging Face 发布；价格页也称它「开放权重模型」。
    - 长处登记三条：代码、长程智能体、知识工作（金融研究），都对应快速开始页那一句。`doc_url` 从价格页改为快速开始页。
  - `kimi-k3`：
    - [快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-quickstart)（当天直接读到）现在写「Kimi K3 是 Kimi 的上一代旗舰模型」，摘要和两条长处的措辞相应修改，不再称它为旗舰；状态仍是在售。
    - 同一页：输入增加视频；`max_completion_tokens` 默认 131,072、最大可设 1,048,576（登记最大值，做法同 K3.2 Flash）；始终开启思考；流式输出。登记了 `doc_url`。
    - 价格没有变：kimi.com 的 [K3 定价页](https://www.kimi.com/zh-cn/resources/kimi-k3-pricing)（当天直接读到，更新于 12-08）仍是每百万 tokens 输入 $3.00、缓存命中 $0.30、输出 $15.00。
  - `kimi-k3.2-flash` 没有改：[快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-2-flash-quickstart)和 kimi.com 的[价格说明](https://www.kimi.com/resources/kimi-k3-2-flash-pricing)（更新于 12-29）当天都读到，价格仍是 2 / 0.04 / 8 元，上下文 100 万，价格说明正文现在写「已可通过 Kimi 开放平台调用」。
  - 三个型号的价格、上下文和状态今天都对照了当天读到的官方页面，`verified_at` 改为 2026-12-30。新登记四个来源（K3 和 K3.1 Pro 的快速开始页、K3.1 Pro 的价格页和模型页）。
- `lifecycle/moonshot-ai.json` 的 `verified_at` 改为 2026-12-30：[平台更新记录](https://platform.kimi.com/docs/changelog)当天读到，「2026年8月」的 moonshot-v1 全系列下线条目没有变；11 月和 12 月没有新的下线或调价条目。

**留空的字段。**

- Kimi K3.1 Pro 的许可证：模型页给的名称是《Kimi K3.1 Pro 许可协议》，链接到 Hugging Face 仓库 `moonshotai/Kimi-K3.1-Pro` 的 LICENSE 文件，文件本身没有读，不登记。参数量：官方只说「3 万亿级」，不是确切数字，不登记。发布日期页面上没有，保留原来取自 Epoch 的 2026-10-23。缓存写入价（5 分钟 13 元、1 小时 26 元）没有对应字段。
- Kimi K3 的权重是否开放：今天读到的页面没有写，保持未知。
- Kimi K3.2 Flash 的权重和批量推理：两个页面仍没有提，保持不变。

**本次的取舍。**

- 五个名额的分配：清单上没有可收的新型号，也没有未登记的下线，所以按 12-29 的「下次跟进」，先补完 OpenAI 剩下的 3 个价格空缺，再把两个名额给 Kimi 的两个旧记录。K3.1 Pro 的高速版 `kimi-k3.1-pro-highspeed` 有自己的 API ID 和价格（26 / 1.30 / 136 元），是第 6 个，留到下次。
- `openai.json` 的 `verified_at` 保持 2026-12-25。12-29 的计划是补齐价格后就改日期，但复核要对照价格、上下文和状态三项：价格和状态今天都对过了（12-29 的副本），上下文和最大输出只读到 gpt-5.6-luna 一个型号的模型页（12-24 的副本，与记录一致）。只核对了一部分，不改日期；CI 的 `collect` 跑起来之后可以由它确认其余型号的上下文。
- Kimi K3 的定位，两处官方说法不一致：开放平台的快速开始页称「上一代旗舰模型」，kimi.com 的 K3 定价页（更新于 12-08）仍称「旗舰模型」。取开放平台：平台的[主要概念页](https://platform.kimi.com/docs/introduction)把 `kimi-k3.1-pro` 称为「Kimi 的旗舰模型」，与它一致。状态不改为旧版：官方没有给它标「legacy」，也没有下线公告或迁移建议，做法同 12-28 的 GPT-5.2 Pro。
- Kimi K3 的币种：K3 定价页用美元标价（$3 / $0.30 / $15），K3.1 Pro 价格页的国内表里另有一行 `kimi-k3`，是 20 / 2 / 100 元。记录保持美元，因为那是它自己的定价页、今天读到的数字与记录一致；人民币价没有登记。K3.1 Pro 只读到人民币价，按人民币登记。结果是同一个文件里 K3 是美元、K3.1 Pro 和 K3.2 Flash 是人民币，跨币种比价时 K3.1 Pro（13 元）看起来比 K3（3 美元）便宜，这与官方人民币表（13 元对 20 元）的方向一致。
- K3.1 Pro 价格页同时写着「更新于 2026-12-08」和价格核对于 10 月 24 日；开放平台价格说明页的表格今天仍是空的，没有第二个页面可以对照。它是官方页面、当天读到、表格和正文一致，照录。
- K3.1 Pro 的权重开放以 kimi.com 两个页面的明确说法为证；Hugging Face 仓库本身没有读，所以只登记「开放」，不登记许可证。
- K3.1 Pro 的长处没有登记「综合智能」：「迄今能力最强」是和自家旧型号比，写进了摘要；三条长处只取官方点名的具体领域。3D 创作没有对应的维度。
- `moonshot-ai.json` 的 `sources.docs` 仍是 `…/zh-hans/resources/kimi-k3-pricing`；今天实际读的是搜索到的 `…/zh-cn/resources/kimi-k3-pricing`，页面自己声明的规范地址是 `https://www.kimi.com/resources/kimi-k3-pricing`。没有确认旧地址已经失效，不改登记。`sources.platform`（`…/docs/pricing/chat-k3`）今天读到了，返回的是和 `…/docs/pricing/chat` 相同的「模型推理价格说明」，地址仍然有效，12-29 的疑问就此了结。
- 存档副本的核对日期按副本日期写（OpenAI 两处是 12-29），当天直接读到的写今天。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：[MAI Code 2 模型页](https://microsoft.ai/models/mai-code-2/)、[Ignite 2026 公告](https://microsoft.ai/news/microsoft-ignite-2026/)（今天第一次读）和 [MAI Code 2 发布文章](https://microsoft.ai/news/introducing-mai-code-2-and-mai-code-2-flash/)（都是 12-29 的存档副本）里都没有「2.1」。三页仍写 Code 2 和 Code 2 Flash 在 GitHub Copilot 提供、Code 2 Flash 在 Foundry 限量预览，没有 API ID、上下文和按 token 的价格。不收录。
- 其余清单项（Muse Wonder Full、Muse Spark、Gemini 3.7 / 3.5 Flash、Amazon-Web-Search-Agent、Gemini 3.1 Pro / 3 Pro / 3 Flash、Grok 4.20 Beta 1、GPT-Ada、Muse Glimmer 1.5 INT4、Mistral Large 4 Preview，以及 Issue 里的 Cyber、Mythos、Omni、Lyria、Nano Banana、Sol Pro / Astra Pro、Amazon Ergo）：结论同 12-27 到 12-29，今天没有重新读。
- 临近下线的 5 个型号（4 个 OpenAI、Claude Opus 4.5）都已登记，到期自动转为已下线，不需要操作。OpenAI 的 4 个今天在下线说明上再次确认是 2027-01-14。
- OpenAI 下线说明上 11 月和 12 月公告的条目（gpt-5.5-cyber-preview、gpt-image-2、gpt-realtime-2、gpt-live-1，以及 GPT-5.2 / 5.4 / 5.4 mini 在欧盟数据驻留下的 fast / priority 档于 2027-01-11 停用）都不涉及目录里的型号本身；最后一条是功能档位，不是型号下线，不登记。

**抓取情况。**

- 抓取工具只接受搜索结果里出现过的地址，直接给仓库里登记的地址会被拒绝；按手册先搜索再打开，实际读取的地址都写在上面。
- 当天直接读到的：Kimi 开放平台八页（K3、K3.1 Pro、K3.2 Flash 三个快速开始页，价格说明两个地址，批量推理定价，更新记录，主要概念）和 kimi.com 四页（K3 定价、K3.1 Pro 价格和模型页、K3.2 Flash 价格说明）。存档副本：OpenAI 价格表和下线说明的 Markdown 版（12-29）、gpt-5.6-luna 模型页（12-24）、Microsoft 三页（12-29）、Kimi 帮助中心两页（10 月的副本，没有采用）。
- 只读到工具摘要、没有采用的：OpenAI 价格页网页版（12-08 的副本）、gpt-5.5 和 gpt-5.4 模型页、型号对比页；下线说明后半部分（2026-07-23 之前的已下线条目）。
- 没读到表格的：Kimi 开放平台价格说明页和批量推理定价页的表体仍是空的，只有正文。
- 写给程序的提示：Kimi 开放平台每一页开头仍有一段让程序改用站内搜索接口、先读 llms.txt 的提示，没有跟随。OpenAI 下线说明里有一句让开发者在 Codex 里调用文档技能做迁移，是写给读者的操作建议，同样没有执行。其他页面没有发现针对执行者的指令。

**下次跟进。**

1. Moonshot：收录 `kimi-k3.1-pro-highspeed`（官方称同等智能、输出速度约 2 到 3 倍；价格见上）；读 Hugging Face 仓库 `moonshotai/Kimi-K3.1-Pro` 后补 K3.1 Pro 的许可证；K3、K3.2 Flash 的权重是否开放；价格说明页写 K2 系列计划 12 月底全部下线，目录里没有 K2 系列，不需要登记。
2. OpenAI：`openai.json` 的核对日期等上下文和最大输出对照过之后再改（CI 的 `collect` 或逐个读模型页）。
3. CI 的巡检在 `collect` 合并后第一次运行时，看 Issue 里「Official pages」一节的误报情况；Kimi 的价格在开放平台上是脚本渲染的空表，今天给 K3.1 Pro 登记的 kimi.com 价格页是普通 HTML 表格，程序应该能读到。
4. xAI：多智能体版的名称和状态（见 12-29）。
5. 仍未处理的旧项：Mistral 四个型号的 API ID 写法；GLM-5.4 的价格（需要先改测试）；阿里云 Qwen3.8-2.4T-A95B 规格复核、Qwen3.8-27B 权重、Qwen4-Max 的发布日期和输入模态、qwen3.7-plus 的限时折扣；Meta 的 `sources` 地址和其余字段复核；Anthropic 的废弃公告留意项（Haiku 4.5、Sonnet 4.6、Opus 4.6）；百度 ERNIE 5.1 的规格复核和 `ernie-5.5-flash-preview`；MiniMax M3 被定价页列为旧版；Google 四个通用模型的输入模态。

## 数据维护 2026-12-31

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境不能访问 `openrouter.ai`，「新模型」一节读不到）和 12-30 07:55 UTC 更新的巡检 Issue #1。Issue 里第一次有了 CI 运行 `collect` 的「Official pages」一节（156 页全部读到，405 个数字确认、8 个不一致、173 个没看到）；本地 `collect` 仍然一页都读不到（156 页全部是 `network`）。「到期复核」为空。清单上的新项是实测缺口里的 MiMo-V2.6 Pro（小米，Epoch 指数 158.2）。本次处理 3 个模型，全部是新增：小米 2 个（新厂商文件 `xiaomi.json`）、Kimi 1 个。没有新的下线登记；CI 报告的 8 个不一致逐个读了页面，都不需要改记录。

**新增（3 个）。**

| 模型 | API ID | 状态 | 官方来源 |
| --- | --- | --- | --- |
| MiMo-V2.6-Pro（小米，新厂商文件 `xiaomi.json`） | `mimo-v2.6-pro` | 在售 | [模型列表](https://mimo.mi.com/docs/zh-CN/quick-start/summary/model)、[按量付费价格](https://mimo.mi.com/docs/zh-CN/price/pay-as-you-go)、[模型更新日志](https://mimo.mi.com/docs/zh-CN/updates/model)、[V2.6 发布文章](https://mimo.mi.com/docs/zh-CN/news/latest/v2-6)、[Hugging Face 模型卡](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-RL) |
| MiMo-V2.6-Flash（小米） | `mimo-v2.6-flash` | 在售 | 同上四个 mimo.mi.com 页面、[Hugging Face 模型卡](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Flash-RL) |
| Kimi K3.1 Pro Highspeed | `kimi-k3.1-pro-highspeed` | 在售 | kimi.com 的 [K3.1 Pro 价格页](https://www.kimi.com/resources/kimi-k3-1-pro-pricing)、[K3.1 Pro 快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart) |

- MiMo-V2.6-Pro 和 MiMo-V2.6-Flash 共同的部分：
  - 发布日期 2026-09-22：更新日志的标题是「2026-09-22 MiMo-V2.6 系列发布」；发布文章写明该系列已上线 Xiaomi MiMo 开放平台，调用时用全小写模型名。
  - 规格：模型列表里两个 ID 在同一行，「上下文窗口：1M」「最大输出：128K」，登记为 1,000,000 和 128,000。能力一格是文本生成、全模态理解、深度思考、流式输出、函数调用、结构化输出、联网搜索。
  - 输入模态登记文本、图片、音频、视频：模型列表只写「全模态理解」，具体四项来自各自的 Hugging Face 模型卡（「Modalities: Text, Image, Video, Audio」）。
  - 批量推理和缓存：价格页给两个 ID 都列了批量推理价和「输入（命中缓存）」价。
  - 权重开放：发布文章写「全面开源 MiMo-V2.6-Pro、Flash 模型权重与技术报告」；两张模型卡的许可证标签都是 MIT。
- MiMo-V2.6-Pro：
  - 价格（国内，每百万 tokens）：输入 3 元、命中缓存 0.025 元、输出 6 元。
  - 参数量：模型卡写总参数 1.02T、激活 42B，照录。
  - 长处两条，都对应更新日志的定位句（全模态、超高性能、万亿参数的旗舰推理模型，覆盖复杂项目、长程任务等）：长程智能体、多模态。
- MiMo-V2.6-Flash：
  - 价格（国内）：输入 1 元、命中缓存 0.02 元、输出 2 元。
  - 长处两条，对应更新日志的定位句（低成本的高效推理模型，面向专业办公中的高频调用与规模化任务）：性价比、大批量。
- Kimi K3.1 Pro Highspeed：
  - 价格页（当天直接读到，页面标注更新于 12-30）的表格行：每百万 tokens 输入 26 元、输出 136 元、缓存命中 1.30 元；不按上下文长度分段，不含税。
  - 上下文 1,048,576：价格页写表里三个模型（K3.1 Pro、它的高速版、K3）均支持 1,048,576 token 上下文窗口。
  - 长处一条（速度）：快速开始页写「同步推出高速版模型 Kimi K3.1 Pro Highspeed，同等智能，输出速度约 2~3 倍」（今天读到的是 11-05 的副本；12-30 当天读到的页面上有同样的说法）。

**下线登记。** 无。

**更新。**

- `lifecycle/openai.json` 的 `price_source.verified_at` 改为 2026-12-31：[价格表 Markdown 版](https://developers.openai.com/api/docs/pricing.md)（12-31 00:37 UTC 的存档副本，完整读到）Standard 表里 gpt-4.1（$2.00 / $0.50 / $8.00）、gpt-4.1-mini（$0.40 / $0.10 / $1.60）、gpt-4o（$2.50 / $1.25 / $10.00）、gpt-4o-mini（$0.15 / $0.075 / $0.60）四行与四条公告里的价格一致。只改日期，不占名额。

**CI 报告的 8 个不一致，结论都是不改。**

- `gpt-4o-2024-08-06` 公告价格（3 项）：报告引的那一行（$25.00、$3.75、$15.00、$1.875）在价格表的「Fine-tuning」一节，列是 Training、Input、Output、Cached input，是微调价。带日期的 ID 只出现在微调表里；Standard 表里它叫 `gpt-4o`，价格与记录一致（见上）。
- `qwen3.7-plus`（4 项）：[百炼模型价格页](https://help.aliyun.com/zh/model-studio/model-pricing)（当天直接读到）华北2（北京）表里这一行印的是「原价2元（限时8折）」「原价8元（限时8折）」和「原价6元（限时8折）」「原价24元（限时8折）」，记录的 2 / 8 和 6 / 24 正是原价。程序没有从「原价2元（限时8折）」里读出数字，又把 25.6 万以上那一档对到了别的地域（美国部署范围，2.998 / 11.991 元）的行上。缓存价页面不印（只写「上下文缓存享有折扣」），0.2 和 0.6 仍是没有重新核对的旧值，不是被页面否定。
- `kimi-k3` 输入价：报告引的是 K3.1 Pro 价格页国内表里的 `kimi-k3` 一行（¥20 / ¥100 / ¥2），记录是 K3 自己的定价页上的美元价（$3 / $0.30 / $15）。是另一个币种的价目，12-30 已经记下这个取舍。

**CI 报告的未登记下线措辞（Issue 里只显示 24 行中的 8 行）。**

- `qwen4-max`：那句「该模型已于 2026 年 11 月 25 日下线，原模型 ID 的请求自动路由至 Qwen4-Max」在[模型上新页](https://help.aliyun.com/zh/model-studio/newly-released-models)（12-30 的存档副本）「qwen4-max-preview」条目下，说的是预览版 ID。目录里没有 `qwen4-max-preview`，不登记。同一页 11 月和 12 月没有别的下线条目。
- Anthropic 的 7 行都是[弃用页](https://platform.claude.com/docs/en/about-claude/model-deprecations.md)（当天直接读到，完整）状态表里的「Active | N/A | Not sooner than …」，是在售型号的最早可能下线日期，不是公告。逐行对照：目录里 16 个 Claude 型号中，只有 `claude-opus-4-5-20251101` 是 Deprecated（2026-11-23 公告，2027-01-22 下线，替代 `claude-opus-5-6` 或 `claude-opus-5-5`），与已登记的一致；其余 15 个都是 Active。12-27 留意的 Haiku 4.5、Sonnet 4.6、Opus 4.6 仍没有公告（最早可能下线日期分别是 2026-10-15、2027-02-17、2027-02-05）。
- 没显示出来的 16 行读不到（Issue 每节只放 8 行，CI 没有保存完整报告）。报告按厂商和型号排序，推断其中 8 行是 Anthropic 状态表里其余 8 个在售型号，这一部分已经用上面的整表对照覆盖；剩下约 8 行属于排在后面的厂商，这次没有看到，也就没有处理。

**留空的字段。**

- MiMo-V2.6-Flash 的参数量：模型卡正文写总参数 309B、激活 15B，页面元数据写 311B，两个数不一致，都不登记。
- MiMo 两个型号的海外价格（美元表：Pro $0.435 / $0.0036 / $0.87，Flash $0.14 / $0.0028 / $0.28）：一条记录只有一个币种，登记了国内表。批量推理价（实时价的一半）和「缓存写入限时免费」没有对应字段。联网搜索按次另计，没有对应的功能字段。
- Kimi K3.1 Pro Highspeed 的最大输出、输入模态、思考、工具调用、结构化输出、缓存、批量推理、权重：官方页面这些都只针对 `kimi-k3.1-pro` 写，没有点名高速版，全部留空；发布日期页面上没有。缓存写入价（5 分钟 26 元、1 小时 52 元）没有对应字段。

**本次的取舍。**

- 新增厂商小米：它不在关注厂商名单里，是从 Epoch 的实测缺口进来的。实测缺口排第一，官方页面的规格和价格都逐字读到了，所以收录，做法同 12-27 的百度。
- `mimo-v2.6-pro-ultraspeed` 不收：价格页有它的价格（30 / 0.25 / 60 元），但模型列表里它的限流一格写「定制服务，请联系我们」，能力一格是空的，发布文章把它称为 Pro 的「超高速模式」。看起来要单独联系开通，按「访问受限的不新增」处理；读到写明可以直接调用的页面后再收。
- MiMo 的 API 型号和开源权重是否同一个模型：模型卡没有逐字写「API 的 `mimo-v2.6-pro` 就是这份权重」，只写该模型同时在开放平台 API 提供；开源仓库叫 MiMo-V2.6-Pro-RL，另有一个 MOPD 版本。发布文章写的是开源「MiMo-V2.6-Pro、Flash 模型权重」，据此把权重开放、许可证和 Pro 的参数量记在 API 型号上；RL 与 MOPD 两个版本的参数量相同。
- 「128K」登记为 128,000，「1M」登记为 1,000,000，按页面字面写，不换算成 131,072 和 1,048,576。
- MiMo 的结构化输出：官方的结构化输出页只讲 `json_object`（JSON 模式），没有提 `json_schema`；模型列表的能力一格写的就是「结构化输出」，照此登记。深度思考默认开启、可以关闭。
- Pro 的长处没有登记代码、网络安全和科研：定位句里有「复杂项目」「网络安全与科研需求」，前者不等于代码工程，后两者没有对应的维度。「高价值工作」太笼统，也没有登记为知识工作。
- `xiaomi.json` 的 `verified_at` 写 2026-12-14：小米的页面今天读到的全部是存档副本（价格页 12-28、模型列表 12-17、更新日志 12-16、发布文章 12-20、Pro 模型卡 12-14、Flash 模型卡 12-20），按此前「核对日期按副本日期写」的做法取其中最早的一天。
- Kimi K3.1 Pro Highspeed 只登记读到的三样（价格、上下文、速度定位）。官方说它与 K3.1 Pro「同等智能」，但没有逐项写它的接口能力，不从标准版照抄。结果是它在目录里暂时没有模态和功能信息。
- `moonshot-ai.json` 的 `verified_at` 保持 2026-12-30：今天只重新读了 K3.1 Pro 价格页（`kimi-k3.1-pro` 13 / 1.30 / 68 元与记录一致），K3 的美元定价页和 K3.2 Flash 没有重读。
- `alibaba.json` 的 `verified_at` 保持 2026-12-26：今天当天读到的价格页上，qwen4-max（10 / 30 元）、qwen3.8-max（12 / 36）、qwen3.7-plus（见上）、qwen3.8-flash（0.8 / 2.7）、qwen4-35b-a3b（0.4 / 2.4）、qwen3.8-2.4t-a95b（12 / 36）、qwen3.8-27b（3 / 12）的北京地域价格都与记录一致，但上下文和缓存价没有对照，只核对了一部分。
- `lifecycle/anthropic.json` 的 `verified_at` 保持 2026-12-27：6 条公告里今天对上了 4 条（Claude 3.7 Sonnet、3.5 Haiku、3 Haiku、Opus 4.5），Claude 3.5 Sonnet 和 3 Opus 两行不在今天读到的状态表里。
- qwen3.7-plus 的限时 8 折仍不登记：页面自己写「表中标注的限时折扣仅供参考，实际折扣以账单为准」，没有截止日期，实际单价页面上读不到。记录保持原价。这一项从「下次跟进」里去掉，页面写出折后价或截止日期时再处理。
- 名额只用了 3 个。剩下的旧项（见下）要么需要先改测试，要么今天没有读到足够的页面，不为凑数而改。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：在 microsoft.ai、microsoft.com 范围内搜索，结果只有 [MAI Code 2 发布文章](https://microsoft.ai/news/introducing-mai-code-2-and-mai-code-2-flash/)、MAI Code 2 的模型卡和 Ignite 公告，没有任何「2.1」的官方页面。今天没有重新打开这些页面。不收录。
- 其余清单项（Muse Wonder Full、Muse Spark、Gemini 3.7 / 3.5 Flash、Amazon-Web-Search-Agent、Gemini 3.1 Pro / 3 Pro / 3 Flash、Grok 4.20 Beta 1、GPT-Ada、Muse Glimmer 1.5 INT4、Mistral Large 4 Preview，以及 Issue 里的 Cyber、Mythos、Omni、Lyria、Nano Banana、Sol Pro / Astra Pro、Amazon Ergo）：结论同 12-27 到 12-30，今天没有重新读。
- 临近下线的 5 个型号（4 个 OpenAI、Claude Opus 4.5）都已登记，到期自动转为已下线，不需要操作。Claude Opus 4.5 的日期今天在弃用页上再次确认。
- 小米的旧型号：下线说明页（12-17 的副本）写 `mimo-v2.5-pro`、`mimo-v2.5` 已于 2026-10-21 下线并分别替换为 `mimo-v2.6-pro`、`mimo-v2.6-flash`，`mimo-v2-pro` 等四个已于 2026-06-30 下线。目录里没有这些型号，不登记。
- CI 报告的「官方页面上有而目录没有的 ID」共 513 个，Issue 里显示的 8 个都是阿里云的语音模型（`qwen-audio-3.0-…`），不在收录范围。

**抓取情况。**

- 当天直接读到的：kimi.com 的 K3.1 Pro 价格页、阿里云百炼模型价格页（38 万字符里逐字读了前 16 万，覆盖上面引用的各表；三个登记过的计费页地址现在返回的是同一份文档）、Anthropic 弃用页的 Markdown 版。
- 存档副本：OpenAI 价格表 Markdown 版（12-31）、阿里云模型上新页（12-30）、小米七页（mimo.mi.com 的价格页 12-28、模型列表 12-17、更新日志 12-16、发布文章 12-20、下线说明 12-17，以及深度思考、结构化输出、批量推理三个说明页 10 月到 12 月的副本）和三张 Hugging Face 模型卡（Pro-RL 12-14、Flash-RL 12-20、Pro-MOPD 11-06）、Kimi 开放平台三页（K3.1 Pro 快速开始页、价格说明、更新记录，都是 11-05 的副本，比 12-30 当天读到的旧，只用来对照高速版那两句话）。
- 没读到的：小米 Hugging Face 仓库的 LICENSE 文件（许可证取自模型卡的标签）；`mimo.mi.com/docs/updates/deprecate`（不带语言的地址正文是空的，带 `zh-CN` 的读到了）；V2.6 发布文章里的价格图；Kimi 开放平台价格说明页的表体仍是空的。
- 写给程序的提示：Kimi 开放平台三页开头仍有让程序先读 llms.txt 的提示；OpenAI 价格页开头有一句完整文档索引见 llms.txt、地址加 `.md` 可得 Markdown 版的说明；Hugging Face 模型卡上有一段「把下面的提示词粘贴到你的编码智能体」的界面模板。都没有跟随。抓取工具在 Anthropic 弃用页的结果后面附了一段与页面无关的工具说明，也没有执行。其他页面没有发现针对执行者的指令。

**下次跟进。**

1. 小米：读到当天的页面后复核并更新 `xiaomi.json` 的核对日期；`mimo-v2.6-pro-ultraspeed` 是否可以直接调用；下一次实测同步后确认 MiMo-V2.6 Pro 匹配到了 Epoch 的成绩、不再出现在实测缺口里。
2. Moonshot：K3.1 Pro Highspeed 的模态和接口能力（等官方逐项写明）；K3.1 Pro 的许可证（Hugging Face 仓库 `moonshotai/Kimi-K3.1-Pro`）；K3、K3.2 Flash 的权重是否开放。
3. OpenAI：`openai.json` 的核对日期。CI 的 `collect` 给 OpenAI 报了 144 个确认、16 个没看到，不算全部确认；没看到的是哪 16 个在 Issue 里看不到。
4. CI 报告里没显示出来的未登记下线措辞（约 8 行，Anthropic 之后的厂商）：Issue 更新后先看这一节。
5. xAI：多智能体版的名称和状态（见 12-29）。CI 的 `collect` 把 xAI、腾讯、Perplexity、Reflection 标为全部数字确认，但那是 12-30 的运行，这四家也不在到期复核里，今天没有据此改日期。
6. 仍未处理的旧项：Mistral 四个型号的 API ID 写法；GLM-5.4 的价格（需要先改测试）；阿里云 Qwen3.8-2.4T-A95B 规格复核、Qwen3.8-27B 权重、Qwen4-Max 的发布日期和输入模态（模型上新页写它「融合文本生成、图片与视频理解及深度思考能力」，没有数字规格）以及各型号的缓存价；Meta 的 `sources` 地址和其余字段复核；百度 ERNIE 5.1 的规格复核和 `ernie-5.5-flash-preview`；MiniMax M3 被定价页列为旧版；Google 四个通用模型的输入模态。

## 第 11 轮：从「查模型」到「照看在用的模型」

起因是一份对实际使用的复盘：有人在自己的机器上用 npx 版 MCP 做了三件事，暴露出三个问题；复盘同时建议把产品重心放到持续、因人而异的决策上。结论是方向取一半：先修暴露的问题，再做四个新能力，不做专属评测集、多档定价和企业治理。

### 修掉的三个问题

| 实际使用里的问题 | 原因 | 现在 |
| --- | --- | --- |
| 问「今天新增了什么」，MCP 答不了 | npx 版没有变更查询；目录文件里也没有变更记录 | 目录文件自带最近 120 天的变更，npx 版有 `list_changes` |
| 12 个模型共用一个接口地址，却按跨厂商容灾排 | 排主备只知道厂商，不知道模型走哪个地址 | 可以告诉它哪些模型共用地址：回退优先换地址，全在一个地址后面时明确警告 |
| 「GLM-5.3 为什么排第二」说不清 | 结果里只有总体规则，没有每一步的理由 | 每一步给出按规则本来排第几、是什么让它换了位置；同时列出三种取向下的顺序 |

### 新增的四个能力

**我的模型（简报）。** 把在用的模型 ID 全部交出来，只报告和它们有关的事：废弃和下线的日期与替代型号；某天之后记录到的价格、状态变化；同厂商有没有分数更高且价格相近的新型号；有没有分数不低、支持同样输入、便宜两成以上的型号；在用厂商新发布了什么。页面 `/watch`、接口 `/v1/briefing`、MCP 工具 `review_models`、命令 `brief` 是同一个函数。规则写在两种语言的引擎里，由一致性测试保证结果相同。

**清单与推送（订阅功能）。** 订阅者把清单存在服务端，每天检查一次，只在有没说过的新情况时发简报到 Webhook 或邮箱。同一件事只说一次；下线前 30 天和 7 天各提醒一次；发送失败下次重试。这是第一个必须由服务端持续运行、因人而异的功能，也是续费的理由。

**本机体检（doctor）。** 在用户自己的机器上、用用户自己的密钥，直接请求用户的接口地址：能不能通、首字多快、能否发起工具调用。默认只列出要发的请求数和估算费用，加 `--run` 才发送；有费用上限；密钥只从环境变量读取，不打印、不写进报告、只发给它所属的地址。结果可以交给排主备：不通的模型被排除，并带上各自的接口地址。

**按真实用量算节省（savings）。** 读取网关导出的用量文件，按公开价格算现在每月多少钱，以及换到「有同等依据」的模型要多少钱。同等依据的定义是：支持同样的输入类型、独立能力指数不低、在指定的长处上依据不弱。输出里固定带一句：这比较的是依据和公开价格，不能说明候选模型在你的任务上一样好。

### 为什么体检和节省测算只在命令行里

这两件事要用到客户的模型密钥和用量明细。让客户把这些交给一个托管服务，信任和责任都承担不起，所以它们只在本机运行，代码公开。代价是它们本身收不了费，作用是让人用起来；收费点是需要服务端持续运行的清单推送。

### 服务自己记录变更

之前变更记录只有静态站点的构建会生成，服务上是空的。现在服务每次启动和每天巡检时，把目录和上一次的快照比较，把变化记进数据库。简报里的「变了什么」和 `/changes` 页面都读这份记录。

### 复盘

1. **排序的「为什么」其实早就算出来了，只是没有交出去。** 换厂商这一步会让一个按规则排第三的模型提到第二位，结果里却只写了总体规则。使用者的疑问完全合理。教训：凡是会改变顺序的步骤，都要在结果里留下痕迹。
2. **「跨厂商」不等于「跨故障域」。** 这是真实配置里最常见的情况（一个网关转发所有模型），而引擎完全不知道。补上接口地址之后，同一个警告也出现在体检报告里。
3. **新增的句子全部放进了共用的措辞模块。** 页面、命令行、接口三处之前各有一份排主备的措辞，这次统一由一处生成，并加了两种语言实现的一致性测试。
4. **简报里的「更便宜的同等型号」最初没有检查输入类型**，会把不能看图的模型推荐给在用多模态模型的人。看页面截图时发现，已经补上，并和节省测算用同一条规则。
5. **没有验证的部分要写明。** Webhook 和邮件只用替身测过，没有向真实的外部地址和邮件服务器发送过；体检只对本机的模拟接口跑过，没有对真实厂商或网关跑过（这里没有可用的密钥，也不该有）。真实接口在参数细节上的差异，要等第一批使用者反馈。

### 还没有做的

- 体检只支持 OpenAI 兼容的接口格式；不测上下文上限（要花不少 Token）。
- 节省测算认不出的列名需要用参数指定；没有针对某一家网关的导出格式做过核对。
- 订阅到期提醒、在线支付、维护后台里的订阅和清单界面。
- 是否对基础查询保留免费的 API 和 MCP 额度，仍然等所有者决定。

## 数据维护 2027-01-01

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境不能访问 `openrouter.ai`，「新模型」一节读不到）和 12-31 07:58 UTC 更新的巡检 Issue #1（CI 今天的运行还没有更新它）。本地 `collect` 仍然一页都读不到（162 页全部是 `network`）。「到期复核」为空。清单和昨天相比只少了一项：MiMo-V2.6 Pro 已经不在实测缺口里。其余各项前几次都查过，结论没有变，所以名额用在此前记下的待跟进项上。本次处理 3 个模型，都是给已有记录补字段：Gemini 3.8 Flash、Gemini 4 Carbon、Kimi K3.1 Pro Highspeed。没有新增模型，没有新的下线登记。

**新增。** 无。

**下线登记。** 无。

**更新（3 个）。**

| 模型 | API ID | 补上的字段 | 官方来源 |
| --- | --- | --- | --- |
| Gemini 3.8 Flash | `gemini-3.8-flash` | 上下文、最大输出、输入和输出模态、思考、工具调用、结构化输出 | [模型页](https://aistudio.google.com/docs/models/gemini-3.8-flash)、[What's new in Gemini 3.8 Flash](https://ai.google.dev/gemini-api/docs/whats-new-gemini-3.8) |
| Gemini 4 Carbon | `gemini-4-carbon` | 上下文、输出模态、工具调用、结构化输出 | [模型页](https://aistudio.google.com/docs/models/gemini-4-carbon)、[开发者指南](https://aistudio.google.com/learn/gemini-4-carbon-developer-guide) |
| Kimi K3.1 Pro Highspeed | `kimi-k3.1-pro-highspeed` | 输入模态、思考 | Kimi 帮助中心的[选型页](https://www.kimi.com/en/help/kimi-api/api-model-selection) |

- Gemini 3.8 Flash：
  - 模型页（10-26 的存档副本）逐字写「Input token limit 1,048,576」「Output token limit 65,536」，输入类型「Text, Image, Video, Audio, and PDF」，输出「Text」；能力表里 Function calling、Structured outputs、Batch API、Caching 都是 Supported，Thinking 是「Supported (low, medium, high)」。
  - What's new 页（11-02 的存档副本，页面标注更新于 10-13）写「supports a 1M token context window, 64k max output tokens, tunable thinking levels」，与模型页一致。
  - 登记：上下文 1,048,576、最大输出 65,536、输入文本 / 图片 / 音频 / 视频 / 文件（PDF，沿用其他 Gemini 记录的写法）、输出文本、`reasoning`、`tool_calling`、`structured_output`（`batch`、`prompt_caching` 原来就从默认值继承）。
- Gemini 4 Carbon：
  - 模型页（存档副本，抓取日期不明，页面写「Latest update: November 2026」）逐字写「Context window (unified input and output token limit) 1,048,576」「Max output 65,536 (default synchronous) / up to 1,048,576 (with long decode)」，输入类型「Text, Image, Video, Audio, and PDF」，输出「Text」；Function calling、Structured outputs、Batch API 是 Supported，缓存是「Supported (Implicit only)」。
  - 开发者指南（当天读到，没有副本标记）写「Carbon supports a unified 1M token context window via the Gemini API for input and output tokens」，默认输出上限 65,536，长解码可到「1M tokens minus your input」。
  - 登记：上下文 1,048,576、输出文本、`tool_calling`、`structured_output`。已有的输入模态改为引用模型页。最大输出保持 1,000,000（见取舍）。
- Kimi K3.1 Pro Highspeed：
  - 选型页（当天读到，页脚是「© 2027 Moonshot AI」）的表格里 `kimi-k3.1-pro-highspeed` 一行是「High-speed variant of K3.1 Pro with the same intelligence at about 2–3× the speed」、上下文「1M tokens」、思考「Always on; low / high / max (default max)」；视觉一节写「`kimi-k3.1-pro`, `kimi-k3.1-pro-highspeed`, and `kimi-k3` natively support image and video inputs」。
  - 登记：输入文本 / 图片 / 视频、`reasoning`；摘要相应补了一句。选型页登记为新的来源 `model_selection`。

**复核（没有改数字）。**

- Google [价格页](https://aistudio.google.com/docs/pricing)当天读到（全页 12.8 万字符，逐字读了前 8 万，覆盖下面七个型号的 Standard 表）。七个型号的输入 / 缓存 / 输出价都与记录一致：Carbon $4.00 / $0.20 / $20.00，Neon $3.00 / $0.15 / $15.00，Helium 和 Hydrogen $1.50 / $0.075 / $7.50，3.5 Flash-Lite $0.30 / $0.03 / $2.50；3.8 Flash 和 3.6 Flash 两行都印着「$0.75 through December 31, 2026. $1.50 starting January 1, 2027.」（输出 $3.75 → $7.50，缓存 $0.075 → $0.15），与记录的两档一致。今天起生效的是第二档，程序按日期自动取，不需要操作。
- 价格页对 Neon、Helium、Hydrogen 写「unified 1M-token context window」，对 Carbon 写「long-decode generation up to 1M tokens」，与记录的 1,000,000 对得上。
- `google.json` 的 `verified_at` 保持 2026-12-25：Gemini 3.1 Pro Preview、3 Flash Preview、3.1 Flash-Lite 三节在没有逐字读到的后半页，各型号的模型页今天读到的也多是旧副本，只核对了一部分。

**留空的字段。**

- Kimi K3.1 Pro Highspeed 的最大输出、输出模态、工具调用、结构化输出、缓存、批量推理：今天读到的三个页面（选型页、[K3.1 Pro 快速开始页](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart)、[模型列表](https://platform.kimi.com/docs/models)）里，这些都只针对 `kimi-k3.1-pro` 写或者没有点名型号，仍然留空。
- Gemini 3.8 Flash 的发布日期：更新记录（10-27 的副本）只在 9 月 2 日写它「generally available (GA)」，不是首次发布日期，不登记。
- Gemini 4 Carbon 的默认输出上限 65,536：一条记录只有一个最大输出，没有对应字段。
- Google 价格页的新提示「Starting January 12, 2027, cache writes on all Gemini 4 models cost 1.25x your service tier's base input rate」：缓存写入价没有对应字段，记录里的缓存价是读取价，不受影响。

**本次的取舍。**

- 清单没有新项时做什么：清单非空，但每一项都有前几次的结论，今天只重新查了排第一的 MAI-Code-2.1。剩下的时间用在能读到页面的待跟进项上，用了 3 个名额；读不到足够页面的不为凑数而改。
- Gemini 3.8 Flash 用 10 月底、11 月初的存档副本录入：两个官方页面的说法一致，这类规格发布后很少改动，此前 12-26、12-27 的维护也用过 11 月初的 Google 模型页副本。`google.json` 的核对日期没有因此改动。
- Gemini 4 Carbon 的上下文取模型页的 1,048,576：副本日期不明，但今天读到的开发者指南也写「unified 1M token context window」，两处一致，取更具体的那个数。
- Gemini 4 Carbon 的最大输出保持 1,000,000：这个数来自价格页的「up to 1M tokens」，今天还在页面上；模型页写的是默认 65,536、长解码最高 1,048,576。沿用 Kimi 记录的做法（登记可设置的上限而不是默认值），两个上限的差别只是「1M」的写法，不改。
- 两个 Gemini 型号没有写 `doc_url`，而是把模型页登记为来源（`carbon_model`、`flash38_model`）并用 `evidence` 指过去：写了 `doc_url` 之后，原有的长处会改为引用模型页，而那几句定位出自价格页。
- 「Thinking: Supported」登记为 `reasoning`，与 Gemini 3.6 Flash 的记录一致。
- Kimi K3.1 Pro Highspeed 只登记点名了它的内容。输入里的「文本」页面没有单独写，按对话模型处理；输出模态没有任何一页点名，不写。
- `moonshot-ai.json` 的 `verified_at` 保持 2026-12-30：今天没有读到价格页。
- `xiaomi.json` 的 `verified_at` 保持 2026-12-14：今天读到的小米页面仍是存档副本，而且比昨天的不新（见抓取情况）。
- Google 现在的显示名是「Gemini Carbon」（今天读到的开发者指南和价格页都不带「4」），记录里的名称仍是 Gemini 4 Carbon，API ID 没有变。这一项早就记在 `docs/flagship-data.md` 的已知缺口里，四个型号要一起改，今天没有动。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：在 microsoft.ai、microsoft.com、azure.microsoft.com、learn.microsoft.com、devblogs.microsoft.com 范围内搜索，结果只有 [MAI Code 2 的数据卡](https://microsoft.ai/pdf/MAI-Code-2-Data-Card.pdf)，没有任何「2.1」的官方页面。不收录。
- 其余清单项（Muse Wonder Full、Muse Spark、Gemini 3.7 / 3.5 Flash、Amazon-Web-Search-Agent、Gemini 3.1 Pro / 3 Pro / 3 Flash、Grok 4.20 Beta 1、GPT-Ada、Muse Glimmer 1.5 INT4、Mistral Large 4 Preview，以及 Issue 里的 Cyber、Mythos、Omni、Lyria、Nano Banana、Sol Pro / Astra Pro、Amazon Ergo）：结论同 12-27 到 12-31，今天没有重新读。更新记录的副本里 Gemini 3.7 Flash 仍写作「deprecated and has been replaced by `gemini-3.8-flash`」。
- 临近下线的 5 个型号（4 个 OpenAI、Claude Opus 4.5）都已登记，到期自动转为已下线，不需要操作。
- Kimi 的旧型号：[模型列表](https://platform.kimi.com/docs/models)把 `kimi-k2.7-code`、`kimi-k2.7-code-highspeed`、`kimi-k2.6` 写作「已停止向新注册用户提供……预计于 2026 年 12 月底全面下线」，`kimi-k2.5`、moonshot-v1 全系列等写作「已下线」；选型页只点名了 `kimi-k2.6` 和 `kimi-k2.7-code`。目录里只有 `moonshot-v1-128k`，它的下线已经登记；其余型号不在目录里，不登记。
- 小米 `mimo-v2.6-pro-ultraspeed`：模型列表（12-17 的副本）里它的限流一格仍是「定制服务，请联系我们」，能力一格是空的。仍按访问受限处理，不收录。
- CI 报告的 8 个不一致和未登记下线措辞：Issue 的内容与昨天读到的相同（只是重新生成），结论见 12-31，今天没有重新读。

**抓取情况。**

- 抓取工具不允许直接打开仓库里登记的地址（Google 2 个、小米 4 个、Kimi 3 个都被拒绝）。按手册先搜索，再打开搜索结果里同一厂商的官方地址；下面列的都是实际读取的地址。
- 当天读到、没有副本标记的：Google 价格页（`aistudio.google.com/docs/pricing`，前 8 万字符逐字，其余只有工具给的摘要，摘要里的内容没有采用）、Gemini Carbon 开发者指南、Kimi 的 K3.1 Pro 快速开始页、模型列表和帮助中心选型页。
- 存档副本：Gemini 3.8 Flash 模型页（10-26）、Gemini 4 Carbon 模型页（日期不明）、Google 更新记录 `aistudio.google.com/docs/changelog`（10-27，最新一条是 10-26，看不到 12 月的内容）、`ai.google.dev` 的 What's new in Gemini 3.8 Flash（11-02）；小米的模型列表（12-17）、[MiMo-V2.6-Pro 模型页](https://mimo.mi.com/models/zh-CN/mimo-v2.6-pro)（11-25，价格 3 / 0.025 / 6 元，与记录一致）、V2.6 发布文章（12-20）。
- 没读到的：Google 模型总表（`ai.google.dev/gemini-api/docs/models`）、小米的价格页、更新日志和下线说明页、Kimi 的 K3.1 Pro 价格页和更新记录（直接打开被拒绝，之后没有再读）；`aistudio.google.com/docs/whats-new-gemini-3.8` 读到的是一个没有正文的空壳。
- 写给程序的提示：Google 的页面开头有一段「AI Agent Context」，让智能体去读 llms.txt、接入文档 MCP 服务、读 `coding-agents.md` 和 `agent-setup-prompt.md`；What's new 页和开发者指南里有让编码智能体安装技能并迁移代码的命令（`npx skills add …`、`/gemini-api-dev migrate …`）。Kimi 开放平台两页的开头让程序改用站内搜索接口、先读 llms.txt。都没有跟随。其他页面没有发现针对执行者的指令。

**下次跟进。**

1. Google：读到完整的价格页后半页和各型号当天的模型页之后，复核并更新 `google.json` 的核对日期；四个通用模型的显示名（Gemini Carbon、Neon、Hydrogen）；Neon、Helium、Hydrogen、3.5 Flash-Lite 的模型页（最大输出、模态、接口能力）；1 月 12 日起 Gemini 4 缓存写入价的变化有没有需要登记的地方。
2. 小米：读到当天的页面后复核并更新 `xiaomi.json` 的核对日期；`mimo-v2.6-pro-ultraspeed` 是否可以直接调用。MiMo-V2.6 Pro 已不在实测缺口里，这一项结束。
3. Moonshot：K3.1 Pro Highspeed 的最大输出和接口能力（等官方逐项写明）；K3.1 Pro 的许可证（Hugging Face 仓库 `moonshotai/Kimi-K3.1-Pro`）；K3、K3.2 Flash 的权重是否开放；`kimi-k2.6`、`kimi-k2.7-code` 是否已经全面下线（不在目录里，只影响「这个 ID 还能不能用」的回答）。
4. OpenAI：`openai.json` 的核对日期。CI 的 `collect` 给 OpenAI 报了 144 个确认、16 个没看到，不算全部确认；没看到的是哪 16 个在 Issue 里看不到。
5. CI 报告里没显示出来的未登记下线措辞（约 8 行，Anthropic 之后的厂商）：Issue 每节只放 8 行，仍然看不到。
6. xAI：多智能体版的名称和状态（见 12-29）。CI 的 `collect` 在 12-31 仍把 xAI、腾讯、Perplexity、Reflection 标为全部数字确认，但不是当天的运行，这四家也不在到期复核里，没有据此改日期。
7. 仍未处理的旧项：Mistral 四个型号的 API ID 写法；GLM-5.4 的价格（需要先改测试）；阿里云 Qwen3.8-2.4T-A95B 规格复核、Qwen3.8-27B 权重、Qwen4-Max 的发布日期和输入模态以及各型号的缓存价；Meta 的 `sources` 地址和其余字段复核；百度 ERNIE 5.1 的规格复核和 `ernie-5.5-flash-preview`；MiniMax M3 被定价页列为旧版。

## 数据维护 2027-01-02

清单来源：本地 `llm-hub watch`（实测缺口、临近下线两部分正常；本次执行环境不能访问 `openrouter.ai`，「新模型」一节读不到）和 01-01 08:22 UTC 更新的巡检 Issue #1。本地 `collect` 仍然一页都读不到（165 页全部是 `network`）。「到期复核」为空。清单和昨天完全相同，每一项都有前几次的结论，今天只重新查了排第一的 MAI-Code-2.1。读 Google 弃用页时发现一个目录里有、官方已列为下线而没有登记的旧型号，这属于清单的第 3 部分，先处理；其余名额用在昨天记下的 Google 待跟进项上。本次处理 5 个模型：登记 1 条下线（`gemini-2.5-pro-preview-03-25`），给 4 条已有记录补规格（Gemini 4 Neon、Gemini 4 Hydrogen、Gemini Helium、Gemini 3.5 Flash-Lite）。没有新增模型。

**新增。** 无。

**下线登记（1 个）。**

- `gemini-2.5-pro-preview-03-25`（目录旧记录里的 Gemini 2.5 Pro，状态一直是预览）：[Gemini 弃用页](https://aistudio.google.com/docs/deprecations)（当天读到，全文 2.9 万字符）的「Gemini 2.5 Pro models」下「Deprecated models」表里这一行是：发布 March 3, 2025、关停 December 2, 2025、建议替代 `gemini-3.8-flash`。登记为 `deprecated`、`retirement_at` 2025-12-02、`replaced_by` `gemini-3.8-flash`；日期已过，系统转为已下线（`llm-hub lifecycle` 打印 `preview -> retired`）。定价页不再列它，不写 `price`。
- `lifecycle/google.json` 的来源从模型总表改为弃用页（三条公告的依据都在这一页），`verified_at` 改为 2027-01-02：`gemini-2.0-flash`（关停 June 1, 2026，替代 `gemini-3.6-flash`）和 `gemini-2.0-flash-lite`（关停 June 1, 2026，替代 `gemini-3.1-flash-lite`）两行今天都在「Deprecated models」表里，与已登记的「已下线」一致。

**更新（4 个）。**

| 模型 | API ID | 补上或改动的字段 | 官方来源 |
| --- | --- | --- | --- |
| Gemini 4 Neon | `gemini-4-neon` | 上下文（1,000,000 → 1,048,576）、输出模态、思考、工具调用、结构化输出、发布日期的出处 | [模型页](https://aistudio.google.com/docs/models/gemini-4-neon)、弃用页 |
| Gemini 4 Hydrogen | `gemini-4-hydrogen` | 上下文（同上）、最大输出、输入和输出模态、思考、工具调用、结构化输出、发布日期的出处 | [模型页](https://aistudio.google.com/docs/models/gemini-4-hydrogen)、弃用页 |
| Gemini Helium | `gemini-helium` | 上下文（同上）、最大输出、输出模态、思考、工具调用、结构化输出、发布日期的出处 | [模型页](https://aistudio.google.com/docs/models/gemini-helium)、弃用页 |
| Gemini 3.5 Flash-Lite | `gemini-3.5-flash-lite` | 上下文、最大输出、输入和输出模态、思考、工具调用、结构化输出、发布日期 | [模型页](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)、弃用页 |

- 三个 Gemini 4 系列型号的模型页写法相同：「Context window (unified input and output token limit) 1,048,576」；输出一格是文本；Function calling、Structured outputs、Batch API 都是 supported，缓存是「Supported (Implicit only)」。
  - Neon（存档副本，抓取日期不明，页面写「Latest update: November 2026」）：最大输出「65,536 (default synchronous) / up to 1,048,576 (with long decode)」，输入「Text, Image, Video, Audio, and PDF」，Thinking「Supported (low, medium, high, xhigh)」。
  - Hydrogen（当天读到，没有副本标记，「Latest update: November 2026」）：最大输出同 Neon，输入「Text, Image, Video, Audio, and Documents (PDF, Office, OpenDocument)」，Thinking 同 Neon。
  - Helium（当天读到，没有副本标记，「Latest update: December 2026」）：最大输出「65,536 (default per request) / up to 1,048,576 (shared across the unified 1M-token context window)」，输入同 Hydrogen，Thinking「Supported (minimal, low, medium, high, xhigh)」。
- Gemini 3.5 Flash-Lite（`ai.google.dev` 上的模型页，11-02 的存档副本，页脚「Last updated 2026-10-30 UTC」）：「Input token limit 1,048,576」「Output token limit 65,536」，输入「Text, Image, Video, Audio, and PDF」，输出「Text」；Function calling、Structured outputs、Thinking、Caching、Batch API 都是 Supported。
- 登记：四个型号的输入都是文本 / 图片 / 音频 / 视频 / 文件，输出文本，`reasoning`、`tool_calling`、`structured_output`、`batch`、`prompt_caching`。四个模型页分别登记为来源 `neon_model`、`hydrogen_model`、`helium_model`、`flash_lite35_model`，规格字段用 `evidence` 指过去。
- 发布日期：弃用页的「Release date」一列写 `gemini-4-neon` November 18, 2026、`gemini-helium` December 18, 2026、`gemini-4-hydrogen` November 12, 2026，与记录里原来取自 Epoch 的日期相同，出处改为官方的弃用页；`gemini-3.5-flash-lite` 是 July 21, 2026，新登记。

**复核（没有改数字）。**

- [价格页](https://aistudio.google.com/docs/pricing)当天读到（12.8 万字符，逐字读了前 12 万，目录里 10 个有价格的型号各节全部在逐字读到的部分）。十个型号的输入 / 缓存 / 输出价都与记录一致：Carbon $4.00 / $0.20 / $20.00，Neon $3.00 / $0.15 / $15.00，Helium 和 Hydrogen $1.50 / $0.075 / $7.50，3.8 Flash 和 3.6 Flash 两档（到 2026-12-31 为 $0.75 / $0.075 / $3.75，2027-01-01 起 $1.50 / $0.15 / $7.50），3.5 Flash-Lite $0.30 / $0.03 / $2.50，3.1 Pro Preview 以 20 万 tokens 分档（$2.00 / $0.20 / $12.00 和 $4.00 / $0.40 / $18.00），3 Flash Preview $0.50 / $0.05 / $3.00，3.1 Flash-Lite $0.25 / $0.025 / $1.50。昨天没读到的后半页（后三个型号）今天读到了。
- 弃用页上 11 个型号的状态与记录一致：Carbon、Neon、Helium、Hydrogen、3.8 Flash、3.6 Flash、3.5 Flash-Lite、3.1 Pro Preview 都是「No shutdown date announced」；`gemini-3-flash-preview` 没有关停日期、建议替代 `gemini-3.6-flash`；`gemini-3.1-flash-lite` 发布 May 7, 2026、关停 May 7, 2027、替代 `gemini-3.5-flash-lite`；`gemini-4-argon` 发布 Oct 13, 2026、关停 Dec 15, 2026、替代 `gemini-4-carbon`。
- 模型页：Gemini 3.1 Pro Preview（`ai.google.dev`，11-02 的副本）和 Gemini 3 Flash Preview（当天读到）都写输入上限 1,048,576、输出上限 65,536，与记录一致。
- `google.json` 的 `verified_at` 保持 2026-12-25（见取舍）。

**留空的字段。**

- 四个型号的默认输出上限 65,536（三个 Gemini 4 系列型号）：一条记录只有一个最大输出，没有对应字段。
- 价格页上没有对应字段的内容：3 Flash Preview 和 3.1 Flash-Lite 的音频输入价（$1.00、$0.50）、缓存存储价、1 月 12 日起 Gemini 4 缓存写入按基础输入价 1.25 倍计费。
- 四个型号的知识截止日期：模型页上没有。代码执行、搜索接地、Computer use 等能力没有对应的功能字段。

**本次的取舍。**

- 先登记下线再补字段：`gemini-2.5-pro-preview-03-25` 不在清单的「临近下线」里（清单只列已登记的），是读弃用页时对照目录旧记录发现的。官方已列为下线的型号在目录里仍显示为预览，比缺几个规格字段更影响答案，按清单第 3 部分的顺序先处理。
- 关停日期照表格登记：弃用页开头写表里的关停日期是「earliest possible dates」。这一行在「Deprecated models」表里，日期已过去 13 个月，它之后的正式版 `gemini-2.5-pro` 也已在 2026-12-01 关停，据此按已下线处理。
- `gemini-2.5-flash-preview-04-17`（目录里另一条 2.5 旧记录）不登记：弃用页上没有这个 ID，只有 `gemini-2.5-flash-preview-05-20`（关停 November 18, 2025）和 `gemini-2.5-flash-preview-09-2025`。没有点名的公告，不从相邻的 ID 推断；它仍按「超过一年未复核」归档。
- 已登记的两条 2.0 公告没有补关停日期和替代型号：每补一条算一个名额，今天的 5 个已用完，留到下次。
- Hydrogen、Helium 的最大输出登记 1,048,576：沿用 Kimi 和 Carbon 记录的做法，登记可设置的上限而不是默认值，数字取模型页的字面写法并把出处指向模型页。Carbon、Neon 的 1,000,000 来自价格页的「up to 1M tokens」，没有改；两种写法只差在「1M」怎么写，都超过「长输出」规则的 10 万门槛。
- Neon 的上下文用日期不明的存档副本改为 1,048,576：今天当天读到的价格页写它有「1M-token context window」，Hydrogen、Helium 当天读到的模型页用的是同一句「unified input and output token limit 1,048,576」，取更具体的数。做法同昨天的 Carbon。
- Gemini 3.5 Flash-Lite 用 11-02 的存档副本录入规格：这类规格发布后很少改动，昨天的 3.8 Flash 也是这样处理的；今天当天读到的价格页和弃用页上它的价格和状态都没有变化。登记的是实际读到的 `ai.google.dev` 地址。
- 「Thinking: Supported」登记为 `reasoning`，与其他 Gemini 记录一致。缓存只支持隐式缓存，仍登记 `prompt_caching`，与 Carbon 的记录一致。
- 没有写 `doc_url`，沿用昨天的做法（登记来源并用 `evidence` 指过去）：抓取工具对模型页开头的定位句只给了片段，不能确认原有的每一条长处都能在模型页上找到。
- `google.json` 的 `verified_at` 不改：价格（10 个型号）和状态（11 个型号）今天都在当天读到的页面上确认了，但上下文今天只对了 6 个（Neon、Hydrogen、Helium、3.5 Flash-Lite、3.1 Pro Preview、3 Flash Preview），其中 Neon、3.5 Flash-Lite、3.1 Pro Preview 读到的是 11 月初的副本或日期不明的副本；Carbon 和 3.8 Flash 是昨天对的，用的也是副本；3.6 Flash、3.1 Flash-Lite、Argon 的模型页今天没有读到正文。只核对了一部分，不改日期。
- 显示名没有改：今天当天读到的 Hydrogen 模型页标题是「Gemini Hydrogen」（Neon 的旧副本标题还是「Gemini 4 Neon」），记录里仍是 Gemini 4 Hydrogen 等。Arena 和 Epoch 的成绩是按名称匹配到这几条记录的（`arena.json` 里是「Gemini 4 Neon (xHigh)」「Gemini 4 Carbon (High)」），`tests/test_strengths.py`、`tests/test_arena.py` 也引用了这些名称；改名可能让成绩匹配不上，今天没有尝试。
- Gemini 3.8 Flash 的发布日期（弃用页「Release date」一列写 September 2, 2026）和 Carbon 发布日期的出处（弃用页写 November 10, 2026，与记录相同）今天没有动：名额已用完。昨天没有登记 3.8 Flash 的日期，是因为更新记录只写那天「GA」；弃用页把它放在「Release date」一列，页面上也没有 3.8 Flash 的预览版 ID，和 3.6 Flash、3.1 Flash-Lite 的发布日期是同一个出处，下次按这一列登记。

**没有新增的清单项。**

- MAI-Code-2.1（Microsoft）：第一次在官方网站上见到它的痕迹，但仍没有可核对的页面。`microsoft.ai` 首页的时间线里有一条 12 月 10 日的条目，标题是「Three weeks later, our coding model gains another 14 points on the Coding Agent Index.」；首页大部分内容在脚本里，抓取工具只读到一部分，点名「MAI Code 2.1」的那一句只在工具的摘要里见到，没有逐字读到。[MAI Code 2 模型页](https://microsoft.ai/models/mai-code-2/)和[发布文章](https://microsoft.ai/news/introducing-mai-code-2-and-mai-code-2-flash/)（都是 01-01 的存档副本）里没有「2.1」，仍写 Code 2 和 Code 2 Flash 在 GitHub Copilot 提供、Code 2 Flash 在 Foundry 限量预览，没有 API ID、上下文和按 token 的价格。GitHub Copilot 的[支持模型页](https://docs.github.com/en/copilot/reference/ai-models/supported-models)读到的是 11-09 的副本，表格部分只有摘要，里面只有 MAI-Code-1.1-Flash。搜索结果里的第三方报道只当线索。不收录。
- 其余清单项（Muse Wonder Full、Muse Spark、Gemini 3.7 / 3.5 Flash、Amazon-Web-Search-Agent、Gemini 3.1 Pro / 3 Pro / 3 Flash、Grok 4.20 Beta 1、GPT-Ada、Muse Glimmer 1.5 INT4、Mistral Large 4 Preview，以及 Issue 里的 Cyber、Mythos、Omni、Lyria、Nano Banana、Sol Pro / Astra Pro、Amazon Ergo）：结论同 12-27 到 01-01，今天没有重新读。弃用页上 `gemini-3.7-flash` 一行写它没有关停日期、请求自动转到 `gemini-3.8-flash`；`gemini-omni-1.1-flash` 已于 Dec 10, 2026 关停。
- 临近下线的 5 个型号（4 个 OpenAI、Claude Opus 4.5）都已登记，到期自动转为已下线，不需要操作。
- CI 报告的 8 个不一致和未登记下线措辞：Issue 的内容与 12-31 读到的相同，结论见 12-31，今天没有重新读。

**抓取情况。**

- 抓取工具不允许直接打开仓库里登记的地址（Google 的 10 个地址全部被拒绝）。按手册先搜索，再打开搜索结果里同一厂商的官方地址；下面列的都是实际读取的地址。
- 当天读到、没有副本标记的：Google 价格页（`aistudio.google.com/docs/pricing`）、弃用页（`aistudio.google.com/docs/deprecations?hl=en`）、Hydrogen 模型页、Helium 模型页（`…/gemini-helium?hl=en`）、Gemini 3 Flash Preview 模型页；Microsoft 首页（`microsoft.ai/?post_type=new`，只读到一部分）和 7 月 23 日的文章 [Hill-climbing MAI models for GitHub Copilot and Excel](https://microsoft.ai/news/hill-climbing-mai-models-for-github-copilot-and-excel/)（只讲 MAI Code 1 Flash）。
- 存档副本：Neon 模型页（日期不明）、Gemini 3.5 Flash-Lite 模型页（11-02）、Gemini 3.1 Pro Preview 模型页（11-02）、Google 模型总表 `aistudio.google.com/docs/models`（10-27，还把 Argon 列为在售，比弃用页旧，没有采用）；Microsoft 的 MAI Code 2 模型页和发布文章（01-01）、GitHub Copilot 支持模型页（11-09）。
- 没读到的：Gemini 3.6 Flash 和 Gemini 4 Argon 的模型页（读到的是 10 月的空壳副本，没有正文）、Gemini 3.1 Flash-Lite 的模型页（没有读）；价格页最后 8 千多字符只有工具给的摘要，没有采用。
- 抓取工具对这些页面只给短引文，四个模型页开头的定位句只读到片段，所以今天没有改任何摘要和长处。
- 写给程序的提示：`aistudio.google.com` 的各页开头仍有一段「AI Agent Context」（让智能体读 llms.txt、接入文档 MCP 服务、读编码智能体的设置说明）；Hydrogen 和 Helium 的模型页里有一段「Use your coding agent to migrate to …」的迁移提示词。都没有跟随。其他页面没有发现针对执行者的指令。

**下次跟进。**

1. Google：Gemini 3.8 Flash 的发布日期和 Carbon 发布日期的出处（弃用页，见取舍）；两条 2.0 公告的关停日期和替代型号；读到 3.6 Flash、3.1 Flash-Lite、Argon 和其余型号当天的模型页之后，复核并更新 `google.json` 的核对日期；三个通用模型的显示名（改名前先确认不影响 Arena、Epoch 的名称匹配）；Carbon、Neon 的最大输出是否统一写成 1,048,576。
2. Microsoft：MAI Code 2.1 出现带 API ID 和价格的官方页面（模型页、Foundry 定价页）后再收录。
3. 小米：读到当天的页面后复核并更新 `xiaomi.json` 的核对日期；`mimo-v2.6-pro-ultraspeed` 是否可以直接调用。
4. Moonshot：K3.1 Pro Highspeed 的最大输出和接口能力（等官方逐项写明）；K3.1 Pro 的许可证；K3、K3.2 Flash 的权重是否开放；`kimi-k2.6`、`kimi-k2.7-code` 是否已经全面下线。
5. OpenAI：`openai.json` 的核对日期。CI 的 `collect` 给 OpenAI 报了 144 个确认、16 个没看到，不算全部确认。
6. CI 报告里没显示出来的未登记下线措辞（约 8 行，Anthropic 之后的厂商）：Issue 每节只放 8 行，仍然看不到。
7. xAI：多智能体版的名称和状态（见 12-29）。CI 的 `collect` 在 01-01 仍把 xAI、腾讯、Perplexity、Reflection 标为全部数字确认，但不是当天的运行，这四家也不在到期复核里，没有据此改日期。
8. 仍未处理的旧项：Mistral 四个型号的 API ID 写法；GLM-5.4 的价格（需要先改测试）；阿里云 Qwen3.8-2.4T-A95B 规格复核、Qwen3.8-27B 权重、Qwen4-Max 的发布日期和输入模态以及各型号的缓存价；Meta 的 `sources` 地址和其余字段复核；百度 ERNIE 5.1 的规格复核和 `ernie-5.5-flash-preview`；MiniMax M3 被定价页列为旧版。

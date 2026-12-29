# 官方页面采集：`llm-hub collect`

这篇说明采集模块做什么、做到什么粒度、不做什么。怎么在一次维护里使用它，见[维护手册](../ops/data-maintenance.md)和[执行教程](../ops/agent-tutorial.md)。

## 一句话

`llm-hub collect` 读取数据文件里登记的官方页面，把目录里已经记录的数字逐项和页面对照，并报告页面上有而目录没有的东西。它只引用页面，不改任何数据文件。

```bash
uv run llm-hub collect --json var/collect.json --markdown var/collect.md
uv run llm-hub collect --provider xai --provider openai      # 只看某几家
uv run llm-hub collect --page https://…/pricing=saved.md      # 核对一份存到本地的页面，不联网
```

`var/` 不进版本库，报告写在那里不会被把关脚本当成越界改动。

## 采集到什么粒度

| 环节 | 命令 | 粒度 | 结果去哪 |
| --- | --- | --- | --- |
| 发现新型号 | `llm-hub watch` | 型号 ID（来自公开索引和独立实测，只是线索） | 待办清单 |
| 到期复核、临近下线 | `llm-hub watch` | 厂商文件、型号 | 待办清单 |
| 独立实测 | `llm-hub sync-measurements` | 型号 × 基准 | 自动写入 `data/measurements/` |
| 状态按日期生效 | `llm-hub lifecycle` | 型号 | 自动生效 |
| **官方页面** | **`llm-hub collect`** | **字段：每个型号的每档输入价、缓存价、输出价、上下文、最大输出、废弃和下线日期** | **核对报告，带页面地址和原文那一行** |
| 页面变化 | `llm-hub collect` | 页面，以及变化的行 | 核对报告 |
| 定位、模态、接口能力、新型号的全部字段 | 没有程序 | 无 | 由执行者读页面后写入 |

`collect` 读哪些页面完全由数据文件决定，不需要另外配置：

- `data/flagships/<厂商>.json` 里 `sources` 的每个官方来源（`kind` 是 `independent` 的不读）；
- 每个型号的 `doc_url`；
- `data/lifecycle/<厂商>.json` 的 `source` 和 `price_source`。

在数据文件里登记一个新来源，下一次运行就会读它。

## 报告里有什么

每个记录在案的数字得到三种结论之一：

| 结论 | 含义 | 该做什么 |
| --- | --- | --- |
| `confirmed` | 在官方页面上看到了这个数 | 不用做；报告给出了地址和那一行 |
| `mismatch` | 页面上这个型号所在的表格行，在对应的列里印着别的数 | 打开页面读那一行：要么记录过时了，要么那一行说的是别的档位、地区或模式 |
| `unseen` | 读到的页面上没有找到 | 不是记录有错的证据；需要时用别的办法读页面 |

`confirmed` 另带一个依据，从强到弱：

- `column`：数字在该型号表格行里、表头对得上的那一列（例如表头含 Input 的列里是 `$2.00`）；
- `line`：数字在只提到这一个型号的那一行里；
- `page`：数字在这个型号自己的文档页（它的 `doc_url`）上、提到该字段名的那一行里。

报告还有四个小节：

- **Ids on official pages that the catalog does not hold**：页面上出现、以本厂商型号前缀开头、目录里没有的 ID。只是线索，很多是图像、语音、向量模型或带日期的快照。
- **Deprecation wording next to a model with no notice on record**：某个型号所在的行出现了废弃、下线一类的词，而目录里没有它的公告。
- **Pages that changed since the last run**：和上一次运行相比文字变了的页面，以及新增和消失的行。上一次的文字存在 `var/`，换一台机器就没有可比的对象（CI 每次都是全新环境，所以这一节在 CI 里总是空的）。
- **Pages not read**：没读到的页面和原因。

`has_findings` 只在出现 `mismatch` 或未登记的下线措辞时为真。未收录的 ID 太容易误报，不算。

一家厂商「Every number confirmed = yes」表示它所有未下线型号的全部记录数字这一次都在页面上看到了。

## 怎么判断一行说的是哪个型号

- 用 API ID 和 `offerings_extra` 里的别名匹配，边界严格：`gpt-5.5` 不会从 `gpt-5.5-pro` 里读出来。型号名称也匹配，但同一页上只要出现过 ID，就只认 ID 所在的行。
- 表格行说的是**第一格**里的那个型号，其余格子里的型号（替代型号、对比对象）不算。
- 不是表格的行必须只提到一个型号，否则不用来核对。
- 多档定价时，某一行印的是该型号另一档的价格，就不算这一档的 `mismatch`。
- 价格带货币符号时必须和记录的币种一致；`128K` 同时按 128,000 和 131,072 理解，`1M` 按 1,000,000 和 1,048,576，`100 万` 按 1,000,000；日期认 `2027-01-14`、`January 14, 2027`、`2027年1月14日` 等写法。

## 不做什么

- **不写数据文件。** 录入和修改仍由执行者判断，由 `scripts/maintenance_gate.py` 把关。理由和 `OfficialDocumentConnector` 一样：不从正文推断事实，宁可留空，不要写错。
- **不读定位。** `strengths`、`summary`、模态、接口能力不在核对范围内。
- **不执行脚本。** 价格表由浏览器脚本渲染的页面（例如表体在源码里是空的），读到的就是空的，相关数字会是 `unseen`。
- **不绕过拦截。** 站点拒绝、`robots.txt` 不允许、被代理或防火墙挡住的页面，如实记在「Pages not read」里。

## 抓取时守的规矩

- 只访问该厂商数据文件里登记过的主机，只用 HTTPS；解析到非公网地址的主机拒绝访问。
- 每一次跳转都重新检查，跳到未登记主机的请求不会发出。
- 遵守站点的 `robots.txt`；同一主机两次请求之间至少间隔 1 秒；一次运行里某个主机连不上，就不再试它的其他页面。
- 只接受 HTML、Markdown 和纯文本，超过 `LLM_HUB_MAX_FETCH_BYTES` 的响应丢弃。
- 一个页面读不到不影响其他页面，也不会让任何记录变成 `mismatch`。

这些检查需要本机能直接解析域名。在只能通过代理出网、本机解析不了域名的环境里，页面会以 `network` 记为未读；这时用执行者自己的抓取工具读页面，或者把存下来的页面交给 `--page`。

## 在哪里运行

- **CI**：`.github/workflows/catalog-watch.yml` 每天在待办清单之后运行一次，结果以「Official pages」一节追加到 `catalog-watch` Issue 里（每节最多 8 行）。这一步失败不影响清单。
- **本机或服务器**：直接运行上面的命令。
- **联网受限的云端环境**：命令照常运行，读不到的页面会列出来；CI 那份报告在 Issue 里可以直接读。

## 代码在哪

| 文件 | 负责什么 |
| --- | --- |
| `src/llm_hub/connectors/pages.py` | 下载一个页面（主机检查、跳转、`robots.txt`、节奏），把 HTML 或 Markdown 变成一行行文字，表格行保留格子和表头 |
| `src/llm_hub/pipeline/collect.py` | 从数据文件得出要读的页面和要核对的数字，判断每个数字的结论，记住页面文字以便比较，生成报告 |
| `src/llm_hub/cli.py` | `collect` 子命令 |
| `tests/test_collect.py`、`tests/fixtures/collect/` | 规则的测试；页面样本和厂商都是虚构的，所以修正真实目录不会让测试失败 |

要支持新的页面写法（新的表头用词、数字或日期格式），改 `collect.py` 顶部的 `_COLUMNS`、`_SCALES` 和 `date_spellings`，并在测试里加一个样本。

# 以服务方式运行：网页免费，API 与 MCP 按年订阅

这份文件给部署和运营这个服务的人用：数据怎么收到后端、订阅怎么开通和续费、上线前要做哪些决定。

## 现在有两种形态

| | 静态站点（GitHub Pages） | 服务（本文件） |
| --- | --- | --- |
| 页面上的查询 | 浏览器下载整份目录，在本地计算 | 浏览器把表单发给后端，后端计算，只返回这次答案用到的内容 |
| 数据文件 | 公开的 `api/*.json` | 不提供 |
| REST `/v1`、MCP `/mcp` | 没有 | 需要订阅密钥 |
| 命令行 `npx … llm-hub` | 读公开的数据文件 | 用密钥从服务读取 |

两种形态用同一套页面和同一套决策规则。服务端用 `catalog/engine.py`，浏览器用 `static/engine.js`，由一致性测试保证结果相同。

## 数据在后端是什么意思

- **页面不再拿到整份目录。** 每个页面带一个签名的短期令牌，页面脚本把查询发到 `/web/query`，返回值里只有这次答案展示的模型（选型最多 8 个，对比最多 4 个，比价表只有名称、ID 和价格档位）。
- **`/web/…` 不是 API。** 它只回答本站页面：需要页面令牌（默认 12 小时有效）、只接受同源请求、按访问者地址限流（默认每分钟 120 次）。
- **`/v1` 和 `/mcp` 需要密钥。** 生产环境（`LLM_HUB_ENVIRONMENT=production`）默认要求密钥；也可以用 `LLM_HUB_REQUIRE_API_KEY` 显式开关。

### 这些挡不住什么

1. **仓库是公开的。** `src/llm_hub/data/` 里的数据文件任何人都能在 GitHub 上读到，也能自己部署一份不收费的服务。要让数据真正只在后端，需要把仓库设为私有（或把数据目录移到私有仓库）。这是所有者的决定，影响见下面「上线前要做的决定」。
2. **网页是免费的。** 有人愿意写爬虫模拟浏览器，仍然能一页一页地抓。令牌、同源校验和限流抬高了成本，但不是访问控制。
3. **静态站点在切换之前仍然公开数据文件。** 切换方法见「关掉静态站点的数据文件」。

## 订阅：只有一种方案，按年

- 一个订阅对应一个客户，从开通起一年。密钥属于订阅：订阅有效，密钥就能用。
- **付款在服务之外完成**（转账、发票、收款链接都可以）。收到款后，你用命令行或管理接口记一笔：开通或续费。服务本身不接支付。
- 续费：还没到期就续，在原到期日上加一年；已经过期或被取消的，从续费当天起算一年。续费后原密钥继续可用。
- 密钥只在创建时显示一次，库里只存它的哈希。丢了或泄露了就换一个，旧的立即失效，期限不变。

### 命令

在运行服务的机器上（容器里是 `docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec api llm-hub …`）：

```bash
llm-hub subscription create buyer@example.com --name "Acme" --note "发票 2027-001"
llm-hub subscription list
llm-hub subscription renew buyer@example.com      # 也可以用订阅 ID
llm-hub subscription cancel buyer@example.com
llm-hub subscription new-key buyer@example.com    # 换密钥
```

同样的操作也有管理接口，需要 `X-Admin-Key`（`LLM_HUB_ADMIN_API_KEY`）：

| 调用 | 作用 |
| --- | --- |
| `GET /admin/api/subscriptions` | 全部订阅：状态、到期日、密钥前缀、最近 30 天请求数 |
| `POST /admin/api/subscriptions` | 开通，正文 `{"email": "...", "name": "...", "note": "..."}`，返回密钥 |
| `POST /admin/api/subscriptions/{id}/renew` | 续一年 |
| `POST /admin/api/subscriptions/{id}/cancel` | 立即停用 |
| `POST /admin/api/subscriptions/{id}/keys` | 换密钥 |

### 客户看到的

- 请求头 `X-API-Key: <密钥>`（也接受 `Authorization: Bearer <密钥>`），REST 和 MCP 相同。
- `401`：没带密钥或密钥无效。`402`：订阅到期或被取消。`429`：超过每分钟上限。
- 每个响应带 `X-Subscription-Expires`；`GET /v1/subscription` 返回方案、到期日、剩余天数和用量。
- 命令行和 npx 版 MCP：设置 `LLM_HUB_API_URL` 和 `LLM_HUB_API_KEY`。密钥只会发给 `LLM_HUB_API_URL` 这个地址。
- 页面 `/pricing` 说明方案。价格和联系方式来自 `LLM_HUB_SUBSCRIPTION_PRICE` 和 `LLM_HUB_SUBSCRIPTION_CONTACT`（邮箱或链接）；不填时页面写「联系我们获取报价」。

## 部署

需要一台有公网地址的机器、一个域名，以及 Docker。

```bash
cp deploy/.env.example deploy/.env        # 填域名、两个随机密钥、价格和联系方式
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

这会启动四个容器：PostgreSQL（订阅、用量、清单和变更记录存在这里）、服务本身、每天运行一次的 `notifier`（记录目录变化并推送简报）、Caddy（自动申请 HTTPS 证书，是唯一对外的入口）。首次启动自动建表并载入目录数据。

- **更新数据或代码**：`git pull` 后重新执行上面的 `up -d --build`。启动时会按仓库里的数据文件更新目录，订阅不受影响。
- **已有数据库升级**：在容器里执行 `alembic upgrade head`（新增了订阅、用量、变更记录和清单几张表）。全新部署不需要。
- **备份**：只有 `postgres-data` 卷里的订阅和用量是不可再生的；目录数据随时可以从仓库重建。
- **只能跑一个服务进程**：限流计数在进程内存里，多进程或多实例会各算各的。

## 关掉静态站点的数据文件

服务上线后，在 GitHub 仓库的 Settings → Secrets and variables → Actions → Variables 里新建变量：

```
LLM_HUB_SERVICE_URL = https://你的域名
```

下一次构建起，GitHub Pages 上的每个页面都变成跳转到服务上的同一页面，`api/*.json` 等数据文件不再发布，线上冒烟测试自动停止。删掉这个变量就恢复原样。

## 上线前要做的决定

这些只有所有者能做，代码里没有替你决定：

1. **价格和收款方式。** 填进 `deploy/.env`。
2. **仓库是否转为私有。** 不转：数据仍可从 GitHub 读到，订阅卖的是「免部署、持续更新、稳定可用」。转：按 GitHub 的规则，私有仓库使用 Pages 需要付费方案（以官方说明为准）；`npx -y github:yunbaozhou/llm-hub` 对外人失效，需要把 `bin/` 发布到 npm（它不含数据，只是读取服务的客户端）；每日数据同步的工作流仍可运行，用量计入私有仓库的 Actions 额度。
3. **许可证。** 现在是 MIT，任何人可以自行部署。是否保留由你决定。
4. **服务条款和隐私说明。** 服务会保存订阅者的邮箱、每个密钥每天的请求数和最近使用时间；页面查询不入库，但服务器的访问日志里有访问者地址。收费前建议准备一页条款。

## 订阅者的清单与推送

订阅者可以把在用的模型存成一份清单，有新情况时收到简报。这是订阅里唯一需要服务端保存客户数据的功能。

- **保存**：`PUT /v1/watchlist`，正文 `{"models": [...], "webhook_url": "https://...", "email": true, "lang": "zh"}`。每个订阅一份，最多 100 个模型。`GET` 读取，`DELETE` 删除。
- **什么算新情况**：清单里的模型被废弃或下线、下线前 30 天和 7 天各提醒一次、价格或状态变化、出现分数更高且价格相近的同厂商新型号、出现分数不低且便宜两成以上的型号、在用厂商发布新模型。同一件事只说一次。
- **Webhook**：必须是公网上的 https 地址，发送前会再次解析并拒绝内网地址，不跟随跳转。正文用首次设置时返回的 `webhook_secret` 做 HMAC-SHA256 签名，放在 `X-LLM-Hub-Signature: sha256=…` 请求头里。发送失败会记在清单的 `last_error` 里，下一次运行重试。
- **邮件**：发到订阅登记的邮箱。需要配置发信服务器：`LLM_HUB_SMTP_URL`（`smtp://用户:密码@主机:587` 或 `smtps://…:465`）和 `LLM_HUB_MAIL_FROM`。没有配置时不发邮件，Webhook 不受影响。
- **谁来触发**：`llm-hub notify`，每天运行一次。`deploy/docker-compose.yml` 里的 `notifier` 容器负责这件事；`--dry-run` 只报告会发给谁，不发送。
- **不想存清单的客户**：直接调用 `GET /v1/briefing?models=…&since=上次日期`，或 MCP 工具 `review_models`，效果相同，只是要自己定时来问。

### 服务自己的变更记录

服务每次启动和每次运行 `notify` 时，会把目录和上一次的快照比较，把发现的变化（新增、移除、状态、下线日期、替代型号、价格、上下文）记进数据库。`/changes` 页面、订阅源和简报里的「变了什么」都读这份记录。第一次启动没有可比较的快照，记录从空开始；要接上静态站点已有的历史，把它的 `changes.json` 路径写进 `LLM_HUB_HISTORY_PATH` 再首次启动。

### Webhook 校验的已知限度

发送前的地址检查和实际连接之间有一个很短的时间差，域名解析在这期间被改掉的情况没有防住。能利用它的只有付费订阅者，且只能让服务向内网地址发一个内容固定的 POST、拿不到响应内容。需要更严格时，把 `notifier` 容器放在没有内网访问的网络里。

## 还没有做的

- 在线支付和自助开通：现在是收款后人工开通。
- 订阅到期提醒：`subscription list` 能看到到期日，但不会自动通知客户。
- 发信只在测试里用替身验证过，没有连过真实的邮件服务器；Webhook 同样没有向真实的外部地址发送过。
- 这套部署文件在本仓库的开发环境里只做了配置校验和单进程模拟，没有在真实的 Docker 与 PostgreSQL 上跑过；第一次部署时请留意启动日志。

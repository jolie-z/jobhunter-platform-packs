---
name: yupao-playwright-scrape
description: 在 ZCode 中用应用内浏览器（IAB/Playwright）采集鱼泡直聘（yupao.com）岗位并回流 JobHunter 时使用。Use whenever the user or a JobHunter bundle mentions 鱼泡直聘 / 鱼泡网 / yupao / yupao.com，或要求采集鱼泡直聘岗位、在鱼泡直聘按“关键词 + 城市 + 期望薪资”找岗位并入库。涵盖搜索页 URL 规则、登录态检查、列表预筛、详情页 __NEXT_DATA__ 抽取、3~8s/10~30s 节律、WAF 应对、jobs.json / scrape_recipe.json 标准回流；附 scripts/extract.py 确定性抽取 helper（raw JSON → jobs.json）。
---

# 鱼泡直聘（yupao.com）Agent 采集流程

这是 `jobhunter-external-scrape` 基础 SOP 的平台特化补充。接到 JobHunter 委派任务包时，先按基础 SOP 读取 `TASK_PROMPT.md` / `bundle.json` 并完成 Step 0/1（执行模式、预检、额度），鱼泡平台的具体采集路线以本 skill 为准。

## 为什么能 0 验证跑通

- 鱼泡对裸 HTTP（`curl` / `requests`）有阿里云 WAF：返回 `acw_sc__v2` JS 挑战或「访问验证 / 滑动验证」页。**不要尝试计算/破解该挑战**。
- 用真实浏览器（ZCode 应用内浏览器 IAB，Playwright 接口）并复用已登录会话来访问时，浏览器会正常执行站点前端 JS：WAF cookie、页面 XHR 的 token / sign 都由站点自己的代码完成。我们只做页面导航和读取，不伪造 cookie、不逆向签名、不打码。
- 站点是 Next.js SSR：列表/详情的核心数据就在 `window.__NEXT_DATA__.props.pageProps`，直接 `evaluate` 读取，比解析 DOM 稳定。
- 单标签串行 + 随机休眠（详情 3~8s、翻页 10~30s）+ 列表层先预筛再下钻，控制请求频次。
- **直接走浏览器，不要先用 `curl` 探测**：已知鱼泡会命中 WAF，重复探测只会浪费一次请求并把 `anti_bot_count` 记成 1。这样浏览器路径可以保持 0 反爬、recipe 健康态 `healthy`。

## 核心参数速查

| 项 | 值 |
|---|---|
| 搜索页 | `https://www.yupao.com/topic/a{areaId}c0/?keywords={URL编码关键词}`；带站内薪资档位时：`https://www.yupao.com/topic/a{areaId}c0/s_{min}_{max}/?keywords={URL编码关键词}`（见下方「站内薪资待遇筛选」） |
| 城市 areaId | 成都=322、沈阳=244、全国=1（已验证；其他城市可在页面点切换城市后读 `pageProps.initCurArea.id`，不要用 `ccAreaInfo.id`） |
| 详情页 | `https://www.yupao.com/zhaogong/{id}/{jobBizId}.html`（从列表卡片 href 取得，去掉 `?recallAddressId=...`） |
| 列表数据 | 首屏：`__NEXT_DATA__.props.pageProps.listJob`；滚动加载后：DOM 卡片（见 references） |
| 详情数据 | `__NEXT_DATA__.props.pageProps.ppJobInfo` + `ppQiYeInfo` |
| 列表每屏 | 15 条；滚动到底自动加载下一屏（10s+ 后再滚） |
| 休眠 | 详情间 3~8s；翻页前 10~30s；可每 12~15 条额外冷却 15~30s |
| 平台字段 | `platform="鱼泡直聘"`、`source_agent="zcode"`（或当前引擎标识） |

已踩坑细节、字段映射与可直接复制的浏览器代码片段：`references/extraction-snippets.md`；异常处理见 `references/troubleshooting.md`。**首次做浏览器调用前先读 extraction-snippets.md。**

### 站内「薪资待遇」筛选（2026-12-28 实测）

- 档位：`不限 / 3千以下 / 3千-5千 / 5千-1万 / 1万-2万 / 2万-3万 / 3万-4万 / 4万-5万 / 5万以上`。
- 在页面点选后 URL 形如 `https://www.yupao.com/topic/a{areaId}c0/s_{min}_{max}/?keywords={...}`，筛选条显示「薪资待遇(1)」；金额单位为元。已验证：`1万-2万` → `s_10000_20000`、`4万-5万` → `s_40000_50000`（其余档位可按同规则试探，首次使用前先在 UI 点选确认）。
- **站内档位是粗桶、按区间相交匹配，不是严格落在档位内**：选 `1万-2万` 后仍会混入 `7千-1万`、`8千-1.2万`、`2-3万`、`2-4万` 及销售等无关岗位。它只能减少列表量，**不能替代 Step 3.4 的本地 `[期望下限, 期望上限]K` 重叠预筛和关键词预筛**。
- 典型用法：期望 15-20K → 先选 `1万-2万` 粗筛，再用本地 `[15,20]K` 重叠精筛；翻页节律不变。

## Step 0 · 先确认筛选条件（交互式必做）
如果用户没有明确给出 **关键词 / 城市 / 期望薪资 / 本次最多条数**，先向用户确认这四项后再打开搜索页；**不要把“未提供”默认成“不限”**。后台 CLI 非交互无法追问：使用调用方明确给出的条件，缺失按不限处理并在最终报告标注。

## Step 1 · 预检与额度（沿用基础 SOP）

```bash
python3 <repo_root>/scripts/scrape_preflight.py --base-url <base_url> --platform "鱼泡直聘" --source-url "https://www.yupao.com/"
python3 <repo_root>/scripts/ingest_jobs.py --check-quota --platform '鱼泡直聘' --source-url 'https://www.yupao.com/' --base-url <base_url>
```

- `backend.reachable=false` → `status=blocked, stop_reason=backend_unreachable` 结束。
- 退出码 3 / `cap_reached=true` → 停采，提醒用户明天再采。
- 初始化 `<bundle_dir>/run_state.json`（`execution_mode`、`started_at`、`status=running`、`current_stack="playwright"`）。

## Step 2 · 在 IAB 打开搜索页并确认登录态

1. 按 `browser-use:control-browser` 的引导启动 `mcp__node_repl__js`：每次 JS 调用都是新内核，都要重新 bootstrap 并 `const browser = await agent.browsers.get("iab")`。
2. 新建标签页并导航到搜索 URL（例：关键词 `agent`、城市 `成都` → `https://www.yupao.com/topic/a322c0/?keywords=agent`）。
   - 每次 `tab.goto()` 后显式 `await tab.playwright.waitForLoadState({ state: "domcontentloaded" })`，再等 1.2~1.5s。
3. 检查登录态：页面头部应显示用户名与「消息 / 简历 / 我要招人」；若出现「登录丨注册」或登录墙，**交互模式立即暂停并把页面留在可见窗口，请用户亲手登录；headless 写 `status=blocked, stop_reason=login_wall`**。不要自动登录/绕过。
4. 若页面标题或内容出现「访问验证 / 滑动验证 / aliyun_waf / acw_sc__v2」，按反爬熔断处理：不要破解，请用户在可见窗口完成；累计 2 次同路径触发即换路，累计 6 次终止并保留已采干净数据。

> 会话/标签页经验：跨 `mcp__node_repl__js` 调用用旧 `tab.id` 调 `tabs.get()` 可能报 `webview not ready` / `could not be restored`。稳妥做法是**每个 JS 调用自己 `browser.tabs.new()`，在该调用内完成一批操作（列表滚动或 4~6 个详情）后 `tab.close()`**；操作间休眠用 Node 的 `await new Promise(r => setTimeout(r, ms))`。

## Step 3 · 列表读取与预筛

1. 读取首屏 15 条：`window.__NEXT_DATA__.props.pageProps.listJob`（字段：`id`、`jobBizId`、`title`、`salary`、`tags`、`username`（公司招牌名）、`address`（如 `成都·武侯区`）、`dateStr`（如 `2026-12-22 13:41`））。
2. 后续屏：在页面执行 `window.scrollTo(0, document.documentElement.scrollHeight)` 前**先随机休眠 10~30s**，滚动后等 3.5~4.5s，再从 DOM 提取全部卡片（过滤 `main a[href*='/zhaogong/']` 且路径形如 `/zhaogong/<数字>/<hash>.html`，按 href 去重；锚文本=岗位名+薪资+标签，父级卡片文本=公司+地区）。滚动一次新增 15 条。
3. **首次先试采前 2 条命中岗位**：核对 6 项最低字段（`company_name`/`job_title`/`jd_text`/`source_url`/`city`/`salary`）；6 项齐全免字段确认；缺字段按基础 SOP Step 3 向用户确认（现有字段继续 / 换可用技术栈 / 页面没有）；确认后再按 `max_jobs` 继续滚动，并在 `run_state.notes` 说明。
4. 列表层预筛（宁缺毋滥）：
   - **城市**：`address` 必须以目标城市开头（如 `成都`）。
   - **薪资与期望区间重叠**：把 `1.2-1.8万/月` → `[12,18]K`、`8千-1.5万/月` → `[8,15]K`、`1-2.5万/月` → `[10,25]K`；`元/天` 的实习/日薪岗按 ×21.75 折算通常远低于 15K 直接排除；无薪资显示 → 跳过。与 `[15,20]` 有交集（含端点）即保留；端点重叠（如 `12-15K`、`20-30K`）可保留但需在结果中如实标注。若已用站内「薪资待遇」档位粗筛（见「核心参数速查」下方），**仍须做这一步本地区间精筛**（站内是粗桶交集口径）。
   - **关键词相关性**：只对技术/产品/数据等与关键词相关的岗位下钻；明显无关的（销售、客服、行政等）在列表层丢弃，不浪费详情请求。拿不准时以详情 JD 是否出现 `agent / LLM / 大模型 / 智能体 / AI` 等为最终依据。
5. 详情阶段核验后排除「无底薪 / 按单分成 / 纯提成合作」等不满足正常薪资预期的岗位（如 2026-12-27 遇到的四川算界「Agent开发」）。

第 1 页验收：至少 1 条命中、命中率 ≥30%（本平台 2026-12-27 实测 6/15 = 40%）、必填字段可用、无未处理反爬。

## Step 4 · 详情采集（写入 JSON 的核心）

对通过列表预筛的候选逐条直开详情 URL：

1. 同标签页 `goto` 详情 URL，`waitForLoadState(domcontentloaded)`，等 0.8~1.2s。
2. `evaluate` 读取 `window.__NEXT_DATA__.props.pageProps`：
   - `ppJobInfo`：`title`、`salary`、`desc`（JD 原文）、`tags`、`username`（HR 称呼）、`userPositionName`（HR 职位）、`activeStr`（活跃状态）、`address`、`occTags[0].name`（职位分类）、`complianceExtensionInfo`（`headcount` 招聘人数、`jobValidityPeriod` 有效期、`jobAddress` 工作地点）、`fullData.companyName / companyBrandName / urbanAreas.{cityName,countyName} / showPerfects[0].{educationalRequirements,workExperience}`
   - `ppQiYeInfo`：`name`、`establishTime`（成立日期）、`username`（法定代表人）、`desc` / `businessScope`（可作 `company_intro`）
   - 完整映射见 `references/extraction-snippets.md` 的 `extract` 函数；直接复用该函数。
3. 评分/字段要求：`jd_text` 必须是页面真实 `desc`，<10 字或无 JD 则跳过，**严禁编造**；`source_url` 用去 query 的详情 URL。
4. 每条详情之间 `sleep(3000~8000ms)` 随机等待；单条失败最多重试 2 次（间隔 2.5s），连续失败则跳过并在 `run_state.counters.detail_retries` 记录。
5. 「一次性调用」建议：一次 JS 调用处理 4~6 个详情（总耗时 <120s 工具上限），避免超时；每个调用结束关闭标签页。
6. 注意：JSON-LD 的 `pubDate` 是页面渲染时间，**不能当发布时间**；`publish_date` 取列表的 `dateStr` 前 10 位（`YYYY-MM-DD`），没有则留空。

## Step 5 · 组装产物并回流

### 5.0 固定抽取脚本 `scripts/extract.py`（skill+helper · 优先）

本 skill 附带 Agent 侧确定性抽取脚本：`<skill_dir>/scripts/extract.py`（与 SKILL.md 同目录下的 `scripts/extract.py`）。Agent 只负责浏览器导航/取数，过滤与字段映射交给脚本，避免每次现写映射代码。

**1) Agent 落盘原始 JSON** 到 `<bundle_dir>/yupao_raw.json`：

```json
{
  "list": [
    {"id": "509609207", "title": "AI Agent开发", "salary": "1.2-1.8万/月", "tags": ["3-5年", "本科"], "company": "某公司", "location": "成都·武侯区", "dateStr": "2026-12-22 13:41"}
  ],
  "details": [
    {"url": "https://www.yupao.com/zhaogong/509609207/A6....html", "job_id": "509609207", "title": "AI Agent开发", "salary": "1.2-1.8万/月", "tags": [], "occ": "数据标注/AI训练师", "desc": "岗位职责……", "hrName": "顾女士", "hrPosition": "人事", "activeStr": "7日内活跃", "address": "成都武侯区……", "city": "成都", "county": "武侯区", "companyName": "勤为科技", "companyBrand": "勤为科技", "establishTime": "2003-02-14", "legalRep": "杨利强", "companyDesc": "……", "education": "本科", "experience": "3-5年", "headcount": "1-2人", "validity": "职位30天内有效", "jobAddress": "……"}
  ]
}
```

- `list` 来自 Step 3 首屏 `listJob` 与滚动 DOM 卡片（`id` 可从 href `/zhaogong/<id>/<hash>.html` 解析）；`details` 来自 Step 4 的 `extract` 函数结果（字段名与 `references/extraction-snippets.md` §3 一致）。
- 只写真实页面数据，不编造 JD。

**2) 调用脚本**：

```bash
python3 <skill_dir>/scripts/extract.py \
  --input <bundle_dir>/yupao_raw.json \
  --output <bundle_dir>/jobs.json \
  --city 成都 --salary-min 15 --salary-max 20 \
  --limit <max_jobs> --source-agent zcode
```

- 脚本行为：城市前缀过滤（`city`/`address`/列表 `location`）、薪资区间重叠预筛（含端点，日薪/无薪资跳过）、可选 `--require-keywords`（逗号分隔，标题/JD/标签命中任一）、排除无底薪/纯提成、6 项必填字段校验（缺字段跳过）、`custom_fields` 映射、按 `source_url` 去重、`--limit` 截断（上限 100）。
- 输出：`jobs.json` 可直接进入下方回流命令；stdout 打印 `{input_list, input_details, kept, skipped_*}` 汇总，记入 `run_state.notes`。

**3) 失败兜底**：脚本报错或 `kept=0` 但确认有命中岗位时，按下方字段映射手工组装 `jobs.json`（严禁编造 JD），并在 `run_state.notes` 记录 `helper_failed` 与原因；平台改版导致字段缺失时，Agent 重新侦察并更新原始 JSON 字段后重试，结构性变更需同步更新 `scripts/extract.py` 并递增版本。

### `jobs.json`

标准字段：`company_name`、`job_title`、`jd_text`、`source_url`、`city`、`salary`、`work_address`、`education_req`、`experience_req`、`publish_date`、`platform="鱼泡直聘"`、`company_intro`、`role="HR"`、`hr_skill_tags`（去掉经验/学历/职位分类后的技能标签，逗号连接，≤300）、`source_agent="zcode"`。

`custom_fields`（扁平字典，全部字符串）：

```json
{
  "职位分类": "数据标注/AI训练师",
  "区县": "武侯区",
  "招聘者称呼": "顾女士",
  "招聘者职位": "人事",
  "成立日期": "2003-02-14",
  "法定代表人": "杨利强",
  "公司招牌名": "勤为科技",
  "工作地点": "成都武侯区高新智汇园-2栋成都武侯区高新智汇园2栋2楼",
  "活跃状态": "7日内活跃",
  "招聘人数": "1-2人",
  "招聘有效期": "职位30天内有效"
}
```

（空值省略；`招聘有效期` 不要写成旧脚本的 `职位有效期`。）

### `scrape_recipe.json`

```json
{
  "bundle_id": "<bundle_id>",
  "platform_name": "鱼泡直聘",
  "site_domain": "yupao.com",
  "site_type": "job_board",
  "tech_stack": "playwright",
  "anti_bot_triggered": false,
  "anti_bot_count": 0,
  "pacing_applied": true,
  "captured_fields": ["company_name", "job_title", "jd_text", "source_url", "city", "salary", "custom_fields.职位分类"],
  "notes": "≤400字：写清 /topic/a322c0/?keywords=agent 列表(listJob/滚动每屏15条) + /zhaogong/<id>/<hash>.html 详情(ppJobInfo/ppQiYeInfo) 有效；浏览器登录态0验证；节律3-8s/10-30s；薪资粗桶需列表层人工重叠预筛"
}
```

- 若本轮确实出现了验证页/登录墙，按基础 SOP 如实累加 `anti_bot_count` 并置 `anti_bot_triggered=true`。
- `notes` ≤400 字，写「有效路径 + 踩坑点」。

### 回流命令（两步校验）

```bash
# 1) 额度预检（退出码 3 = 触顶，不是失败）
python3 <repo_root>/scripts/ingest_jobs.py --check-quota --platform '鱼泡直聘' --source-url 'https://www.yupao.com/' --base-url <base_url>

# 2) 零写入 dry-run（必须 rejected==0）
python3 <repo_root>/scripts/ingest_jobs.py --input <bundle_dir>/jobs.json --mode raw_pipeline --source external_zcode --base-url <base_url> --dry-run

# 3) 正式入库 + 落盘 recipe
python3 <repo_root>/scripts/ingest_jobs.py --input <bundle_dir>/jobs.json --recipe <bundle_dir>/scrape_recipe.json --mode raw_pipeline --source external_zcode --base-url <base_url>
```

- `--source external_zcode` 按任务包要求替换为你的引擎标识；`--source-url` 应始终带 `https://www.yupao.com/` 避免额度桶漂移。
- 完成后更新 `<bundle_dir>/run_state.json`：`status=completed`、`counters`（`pages_fetched`、`jobs_collected`、`detail_retries`、`path_switches`、`anti_bot_count`）、`page1_probe`、`notes`。

## Step 6 · 节律与熔断红线

- 详情间 3~8s、翻页 10~30s；单线程、单标签；禁止并发；每 12~15 条可额外冷却 15~30s。
- 时间盒 30 分钟（从 `run_state.started_at` 起算）；策略切换 ≤5 次；单条重试 ≤2 次；同一路径连续触发 ≥2 次换路；累计反爬 ≥6 次终止并先保存已采干净数据。
- 遇到 CAPTCHA / 滑块 / 登录墙：**绝不自动破解/打码**；交互模式暂停请用户在可见浏览器亲手完成；`headless` 写 `status=blocked`。
- 不读 `.env`、不直写数据库、不抓无关岗位、不编造 JD。
- **不要尝试固化为模式 B HTTP 脚本**：JobHunter 模式 B 的 AST 白名单只允许 `requests/httpx/bs4` 等，不含浏览器库；鱼泡 WAF + 签名 API 会让纯 HTTP 适配器只能安全返回 `[]`。本平台走模式 A Agent 流程（本 skill）。

## 验收清单

- [ ] 第 1 页只探 1 屏（15 条），命中率 ≥30%，样本给用户确认
- [ ] 列表层先做城市/薪资/关键词预筛，只对命中岗位打开详情
- [ ] 每条详情 `jd_text` 来自 `ppJobInfo.desc` 且 ≥10 字，无编造
- [ ] `source_url` 为 `https://www.yupao.com/zhaogong/<id>/<hash>.html`
- [ ] `custom_fields` 键不超 20 个、值 ≤500 字、无系统保留键
- [ ] `run_state.json` 已更新；先 dry-run（rejected=0）再正式 commit
- [ ] `scrape_recipe.json` 的 `notes` ≤400 字，写明有效路径与踩坑

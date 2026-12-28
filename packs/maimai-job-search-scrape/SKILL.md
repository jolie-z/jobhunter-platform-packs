---
name: maimai-job-search-scrape
description: 在 ZCode 中用登录态 Chrome（CDP/Playwright）采集脉脉（maimai.cn）岗位并回流 JobHunter 时使用。Use whenever the user or a JobHunter bundle mentions 脉脉 / maimai / maimai.cn / 脉脉招聘 / 脉脉高薪岗位 / 脉脉全站搜索，或要求按「关键词 + 城市 + 期望薪资」采集脉脉岗位并入库。涵盖人工登录与登录态检查、/jobs/search_job 全站关键词搜索 JSON 接口与分页、/jobs/job_detail SSR 字段、字段映射、3~8s 岗间 / 10~30s 翻页节律与熔断、踩坑与 jobs.json / scrape_recipe.json 回流。
---

# 脉脉（maimai.cn）岗位采集流程

这是 `jobhunter-external-scrape` 基础 SOP 的平台特化补充。接到 JobHunter 委派任务包时，先按基础 SOP 读 `TASK_PROMPT.md` / `bundle.json` 并完成 Step 0/1（执行模式、预检、额度），脉脉平台的具体路线以本 skill 为准。

## 核心事实：关键词搜索需要登录

脉脉 web 有两层岗位入口，**优先用第 2 条**：

1. **公开列表（匿名可采、无关键词）**：`/n/platform/job-list?city=成都&salary=15to30&page=1`
   - SSR 50 条/页（`__NEXT_DATA__.props.pageProps.listing.items`），筛选项只有 `direction / city / salary / experience / page`，**没有关键词**；salary 只有粗桶 `under15 / 15to30 / 30to50 / 50to100 / 100to200 / above200`。
   - 仅在没有登录态时兜底使用：拿到候选后在本地按标题/JD 关键词核验。
2. **登录后全站职位搜索（首选）**：`https://maimai.cn/jobs/search_job`
   - 匿名请求返回 **403**；登录后可分页返回**关键词全文命中**的岗位，列表项自带**完整 JD**，字段很全。
   - 入口来自旧版 `/search/everything?query=...` 页的「更多职位」链接，不是顶栏那个全局搜索框。

其它容易走空的路：
- 顶栏搜索 `/web/search_center` 只有 实名动态/职言/人脉 三个 tab，`type=job` 无效；
- `/n/platform/api/search/all?query=...` 虽有 `job` 分片，但固定只回 top3 且城市参数不生效（默认用户档案城市）→ 只能当预览；
- `/n/platform/gaopin*`、`/n/job/c/*` 都是营销/App 引导页，没有搜索。

## 核心参数速查

| 项 | 值 |
|---|---|
| 搜索页 | `https://maimai.cn/jobs/search_job?query=<URL编码关键词>`（城市也可写进 query，如「成都 agent」） |
| 搜索 JSON | `GET https://maimai.cn/jobs/search_job?jsononly=1&query=agent&page=0&province=四川&city=成都&salary_min=15000&salary_max=20000` |
| 分页 | `page` 从 **0** 开始：首页约 9 条、之后每页 10 条；`data.data` 为空数组即到底；`data.count` 是本页条数，`data.remain=0` 表示末页 |
| 薪资过滤 | `salary_min` / `salary_max`（单位元）是**区间相交**语义（15000–20000 会含 10k-15k、20k-40k 等端点）→ 仍需本地按 `[期望下限, 期望上限]K` 相交精筛并标注端点重叠 |
| 城市过滤 | `province` + `city` 用中文（如 四川 / 成都） |
| 详情页（搜索结果岗） | `https://maimai.cn/jobs/job_detail?ejid=<ejid>` — SSR `share_data = JSON.parse("...")`，含 `data.job` / `data.company` / `data.recruiter` |
| 详情页（公开列表 geo 岗） | `https://maimai.cn/n/job/geo/<ejid>` — SSR JSON-LD `JobPosting`（含 `description`）；**对新搜索 ejid 会 404** |
| 登录态检查 | 同浏览器上下文访问 job-list 读 `__NEXT_DATA__.props.pageProps.isLoggedIn === true`；或 fetch 一次 `search_job?jsononly=1&query=agent&page=0` 非 403 |
| 专用 Profile | `backend/data/profiles/maimai`（repo 约定，`backend/data/profiles/{平台}/`）；Chrome 调试端口示例 `9333` |
| 节律 | 翻页前 **10~30s** 随机休眠；详情 **3~8s**；单线程串行；每 12~15 条可额外冷却 15~30s |
| 平台字段 | `platform="脉脉"`、`source_agent="zcode"` |

字段字典、响应结构与字段映射表见 `references/api-and-fields.md`；可直接复制的代码见 `references/extraction-snippets.md`。

## Step 0 · 确认筛选条件（交互式必做）
任务包带了关键词/城市/期望薪资/最多条数 → 视为用户已确认，不要重复问；缺项/矛盾时才问。**不要把未提供的字段默认成「不限」**。

## Step 1 · 预检与额度（沿用基础 SOP）
```bash
python3 <repo_root>/scripts/scrape_preflight.py --base-url <base_url> --platform '脉脉'
python3 <repo_root>/scripts/ingest_jobs.py --check-quota --platform '脉脉' --base-url <base_url>
```
后端不可达 → `status=blocked, stop_reason=backend_unreachable`；`remaining==0` → `stopped / quota_cap`。

## Step 2 · 登录态准备（人工登录，严禁代填/破解）
搜索接口需要登录。交互式流程：

1. 用可见的系统 Chrome + 专用持久化 Profile 启动（macOS 示例）：
   ```bash
   open -na "Google Chrome" --args --remote-debugging-port=9333 \
     "--user-data-dir=<repo_root>/backend/data/profiles/maimai" "--remote-allow-origins=*" \
     --disable-blink-features=AutomationControlled --no-first-run --no-default-browser-check \
     "https://maimai.cn/platform/login?to=https%3A%2F%2Fmaimai.cn%2F"
   ```
2. 登录页通常有「请完成安全验证」滑块。**不要操作/破解/打码**：把窗口交给用户，请其亲手完成滑块 + 扫码/手机号登录，然后回复「已登录」。
3. 用户确认后复检登录态：`curl -s http://127.0.0.1:9333/json/version` 确认 CDP 活着 → Playwright `connect_over_cdp` 打开 `https://maimai.cn/n/platform/job-list`，读 `isLoggedIn`（或页面右上角显示昵称）；也可直接 fetch 一次 search_job 看不是 403。只检查 Cookie **名称**（如 `access_token`/`session`/`u`/`csrftoken` 等），不读取/打印值。
4. 登录态落在 Profile 里，下次直接复用；只有返回 403 时才提示重新登录。headless 缺登录态：`status=blocked, stop_reason=login_wall, pending_question`。

> 交互式里可以反复用同一份 Profile：后续任何一次 Playwright `connect_over_cdp(9333)` 或新起同 `--user-data-dir` 的 Chrome 都沿用登录态。

## Step 3 · 全站搜索拉页
1. 先打一发探针（page=0）确认参数生效，看 `data.data`、`data.count`、`data.remain`。
2. 分页循环 `page=0,1,2,...`，每次请求之间 `random.uniform(10, 30)` 休眠，直到 `data.data == []`；原始 JSON 按页落盘（`page_0.json` …），按 `id`/`ejid` 去重。
3. **首次采新站先试采前 2 条命中岗位**核对 6 项必填字段：`company_name / job_title / jd_text / source_url / city / salary`。搜索项自带 `description`（完整 JD）与 `company`、`city`、`salary_info` → 6 项齐全，免字段确认。
4. 交互式展示「本次计划 N 条 / 今日剩余 M 条」让用户确认或修改（`planned_total = min(N, remaining)`）。

## Step 4 · 列表层预筛与选条
- **城市**：`city == 目标城市`；
- **薪资**：用 `salary_min/salary_max`（元）与 `[期望下限*1000, 期望上限*1000]` 相交判断，含端点；端点重叠要在结果 custom_fields 里如实标注；
- **关键词**：query 已是全文命中，仍要人工核对 `position`/`description` 里 `agent|智能体` 的语境，排除误命中：
  - 技术误命中：SNMP「Agent/MIB」、UVM「Agent、Sequence、Scoreboard」等；
  - 角色误命中：猎头顾问类岗位（JD 只是把 Agent 当招人领域）通常不算命中；
  - 运营/销售类只要 JD 确实涉及 Agent 工作可保留，但要在「关键词命中位置」里写明 `JD` 而非 `标题`。
- 选条顺序建议：标题含 `agent/智能体`（最强）→ JD 中 AI Agent/智能体 强相关或提及次数多 → 其余按平台返回顺序。超出 `max_jobs` 的同条件候选可留给下一轮。
- 同公司同标题的多条岗位后端会按 `(company_name, job_title)` 去重，只会入 1 条；被跳过的不要再硬塞。

## Step 5 · 详情补全与字段映射
- 对每条选中岗位的 `ejid` 串行打开 `https://maimai.cn/jobs/job_detail?ejid=<ejid>`（每条之间 3~8s 随机休眠），解析 `share_data`：
  - `data.job`：`position`、`company`、`province/city/address`、`salary_str`、`salary_min/max`、`degree_str`、`work_time_str`、`description`、`pub_time`、`refresh_time`、`stags_list`、`share_url`、`id`、`ejid` …
  - `data.company`：`fullname`、`domain`（行业）、`people`（规模）、`stage`（融资阶段）、`intro`（公司介绍）、`province_city`、`address`、`corporation`、`regist_capi`、`build_date`、`url`、`company_url` …（工商类字段超 custom_fields 上限时可留着另存）
  - `data.recruiter` / `data.user`：`name`、`position`、`career`、`creator_login_time`（活跃）、`judge`、`position_judge`…
- 字段映射（标准字段）：`company_name=company`、`job_title=position`、`jd_text=description`、`city=city`、`salary=salary_info 或 salary_str（保留原文，如 20k-35k）`、`work_address=job.address`（空则 `company.province_city`，如「四川成都」；地址为「详聊/1-1」等噪音时丢弃）、`education_req=degree_str/degree`、`experience_req=work_time_str/worktime`、`publish_date=pub_time[:10]`、`company_size=company.people 或 company_scale`、`industry=company.domain`（「所属行业」是占位值要丢弃）、`company_intro=company.intro`、`role=recruiter.position`、`hr_skill_tags=",".join(stags_list)`。
- `custom_fields`（最多 20 键，值 ≤500 字，见 `references/api-and-fields.md` 的固定键表）：`脉脉职位ID`、`脉脉ejid`、`脉脉分享链接`、`公司规模`、`公司融资阶段`、`公司行业`、`薪资下限(元)`、`薪资上限(元)`、`薪资描述`、`发布者`、`发布者职位`、`发布者头衔`、`发布者类型`（猎头/招聘方）、`发布者活跃`、`刷新时间`、`发布时间`、`关键词命中位置`（标题+JD/标题/JD）、`薪资匹配口径`、`职位标签`。
- `source_url`：搜索来的岗位用 `https://maimai.cn/jobs/job_detail?ejid=<ejid>`；公开列表的 geo 岗用 `https://maimai.cn/n/job/geo/<ejid>`。**同一岗位不要换 URL 格式**，否则会重复入库。

## Step 6 · 回流、回执与固化
```bash
# 额度预检（退出码 3 = 触顶）
python3 <repo_root>/scripts/ingest_jobs.py --check-quota --platform '脉脉' --base-url <base_url>
# 零写入干跑（rejected==0 才继续）
python3 <repo_root>/scripts/ingest_jobs.py --input <bundle>/jobs.json --mode raw_pipeline --source external_antigravity --base-url <base_url> --dry-run
# 正式入库 + 回执
python3 <repo_root>/scripts/ingest_jobs.py --input <bundle>/jobs.json --recipe <bundle>/scrape_recipe.json --mode raw_pipeline --source external_antigravity --base-url <base_url>
```
- `scrape_recipe.json`：`bundle_id`、`platform_name=脉脉`、`site_domain=maimai.cn`、`site_type=job_board`、`tech_stack=http_api`、`anti_bot_triggered/count`、`pacing_applied=true`、`captured_fields`、`notes`（≤400 字，写清接口/参数/坑点）；**传 `--recipe` 前请确保文件里没有后端附加的只读字段（quota_key/health_status/... 会 422），干净重写核心字段**。
- 健康态：`anti_bot_count==0 且 not anti_bot_triggered 且 (inserted>0 or duplicates>0)` → `healthy`；`>=2` → `blocked`。只有 healthy/healthy_runs>0 才可 `POST /api/harness/recipes/maimai/promote-skill` 关联本 Skill（或 `/harness` 点「固化为 Skill」）。
- **模式 B 不适合脉脉**：纯 HTTP 沙箱不能读本地 Cookie，匿名 403。保持模式 A + 本 Skill + 登录态 Profile。

## 节律与熔断红线
- 单线程串行；翻页 10~30s、详情 3~8s 随机休眠（`JH_SCRAPE_FAST=1` 时才可跳过休眠）。
- 触发（进入 CAPTCHA/滑块/登录墙页、HTTP 403/429、WAF/JS 挑战页）如实记 `anti_bot_count`；**严禁自动破解/打码**。交互式立即暂停请用户手动完成；headless 写 `blocked/login_wall`。
- 首轮探索 ≤30 分钟、策略切换 ≤5 次、同路径连续触发 ≥2 次换路、累计 ≥6 次终止并保存已采数据。
- **别去碰 `robots.txt`**（CloudWAF 会回 418 拦截页，白记 1 次反爬）；也**别匿名访问 `/web/search_center`**（302 → /platform/login，登录墙记 1 次触发）。全程走登录态就不会碰到这两条。

## 踩坑速查
- 匿名 `curl /jobs/search_job?...` → 403 `{"result":"error"}`：正常，必须用登录态浏览器上下文（`page.evaluate(fetch(..., {credentials:'include'}))` 或带 Cookie）。
- 新 ejid 的 `/n/job/geo/<ejid>` → 404：换成 `/jobs/job_detail?ejid=<ejid>`。
- job_detail 的 `degree`/`work_time` 可能给数字码，用 `degree_str`/`work_time_str`；若缺省再用搜索项的 `degree`/`worktime`（中文字符串）。
- `company.domain` 有时是占位值「所属行业」→ 过滤为空；`job.address` 偶尔是「详聊」「1-1」→ 丢弃回落 `province_city`。
- 搜索 JSON 的 `address` 可能是公司名或噪音（如某岗 `address` 填成公司名）→ 只信 `job_detail` 的 `job.address`。
- 搜索接口 `data.count` 是**本页条数**不是总数；到底判断用 `data.data == []`。分页 `page` 从 0 起。
- 别在 Skill / recipe / 日志里写任何账号昵称、真实姓名、手机号、邮箱、Cookie 值、JD 原文；发布者信息用自定义字段键名（`发布者`/`发布者头衔`）保留即可。

## 验收清单
- [ ] 6 项必填齐全（搜索项自带完整 JD），无编造
- [ ] salary 按 `[期望下限,期望上限]K` 相交精筛、端点重叠已标注
- [ ] 关键词语境核验，已排除 SNMP/UVM/猎头类误命中
- [ ] 分页 10~30s、详情 3~8s 节律；单线程
- [ ] jobs.json / scrape_recipe.json / run_state.json 齐备；dry-run rejected==0 再 commit
- [ ] 0 反爬健康态才做 Skill/模式 B 固化；Skill 内无账号/Cookie/密钥/岗位原文

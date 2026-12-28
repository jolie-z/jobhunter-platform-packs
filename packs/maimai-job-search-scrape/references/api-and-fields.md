# 脉脉岗位接口、字段字典与映射（2026-12-28 实测）

## 1. 全站搜索 JSON：`/jobs/search_job?jsononly=1`

### 请求
```
GET https://maimai.cn/jobs/search_job
  ?jsononly=1
  &query=<关键词>              # 必填；可含城市，如 "成都 agent"
  &page=<0,1,2,...>           # 从 0 开始；首页约 9 条，之后每页 10 条
  &province=<省份中文> || &city=<城市中文>    # 可选过滤
  &salary_min=<元> &salary_max=<元>          # 可选过滤，区间相交语义
```
- 需要**登录态**：匿名请求返回 HTTP 403 `{"result":"error","error_msg":"加载失败"}`。
- 推荐在已登录的浏览器上下文里用 `fetch(url, {credentials:'include'})` 调用（Playwright `connect_over_cdp`）。
- 页面版（不必需）：`https://maimai.cn/jobs/search_job?query=<关键词>` 也有 SSR 首屏（`share_data`）；滚动到底会自动追加 `jsononly=1&page=N` 请求。
- 搜索页左侧的「城市」下拉默认取用户档案城市（如广州），但**结果会按 query 里的城市词匹配**（query=成都 agent → 返回成都岗）；用 `city=成都&province=四川` 过滤后结果同样为成都。

### 响应骨架
```json
{
  "result": "ok",
  "data": {
    "data": [ { ...job... } ],
    "count": 9,            // 本页条数
    "remain": 1,           // 0 = 最后一页
    "traceid": "...",
    "filters": {"province":"四川","city":"成都","salary_min":0,"salary_max":2147483647,"degree":"全部","profession_new":"","work_times":"","finances":"","company_scales":"","zhaopin_major_code":"","salary":"全部"},
    "currentSearch": "成都 agent",
    "searchStatus": true,
    "result": "ok",
    "fr": "search_job_list"
  }
}
```

### job 字段（搜索项）——重要字段
| 字段 | 含义 / 示例 |
|---|---|
| `id` | 脉脉职位 ID（整数） |
| `ejid` | 加密岗位 ID，详情 URL 用：`/jobs/job_detail?ejid=<ejid>`；分享链接 `share_url` 也带它 |
| `position` | 岗位名 |
| `company` | 公司名（匿名/保密招聘显示「某公司」「某猎头公司」等） |
| `province` / `city` / `address` | 省 / 市 / 地址原文（`address` 可能是公司名或噪音，别盲信） |
| `salary_info` | 薪资原文：`13k-26k`、`50k以上`（可能带 `·13薪`） |
| `salary_min` / `salary_max` | 元（如 13000 / 26000）；`50k以上` 时 max 可能被截到大数 |
| `degree` / `worktime` | 学历 / 经验原文（如 `本科及以上`、`1-3年`、`经验不限`） |
| `description` | **完整 JD 原文**（含职责/要求，常有换行） |
| `pub_time` | 首次发布时间 `YYYY-MM-DD HH:MM:SS` |
| `refresh_time` | 新鲜度：`2小时前`、`7天前` |
| `company_scale` / `company_stage` | 公司规模（`1万人以上`）/ 融资阶段（`已上市`、`B轮`），部分岗位为空 |
| `user_info` / `area_2` | `发布人<昵称>(<活跃>)` |
| `user.name` / `user.position` / `user.career` / `user.creator_login_time` | 发布者昵称、职位（`招聘`/`猎头顾问`/`HRM`…）、头衔（`<公司>招聘`）、活跃状态（部分为空） |
| `stags_list` | 技能/标签数组（如 `["AI","agent","PE"]`） |
| `major_name_lv1` / `profession_new` / `major_new` | 职位大类（极少有值）/ 分类编码 |
| `feed_text` / `custom_text` / `sup_text` | 如 `0-1`（经验卖点，多为噪音） |
| `score` | 相关度分（0~1） |
| `share_url` | `https://maimai.cn/job?ejid=<ejid>&srcu=...&src=app`（App 分享链） |
| `area_1` | `省 公司 薪资` 的组合串 |
| `is_hide_salary` / `salary_share` | 是否隐藏薪资 / 分成值 |
| `judge` / `judge_time` / `type` / `appid` / `uid` / `cid` / `clogo` | 审核与归属元数据（对入库无意义） |
| `crtime` / `modify_time` / `uptime` / `f_manual_pub_time` | 创建 / 修改 / 更新 / 人工发布时间 |

> 不返回的字段：`industry`（值是 `00`/`01` 编码或空，别当行业用）、`company_intro`、`company_size` 之外的公司信息、福利标签（基本为空）。

## 2. 详情页：`/jobs/job_detail?ejid=<ejid>`

- SSR 页面，`share_data = JSON.parse("...")`（JS 字符串字面量里是转义 JSON；`json.loads(json.loads(literal))` 可解）。
- `data.job`：在搜索项基础上多 `degree_str`、`work_time_str`、`salary_str`、`position_key`、`position_type`、`is_resume` 等；`description` 同搜索项。
- `data.company`（**公司字段金矿**）：
  - `fullname`、`domain`（行业，**可能是占位值「所属行业」需过滤**）、`people`（规模）、`stage`（融资阶段）
  - `intro`（**公司介绍**，≤2000 字）、`province_city`（如「四川成都」）、`address`
  - `corporation`（法人）、`regist_capi`（注册资本）、`comp_type`（公司类型）、`build_date`（成立日期）、`uscc`、`url`（官网）、`company_url`（脉脉公司页）、`score`（公司评分）、`job_cnt`、`is_hunter`
- `data.recruiter` / `data.user`：`name`、`position`、`career`、`short_career`、`creator_login_time`、`judge`、`position_judge`、`gender`、`mem_id`…
- `data.active_state`：如 `2小时前活跃`。
- **注意**：只对招聘者/发布者的公开名片字段做映射，不要把姓名/头像/联系方式写进 Skill 或 notes。

## 3. 公开列表（兜底路线）
- 列表：`GET https://maimai.cn/n/platform/job-list?city=成都&salary=15to30&page=1`
  - SSR `__NEXT_DATA__.props.pageProps.listing`：`{items:[...], total, page, pageSize:50, totalPages, filters}`；`isLoggedIn`/`viewer` 也在 `pageProps`。
  - item：`id`（`maimai:geo:<ejid>`）、`title`、`detailUrl`（`https://maimai.cn/n/job/geo/<ejid>`）、`companyName`、`companyLogo`、`companyIndustry`、`companySize`、`companyStage`、`city`、`locationText`、`salaryText`（如 `15k-30k·13薪`）、`experienceText`、`educationText`、`tags`、`directions`、`aiRelated`。
  - 筛选项：`direction`（`development/ai/product/operations/design/marketing/manufacturing/chips/biomedicine`）、`city` 中文、`salary`（`under15/15to30/30to50/50to100/100to200/above200`）、`experience`（`under1/1to3/3to5/5to10/above10`）、`page`。
  - 没有 keyword 参数；`?keyword=`/`?query=` 被忽略。列表项**没有 JD**，需要补详情。
- 详情：`GET https://maimai.cn/n/job/geo/<ejid>` → JSON-LD `JobPosting`（title/description/url/datePosted/educationRequirements/experienceRequirements/hiringOrganization{name,logo}/jobLocation{address}）+ HTML `p__salary`、`publisherName`、`publisherCareer`。
- 仅对 public list 的 geo ejid 有效；搜索接口来的 ejid 用这个路径会 **404**。

## 4. 其他（侦察结论，不要浪费时间）
| 路径 | 结果 |
|---|---|
| `/web/search_center?query=...`（顶栏搜索） | 只有 实名动态 / 职言 / 人脉；`type=job` 无效；`/sdk/search/web_get` 只返回 contacts/feeds/gossips |
| `/n/platform/api/search/all?query=...` | 有 job 分片但固定 top3，`city`/`province`/`salary_min`/`salary_max`/分页参数全部被忽略（默认用户档案城市） |
| `/n/platform/api/search/job_home` | 搜索首页数据：历史、推荐、热搜榜（无结果列表） |
| `/search/everything?query=...` | 旧版综合搜索页（SSR `share_data.data.jobs={jobs,count,remain}`，只展示 3 条）；「更多职位」→ `/jobs/search_job` |
| `/n/platform/gaopin`、`/gaopin`、`/n/job/c/*` | 营销页 / App 引导页 / 诊断付费页，无搜索 |
| `/search/job`、`/search/jobs`、`/n/platform/search`、`/n/job/search` | 404 / 503 |
| `robots.txt` | **不要请求**：CloudWAF 返回 418「访问被拦截」页，白记 1 次反爬 |
| 匿名 `/web/search_center` | 302 → `/platform/login`（登录墙，记 1 次触发） |

## 5. 字段映射表（jobs.json）

### 标准字段
| 目标字段 | 来源 |
|---|---|
| `company_name` | 搜索项 `company`（或 `job_detail.data.job.company`） |
| `job_title` | `position` |
| `jd_text` | `description`（完整 JD，勿截断、勿改写） |
| `source_url` | 搜索岗：`https://maimai.cn/jobs/job_detail?ejid=<ejid>`；geo 岗：`https://maimai.cn/n/job/geo/<ejid>` |
| `city` | `city`（中文） |
| `salary` | `salary_info`（原文；后端会把 `20k-35k` 规范为 `20-35K`、`10k-15k`→`10-15K`；`·13薪` 会保留） |
| `work_address` | `job_detail.data.job.address`（空/噪音则 `data.company.province_city`，如「四川成都」；有地址时 `省+市 · 地址`） |
| `education_req` | `job_detail.data.job.degree_str`（或搜索项 `degree`） |
| `experience_req` | `job_detail.data.job.work_time_str`（或搜索项 `worktime`） |
| `publish_date` | `pub_time[:10]` |
| `company_size` | `data.company.people`（或搜索项 `company_scale`），≤64 |
| `industry` | `data.company.domain`（`所属行业` 占位值丢弃），≤80 |
| `company_intro` | `data.company.intro`，≤2000 |
| `role` | `data.recruiter.position`（发布者职位，如 `招聘`/`招聘专家`/`猎头顾问`/`HRM`），≤40 |
| `hr_skill_tags` | `",".join(stags_list)`，≤300 |
| `platform` / `source_agent` | `脉脉` / 当前引擎标识（如 `zcode`） |

### custom_fields（≤20 键，值 ≤500 字符；本表为实测固定键）
| 键 | 来源 / 口径 |
|---|---|
| `脉脉职位ID` | 搜索项 `id` |
| `脉脉ejid` | `ejid` |
| `脉脉分享链接` | `share_url` |
| `公司规模` | `company.people` 或 `company_scale` |
| `公司融资阶段` | `company.stage` 或 `company_stage` |
| `公司行业` | `company.domain`（过滤「所属行业」） |
| `薪资下限(元)` / `薪资上限(元)` | `salary_min` / `salary_max`（整数） |
| `薪资描述` | `salary_info` 原文 |
| `发布者` | `user.name`（招聘方公开昵称） |
| `发布者职位` | `user.position` |
| `发布者头衔` | `user.career` |
| `发布者类型` | `猎头`（职位/头衔含「猎头」）否则 `招聘方` |
| `发布者活跃` | `user.creator_login_time` / `data.active_state` / `user_info` 括号里的「X分钟前来过」 |
| `刷新时间` | `refresh_time` |
| `发布时间` | `pub_time` 完整时间戳 |
| `关键词命中位置` | `标题+JD` / `标题` / `JD`（按 `agent\|智能体` 在 title/JD 中是否出现判定） |
| `薪资匹配口径` | 与期望 `[15,20]K` 相交：端点重叠（`lo==20` 或 `hi==15`）标 `端点重叠(含端点)`，其余 `与15-20K区间重叠` |
| `职位标签` | `",".join(stags_list)` |
| `脉脉职位方向` | 仅公开列表路线有：`directions` join ","（如 `development,ai`） |

### 禁用的 custom_fields 键（后端会 422）
`跟进状态`、`匹配等级`、`综合评分`、`评估报告`、`打招呼语`、`定制简历`、`简历pdf`、`process_status`、`is_synced`、`feishu_record_id`、`ingest_source`、`source_agent`、`ingested_at`、`ext_custom`、`extra_fields`。

## 6. 去重规则（入库端）
- `source_url` 经 `canonical_url_dedup_key` 归一后相同 → 重复；
- `(company_name, job_title)` 归一后相同 → 重复（同公司同岗位名只入 1 条）；
- 重复只跳过、不更新已有记录（因此首次入库就要把字段填全；想更新只能换新条目，不能指望重复提交覆盖）。

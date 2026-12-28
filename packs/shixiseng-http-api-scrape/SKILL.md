---
name: shixiseng-http-api-scrape
description: 实习僧（shixiseng.com）岗位采集 Skill：用纯 HTTP 直抓 SSR 页面内嵌的 __NUXT__ JSON，零浏览器、零字体解密。触发词：实习僧 / shixiseng / 实习僧岗位采集 / 实习僧 成都 实习。
---

# 实习僧（shixiseng.com）HTTP 采集

首次攻克（2026-12，bundle `bnd_20261228_150912_e6d114`）：`http_api` 路线，0 反爬、0 滑块，26 条入库 0 拒绝。**不要开浏览器/Playwright**，SSR 页面里全是明文数据。

> 同仓库另有纯 HTTP 脚本包 `shixiseng_http_api_scrape`（JobHunter 后端沙箱直接跑，不开浏览器）；本 Skill 供外部 Agent 方式采集。

## 1. URL 规则

- 搜索页：`https://www.shixiseng.com/interns?page=1&type=new&keyword=<关键词URL编码>&city=<城市中文URL编码>`
  - `city` 直接传中文（如 `成都` → `%E6%88%90%E9%83%BD`）；传拼音缩写（如 `cd`）**无效**（会被当成城市名拼进标题）。
  - 关键词匹配很窄（搜 `agent` 成都仅 2 条），行情冷时可与用户确认后放宽到 `AI / 大模型 / 智能体 / LLM` 纵搜并按下文去重。
  - `city=成都` 结果里会混入「全国/远程」岗位，必须按详情 `city` 再做一次「成都」过滤。
- 详情页：`https://www.shixiseng.com/intern/<uuid>`（注意是 `/intern/`，不是 `/interns/`；`/interns/inn_xxx` 会 404）。

## 2. 登录态 / 反爬检查

- 列表页与详情页对访客全公开，无需登录、无验证码；HTTP 200 且 HTML 含 `window.__NUXT__` 即正常。
- 出现 403/429、跳登录、滑块/验证页：立即停手，不绕过、不破解，交用户处理或结束本轮。
- 站内 DOM 用 `myFont`（PUA 字符 `&#xf...;`）做字体混淆，**只影响渲染后的文本，不影响 `__NUXT__` 里的原始数据**——所以不解析可见 DOM、不解字体。

## 3. 数据抽取

两处 `window.__NUXT__` 都是**压缩的 JS IIFE**（不是纯 JSON，含参数替换 `void 0`），用 Node 求值最稳：

```python
import re, subprocess, tempfile, json

def _eval_nuxt(html_text: str, expr: str):
    m = re.search(r"window\.__NUXT__=(.*?)</script>", html_text, re.S)
    js = m.group(1).strip().rstrip(";")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(f"globalThis.__N__={js};console.log(JSON.stringify(globalThis.__N__.{expr}));")
        path = f.name
    out = subprocess.run(["node", path], capture_output=True, text=True, timeout=15)
    return json.loads(out.stdout)

# 列表：/interns 页面
interns = _eval_nuxt(html, "data[0].interns")   # {total, pageNumber(每页20), data:[{uuid,cname,city,minsalary,maxsalary,day,month_num,degree,scale,industry,i_tags,c_tags,refresh,job_label,...}]}
# 详情：/intern/<uuid> 页面
info = _eval_nuxt(html, "state.internInfo")     # 明文：iname/cname/info(JD,可能是HTML)/salary_desc/address/degree/day/month/scale/industry/refresh/endtime/overdue/company_status/cuuid/job/minsal/maxsal
```

备选：若不依赖 Node，可只对详情页用正则截取 `state.internInfo` 区域的字符串字段（字段名如 `.iname=` `.cname=` `.info=` `.salary_desc=`），但 `info` 含转义换行，仍建议用 JS 求值保证正确。

抽取要点：
- 列表卡片 `name`（标题）、`minsal`、`scale` 可能带 PUA 实体（`&#x...;`）与变量替换，**不要拿列表字段当最终标题/薪资**；列表只用来拿 `uuid`、`cname`、`city`、`minsalary/maxsalary`、`i_tags`、`skill` 做预筛。
- 详情 `info` 是 JD（可能是 HTML 片段）：去标签 + `html.unescape` + 压空行，再判断是否 ≥10 字；`info` 为空或过短就跳过，**禁止编造 JD**。
- 过期过滤：`overdue != "0"` 或 `endtime < 今天` 的岗位跳过（列表里常见 2023/2025 年刷新但未过期的老岗，按 `endtime` 判断）。
- 去重：按 `uuid`；写 `source_url` 用 `https://www.shixiseng.com/intern/<uuid>`（不要带 `pcm`/utm 参数）。

## 4. 字段映射（→ JobHunter 入库契约）

| 入库字段 | 来源（详情 `state.internInfo`，括号内为列表兜底） |
| :--- | :--- |
| `company_name` | `cname` |
| `job_title` | `iname` |
| `jd_text` | `info` 去 HTML 后的纯文本（≥10 字） |
| `source_url` | `https://www.shixiseng.com/intern/<uuid>` |
| `city` | `city`（= 成都才收） |
| `salary` | `salary_desc`（空则 `面议`） |
| `work_address` / `education_req` / `publish_date` / `company_size` / `industry` | `address` / `degree` / `refresh.split(" ")[0]` / `scale` / `industry` |
| `welfare_tags` / `hr_skill_tags` | 列表 `i_tags`（join `,`） / 列表 `skill` 或详情 `skills` |
| `role` | `job`（岗位大类） |
| `custom_fields` | 每周出勤 `{day}天/周`、实习时长 `{month}个月`、截止日期 `endtime`、岗位类别 `job`、公司状态 `company_status`、匹配关键词、实习僧UUID |

`platform` 固定 `实习僧`；`source_agent` 填自己的引擎标识。

## 5. 节奏与熔断

- 先筛后钻：列表层先按 `city`（含成都）+ 关键词相关性筛选，只对命中岗位打开详情。
- 强制随机休眠：详情间隔 **3~8s**；搜索页换关键词/翻页 **10~30s**（若一个关键词 `total>20` 才需翻页）；单线程串行，禁并发。
- 触发熔断口径与总剧本一致：进入验证/登录页 1 次即停、同路径连续 2 次换路、累计 6 次终止并回流已采数据；单岗重试 ≤2 次；探索总时长 ≤30 分钟。
- 请求头带常规 UA + `Referer: https://www.shixiseng.com/interns?...`。**注意：`urllib` 的 header 只接受 latin-1，带中文关键词的 Referer 必须先 `urllib.parse.quote`，否则抛 `UnicodeEncodeError`**（踩坑点）。

## 6. 运维备注

- 预检：`scripts/scrape_preflight.py` 查 `http_api` 可用、`--check-quota --platform '实习僧'` 查剩余额度（quota_key=`shixiseng`，每日 100 硬上限）。
- 回流：`scripts/ingest_jobs.py --input jobs.json --recipe scrape_recipe.json --mode raw_pipeline --source external_<engine> --base-url http://127.0.0.1:8022 --dry-run` → 必须 `rejected == 0` 再正式提交。
- 健康回执：`tech_stack=http_api`、`anti_bot_triggered=false`、`anti_bot_count=0`、`pacing_applied=true` 时 `health_status=healthy`、`mode_b_eligible=true`，可在 `/harness` 进一步「固化为模式 B 脚本」。

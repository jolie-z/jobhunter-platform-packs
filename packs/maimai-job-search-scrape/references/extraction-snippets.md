# 脉脉采集代码片段（可直接复用）

> 全部为示例代码：不包含任何账号、Cookie 值、密钥或真实岗位原文。
> 约定：`CDP = "http://127.0.0.1:9333"`（可见 Chrome + Profile `backend/data/profiles/maimai`），
> `PY = <repo_root>/backend/.venv/bin/python`（需已装 playwright）。

## 1. 启动可见 Chrome 并停在登录页（人工登录）

```bash
open -na "Google Chrome" --args --remote-debugging-port=9333 \
  "--user-data-dir=/path/to/wt-web-agent-workspace/backend/data/profiles/maimai" \
  "--remote-allow-origins=*" --disable-blink-features=AutomationControlled \
  --no-first-run --no-default-browser-check --disable-sync \
  "https://maimai.cn/platform/login?to=https%3A%2F%2Fmaimai.cn%2F"
# 等 3~5 秒后确认 CDP 就绪：
curl -s http://127.0.0.1:9333/json/version | head -5
```

- 登录页通常会弹出「请完成安全验证」滑块 → **交给用户亲手完成**，不要操作 / 打码。
- 用户回复已登录后复检登录态（见下）。

```python
# check_login.py —— 复检登录态 + 看当前页面（不读 cookie 值）
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    pg.goto("https://maimai.cn/n/platform/job-list", wait_until="domcontentloaded", timeout=45000)
    pg.wait_for_timeout(2000)
    nd = pg.evaluate("(() => { const s=document.getElementById('__NEXT_DATA__'); if(!s) return null; return JSON.parse(s.textContent).props.pageProps; })()")
    print("isLoggedIn =", (nd or {}).get("isLoggedIn"))
    # 或 fetch 搜索接口看不是 403
    r = pg.evaluate("""async () => {
        const res = await fetch('/jobs/search_job?jsononly=1&query=agent&page=0', {credentials:'include'});
        return {status: res.status, body: await res.text()};
    }""")
    print("search_job probe status =", r["status"])   # 200 = 登录态 OK；403 = 需要重新登录
    pg.close(); b.close()
```

## 2. 全站搜索拉页（page 0 起，翻页 10~30s 休眠）

```python
# fetch_search_pages.py
import json, time, random, urllib.parse
from playwright.sync_api import sync_playwright

PARAMS = {"jsononly": "1", "query": "agent", "province": "四川", "city": "成都",
          "salary_min": "15000", "salary_max": "20000"}
OUT = "/tmp/maimai_supp/raw"

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    pg.goto("https://maimai.cn/jobs/search_job?query=agent", wait_until="domcontentloaded", timeout=45000)
    pg.wait_for_timeout(2500)
    page = 0
    while True:
        q = dict(PARAMS); q["page"] = str(page)
        url = "/jobs/search_job?" + urllib.parse.urlencode(q)
        r = pg.evaluate("""async (u)=>{ const res=await fetch(u,{credentials:'include'}); return {s:res.status, t:await res.text()}; }""", url)
        if r["s"] != 200:
            print("HTTP", r["s"], r["t"][:120]); break
        d = json.loads(r["t"]); dd = d.get("data", {}); arr = dd.get("data") or []
        open(f"{OUT}/page_{page}.json", "w").write(r["t"])
        print(f"page {page}: items={len(arr)} count={dd.get('count')} remain={dd.get('remain')}")
        if not arr: break
        page += 1
        time.sleep(random.uniform(10, 30))      # 翻页间隔 10~30s
    pg.close(); b.close()
```

要点：
- `data.count` 是**本页条数**，不要当总数；到底用 `data.data == []`。
- `salary_min/salary_max` 是**相交**过滤：会混进 `10k-15k`、`20k-40k` 这种端点重叠岗位，本地要按 `[期望下限,期望上限]K` 再精筛并标注。
- 结果统一按 `x["ejid"]` 去重（`x["id"]` 是整数职位 ID）。

## 3. 详情页抓取与解 `share_data`（3~8s/条）

```python
# fetch_jobdetail.py（节选）
import json, re, time, random, subprocess

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def extract_share_data(html: str):
    i = html.find('share_data = JSON.parse(')
    if i < 0: return None
    j = html.find('"', html.find('(', i))
    k = j + 1
    while k < len(html):
        if html[k] == '\\': k += 2; continue
        if html[k] == '"': break
        k += 1
    return json.loads(json.loads(html[j:k+1]))      # JS 字面量里的转义 JSON

def fetch_detail(ejid: str):
    url = "https://maimai.cn/jobs/job_detail?ejid=" + ejid
    r = subprocess.run(["curl", "-s", "-m", "30", "-A", UA, "-w", "\n---HTTP:%{http_code}", url],
                       capture_output=True, text=True)
    body, code = r.stdout.rsplit("\n---HTTP:", 1)
    if code != "200" or "访问被拦截" in body:
        return None
    d = extract_share_data(body)
    data = (d or {}).get("data") or {}
    return {"job": data.get("job"), "company": data.get("company"),
            "recruiter": (data.get("job") or {}).get("user") or {},
            "active_state": data.get("active_state")}

# for ejid in ejids:
#     d = fetch_detail(ejid); json.dump(d, open(...))
#     time.sleep(random.uniform(3, 8))   # 岗位详情间隔 3~8s
```

要点：
- `/jobs/job_detail?ejid=<ejid>` 对**搜索接口来的 ejid** 有效（匿名 curl 也可，页面是公开 SSR）；`/n/job/geo/<ejid>` 对新 ejid 是 404。
- `data.company.domain` 可能是占位值 `所属行业` → 过滤；`data.company.intro` 可直接当 `company_intro`。
- 判失败/触发：HTTP 403/429、正文含「访问被拦截」「安全验证」等 → 记 `anti_bot_count` 并按熔断规则停/换路。

## 4. 预筛 + 组装 jobs.json（标准字段 + custom_fields）

```python
import re, json

def pick_salary(sal_text):                     # "18k-25k·13薪" -> (18.0, 25.0)
    s = (sal_text or "").lower().replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*[kK]\s*[-–~至]\s*(\d+(?:\.\d+)?)\s*[kK]", s)
    if m: return float(m.group(1)), float(m.group(2))
    m = re.search(r"(\d+(?:\.\d+)?)\s*[kK]", s)
    return (float(m.group(1)), float(m.group(1))) if m else None

def overlaps_15_20(lo, hi):                     # 与 [15,20]K 相交（含端点）
    return lo is not None and not (hi < 15 or lo > 20)

def match_note(lo, hi):
    if lo == 20 or hi == 15: return "端点重叠(含端点)"
    return "与15-20K区间重叠"

def hit_pos(title, jd):
    t = bool(re.search(r"agent|智能体", title, re.I)); j = bool(re.search(r"agent|智能体", jd, re.I))
    return "标题+JD" if (t and j) else ("标题" if t else "JD")

def is_false_positive(title, jd):
    text = title + "\n" + jd
    return any(k in text for k in ("Agent/MIB", "开发 Agent、Sequence")) or ("猎头" in title)

def build_job(item, det):
    j, c, rec = det.get("job") or {}, det.get("company") or {}, det.get("recruiter") or {}
    ejid = item.get("ejid") or j.get("ejid")
    addr = (j.get("address") or "").strip()
    if addr in ("", "详聊", "1-1"): addr = ""
    work_address = f"{item.get('province','四川')}{item.get('city','成都')} · {addr}" if addr else (c.get("province_city") or "")
    domain = (c.get("domain") or "").strip()
    if domain == "所属行业": domain = ""
    tags = ",".join(j.get("stags_list") or item.get("stags_list") or [])
    lo, hi = pick_salary(item.get("salary_info") or "")
    cf = {}   # 按需填满 20 个键（见 api-and-fields.md 固定键表）
    cf["脉脉职位ID"] = item.get("id") or j.get("id")
    cf["脉脉ejid"] = ejid
    cf["脉脉分享链接"] = item.get("share_url") or j.get("share_url") or ""
    if c.get("people") or item.get("company_scale"): cf["公司规模"] = c.get("people") or item.get("company_scale")
    if c.get("stage") or item.get("company_stage"): cf["公司融资阶段"] = c.get("stage") or item.get("company_stage")
    if domain: cf["公司行业"] = domain
    if item.get("salary_min"): cf["薪资下限(元)"] = item["salary_min"]
    if item.get("salary_max"): cf["薪资上限(元)"] = item["salary_max"]
    cf["薪资描述"] = item.get("salary_info") or ""
    if rec.get("name"): cf["发布者"] = rec["name"]
    if rec.get("position"): cf["发布者职位"] = rec["position"]
    if rec.get("career"): cf["发布者头衔"] = rec["career"]
    cf["发布者类型"] = "猎头" if "猎头" in (str(rec.get("position")) + str(rec.get("career")) + str(item.get("user_info"))) else "招聘方"
    active = rec.get("creator_login_time") or det.get("active_state") or ""
    if active: cf["发布者活跃"] = active
    if item.get("refresh_time"): cf["刷新时间"] = item["refresh_time"]
    if item.get("pub_time"): cf["发布时间"] = item["pub_time"]
    cf["关键词命中位置"] = hit_pos(item.get("position", ""), item.get("description", ""))
    if lo is not None: cf["薪资匹配口径"] = match_note(lo, hi)
    if tags: cf["职位标签"] = tags

    job = {
        "company_name": item.get("company") or j.get("company") or "",
        "job_title": item.get("position") or j.get("position") or "",
        "jd_text": item.get("description") or j.get("description") or "",
        "source_url": "https://maimai.cn/jobs/job_detail?ejid=" + ejid,
        "city": item.get("city") or j.get("city") or "",
        "salary": item.get("salary_info") or j.get("salary_str") or "",
        "work_address": work_address,
        "education_req": j.get("degree_str") or item.get("degree") or "",
        "experience_req": j.get("work_time_str") or item.get("worktime") or "",
        "publish_date": (item.get("pub_time") or "")[:10],
        "platform": "脉脉",
        "source_agent": "zcode",
        "custom_fields": dict(list(cf.items())[:20]),
    }
    if c.get("people") or item.get("company_scale"): job["company_size"] = c.get("people") or item.get("company_scale")
    if domain: job["industry"] = domain
    if c.get("intro"): job["company_intro"] = c["intro"][:2000]
    if rec.get("position"): job["role"] = rec["position"][:40]
    if tags: job["hr_skill_tags"] = tags[:300]
    return job
```

要点：
- `source_url` 用 `/jobs/job_detail?ejid=<ejid>` 保持稳定；别一会儿用 `share_url`（带 srcu 参数）一会儿用详情页，否则重复入库。
- `custom_fields` 最多 20 键、值 ≤500 字；键名 ≤48；不能碰保留键（见 api-and-fields.md §5）。
- 写 `scrape_recipe.json` 时只写核心键（`bundle_id/platform_name/site_domain/site_type/tech_stack/anti_bot_triggered/anti_bot_count/pacing_applied/captured_fields/notes/skill_name`）；**不要把后端保存后回写的 `quota_key/health_status/mode_b_eligible/...` 原样再传**（会 422 extra_forbidden）。

## 5. 回流两步

```bash
repo_root=/path/to/wt-web-agent-workspace
bundle=/path/to/external_delegations/<bundle_id>
python3 $repo_root/scripts/ingest_jobs.py --check-quota --platform '脉脉' --base-url http://127.0.0.1:8022
python3 $repo_root/scripts/ingest_jobs.py --input $bundle/jobs.json --mode raw_pipeline --source external_antigravity --base-url http://127.0.0.1:8022 --dry-run
python3 $repo_root/scripts/ingest_jobs.py --input $bundle/jobs.json --recipe $bundle/scrape_recipe.json --mode raw_pipeline --source external_antigravity --base-url http://127.0.0.1:8022
```

- 退出码：0 成功；1 有 rejected/请求失败；2 参数/输入错误；3 额度触顶。
- 健康回执（`anti_bot_count==0, anti_bot_triggered=false, inserted>0 或 duplicates>0` → `healthy`）之后，可让用户在 `/harness` 点「固化为 Skill」或调用：
  `POST /api/harness/recipes/maimai/promote-skill` body `{"skill_name":"maimai-job-search-scrape"}`。
- 模式 B（`POST /api/harness/recipes/maimai/promote`）对脉脉不适用（登录墙 + 纯 HTTP 沙箱无 Cookie）。

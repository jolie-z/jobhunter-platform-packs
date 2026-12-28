# 鱼泡直聘 · 浏览器调用与字段抽取片段（ZCode IAB / Playwright）

所有调用都通过 `mcp__node_repl__js`（每次都是新 JS 内核）。下面片段来自 2026-12-27 实测可用的流程。

## 0. 每次调用的 bootstrap

```js
const browserPluginRoot = process.env.ZCODE_PLUGIN_ROOT ?? process.env.CLAUDE_PLUGIN_ROOT;
const { join } = await import("node:path");
const { pathToFileURL } = await import("node:url");
const { setupBrowserRuntime } = await import(
  pathToFileURL(join(browserPluginRoot, "scripts", "browser-client.mjs")).href
);
await setupBrowserRuntime({ globals: globalThis });
const browser = await agent.browsers.get("iab");
const tab = await browser.tabs.new();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
```

> 不要跨调用复用旧 `tab.id` 调 `tabs.get()`（IAB 可能报 `webview not ready` / `could not be restored for activation`）。每次批处理重新 `tabs.new()`，结束时 `await tab.close()`。

## 1. 打开列表并读取首屏 `listJob`

```js
await tab.goto("https://www.yupao.com/topic/a322c0/?keywords=agent");
await tab.playwright.waitForLoadState({ state: "domcontentloaded" });
await tab.playwright.waitForTimeout(1500);

const firstPage = await tab.playwright.evaluate(() => {
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  const pp = (window.__NEXT_DATA__ && window.__NEXT_DATA__.props && window.__NEXT_DATA__.props.pageProps) || {};
  const list = Array.isArray(pp.listJob) ? pp.listJob : [];
  return list.map((j) => ({
    id: String(j.id || j.jobId || ""),
    jobBizId: String(j.jobBizId || ""),
    title: clean((j.title || "").replace(/<[^>]+>/g, " ")), // title 里可能有高亮 <span>
    salary: clean(j.salary),
    tags: Array.isArray(j.tags) ? j.tags.map(clean) : [],
    company: clean(j.username),
    location: clean(j.address),          // 例：成都·武侯区
    dateStr: j.dateStr || "",            // 例：2026-12-22 13:41
    activeStr: j.activeStr || "",
    areaId: pp.initCurArea && pp.initCurArea.id,
  }));
});
nodeRepl.write(JSON.stringify(firstPage, null, 2));
```

- 当前城市/areaId 校验：`pp.initCurArea.id`（成都=322）。`pp.ccAreaInfo` 可能是站点默认城市（例：沈阳 244），不要用它判断。
- 页面标题应包含目标城市和关键词（例：`「成都agent招聘信息」成都agent哪里找工作-鱼泡直聘网`）。

## 2. 滚动加载后续屏（每屏 15 条）+ DOM 卡片提取

```js
let w = Math.floor(10000 + Math.random() * 20000);
await sleep(w); // 翻页前 10~30s 随机休眠
await tab.playwright.evaluate(() => {
  window.scrollTo(0, document.documentElement.scrollHeight);
});
await tab.playwright.waitForTimeout(3500);

const cards = await tab.playwright.evaluate(() => {
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  const links = Array.from(document.querySelectorAll("main a[href*='/zhaogong/']"));
  const uniq = new Map();
  for (const a of links) {
    const href = (a.getAttribute("href") || "").split("?")[0];
    const parts = href.split("/");
    if (parts[1] === "zhaogong" && /^\d+$/.test(parts[2] || "") && !uniq.has(href)) {
      uniq.set(href, a);
    }
  }
  return Array.from(uniq.entries()).map(([href, a]) => ({
    href,
    jobText: clean(a.innerText).slice(0, 220),                       // 岗位名 + 薪资 + 标签
    cardText: a.parentElement ? clean(a.parentElement.innerText).slice(0, 300) : "", // + 公司 + 地区 (+ 日期)
  }));
});
nodeRepl.write(JSON.stringify({ total: cards.length, cards: cards.slice(15) }, null, 2));
```

- 滚动一次后 `cards.length` 从 15 → 30；再滚一次 → 44/45。第三次滚动前仍要 `sleep(10~30s)`。
- 用 `cards.length` 的增量取本屏新卡片；DOM 顺序即服务端返回顺序。

## 3. 详情页抽取（核心函数，直接复用）

```js
const extract = () => {
  const pp = (window.__NEXT_DATA__ && window.__NEXT_DATA__.props && window.__NEXT_DATA__.props.pageProps) || {};
  const j = pp.ppJobInfo || {};
  const full = j.fullData || {};
  const qy = pp.ppQiYeInfo || {};
  const perf = (Array.isArray(full.showPerfects) && full.showPerfects[0]) || {};
  const ext = j.complianceExtensionInfo || full.complianceExtensionInfo || {};
  const ua = full.urbanAreas || {};
  return {
    url: location.href,
    job_id: j.id || full.jobId || null,
    title: j.title || "",
    salary: j.salary || "",
    tags: Array.isArray(j.tags) ? j.tags : [],
    occ: (j.occTags && j.occTags[0] && j.occTags[0].name) || perf.occName || "",
    desc: j.desc || full.detail || "",
    hrName: j.username || full.userName || "",
    hrPosition: j.userPositionName || full.userPositionName || "",
    activeStr: j.activeStr || full.activeDate || "",
    address: j.address || full.address || ext.jobAddress || "",
    city: ua.cityName || "",
    province: ua.provinceName || "",
    county: ua.countyName || "",
    companyName: full.companyName || qy.name || "",
    companyBrand: full.companyBrandName || "",
    establishTime: qy.establishTime || "",
    legalRep: qy.username || "",
    companyDesc: qy.desc || qy.businessScope || "",
    education: perf.educationalRequirements || "",
    experience: perf.workExperience || "",
    headcount: ext.headcount || "",
    validity: ext.jobValidityPeriod || "",
    jobAddress: ext.jobAddress || "",
  };
};
```

单批（4~6 条）批量取详情：

```js
const targets = [
  { id: "509609207", url: "https://www.yupao.com/zhaogong/509609207/A6in7Wm85r1Z7v28rmVhsgEe7X.html" },
  // ... 更多预筛命中项（来自列表 href 去掉 ?query）
];
const results = [];
for (let i = 0; i < targets.length; i++) {
  let rec = null;
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      await tab.goto(targets[i].url);
      await tab.playwright.waitForLoadState({ state: "domcontentloaded" });
      await tab.playwright.waitForTimeout(900);
      const r = await tab.playwright.evaluate(extract);
      if (r && r.title && r.desc) { rec = { key: targets[i].id, attempt, ...r }; break; }
      rec = { key: targets[i].id, attempt, error: "missing title/desc" };
    } catch (e) {
      rec = { key: targets[i].id, attempt, error: String((e && e.message) || e) };
    }
    if (attempt < 2) await sleep(2500);
  }
  results.push(rec);
  if (i < targets.length - 1) await sleep(Math.floor(3000 + Math.random() * 5000)); // 3~8s
}
await tab.close();
nodeRepl.write(JSON.stringify({ results }, null, 2));
```

工具单次调用上限 120s：6 条约 50~70s 可行；不要一次塞太多。若一条详情 `title`/`desc` 为空或页面是 WAF 挑战页，重试一次后跳过，绝不编造 JD。

## 4. detail → 标准 job 字段映射

| job 字段 | 来源 |
|---|---|
| `company_name` | `detail.companyName`（`fullData.companyName` / `ppQiYeInfo.name`） |
| `job_title` | `detail.title` |
| `jd_text` | `detail.desc`（保留换行，≥10 字） |
| `source_url` | 详情页 URL（`/zhaogong/<id>/<hash>.html`，去 query） |
| `city` | `detail.city`（`urbanAreas.cityName`） |
| `salary` | `detail.salary` |
| `work_address` | `detail.address`（或 `ext.jobAddress`） |
| `education_req` / `experience_req` | `detail.education` / `detail.experience` |
| `publish_date` | 列表 `dateStr` 前 10 位（`YYYY-MM-DD`）；无则留空。**不要用 JSON-LD pubDate**（渲染时间） |
| `platform` | `"鱼泡直聘"` |
| `company_intro` | `detail.companyDesc`（可空；≤2000 字） |
| `role` | `"HR"`（若 HR 职位是技术总监/业务负责人可填 `"业务负责人"`） |
| `hr_skill_tags` | `tags` 去掉经验/学历/职位分类后逗号连接（≤300） |
| `source_agent` | `"zcode"`（按实际引擎改） |
| `custom_fields.职位分类` | `detail.occ` |
| `custom_fields.区县` | `detail.county` |
| `custom_fields.招聘者称呼` | `detail.hrName` |
| `custom_fields.招聘者职位` | `detail.hrPosition` |
| `custom_fields.成立日期` | `detail.establishTime` |
| `custom_fields.法定代表人` | `detail.legalRep` |
| `custom_fields.公司招牌名` | `detail.companyBrand`（空则用列表卡片公司名） |
| `custom_fields.工作地点` | `detail.jobAddress || detail.address` |
| `custom_fields.活跃状态` | `detail.activeStr` |
| `custom_fields.招聘人数` | `detail.headcount` |
| `custom_fields.招聘有效期` | `detail.validity` |

空值字段可省略；`custom_fields` 最多 20 键、值 ≤500 字、禁止系统保留键。

## 5. 薪资文本 → 月薪区间(K) 预筛小抄

| 文本样例 | 解析 | 与 15-20K 重叠？ |
|---|---|---|
| `1.1-1.8万/月` | `[11,18]` | 是（15~18） |
| `1.8-2.5万/月` | `[18,25]` | 是（18~20） |
| `1.2-1.5万/月` | `[12,15]` | 端点 15（可保留） |
| `2-3万/月` | `[20,30]` | 端点 20（可保留） |
| `2-4万/月` | `[20,40]` | 端点 20（可保留） |
| `8千-1.5万/月` | `[8,15]` | 端点 15（可保留） |
| `8千-1.4万/月` / `1-1.4万/月` | `[8,14]` / `[10,14]` | 否 |
| `7千-1万/月` | `[7,10]` | 否 |
| `120-210元/天` / `150-250元/天` | 日薪实习，折月约 2.6~5.5K | 否 |
| 空薪资 | 不参与预筛 | 跳过 |

混合单位：`8千-1.5万` = `[8,15]`；`1万-2万` = `[10,20]`。

站内「薪资待遇」粗筛：点选后 URL 形如 `https://www.yupao.com/topic/a322c0/s_10000_20000/?keywords=agent`（`s_{min}_{max}`，单位元；`1万-2万` = `s_10000_20000`，`4万-5万` = `s_40000_50000`）。站内按区间相交匹配，选 `1万-2万` 仍会混入 `7千-1万`、`8千-1.2万`、`2-3万`、`2-4万` 等岗位，只能当粗筛，最终仍按本表做本地重叠预筛。

# 鱼泡直聘 · 异常处理与踩坑速查

## 1. 反爬 / WAF

| 现象 | 说明 | 处理 |
|---|---|---|
| 裸 `curl` / `requests` 返回约 1.9KB 空壳 HTML，含 `aliyun_waf_aa`、`访问验证`、`script src="/xxx"` | 阿里云 WAF「访问验证」滑块页 | 不破解；计数 1 次反爬，切 IAB/Playwright 登录态浏览器 |
| 返回约 4.8KB，含 `acw_sc__v2`、`aliyunwaf_` JS | 阿里云 WAF JS 挑战 | 同上；不要自行计算 cookie |
| 浏览器打开也出现「访问验证 / 滑动验证」 | 偶发人机校验 | 交互模式把窗口留给用户手动完成；同路径连续 ≥2 次换路；累计 ≥6 次终止并回流已采数据 |
| 出现「登录丨注册」或跳登录 | 未登录/会话失效 | 交互模式请用户在可见窗口亲手登录；headless 写 `status=blocked, stop_reason=login_wall` |

**下次直接走浏览器**：已知裸 HTTP 必触发 WAF（并会把 `anti_bot_count` 记成 1），不要再用 curl 探测站点；直接打开 IAB 的搜索页即可（这也是历史 healthy recipe 的路线）。

## 2. IAB / Playwright 工具坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `browser tab '...' could not be restored for activation` 或 `browser guest not attached (webview not ready)` | 跨 `mcp__node_repl__js` 调用复用旧 `tab.id`，IAB 侧 webview 被回收/未就绪 | 每个 JS 调用重新 `browser.tabs.new()`；在本调用内完成一批操作后 `tab.close()` |
| `getByRole`/locator 找不到元素 | 页面结构是混淆 class（CSS Modules），且列表滚动不需要 locator | 直接用 `tab.playwright.evaluate` 读取 `__NEXT_DATA__` 或 `main a[href*='/zhaogong/']` |
| `waitForLoadState({state:"networkidle"})` 报错 | IAB 不支持 networkidle | 只用 `domcontentloaded` + `waitForTimeout(900~1500)` |
| 工具调用超时（>120s） | 一次塞了 10+ 个详情/多次滚动 | 每次 JS 调用 4~6 个详情；列表每调用最多滚 2~3 屏；详情总耗时预留余量 |
| 列表滚动后没有新卡片 | 没滚到底 / 等得不够 / 窗口不可见 | `window.scrollTo(0, document.documentElement.scrollHeight)` 后等 3.5~4.5s；单次滚动只加载 15 条 |
| 滚动后列表一直显示「加载中」且卡片数不增（仍为 15 条，页面高度可能变化） | 分页 XHR 未返回 / 较慢，React 列表未追加 | 不要连续反复滚动（避免触发风控）；等 10~15s 仍未新增就用首屏 `listJob` 继续（6 条候选足够试采），或重新打开搜索页再试；在 `run_state.notes` 记录（2026-12-28 实测） |
| 首屏列表 `listJob` 只有 15 条，滚动后 `__NEXT_DATA__` 不变 | 第 2+ 屏数据由 XHR 写入 React 状态，不回写 `__NEXT_DATA__` | 第 2+ 屏从 DOM 卡片抽取（见 extraction-snippets §2） |

## 3. 站点的签名 API（不要碰）

滚动时页面会向：

```
POST https://yupao-prod.yupaowang.com/job/v2/search/job/search
```

发送 JSON：`{"keywords","pageSize":15,"currentPage":N,"areaIds":["322"],"occV2":[],"filterCondition":{},"token":"..."}`，并带 `sign`、`nonce`、`timestamp`、`token` 等请求头。响应里 `data.list[]` 含 `jobId / jobBizId / title / detail(JD) / showTags / companyInfo / areaInfo / sortTime / userName / userPositionName` 等。

- 匿名直连返回 `{"code":400,"message":"无签名信息"}`；随机 sign 返回 `{"code":430,"message":"签名错误"}`。
- **禁止逆向 sign 算法 / 复用用户 token 去调接口**（属于绕过鉴权）。让浏览器页面自己发 XHR 即可；Agent 只读取页面结果。
- 该接口仅作为「为什么纯 HTTP 拿不到数据」的背景记录，不是可调用路径；JobHunter 模式 B 的 AST 白名单也不允许浏览器库，所以鱼泡只适合模式 A agent skill。

## 4. 数据质量与解析细节

- **标题高亮**：列表/接口标题可能带 `<span style='color:#0099ff'>`（例：`AI<span...>Agent应用开发工程师`）；用 `strip html + 折叠空格` 清洗，不要直接入库。
- **城市/区县**：详情 `fullData.urbanAreas` 给出 `provinceName/cityName/countyName`；偶尔 `countyName` 为空（例：四川观想科技）→ 从地址（`成都四川省双流区…`）或列表 `location`（`成都·双流区`）兜底。
- **地址重复**：`address` 可能是 `成都武侯区高新智汇园-2栋成都武侯区高新智汇园2栋2楼`（POI + 补充地址），原样保留即可。
- **发布时间**：JSON-LD 的 `pubDate` 是渲染时间（每次抓取都是当天），**不能当发布日期**。用列表 `dateStr`（例 `2026-12-22 13:41`）截前 10 位；没有就留空。
- **薪资多样**：`1.2-1.8万/月`、`8千-1.5万/月`、`120-210元/天`、无薪资；按 `extraction-snippets.md §5` 换算。无薪资岗先跳过（除非任务明确要求）。
- **不实/特殊薪资**：JD 里写「无底薪、按单分成」但列表标 `1-1.5万/月` 的岗位（如四川算界「Agent开发」），在详情核验后剔除。
- **关键词相关性**：搜索结果会混入弱相关岗（如销售主管、前端）；列表层先按标题/标签剔除明显无关项，保留的候选以详情 JD 是否出现 `agent / LLM / 大模型 / 智能体 / AI` 为最终判定；只要 JD 确实相关（即使岗位名叫 Java/测试/前端）可保留。
- **去重**：同一公司/岗位可能在不同页面重复出现；以 `source_url` 去重；入库时后端也会按 URL/字段去重（重复不占额度）。
- **详情页来源 URL**：去掉列表 href 里的 `?recallAddressId=...` 查询串，得到干净的 `https://www.yupao.com/zhaogong/<id>/<hash>.html`。

## 5. 额度与时间盒

- 单平台每日入库硬上限 100 条（重复不占额度）；回流前后各查一次 `--check-quota`；退出码 3 = 触顶，立即停止并提醒明日再采。
- 首轮探索 30 分钟时间盒；到点写 `stop_reason=timebox` 并回流已采干净数据。
- 2026-12-27 实测：成都 `agent` 4 屏共 59 条候选 → 31 条薪资/技术相关进入详情 → 30 条入库（新增 25 + 重复 5，拒绝 0），全程 0 重试。

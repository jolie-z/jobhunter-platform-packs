---
name: job51-resume-sync
description: 前程无忧 51job 在线简历回传（resume-sync）站点手册：原生 CDP 前台激活读取 PCResume resumeInfo、全 9 模块 resumeApi 底稿 Merge 安全写回配方、精简官方随包码表、弹窗降级配方、附件满槽保护、双向 Diff 与「只填不投」红线。
---

# 前程无忧 51job 在线简历回传（job51-resume-sync）

配合 `jobhunter-external-resume-sync` 主 Skill 使用；本文件沉淀前程无忧 51job 站点专属入口、登录态与前台防休眠守卫、全 9 模块真机验证通过的 `resumeApi` 契约、随包官方码表与安全构造助手（`scripts/job51_codes.py` + `scripts/job51_payloads.py` + `references/job51_flat_dicts.json`）及避坑指南。

## 1. 入口、登录态与前台防休眠红线
- 在线简历中心：`https://www.51job.com/resume/center`（Nuxt + Vue2 + ElementUI）。
- 推荐复用**持久化登录态浏览器**：带 `--remote-debugging-port=<port>` + 固定 `--user-data-dir` 的 Edge/Chrome（JobHunter 默认 51job 端口 `9227`，`profile=51job`）。
- **Edge 后台休眠防挂起铁律（实测关键坑）**：标签页不在前台时 Edge 会节流冻结页面异步 Promise 与定时器；每次执行 `Runtime.evaluate` 异步 API 调用前，**必须先发 CDP `Page.bringToFront` 激活窗口**。
- **登录态判定**：URL 含 `login` / `passport` 时立即停在可见浏览器窗口请用户亲手登录，严禁自动登录或过验证；已登录须确认 `#__nuxt.__vue__` 树下 `PCResume.$data.resumeInfo.resumeId` 非空。

## 2. 读取在线简历现值（优先）
- 在 `https://www.51job.com/resume/center` 页面内通过原生 CDP 读取 `PCResume.$data.resumeInfo`（写回后校验需用 **`Page.reload`** 重载后重读 `PCResume.$data.resumeInfo`；切勿调 `ra.getResumes`，它实际是 `/open/resumes/count` 计数接口，且 `pc.getInfo()` 不保证刷新 `resumeInfo`）：
  - `resumeId`（写回大部分模块必传的首参）
  - `accountInfo`（基本信息 + `newCurrentSituation`/`currentSituation` 求职状态）
  - `selfIntroduction`（建议另调 `vm.$api.resumeApi.getSelfIntroduction(rid, {api_key: '51job'})` 获取最新全文）
  - `intentions[]`（求职意向，上限 3 条）
  - `works[]`（工作经历）、`projects[]`（项目经历）、`educations[]`（教育经历）
  - `language[]`（语言能力；每条语种证书需再调 `getCertifications(rid, skillType, {isEnglish: false}, {loading: false})` 按语种独立读取）
  - `skills[]`（专业技能，标准 IT 技能库）、`certifications[]`（资格证书，上限 20 条）
  - 附件简历列表在 `PCResume.$data.attachmentResumeList`（上限 `attachmentResumeCountLimit = 3`）；`attachments`（个人作品）与 `personalSkills`（偏好问卷）默认只读不盲写。
- 动网页前必须先调用 `resume_sync_cli.py save-backup` 锁定不可变原始备份 `site_backup_before.json`。

## 3. 全 9 模块写回契约（真机全量增/改/校验通过）
> 全部 9 个业务模块统一通过页面 `vm.$api.resumeApi.<method>(...)` 调用，自动复用官网签名与登录态；`String(r.status) === '1'` 表示成功（`100004` 多为参数/字数/实名校验失败，`201604` 为条目超上限）。每写完一个模块间隔 **1~2 秒**，最后 `Page.reload` 重读 `resumeInfo` 校验落库结果。

| # | 模块 | `resumeApi` 写接口（新增 / 更新） | 实测规则与硬限制 |
|---|---|---|---|
| 1 | 基本信息 | `editBaseInfo(payload, rid, {loading:false})` | 必以完整 `accountInfo` 为底稿原样透传 `cName`/`sex`/`birthday`（**实名只读锁定**，改动报 `100004`）；**跳过手机/邮箱/头像** |
| 2 | 个人优势 | `editSelfIntroduction(rid, {selfIntroduction, api_key:'51job'})` | 非空且 **≤2000 字** |
| 3 | 求职意向 | `addIntention(payload)` / `editIntention(id, payload)` | **上限 3 条**；固定 `salaryType: 1`, `isEnglish: false`；行业不限传 `expectIndustry: null` |
| 4 | 工作经历 | `addWorkExpList(rid, payload)` / `editWorkExp(rid, id, payload)` | `workDescription` **≤2000 字**；`workType` `0`全职/`1`兼职/`2`实习；`workVocationalSkills` 上限 **10 个**；`endTime` 至今传 **`null`** |
| 5 | 项目经历 | `getProjectAdd(rid, payload)` / `getProjectEdit(rid, id, payload)` | 51job 仅单栏 `describe` **≤2000 字**；`endTime` 至今传 **`null`**；无所属公司传 `companyName: null` |
| 6 | 教育经历 | `addEducation(rid, payload)` / `editEducation(rid, id, payload)` | 官方学历码 `1/2/4/5/6/7/8`（MBA 设 `isMba: true`）；`isFullTime`/`isOverseas` 须显式布尔值；毕业时间须具体 `YYYY-MM` |
| 7 | 语言能力 | `languageAdd(rid, payload)` / `languageEdit(rid, id, payload)` | 编辑态**语种 `skillType` 锁定不可改**；熟练度 `4/5/6`；`skillCertificationQueries` 按语种证书表查码 |
| 8 | 专业技能 | `getSkillItAdd(rid, payload)` / `getSkillItEdit(rid, id, payload)` | 仅支持官方标准 IT 技能库（81 项），不可重复添加，不可混入 `22xx` 语言码；熟练度 **`0`精通/`1`熟练/`3`良好/`2`一般** |
| 9 | 资格证书 | `getCertificatedd(rid, payload)` / `getCertificateEdit(rid, id, payload)` | 单条增改不整表覆盖；**上限 20 条**（超限报 `201604`）；须命中官方 489 项证书字典 |

- **底稿 Merge 铁律**：调用 `scripts/job51_payloads.py` 对应构造器，始终以 `resumeInfo` 原条目为底稿、保留原 `id`，残缺底稿或缺 `id` 一律 fail-closed 阻断，防止服务端将更新静默转为新增写重。
- **多段不删铁律**：列表模块只做匹配更新与缺失新增，**严禁调用任何删除方法删减用户原有经历/意向/证书/技能**。

## 4. 官方随包码表与真值枚举（来自 `dictStore` & 组件真机抽取）
- 随包精简字典 `references/job51_flat_dicts.json`（56.7 KB：414 城市、61 行业、1049 职能、81 IT 技能、30 语种与语言证书、489 官方证书、7 档公司规模、11 种公司性质）配合纯标准库 CLI `scripts/job51_codes.py`：
  ```bash
  python3 "<skill_dir>/scripts/job51_codes.py" lookup --kind cities --name "广州"
  python3 "<skill_dir>/scripts/job51_codes.py" lookup --kind it_skills --name "Python"
  python3 "<skill_dir>/scripts/job51_codes.py" lookup-lang --language "英语"
  ```
- **实测官方真值枚举**（已纠正历史错码）：
  - **身份 `personAsLabel`**：`1`职场人 / `2`在校生
  - **求职状态 `currentSituation`**：职场人 `1`离职-周内到岗 / `2`在职-月内到岗 / `3`在职-观望机会；学生 `4`周内到岗 / `5`月内到岗 / `6`观望机会（**严禁传 `0`**）
  - **政治面貌 `politicsStatus`**（`dictStore.d_politics`）：`01`中共党员 / `02`共青团员 / `03`民主党派人士 / `04`无党派民主人士 / `05`普通公民（群众）/ `06`中共预备党员
  - **学历 `degree`**（`options8`）：`1`初中及以下 / `2`高中 / `4`中技/中专 / `5`大专 / `6`本科 / `7`硕士 / `8`博士（MBA/EMBA 置 `degree="7"` + `isMba=true`）
  - **工作类型 `workType` / `seekType`**：`0`全职 / `1`兼职 / `2`实习
  - **IT 技能熟练度 `ability`**：`0`精通 / `1`熟练 / `3`良好 / `2`一般（注意 `3` 为良好、`2` 为一般！）
  - **语言能力熟练度 `ability`**：`4`简单沟通/读写 / `5`读写熟练 / `6`听说读写流利
- **时间与派生字段**：具体月传 `"YYYY-MM"`；「至今」`endTime` 传 **`null`**（传 `"至今"` 报 `100004`）；更新既有条目修改起止时间时必须剔除旧 `startTimeString`/`endTimeString` 由服务端重算。
- **查码未命中处理**：先复用官网原条目 code；仍未命中时**绝不做泛化子串猜测或填默认码**，改降级到页面弹窗搜索点选（`JbsResumeExpectedCityDialog`、`JbsDictFuntypePopup`、`SelectCategoryDialog`、`Certificate` 搜索弹窗），或记入 `failed_fields` 告知用户。

## 5. 附件简历管理
- 先核对 `PCResume.$data.attachmentResumeList.length` 与 `attachmentResumeCountLimit`（上限 **3 份**）；**满 3 份时绝不自动删除用户旧附件**，停下交由用户决定删哪份。
- 未满 3 份时点击右侧 `.resume_right`「附件管理」上传入口并注入本地 PDF，绝不触发附件覆盖在线简历。

## 6. 双向 Diff 字段映射、白名单与 3→1 粒度变换（51job ↔ JobHunter 知识表单）
- **多段经历 `supported_fields` 白名单**（`to-site` 必填，自动隐藏 51job 不支持的大表单多余字段）：
  - 工作经历：`["公司名称", "职位名称", "职位类别", "所属行业", "公司规模", "公司性质", "起止时间", "工作内容", "技能 / 关键词", "是否实习经历"]`
    - `field_types`: `{"是否实习经历": "boolean"}`
  - 项目经历：`["项目名称", "所属公司", "起止时间", "项目描述"]`
    - **3 → 1 粒度变换**：51job 项目仅有单栏「项目描述」（≤2000 字），大表单含 `description`/`responsibilities`/`achievement` 时调用 `merge_project_3_to_1(..., max_len=2000)` 确定性拼合并附 `transform_hints: ["3→1 拼合预览"]`。
  - 教育经历：`["学校", "专业", "学历", "是否全日制", "海外学习经历", "起止时间", "专业描述"]`
    - `field_types`: `{"是否全日制": "boolean", "海外学习经历": "boolean"}`
- **标量与集合映射**：
  - 基本信息：姓名/性别/出生年月/手机/邮箱（只读锁定）/ 身份 / 求职状态 / 参加工作时间 / 居住地 / 户口所在地 / 政治面貌（`sensitive: true`）/ 微信号
  - 个人优势 ⇒ `summary`；求职意向 ⇒ `expected_role` / `expected_city` / `expected_salary` / `expected_industry` / `job_nature`
  - 语言能力 ⇒ `english_level`；专业技能 ⇒ `technical_skills`；资格证书 ⇒ `certifications`

## 7. 红线与收尾
- **只填不投**：绝不点击「申请职位 / 投递 / 打招呼」；绝不触碰「隐私设置 / 屏蔽公司 / 公开状态」；绝不自动删旧附件或旧经历。
- **标准闭环**：`Page.bringToFront` → `save-backup` 锁底稿 → `review-ui --stage to-site` 可视化总确认 → 逐模块调 `resumeApi` 写回并 `Page.reload` 校验 → 暂停请用户肉眼复核（异常时用 `site_backup_before.json` 一键回退）→ `review-ui --stage to-jobhunter` 反哺扩充知识表单 → `submit-receipt` 提交脱敏回执（严禁含真实姓名/手机/邮箱/Cookie/简历正文）。

## 8. 实测踩坑与写回顺序（2026-12-31 真机，可复用）
- **「至今」条目编辑后的日期串回退**：对 `endTimeString="至今"` 的既有工作/项目条目调用 `editWorkExp` / `getProjectEdit` 时，若本次 payload 未携带 `endTime`，服务端会用落库 `endTime`（当月 `YYYY-MM`）把 `endTimeString` 重算成数字月份（如 `2026.12`）。修复：再调一次编辑接口并显式传 `endTime: ""`（官网表单对「至今」的取值即空串），即可恢复 `endTimeString="至今"`。
- **写完 work/project 后复核 `accountInfo.workYearMonth`**：真机出现过 `editBaseInfo` 写新值并 reload 确认生效后，编辑工作经历后该值被服务端回退为旧值。建议把 `editBaseInfo` 放到最后一步补写一次，并在收尾 `Page.reload` 后逐项复核。
- **projects 顺序会被 startTime 重排**：改过起止时间后 `resumeInfo.projects[]` 按 startTime 倒序重排，后续编辑一律按 `id` 定位（勿按索引）。
- **API 签名必须显式传参**：`editWorkExp(resumeId, workId, payload, {loading:false})` 等四参接口漏传 `workId`（把 payload 当第二个参数）会把 URL 拼成 `.../works/[object%20Object]` 返回 400，前端 Promise 落 `undefined`；调用方务必显式传 `(rid, id, payload)`。

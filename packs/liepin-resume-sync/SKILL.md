---
name: liepin-resume-sync
description: 猎聘在线简历回传（resume-sync）站点手册：原生 CDP 同源 fetch 读取 web-resume-detail、全 10 模块安全写回 API 与底稿 Merge 防误清配方、精简随包码表、干扰弹窗与附件上传、双向 Diff 与「只填不投」红线。
---

# 猎聘在线简历回传（liepin-resume-sync）

配合 `jobhunter-external-resume-sync` 主 Skill 使用；本文件沉淀猎聘站点专属入口、登录态判定、10 大模块已实测 API 契约、随包码表与安全构造助手（`scripts/liepin_codes.py` + `scripts/liepin_payloads.py` + `references/liepin_flat_dicts.json`）、干扰弹窗与附件上传避坑指南。

## 1. 入口与登录态
- 在线简历编辑页：`https://c.liepin.com/resume/edit`
- 附件简历直达入口：`https://c.liepin.com/resume/edit?editType=attachment`（满 3 份槽位时页面不再渲染上传按钮，URL 参数为唯一稳定入口）
- 推荐复用**持久化登录态浏览器**：带 `--remote-debugging-port=<port>` + 固定 `--user-data-dir` 的 Chrome/Edge（JobHunter 默认猎聘端口 `9226`，`profile=liepin`）。
- **登录态判定红线（实测避坑）**：
  - 猎聘在**未登录态下 Cookie 同样存在 `XSRF-TOKEN`**，切勿仅靠 `XSRF-TOKEN` 判定已登录！
  - 必须同时满足：① 当前 URL 不包含 `loginBackUrl` / `/login` / `passport`；② 调用 `web-resume-detail` 返回 `flag === 1` 且 `data.resId` 非空。
  - 遇未登录 / 扫码 / 验证码：立即停在可见浏览器窗口请用户亲手完成登录，严禁自动登录或绕过验证。

## 2. 读取在线简历现值（优先）
- 页面同源接口：`POST https://api-c.liepin.com/api/com.liepin.cresume.web-resume-detail`
- 请求格式：`application/x-www-form-urlencoded`，`body: "encryResId="`，`credentials: "include"`。
- **必备请求头**（在 `https://c.liepin.com/resume/edit` 页面上下文内 `fetch` 即可，无需动态签名）：
  ```json
  {
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/x-www-form-urlencoded",
    "X-Client-Type": "web",
    "X-Fscp-Fe-Version": "",
    "X-Fscp-Version": "1.1",
    "X-Fscp-Std-Info": "{\"client_id\":\"40106\"}",
    "X-Fscp-Bi-Stat": "{\"location\":\"https://c.liepin.com/resume/edit\"}",
    "X-Fscp-Trace-Id": "<crypto.randomUUID()>",
    "X-Requested-With": "XMLHttpRequest",
    "X-XSRF-TOKEN": "<从 document.cookie 读取并 decodeURIComponent 的 XSRF-TOKEN>"
  }
  ```
- 返回 `flag === 1` 时，`data` 一步包含完整现值与每段 `id` / 官方 `code`：
  - `resId`（加密简历 ID，所有写接口必填 `encryResId`）
  - `baseInfo`：`realName`、`showName`、`namePrivacy`（`1`显示先生/女士）、`sex`、`birthday`（`YYYYMMDD`）、`cityCode`/`cityName`、`workStatusCode`/`workStatusName`、`politicalStatusCode`/`politicalStatusName`、`startJob`/`startJobMonth`、`fromStudent`、`mobile`/`email`/`wechat`、`nowSalary`/`nowSalaryMonths`/`nowSalarySecret`、`houseHold`/`nationality`、`eduLevel`
  - `selfDescr`（优势亮点）、`additionalInfo`（附加信息）
  - `jobWants[]`（求职期望，含 `id`/`dqCode`/`otherExpectDqCodes`/`jobtitleCode`/`industryCodes`/`wantSalaryLow`/`wantSalaryHigh`/`wantSalaryMonths`）
  - `workExperiences[]`（工作经历，含 `id`/`compName`/`title`/`dept`/`dqCode`/`industryCode`/`jobtitleCode`/`duty`/`start`/`end`/`workType`/`shieldComp`/`report`/`subordinate`/`salaryMonths`）
  - `projectExperiences[]`（项目经历，含 `id`/`projectName`/`compName`/`title`/`start`/`end`/`descr`/`duty`/`achievement`）
  - `eduExperiences[]`（教育经历，含 `id`/`school`/`degree`/`degreeName`/`special`/`tz`/`start`/`end`/`experience`）
  - `credential`（`{codes: [...], names: [...]}` 资格证书）
  - `labels[]`（`[{label, type}]` 技能标签）
  - `languages[]`（`[{code, name, degreeCode, degreeName, levelCode, levelName}]` 语言能力）
  - `attachmentResumeList[]`（当前账号已上传附件清单，可直接核对是否满 3 份槽位，无需爬 DOM）
  - `portfolio`（作品集链接/图片，含 `auditStatus`，**默认只读展示与反哺 JobHunter，不盲写以防触发审核**）
- 动网页前必须先调用 `resume_sync_cli.py save-backup` 锁定不可变原始备份 `site_backup_before.json`。

## 3. 10 大模块写回 API 契约（全字段 & CRUD 真机实测通过）
> 所有写接口统一前缀 `https://api-c.liepin.com/api/`，请求头同第 2 节（JSON 接口 `Content-Type` 改为 `application/json;charset=utf-8;`，顶层包一层 `{"data": {...}}`）。每写完一个模块间隔 **1.5~3 秒** 重调 `web-resume-detail` 校验落库结果，再操作下一模块。

| # | 模块 | 写回接口路径 | 格式 | 更新 vs 新增规则与关键限制 |
|---|---|---|---|---|
| 1 | 基本信息 | `com.liepin.cresume.save-base-info` | `form` | 必以完整 `baseInfo` 为底稿（保留 `realName`/`houseHold`/`nationality` 等键，非空原样透传防误清）；**跳过实名/手机/邮箱/头像** |
| 2 | 优势亮点 | `com.liepin.cresume.save-self-assess` | `JSON` | `{encryResId, selfAssessment}`；上限 **1000 字** |
| 3 | 求职期望 | `com.liepin.cresume.save-job-want.v4` | `JSON` | 传 `id` 更新，不传新增；**上限 3 条**（超限返回 `flag:0 "最多只能添加3条期望"`） |
| 4 | 工作经历 | `com.liepin.cresume.save-work-exp.v3` | `JSON` | 传 `id` 更新，不传新增；`duty` 须 **10~1000 字**；`workType` `1`=全职/`2`=实习；`shieldComp` 默认锁定，仅审阅页手动解锁（`unlocked_privacy_fields`）后传 `allow_shield_change=True` 才写回 |
| 5 | 项目经历 | `com.liepin.cresume.save-project-exp` | `JSON` | 传 `id` 更新，不传新增；`desc`/`duty`/`achievement` 均 ≤1000 字（`duty` 非空时 ≥10 字） |
| 6 | 教育经历 | `com.liepin.cresume.save-edu-exp.v2` | `JSON` | 传 `id` 更新，不传新增；`tz` `1`=统招/`0`=非统招；`experience` 空或 **10~300 字** |
| 7 | 资格证书 | `com.liepin.cresume.save-credential` | `form` | `encryResId` + `credentialCodes`（JSON 数组字符串）；**整表替换！** |
| 8 | 技能标签 | `com.liepin.cresume.save-personal-labels` | `JSON` | `{encryResId, labels:[{label,type:1}]}`；**整表替换！上限 10 个，单标签 ≤15 字** |
| 9 | 语言能力 | `com.liepin.cresume.save-language` | `JSON` | 更新已有语种必带 `originalCode=code`；新增不带 `originalCode`；可带或省略 `levelCode` |
| 10 | 附加信息 | `com.liepin.cresume.save-addition-info` | `form` | `encryResId` + `additionInfo`；上限 **1000 字** |

- **底稿 Merge 铁律**：每次调 `save-*` 前必须以 `web-resume-detail` 原记录为底稿，仅覆盖用户在 `review-ui` 中明确勾选 `apply` 的字段（直接调用 `scripts/liepin_payloads.py` 构造器），杜绝未传字段被接口静默清空。
- **多段不删铁律**：列表模块（求职期望 / 工作 / 项目 / 教育 / 语言）**只做匹配更新（带原 `id`/`originalCode`）与缺失新增，严禁调用任何 `delete-*` 接口删除用户原有记录**。

## 4. 格式规范、随包码表与避坑配方

### 4.1 锁定与隐私字段
- **永久锁定只读**：`realName`（触发改名审核）、`mobile`（绑定手机）、`email`（验证邮箱）、`photo`（头像审核），仅只读比对与反哺，不通过脚本覆写。
- **隐私布尔开关（默认锁定 · 支持手动解锁）**：`workExperiences[].shieldComp`（对该公司屏蔽简历）摸排时**必须采集并展示**（`field_types: boolean`、`privacy_fields`），审阅页默认锁定保留官网原值且不反哺进大表单；仅当用户在审阅页显式点击「手动解锁修改」并出现在 `unlocked_privacy_fields` 中时，才调 `build_work_exp_payload(..., allow_shield_change=True)` 定点写回。

### 4.2 日期与薪资格式
- **生日**（`birthday`）：8 位 `YYYYMMDD`（如 `19960701`，仅知年月时日补 `01`）。
- **起止年月**（`startDate`/`endDate`）：6 位 `YYYYMM`；「至今」统一传 **`"999999"`**；项目仅有单点时间时 `endDate = startDate`。
- **参加工作时间**：拆为 `startJobYear`（4 位）与 `startJobMonth`（2 位补零）。
- **薪资**：`nowSalary` / `wantSalaryLow` / `wantSalaryHigh` 均为**整数元**（如 `25k → 25000`），配合 `nowSalaryMonths` / `wantSalaryMonths`（如 `12`/`14`）。

### 4.3 随包码表与固定枚举（严禁瞎填兜底码）
- 本 Skill 自带精简扁平字典 `references/liepin_flat_dicts.json`（694 城市、138 行业、1006 七位三级职位、697 证书、20 语种）与纯标准库助手 `scripts/liepin_codes.py`：
  ```bash
  python3 "<skill_dir>/scripts/liepin_codes.py" lookup --kind jobs --name "产品经理"
  python3 "<skill_dir>/scripts/liepin_codes.py" lookup-lang --language "英语"
  ```
- **实测固定枚举**（切勿采信其他旧文件手写码）：
  - 学历 `degree`：`010`博士 / `020`MBA/EMBA / `030`硕士 / `040`本科 / `050`大专 / `060`中专/中技 / `080`高中 / `090`初中及以下
  - 职场人求职状态 `workStatusCode`：`0`在职，看看新机会 / `1`离职，正在找工作 / `2`在职，急寻新工作 / `3`在职，暂无跳槽打算（在校生 `4~7`）
  - 政治面貌 `politicalStatusCode`：`1`中共党员 / `2`中共预备党员 / `3`共青团员 / `4`群众 / `5`民主党派 / `6`其他
  - 期望行业 `industryCodes`：至少 1 个，逗号分隔，不限传 `"000"`
- **查码未命中处理**：先复用官网该段原 `code`；仍未命中时**严禁硬填默认城市或默认职位**，改降级到页面 DOM 搜索点选，或跳过并记入 `failed_fields` 告知用户。

### 4.4 字数限制与整表替换保护
- **禁止凑字数**：工作职责（10~1000 字）、项目职责（非空 ≥10 字）、在校经历（10~300 字）若本地内容不足 10 字，**严禁自动拼接虚假占位句**，应提示用户在确认页补充或跳过该字段。
- **整表替换保护**：
  - `save-credential` 默认以官网 `credential.codes` 做并集（`mode="merge"`）；若任一目标证书未命中字典，**立即中止提交**，防止静默清空官网原证书。
  - `save-personal-labels` 单标签 >15 字或总数 >10 个时先提示裁剪确认，不静默丢弃。

## 5. 干扰弹窗、空壳页与 2026-10 改版选择器避坑
- **2026-10 前端改版**：Ant Design 组件前缀为 `.ant-c-*`（兼容旧 `.ant-*`），业务 class 为 CSS Modules 哈希后缀（必须用前缀属性选择器匹配：`[class*="attachmentView--"]`、`[class*="attachmentCard--"]`、`[class*="fileName--"]`、`[class*="actionEdit--"]`）。
- **空壳页恢复**：若进页后未渲染简历内容或接口短暂失败，等待 3 秒重载（最多 2 次）再继续。
- **简历同步连环干扰弹窗**（上传附件或进入简历页偶发）：
  1. 「经历可同步至在线简历中」→ 点可见 `.ant-c-modal-close, .ant-modal-close` 关闭；
  2. 「暂不同步 / 退出同步」→ 如追问「请问你退出的原因是」，选任意客观项（如「现在没时间确认，稍后同步」）并点「提交并退出 / 确定」，防止官网用附件解析覆盖用户已确认的在线简历。

## 6. 附件简历上传
- 先看 `web-resume-detail` 的 `attachmentResumeList.length`：上限 **3 份**；**满 3 份时绝不自动删除用户旧附件**，停下交由用户决定删哪份。
- 导航至 `https://c.liepin.com/resume/edit?editType=attachment` 打开上传弹窗，文件名消毒（非法字符转 `_`、截断 ≤20 字符）。
- 优先定位可见弹窗内 `.ant-c-upload input[type="file"], .ant-upload input[type="file"]` 用 CDP `DOM.setFileInputFiles` 注入本地 PDF 绝对路径，轮询 `attachmentResumeList` 核对新附件入库；若原生注入未生效再降级 TDOSS + React Fiber。
- 上传完成后立即按第 5 节关闭「经历同步」弹窗，避免覆盖在线简历。

## 7. 双向 Diff 字段映射、白名单与粒度变换（猎聘 ↔ JobHunter 知识表单）
- **多段经历 `supported_fields` 白名单**（`to-site` 必填，自动隐藏猎聘不支持的如工作经历 `技能/关键词`、项目经历 `项目链接`）：
  - 工作经历：`["公司名称", "职位名称", "所属部门", "所属行业", "工作城市", "职位类别", "起止时间", "工作内容", "汇报对象", "下属人数", "薪资月数", "是否实习经历", "对该公司屏蔽简历"]`
    - `field_types`: `{"是否实习经历": "boolean", "对该公司屏蔽简历": "boolean"}`；`privacy_fields`: `["对该公司屏蔽简历"]`
  - 项目经历：`["项目名称", "所属公司", "担任角色", "起止时间", "项目描述", "项目职责", "项目业绩"]`
    - **1 → 3 粒度变换**：若大表单仅填了单段 `description`（`responsibilities`/`achievement` 为空），先调用 `split_project_1_to_3(text, min_duty_len=10)` 解析结构标记（职责不足 10 字自动留空并归入「项目描述」）；无标记时 Agent 仅对原文句子零编造归类拆分为 3 栏，并标注 `transform_hints: ["1→3 拆分待核对"]` 供审阅页核对。
  - 教育经历：`["学校", "专业", "学历", "是否全日制", "起止时间", "在校经历"]`（`field_types`: `{"是否全日制": "boolean"}`）
- **标量与集合映射**：
  - 基本信息：姓名（只读）/ 性别 / 出生年月 / 现居城市 / 求职状态 / 政治面貌（`sensitive: true`）/ 参加工作时间 / 手机号·邮箱（只读）/ 微信号 / 目前薪资 / 薪资保密（`boolean`）/ 显示先生女士（`boolean`）
  - 优势亮点 ⇒ `summary`；附加信息 ⇒ `additional_info`；作品集链接（只读）⇒ `portfolio_url`
  - 求职期望：期望职位 ⇒ `expected_role`、期望城市(+其他城市) ⇒ `expected_city`、期望薪资 ⇒ `expected_salary`、期望行业 ⇒ `expected_industry`
  - 资格证书 ⇒ `certifications`；技能标签 ⇒ `technical_skills`；语言能力 ⇒ `english_level`

## 8. 红线与收尾
- **只填不投**：绝不点击「投递 / 立即沟通 / 提交申请」；绝不触碰「简历公开状态」；`shieldComp` 默认锁定，仅限用户在审阅页显式解锁后本次定点写回。
- **标准闭环**：`save-backup` 锁底稿 → `review-ui --stage to-site` 可视化总确认 → 逐模块调 API 写回并回读 `web-resume-detail` 校验 → 暂停请用户肉眼复核（异常时直接用 `site_backup_before.json` 调同款 API 按模块一键无损回退）→ `review-ui --stage to-jobhunter` 反哺扩充知识表单 → `submit-receipt` 提交脱敏回执（严禁含真实姓名/手机/邮箱/Cookie/简历正文）。

---
name: zhilian-resume-sync
description: 智联招聘在线简历回传（resume-sync）站点手册：原生 CDP 读取 Vuex currentResume、全 11 模块统一 updateResumeAction 安全写回与底稿 Merge 配方、精简官方随包码表、难点击 DOM 控件降级配方、附件满槽保护、双向 Diff 与「只填不投」红线。
---

# 智联招聘在线简历回传（zhilian-resume-sync）

配合 `jobhunter-external-resume-sync` 主 Skill 使用；本文件沉淀智联招聘站点专属入口、登录态与空壳页守卫、全 11 模块真机验证通过的 Vuex Action 契约、随包官方码表与安全构造助手（`scripts/zhilian_codes.py` + `scripts/zhilian_payloads.py` + `references/zhilian_flat_dicts.json`）、难点击深层控件降级配方与避坑指南。

## 1. 入口、登录态与白纸空壳守卫
- 在线简历页：`https://i.zhaopin.com/resume`（Vue2 + iView + 自研 `s-dialog / s-cascader`）。
- 推荐复用**持久化登录态浏览器**：带 `--remote-debugging-port=<port>` + 固定 `--user-data-dir` 的 Edge/Chrome（JobHunter 默认智联端口 `9250`，`profile=zhilian`）。
- **登录态与空壳页防误判红线**：
  - URL 含 `login` / `passport` 时立即停在可见浏览器窗口请用户人工扫码/登录，严禁自动登录或过验证。
  - **白纸空壳事故防范**：`#root.__vue__.$store.state.resume.currentResume` 对象先于业务数据挂载，切勿仅靠对象存在就判定读取成功！必须同时确认：
    1. `resumeList[resumeIndex].resumeId` 非空且不为 `0`；
    2. `Profile[0].name` 或任意业务节点非空（若为空须等待 6 秒二次确认，防止将网络延迟误判为空白简历）。
  - 进页偶发「附件可同步至在线简历」浮层时：**只点 `×` 关闭，严禁点「同步至在线简历」**。

## 2. 读取在线简历现值（优先）
- 在 `https://i.zhaopin.com/resume` 页面内直接通过原生 CDP `Runtime.evaluate` 读取 Vuex store（含最新服务端数据可先 `await store.dispatch('resume/getResumeAction', {resumeId, resumeNumber, lang})`）：
  - `rs = document.querySelector('#root').__vue__.$store.state.resume`
  - `rl = rs.resumeList[rs.resumeIndex]` → 取 `resumeId`、`resumeNumber`、`rs.lang`（中文 `1`）
  - `cr = rs.currentResume` 一步包含全部 11 业务节点与 `path`：
    - `Profile[0]`（基本信息 + `currentStatus` 求职状态）
    - `SelfEvaluate[0]`（个人优势 `selfEvaContent`）
    - `UnifiedPurpose[]`（求职意向，含 `preferredJobNature`/`pnewPreferredJobType`/`preferredLocation`/`pnewPreferredIndustry`/`preferredSalaryMin`/`preferredSalaryMax`）
    - `WorkExperience[]`（工作/实习经历，含 `companyName`/`jobTitle`/`wnewIndustry`/`wnewJobSubType`/`startDate`/`endDate`/`realSalary`/`workDesc`/`internshipWork`/`skillTagList`）
    - `EducationExperience[]`（教育经历，含 `eduSchoolName`/`eduMajorV`/`eduBackground`/`eduFullTime`/`eduOverseaseExperience`/`degreeCertificate`/`eduStartDateFormat`/`eduEndDateFormat`）
    - `ProjectExperience[]`（项目经历，含 `proExpProjectName`/`proExpStartDate`/`proExpEndDate`/`proExpIsCurrent`/`proExpProjectDesc`）
    - `TrainExperience[]`（培训经历，含 `trainAgency`/`trainCourse`/`trainStartDate`/`trainEndDate`/`trainDesc`）
    - `LanguageSkill[]`（语言能力，含 `langLanguageT`/`langLSProficiency`/`langRWProficiency`/`langCertificatesFormat`——注意读写异名：读取为 `langCertificatesFormat`，写回 `updateResumeAction` 为 `langCertificates`）
    - `Certificate[]`（获得证书，含 `certUserdefName`/`certificateId`/`certType`/`certSubType`/`certDate`/`certDateFormat`）
    - `ProfessionalSkill[]`（专业技能，含 `proskillName`/`proskillLevel`/`proskillUseTime`）
  - 附件简历列表在 `rs.parseResumeList`（上限 **3 份**）；个人作品（`PictureEnclosure`，上限 10 份）默认只读不盲写。
- 动网页前必须先调用 `resume_sync_cli.py save-backup` 锁定不可变原始备份 `site_backup_before.json`。

## 3. 全 11 模块写回契约（真机全量增/改/校验通过）
> **统一主通道**：全部 11 个模块（含获得证书 `Certificate`！）均通过页面内置 Vuex Action 写回，自动复用智联前端加密签名（底层 `fe-api.zhaopin.com/c/i/resume/node-encrypt`）：
> ```js
> await store.dispatch('resume/updateResumeAction', {
>   resumeId: rl.resumeId, resumeNumber: rl.resumeNumber,
>   nodeName: '<NodeName>', lang: rs.lang, values: <payload>
> });
> ```
> 每写完一条间隔 **1.5~2.5 秒** 重调 `store.dispatch('resume/getResumeAction', ...)` 回读校验落库结果，再写下一条。

| # | 模块 | `nodeName` | 更新 vs 新增规则与实测硬限制 |
|---|---|---|---|
| 1 | 基本信息 | `Profile` | 以完整 `Profile[0]` 为底稿保留 `path="Profile[0]"`；**跳过姓名/手机/邮箱/头像** |
| 2 | 求职状态 | `Profile` | 同上，修改 `currentStatus`（职场人/学生各自 1~4） |
| 3 | 求职意向 | `UnifiedPurpose` | 传原 `path` 更新，`path: null` 新增；**全职上限 3 条**（满 3/3 服务端拒增；页面点添加会自动切兼职） |
| 4 | 个人优势 | `SelfEvaluate` | `selfEvaContent` **上限 500 字**（超限会静默失败！） |
| 5 | 工作/实习经历 | `WorkExperience` | 传原 `path` 更新，`path: null` 新增；`workDesc` **≤3000 字**；`internshipWork` `"1"`实习/`"2"`非实习 |
| 6 | 教育经历 | `EducationExperience` | 传原 `path` 更新，`path: null` 新增；`eduFullTime` `"y"`/`"n"`；`eduOverseaseExperience` & `degreeCertificate` `"1"`/`"2"` |
| 7 | 项目经历 | `ProjectExperience` | 传原 `path` 更新，`path: null` 新增；智联仅单栏 `proExpProjectDesc` **≤2000 字**；至今须同步置 `proExpIsCurrent="true"` |
| 8 | 培训经历 | `TrainExperience` | 传原 `path` 更新，`path: null` 新增；`trainDesc` ≤1000 字 |
| 9 | 语言能力 | `LanguageSkill` | 传原 `path` 更新，`path: null` 新增；听说/读写 4 档：`一般`/`良好`/`熟练`/`精通`；证书列表读 `langCertificatesFormat`、写 `langCertificates` |
| 10 | 获得证书 | `Certificate` | **实测纠正**：旧版 `saveCertificationList` 整表接口已失效！统一改用 `updateResumeAction` 单条增改（载荷须携带 `certType`/`certSubType`/`certDate`/`certDateFormat` 四键，UI 仅填名称无值时按真机协议传 `""`/`0` 占位，缺键会报错），绝不误删旧证书 |
| 11 | 专业技能 | `ProfessionalSkill` | 传原 `path` 更新，`path: null` 新增；`proskillUseTime` **仅传纯数字月数**（传「5年」会导致官网显示 `NaN月`） |

- **底稿 Merge 铁律**：调用 `scripts/zhilian_payloads.py` 对应构造器，始终以 `currentResume` 原条目为底稿、仅覆盖审阅页勾选 `apply` 的字段，严禁裸对象覆盖清空其他键。
- **多段不删铁律**：列表模块只做匹配更新与缺失新增，**严禁调用任何删段动作删除用户原有经历/证书/技能**。

## 4. 格式规范、官方随包码表与避坑配方

### 4.1 锁定字段与官方真值枚举（来自 `store.state.common.commonData`）
- **永久锁定只读**：`name`（智联改名有剩余次数限制 + `NameConfirmModal`）、`mobile`（绑定手机）、`email`（验证邮箱）、`photo`（头像）；右侧栏「招聘方主动查看权限 / 屏蔽企业」属全局隐私红线，绝不触碰。
- **随包精简码表**：`references/zhilian_flat_dicts.json`（35 省、376 城市+省码映射、181 行业、1161 三级职位、154 官方证书、23 语种+证书）配合纯标准库 CLI `scripts/zhilian_codes.py`：
  ```bash
  python3 "<skill_dir>/scripts/zhilian_codes.py" lookup --kind cities --name "深圳"
  python3 "<skill_dir>/scripts/zhilian_codes.py" lookup --kind jobs --name "全栈工程师"
  python3 "<skill_dir>/scripts/zhilian_codes.py" lookup-lang --language "英语"
  ```
- **实测官方真值枚举**（已纠正历史旧脚本中的 3 处错误码）：
  - **学历 `eduBackground`**：`1`博士 / `10`MBA/EMBA / `3`硕士 / `4`本科 / `5`大专 / `12`中专/中技 / `7`高中 / `9`初中及以下
  - **政治面貌 `politicalAffiliation`**：`1`中共党员（含预备党员）/ `2`民主党派 / `3`无党派人士 / `5`团员 / `6`群众（**无 `4`**）
  - **职场人求职状态 `currentStatus`**：`1`在职-正在找工作 / `2`离职-正在找工作 / `4`在职-看看机会 / `3`在职-暂不找工作（学生 `1`在校-正在找工作 / `2`离校-正在找工作 / `4`在校-看看机会 / `3`在校-暂不找工作）
  - **工作性质 `preferredJobNature`**：`2`全职 / `1`兼职 / `4`实习 / `5`校园；期望行业不限传 `"-99"` + `industryUnlimited: true`
  - **现居国外**：`currentProvince="480"`, `currentCity="480"`, `currentCityDistrictId="0"`, `foreign=true`
- **日期约定**：具体月为毫秒时间戳 + `"YYYY/MM/01 00:00:00"`；「至今」统一为 `0` + `"1970/01/01 08:00:00"`（项目另置 `proExpIsCurrent: "true"`）。
- **查码未命中处理**：先复用官网原记录 `code`；仍未命中时**严禁瞎填默认码**，改用第 5 节 DOM 弹窗搜索点选，或记入 `failed_fields` 告知用户。

## 5. 难点击深层控件 DOM 降级配方（全真机实测）
当字典未命中需降级操作页面 UI 时，必须遵循以下实测避坑规则：
1. **Hover 隐藏编辑按钮**：`.job-status__edit`、`.wanna-edit`、`.job-exp-pre-item-edit`、`.zp-edit-icon`、`.certificate-edit` 默认隐藏直至悬停，直接 JS `el.click()` 可稳定展开编辑表单。
2. **自定义 `.select-input` + 全屏遮罩 `.s-dialog`**：
   - 户口/现居城市、期望职位/行业/城市、工作行业、语言证书均为 `div.select-input`（非 `<input>`），点开后渲染 `.s-dialog`（均内置 `input.s-input__inner` 搜索框，优先搜词点选）。
   - 多选弹窗（期望行业、拥有技能）底栏必点 **`确定 · N`** 才回填；取消弹窗必点 **`.s-dialog__icon.s-icon-guanbi`**（不能找 `.ivu-modal-close`，否则全屏遮罩会拦住后续所有点击）。
3. **工作经历「职位名称」与「拥有技能」**：
   - 职位名称点开 `.ivu-modal-wrap.job-type__modal`（内置 `input.ivu-input[placeholder="搜索职位名称"]`）；
   - 拥有技能点开 `.s-dialog.s-job-keyword-industry__dialog--theme-default`（问答多选 + 自定义）；自定义技能词可调 `POST https://fe-api.zhaopin.com/c/datanormalization/keyword-industry` 云端注册官方 ID。
   - **实测坑（2026-12-31 真机）**：`updateResumeAction` 的 WorkExperience 若携带自造 `skillId` 会**清空原有技能标签**（回读 `skillTagList=[]`、`skillTagsTranslation=""`）。正确姿势：在页面内 `fetch("https://fe-api.zhaopin.com/c/datanormalization/keyword-industry", {method:"POST", credentials:"include", headers:{"Content-Type":"application/json"}, body:JSON.stringify({isIndustry:false, value:"<技能词>", source:"C_WEB"})})` 取 `data.id` 官方 ID；再写回时携带 `skillTagList`（用真实 skillId）+ `skillTagStandard=<ids 逗号>` + `skillTagsTranslation=<逗号名称>` + `skillTags=JSON([{intKey:id,standard:...,strKey:"id",tagValue:name}])` + `preferenceQuestionAndAnswer=JSON([{id,pathId:-1}])`，1.5~2.5s 后 `getResumeAction` 回读校验 `skillTagList` 非空。
4. **iView 下拉 `.ivu-select-item`（如求职状态）**：纯 JS `.click()` 不会同步 Vue 状态，必须用 CDP 真实鼠标事件 **`Input.dispatchMouseEvent`（`mouseMoved` + `mousePressed` + `mouseReleased`）** 点击可见下拉项，再点「保存并更新」。
5. **文本输入防校验拦截**：证书/技能/公司名等输入框优先 `el.focus()` + CDP `Input.insertText` 写入。

## 6. 附件简历管理
- 先核对 `store.state.resume.parseResumeList.length`：上限 **3 份**；**满 3 份时页面隐藏 `input[type="file"]`，绝不自动删除用户旧附件**，停下交由用户决定删哪份。
- 未满 3 份时定位右侧 `.resume-analysis-entry input[type="file"]` 用 CDP `DOM.setFileInputFiles` 注入本地 PDF，并立即关闭可能弹出的「同步至在线简历」弹窗，避免覆盖在线简历。

## 7. 双向 Diff 字段映射、白名单与 3→1 粒度变换（智联 ↔ JobHunter 知识表单）
- **多段经历 `supported_fields` 白名单**（`to-site` 必填，自动隐藏智联不支持的大表单多余字段）：
  - 工作经历：`["公司名称", "所属行业", "职位名称", "职位类别", "起止时间", "当前月薪", "工作内容", "技能 / 关键词", "是否实习经历"]`
    - `field_types`: `{"是否实习经历": "boolean"}`
  - 项目经历：`["项目名称", "起止时间", "项目描述"]`
    - **3 → 1 粒度变换**：智联项目仅有单栏「项目描述」（≤2000 字），大表单含 `description`/`responsibilities`/`achievement` 时调用 `merge_project_3_to_1(..., max_len=2000)` 确定性拼合并附 `transform_hints: ["3→1 拼合预览"]`（超 2000 字标记超限提醒精简）。
  - 教育经历：`["学校", "专业", "学历", "是否全日制", "学位证书", "海外学习经历", "起止时间"]`
    - `field_types`: `{"是否全日制": "boolean", "学位证书": "boolean", "海外学习经历": "boolean"}`
- **标量与集合映射**：
  - 基本信息：姓名/手机/邮箱（只读锁定）/ 性别 / 当前身份 / 出生年月 / 参加工作时间 / 户口所在地 / 现居住城市（含国外） / 政治面貌（`sensitive: true`）
  - 求职状态 ⇒ `job_status`；个人优势 ⇒ `summary`（≤500 字）
  - 求职意向 ⇒ `expected_role` / `expected_city` / `expected_salary` / `expected_industry` / `job_nature`
  - 培训经历 ⇒ `additional_info` 或独立扩展段；语言能力 ⇒ `english_level`；获得证书 ⇒ `certifications`；专业技能 ⇒ `technical_skills`

## 8. 红线与收尾
- **只填不投**：绝不点击「投递 / 立即沟通 / 申请职位」；绝不触碰「招聘方主动查看权限 / 屏蔽企业」；绝不自动删旧附件或旧经历。
- **标准闭环**：`save-backup` 锁底稿 → `review-ui --stage to-site` 可视化总确认 → 逐模块调 `updateResumeAction` 写回并 `getResumeAction` 校验 → 暂停请用户肉眼复核（异常时直接用 `site_backup_before.json` 一键回退）→ `review-ui --stage to-jobhunter` 反哺扩充知识表单 → `submit-receipt` 提交脱敏回执（严禁含真实姓名/手机/邮箱/Cookie/简历正文）。

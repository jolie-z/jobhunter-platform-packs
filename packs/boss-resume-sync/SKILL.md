---
name: boss-resume-sync
description: BOSS直聘在线简历回传（resume-sync）站点手册：原生 CDP 读取 geek/preview/data.json、全模块深层控件操作（级联/弹窗/双联薪资/多选技能/年月翻页/新增经历）、敏感词避坑、附件上传、双向 Diff 与「只填不投」红线。
---

# BOSS直聘在线简历回传（boss-resume-sync）

配合 `jobhunter-external-resume-sync` 主 Skill 使用；本文件补充 BOSS 站点专属入口、接口、全部深层控件配方与实测避坑指南。

## 1. 入口与登录态
- 在线简历页：`https://www.zhipin.com/web/geek/resume`（登录后）
- 推荐复用**持久化登录态浏览器**：带 `--remote-debugging-port=<port>` + 固定 `--user-data-dir` 的 Chrome/Edge（如 `profile=boss`）。
- 遇扫码/验证码/登录墙：立即停下请用户在可见浏览器人工完成；严禁自动登录或过验证。
- **反自动化红线**：不要用 Playwright `connect_over_cdp` 直连该页面（曾观测到连接后页面被重置为 `about:blank`）。改用原生 CDP WebSocket，仅调用 `Runtime.evaluate`（`awaitPromise`）、`Input.insertText`、`Input.dispatchMouseEvent` 与 `DOM.setFileInputFiles`。

## 2. 读取在线简历现值（优先）
- 页面同源接口：`GET /wapi/zpgeek/resume/geek/preview/data.json`（返回 `code/message/zpData`）。
- 若在 `Runtime.evaluate` 中直接 `fetch` 返回 `code=121 请求不合法`（缺少页面签名头）：
  1. 启用 CDP `Network.enable`（`maxTotalBufferSize` 设为 20MB）；
  2. 执行 `Page.reload` 让页面自行发请求；
  3. 监听 `Network.responseReceived`（URL 含 `preview/data.json`）→ `Network.loadingFinished` → `Network.getResponseBody` 取原始 JSON。
- `zpData` 核心结构：
  - `baseInfo`：`name`/`nickName` 为脱敏展示名，`birthdayDesc`、`gender`（0=女/1=男）、`degreeCategory`、`workYears`/`workYearDesc`、`startWorkDateDesc`、`applyStatus`（0=离职-随时到岗 / 1=在职-暂不考虑 / 2=在职-考虑机会 / 3=在职-月内到岗）、`account`/`emailBlur`/`weixinBlur`（脱敏）、`freshGraduate`（0=职场人）
  - `userDesc`（个人优势）
  - `expectList`（`positionName`、`locationName`、`interestLocationList`、`lowSalary`/`highSalary`/`salaryDesc`、`industryDesc`/`industryList`、`expectType`）
  - `workExpList`（`companyName`、`industry`、`department`、`positionName`/`customPositionName`、`startDateStr`/`endDateStr`、`workContent`、`workPerformance`、`emphasis`）
  - `projectExpList`（`name`、`roleName`、`url`、`startDateStr`/`endDateStr`、`projectDesc`、`performance`）
  - `educationExpList`（`school`、`degree`/`degreeName`、`eduType`、`major`、`startYearStr`/`endYearStr`、`educationDesc`、`thesisTitle`/`thesisDesc`）
  - `certificationList`（每项含 `certId`/`certName`/`certType`/`certStatus`）、`moduleList`（10 个人信息 / 11 个人优势 / 24 求职期望 / 12 工作经历 / 13 项目经历 / 14 教育经历 / 16 资格证书 / 21 志愿服务 / 27 驻外选项）
- 动网页前必须先调用 `resume_sync_cli.py save-backup` 锁定不可变原始备份 `site_backup_before.json`。

## 3. 各模块入口、新增与保存/取消按钮（全实测）
> 编辑入口均为可见节点，直接 `el.click()` 展开；旧结构 `.item-primary.baseinfo-container` 可能是 `display:none` 隐藏模板，切勿点击。所有 `+ 添加` 按钮（`a.link-add`）默认悬停才显形，但可直接 `el.click()` 触发新增表单。

| 模块 (`#id`) | 编辑已有项 | 新增整段 | 保存按钮 (`ka` / 选择器) | 取消/关闭按钮 |
|---|---|---|---|---|
| 个人信息 (`#userinfo`) | `div[ka="user-resume-edit-userinfo"]` | — | `[ka="resume_form_baseinfo_ok"]` | `[ka="resume_form_baseinfo_cancel"]` |
| 个人优势 (`#summary`) | `li[ka="user-resume-edit-advantage"]` | — | `[ka="resume_form_advantage_ok"]` | `[ka="resume_form_advantage_cancel"]` |
| 求职期望 (`#purpose`) | `li[ka="user-resume-edit-expectation{i}"]` | `a[ka="user-resume-add-expectation"]` | `[ka="resume_form_expectation_ok"]` | `[ka="resume_form_expectation_cancel"]` |
| 工作经历 (`#history`) | `li[ka="user-resume-edit-workexp{i}"]` | `a[ka="user-resume-add-workexp"]` | `[ka="resume_form_work_ok"]` | `[ka="resume_form_work_cancel"]` |
| 项目经历 (`#project`) | `li[ka="user-resume-edit-project{i}"]` | `a[ka="user-resume-add-project"]` | `[ka="resume_form_project_ok"]` | `[ka="resume_form_project_cancel"]` |
| 教育经历 (`#education`) | `li[ka="user-resume-edit-eduexp{i}"]` | `a[ka="user-resume-add-eduexp"]` | `[ka="resume_form_education_ok"]` | `[ka="resume_form_education_cancel"]` |
| 资格证书 (`#certification`) | `li[ka="edit-certificate-click"]` | `a[ka="add-certificate-click"]` | `.certification-dialog .btn.btn-primary.btn-sure` | `.certification-dialog [ka="dialog_close"]` |
| 驻外选项 (`#stay-abroad`) | `li[ka="user-resume-edit-stayAbroad"]` | — | `[ka="resume_form_handicap_ok"]` | `[ka="resume_form_handicap_cancel"]` |

- **只读/脱敏字段注意（`#userinfo`）**：
  - 手机号（`[ka="resume_form_edit_phone"] input.input-disabled`）与牛人身份（`.ui-select-disabled`）在页面锁定不可编辑；
  - 微信号（`resume_form_edit_weixin`）与邮箱（`resume_form_edit_email`）进入编辑态默认留空（脱敏保护），未改动直接保存会保留原值，切勿误判为空值。
- **保存后校验**：点保存前先 `scrollIntoView({block:'center'})` 并收起任何展开的下拉框；保存后等 1.5~3 秒并用第 2 节方式重读 `preview/data.json` 校验落库结果，再操作下一模块。

## 4. 深层控件操作配方（全部已真机保存验证）

### 4.1 文本输入与表单校验避坑（工作经历新增必看）
- 普通 `input`/`textarea` 可用原生 prototype setter + 派发 `input`/`change`；
- **重要坑点（工作经历新增态）**：`#history .item-form` 的公司名称（`.ui-suggest input`）与工作内容（第一个 `textarea`）若仅靠 JS setter 赋值，可能触发 Vue 校验拦截或留在 `error` 态。**最稳做法**：先 `el.focus()` 再用 CDP 原生 `Input.insertText` 写入，填完所有项后点一下表单空白/标签（`.item-label`）收起下拉，再点击 `[ka="resume_form_work_ok"]`。
- 若工作经历点击「完成」后偶发弹出「工作经历排版优化」二次确认弹窗，按用户意图点击「直接保存 / 保持原文」按钮完成最终提交。

### 4.2 单选下拉（`.ui-select.ui-select-single`）
- 适用：**求职状态**（`#userinfo`）、**薪资上下限**（`[ka="resume_form_edit_salaryScope"]` 内 2 个 `.scope-select`）、**教育时间段起止年份**（`#education` 内 2 个 `.scope-select`）、**驻外时长**（`[ka="resume_form_edit_duration"]`）。
- 操作：点击内部 `.ui-select-inner` → 在对应 `.ui-select` 下的 `li.ui-select-item` 按文本精确匹配点击。
- **薪资双联顺序**：**必须先选下限**，等待 ~350ms 后上限下拉才会动态刷新为 `下限+1k` 起，再选上限。

### 4.3 行业选择弹窗（`.industry-dialog`）
- 触发：期望行业 `[ka="resume_form_edit_industryDesc"] input`（多选上限 3 个）或工作经历所属行业 `[ka="resume_form_edit_industryName"] input`（单选）。
- 选中：在可见 `.industry-dialog` 内按精确文本点击 `span`（如 `计算机软件`、`电子商务`）。
  - **工作经历（单选）**：点中 `span` 后自动回填并关闭弹窗；
  - **求职期望（多选）**：点完行业后**必须点弹窗顶部的 `span.confirm`（确定）** 才会生效。
- **取消已选行业（清空回「不限」）**：点列表里的 `span.active` 不会取消！必须点击弹窗顶部 `.industry-search .ui-tag .ui-icon-close` 移除已选胶囊，再点 `span.confirm`。

### 4.4 职位选择弹窗（`.position-dialog`）
- 触发：期望职位 `[ka="resume_form_edit_positionName"] input` 或工作经历职位 `[ka="resume_form_edit_position"] input`。
- **最稳路径（关键词搜索）**：找到可见 `.position-dialog` 内的 `input[placeholder*="职位"]` → 输入标准职位词（如 `全栈工程师`）派发 `input` → 等 ~800ms → 点击下拉结果 `li.ui-dropmenu-list-item`（自动回填并关闭弹窗）。

### 4.5 多列级联选择器（`.ui-cascader`）与其他感兴趣城市（`.switch-city-dialog`）
- 适用：**工作城市**（`[ka="resume_form_edit_cityValue"] input`）与 **学历/学制**（`#education input[placeholder*="学历"]`）。
- **关键坑点（必须真实鼠标移动）**：合成 JS `mouseenter` 不会冒泡，无法切开二级菜单！必须按以下顺序操作：
  1. 点击 `readonly` 输入框展开 `.ui-cascader-visible`；
  2. 在第 1 列（`.ui-cascader-menu > ul` 直接子项）找到一级项（如省份 `浙江` 或学历 `硕士`），滚动可见后通过 CDP **`Input.dispatchMouseEvent`（`mouseMoved` + `mousePressed`/`mouseReleased`）** 真实悬停点击；
  3. 等 ~400ms 后在最新展开的一列（最后一个可见 `.ui-cascader-menu > ul`）真实点击二级项（如 `杭州` 或 `全日制`）；
  4. **工作城市 3 级注意**：部分地级市下辖县级市时会展开第 3 列（如 `杭州 → ["杭州", "建德市"]`），若 `.ui-cascader-visible` 仍处于展开态，继续点第 3 列首项/目标区县即可提交。
- **教育经历动态字段注意**：新增教育经历时，`毕业设计/论文题目`（`[ka="resume_form_edit_thesisTitle"]`）与论文描述**仅在选择 `本科/硕士/博士` 学历后才动态渲染**；学校（`.school-name-select input`）与专业（`.ui-suggest input`）建议用 CDP `Input.insertText` 输入后点选下拉联想项。
- **其他感兴趣城市（`[ka="resume_form_edit_interestLocation"] input`）**：打开 `.dialog-wrap.switch-city-dialog`，需点击**叶子节点 `a`**（`children.length === 0` 且文本精确匹配城市名），再点击底栏 **`a.confirm-btn`（「确认」）** 生效。

### 4.6 拥有技能 / 关键词多选标签（`.ui-select-multiple`）
- 适用：工作经历 `#history .ui-select-multiple`。
- 新增标签：聚焦 `input.ui-select-input` → 输入关键词派发 `input` → 等 ~700ms → 在可见 `.ui-select-dropdown.ui-select-multiple` 点击匹配的 `li.ui-select-item`（无标准项时可点 `回车添加标签...`）。
- 删除标签：点击对应 `.ui-tag.ui-tag-checked` 内的 `i.ui-icon-close`。
- **存前必做**：加完标签后必须点击表单其他位置（如 `.item-label`）关闭悬浮下拉，避免遮挡底部保存按钮。

### 4.7 年月选择器（`.datepicker-pannel`）
- 适用：出生年月、参加工作时间、工作/项目起止时间（`placeholder="选择年月"` 或 `选择在职时间`）。**直接给 input 赋 value 不会更新 Vue 状态**。
- 操作：点击目标 `.datepicker-wrap input`（按从左到右：0=开始时间、1=结束时间）→ 筛选可见 `.datepicker-pannel`（`width > 0`）→ 点击年份 → 等 ~350ms 面板切到月份 → 点击中文月份（`一月`…`十二月`）或 `至今` → 校验 input 值已变更。
- **跨 10 年翻页**：年份面板默认仅展示一个 10 年窗口（如 `2020 - 2029年`）；若目标年份不在当前页，点击面板顶部的 `span.prev` / `span.next` 翻页后再点年份。

### 4.8 资格证书与驻外选项
- **资格证书（`.certification-dialog`）**：勾选标准证书时优先点击 `label.checkbox` 内的 `input[type=checkbox]`（确认顶部 `.cert-select-tags .cert-select-tag` 已增加后再点 `.btn.btn-primary.btn-sure` 保存）；取消已选可点对应 `.cert-select-tag` 内的关闭图标 `i`；也支持在顶部 `input[placeholder*="回车添加自定义"]` 回车新增自定义证书。
- **驻外选项（`#stay-abroad`）**：国家/地区（`.list-select-input` 第 1 个 → `.dialog-wrap.country-select-dialog`，上限 5 个）、工作语言（`.list-select-input` 第 2 个 → `.dialog-wrap.language-select-dialog`，上限 5 个）、境外时长（`[ka="resume_form_edit_duration"]` `.ui-select-single`），点 `[ka="resume_form_handicap_ok"]` 保存。

## 5. 敏感词与确认弹窗避坑
- 保存文本模块时若服务端拦截：`您提交的内容包含敏感词汇，请返回重新编辑`，常由跨词拼接误触发（例如数字单位与后续词相邻拼出敏感片段）→ 微调语序保持语义不变即可通过。
- 关闭任意系统提示/确认弹窗：务必只在**可见** `.dialog-wrap.common-dialog` 内找 `span[ka="dialog_sure"]`（「确认」）或 `span[ka="dialog_cancel"]`（「取消」），避免命中隐藏模板。

## 6. 附件简历上传
- 右侧「附件管理」→ 点击 `li.operate-list-item`「上传简历」→ 筛选可见 `.upload-resume-dialog`（`width > 200`，避开隐藏预览弹窗）。
- 用 CDP：`Runtime.evaluate` 取可见弹窗内 `input[type=file]` 的 `objectId` → `DOM.setFileInputFiles {files:[绝对路径], objectId}` → 等确认面板点击「确定添加」→ 核对附件数增加。
- 上限 3 份；上传附件不会自动覆盖在线简历；超上限时由用户本人决定删旧，Agent 绝不自动删除附件。

## 7. 双向 Diff 字段映射（BOSS ↔ JobHunter 知识表单）
- 个人信息：姓名（官网脱敏展示≠真名，勿自动覆盖）/ 性别 / 出生年月 / 最高学历 / 手机号·邮箱·微信号（脱敏）/ 参加工作时间 / 工作年限 / 求职状态 / 身份
- 个人优势 ⇒ `summary`
- 求职期望：期望职位 ⇒ `expected_role`、工作城市(+其他感兴趣城市) ⇒ `expected_city`、薪资要求 ⇒ `expected_salary`、期望行业 ⇒ `expected_industry`、求职类型 ⇒ `job_nature`
- 工作/项目/教育经历 ⇒ `work_experience` / `projects` / `education`（支持 `department`、`industry`、`keywords`、`workPerformance`、`url`、`achievement` 等子字段；仅更新匹配段或新增缺失段，**绝不自动删除用户原有段落**）
- 资格证书 ⇒ `certifications` / `english_level`；驻外选项 ⇒ `additional_info`

## 8. 红线与收尾
- **只填不投**：绝不点击「投递 / 立即沟通 / 提交申请」；绝不触碰「隐私设置（对外开放 / 屏蔽公司）」与简历公开开关。
- 所有写回必须先经 `review-ui` 可视化总确认（`to-site` / `to-jobhunter`），按模块逐项保存并回读校验；异常时用 `site_backup_before.json` 按模块回退。
- 收尾：调用 `submit-receipt` 提交脱敏回执（严禁包含姓名/手机/邮箱/Cookie/简历正文）。

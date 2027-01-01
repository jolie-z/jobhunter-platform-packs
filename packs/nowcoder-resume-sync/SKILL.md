---
name: nowcoder-resume-sync
description: 牛客在线简历回传（nowcoder-resume-sync）站点手册：原生 CDP 登录知页编辑页、统一 info/query 读全量与 saveOrUpdate 15 模块底稿 Merge 安全写回、随包官方省市码表、枚举真值、3→1 项目拼合、双向 Diff 与「只填不投」红线。
---

# 牛客在线简历回传（nowcoder-resume-sync）

配合 `jobhunter-external-resume-sync` 主 Skill 使用；本文件沉淀牛客（知页）在线简历专属入口、鉴权请求头、全 15 个业务模块真机验证通过的 `saveOrUpdate` 契约、随包官方省市码表与安全构造助手（`scripts/nowcoder_codes.py` + `scripts/nowcoder_payloads.py` + `references/nowcoder_flat_dicts.json`）及避坑指南。

## 1. 入口、登录态与独立域名红线
- **在线简历编辑入口**：`https://www.zhiyeapp.com/cv/edit`（牛客在线简历底层托管于知页 `zhiyeapp.com`，与 `www.nowcoder.com` 独立 Cookie 域；进入编辑页后**保持在 `zhiyeapp.com` 同源上下文**执行只读与写回）。
- 推荐复用**持久化登录态浏览器**：带 `--remote-debugging-port=<port>` + 固定 `--user-data-dir` 的 Edge/Chrome（JobHunter 默认牛客端口 `9228`，`profile=nowcoder`）。
- **登录态判定**：若跳转登录/验证页或 Cookie 缺少 `ls_token` / `ls_sess_id`，立即停在可见浏览器窗口请用户亲手登录，严禁自动登录或过验证。
- **必备同源请求头**（在 `zhiyeapp.com` 页面内 `fetch(..., { credentials: "include" })`）：
  - `ls-plat-type-id: "1"`、`X-Requested-With: "XMLHttpRequest"`
  - `ls-token: <cookie.ls_token>`、`ls-sess-id: <cookie.ls_sess_id>`（POST 另加 `Content-Type: "application/json"`）

## 2. 读取在线简历现值（优先）
1. 列出中文简历：`GET https://api.zhiyeapp.com/v1/resume/user/list?type=1`（`type=1` 中文 / `type=2` 英文），取 `data.resumeList[0].resumeId`（加密串）。
2. 全量拉取 18 个模块现值：`GET https://api.zhiyeapp.com/nowpick/resume/v1/info/query?resumeId=<encodeURIComponent(rid)>`，取 `data.i18nId` 与 `data.records[]`：
   - **标量/对象模块（取 `record.item`）**：`base`、`target`、`introduction`、`custom`（可多个，按 `customModuleId` 与 `name` 区分）、`skill`（`item.list[]`）、`hobby`（`item.list[]`）、`postgraduate`、`eduExperience`（`item.data["5"][]` 为社团/在校经历）。
   - **多段列表模块（取 `record.list[]`）**：`edu`、`work`、`project`、`certificate`、`award`、`competition`、`paper`。
   - **默认只读模块**：`collection`（作品集）与 `cover`（简历封面）默认不盲写。
3. 动网页前必须先调用 `resume_sync_cli.py save-backup` 锁定不可变原始备份 `site_backup_before.json`。

## 3. 全 15 模块写回契约（真机全量交互 + 零污染 CRUD 验证通过）
> 全部 15 个业务模块统一调用 `POST https://api.zhiyeapp.com/nowpick/resume/v1/item/saveOrUpdate`，请求体 `{ resumeId, moduleType, item, i18nId }`；`code === 0` 表示成功。若某隐藏模块（如 `certificate`/`award`/`competition`/`paper`/`hobby`/`postgraduate`）需先启用展示，调用 `POST https://api.zhiyeapp.com/v1/resume/module/show/update`，请求体 `{ resumeId, moduleType, moduleId, show: 1 }`。每写完一个模块间隔 **1~2 秒**，收尾重查 `info/query` 并刷新页面校验。

| # | 模块（`moduleType`） | 模式与关键规则（实测真值） |
|---|---|---|
| 1 | 基本信息（`base`） | 以原 `item` 为底稿合并；**锁定跳过手机/邮箱/头像**；**`curIdentity=2`（职场人）必须透传 `startWorkTime`**，否则服务端会清空参加工作时间；`location`/`originLocation` 须为 8 键省市对象 |
| 2 | 求职意向（`target`） | `targetLocationList: [{id, name}]`、`targetPositionList: [{id, name}]`；薪资为 `k` 字符串（`"-1"` 面议，上限 `(min, 2*min]`，无 14 薪字段）；`targetState` 为自由文本（≤400 字） |
| 3 | 自我评价（`introduction`） | HTML `<p>...</p>` + `boolContentRtf: 1`，纯文本 ≤9999 字 |
| 4 | 自定义模块（`custom`） | 如「个人技能」「论文发表」等，保留原 `id`/`customModuleId`/`name`，写 HTML `desc` |
| 5 | 技能熟练度（`skill`） | 整表对象 `{ isShowSkillLevel: 0\|1, list: [{ title, levelId: 1..5, levelName, levelPercent }] }` |
| 6 | 兴趣爱好（`hobby`） | 整表对象 `{ list: [{ title }] }`（与 `skill` 同构，**并非 `desc` 富文本**） |
| 7 | 考研信息（`postgraduate`） | `schoolName`/`majorName`/`fscore`/`dscoreList: [{name, score}]`/`desc`；空模块（`isItemEmpty=1`）首次新增须显式传 `baseline=None` |
| 8 | 工作经历（`work`） | 新增 `id: -1`、编辑保留原 `id`；`typeId`: `1`实习/`2`全职/`3`兼职；「至今」`endTime: -1` |
| 9 | 项目经历（`project`） | 单栏 `desc`（≤9999 字）+ `projectRole`；「至今」`endTime: -1` |
| 10 | 教育背景（`edu`） | 官方 `degreeId`（见下节）；`schoolLevel: { schoolLevelId, schoolLevelName }`；可选 `courseList`/`doubleDegree`/`paper`/`schoolAdmissionWayId` |
| 11 | 在校经历（`eduExperience`） | 单条新增/编辑传 `{ id: -1\|原id, typeId: 5, title, position, startTime, endTime, desc, boolContentRtf: 1 }` |
| 12-15 | 资格证书 / 获奖 / 竞赛 / 论文 | `certificate`/`award`/`competition`/`paper` 均走统一 `{ id: -1\|原id, title, startTime, desc, boolContentRtf: 1 }` |

- **底稿 Merge 铁律**：调用 `scripts/nowcoder_payloads.py` 对应构造器，编辑模式必须传入含有效正整数 `id` 的原条目，残缺底稿或缺 `id` 一律 fail-closed 阻断，防止更新静默变新增写重。
- **多段不删铁律**：列表模块只做匹配更新与缺失新增，**严禁调用任何删除接口删减用户原有经历、证书或奖项**。

## 4. 随包省市码表与官方真值枚举
- 随包精简字典 `references/nowcoder_flat_dicts.json`（42.8 KB：35 省/直辖市/港澳台/海外 + 444 官方城市 6 位区划码）配合纯标准库 CLI `scripts/nowcoder_codes.py`：
  ```bash
  python3 "<skill_dir>/scripts/nowcoder_codes.py" lookup --kind cities --name "广州"
  python3 "<skill_dir>/scripts/nowcoder_codes.py" lookup --kind provinces --name "广东省"
  ```
- **实测官方真值枚举**：
  - **性别 `sex`**：`1`男 / `2`女
  - **当前身份 `curIdentity`**：`1`学生 / `2`非学生（职场人）
  - **婚姻状况 `marital`**：`1`已婚 / `2`未婚 / `3`已婚未育 / `4`已婚已育
  - **政治面貌 `political`**：`1`中共党员 / `2`共青团员 / `3`群众 / `4`中共预备党员 / `5`民主党派 / `6`其他
  - **学历 `degreeId`**（`sparta/common/edu` 有效态）：`1`博士 / `2`硕士 / `3`本科 / `12`大专 / `6`高中 / `14`中专/中技 / `7`初中 / `8`小学
  - **院校层次 `schoolLevelId`**：`1`985 / `2`211 / `3`双一流 / `4`QS前100 / `5`QS100-200
  - **学历性质 `schoolAdmissionWayId`**：`1`成人高教 / `2`成人自考 / `3`远程网络教育
  - **工作类型 `work.typeId`**：`1`实习 / `2`全职 / `3`兼职
  - **技能熟练度 `skill.levelId`**：`1`初学(20%) / `2`一般(40%) / `3`掌握(60%) / `4`熟练(80%) / `5`精通(100%)
- **时间戳与富文本规则**：具体日期传 UTC+8 毫秒时间戳（如 `2019-07` → `1561910400000`）；「至今」`endTime` 传 **`-1`**；若降级 UI 编辑 TinyMCE 5 富文本，需 `ed.setContent(html); ed.fire('change')` 同步回 Vue 表单。

## 5. 双向 Diff 白名单与 3→1 粒度变换（牛客 ↔ JobHunter 知识表单）
- **多段经历 `supported_fields` 白名单**（`to-site` 必填，自动隐藏不支持字段）：
  - 工作经历：`["公司名称", "职位名称", "工作类型", "所在城市", "所在部门", "下属人数", "起止时间", "工作内容"]`
  - 项目经历：`["项目名称", "担任角色", "起止时间", "项目描述"]`
    - **3 → 1 粒度变换**：牛客项目仅有单栏 `desc`，大表单含 `description`/`responsibilities`/`achievement` 时调用 `merge_project_3_to_1(..., max_len=9999)` 确定性拼合并附 `transform_hints: ["3→1 拼合预览"]`。
  - 教育背景：`["学校", "学院", "专业", "学历", "院校层次", "GPA", "排名", "起止时间", "主修课程", "教育描述"]`
- **标量与集合映射**：
  - 基本信息：`userName`/`sex`/`birth`/`curIdentity`/`startWorkTime`/`location`/`originLocation`/`political`（`sensitive: true`）/`marital`/`nationality`/`wechat`/`qq`（手机/邮箱/头像只读锁定）
  - 自我评价 ⇒ `summary`；求职意向 ⇒ `expected_role` / `expected_city` / `expected_salary` / `job_status`
  - 技能熟练度 / 个人技能 ⇒ `technical_skills`；资格证书 ⇒ `certifications`；获奖/竞赛 ⇒ `awards`

## 6. 红线与收尾
- **只填不投**：绝不点击任何投递/申请/打招呼按钮；绝不修改账号隐私或公开设置；绝不调用删除接口清除用户原有条目。
- **标准闭环**：登录态校验 → `save-backup` 锁底稿 → `review-ui --stage to-site` 可视化总确认 → 逐模块调 `saveOrUpdate` 写回并重查 `info/query` 校验 → 暂停请用户肉眼复核（异常时用 `site_backup_before.json` 回退）→ `review-ui --stage to-jobhunter` 反哺扩充知识表单 → `submit-receipt` 提交脱敏回执（严禁含真实姓名/手机/邮箱/Cookie/resumeId/简历正文）。

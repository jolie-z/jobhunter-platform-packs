# 贡献平台包

## 新增一个平台

1. 确认平台尚未被收录（查看 `packs/`）。
2. 选择形态：
   - 需要登录态 / 浏览器 / JS 渲染、全靠 Agent 操作 → `skill`；
   - 同上，但想把固定抽取逻辑固化成确定性脚本（Agent 登录后调脚本） → `skill+helper`；
   - 纯 HTTP 可直抓（匿名公开接口/SSR） → 可做 `script`（模式 B）。
3. 新建 `packs/<slug>/`，放入：
   - `pack.json`（照抄 `schema/pack.schema.json` 与现有包）；
   - `SKILL.md`（`type=skill|skill+helper`）：frontmatter 的 `name` 必须等于 `slug`，`description` 写清触发词；`skill+helper` 要写清 helper 的 CLI 契约与调用时机（如第 3 步调用）及失败兜底；
   - `references/*.md`（可选）：URL 规则、字段映射、代码片段、踩坑；
   - `scripts/*.py`（`type=skill+helper`）：`entry.helper` 指向它，必须声明 `helper_runtime: "agent"`；
   - `scraper.py`（`type=script`）：满足 README 的 CLI 契约与纯 HTTP 白名单。
4. 运行：

   ```bash
   python3 scripts/lint_packs.py
   python3 scripts/build_index.py
   ```

5. 提 PR，CI 自动校验。合并前需要人工审核（安全红线 + 实际跑通验证）。

## 更新 / 标记失效

- 平台改版：更新 `SKILL.md`/`scraper.py`，递增 `version`，刷新 `last_verified_at`，重跑 `build_index.py`。
- 暂时修不了：用 `platform-broken` issue 模板（客户端包卡片有「报告失效」入口）标注失效，或把 `last_verified_at` 保持旧日期（客户端会标灰提醒）。

## 审核红线

- 无账号 / 昵称 / 手机号 / 邮箱 / Cookie 值 / Token / 密钥 / 岗位原文；
- 无验证码破解、滑块打码、签名逆向、伪造 Cookie、绕过登录墙；
- 无危险命令、无绝对用户路径、无读取 `.env` / 数据库 / 写 `--output` 之外的文件；
- 仅访问 `target_domains` 声明的域名；
- 必须遵守基础 SOP 的节律（3~8s 岗间、10~30s 翻页）与熔断口径。

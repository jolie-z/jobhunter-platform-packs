# JobHunter Platform Packs

JobHunter 的可插拔平台包仓库：每个平台一份**采集 Skill（模式 A）**和/或**纯 HTTP 采集脚本（模式 B）**，用户按需安装，客户端保持轻量。

> 本仓库是**内容分发 + 契约**，不是 API 服务，也不是 MCP Server。
> 运行时不需要联网访问本仓库：JobHunter 把包装进本地约定目录，外 Agent 按文件路径读取，JobHunter 后端按文件路径执行。

## 三种包形态

| `type` | 包内容 | 谁来执行 | 需要外 Agent？ |
|---|---|---|---|
| `skill` | `SKILL.md` + `references/*.md` | 用户自己的 Agent 客户端（ZCode / Claude Code / Codex / …）按 `SKILL.md` 操作浏览器或 HTTP | ✅ 需要 |
| `skill+helper` | `SKILL.md` + `references/*.md` + `scripts/*.py` | 外 Agent 按 `SKILL.md` 编排，用 Bash 调起包内 helper 做确定性抽取；helper 可连已登录的 CDP/Playwright 浏览器，或读 Agent 落盘的 HTML/JSON | ✅ 需要 |
| `script` | `scraper.py`（纯 HTTP，无浏览器/登录态） | JobHunter 后端沙箱直接执行，不消耗外 Agent Token | ❌ 不需要 |

**`skill+helper` 里的 helper ≠ 模式 B 的 `script`**：

- helper 跟 skill 装在同一个目录（`.agents/skills/<slug>/scripts/`），由**外 Agent 用 Bash 调起**，跑在用户本机，可以 `playwright` / `connect_over_cdp` 连用户已登录的浏览器会话；
- `script`（模式 B）装在 `<DATA_DIR>/custom_scrapers/<slug>/scraper.py`，由 **JobHunter 后端沙箱无人值守**执行，只允许纯 HTTP（`requests`/`httpx`/`bs4`/标准库白名单），不能读本地 Cookie、不能开浏览器；
- 需要登录态或浏览器/JS 渲染的平台用 `skill` 或 `skill+helper`；纯 HTTP 可直抓的用 `script`。

`skill+helper` 的固定脚本只负责“确定的部分”（抽取、字段映射、分页循环），登录、确认条件、选路、脚本失败兜底仍由 skill 里的 Agent 流程负责。

文件边界：`script` 包只包含 `pack.json` + `scraper.py`；`skill` / `skill+helper` 不包含 `scraper.py`（helper 脚本放 `scripts/`）。所有包必须带 `pack.json`（客户端据此追踪安装版本）。

## 目录结构

```
packs/
  <slug>/
    pack.json            # 必需：包清单（manifest）
    SKILL.md             # type=skill / skill+helper 时必需
    references/*.md      # 可选：平台细节、代码片段、踩坑
    scripts/*.py         # type=skill+helper 时必需：Agent 侧 helper（可连 CDP/Playwright）
    scraper.py           # type=script 时必需：后端沙箱纯 HTTP 脚本
schema/
  pack.schema.json       # pack.json 的 JSON Schema
scripts/
  lint_packs.py          # 本地/CI 校验（manifest、Skill 安全 lint、脚本 AST 白名单）
  build_index.py         # 生成 index.json（安装索引 + sha256）
index.json               # 由 build_index.py 生成，客户端一键安装读取
```

`slug` 规则：`^[a-z][a-z0-9_-]{1,63}$`，必须与目录名、`SKILL.md` frontmatter 的 `name` 一致；`type=script` 的包沿用模式 B 适配器规则 `^[a-z][a-z0-9_]{1,36}$`（不含连字符）。

## pack.json 契约

```json
{
  "schema_version": 1,
  "slug": "yupao-playwright-scrape",
  "name": "鱼泡直聘采集",
  "type": "skill",
  "platform_name": "鱼泡直聘",
  "target_domains": ["yupao.com"],
  "version": "0.1.0",
  "min_client_version": "0.4.0",
  "contract_version": 1,
  "tech_stack": "playwright",
  "requires_login": true,
  "requires_client_tools": true,
  "author": "jolie-z",
  "last_verified_at": "2026-12-28",
  "description": "用应用内浏览器（IAB/Playwright）采集鱼泡直聘岗位并回流 JobHunter。",
  "entry": { "skill": "SKILL.md" }
}
```

- `contract_version`：基础 SOP / 入库契约 / 脚本 CLI 契约的版本；不兼容变更时递增，客户端据此拒绝不匹配的包。
- `min_client_version`：允许安装的最低 JobHunter 版本。
- `tech_stack`：`http_api | drissionpage | playwright | browser_use | cdp | computer_use`。
- `last_verified_at`：最后一次人工验证可跑通的日期（YYYY-MM-DD）。超过 60 天未验证的包在客户端标灰提醒；失效请提 `platform-broken` issue（模板已内置，客户端包卡片有「报告失效」链接）。
- `entry.skill` / `entry.helper` / `entry.script`：相对包目录的入口文件路径。
  - `type=skill+helper` 时：`entry.skill` + `entry.helper`（必须位于 `scripts/` 下）+ `helper_runtime: "agent"`；
  - `type=script` 时：`entry.script`；
  - `type=skill` 时：仅 `entry.skill`。

## 安装（两种方式）

### 1. 手动安装

```bash
# skill / skill+helper（helper 在包内 scripts/，随 skill 目录一起安装）
cp -R packs/<slug> <jobhunter_repo>/.agents/skills/<slug>

# script
mkdir -p <DATA_DIR>/custom_scrapers/<slug>
cp packs/<slug>/scraper.py <DATA_DIR>/custom_scrapers/<slug>/scraper.py
```

### 2. 一键安装（JobHunter 客户端读取 `index.json`）

客户端拉取 `index.json` → 用户选择平台 → 下载对应 `packs/<slug>/` 文件 → 逐个校验 `sha256` → 写入 `.agents/skills/<slug>/` 或 `<DATA_DIR>/custom_scrapers/<slug>/scraper.py`。

## 运行时契约（“契约”具体指什么）

没有 RPC / API / MCP 调用。契约由四部分组成，全部是文件与命令行约定：

1. **Manifest 契约**：`pack.json` 字段 + `index.json` 的 sha256。
2. **Skill 契约**：`<repo>/.agents/skills/<slug>/SKILL.md`（YAML frontmatter `name` / `description`）+ `references/*.md`。JobHunter 启动外 Agent 时在 prompt 里给出该路径（`backend/app/services/harness/launcher.py`），Agent 自己读取并执行。
3. **Script 契约**（模式 B，`type=script`）：
   - 路径：`<DATA_DIR>/custom_scrapers/<slug>/scraper.py`
   - CLI：`python3 scraper.py --keyword <关键词> --city <城市> --limit <数量> --output <输出JSON>`
   - 必须支持 `--help`（退出码 0，且包含上述四个参数名）
   - 输出：JSON 数组，或 `{"items":[...]}` / `{"jobs":[...]}`
   - 节律：内置 `random.uniform(3, 8)` 岗间休眠、`random.uniform(10, 30)` 翻页休眠；`JH_SCRAPE_FAST=1` 时跳过休眠（仅供校验试跑）
   - 导入白名单：`__future__ argparse base64 bs4 collections csv dataclasses datetime decimal functools hashlib html httpx itertools json math pathlib random re requests string time typing urllib`
   - 禁止：`os sys subprocess asyncio sqlite3 ctypes socket shutil importlib lxml`、`open/eval/exec/getattr/...`、dunder 逃逸、读 `.env`/`job_hunter.db`、写 `--output` 以外的文件
4. **Helper 契约**（`type=skill+helper`，Agent 侧）：
   - 路径：`.agents/skills/<slug>/scripts/<name>.py`（随 skill 包安装）
   - CLI：由外 Agent 用 Bash 调起，必须支持 `--help` 与 `--output <输出JSON>`；其余参数（如 `--keyword`/`--city`/`--cdp-url`）由 `SKILL.md` 写明
   - 能力：允许 `playwright` / `asyncio` 连已登录浏览器（CDP）或读取 Agent 落盘的 HTML/JSON；**不是**后端沙箱，因此 `SKILL.md` 必须写清调用时机与失败兜底（脚本失败 → Agent 重新侦察/降级）
   - 安全 lint：仍禁止 `open/eval/exec/getattr`、dunder 逃逸、读 `.env`/`job_hunter.db`、写 `--output` 之外的约定文件；允许 `Path.read_text/read_bytes` 读取显式 `--input`、`Path.mkdir` 创建 `--output` 父目录；字符串中的 URL 主机必须在 `target_domains` 或本机（localhost/127.0.0.1）内
5. **入库契约**（三种形态共用）：输出岗位必须含 6 个必需字段 `company_name`、`job_title`、`jd_text`（≥10 字）、`source_url`、`city`、`salary`，`platform` 由任务包/脚本补齐；再经 `scripts/ingest_jobs.py --dry-run` 零拒绝后正式入库（每日 100 条硬上限）。

## 安全红线（提交与审核都会检查）

- 禁止写入任何账号、昵称、手机号、邮箱、Cookie 值、Token、密钥、岗位原文。
- 禁止要求/引导 Agent 破解验证码、滑块、打码、逆向签名、伪造 Cookie 或绕过登录墙。
- Skill 文本禁止危险命令（`rm -rf`、`curl | sh`、`pip install` 等）与绝对用户路径（`/Users/...`、`/home/...`）。
- 脚本必须通过 `scripts/lint_packs.py` 的 AST 白名单扫描（与客户端 `adapter_ast_guard.py` 同规则）；helper 脚本允许 `playwright`/`asyncio`，其余安全规则不放宽。
- 仅允许访问 `target_domains` 声明的站点域名（helper 代码中的 URL 字面量也会被检查）。

## 贡献

1. Fork 本仓库，新增 `packs/<slug>/`（`pack.json` + 对应入口文件）。
2. 本地运行 `python3 scripts/lint_packs.py` 与 `python3 scripts/build_index.py`。
3. 提 PR，CI 自动跑 lint；合并前需人工审核（安全红线 + 实际跑通验证）。
4. 平台改版失效时，请提 PR 更新 `version` 与 `last_verified_at`，或开 issue 标记失效。

## License

AGPL-3.0（与 JobHunter 主仓库一致）。

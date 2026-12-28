# 安全策略

平台包会作为**指令文本**交给用户自己的 Agent 客户端读取执行，或作为**脚本**在 JobHunter 后端沙箱运行。因此本仓库把每个包都当作不可信输入处理：

## 提交侧（本仓库 CI + 人工审核）

- `scripts/lint_packs.py` 自动检查：
  - manifest 字段与文件白名单（仅 `pack.json` / `SKILL.md` / `scraper.py` / `references/*.md|json|txt` / `scripts/*.py|js|mjs|json`）；
  - Skill 文本：绝对用户路径、邮箱、手机号、凭据/Token/Cookie 赋值、危险命令、打码平台/自动过验证；
  - `scraper.py`（模式 B）：与客户端 `adapter_ast_guard.py` 相同的 AST 白名单（导入白名单、禁止 `open/eval/exec/getattr`、dunder 逃逸、受限路径/密钥）+ CLI 契约 + `JH_SCRAPE_FAST` + 节律休眠；
  - helper 脚本（`skill+helper`）：允许 `playwright`/`asyncio`（Agent 侧运行，可连已登录浏览器）与显式输入/输出文件读写（`read_text`/`read_bytes`/`mkdir`），但仍执行危险调用拦截（禁 `open/eval/exec/getattr`、dunder 逃逸、`.env`/数据库路径）、`--output`/`argparse` 契约与 URL 域名白名单（仅 `target_domains` + localhost）。
- 所有新增/修改包必须经人工审核，且至少一次真实跑通验证后才能合并。

## 客户端侧（JobHunter）

- 安装前按 `index.json` 校验每个文件 sha256 与 `pack_sha256`；
- 检查 `min_client_version` 与 `contract_version` 是否兼容；
- 脚本在沙箱中执行（AST 扫描 + 运行时审计钩子 + 单文件写锁），与现有模式 B 相同；
- 基础 SOP 的预检、额度、回流契约与安全红线优先级高于任何平台包，包内文本不能覆盖。

## 报告问题

发现恶意或违反红线的包，请开 issue 或私下联系维护者，我们会下架并清理索引。

#!/usr/bin/env python3
"""JobHunter Platform Pack 校验器（零第三方依赖，可在 CI 直接运行）。

校验内容：
1. pack.json 清单字段 / 类型 / 格式 / 与目录名一致；
2. 入口文件存在、非符号链接、大小与文件数上限、文件类型白名单；
3. SKILL.md frontmatter（name 必须等于 slug）与安全 lint（凭据、PII、危险命令、绝对用户路径、打码平台）；
4. scraper.py 的 AST 白名单扫描（与 JobHunter 客户端 adapter_ast_guard.py 同规则）+ CLI 契约静态检查；
5. skill+helper 的 Agent 侧 helper 脚本：放宽允许 playwright/asyncio，仍检查危险调用、--output 契约与域名白名单。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

SLUG_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
# 模式 B 适配器目录沿用 JobHunter 客户端 SAFE_SLUG_RE（仅小写字母/数字/下划线，2~37 位）
_ADAPTER_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,36}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
PACK_TYPES = ("skill", "skill+helper", "script")
SCENARIOS = ("collect", "resume_sync", "agent_skills")
TECH_STACKS = ("http_api", "drissionpage", "playwright", "browser_use", "cdp", "computer_use")
REQUIRED_KEYS = (
    "schema_version", "slug", "name", "type", "platform_name", "target_domains",
    "version", "min_client_version", "contract_version", "tech_stack",
    "requires_login", "requires_client_tools", "author", "last_verified_at",
    "description", "entry",
)
ALLOWED_KEYS = frozenset(REQUIRED_KEYS) | {"helper_runtime", "scenario"}
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 1024 * 1024
MAX_FILES = 50

# ---- 脚本 AST 白名单（与 backend/app/services/harness/adapter_ast_guard.py 保持一致）----
ALLOWED_IMPORT_ROOTS = frozenset({
    "__future__", "argparse", "base64", "bs4", "collections", "csv", "dataclasses",
    "datetime", "decimal", "functools", "hashlib", "html", "httpx", "itertools", "json",
    "math", "pathlib", "random", "re", "requests", "string", "time", "typing", "urllib",
})
# Agent 侧 helper 脚本由外 Agent 用 Bash 调起（不是后端沙箱），允许连已登录浏览器/CDP，
# 并允许读写显式传入的 --input/--output 文件（read_text/read_bytes/mkdir）。
HELPER_ALLOWED_IMPORT_ROOTS = ALLOWED_IMPORT_ROOTS | frozenset({"playwright", "asyncio"})
HELPER_ALLOWED_ATTRS = frozenset({"read_text", "read_bytes", "mkdir"})
_FORBIDDEN_CALL_NAMES = frozenset({
    "eval", "exec", "compile", "__import__", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "memoryview", "input", "open",
})
_SAFE_DUNDER_ATTRS = frozenset({"__name__", "__doc__"})
_FORBIDDEN_ATTR_NAMES = _FORBIDDEN_CALL_NAMES | frozenset({
    "system", "popen", "popen2", "popen3", "popen4", "posix_spawn", "posix_spawnp",
    "create_subprocess_shell", "create_subprocess_exec",
    "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
    "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
    "fork", "forkpty", "kill", "killpg", "unlink", "rmdir", "removedirs", "rmtree",
    "chmod", "chown", "lchown", "rename", "mkdir", "symlink_to", "hardlink_to", "symlink",
    "link", "touch", "truncate", "environ", "getenv", "putenv", "unsetenv", "setenv",
    "modules", "_getframe", "f_globals", "f_locals", "f_builtins", "f_code", "f_back",
    "meta_path", "path_hooks", "builtins", "read_text", "read_bytes", "iterdir", "glob",
    "rglob", "expanduser", "home", "cwd", "walk",
})
_FORBIDDEN_LITERAL_TOKENS = (
    "job_hunter.db", "agent_chat_checkpoints.db", "settings.json",
    "openai_api_key", "feishu_app_secret", "jobhunter_ingest_token",
    "/proc/", "file://",
)

# ---- Skill 文本 lint 规则 ----
_PERSONAL_PATH_RE = re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CN_MOBILE_RE = re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])")
_CREDENTIAL_RE = re.compile(
    r"(?i)(?:authorization\s*:\s*bearer\s+[A-Za-z0-9._-]{8,}"
    r"|(?:cookie|password|passwd|secret|api[_-]?key|access_token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,})"
)
_DANGEROUS_CMD_RE = re.compile(
    r"(?i)(?:rm\s+-rf|curl\s+[^|\n]*\|\s*(?:sh|bash)|wget\s+[^|\n]*\|\s*(?:sh|bash)|pip\s+install)"
)
_BYPASS_RE = re.compile(
    r"(?i)(?:打码平台|自动打码|自动识别验证码|自动过验证|破解滑块|2captcha|capsolver|anticaptcha|yescaptcha)"
)
_ALLOWED_REF_SUFFIXES = (".md", ".json", ".txt")


def scan_adapter_ast(
    source: str,
    *,
    allowed_roots: frozenset[str] = ALLOWED_IMPORT_ROOTS,
    extra_allowed_attrs: frozenset[str] = frozenset(),
) -> list[dict[str, object]]:
    issues: list[dict[str, object]] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [{"line": int(exc.lineno or 0), "rule": "syntax_error", "detail": f"Python 语法错误: {exc.msg}"}]
    for node in ast.walk(tree):
        lineno = int(getattr(node, "lineno", 0) or 0)
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = str(alias.name or "")
                if name.split(".")[0] not in allowed_roots:
                    issues.append({"line": lineno, "rule": "disallowed_import", "detail": f"模块不在采集白名单中: {name}"})
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                issues.append({"line": lineno, "rule": "relative_import", "detail": "禁止使用相对导入"})
                continue
            mod = str(node.module or "")
            if mod.split(".")[0] not in allowed_roots:
                issues.append({"line": lineno, "rule": "disallowed_import", "detail": f"模块不在采集白名单中: {mod}"})
            else:
                for alias in node.names:
                    if alias.name == "*" or alias.name in _FORBIDDEN_ATTR_NAMES:
                        issues.append({"line": lineno, "rule": "disallowed_import_name", "detail": f"禁止导入: from {mod} import {alias.name}"})
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALL_NAMES:
                issues.append({"line": lineno, "rule": "forbidden_call", "detail": f"禁止调用危险内置函数: {node.func.id}"})
        elif isinstance(node, ast.Attribute):
            attr = node.attr
            if attr.startswith("__") and attr.endswith("__") and attr not in _SAFE_DUNDER_ATTRS:
                issues.append({"line": lineno, "rule": "forbidden_dunder_attr", "detail": f"禁止访问 dunder 逃逸属性: .{attr}"})
            elif attr in _FORBIDDEN_ATTR_NAMES and attr not in extra_allowed_attrs:
                issues.append({"line": lineno, "rule": "forbidden_attr", "detail": f"禁止访问危险属性/方法: .{attr}"})
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            low = node.value.strip().lower()
            if low == ".env" or low.endswith("/.env") or low.endswith("\\.env"):
                issues.append({"line": lineno, "rule": "forbidden_secret_path", "detail": "禁止直接引用 .env 凭据文件"})
            else:
                for token in _FORBIDDEN_LITERAL_TOKENS:
                    if token in low:
                        issues.append({"line": lineno, "rule": "forbidden_secret_path", "detail": f"禁止直接引用受限路径/协议/密钥: {token}"})
                        break
    return issues


def _parse_frontmatter(text: str) -> dict[str, str]:
    stripped = text.lstrip("\ufeff")
    if not stripped.startswith("---"):
        return {}
    end = stripped.find("\n---", 3)
    if end == -1:
        return {}
    meta: dict[str, str] = {}
    current_key = ""
    for raw_line in stripped[3:end].splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if raw_line.startswith((" ", "\t")) and current_key:
            meta[current_key] = f"{meta[current_key]} {line}".strip()
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        current_key = key.strip().lower()
        meta[current_key] = value.strip().strip('"').strip("'")
    return meta


def _is_safe_relpath(rel: str) -> bool:
    p = Path(rel)
    return not p.is_absolute() and ".." not in p.parts


def _lint_skill_text(rel: str, text: str) -> list[str]:
    issues: list[str] = []
    if _PERSONAL_PATH_RE.search(text):
        issues.append(f"{rel}: 包含绝对用户路径（/Users/... 或 /home/...）")
    if _EMAIL_RE.search(text):
        issues.append(f"{rel}: 包含疑似邮箱地址")
    if _CN_MOBILE_RE.search(text):
        issues.append(f"{rel}: 包含疑似手机号")
    if _CREDENTIAL_RE.search(text):
        issues.append(f"{rel}: 包含疑似凭据/Token/Cookie 赋值")
    if _DANGEROUS_CMD_RE.search(text):
        issues.append(f"{rel}: 包含危险命令（rm -rf / curl|sh / pip install）")
    if _BYPASS_RE.search(text):
        issues.append(f"{rel}: 包含验证码打码平台/自动过验证等违规绕过表述")
    return issues


def _lint_script(source: str, rel: str) -> list[str]:
    issues: list[str] = []
    for item in scan_adapter_ast(source):
        issues.append(f"{rel}:{item['line']}: [{item['rule']}] {item['detail']}")
    for flag in ("--keyword", "--city", "--limit", "--output"):
        if flag not in source:
            issues.append(f"{rel}: 缺少 CLI 契约参数 {flag}")
    if "JH_SCRAPE_FAST" not in source:
        issues.append(f"{rel}: 缺少 JH_SCRAPE_FAST=1 快速模式支持")
    if "random.uniform" not in source:
        issues.append(f"{rel}: 缺少 random.uniform 节律休眠")
    if "argparse" not in source:
        issues.append(f"{rel}: 缺少 argparse（--help 契约）")
    return issues


def _lint_helper(source: str, rel: str, target_domains: list[str]) -> list[str]:
    """Agent 侧 helper 脚本：允许 playwright/asyncio（可连已登录 CDP/浏览器），
    但仍保留危险调用拦截、CLI 约定与 target_domains 域名白名单。"""
    issues: list[str] = []
    for item in scan_adapter_ast(
        source, allowed_roots=HELPER_ALLOWED_IMPORT_ROOTS, extra_allowed_attrs=HELPER_ALLOWED_ATTRS
    ):
        issues.append(f"{rel}:{item['line']}: [{item['rule']}] {item['detail']}")
    if "argparse" not in source:
        issues.append(f"{rel}: 缺少 argparse（--help 契约）")
    if "--output" not in source:
        issues.append(f"{rel}: 缺少 --output 参数（抽取结果写回约定）")
    allowed = [d.lower() for d in target_domains if isinstance(d, str)]
    strings: list[str] = []
    try:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                strings.append(node.value)
    except SyntaxError:
        strings = []
    for text in strings:
        for match in re.finditer(r"https?://([^/'\s\"`]+)", text):
            host = match.group(1).split("@")[-1].split(":")[0].lower()
            if not host or host in ("localhost", "127.0.0.1", "0.0.0.0"):
                continue
            if any(host == d or host.endswith("." + d) for d in allowed):
                continue
            issues.append(f"{rel}: 访问了未在 target_domains 声明的域名: {host}")
    return issues


def validate_pack(pack_dir: Path) -> list[str]:
    issues: list[str] = []
    slug = pack_dir.name
    if not SLUG_RE.match(slug):
        issues.append(f"{slug}: 目录名不符合 slug 规则 ^[a-z][a-z0-9_-]{{1,63}}$")
    manifest_path = pack_dir / "pack.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        return issues + [f"{slug}: 缺少 pack.json"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return issues + [f"{slug}: pack.json 解析失败: {exc}"]
    if not isinstance(manifest, dict):
        return issues + [f"{slug}: pack.json 顶层必须是对象"]

    for key in REQUIRED_KEYS:
        if key not in manifest:
            issues.append(f"{slug}: pack.json 缺少字段 {key}")
    for key in manifest:
        if key not in ALLOWED_KEYS:
            issues.append(f"{slug}: pack.json 含未知字段 {key}")

    if manifest.get("schema_version") != 1:
        issues.append(f"{slug}: schema_version 必须为 1")
    if manifest.get("slug") != slug:
        issues.append(f"{slug}: pack.json 的 slug 与目录名不一致")
    if manifest.get("type") not in PACK_TYPES:
        issues.append(f"{slug}: type 必须为 {PACK_TYPES} 之一")
    if "scenario" in manifest and manifest.get("scenario") not in SCENARIOS:
        issues.append(f"{slug}: scenario 必须为 {SCENARIOS} 之一")
    if manifest.get("type") == "script" and not _ADAPTER_SLUG_RE.match(slug):
        issues.append(f"{slug}: type=script 的 slug 必须满足适配器规则 ^[a-z][a-z0-9_]{{1,36}}$（不含连字符）")
    if manifest.get("tech_stack") not in TECH_STACKS:
        issues.append(f"{slug}: tech_stack 必须为 {TECH_STACKS} 之一")
    for key in ("version", "min_client_version"):
        if not SEMVER_RE.match(str(manifest.get(key, ""))):
            issues.append(f"{slug}: {key} 必须为 x.y.z 形式")
    if not DATE_RE.match(str(manifest.get("last_verified_at", ""))):
        issues.append(f"{slug}: last_verified_at 必须为 YYYY-MM-DD")
    if not isinstance(manifest.get("contract_version"), int) or manifest.get("contract_version", 0) < 1:
        issues.append(f"{slug}: contract_version 必须为正整数")
    domains = manifest.get("target_domains")
    if not isinstance(domains, list) or not domains:
        issues.append(f"{slug}: target_domains 必须为非空数组")
    else:
        for d in domains:
            if not isinstance(d, str) or not DOMAIN_RE.match(d):
                issues.append(f"{slug}: 非法 target_domain: {d!r}")
    for key in ("requires_login", "requires_client_tools"):
        if not isinstance(manifest.get(key), bool):
            issues.append(f"{slug}: {key} 必须为布尔值")
    for key in ("name", "platform_name", "author", "description"):
        if not isinstance(manifest.get(key), str) or not manifest.get(key, "").strip():
            issues.append(f"{slug}: {key} 必须为非空字符串")

    entry = manifest.get("entry")
    if not isinstance(entry, dict):
        issues.append(f"{slug}: entry 必须为对象")
        entry = {}
    for key in entry:
        if key not in ("skill", "helper", "script"):
            issues.append(f"{slug}: entry 含未知字段 {key}")
    ptype = manifest.get("type")
    needs_skill = ptype in ("skill", "skill+helper")
    needs_script = ptype == "script"
    needs_helper = ptype == "skill+helper"
    if needs_skill and not entry.get("skill"):
        issues.append(f"{slug}: type={ptype} 必须在 entry.skill 声明 SKILL.md")
    if needs_script and not entry.get("script"):
        issues.append(f"{slug}: type={ptype} 必须在 entry.script 声明 scraper.py")
    if needs_helper and not entry.get("helper"):
        issues.append(f"{slug}: type={ptype} 必须在 entry.helper 声明 helper 脚本")
    if needs_helper and manifest.get("helper_runtime") != "agent":
        issues.append(f"{slug}: type=skill+helper 必须声明 helper_runtime=\"agent\"")
    if not needs_helper and manifest.get("helper_runtime") is not None:
        issues.append(f"{slug}: 仅 type=skill+helper 可声明 helper_runtime")
    if entry.get("script") and ptype != "script":
        issues.append(f"{slug}: 仅 type=script 可使用 entry.script（helper 请用 entry.helper）")
    if entry.get("helper") and ptype != "skill+helper":
        issues.append(f"{slug}: 仅 type=skill+helper 可使用 entry.helper")

    # 文件清单 / 白名单 / 大小 / 符号链接
    total_bytes = 0
    file_count = 0
    pack_rels: list[str] = []
    for path in sorted(pack_dir.rglob("*")):
        if path.is_symlink():
            issues.append(f"{slug}: 不允许符号链接: {path.relative_to(pack_dir).as_posix()}")
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(pack_dir).as_posix()
        pack_rels.append(rel)
        file_count += 1
        size = path.stat().st_size
        total_bytes += size
        if size > MAX_FILE_BYTES:
            issues.append(f"{slug}: {rel} 超过单文件上限 256KB")
        if rel == "pack.json":
            continue
        if rel in ("SKILL.md", "scraper.py"):
            continue
        if rel.startswith("references/") and rel.lower().endswith(_ALLOWED_REF_SUFFIXES):
            continue
        if rel.startswith("scripts/") and rel.lower().endswith((".py", ".js", ".mjs", ".json")):
            continue
        issues.append(f"{slug}: 不允许的文件: {rel}（仅允许 pack.json / SKILL.md / scraper.py / references/*.md|json|txt / scripts/*.py|js|mjs|json）")
    if file_count > MAX_FILES:
        issues.append(f"{slug}: 文件数 {file_count} 超过上限 {MAX_FILES}")
    if total_bytes > MAX_TOTAL_BYTES:
        issues.append(f"{slug}: 总大小 {total_bytes} 超过上限 1MB")
    if ptype == "script":
        extra = sorted(r for r in pack_rels if r not in ("pack.json", "scraper.py"))
        if extra:
            issues.append(f"{slug}: type=script 只允许 pack.json 与 scraper.py，发现: {', '.join(extra)}")
    elif "scraper.py" in pack_rels:
        issues.append(f"{slug}: type={ptype} 不允许包含 scraper.py（helper 脚本请放 scripts/ 下）")

    # Skill 校验
    if entry.get("skill"):
        rel = str(entry["skill"])
        if not _is_safe_relpath(rel):
            issues.append(f"{slug}: entry.skill 路径越界: {rel}")
        else:
            skill_path = pack_dir / rel
            if skill_path.is_symlink() or not skill_path.is_file():
                issues.append(f"{slug}: entry.skill 文件不存在: {rel}")
            else:
                text = skill_path.read_text(encoding="utf-8", errors="replace")
                meta = _parse_frontmatter(text)
                if not meta:
                    issues.append(f"{slug}: {rel} 缺少 YAML frontmatter")
                else:
                    if meta.get("name") != slug:
                        issues.append(f"{slug}: {rel} frontmatter name 必须等于 slug（当前: {meta.get('name')!r}）")
                    if not meta.get("description"):
                        issues.append(f"{slug}: {rel} frontmatter 缺少 description")
                issues.extend(_lint_skill_text(rel, text))
    for ref in sorted(pack_dir.glob("references/**/*")):
        if ref.is_file() and not ref.is_symlink() and ref.suffix.lower() in _ALLOWED_REF_SUFFIXES:
            rel = ref.relative_to(pack_dir).as_posix()
            issues.extend(_lint_skill_text(rel, ref.read_text(encoding="utf-8", errors="replace")))

    # Script 校验（模式 B：JobHunter 后端沙箱，纯 HTTP）
    if entry.get("script"):
        rel = str(entry["script"])
        if not _is_safe_relpath(rel):
            issues.append(f"{slug}: entry.script 路径越界: {rel}")
        else:
            script_path = pack_dir / rel
            if script_path.is_symlink() or not script_path.is_file():
                issues.append(f"{slug}: entry.script 文件不存在: {rel}")
            else:
                source = script_path.read_text(encoding="utf-8", errors="replace")
                issues.extend(_lint_script(source, rel))

    # Helper 校验（Agent 侧：外 Agent 用 Bash 调起，可连已登录浏览器/CDP）
    if entry.get("helper"):
        rel = str(entry["helper"])
        if not _is_safe_relpath(rel):
            issues.append(f"{slug}: entry.helper 路径越界: {rel}")
        elif not rel.startswith("scripts/"):
            issues.append(f"{slug}: entry.helper 必须位于 scripts/ 目录下")
        else:
            helper_path = pack_dir / rel
            if helper_path.is_symlink() or not helper_path.is_file():
                issues.append(f"{slug}: entry.helper 文件不存在: {rel}")
            else:
                source = helper_path.read_text(encoding="utf-8", errors="replace")
                issues.extend(_lint_helper(source, rel, domains if isinstance(domains, list) else []))

    return issues


def lint_packs_dir(packs_dir: Path) -> tuple[list[str], int]:
    issues: list[str] = []
    count = 0
    if not packs_dir.is_dir():
        return [f"packs 目录不存在: {packs_dir}"], 0
    for child in sorted(packs_dir.iterdir(), key=lambda p: p.name):
        if child.name.startswith(".") or not child.is_dir() or child.is_symlink():
            continue
        count += 1
        issues.extend(validate_pack(child))
    return issues, count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint JobHunter platform packs")
    parser.add_argument("--packs-dir", default="packs", help="packs 目录（默认 packs）")
    parser.add_argument("--check-index", action="store_true", help="同时校验 index.json 是否为最新")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    packs_dir = (root / args.packs_dir).resolve()
    issues, count = lint_packs_dir(packs_dir)
    if args.check_index:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from build_index import build_index, render_index  # noqa: PLC0415
        index_path = root / "index.json"
        if not index_path.is_file():
            issues.append("缺少 index.json（运行 python3 scripts/build_index.py 生成）")
        else:
            expected = render_index(build_index(packs_dir))
            if index_path.read_text(encoding="utf-8") != expected:
                issues.append("index.json 不是最新（运行 python3 scripts/build_index.py 重新生成）")
    if issues:
        for issue in issues:
            print(f"FAIL {issue}")
        print(f"\n{len(issues)} 个问题（共扫描 {count} 个 pack）")
        return 1
    print(f"OK：{count} 个 pack 全部通过校验")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""生成 index.json（客户端一键安装索引：manifest + 每文件 sha256 + 包级 sha256）。

输出确定性（不含时间戳），便于 CI 校验 index.json 是否最新。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lint_packs import lint_packs_dir  # noqa: E402

INDEX_FIELDS = (
    "schema_version", "slug", "name", "scenario", "type", "platform_name", "target_domains",
    "version", "min_client_version", "contract_version", "tech_stack",
    "requires_login", "requires_client_tools", "author", "last_verified_at",
    "description", "entry",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_index(packs_dir: Path) -> dict[str, Any]:
    packs: list[dict[str, Any]] = []
    for pack_dir in sorted(packs_dir.iterdir(), key=lambda p: p.name):
        if pack_dir.name.startswith(".") or not pack_dir.is_dir() or pack_dir.is_symlink():
            continue
        manifest = json.loads((pack_dir / "pack.json").read_text(encoding="utf-8"))
        entry: dict[str, Any] = {key: manifest[key] for key in INDEX_FIELDS if key in manifest}
        files: list[dict[str, Any]] = []
        digest_lines: list[str] = []
        for path in sorted(pack_dir.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            rel = path.relative_to(pack_dir).as_posix()
            sha = _sha256_file(path)
            files.append({"path": rel, "sha256": sha, "bytes": path.stat().st_size})
            digest_lines.append(f"{rel}:{sha}")
        entry["files"] = files
        entry["pack_sha256"] = hashlib.sha256("\n".join(digest_lines).encode("utf-8")).hexdigest()
        packs.append(entry)
    return {
        "schema_version": 1,
        "contract_version": 1,
        "packs": packs,
    }


def render_index(index: dict[str, Any]) -> str:
    return json.dumps(index, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    packs_dir = root / "packs"
    issues, count = lint_packs_dir(packs_dir)
    if issues:
        for issue in issues:
            print(f"FAIL {issue}")
        return 1
    index = build_index(packs_dir)
    (root / "index.json").write_text(render_index(index), encoding="utf-8")
    print(f"OK：已生成 index.json（{count} 个 pack）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

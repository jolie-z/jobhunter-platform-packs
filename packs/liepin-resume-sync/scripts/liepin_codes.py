#!/usr/bin/env python3
"""猎聘在线简历回传（liepin-resume-sync）码表查询与格式归一化助手。

纯 Python 标准库实现，零外部依赖、符合平台包 AST 白名单，随 Skill 自包含分发。
查码未命中时一律返回 None（绝不瞎填默认城市/默认职位）。
"""
from __future__ import annotations

import argparse
from datetime import date
import json
import math
from pathlib import Path
import re
from typing import Any

DEFAULT_DICT_PATH = Path(__file__).resolve().parent.parent / "references" / "liepin_flat_dicts.json"

# 实测校验通过的猎聘官方固定枚举码表（2026-12 真机 web-resume-detail + save-* 全量验证）
DEGREE_MAP: dict[str, str] = {
    "博士": "010",
    "MBA/EMBA": "020",
    "MBA": "020",
    "EMBA": "020",
    "硕士": "030",
    "本科": "040",
    "大专": "050",
    "中专/中技": "060",
    "中专": "060",
    "高中": "080",
    "初中及以下": "090",
}

WORK_STATUS_MAP: dict[str, str] = {
    "在职，看看新机会": "0",
    "在职-考虑机会": "0",
    "在职，考虑机会": "0",
    "离职，正在找工作": "1",
    "离职-随时到岗": "1",
    "离职-考虑机会": "1",
    "离职": "1",
    "在职，急寻新工作": "2",
    "在职-月内到岗": "2",
    "在职，暂无跳槽打算": "3",
    "在职-暂不考虑": "3",
    "在职，暂不考虑": "3",
}

STUDENT_STATUS_MAP: dict[str, str] = {
    "在校，暂时不找工作": "4",
    "在校，看看机会": "5",
    "在校，可即刻到岗": "6",
    "离校，正在找工作": "7",
}

POLITICAL_MAP: dict[str, str] = {
    "中共党员": "1",
    "党员": "1",
    "中共预备党员": "2",
    "预备党员": "2",
    "共青团员": "3",
    "团员": "3",
    "群众": "4",
    "民主党派": "5",
    "其他": "6",
}

LOCKED_BASE_INFO_KEYS: frozenset[str] = frozenset({
    "realName", "name", "mobile", "phone", "email", "photo", "avatar",
})


def load_flat_dicts(dict_path: str | Path = DEFAULT_DICT_PATH) -> dict[str, Any]:
    """加载随 Skill 打包的精简扁平字典。"""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("liepin_flat_dicts.json 格式错误：根节点必须为对象")
    return data


def norm_ym(value: Any) -> str | None:
    """将年月归一化为 6 位 YYYYMM；至今/现在/current 转为 999999。"""
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    if v.lower() in ("至今", "现在", "今", "current", "present", "999999", "9999/99", "9999.99", "9999-99"):
        return "999999"
    m = re.search(r"(\d{4})\s*[-./年]\s*(\d{1,2})", v)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return f"{year:04d}{month:02d}"
        return None
    digits = re.sub(r"\D", "", v)
    if len(digits) == 6:
        year, month = int(digits[:4]), int(digits[4:6])
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return f"{year:04d}{month:02d}"
        return None
    if len(digits) == 4:
        year = int(digits)
        if 1900 <= year <= 2100:
            return f"{year:04d}01"
    return None


def norm_ymd(value: Any) -> str | None:
    """将日期归一化为 8 位真实日历 YYYYMMDD（优先解析 8 位完整日期并用 datetime.date 校验）。"""
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None

    def _valid_date(y: int, mo: int, d: int) -> str | None:
        if not (1900 <= y <= 2100):
            return None
        try:
            date(y, mo, d)
        except ValueError:
            return None
        return f"{y:04d}{mo:02d}{d:02d}"

    m_sep = re.fullmatch(r"(\d{4})\s*[-./年]\s*(\d{1,2})\s*[-./月日]\s*(\d{1,2})日?", v)
    if m_sep:
        return _valid_date(int(m_sep.group(1)), int(m_sep.group(2)), int(m_sep.group(3)))
    m_8 = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", v)
    if m_8:
        return _valid_date(int(m_8.group(1)), int(m_8.group(2)), int(m_8.group(3)))
    ym = norm_ym(v)
    if ym and ym != "999999":
        return _valid_date(int(ym[:4]), int(ym[4:6]), 1)
    return None


def parse_salary_yuan(value: Any) -> int | None:
    """将薪资字符串归一化为整数「元」（如 15k -> 15000，2.5万 -> 25000，2.5 -> 2500，25000 -> 25000）。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value) or value <= 0:
            return None
        return int(round(value * 1000)) if value < 100 else int(round(value))
    s = str(value).strip().lower()
    if not s:
        return None
    m_wan = re.search(r"(\d+(?:\.\d+)?)\s*万", s)
    if m_wan:
        return int(round(float(m_wan.group(1)) * 10000))
    m_k = re.search(r"(\d+(?:\.\d+)?)\s*k", s)
    if m_k:
        return int(round(float(m_k.group(1)) * 1000))
    m_num = re.search(r"\d+(?:\.\d+)?", s)
    if m_num:
        raw = float(m_num.group(0))
        if not math.isfinite(raw) or raw <= 0:
            return None
        return int(round(raw * 1000)) if raw < 100 else int(round(raw))
    return None


def normalize_months(value: Any, *, min_m: int = 1, max_m: int = 36) -> int | None:
    """规范化薪资月数为合法整数（1~36），拒绝超范围或静默截断。"""
    if value is None or isinstance(value, bool):
        return None
    s = str(value).strip()
    m = re.fullmatch(r"(\d+)(?:\s*薪|\s*个月)?", s)
    if not m:
        return None
    num = int(m.group(1))
    return num if min_m <= num <= max_m else None


def lookup_code(
    name: str,
    mapping: dict[str, str],
    *,
    existing_hits: list[tuple[str, str]] | None = None,
    min_code_len: int = 0,
) -> str | None:
    """按精确 -> 忽略空白大小写 -> 拆段精确 -> 最短包含 -> 官网已有记录查码；未命中返回 None。"""
    clean = str(name or "").strip()
    if not clean:
        return None

    def _valid(code: Any) -> str | None:
        c = str(code or "").strip()
        return c if c and len(c) >= min_code_len else None

    if clean in mapping:
        hit = _valid(mapping[clean])
        if hit:
            return hit

    norm_target = re.sub(r"\s+", "", clean).lower()
    for k, v in mapping.items():
        if re.sub(r"\s+", "", k).lower() == norm_target:
            hit = _valid(v)
            if hit:
                return hit

    for seg in (s.strip() for s in re.split(r"[（()）/／、,，\s]+", clean) if len(s.strip()) >= 2):
        if seg in mapping:
            hit = _valid(mapping[seg])
            if hit:
                return hit

    candidates: list[tuple[int, str]] = []
    for k, v in mapping.items():
        hit = _valid(v)
        if not hit or len(k) < 2:
            continue
        nk = re.sub(r"\s+", "", k).lower()
        if nk in norm_target or norm_target in nk:
            candidates.append((abs(len(nk) - len(norm_target)), hit))
    if candidates:
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    for hit_name, hit_code in existing_hits or []:
        hn = str(hit_name or "").strip()
        hc = _valid(hit_code)
        if hn and hc and (hn in clean or clean in hn):
            return hc
    return None


def _emit_output(payload: dict[str, Any], output_path: str | None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered.strip())


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="猎聘在线简历码表查询助手")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lu = sub.add_parser("lookup", help="查询猎聘城市/行业/职位/证书码")
    p_lu.add_argument("--kind", required=True, choices=["cities", "industries", "jobs", "certs"])
    p_lu.add_argument("--name", required=True)
    p_lu.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lu.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    p_lg = sub.add_parser("lookup-lang", help="查询猎聘语言与熟练度/证书码")
    p_lg.add_argument("--language", required=True)
    p_lg.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lg.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    args = parser.parse_args(argv)
    dicts = load_flat_dicts(args.dict_file)
    if args.cmd == "lookup":
        code = lookup_code(args.name, dicts.get(args.kind, {}), min_code_len=(7 if args.kind == "jobs" else 0))
        _emit_output({"kind": args.kind, "name": args.name, "code": code}, args.output or None)
        return 0 if code else 1
    if args.cmd == "lookup-lang":
        for c, entry in dicts.get("languages", {}).items():
            if entry.get("name") == args.language:
                _emit_output({"code": c, **entry}, args.output or None)
                return 0
        _emit_output({"code": None, "language": args.language}, args.output or None)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

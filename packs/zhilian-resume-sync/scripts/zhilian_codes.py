#!/usr/bin/env python3
"""智联招聘在线简历回传（zhilian-resume-sync）码表查询与格式归一化助手。

纯 Python 标准库实现，不依赖 JobHunter 后端源码路径，随 Skill 自包含分发。
查码未命中时一律返回 None（绝不瞎填默认城市/默认职位/错误学历码）。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
from typing import Any

DEFAULT_DICT_PATH = Path(__file__).resolve().parent.parent / "references" / "zhilian_flat_dicts.json"

_CST = timezone(timedelta(hours=8))
EPOCH_PRESENT_FMT = "1970/01/01 08:00:00"

# 2026-12 真机提取自智联官网 store.state.common.commonData 并实测验证通过的官方枚举真值
GENDER_MAP: dict[str, str] = {
    "男": "1",
    "male": "1",
    "女": "2",
    "female": "2",
}

IDENTITY_MAP: dict[str, str] = {
    "学生": "1",
    "在校生": "1",
    "职场人": "2",
    "在职": "2",
}

POLITICAL_MAP: dict[str, str] = {
    "中共党员": "1",
    "党员": "1",
    "中共党员（含预备党员）": "1",
    "中共党员(含预备党员)": "1",
    "中共预备党员": "1",
    "预备党员": "1",
    "民主党派": "2",
    "无党派人士": "3",
    "团员": "5",
    "共青团员": "5",
    "群众": "6",
}

# 职场人求职状态（commonData.careetStatusProfessional）
PRO_STATUS_MAP: dict[str, str] = {
    "在职-正在找工作": "1",
    "在职，急寻新工作": "1",
    "在职-急寻新工作": "1",
    "在职-月内到岗": "1",
    "离职-正在找工作": "2",
    "离职-随时到岗": "2",
    "离职，正在找工作": "2",
    "离职": "2",
    "在职-暂不找工作": "3",
    "在职-暂不考虑": "3",
    "在职，暂无跳槽打算": "3",
    "暂不考虑": "3",
    "在职-看看机会": "4",
    "在职-考虑机会": "4",
    "在职，看看新机会": "4",
}

# 在校生求职状态（commonData.careetStatusStudents）
STUDENT_STATUS_MAP: dict[str, str] = {
    "在校-正在找工作": "1",
    "离校-正在找工作": "2",
    "在校-暂不找工作": "3",
    "在校-看看机会": "4",
}

# 官方学历码（commonData.education）—— 含显式全称别名，严禁使用历史错误手写码
EDUCATION_MAP: dict[str, str] = {
    "博士": "1",
    "博士研究生": "1",
    "硕士": "3",
    "硕士研究生": "3",
    "研究生": "3",
    "本科": "4",
    "大学本科": "4",
    "大专": "5",
    "大学专科": "5",
    "专科": "5",
    "高中": "7",
    "初中及以下": "9",
    "初中": "9",
    "MBA/EMBA": "10",
    "MBA": "10",
    "EMBA": "10",
    "中专/中技": "12",
    "中专": "12",
    "中技": "12",
}

JOB_NATURE_MAP: dict[str, str] = {
    "兼职": "1",
    "全职": "2",
    "实习": "4",
    "校园": "5",
    "校招": "5",
}

PROFICIENCY_LEVELS: tuple[str, ...] = ("一般", "良好", "熟练", "精通")

# 实名 / 认证 / 审核锁定字段：禁止脚本自动覆写（智联改名有次数限制+弹窗确认，手机/邮箱走绑定流）
LOCKED_PROFILE_KEYS: frozenset[str] = frozenset({
    "name", "realName", "mobile", "phone", "email", "photo", "photoUrl", "fullPhotoUrl", "avatar",
})


def load_flat_dicts(dict_path: str | Path = DEFAULT_DICT_PATH) -> dict[str, Any]:
    """加载随 Skill 打包的精简扁平字典。"""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("zhilian_flat_dicts.json 格式错误：根节点必须为对象")
    return data


def _ym_to_ms_fmt(year: int, month: int) -> tuple[int, str, bool]:
    dt = datetime(year, month, 1, 0, 0, 0, tzinfo=_CST)
    return int(dt.timestamp() * 1000), f"{year:04d}/{month:02d}/01 00:00:00", False


_MIN_MS = -2_208_988_800_000  # 1900-01-01 UTC
_MAX_MS = 4_133_980_800_000   # 2101-01-01 UTC


def _ms_to_ym_tuple(ms_val: float | int) -> tuple[int, str, bool] | None:
    """安全将毫秒时间戳转为 (ms, fmt, False)，覆盖 1900~2100 且避免短整数误判，绝不抛异常。"""
    if abs(ms_val) < 86_400_000 or ms_val < _MIN_MS or ms_val > _MAX_MS:
        return None
    try:
        dt = datetime.fromtimestamp(ms_val / 1000.0, tz=_CST)
    except (ValueError, OverflowError, OSError):
        return None
    if 1900 <= dt.year <= 2100:
        return _ym_to_ms_fmt(dt.year, dt.month)
    return None


def norm_ym_ms_fmt(value: Any) -> tuple[int, str, bool] | None:
    """将年月/时间戳/「至今」归一化为 (毫秒时间戳, 'YYYY/MM/01 00:00:00', is_present)。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        if value == 0:
            return 0, EPOCH_PRESENT_FMT, True
        return _ms_to_ym_tuple(value)

    v = str(value).strip()
    if not v:
        return None
    low = v.lower()
    if low in ("至今", "现在", "今", "current", "present", "0", "999999", "9999-99") or v.startswith("1970/01/01") or v.startswith("1970-01-01"):
        return 0, EPOCH_PRESENT_FMT, True
    if "yyyy" in low:
        return None
    if re.fullmatch(r"-?\d{9,15}", v):
        return _ms_to_ym_tuple(int(v))

    m = re.search(r"(\d{4})\s*[-./年]\s*(\d{1,2})", v)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return _ym_to_ms_fmt(year, month)
        return None

    digits = re.sub(r"\D", "", v)
    if len(digits) == 6:
        year, month = int(digits[:4]), int(digits[4:6])
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return _ym_to_ms_fmt(year, month)
        return None
    if len(digits) == 4:
        year = int(digits)
        if 1900 <= year <= 2100:
            return _ym_to_ms_fmt(year, 1)
    return None


def norm_birth_ym(value: Any) -> tuple[int, int] | None:
    """将出生年月或参加工作时间归一化为 (year, month)，拒绝「至今」或非法月份。"""
    parsed = norm_ym_ms_fmt(value)
    if not parsed or parsed[2]:
        return None
    fmt = parsed[1]
    return int(fmt[:4]), int(fmt[5:7])


def parse_salary_yuan(value: Any) -> int | None:
    """将薪资归一化为正整数元（如 15k -> 15000，2.5万 -> 25000，25000 -> 25000）。"""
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
        val = float(m_wan.group(1)) * 10000
        return int(round(val)) if val > 0 else None
    m_k = re.search(r"(\d+(?:\.\d+)?)\s*[k千]", s)
    if m_k:
        val = float(m_k.group(1)) * 1000
        return int(round(val)) if val > 0 else None
    m_num = re.search(r"\d+(?:\.\d+)?", s)
    if m_num:
        raw = float(m_num.group(0))
        if not math.isfinite(raw) or raw <= 0:
            return None
        return int(round(raw * 1000)) if raw < 100 else int(round(raw))
    return None


def normalize_use_months(value: Any, *, max_months: int = 600) -> str | None:
    """将专业技能使用时长归一化为纯数字月数字符串（防官网传 '5年' 显示 NaN月）。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        num = int(round(value))
        return str(num) if 1 <= num <= max_months else None
    s = str(value).strip()
    if not s:
        return None
    m_yr = re.fullmatch(r"(\d+(?:\.\d+)?)\s*年", s)
    if m_yr:
        num = int(round(float(m_yr.group(1)) * 12))
        return str(num) if 1 <= num <= max_months else None
    m_mo = re.fullmatch(r"(\d+)\s*(?:个月|月)?", s)
    if m_mo:
        num = int(m_mo.group(1))
        return str(num) if 1 <= num <= max_months else None
    return None


def lookup_code(
    name: str,
    mapping: dict[str, str],
    *,
    existing_hits: list[tuple[str, str]] | None = None,
) -> str | None:
    """严格精确查码：精确 -> 忽略空白大小写 -> 括号缩写精确 -> 拆段精确 -> 已有记录精确；绝不做泛化子串猜测。"""
    clean = str(name or "").strip()
    if not clean:
        return None

    if clean in mapping:
        return str(mapping[clean]).strip()

    norm_target = re.sub(r"\s+", "", clean).lower()
    for k, v in mapping.items():
        if re.sub(r"\s+", "", k).lower() == norm_target:
            return str(v).strip()

    # 匹配字典键括号内显式缩写（如「全国大学英语六级考试(CET6)」中的 CET6），仅唯一命中时返回
    paren_hits: set[str] = set()
    for k, v in mapping.items():
        for abbr in re.findall(r"[（(]([^（）()]+)[）)]", k):
            if re.sub(r"\s+", "", abbr).lower() == norm_target:
                paren_hits.add(str(v).strip())
    if len(paren_hits) == 1:
        return next(iter(paren_hits))
    if len(paren_hits) > 1:
        return None

    seg_hits: set[str] = set()
    for seg in (s.strip() for s in re.split(r"[（()）/／、,，\s]+", clean) if len(s.strip()) >= 2):
        if seg in mapping:
            seg_hits.add(str(mapping[seg]).strip())
    if len(seg_hits) == 1:
        return next(iter(seg_hits))
    if len(seg_hits) > 1:
        return None

    existing_matched: set[str] = set()
    for hit_name, hit_code in existing_hits or []:
        hn = re.sub(r"\s+", "", str(hit_name or "")).lower()
        hc = str(hit_code or "").strip()
        if hn and hc and hn == norm_target:
            existing_matched.add(hc)
    if len(existing_matched) == 1:
        return next(iter(existing_matched))
    return None


def lookup_city_with_province(
    name_or_code: Any,
    dicts: dict[str, Any],
) -> tuple[str, str] | None:
    """解析城市名称或城市码，返回 (city_code, province_code)；未命中返回 None。"""
    s = "" if name_or_code is None else str(name_or_code).strip()
    if not s:
        return None
    cities = dicts.get("cities", {})
    c2p = dicts.get("city_to_province", {})
    if s in c2p:
        return s, str(c2p[s])
    # 兼容末尾带「市」的城市名（如「广州市」->「广州」）
    candidates = [s]
    if s.endswith("市") and len(s) >= 3:
        candidates.append(s[:-1])
    for cand in candidates:
        code = lookup_code(cand, cities)
        if code and code in c2p:
            return code, str(c2p[code])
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
    parser = argparse.ArgumentParser(description="智联招聘在线简历码表查询助手")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lu = sub.add_parser("lookup", help="查询智联城市/行业/职位/证书码")
    p_lu.add_argument("--kind", required=True, choices=["cities", "industries", "jobs", "certs"])
    p_lu.add_argument("--name", required=True)
    p_lu.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lu.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    p_lg = sub.add_parser("lookup-lang", help="查询智联语言与证书码")
    p_lg.add_argument("--language", required=True)
    p_lg.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lg.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    args = parser.parse_args(argv)
    dicts = load_flat_dicts(args.dict_file)
    if args.cmd == "lookup":
        if args.kind == "cities":
            hit = lookup_city_with_province(args.name, dicts)
            out = {"kind": "cities", "name": args.name, "code": hit[0] if hit else None, "province_code": hit[1] if hit else None}
            _emit_output(out, args.output or None)
            return 0 if hit else 1
        code = lookup_code(args.name, dicts.get(args.kind, {}))
        _emit_output({"kind": args.kind, "name": args.name, "code": code}, args.output or None)
        return 0 if code else 1
    if args.cmd == "lookup-lang":
        entry = dicts.get("languages", {}).get(args.language)
        if entry:
            _emit_output({"language": args.language, **entry}, args.output or None)
            return 0
        _emit_output({"language": args.language, "code": None}, args.output or None)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

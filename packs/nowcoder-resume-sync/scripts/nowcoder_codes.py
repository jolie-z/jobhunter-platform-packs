#!/usr/bin/env python3
"""牛客（知页 zhiyeapp.com）在线简历回传码表查询与格式归一化助手。

纯 Python 标准库实现，不依赖 JobHunter 后端源码路径，随 Skill 自包含分发。
查码未命中或歧义时一律返回 None（绝不做泛化子串猜测或瞎填默认码）。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import html
import json
import math
from pathlib import Path
import re
from typing import Any

DEFAULT_DICT_PATH = Path(__file__).resolve().parent.parent / "references" / "nowcoder_flat_dicts.json"
_TZ_CN = timezone(timedelta(hours=8))

# 2027-01 真机提取自 zhiyeapp.com main.entry.js & sparta/common/edu 并实测通过的官方枚举真值
SEX_MAP: dict[str, int] = {
    "男": 1,
    "male": 1,
    "m": 1,
    "女": 2,
    "female": 2,
    "f": 2,
}

IDENTITY_MAP: dict[str, int] = {
    "学生": 1,
    "在校生": 1,
    "应届生": 1,
    "非学生": 2,
    "职场人": 2,
    "社招": 2,
    "在职": 2,
}

MARITAL_MAP: dict[str, int] = {
    "已婚": 1,
    "未婚": 2,
    "已婚未育": 3,
    "已婚已育": 4,
}

POLITICAL_MAP: dict[str, int] = {
    "中共党员": 1,
    "党员": 1,
    "共青团员": 2,
    "团员": 2,
    "群众": 3,
    "普通公民": 3,
    "中共预备党员": 4,
    "预备党员": 4,
    "民主党派": 5,
    "民主党派人士": 5,
    "其他": 6,
}

# 学历官方真值（sparta/common/edu status===0）
DEGREE_MAP: dict[str, tuple[int, str]] = {
    "博士": (1, "博士"),
    "博士研究生": (1, "博士"),
    "硕士": (2, "硕士"),
    "硕士研究生": (2, "硕士"),
    "研究生": (2, "硕士"),
    "本科": (3, "本科"),
    "大学本科": (3, "本科"),
    "大专": (12, "大专"),
    "专科": (12, "大专"),
    "大学专科": (12, "大专"),
    "高中": (6, "高中"),
    "中专/中技": (14, "中专/中技"),
    "中技/中专": (14, "中专/中技"),
    "中专": (14, "中专/中技"),
    "中技": (14, "中专/中技"),
    "初中": (7, "初中"),
    "小学": (8, "小学"),
}
DEGREE_ID_TO_NAME: dict[int, str] = {code: label for code, label in set(DEGREE_MAP.values())}

SCHOOL_LEVEL_MAP: dict[str, tuple[int, str]] = {
    "985": (1, "985"),
    "211": (2, "211"),
    "双一流": (3, "双一流"),
    "qs前100": (4, "QS前100"),
    "qs100-200": (5, "QS100-200"),
}
SCHOOL_LEVEL_ID_TO_NAME: dict[int, str] = {code: label for code, label in set(SCHOOL_LEVEL_MAP.values())}

ADMISSION_WAY_MAP: dict[str, tuple[int, str]] = {
    "成人高教": (1, "成人高教"),
    "成人自考": (2, "成人自考"),
    "远程网络教育": (3, "远程网络教育"),
}
ADMISSION_WAY_ID_TO_NAME: dict[int, str] = {code: label for code, label in set(ADMISSION_WAY_MAP.values())}

WORK_TYPE_MAP: dict[str, int] = {
    "实习": 1,
    "全职": 2,
    "兼职": 3,
}

SKILL_LEVEL_MAP: dict[str, tuple[int, str, int]] = {
    "初学": (1, "初学", 20),
    "了解": (1, "初学", 20),
    "一般": (2, "一般", 40),
    "熟悉": (3, "掌握", 60),
    "掌握": (3, "掌握", 60),
    "良好": (3, "掌握", 60),
    "熟练": (4, "熟练", 80),
    "精通": (5, "精通", 100),
}
SKILL_LEVEL_ID_TO_META: dict[int, tuple[str, int]] = {
    1: ("初学", 20),
    2: ("一般", 40),
    3: ("掌握", 60),
    4: ("熟练", 80),
    5: ("精通", 100),
}

# 账号绑定 / 敏感锁定字段：默认禁止自动覆盖
LOCKED_BASE_INFO_KEYS: frozenset[str] = frozenset({
    "phone", "mobile", "email", "headimgInfo", "avatar", "avatarUrl", "photo", "userId",
})

_PRESENT_WORDS: frozenset[str] = frozenset({"至今", "现在", "今", "present", "current", "-1"})
_HTML_TAG_PATTERN = r"<[^>]+>"


def load_flat_dicts(dict_path: str | Path = DEFAULT_DICT_PATH) -> dict[str, Any]:
    """加载随 Skill 打包的精简扁平字典。"""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("nowcoder_flat_dicts.json 格式错误：根节点必须为对象")
    return data


def to_ms_timestamp(value: Any, *, allow_present: bool = False) -> int | None:
    """将日期字符串或毫秒时间戳归一化为 UTC+8 毫秒时间戳；'至今' 在允许时返回 -1。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        iv = int(value)
        if iv == -1:
            return -1 if allow_present else None
        if -631152000000 <= iv <= 4102444800000:
            return iv
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if raw.lower() in _PRESENT_WORDS:
        return -1 if allow_present else None
    if re.fullmatch(r"-?\d{10,13}", raw):
        iv = int(raw)
        if len(raw.lstrip("-")) == 10:
            iv *= 1000
        if -631152000000 <= iv <= 4102444800000:
            return iv
        return None
    head = raw.split("T", 1)[0]
    m_ymd = re.search(r"(\d{4})\s*[-./年]\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})", head)
    if m_ymd:
        y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
        if not (1950 <= y <= 2100):
            return None
        try:
            return int(datetime(y, mo, d, tzinfo=_TZ_CN).timestamp() * 1000)
        except ValueError:
            return None
    m_ym = re.search(r"(\d{4})\s*[-./年]\s*(\d{1,2})", head)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        if 1950 <= y <= 2100 and 1 <= mo <= 12:
            return int(datetime(y, mo, 1, tzinfo=_TZ_CN).timestamp() * 1000)
        return None
    digits = re.sub(r"\D", "", head)
    if len(digits) == 8:
        y, mo, d = int(digits[:4]), int(digits[4:6]), int(digits[6:8])
        if not (1950 <= y <= 2100):
            return None
        try:
            return int(datetime(y, mo, d, tzinfo=_TZ_CN).timestamp() * 1000)
        except ValueError:
            return None
    if len(digits) == 6:
        y, mo = int(digits[:4]), int(digits[4:6])
        if 1950 <= y <= 2100 and 1 <= mo <= 12:
            return int(datetime(y, mo, 1, tzinfo=_TZ_CN).timestamp() * 1000)
        return None
    if len(digits) == 4:
        y = int(digits)
        if 1950 <= y <= 2100:
            return int(datetime(y, 1, 1, tzinfo=_TZ_CN).timestamp() * 1000)
    return None


def parse_salary_k(value: Any) -> int | None:
    """将薪资（如 '15k' / '15000' / '2.5万' / 20）归一化为整数 k（1..50），面议返回 -1。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        num = float(value)
        if num == -1:
            return -1
        if num <= 0:
            return None
        k_val = int(round(num / 1000.0)) if num >= 500 else int(round(num))
        return k_val if 1 <= k_val <= 50 else None
    s = str(value).strip().lower()
    if not s:
        return None
    if s in ("面议", "薪资面议", "-1", "negotiable"):
        return -1
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(k|千|w|万|元)?", s)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2) or ""
    if not math.isfinite(num) or num <= 0:
        return None
    if unit in ("w", "万"):
        k_val = int(round(num * 10))
    elif unit in ("k", "千"):
        k_val = int(round(num))
    elif unit == "元" or num >= 500:
        k_val = int(round(num / 1000.0))
    else:
        k_val = int(round(num))
    return k_val if 1 <= k_val <= 50 else None


def format_rich_text_html(value: Any, *, max_plain_len: int = 9999) -> tuple[str | None, str | None]:
    """将纯文本（或安全分段文本）转义并包装为知页标准 <p>...</p> HTML；超限返回错误。"""
    if value is None:
        return "", None
    raw = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return "", None
    if "<p" in raw.lower() or "<br" in raw.lower() or "<li" in raw.lower():
        plain = html.unescape(re.sub(_HTML_TAG_PATTERN, "", raw)).strip()
        if len(plain) > max_plain_len:
            return None, f"富文本正文超过 {max_plain_len} 字上限（当前 {len(plain)} 字）"
        lines = [ln.strip() for ln in re.split(r"</p>|<br\s*/?>|</li>|\n+", raw, flags=re.IGNORECASE)]
        cleaned = [html.unescape(re.sub(_HTML_TAG_PATTERN, "", ln)).strip() for ln in lines]
        paragraphs = [f"<p>{html.escape(ln)}</p>" for ln in cleaned if ln]
        return "".join(paragraphs), None
    if len(raw) > max_plain_len:
        return None, f"正文超过 {max_plain_len} 字上限（当前 {len(raw)} 字）"
    paragraphs = [f"<p>{html.escape(ln.strip())}</p>" for ln in raw.split("\n") if ln.strip()]
    return "".join(paragraphs), None


def lookup_province(name: Any, flat_dicts: dict[str, Any]) -> tuple[int, str] | None:
    """严格查询知页官方省份码（精确匹配或去 '省/市/特别行政区' 后缀，绝不泛化子串猜测）。"""
    clean = str(name or "").strip()
    if not clean:
        return None
    provinces: dict[str, int] = flat_dicts.get("provinces", {})
    if clean in provinces:
        return int(provinces[clean]), clean
    stripped = re.sub(r"(?:特别行政区|自治区|省|市)$", "", clean)
    hits: list[tuple[int, str]] = []
    for k, v in provinces.items():
        if k == stripped or re.sub(r"(?:特别行政区|自治区|省|市)$", "", k) == stripped:
            hits.append((int(v), k))
    return hits[0] if len(hits) == 1 else None


def lookup_city(name: Any, flat_dicts: dict[str, Any]) -> dict[str, Any] | None:
    """严格查询知页官方城市记录（返回 {cityId, cityName, provId, provName}，歧义/未命中返回 None）。"""
    clean = str(name or "").strip()
    if not clean:
        return None
    cities: dict[str, dict[str, Any]] = flat_dicts.get("cities", {})
    # 兼容 "广东省 广州市" / "广东-广州" 末段城市名
    candidates = [clean]
    parts = [p.strip() for p in re.split(r"[\s/\-·,，]+", clean) if p.strip()]
    if len(parts) > 1:
        candidates.append(parts[-1])
    for cand in candidates:
        if cand in cities:
            return dict(cities[cand])
        if not cand.endswith("市") and f"{cand}市" in cities:
            return dict(cities[f"{cand}市"])
        stripped = re.sub(r"(?:特别行政区|市)$", "", cand)
        if stripped in cities:
            return dict(cities[stripped])
        if stripped and f"{stripped}市" in cities:
            return dict(cities[f"{stripped}市"])
    return None


def make_base_location(city_rec: dict[str, Any], *, detail: str = "") -> dict[str, Any]:
    """将官方城市记录组装为知页 base.location / base.originLocation 8 键对象。"""
    prov_name = str(city_rec["provName"])
    city_name = str(city_rec["cityName"])
    display = city_name if prov_name == city_name or city_name.startswith(prov_name) else f"{prov_name} {city_name}"
    return {
        "provName": prov_name,
        "provId": int(city_rec["provId"]),
        "cityName": city_name,
        "cityId": int(city_rec["cityId"]),
        "districtName": "",
        "districtId": 0,
        "detail": detail,
        "name": display,
    }


def _emit_output(payload: dict[str, Any], output_path: str | None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered.strip())


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="牛客（知页）在线简历码表查询助手")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lu = sub.add_parser("lookup", help="查询牛客（知页）官方省份/城市码")
    p_lu.add_argument("--kind", required=True, choices=["cities", "provinces"])
    p_lu.add_argument("--name", required=True)
    p_lu.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lu.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    args = parser.parse_args(argv)
    dicts = load_flat_dicts(args.dict_file)
    if args.kind == "cities":
        rec = lookup_city(args.name, dicts)
        _emit_output({"kind": "cities", "name": args.name, "record": rec}, args.output or None)
        return 0 if rec else 1
    prov = lookup_province(args.name, dicts)
    res = {"id": prov[0], "name": prov[1]} if prov else None
    _emit_output({"kind": "provinces", "name": args.name, "record": res}, args.output or None)
    return 0 if res else 1


if __name__ == "__main__":
    raise SystemExit(_cli())

#!/usr/bin/env python3
"""鱼泡直聘（yupao.com）确定性抽取 helper：raw JSON → JobHunter 标准 jobs.json。

由外部 Agent 在采集流程中通过 Bash 调起（skill+helper 的 Agent 侧脚本）：
- 输入：Agent 在 IAB 中 evaluate 后落盘的 yupao_raw.json（list + details）
- 输出：--output 指定的 jobs.json（标准字段 + custom_fields）
- 不做网络请求、不读 Cookie；仅读写 --input / --output 文件。
"""
from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path
from typing import Any

PLATFORM = "鱼泡直聘"
MAX_JD_CHARS = 20000
MAX_CUSTOM_FIELDS = 20
MAX_CUSTOM_VALUE_LEN = 500
MAX_HR_TAGS_LEN = 300
MAX_COMPANY_INTRO_LEN = 2000

_TAG_PATTERN = r"<[^>]+>"
_BR_PATTERN = r"<br\s*/?>"
_WS_PATTERN = r"[ \t\r\f\v]+"
_MULTI_NL_PATTERN = r"\n{3,}"
_SALARY_RANGE_PATTERN = (
    r"(\d+(?:\.\d+)?)\s*(万|千|k|K|元)?\s*[-~～至]\s*(\d+(?:\.\d+)?)\s*(万|千|k|K|元)?"
)
_SALARY_SINGLE_PATTERN = r"(\d+(?:\.\d+)?)\s*(万|千|k|K)"
_DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}"
_DAILY_PATTERN = r"(元|/)\s*(天|日|时|小时)"
_HR_TAG_SKIP_PATTERN = r"(经验|学历|本科|大专|硕士|博士|中专|高中|初中|以上|不限|\d+\s*年)"
_LOW_QUALITY_PATTERN = r"(无底薪|按单分成|纯提成)"
_RESERVED_CUSTOM_KEYS = frozenset({
    "company_name", "job_title", "jd_text", "source_url", "city", "salary", "platform",
})
_UNIT_MULTIPLIER = {"万": 10.0, "千": 1.0, "k": 1.0, "K": 1.0, "元": 0.001}


def _strip_html(text: str) -> str:
    text = re.sub(_BR_PATTERN, "\n", text or "", flags=re.IGNORECASE)
    text = re.sub(_TAG_PATTERN, " ", text)
    return html.unescape(text)


def _clean_single(value: Any) -> str:
    text = _strip_html(str(value or ""))
    return re.sub(_WS_PATTERN, " ", text).strip()


def _clean_multi(value: Any) -> str:
    text = _strip_html(str(value or ""))
    lines = [re.sub(_WS_PATTERN, " ", line).strip() for line in text.replace("\r\n", "\n").split("\n")]
    joined = "\n".join(line for line in lines if line)
    return re.sub(_MULTI_NL_PATTERN, "\n\n", joined).strip()


def parse_salary_k(text: str) -> tuple[float, float] | None:
    """把鱼泡薪资文本解析成 [low, high]（单位 K）；日薪/时薪或无数字返回 None。"""
    raw = _clean_single(text)
    if not raw or re.search(_DAILY_PATTERN, raw):
        return None
    match = re.search(_SALARY_RANGE_PATTERN, raw)
    if match:
        low_num, low_unit, high_num, high_unit = match.groups()
        unit_low = low_unit or high_unit or "K"
        unit_high = high_unit or low_unit or "K"
        low = float(low_num) * _UNIT_MULTIPLIER.get(unit_low, 1.0)
        high = float(high_num) * _UNIT_MULTIPLIER.get(unit_high, 1.0)
        if low > high:
            low, high = high, low
        return round(low, 2), round(high, 2)
    single = re.search(_SALARY_SINGLE_PATTERN, raw)
    if single:
        value = float(single.group(1)) * _UNIT_MULTIPLIER.get(single.group(2), 1.0)
        return round(value, 2), round(value, 2)
    return None


def _city_matches(detail: dict[str, Any], list_item: dict[str, Any] | None, target: str) -> bool:
    if not target:
        return True
    candidates = [str(detail.get("city") or ""), str(detail.get("address") or "")]
    if list_item:
        candidates.append(str(list_item.get("location") or ""))
    for cand in candidates:
        value = _clean_single(cand)
        if value and (value.startswith(target) or value.startswith(target + "·")):
            return True
    return False


def _normalize_url(raw: str) -> str:
    url = _clean_single(raw)
    if not url:
        return ""
    url = url.split("#")[0].split("?")[0]
    if not url.startswith("https://www.yupao.com/"):
        return ""
    return url


def _detail_url(detail: dict[str, Any], list_item: dict[str, Any] | None) -> str:
    url = _normalize_url(str(detail.get("url") or ""))
    if url:
        return url
    href = _clean_single(str((list_item or {}).get("href") or ""))
    if href.startswith("/"):
        return _normalize_url("https://www.yupao.com" + href)
    if href.startswith("https://www.yupao.com/"):
        return _normalize_url(href)
    return ""


def _hr_tags(tags: Any, occ: str) -> str:
    if not isinstance(tags, list):
        return ""
    out: list[str] = []
    for tag in tags:
        name = _clean_single(str(tag or ""))
        if not name or name == occ or re.search(_HR_TAG_SKIP_PATTERN, name):
            continue
        if name not in out:
            out.append(name)
    return ",".join(out)[:MAX_HR_TAGS_LEN]


def _custom_fields(detail: dict[str, Any], list_item: dict[str, Any] | None) -> dict[str, str]:
    occ = _clean_single(detail.get("occ"))
    pairs = [
        ("职位分类", occ),
        ("区县", _clean_single(detail.get("county"))),
        ("招聘者称呼", _clean_single(detail.get("hrName"))),
        ("招聘者职位", _clean_single(detail.get("hrPosition"))),
        ("成立日期", _clean_single(detail.get("establishTime"))),
        ("法定代表人", _clean_single(detail.get("legalRep"))),
        ("公司招牌名", _clean_single(detail.get("companyBrand")) or _clean_single((list_item or {}).get("company"))),
        ("工作地点", _clean_single(detail.get("jobAddress")) or _clean_single(detail.get("address"))),
        ("活跃状态", _clean_single(detail.get("activeStr"))),
        ("招聘人数", _clean_single(detail.get("headcount"))),
        ("招聘有效期", _clean_single(detail.get("validity"))),
    ]
    out: dict[str, str] = {}
    for key, value in pairs:
        if key in _RESERVED_CUSTOM_KEYS or not value:
            continue
        out[key] = value[:MAX_CUSTOM_VALUE_LEN]
        if len(out) >= MAX_CUSTOM_FIELDS:
            break
    return out


def build_job(
    detail: dict[str, Any],
    list_item: dict[str, Any] | None,
    *,
    source_agent: str,
) -> dict[str, Any] | None:
    title = _clean_single(detail.get("title"))
    desc = _clean_multi(detail.get("desc"))[:MAX_JD_CHARS]
    url = _detail_url(detail, list_item)
    salary = _clean_single(detail.get("salary")) or _clean_single((list_item or {}).get("salary"))
    city = _clean_single(detail.get("city"))
    if not city and list_item:
        location = _clean_single(list_item.get("location"))
        if "·" in location:
            city = location.split("·")[0].strip()
    company = _clean_single(detail.get("companyName")) or _clean_single((list_item or {}).get("company"))
    if not company:
        company = _clean_single(detail.get("companyBrand"))
    if not (company and title and len(desc) >= 10 and url and city and salary):
        return None
    if re.search(_LOW_QUALITY_PATTERN, desc) or re.search(_LOW_QUALITY_PATTERN, title):
        return None
    date_str = _clean_single((list_item or {}).get("dateStr"))
    publish_date = date_str[:10] if re.search(_DATE_PATTERN, date_str) else ""
    hr_position = _clean_single(detail.get("hrPosition"))
    role = "业务负责人" if any(tok in hr_position for tok in ("总监", "负责人", "CEO", "创始人", "总经理")) else "HR"
    return {
        "company_name": company[:120],
        "job_title": title[:160],
        "jd_text": desc,
        "source_url": url,
        "city": city[:64],
        "salary": salary[:64],
        "work_address": (_clean_single(detail.get("address")) or _clean_single(detail.get("jobAddress")))[:240],
        "education_req": _clean_single(detail.get("education"))[:64],
        "experience_req": _clean_single(detail.get("experience"))[:64],
        "publish_date": publish_date[:64],
        "platform": PLATFORM,
        "company_intro": _clean_multi(detail.get("companyDesc"))[:MAX_COMPANY_INTRO_LEN],
        "role": role,
        "hr_skill_tags": _hr_tags(detail.get("tags"), _clean_single(detail.get("occ"))),
        "source_agent": source_agent[:64],
        "custom_fields": _custom_fields(detail, list_item),
    }


def extract(
    raw: Any,
    *,
    city: str = "",
    salary_min: float = 0.0,
    salary_max: float = 0.0,
    require_keywords: list[str] | None = None,
    limit: int = 30,
    source_agent: str = "zcode",
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    if isinstance(raw, dict):
        raw_list = raw.get("list") if isinstance(raw.get("list"), list) else []
        raw_details = raw.get("details") if isinstance(raw.get("details"), list) else []
    elif isinstance(raw, list):
        raw_list, raw_details = [], raw
    else:
        raw_list, raw_details = [], []
    list_items = [item for item in raw_list if isinstance(item, dict)]
    details = [item for item in raw_details if isinstance(item, dict)]
    by_id: dict[str, dict[str, Any]] = {}
    for item in list_items:
        key = str(item.get("id") or item.get("job_id") or "")
        if key and key not in by_id:
            by_id[key] = item
    stats = {
        "input_list": len(list_items),
        "input_details": len(details),
        "kept": 0,
        "skipped_invalid": 0,
        "skipped_city": 0,
        "skipped_salary": 0,
        "skipped_keyword": 0,
        "skipped_excluded": 0,
        "skipped_duplicate": 0,
    }
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    salary_filter = salary_min > 0 or salary_max > 0
    low_bound = salary_min if salary_min > 0 else 0.0
    high_bound = salary_max if salary_max > 0 else 1e9
    keywords = [k.strip().lower() for k in (require_keywords or []) if k.strip()]
    for detail in details:
        list_item = by_id.get(str(detail.get("job_id") or ""))
        title = _clean_single(detail.get("title"))
        desc = _clean_multi(detail.get("desc"))
        if re.search(_LOW_QUALITY_PATTERN, desc) or re.search(_LOW_QUALITY_PATTERN, title):
            stats["skipped_excluded"] += 1
            continue
        if not _city_matches(detail, list_item, city):
            stats["skipped_city"] += 1
            continue
        if salary_filter:
            salary_text = _clean_single(detail.get("salary")) or _clean_single((list_item or {}).get("salary"))
            rng = parse_salary_k(salary_text)
            if rng is None or not (rng[0] <= high_bound and rng[1] >= low_bound):
                stats["skipped_salary"] += 1
                continue
        if keywords:
            tags = detail.get("tags")
            tag_text = " ".join(str(t) for t in tags) if isinstance(tags, list) else ""
            hay = (title + " " + desc + " " + tag_text).lower()
            if not any(k in hay for k in keywords):
                stats["skipped_keyword"] += 1
                continue
        job = build_job(detail, list_item, source_agent=source_agent)
        if job is None:
            stats["skipped_invalid"] += 1
            continue
        if job["source_url"] in seen:
            stats["skipped_duplicate"] += 1
            continue
        seen.add(job["source_url"])
        out.append(job)
        if len(out) >= limit:
            break
    stats["kept"] = len(out)
    return out, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="鱼泡直聘 raw JSON -> JobHunter jobs.json 确定性抽取")
    parser.add_argument("--input", dest="input_path", required=True, help="Agent 落盘的 yupao_raw.json")
    parser.add_argument("--output", dest="output_path", required=True, help="输出 jobs.json 路径")
    parser.add_argument("--limit", type=int, default=30, help="最多输出条数（默认 30，上限 100）")
    parser.add_argument("--city", default="", help="目标城市（如 成都）；按城市前缀过滤")
    parser.add_argument("--salary-min", type=float, default=0.0, help="期望薪资下限（K）")
    parser.add_argument("--salary-max", type=float, default=0.0, help="期望薪资上限（K）")
    parser.add_argument("--require-keywords", default="", help="逗号分隔关键词，标题/JD/标签需命中任一")
    parser.add_argument("--source-agent", default="zcode", help="回流引擎标识")
    args = parser.parse_args()
    raw = json.loads(Path(args.input_path).read_text(encoding="utf-8"))
    keywords = [item.strip() for item in args.require_keywords.split(",") if item.strip()]
    limit = max(1, min(int(args.limit), 100))
    jobs, stats = extract(
        raw,
        city=_clean_single(args.city),
        salary_min=args.salary_min,
        salary_max=args.salary_max,
        require_keywords=keywords,
        limit=limit,
        source_agent=_clean_single(args.source_agent)[:64] or "zcode",
    )
    out_path = Path(args.output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(jobs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({**stats, "output": str(out_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

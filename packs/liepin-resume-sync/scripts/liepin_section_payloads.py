#!/usr/bin/env python3
"""猎聘在线简历回传 · 多段经历模块（工作 / 项目 / 教育）底稿 Merge 安全构造器。"""
from __future__ import annotations

import os
import re
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from liepin_codes import DEGREE_MAP, lookup_code, norm_ym, normalize_months  # noqa: E402

_WORK_TYPE_FULLTIME_STR = {"1", "false", "全职", "工作经历"}
_WORK_TYPE_INTERN_STR = {"2", "true", "实习", "实习经历"}
_TZ_TRUE_STR = {"true", "1", "是", "统招", "全日制", "统招全日制"}
_TZ_FALSE_STR = {"false", "0", "否", "非统招", "非全日制"}
_BOOL_TRUE_STR = {"true", "1", "是", "已屏蔽", "yes"}
_BOOL_FALSE_STR = {"false", "0", "否", "未屏蔽", "no"}


def _str_or_empty(val: Any) -> str:
    """将 None 置空，但保留整数 0 / '0' 不被 or '' 吞掉。"""
    return "" if val is None else str(val)


def _pick(patch: dict[str, Any], *keys: str) -> tuple[bool, Any]:
    for k in keys:
        if k in patch:
            return True, patch[k]
    return False, None


def _resolve_city(raw: Any, cities: dict[str, str]) -> str | None:
    s = _str_or_empty(raw).strip()
    if not s:
        return None
    if s in set(cities.values()):
        return s
    return lookup_code(s, cities)


def _resolve_industry(raw: Any, industries: dict[str, str]) -> str | None:
    s = _str_or_empty(raw).strip()
    if not s:
        return None
    if s == "000" or s in set(industries.values()):
        return s
    return lookup_code(s, industries)


def _resolve_job(raw: Any, jobs: dict[str, str]) -> str | None:
    s = _str_or_empty(raw).strip()
    if not s:
        return None
    if len(s) >= 7 and s in set(jobs.values()):
        return s
    return lookup_code(s, jobs, min_code_len=7)


def _parse_work_type(val: Any) -> int | None:
    """严格解析工作类型：bool 仅作 is_internship 语义，int 仅接受 1/2（拒绝 0 等非法值）。"""
    if isinstance(val, bool):
        return 2 if val else 1
    if isinstance(val, int):
        return val if val in (1, 2) else None
    if isinstance(val, str):
        key = val.strip().lower()
        if key in _WORK_TYPE_FULLTIME_STR:
            return 1
        if key in _WORK_TYPE_INTERN_STR:
            return 2
    return None


def _parse_tz(val: Any) -> str | None:
    """严格解析统招/全日制标识：bool/int 仅接受 True/False 或 0/1，拒绝其他数值。"""
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, int):
        return str(val) if val in (0, 1) else None
    if isinstance(val, str):
        key = val.strip().lower()
        if key in _TZ_TRUE_STR:
            return "1"
        if key in _TZ_FALSE_STR:
            return "0"
    return None


def _parse_bool_flag(val: Any) -> bool | None:
    """严格解析布尔开关（支持 bool / 0|1 / 是|否|已屏蔽|未屏蔽）。"""
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return bool(val) if val in (0, 1) else None
    if isinstance(val, str):
        key = val.strip().lower()
        if key in _BOOL_TRUE_STR:
            return True
        if key in _BOOL_FALSE_STR:
            return False
    return None


def _require_fields(body: dict[str, Any], specs: tuple[tuple[str, str], ...], errors: list[str]) -> None:
    for key, label in specs:
        if body.get(key) in (None, ""):
            errors.append(f"缺少必填字段 {key}（{label}）")


def build_work_exp_payload(
    res_id: str,
    baseline_we: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
    *,
    allow_shield_change: bool = False,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 save-work-exp.v3 payload（默认锁定原 shieldComp，仅显式解锁 allow_shield_change=True 允许修改）。"""
    shield_hit, shield_val = _pick(patch, "shieldComp", "hide_resume")
    if shield_hit and not allow_shield_change:
        return None, ["禁止未解锁修改 shieldComp（屏蔽公司隐私开关）；须用户在审阅页手动解锁后显式传 allow_shield_change=True"]

    errors: list[str] = []
    base = baseline_we or {}
    cities, industries, jobs = dicts.get("cities", {}), dicts.get("industries", {}), dicts.get("jobs", {})
    base_wt = _parse_work_type(base.get("workType")) if base.get("workType") is not None else None
    body: dict[str, Any] = {
        "encryResId": res_id,
        "compName": str(base.get("compName") or ""),
        "title": str(base.get("title") or ""),
        "dept": str(base.get("dept") or ""),
        "dq": str(base.get("dqCode") or ""),
        "industry": str(base.get("industryCode") or ""),
        "jobtitle": str(base.get("jobtitleCode") or base.get("jobTitleCode") or ""),
        "duty": str(base.get("duty") or ""),
        "startDate": str(base.get("start") or ""),
        "endDate": str(base.get("end") or ""),
        "workType": base_wt,
        "shieldComp": bool(base.get("shieldComp", False)),
        "report2": str(base.get("report") or ""),
        "subordinate": str(base["subordinate"]) if base.get("subordinate") not in (None, "") else "",
        "salmonths": str(base["salaryMonths"]) if base.get("salaryMonths") not in (None, "") else "",
    }
    if base.get("id"):
        body["id"] = base["id"]
    if shield_hit and allow_shield_change:
        parsed_shield = _parse_bool_flag(shield_val)
        if parsed_shield is None:
            errors.append(f"无效屏蔽公司开关 shieldComp: {shield_val!r}（仅支持 是/否/True/False）")
        else:
            body["shieldComp"] = parsed_shield

    for p_keys, b_key, max_len in (
        (("compName", "company"), "compName", 100),
        (("title", "position"), "title", 100),
        (("dept", "department"), "dept", 100),
        (("report2", "report_to"), "report2", 50),
    ):
        hit, val = _pick(patch, *p_keys)
        if hit:
            body[b_key] = str(val or "").strip()[:max_len]

    for p_keys, b_key, resolver, label in (
        (("dq", "work_city", "location"), "dq", lambda v: _resolve_city(v, cities), "工作城市"),
        (("industry",), "industry", lambda v: _resolve_industry(v, industries), "所属行业"),
        (("jobtitle", "job_category"), "jobtitle", lambda v: _resolve_job(v, jobs), "7位职位类别"),
    ):
        hit, val = _pick(patch, *p_keys)
        if hit:
            code = resolver(val)
            if not code:
                errors.append(f"{label}未命中猎聘字典: {val!r}")
            else:
                body[b_key] = code

    hit, val = _pick(patch, "duty", "responsibilities", "description")
    if hit:
        body["duty"] = str(val or "").strip()

    hit, val = _pick(patch, "startDate", "start_date")
    if hit:
        ym = norm_ym(val)
        if not ym or ym == "999999":
            errors.append("工作开始时间无效")
        else:
            body["startDate"] = ym

    hit, val = _pick(patch, "endDate", "end_date")
    if hit:
        ym = norm_ym(val)
        if not ym:
            errors.append("工作结束时间无效（须显式传入 YYYY-MM 或 '至今'）")
        else:
            body["endDate"] = ym

    hit, val = _pick(patch, "workType", "is_internship")
    if hit:
        parsed_wt = _parse_work_type(val)
        if parsed_wt is None:
            errors.append(f"无效工作类型 workType: {val!r}（仅支持全职/1 或 实习/2）")
        else:
            body["workType"] = parsed_wt

    hit, val = _pick(patch, "subordinate", "team_size")
    if hit:
        body["subordinate"] = re.sub(r"\D", "", str(val or ""))[:10]

    hit, val = _pick(patch, "salmonths", "salary_months")
    if hit:
        if str(val or "").strip() == "":
            body["salmonths"] = ""
        else:
            m_val = normalize_months(val)
            if m_val is None:
                errors.append(f"无效薪资月数: {val!r}（须为 1~36 整数）")
            else:
                body["salmonths"] = str(m_val)

    # 最终态统一必填与长度校验（避免新增漏传 duty / endDate / workType）
    duty_len = len(body["duty"])
    if duty_len < 10 or duty_len > 1000:
        errors.append(f"工作职责长度须在 10~1000 字（当前 {duty_len} 字），请用户补充或精简，禁止自动凑字数")

    _require_fields(
        body,
        (
            ("compName", "公司名称"),
            ("title", "职位名称"),
            ("startDate", "开始时间"),
            ("endDate", "结束时间"),
            ("workType", "工作类型"),
            ("dq", "工作城市"),
            ("industry", "所属行业"),
            ("jobtitle", "职位类别"),
        ),
        errors,
    )
    return (None, errors) if errors else (body, [])


def build_project_exp_payload(
    res_id: str,
    baseline_pe: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 save-project-exp payload（支持单点时间 endDate=startDate 与 999999 至今）。"""
    errors: list[str] = []
    base = baseline_pe or {}
    body: dict[str, Any] = {
        "encryResId": res_id,
        "name": str(base.get("projectName") or ""),
        "compName": str(base.get("compName") or ""),
        "title": str(base.get("title") or ""),
        "startDate": str(base.get("start") or ""),
        "endDate": str(base.get("end") or ""),
        "desc": str(base.get("descr") or ""),
        "duty": str(base.get("duty") or ""),
        "achievement": str(base.get("achievement") or ""),
    }
    if base.get("id"):
        body["id"] = base["id"]

    for p_keys, b_key in ((("name", "project_name"), "name"), (("compName", "company"), "compName"), (("title", "role"), "title")):
        hit, val = _pick(patch, *p_keys)
        if hit:
            body[b_key] = str(val or "").strip()[:100]

    hit, val = _pick(patch, "startDate", "start_date")
    if hit:
        ym = norm_ym(val)
        if not ym or ym == "999999":
            errors.append("项目开始时间无效")
        else:
            body["startDate"] = ym

    hit, val = _pick(patch, "endDate", "end_date")
    if hit:
        raw_end = str(val or "").strip()
        if not raw_end:
            body["endDate"] = body["startDate"]
        else:
            ym = norm_ym(raw_end)
            if not ym:
                errors.append("项目结束时间无效")
            else:
                body["endDate"] = ym
    if not body["endDate"] and body["startDate"]:
        body["endDate"] = body["startDate"]

    for p_keys, b_key, label, min_len in (
        (("desc", "description"), "desc", "项目描述", 0),
        (("duty", "responsibilities"), "duty", "项目职责", 10),
        (("achievement", "achievements"), "achievement", "项目业绩", 0),
    ):
        hit, val = _pick(patch, *p_keys)
        if hit:
            body[b_key] = str(val or "").strip()
        txt = body[b_key]
        if txt and min_len and len(txt) < min_len:
            errors.append(f"{label}非空时须 ≥{min_len} 字（当前 {len(txt)} 字）")
        elif len(txt) > 1000:
            errors.append(f"{label}不能超过 1000 字（当前 {len(txt)} 字）")

    _require_fields(body, (("name", "项目名称"), ("startDate", "项目开始时间"), ("endDate", "项目结束时间")), errors)
    return (None, errors) if errors else (body, [])


def build_edu_exp_payload(
    res_id: str,
    baseline_ed: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 save-edu-exp.v2 payload（官方学历码 010博士/030硕士/040本科/050大专，禁止缺省伪造统招）。"""
    errors: list[str] = []
    base = baseline_ed or {}
    base_tz = _parse_tz(base.get("tz")) if base.get("tz") not in (None, "") else None
    body: dict[str, Any] = {
        "encryResId": res_id,
        "school": str(base.get("school") or ""),
        "degree": str(base.get("degree") or ""),
        "special": str(base.get("special") or ""),
        "tz": base_tz or "",
        "startDate": str(base.get("start") or ""),
        "endDate": str(base.get("end") or ""),
        "experience": str(base.get("experience") or ""),
    }
    if base.get("id"):
        body["id"] = base["id"]

    hit, val = _pick(patch, "school", "institution")
    if hit:
        body["school"] = str(val or "").strip()[:100]
    hit, val = _pick(patch, "special", "major")
    if hit:
        body["special"] = str(val or "").strip()[:100]
    if "degree" in patch:
        raw_deg = str(patch["degree"] or "").strip()
        code = raw_deg if raw_deg in set(DEGREE_MAP.values()) else DEGREE_MAP.get(raw_deg)
        if not code:
            code = next((v for k, v in DEGREE_MAP.items() if k in raw_deg), None)
        if not code:
            errors.append(f"学历未命中猎聘码表: {raw_deg!r}")
        else:
            body["degree"] = code
    hit, val = _pick(patch, "tz", "is_tongzhao", "full_time")
    if hit:
        parsed_tz = _parse_tz(val)
        if parsed_tz is None:
            errors.append(f"无效统招/全日制标识 tz: {val!r}（仅支持 统招/全日制/1 或 非统招/0）")
        else:
            body["tz"] = parsed_tz
    hit, val = _pick(patch, "startDate", "start_date")
    if hit:
        ym = norm_ym(val)
        if not ym or ym == "999999":
            errors.append("入学时间无效")
        else:
            body["startDate"] = ym
    hit, val = _pick(patch, "endDate", "end_date")
    if hit:
        ym = norm_ym(val)
        if not ym:
            errors.append("毕业时间无效")
        else:
            body["endDate"] = ym
    hit, val = _pick(patch, "experience", "campus_experience", "description")
    if hit:
        body["experience"] = str(val or "").strip()
    if body["experience"] and (len(body["experience"]) < 10 or len(body["experience"]) > 300):
        errors.append(f"在校经历非空时须在 10~300 字（当前 {len(body['experience'])} 字），禁止自动凑字数")

    _require_fields(
        body,
        (("school", "学校"), ("degree", "学历"), ("tz", "是否统招/全日制"), ("startDate", "入学时间"), ("endDate", "毕业时间")),
        errors,
    )
    return (None, errors) if errors else (body, [])

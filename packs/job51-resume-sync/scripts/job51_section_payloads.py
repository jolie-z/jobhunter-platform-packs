#!/usr/bin/env python3
"""前程无忧 51job 在线简历回传 · 多段经历模块（工作/项目/教育）底稿 Merge 安全构造器。

全部输出直接对接页面内 vm.$api.resumeApi（add/edit 方法），严禁包含任何删除方法名。
"""
from __future__ import annotations

import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from job51_codes import DEGREE_MAP, WORK_TYPE_MAP  # noqa: E402
from job51_common import (  # noqa: E402
    apply_date_range,
    init_entry_body,
    parse_bool_flag,
    pick,
    prepare_baseline,
    require_fields,
    resolve_dict_code,
    set_short_text,
    str_or_empty,
)


def _normalize_work_skills(raw_skills: Any, errors: list[str]) -> list[dict[str, Any]]:
    if not isinstance(raw_skills, list):
        errors.append("工作经历相关技能 skills 须为列表")
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_skills:
        if isinstance(item, str):
            name = item.strip()
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append({"skill": name, "value": name, "isCustomize": True, "skillCode": "", "direction": "", "directionCode": ""})
        elif isinstance(item, dict):
            name = str_or_empty(item.get("skill") or item.get("value") or item.get("name")).strip()
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append({
                "skill": name,
                "value": name,
                "isCustomize": bool(item.get("isCustomize", True)),
                "skillCode": str_or_empty(item.get("skillCode")).strip(),
                "direction": str_or_empty(item.get("direction")).strip(),
                "directionCode": str_or_empty(item.get("directionCode")).strip(),
            })
        else:
            errors.append(f"无效技能项: {item!r}")
    if len(out) > 10:
        errors.append(f"工作经历相关技能超过 51job 上限 10 个（当前 {len(out)} 个），请精简")
    return out


def build_work_exp_payload(
    baseline_we: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 works 节点 addWorkExpList / editWorkExp 载荷（isEnglish=False，endTime 至今传 None）。"""
    if not isinstance(patch, dict):
        return None, ["工作经历 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_we, "工作经历", errors)
    if not ok:
        return None, errors

    is_new = baseline_we is None
    body = init_entry_body(base, is_new=is_new)
    body["isEnglish"] = False

    hit, val = pick(patch, "companyName", "company")
    if hit:
        set_short_text(body, "companyName", val, "公司名称", 100, errors)

    hit, val = pick(patch, "position", "title", "jobTitle")
    if hit:
        set_short_text(body, "position", val, "职位名称", 100, errors)

    hit, val = pick(patch, "workFunction", "job_category")
    if hit:
        code = resolve_dict_code(val, dicts.get("jobs", {}))
        if not code:
            errors.append(f"职位类别未命中 51job 职能字典: {val!r}（请降级页面职位弹窗搜索点选）")
        else:
            body["workFunction"] = code

    hit, val = pick(patch, "workIndustry", "industry")
    if hit:
        if str_or_empty(val).strip() == "":
            body["workIndustry"] = ""
            body["workIndustryNew"] = ""
        else:
            code = resolve_dict_code(val, dicts.get("industries", {}))
            if not code:
                errors.append(f"所属行业未命中 51job 行业字典: {val!r}")
            else:
                body["workIndustry"] = code
                body["workIndustryNew"] = ""

    hit, val = pick(patch, "companySize", "company_size")
    if hit:
        if str_or_empty(val).strip() == "":
            body["companySize"] = ""
        else:
            code = resolve_dict_code(val, dicts.get("company_sizes", {}))
            if not code:
                errors.append(f"公司规模未命中 51job 字典: {val!r}")
            else:
                body["companySize"] = code

    hit, val = pick(patch, "companyType", "company_type")
    if hit:
        if str_or_empty(val).strip() == "":
            body["companyType"] = ""
        else:
            code = resolve_dict_code(val, dicts.get("company_types", {}))
            if not code:
                errors.append(f"公司性质未命中 51job 字典: {val!r}")
            else:
                body["companyType"] = code

    hit_wt, val_wt = pick(patch, "workType", "seekType")
    hit_intern, val_intern = pick(patch, "is_internship")
    if hit_wt:
        raw_wt = str_or_empty(val_wt).strip()
        code = raw_wt if raw_wt in ("0", "1", "2") else WORK_TYPE_MAP.get(raw_wt)
        if not code:
            errors.append(f"无效工作类型 workType: {raw_wt!r}（仅支持 全职/0、兼职/1、实习/2）")
        else:
            body["workType"] = code
    elif hit_intern:
        parsed_in = parse_bool_flag(val_intern)
        if parsed_in is None:
            errors.append(f"无效实习标识 is_internship: {val_intern!r}")
        else:
            body["workType"] = "2" if parsed_in else "0"

    apply_date_range(
        body, patch,
        is_new=is_new,
        allow_present_end=True,
        start_label="入职时间",
        end_label="离职时间",
        errors=errors,
    )

    hit, val = pick(patch, "workDescription", "description", "responsibilities")
    if hit:
        body["workDescription"] = str_or_empty(val).strip()

    hit, val = pick(patch, "workVocationalSkills", "skills")
    if hit:
        body["workVocationalSkills"] = _normalize_work_skills(val, errors)

    desc = str_or_empty(body.get("workDescription"))
    if not desc:
        errors.append("缺少必填字段 workDescription（工作描述）")
    elif len(desc) > 2000:
        errors.append(f"工作描述超过 51job 2000 字上限（当前 {len(desc)} 字），请精简后再提交")

    require_fields(
        body,
        (("companyName", "公司名称"), ("position", "职位名称"), ("workFunction", "职位类别"), ("startTime", "入职时间"), ("workType", "工作类型")),
        errors,
    )
    if "endTime" not in body:
        errors.append("缺少必填字段 endTime（离职时间，在职请传 '至今'）")
    if base_id is not None:
        body["id"] = base_id
    return (None, errors) if errors else (body, [])


def build_project_exp_payload(
    baseline_pe: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 projects 节点 getProjectAdd / getProjectEdit 载荷（单栏 describe ≤2000 字）。"""
    if not isinstance(patch, dict):
        return None, ["项目经历 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_pe, "项目经历", errors)
    if not ok:
        return None, errors

    is_new = baseline_pe is None
    body = init_entry_body(base, is_new=is_new)
    body["isEnglish"] = False

    hit, val = pick(patch, "projectName", "project_name", "name")
    if hit:
        set_short_text(body, "projectName", val, "项目名称", 100, errors)

    hit, val = pick(patch, "companyName", "company")
    if hit:
        clean_comp = str_or_empty(val).strip()
        if clean_comp in ("", "无"):
            body["companyName"] = None
        elif len(clean_comp) > 100:
            errors.append(f"所属公司超过 100 字上限（当前 {len(clean_comp)} 字）")
        else:
            body["companyName"] = clean_comp

    apply_date_range(
        body, patch,
        is_new=is_new,
        allow_present_end=True,
        start_label="项目开始时间",
        end_label="项目结束时间",
        errors=errors,
    )

    hit, val = pick(patch, "describe", "description", "desc")
    if hit:
        body["describe"] = str_or_empty(val).strip()

    desc = str_or_empty(body.get("describe"))
    if not desc:
        errors.append("缺少必填字段 describe（项目描述）")
    elif len(desc) > 2000:
        errors.append(f"项目描述超过 51job 2000 字上限（当前 {len(desc)} 字），请精简后再提交")

    require_fields(body, (("projectName", "项目名称"), ("startTime", "项目开始时间")), errors)
    if "endTime" not in body:
        errors.append("缺少必填字段 endTime（项目结束时间，进行中请传 '至今'）")
    if base_id is not None:
        body["id"] = base_id
    return (None, errors) if errors else (body, [])


def build_edu_exp_payload(
    baseline_ed: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 educations 节点 addEducation / editEducation 载荷（官方学历码 1/2/4/5/6/7/8）。"""
    if not isinstance(patch, dict):
        return None, ["教育经历 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_ed, "教育经历", errors)
    if not ok:
        return None, errors

    is_new = baseline_ed is None
    body = init_entry_body(base, is_new=is_new)
    body["isEnglish"] = False

    hit, val = pick(patch, "schoolName", "school", "institution")
    if hit:
        set_short_text(body, "schoolName", val, "学校名称", 100, errors)

    hit, val = pick(patch, "majorDescribe", "major", "majorName")
    if hit:
        set_short_text(body, "majorDescribe", val, "所学专业", 100, errors)

    hit, val = pick(patch, "majorCode", "major_code")
    if hit:
        body["major"] = str_or_empty(val).strip()

    explicit_mba_degree = False
    hit_deg, val_deg = pick(patch, "degree")
    if hit_deg:
        raw_deg = str_or_empty(val_deg).strip()
        if raw_deg.upper() in ("MBA", "EMBA", "MBA/EMBA"):
            body["degree"] = "7"
            body["isMba"] = True
            explicit_mba_degree = True
        else:
            code = raw_deg if raw_deg in set(DEGREE_MAP.values()) else DEGREE_MAP.get(raw_deg)
            if not code:
                errors.append(f"学历未命中 51job 官方码表(1/2/4/5/6/7/8): {raw_deg!r}")
            else:
                body["degree"] = code
                body["isMba"] = False

    hit, val = pick(patch, "isFullTime", "is_tongzhao", "full_time")
    if hit:
        parsed = parse_bool_flag(val)
        if parsed is None:
            errors.append(f"无效全日制开关 isFullTime: {val!r}")
        else:
            body["isFullTime"] = parsed

    hit, val = pick(patch, "isOverseas", "overseas_experience")
    if hit:
        parsed = parse_bool_flag(val)
        if parsed is None:
            errors.append(f"无效海外经历开关 isOverseas: {val!r}")
        else:
            body["isOverseas"] = parsed

    hit_mba, val_mba = pick(patch, "isMba", "is_mba")
    if hit_mba:
        parsed = parse_bool_flag(val_mba)
        if parsed is None:
            errors.append(f"无效 MBA 开关 isMba: {val_mba!r}")
        elif explicit_mba_degree and parsed is False:
            errors.append("学历 degree 指定为 MBA/EMBA 与 isMba=False 冲突")
        else:
            body["isMba"] = parsed

    if body.get("isMba") is True and body.get("degree") and body.get("degree") != "7":
        errors.append(f"isMba=True 与学历码 {body['degree']!r} 冲突（仅硕士/MBA degree='7' 允许 isMba=True）")

    apply_date_range(
        body, patch,
        is_new=is_new,
        allow_present_end=False,
        start_label="入学时间",
        end_label="毕业时间",
        errors=errors,
    )

    hit, val = pick(patch, "describe", "description")
    if hit:
        desc = str_or_empty(val).strip()
        if len(desc) > 1000:
            errors.append(f"专业描述超过 1000 字上限（当前 {len(desc)} 字）")
        else:
            body["describe"] = desc

    require_fields(
        body,
        (("schoolName", "学校名称"), ("degree", "学历"), ("startTime", "入学时间"), ("endTime", "毕业时间")),
        errors,
    )
    if "isFullTime" not in body or not isinstance(body["isFullTime"], bool):
        errors.append("缺少必填字段 isFullTime（是否全日制，须显式指定）")
    if "isOverseas" not in body or not isinstance(body["isOverseas"], bool):
        errors.append("缺少必填字段 isOverseas（是否海外学习经历，须显式指定）")
    if base_id is not None:
        body["id"] = base_id
    return (None, errors) if errors else (body, [])

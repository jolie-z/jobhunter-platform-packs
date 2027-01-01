#!/usr/bin/env python3
"""牛客（知页）在线简历回传 · 多段经历与记录模块 Payload 构造器。

覆盖 8 个模块：work / project / edu / eduExperience / certificate / award / competition / paper。
绝不包含任何删除接口调用。
"""
from __future__ import annotations

import copy
import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from nowcoder_codes import (  # noqa: E402
    ADMISSION_WAY_ID_TO_NAME,
    ADMISSION_WAY_MAP,
    DEGREE_ID_TO_NAME,
    DEGREE_MAP,
    SCHOOL_LEVEL_ID_TO_NAME,
    SCHOOL_LEVEL_MAP,
    WORK_TYPE_MAP,
    format_rich_text_html,
    to_ms_timestamp,
)
from nowcoder_common import (  # noqa: E402
    apply_date_range,
    apply_rich_desc,
    parse_int_strict,
    pick,
    prepare_baseline,
    require_non_empty,
    set_short_text,
    str_or_empty,
)

SIMPLE_RECORD_MODULES: frozenset[str] = frozenset({"certificate", "award", "competition", "paper"})


def merge_project_3_to_1(
    description: str = "",
    responsibilities: str = "",
    achievement: str = "",
    *,
    max_len: int = 9999,
) -> dict[str, Any]:
    """将大表单 3 栏项目经历确定性拼合为牛客单栏文本（绝不静默截断，超限时打标记）。"""
    parts = [
        ("项目背景", str_or_empty(description).strip()),
        ("个人职责", str_or_empty(responsibilities).strip()),
        ("核心业绩", str_or_empty(achievement).strip()),
    ]
    non_empty = [(lbl, txt) for lbl, txt in parts if txt]
    if not non_empty:
        return {"text": "", "merged": False, "length": 0, "exceeds_limit": False, "transform_hints": []}
    if len(non_empty) == 1:
        text = non_empty[0][1]
        merged = False
    else:
        text = "\n".join(f"【{lbl}】{txt}" for lbl, txt in non_empty)
        merged = True
    exceeds = bool(max_len > 0 and len(text) > max_len)
    hints = ["3→1 拼合预览"] if merged else []
    if exceeds:
        hints.append(f"超过 {max_len} 字上限，请精简")
    return {
        "text": text,
        "merged": merged,
        "length": len(text),
        "exceeds_limit": exceeds,
        "transform_hints": hints,
    }


def build_work_exp_payload(
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造工作经历（work）新增/更新载荷（typeId: 1实习/2全职/3兼职；至今 endTime=-1）。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    is_new = baseline is None
    base, _, ok = prepare_baseline(baseline, "工作经历", errors)
    if not ok:
        return None, errors
    body = {
        "id": -1,
        "boolContentRtf": 1,
        "companyCityName": "",
        "department": "",
        "subordinateNumber": None,
        "companyName": "",
        "positionName": "",
        "typeId": 2,
        "desc": "",
    } if is_new else base

    for patch_keys, field_key, label, max_len in (
        (("companyName", "company"), "companyName", "公司名称", 200),
        (("positionName", "position", "title"), "positionName", "职位名称", 200),
        (("companyCityName", "city"), "companyCityName", "所在城市", 60),
        (("department",), "department", "所在部门", 100),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            set_short_text(body, field_key, val, label, max_len, errors)

    found_type, val_type = pick(patch, "typeId", "work_type", "is_internship")
    if found_type:
        parsed_wt = parse_int_strict(val_type, min_value=1)
        if "is_internship" in patch and "typeId" not in patch and "work_type" not in patch:
            if isinstance(val_type, bool):
                body["typeId"] = 1 if val_type else 2
            else:
                errors.append(f"is_internship 须为布尔值: {val_type!r}")
        elif parsed_wt in (1, 2, 3):
            body["typeId"] = parsed_wt
        elif str_or_empty(val_type).strip() in WORK_TYPE_MAP:
            body["typeId"] = WORK_TYPE_MAP[str(val_type).strip()]
        else:
            errors.append(f"未知工作类型: {val_type!r}（仅支持 1实习/2全职/3兼职）")

    found_sub, val_sub = pick(patch, "subordinateNumber", "subordinates")
    if found_sub:
        if val_sub in (None, ""):
            body["subordinateNumber"] = None
        else:
            parsed_sub = parse_int_strict(val_sub, min_value=0)
            if parsed_sub is None:
                errors.append(f"下属人数须为非负整数: {val_sub!r}")
            else:
                body["subordinateNumber"] = parsed_sub

    apply_date_range(
        body, patch, allow_present_end=True,
        start_label="入职时间", end_label="离职时间", errors=errors,
    )
    apply_rich_desc(body, patch, ("desc", "description", "highlights"), "工作内容", errors, required=True)
    require_non_empty(body, (("companyName", "公司名称"), ("positionName", "职位名称")), errors)
    return (None, errors) if errors else (body, [])


def build_project_exp_payload(
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造项目经历（project）新增/更新载荷（单栏 desc；至今 endTime=-1）。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    is_new = baseline is None
    base, _, ok = prepare_baseline(baseline, "项目经历", errors)
    if not ok:
        return None, errors
    body = {"id": -1, "boolContentRtf": 1, "title": "", "projectRole": "", "desc": ""} if is_new else base

    for patch_keys, field_key, label, max_len in (
        (("title", "name", "project_name"), "title", "项目名称", 200),
        (("projectRole", "role"), "projectRole", "担任角色", 100),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            set_short_text(body, field_key, val, label, max_len, errors)

    apply_date_range(
        body, patch, allow_present_end=True,
        start_label="项目开始时间", end_label="项目结束时间", errors=errors,
    )
    has_split = any(k in patch for k in ("responsibilities", "achievement"))
    if has_split and "desc" in patch:
        errors.append("不可同时传入单栏 desc 与拆分栏 responsibilities/achievement，请二选一")
    elif has_split:
        merged = merge_project_3_to_1(
            str_or_empty(patch.get("description")),
            str_or_empty(patch.get("responsibilities")),
            str_or_empty(patch.get("achievement")),
            max_len=9999,
        )
        effective_patch = {**patch, "desc": merged["text"]}
        apply_rich_desc(body, effective_patch, ("desc",), "项目描述", errors, required=True)
    else:
        apply_rich_desc(body, patch, ("desc", "description"), "项目描述", errors, required=True)
    require_non_empty(body, (("title", "项目名称"),), errors)
    return (None, errors) if errors else (body, [])


def build_edu_exp_payload(
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造教育背景（edu）新增/更新载荷，校验官方 degreeId/schoolLevel/admissionWay。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    is_new = baseline is None
    base, _, ok = prepare_baseline(baseline, "教育背景", errors)
    if not ok:
        return None, errors
    body = {
        "id": -1,
        "status": 1,
        "canHide": 0,
        "schoolId": 0,
        "schoolName": "",
        "schoolLevel": {"schoolLevelId": "", "schoolLevelName": ""},
        "collegeName": "",
        "majorName": "",
        "degreeId": "",
        "degreeName": "",
        "gpa": "",
        "studentRank": "",
        "courseList": [],
        "doubleDegree": {"collegeName": "", "collegeId": 0, "majorName": ""},
        "paper": {"id": 0, "title": "", "boolContentRtf": 1, "desc": ""},
        "desc": "",
        "boolContentRtf": 1,
        "schoolAdmissionWayId": "",
    } if is_new else base

    for patch_keys, field_key, label, max_len in (
        (("schoolName", "school"), "schoolName", "学校名称", 100),
        (("collegeName", "college"), "collegeName", "学院名称", 100),
        (("majorName", "major"), "majorName", "专业名称", 100),
        (("gpa",), "gpa", "GPA", 40),
        (("studentRank", "rank"), "studentRank", "成绩排名", 40),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            set_short_text(body, field_key, val, label, max_len, errors)

    found_deg, val_deg = pick(patch, "degreeId", "degree")
    if found_deg:
        parsed_deg = parse_int_strict(val_deg, min_value=1)
        if parsed_deg is not None and parsed_deg in DEGREE_ID_TO_NAME:
            body["degreeId"] = parsed_deg
            body["degreeName"] = DEGREE_ID_TO_NAME[parsed_deg]
        else:
            hit = DEGREE_MAP.get(str_or_empty(val_deg).strip())
            if hit is None:
                errors.append(f"未知学历: {val_deg!r}")
            else:
                body["degreeId"], body["degreeName"] = hit

    found_lvl, val_lvl = pick(patch, "schoolLevel", "school_level")
    if found_lvl:
        if isinstance(val_lvl, dict):
            sid = parse_int_strict(val_lvl.get("schoolLevelId"), min_value=1)
            if sid is not None and sid in SCHOOL_LEVEL_ID_TO_NAME:
                body["schoolLevel"] = {"schoolLevelId": sid, "schoolLevelName": SCHOOL_LEVEL_ID_TO_NAME[sid]}
            else:
                errors.append(f"未知院校层次: {val_lvl!r}")
        else:
            parsed_lvl = parse_int_strict(val_lvl, min_value=1)
            if parsed_lvl is not None and parsed_lvl in SCHOOL_LEVEL_ID_TO_NAME:
                body["schoolLevel"] = {"schoolLevelId": parsed_lvl, "schoolLevelName": SCHOOL_LEVEL_ID_TO_NAME[parsed_lvl]}
            else:
                hit = SCHOOL_LEVEL_MAP.get(str_or_empty(val_lvl).strip().lower())
                if hit is None:
                    errors.append(f"未知院校层次: {val_lvl!r}")
                else:
                    body["schoolLevel"] = {"schoolLevelId": hit[0], "schoolLevelName": hit[1]}

    found_way, val_way = pick(patch, "schoolAdmissionWayId", "admission_way")
    if found_way:
        if val_way in (None, ""):
            body["schoolAdmissionWayId"] = ""
            body["schoolAdmissionWayName"] = ""
        else:
            parsed_way = parse_int_strict(val_way, min_value=1)
            if parsed_way is not None and parsed_way in ADMISSION_WAY_ID_TO_NAME:
                body["schoolAdmissionWayId"] = parsed_way
                body["schoolAdmissionWayName"] = ADMISSION_WAY_ID_TO_NAME[parsed_way]
            else:
                hit = ADMISSION_WAY_MAP.get(str_or_empty(val_way).strip())
                if hit is None:
                    errors.append(f"未知学历性质: {val_way!r}")
                else:
                    body["schoolAdmissionWayId"] = hit[0]
                    body["schoolAdmissionWayName"] = hit[1]

    found_courses, val_courses = pick(patch, "courseList", "courses")
    if found_courses:
        if not isinstance(val_courses, list):
            errors.append("courseList 必须为字符串列表")
        else:
            cleaned_courses: list[str] = []
            for idx, item in enumerate(val_courses):
                if not isinstance(item, str) or not item.strip():
                    errors.append(f"courseList 第 {idx + 1} 项须为非空字符串")
                else:
                    cleaned_courses.append(item.strip())
            body["courseList"] = cleaned_courses

    found_dd, val_dd = pick(patch, "doubleDegree", "double_degree")
    if found_dd:
        if not isinstance(val_dd, dict):
            errors.append("doubleDegree 必须为字典对象")
        else:
            merged_dd = copy.deepcopy(body["doubleDegree"]) if isinstance(body.get("doubleDegree"), dict) else {}
            merged_dd.setdefault("collegeName", "")
            merged_dd.setdefault("collegeId", 0)
            merged_dd.setdefault("majorName", "")
            if "collegeId" in val_dd:
                cid = parse_int_strict(val_dd["collegeId"], min_value=0)
                if cid is None:
                    errors.append("doubleDegree.collegeId 须为非负整数")
                else:
                    merged_dd["collegeId"] = cid
            for fk in ("collegeName", "majorName"):
                if fk in val_dd:
                    if not isinstance(val_dd[fk], str):
                        errors.append(f"doubleDegree.{fk} 须为字符串")
                    else:
                        merged_dd[fk] = val_dd[fk].strip()
            body["doubleDegree"] = merged_dd

    found_paper, val_paper = pick(patch, "paper", "thesis")
    if found_paper:
        if not isinstance(val_paper, dict):
            errors.append("paper 必须为字典对象")
        else:
            merged_p = copy.deepcopy(body["paper"]) if isinstance(body.get("paper"), dict) else {}
            merged_p.setdefault("id", 0)
            merged_p.setdefault("title", "")
            merged_p["boolContentRtf"] = 1
            merged_p.setdefault("desc", "")
            if "id" in val_paper:
                pid = parse_int_strict(val_paper["id"], min_value=0)
                if pid is None:
                    errors.append("paper.id 须为非负整数")
                else:
                    merged_p["id"] = pid
            if "title" in val_paper:
                if not isinstance(val_paper["title"], str):
                    errors.append("paper.title 须为字符串")
                else:
                    merged_p["title"] = val_paper["title"].strip()
            if "desc" in val_paper:
                p_html, p_err = format_rich_text_html(val_paper["desc"], max_plain_len=9999)
                if p_err:
                    errors.append(f"毕业论文{p_err}")
                else:
                    merged_p["desc"] = p_html or ""
            body["paper"] = merged_p

    apply_date_range(
        body, patch, allow_present_end=False,
        start_label="入学时间", end_label="毕业时间", errors=errors,
    )
    apply_rich_desc(body, patch, ("desc", "description"), "教育描述", errors, required=False)
    require_non_empty(body, (("schoolName", "学校名称"), ("degreeId", "学历")), errors)
    return (None, errors) if errors else (body, [])


def build_edu_experience_payload(
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造在校经历（eduExperience，默认 typeId=5 社团组织）新增/更新载荷。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    is_new = baseline is None
    base, _, ok = prepare_baseline(baseline, "在校经历", errors)
    if not ok:
        return None, errors
    body = {
        "id": -1,
        "typeId": 5,
        "title": "",
        "position": "",
        "desc": "",
        "boolContentRtf": 1,
    } if is_new else base

    for patch_keys, field_key, label, max_len in (
        (("title", "organization", "name"), "title", "社团/组织名称", 400),
        (("position", "role"), "position", "职务名称", 400),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            set_short_text(body, field_key, val, label, max_len, errors)

    apply_date_range(
        body, patch, allow_present_end=True,
        start_label="开始时间", end_label="结束时间", errors=errors,
    )
    apply_rich_desc(body, patch, ("desc", "description"), "在校经历描述", errors, required=True)
    require_non_empty(body, (("title", "社团/组织名称"), ("position", "职务名称")), errors)
    return (None, errors) if errors else (body, [])


def build_simple_record_payload(
    module_type: str,
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造资格证书/获奖/竞赛/论文（certificate/award/competition/paper）新增/更新载荷。"""
    if module_type not in SIMPLE_RECORD_MODULES:
        return None, [f"不支持的记录模块类型: {module_type!r}"]
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    errors: list[str] = []
    is_new = baseline is None
    base, _, ok = prepare_baseline(baseline, module_type, errors)
    if not ok:
        return None, errors
    body = {"id": -1, "title": "", "desc": "", "boolContentRtf": 1} if is_new else base

    found_t, val_t = pick(patch, "title", "name")
    if found_t:
        set_short_text(body, "title", val_t, "标题/名称", 400, errors)

    found_s, val_s = pick(patch, "startTime", "date", "time", "start_date")
    if found_s:
        ts = to_ms_timestamp(val_s, allow_present=False)
        if ts is None:
            errors.append(f"时间格式无法解析: {val_s!r}")
        else:
            body["startTime"] = ts
    elif is_new and module_type in ("competition", "award") and body.get("startTime") is None:
        errors.append(f"{module_type} 缺少必填时间字段 startTime")

    apply_rich_desc(body, patch, ("desc", "description"), "详细内容", errors, required=(module_type == "paper"))
    require_non_empty(body, (("title", "标题/名称"),), errors)
    return (None, errors) if errors else (body, [])

#!/usr/bin/env python3
"""智联招聘在线简历回传 · 多段经历模块（工作/教育/项目/培训）底稿 Merge 安全构造器。

全部输出直接对接页面内 Vuex action: store.dispatch('resume/updateResumeAction', ...)。
多段不删铁律：仅构造新增（path=None）或匹配更新（保留原 path）载荷，绝不包含任何删段接口。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from zhilian_codes import (  # noqa: E402
    EDUCATION_MAP,
    EPOCH_PRESENT_FMT,
    lookup_code,
    norm_ym_ms_fmt,
    parse_salary_yuan,
)

WORK_PICK_KEYS: tuple[str, ...] = (
    "newCompanyId", "companyName", "wnewIndustry", "industrySerial",
    "jobTitle", "wnewJobSubType", "jobTypeSerial", "startDate", "endDate",
    "realSalary", "workdays", "dailyWage", "workDesc", "path",
    "skillTagStandard", "skillTagCustomized", "preferenceQuestionAndAnswer",
    "skillTags", "skillTagList", "skillTagsTranslation", "internshipWork",
)

EDU_PICK_KEYS: tuple[str, ...] = (
    "newEduMajorSmallType", "newEduSchoolId", "eduSchoolName",
    "eduStartDateFormat", "eduEndDateFormat", "eduBackground", "eduMajorV",
    "path", "eduFullTime", "eduOverseaseExperience", "degreeCertificate",
)

PROJECT_PICK_KEYS: tuple[str, ...] = (
    "affiliatedCompany", "path", "proExpDevTool", "proExpEndDate",
    "proExpEndDateFormat", "proExpHardwareEnv", "proExpIsCurrent",
    "proExpIsIt", "proExpPosition", "proExpProjectDesc",
    "proExpProjectDuty", "proExpProjectName", "proExpSoftwareEnv",
    "proExpStartDate", "proExpStartDateFormat",
)

TRAINING_PICK_KEYS: tuple[str, ...] = (
    "path", "trainAddress", "trainAgency", "trainCertificate",
    "trainCourse", "trainDesc", "trainEndDate", "trainEndDateFormat",
    "trainStartDate", "trainStartDateFormat",
)

_TRUE_WORDS = {"true", "1", "y", "yes", "是", "有", "统招", "全日制", "统招全日制", "实习", "实习经历"}
_FALSE_WORDS = {"false", "0", "2", "n", "no", "否", "无", "非统招", "非全日制", "全职", "非实习"}


def _str_or_empty(val: Any) -> str:
    return "" if val is None else str(val)


def _pick(patch: dict[str, Any], *keys: str) -> tuple[bool, Any]:
    for k in keys:
        if k in patch:
            return True, patch[k]
    return False, None


def _resolve_baseline_path(baseline: dict[str, Any] | None, label: str, errors: list[str]) -> str | None:
    """底稿非 None 时强制校验非空 path，防止残缺底稿被服务端静默当作新增产生重复条目。"""
    if baseline is None:
        return None
    if not isinstance(baseline, dict):
        errors.append(f"{label}底稿格式非法（须为对象或 None）")
        return None
    p = _str_or_empty(baseline.get("path")).strip()
    if not p:
        errors.append(f"{label}底稿缺少有效 path，禁止静默转为新增，请传入完整官网原条目")
        return None
    return p


def _set_short_text(body: dict[str, Any], key: str, val: Any, label: str, max_len: int, errors: list[str]) -> None:
    """校验短文本长度，超限报错而非静默截断。"""
    clean = _str_or_empty(val).strip()
    if len(clean) > max_len:
        errors.append(f"{label}超过 {max_len} 字上限（当前 {len(clean)} 字），请精简后再提交")
    else:
        body[key] = clean


def _require_fields(body: dict[str, Any], specs: tuple[tuple[str, str], ...], errors: list[str]) -> None:
    for key, label in specs:
        if body.get(key) in (None, ""):
            errors.append(f"缺少必填字段 {key}（{label}）")


def _parse_binary(val: Any, *, true_out: str, false_out: str, allow_int_two: bool = False) -> str | None:
    """严格解析二值开关，拒绝无关整数或未知文本。"""
    if isinstance(val, bool):
        return true_out if val else false_out
    if isinstance(val, int):
        if val == 1:
            return true_out
        if val == 0 or (allow_int_two and val == 2):
            return false_out
        return None
    if isinstance(val, str):
        key = val.strip().lower()
        if key in _TRUE_WORDS:
            return true_out
        if key in _FALSE_WORDS:
            return false_out
    return None


def _resolve_industry(raw: Any, industries: dict[str, str], *, allow_unlimited: bool = False) -> str | None:
    s = _str_or_empty(raw).strip()
    if not s:
        return None
    if s in ("-99", "不限"):
        return "-99" if allow_unlimited else None
    valid_codes = {v for v in industries.values() if v != "-99"}
    if s in valid_codes:
        return s
    hit = lookup_code(s, industries)
    if hit == "-99" and not allow_unlimited:
        return None
    return hit


def _resolve_job(raw: Any, jobs: dict[str, str]) -> str | None:
    s = _str_or_empty(raw).strip()
    if not s:
        return None
    if s in set(jobs.values()):
        return s
    return lookup_code(s, jobs)


def build_work_exp_payload(
    baseline_we: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 WorkExperience 节点 updateResumeAction values（底稿 Merge + 严控 3000 字上限）。"""
    errors: list[str] = []
    base = baseline_we or {}
    industries, jobs = dicts.get("industries", {}), dicts.get("jobs", {})

    body: dict[str, Any] = {k: base[k] for k in WORK_PICK_KEYS if k in base and base[k] is not None}
    body["path"] = _resolve_baseline_path(baseline_we, "工作经历", errors)
    if baseline_we is None:
        body.setdefault("newCompanyId", "")
        body.setdefault("industrySerial", "")
        body.setdefault("jobTypeSerial", "")
        body.setdefault("skillTagStandard", -1)
        body.setdefault("skillTagCustomized", -1)
        body.setdefault("preferenceQuestionAndAnswer", "[]")
        body.setdefault("skillTags", "[]")
        body.setdefault("skillTagList", [])
        body.setdefault("skillTagsTranslation", "")

    hit, val = _pick(patch, "companyName", "company")
    if hit:
        _set_short_text(body, "companyName", val, "公司名称", 100, errors)
        if baseline_we and body.get("companyName") != str(base.get("companyName") or "").strip():
            body["newCompanyId"] = ""

    hit, val = _pick(patch, "jobTitle", "position", "title")
    if hit:
        _set_short_text(body, "jobTitle", val, "职位名称", 100, errors)

    hit, val = _pick(patch, "wnewIndustry", "industry")
    if hit:
        code = _resolve_industry(val, industries, allow_unlimited=False)
        if not code:
            errors.append(f"所属行业未命中智联字典: {val!r}")
        else:
            body["wnewIndustry"] = code

    hit, val = _pick(patch, "wnewJobSubType", "job_category")
    if hit:
        code = _resolve_job(val, jobs)
        if not code:
            errors.append(f"职位类别未命中智联字典: {val!r}（请降级页面职位弹窗搜索点选）")
        else:
            body["wnewJobSubType"] = code

    hit, val = _pick(patch, "startDate", "start_date")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed or parsed[2]:
            errors.append("入职时间无效（不能为至今或非法日期）")
        else:
            body["startDate"] = parsed[0]

    hit, val = _pick(patch, "endDate", "end_date")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed:
            errors.append("离职时间无效（须显式传入 YYYY-MM 或 '至今'）")
        else:
            body["endDate"] = 0 if parsed[2] else parsed[0]

    hit, val = _pick(patch, "realSalary", "salary_month")
    if hit:
        if str(val or "").strip() == "":
            body["realSalary"] = ""
        else:
            yuan = parse_salary_yuan(val)
            if yuan is None:
                errors.append(f"无效当前月薪: {val!r}")
            else:
                body["realSalary"] = str(yuan)

    hit, val = _pick(patch, "internshipWork", "is_internship")
    if hit:
        parsed_intern = _parse_binary(val, true_out="1", false_out="2", allow_int_two=True)
        if parsed_intern is None:
            errors.append(f"无效实习经历开关 internshipWork: {val!r}（仅支持 是/否/True/False/1/2）")
        else:
            body["internshipWork"] = parsed_intern
    elif not body.get("internshipWork"):
        errors.append("缺少必填字段 internshipWork（是否实习经历，须显式指定）")

    hit, val = _pick(patch, "workDesc", "description", "responsibilities")
    if hit:
        body["workDesc"] = str(val or "").strip()

    if "skillTagList" in patch and isinstance(patch["skillTagList"], list):
        clean_list = [x for x in patch["skillTagList"] if isinstance(x, dict) and str(x.get("name") or "").strip()]
        body["skillTagList"] = clean_list
        body["skillTagsTranslation"] = ",".join(str(x["name"]).strip() for x in clean_list)
        if not clean_list:
            body["skillTagStandard"] = -1
            body["skillTagCustomized"] = -1
            body["preferenceQuestionAndAnswer"] = "[]"
            body["skillTags"] = "[]"
        elif "preferenceQuestionAndAnswer" in patch:
            raw_qa = patch["preferenceQuestionAndAnswer"]
            body["preferenceQuestionAndAnswer"] = raw_qa if isinstance(raw_qa, str) else json.dumps(raw_qa, ensure_ascii=False)

    desc = str(body.get("workDesc") or "")
    if not desc:
        errors.append("缺少必填字段 workDesc（工作描述）")
    elif len(desc) > 3000:
        errors.append(f"工作描述超过智联 3000 字上限（当前 {len(desc)} 字），请精简后再提交")

    _require_fields(
        body,
        (("companyName", "公司名称"), ("jobTitle", "职位名称"), ("wnewIndustry", "所属行业"), ("wnewJobSubType", "职位类别")),
        errors,
    )
    if body.get("startDate") in (None, "", 0):
        errors.append("缺少必填字段 startDate（入职时间）")
    if "endDate" not in body or body.get("endDate") in (None, ""):
        errors.append("缺少必填字段 endDate（离职时间，在职请传 '至今'）")
    return (None, errors) if errors else (body, [])


def build_edu_exp_payload(
    baseline_ed: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 EducationExperience 节点 updateResumeAction values（官方学历码 1/3/4/5/7/9/10/12）。"""
    errors: list[str] = []
    base = baseline_ed or {}
    body: dict[str, Any] = {k: base[k] for k in EDU_PICK_KEYS if k in base and base[k] is not None}
    body["path"] = _resolve_baseline_path(baseline_ed, "教育经历", errors)

    hit, val = _pick(patch, "eduSchoolName", "school", "institution")
    if hit:
        _set_short_text(body, "eduSchoolName", val, "学校名称", 100, errors)
    hit, val = _pick(patch, "eduMajorV", "major")
    if hit:
        _set_short_text(body, "eduMajorV", val, "所学专业", 100, errors)

    hit, val = _pick(patch, "eduBackground", "degree")
    if hit:
        raw_deg = _str_or_empty(val).strip()
        valid_codes = set(EDUCATION_MAP.values())
        code = raw_deg if raw_deg in valid_codes else EDUCATION_MAP.get(raw_deg)
        if not code:
            errors.append(f"学历未命中智联官方码表: {raw_deg!r}")
        else:
            body["eduBackground"] = code

    hit, val = _pick(patch, "eduFullTime", "is_tongzhao", "full_time")
    if hit:
        parsed_ft = _parse_binary(val, true_out="y", false_out="n", allow_int_two=True)
        if parsed_ft is None:
            errors.append(f"无效统招标识 eduFullTime: {val!r}（仅支持 统招/y/True 或 非统招/n/False）")
        else:
            body["eduFullTime"] = parsed_ft

    hit, val = _pick(patch, "eduOverseaseExperience", "overseas_experience")
    if hit:
        parsed_os = _parse_binary(val, true_out="1", false_out="2", allow_int_two=True)
        if parsed_os is None:
            errors.append(f"无效海外学习经历开关: {val!r}（仅支持 是/有/1 或 否/无/2）")
        else:
            body["eduOverseaseExperience"] = parsed_os

    hit, val = _pick(patch, "degreeCertificate", "has_degree_cert")
    if hit:
        parsed_dc = _parse_binary(val, true_out="1", false_out="2", allow_int_two=True)
        if parsed_dc is None:
            errors.append(f"无效学位证书开关: {val!r}（仅支持 有/1 或 无/2）")
        else:
            body["degreeCertificate"] = parsed_dc

    hit, val = _pick(patch, "eduStartDateFormat", "start_date", "startDate")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed or parsed[2]:
            errors.append("入学时间无效")
        else:
            body["eduStartDateFormat"] = parsed[1]

    hit, val = _pick(patch, "eduEndDateFormat", "end_date", "endDate")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed or parsed[2]:
            errors.append("毕业时间无效（智联教育经历需具体毕业年月）")
        else:
            body["eduEndDateFormat"] = parsed[1]

    _require_fields(
        body,
        (
            ("eduSchoolName", "学校名称"),
            ("eduBackground", "最高学历"),
            ("eduFullTime", "是否统招"),
            ("eduOverseaseExperience", "是否海外学习经历"),
            ("degreeCertificate", "是否有学位证书"),
            ("eduStartDateFormat", "入学时间"),
            ("eduEndDateFormat", "毕业时间"),
        ),
        errors,
    )
    return (None, errors) if errors else (body, [])


def build_project_exp_payload(
    baseline_pe: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 ProjectExperience 节点 updateResumeAction values（智联单栏项目描述 ≤2000 字）。"""
    errors: list[str] = []
    base = baseline_pe or {}
    body: dict[str, Any] = {k: base[k] for k in PROJECT_PICK_KEYS if k in base and base[k] is not None}
    body["path"] = _resolve_baseline_path(baseline_pe, "项目经历", errors)

    hit, val = _pick(patch, "proExpIsIt", "is_it")
    if hit:
        parsed_it = _parse_binary(val, true_out="true", false_out="false")
        if parsed_it is None:
            errors.append(f"无效 IT 项目标识 proExpIsIt: {val!r}（仅支持 True/False/是/否）")
        else:
            body["proExpIsIt"] = parsed_it

    hit, val = _pick(patch, "proExpProjectName", "project_name", "name")
    if hit:
        _set_short_text(body, "proExpProjectName", val, "项目名称", 100, errors)

    hit, val = _pick(patch, "proExpProjectDesc", "description", "desc")
    if hit:
        body["proExpProjectDesc"] = str(val or "").strip()

    hit, val = _pick(patch, "proExpStartDate", "start_date", "startDate")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed or parsed[2]:
            errors.append("项目开始时间无效")
        else:
            body["proExpStartDate"], body["proExpStartDateFormat"] = parsed[0], parsed[1]

    hit, val = _pick(patch, "proExpEndDate", "end_date", "endDate")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed:
            errors.append("项目结束时间无效（须传 YYYY-MM 或 '至今'）")
        elif parsed[2]:
            body["proExpEndDate"] = 0
            body["proExpEndDateFormat"] = EPOCH_PRESENT_FMT
            body["proExpIsCurrent"] = "true"
        else:
            body["proExpEndDate"], body["proExpEndDateFormat"] = parsed[0], parsed[1]
            body["proExpIsCurrent"] = "false"

    desc = str(body.get("proExpProjectDesc") or "")
    if not desc:
        errors.append("缺少必填字段 proExpProjectDesc（项目描述）")
    elif len(desc) > 2000:
        errors.append(f"项目描述超过智联 2000 字上限（当前 {len(desc)} 字），请精简后再提交")

    _require_fields(body, (("proExpProjectName", "项目名称"), ("proExpStartDateFormat", "项目开始时间")), errors)
    if "proExpEndDateFormat" not in body or not body.get("proExpEndDateFormat"):
        errors.append("缺少必填字段 proExpEndDateFormat（项目结束时间，进行中请传 '至今'）")
    return (None, errors) if errors else (body, [])


def build_training_exp_payload(
    baseline_tr: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 TrainExperience 节点 updateResumeAction values。"""
    errors: list[str] = []
    base = baseline_tr or {}
    body: dict[str, Any] = {k: base[k] for k in TRAINING_PICK_KEYS if k in base and base[k] is not None}
    body["path"] = _resolve_baseline_path(baseline_tr, "培训经历", errors)
    for opt_k in ("trainDesc", "trainCertificate", "trainAddress"):
        body.setdefault(opt_k, "")

    hit, val = _pick(patch, "trainAgency", "agency", "institution")
    if hit:
        _set_short_text(body, "trainAgency", val, "培训机构", 100, errors)
    hit, val = _pick(patch, "trainCourse", "course", "name")
    if hit:
        _set_short_text(body, "trainCourse", val, "培训课程", 100, errors)
    hit, val = _pick(patch, "trainDesc", "description")
    if hit:
        desc = str(val or "").strip()
        if len(desc) > 1000:
            errors.append(f"培训描述超过智联 1000 字上限（当前 {len(desc)} 字）")
        else:
            body["trainDesc"] = desc

    hit, val = _pick(patch, "trainStartDate", "start_date", "startDate")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed or parsed[2]:
            errors.append("培训开始时间无效")
        else:
            body["trainStartDate"], body["trainStartDateFormat"] = parsed[0], parsed[1]

    hit, val = _pick(patch, "trainEndDate", "end_date", "endDate")
    if hit:
        parsed = norm_ym_ms_fmt(val)
        if not parsed:
            errors.append("培训结束时间无效")
        else:
            body["trainEndDate"], body["trainEndDateFormat"] = parsed[0], parsed[1]

    _require_fields(
        body,
        (("trainAgency", "培训机构"), ("trainCourse", "培训课程"), ("trainStartDateFormat", "培训开始时间"), ("trainEndDateFormat", "培训结束时间")),
        errors,
    )
    return (None, errors) if errors else (body, [])

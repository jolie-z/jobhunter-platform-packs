#!/usr/bin/env python3
"""智联招聘在线简历回传 · 标量与集合模块（基本信息/求职状态/求职意向/自我评价/语言/证书/专业技能）安全构造器。"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from zhilian_codes import (  # noqa: E402
    GENDER_MAP,
    IDENTITY_MAP,
    JOB_NATURE_MAP,
    LOCKED_PROFILE_KEYS,
    POLITICAL_MAP,
    PRO_STATUS_MAP,
    PROFICIENCY_LEVELS,
    STUDENT_STATUS_MAP,
    lookup_city_with_province,
    lookup_code,
    norm_birth_ym,
    norm_ym_ms_fmt,
    normalize_use_months,
    parse_salary_yuan,
)
from zhilian_section_payloads import (  # noqa: E402
    _pick,
    _require_fields,
    _resolve_baseline_path,
    _resolve_industry,
    _resolve_job,
    _str_or_empty,
)


def _is_truthy(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in ("true", "1", "yes", "是")


_REQUIRED_PROFILE_BASELINE_KEYS: tuple[str, ...] = (
    "path",
    "name",
    "gender",
    "currentIdentity",
    "birthyear",
    "birthmonth",
    "currentProvince",
    "currentCity",
    "currentStatus",
)


def build_profile_payload(
    baseline_profile: dict[str, Any],
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """以完整 currentResume.Profile[0] 为底稿构造 Profile updateResumeAction values。"""
    locked = [k for k in patch if k in LOCKED_PROFILE_KEYS]
    if locked:
        return None, [f"字段 '{k}' 属于实名/绑定锁定字段，禁止脚本自动覆写" for k in locked]

    missing_keys = [k for k in _REQUIRED_PROFILE_BASELINE_KEYS if k not in baseline_profile]
    if missing_keys:
        return None, [f"Profile 底稿不完整，缺少键: {', '.join(missing_keys)}（请传入完整 currentResume.Profile[0]）"]
    base_path = str(baseline_profile.get("path") or "").strip()
    if not base_path:
        return None, ["Profile 底稿 path 为空，禁止补默认 path，请传入完整 currentResume.Profile[0]"]

    errors: list[str] = []
    body: dict[str, Any] = dict(baseline_profile)
    body["path"] = base_path

    hit, val = _pick(patch, "gender", "sex")
    if hit:
        raw_g = _str_or_empty(val).strip()
        code = raw_g if raw_g in ("1", "2") else GENDER_MAP.get(raw_g.lower())
        if not code:
            errors.append(f"无效性别: {raw_g!r}（仅支持 男/1 或 女/2）")
        else:
            body["gender"] = int(code)

    hit, val = _pick(patch, "currentIdentity", "identity")
    if hit:
        raw_id = _str_or_empty(val).strip()
        code = raw_id if raw_id in ("1", "2") else IDENTITY_MAP.get(raw_id)
        if not code:
            errors.append(f"无效当前身份: {raw_id!r}（仅支持 学生/1 或 职场人/2）")
        else:
            body["currentIdentity"] = code

    hit, val = _pick(patch, "birthday", "birth_date")
    if hit:
        ym = norm_birth_ym(val)
        if not ym:
            errors.append("无效出生年月，须为合法 YYYY-MM")
        else:
            body["birthyear"], body["birthmonth"] = str(ym[0]), str(ym[1])

    hit, val = _pick(patch, "work_start_date", "start_working")
    if hit:
        ym = norm_birth_ym(val)
        if not ym:
            errors.append("无效参加工作时间，须为合法 YYYY-MM")
        else:
            body["yearStartWorking"], body["monthStartWorking"] = ym[0], ym[1]

    hit, val = _pick(patch, "hukou_city", "hukouCityId")
    if hit:
        city_prov = lookup_city_with_province(val, dicts)
        if not city_prov:
            errors.append(f"户口城市未命中智联字典: {val!r}")
        else:
            body["hukouCityId"], body["hukouProvinceId"] = city_prov[0], city_prov[1]

    hit_foreign, val_foreign = _pick(patch, "foreign", "is_overseas")
    hit_city, val_city = _pick(patch, "city", "currentCity")
    city_is_overseas = hit_city and str(val_city or "").strip() in ("国外", "480")
    if hit_foreign and _is_truthy(val_foreign) and hit_city and not city_is_overseas:
        errors.append("foreign=True 与国内现居住城市参数冲突，请确认是否现居国外")
    elif hit_foreign and not _is_truthy(val_foreign) and city_is_overseas:
        errors.append("foreign=False 与国外城市(480)冲突，请确认是否现居国外")
    elif (hit_foreign and _is_truthy(val_foreign)) or city_is_overseas:
        body["currentProvince"] = "480"
        body["currentCity"] = "480"
        body["currentCityDistrictId"] = "0"
        body["foreign"] = True
    elif hit_city:
        city_prov = lookup_city_with_province(val_city, dicts)
        if not city_prov:
            errors.append(f"现居住城市未命中智联字典: {val_city!r}")
        else:
            old_city = str(body.get("currentCity") or "")
            body["currentCity"], body["currentProvince"] = city_prov[0], city_prov[1]
            body["foreign"] = False
            if old_city != city_prov[0]:
                body["currentCityDistrictId"] = "0"
    elif hit_foreign and not _is_truthy(val_foreign):
        was_overseas = (
            str(body.get("currentProvince") or "") == "480"
            or str(body.get("currentCity") or "") == "480"
            or _is_truthy(body.get("foreign"))
        )
        if was_overseas:
            errors.append("从国外切回国内时必须显式提供国内现居住城市（city/currentCity），禁止产生矛盾载荷")
        else:
            body["foreign"] = False

    hit, val = _pick(patch, "politicalAffiliation", "political_status")
    if hit:
        raw_pol = _str_or_empty(val).strip()
        code = raw_pol if raw_pol in set(POLITICAL_MAP.values()) else POLITICAL_MAP.get(raw_pol)
        if not code:
            errors.append(f"政治面貌未命中智联官方码表(1/2/3/5/6): {raw_pol!r}")
        else:
            body["politicalAffiliation"] = code

    hit, val = _pick(patch, "currentStatus", "job_status")
    if hit:
        raw_st = _str_or_empty(val).strip()
        is_student = str(body.get("currentIdentity") or "2") == "1"
        st_map = STUDENT_STATUS_MAP if is_student else PRO_STATUS_MAP
        allowed = set(st_map.values())
        code = raw_st if raw_st in allowed else st_map.get(raw_st)
        if not code:
            role_label = "学生" if is_student else "职场人"
            errors.append(f"求职状态未命中智联[{role_label}]码表(1~4): {raw_st!r}")
        else:
            body["currentStatus"] = code

    return (None, errors) if errors else (body, [])


def build_job_status_payload(
    baseline_profile: dict[str, Any],
    status_value: Any,
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """便捷构造求职状态（Profile.currentStatus）updateResumeAction values。"""
    return build_profile_payload(baseline_profile, {"currentStatus": status_value}, dicts)


def build_self_eval_payload(
    baseline_se: dict[str, Any] | None,
    text: str,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 SelfEvaluate（个人优势）updateResumeAction values（严格 ≤500 字防静默失败）。"""
    errors: list[str] = []
    se_path = _resolve_baseline_path(baseline_se, "个人优势", errors)
    clean = str(text or "").strip()
    if not clean:
        errors.append("个人优势内容为空，已跳过提交以避免清空官网内容")
    elif len(clean) > 500:
        errors.append(f"个人优势超过智联 500 字上限（当前 {len(clean)} 字），超限会静默失败，请精简后再提交")
    if errors:
        return None, errors
    base = baseline_se or {}
    return {
        "selfEvaTitle": base.get("selfEvaTitle") or "自我介绍",
        "selfEvaUserdefTitle": base.get("selfEvaUserdefTitle") or "自我介绍",
        "selfEvaContent": clean,
        "path": se_path if se_path is not None else "",
    }, []


def build_wanna_payload(
    baseline_wanna: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
    *,
    current_fulltime_count: int | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 UnifiedPurpose（求职意向）updateResumeAction values（全职上限 3 条）。"""
    errors: list[str] = []
    base = baseline_wanna or {}
    industries, jobs = dicts.get("industries", {}), dicts.get("jobs", {})

    raw_base_ind = _str_or_empty(base.get("pnewPreferredIndustry")).strip()
    ind_codes: list[str] = (
        [c.strip() for c in raw_base_ind.split(",") if c.strip() and c.strip() not in ("-1", "-99")]
        if raw_base_ind else []
    )
    body: dict[str, Any] = {
        "path": _resolve_baseline_path(baseline_wanna, "求职意向", errors),
        "preferredJobNature": str(base.get("preferredJobNature") or "2"),
        "pnewPreferredJobType": str(base.get("pnewPreferredJobType") or ""),
        "preferredJobTypeSerial": str(base.get("preferredJobTypeSerial") or ""),
        "preferredLocation": str(base.get("preferredLocation") or ""),
        "preferredCityDistrict": str(base.get("preferredCityDistrict") or ""),
        "preferredSalaryMin": int(base["preferredSalaryMin"]) if str(base.get("preferredSalaryMin") or "").isdigit() else 0,
        "preferredSalaryMax": int(base["preferredSalaryMax"]) if str(base.get("preferredSalaryMax") or "").isdigit() else 0,
        "industryState": "1",
        "preferenceQuestionAndAnswer": base.get("preferenceQuestionAndAnswer") or "",
    }

    hit, val = _pick(patch, "preferredJobNature", "job_nature")
    if hit:
        raw_n = _str_or_empty(val).strip()
        code = raw_n if raw_n in set(JOB_NATURE_MAP.values()) else JOB_NATURE_MAP.get(raw_n)
        if not code:
            errors.append(f"无效工作性质: {raw_n!r}（仅支持 全职/2、兼职/1、实习/4、校园/5）")
        else:
            body["preferredJobNature"] = code

    becoming_fulltime = body["preferredJobNature"] == "2" and (
        not baseline_wanna or str(base.get("preferredJobNature") or "") != "2"
    )
    if becoming_fulltime:
        if not isinstance(current_fulltime_count, int) or isinstance(current_fulltime_count, bool) or current_fulltime_count < 0:
            errors.append("新增或转为全职求职意向必须显式传入非负整数 current_fulltime_count 以校验 3 条上限")
        elif current_fulltime_count >= 3:
            errors.append(f"智联全职求职意向已达上限 3 条（当前 {current_fulltime_count} 条），不可继续新增全职期望")

    hit, val = _pick(patch, "pnewPreferredJobType", "position")
    if hit:
        code = _resolve_job(val, jobs)
        if not code:
            errors.append(f"期望职位未命中智联字典: {val!r}（请降级页面职位弹窗搜索点选）")
        else:
            body["pnewPreferredJobType"] = code

    hit, val = _pick(patch, "preferredLocation", "city")
    if hit:
        city_prov = lookup_city_with_province(val, dicts)
        if not city_prov:
            errors.append(f"期望城市未命中智联字典: {val!r}")
        else:
            if body["preferredLocation"] != city_prov[0]:
                body["preferredCityDistrict"] = ""
            body["preferredLocation"] = city_prov[0]

    hit_ind, val = _pick(patch, "pnewPreferredIndustry", "industries")
    if hit_ind:
        raw_list = [s.strip() for s in re.split(r"[,，/、\s]+", val) if s.strip()] if isinstance(val, str) else list(val or [])
        if not raw_list or any(x in ("不限", "-99") for x in raw_list):
            ind_codes = []
        else:
            ind_codes = []
            for ic in raw_list:
                code = _resolve_industry(ic, industries, allow_unlimited=False)
                if not code:
                    errors.append(f"期望行业未命中智联字典: {ic!r}")
                elif code not in ind_codes:
                    ind_codes.append(code)
            if len(ind_codes) > 3:
                errors.append(f"期望行业超过上限 3 个（当前 {len(ind_codes)} 个）")
    elif baseline_wanna is not None and not raw_base_ind and not _is_truthy(base.get("industryUnlimited")):
        errors.append("既有求职意向底稿缺少行业字段（pnewPreferredIndustry），禁止静默改为不限，请传入完整底稿或显式指定行业")

    for p_keys, b_key, label in (
        (("preferredSalaryMin", "salary_min"), "preferredSalaryMin", "期望薪资下限"),
        (("preferredSalaryMax", "salary_max"), "preferredSalaryMax", "期望薪资上限"),
    ):
        hit, val = _pick(patch, *p_keys)
        if hit:
            yuan = parse_salary_yuan(val)
            if yuan is None:
                errors.append(f"无效{label}: {val!r}")
            else:
                body[b_key] = yuan

    if ind_codes:
        ind_serial_list = [{"code": c, "serial": ""} for c in ind_codes]
        body["pnewPreferredIndustry"] = ",".join(ind_codes)
        body["industryUnlimited"] = False
    else:
        ind_serial_list = [{"code": "-99", "serial": ""}]
        body["pnewPreferredIndustry"] = "-99"
        body["industryUnlimited"] = True
    body["preferredIndustrySerial"] = json.dumps(ind_serial_list, ensure_ascii=False)
    body["preferredIndustrySerialList"] = ind_serial_list

    _require_fields(body, (("pnewPreferredJobType", "期望职位"), ("preferredLocation", "期望城市")), errors)
    if not body["preferredSalaryMin"] or not body["preferredSalaryMax"]:
        errors.append("缺少期望薪资上下限（preferredSalaryMin / preferredSalaryMax）")
    elif body["preferredSalaryMin"] > body["preferredSalaryMax"]:
        errors.append("期望薪资下限不能大于上限")
    return (None, errors) if errors else (body, [])


def build_language_payload(
    baseline_lang: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 LanguageSkill 节点 updateResumeAction values。"""
    errors: list[str] = []
    lang_path = _resolve_baseline_path(baseline_lang, "语言能力", errors)
    langs = dicts.get("languages", {})
    base = baseline_lang or {}

    lang_name = str(patch.get("langLanguageT") or patch.get("language") or base.get("langLanguageT") or "").strip()
    if not lang_name or lang_name not in langs:
        return None, [f"语种未命中智联 23 语种官方列表: {lang_name!r}"]

    rw = str(patch.get("langRWProficiency") or patch.get("rw_proficiency") or patch.get("proficiency") or base.get("langRWProficiency") or "").strip()
    ls = str(patch.get("langLSProficiency") or patch.get("ls_proficiency") or patch.get("proficiency") or base.get("langLSProficiency") or "").strip()
    if rw not in PROFICIENCY_LEVELS:
        errors.append(f"读写能力无效: {rw!r}（仅支持 {'/'.join(PROFICIENCY_LEVELS)}）")
    if ls not in PROFICIENCY_LEVELS:
        errors.append(f"听说能力无效: {ls!r}（仅支持 {'/'.join(PROFICIENCY_LEVELS)}）")

    raw_certs = patch.get("certificates") if "certificates" in patch else (base.get("langCertificatesFormat") or [])
    cert_map = langs[lang_name].get("certs") or {}
    cert_list: list[dict[str, Any]] = []
    for item in raw_certs or []:
        if isinstance(item, dict):
            cid = str(item.get("certificateId") or "").strip()
            cname = str(item.get("certificateName") or item.get("name") or "").strip()
            score = str(item.get("certificateScore") or item.get("score") or "").strip()
            if not cid and cname:
                cid = lookup_code(cname, cert_map) or ""
            if not cid:
                errors.append(f"语言证书未命中 {lang_name} 官方证书表: {cname!r}")
                continue
            cert_list.append({"certificateId": cid, "certificateName": cname, "certificateScore": score})
        elif isinstance(item, str) and item.strip():
            cid = lookup_code(item.strip(), cert_map)
            if not cid:
                errors.append(f"语言证书未命中 {lang_name} 官方证书表: {item.strip()!r}")
                continue
            cert_list.append({"certificateId": cid, "certificateName": item.strip(), "certificateScore": ""})

    if errors:
        return None, errors
    return {
        "path": lang_path,
        "langLanguageT": lang_name,
        "langRWProficiency": rw,
        "langLSProficiency": ls,
        "langCertificates": cert_list,
    }, []


def build_certificate_payload(
    baseline_cert: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 Certificate 单条 updateResumeAction values（单条增改、绝不整表覆盖误删旧证书）。

    真机实测：智联证书编辑表单仅填证书名称，但后端 updateResumeAction 要求载荷必须携带
    certType / certSubType / certDate / certDateFormat 四个键（无值时传 "" / 0 占位）。
    """
    errors: list[str] = []
    cert_path = _resolve_baseline_path(baseline_cert, "获得证书", errors)
    base = baseline_cert or {}
    name = str(patch.get("certUserdefName") or patch.get("name") or base.get("certUserdefName") or "").strip()
    if not name:
        errors.append("缺少必填字段 certUserdefName（证书名称）")
    elif len(name) > 60:
        errors.append(f"证书名称超过 60 字上限（当前 {len(name)} 字）")

    certs = dicts.get("certs", {})
    raw_cid = _str_or_empty(patch.get("certificateId")).strip()
    if raw_cid and raw_cid not in set(certs.values()):
        errors.append(f"certificateId 未命中智联官方证书字典: {raw_cid!r}")
    name_changed = bool(baseline_cert) and name != str(base.get("certUserdefName") or "").strip()
    if raw_cid:
        cid = raw_cid
    elif name in certs:
        cid = certs[name]
    elif name_changed:
        cid = ""
    else:
        cid = str(base.get("certificateId") or "")

    cert_type = _str_or_empty(patch["certType"]).strip() if "certType" in patch else str(base.get("certType") or "")
    cert_sub_type = _str_or_empty(patch["certSubType"]).strip() if "certSubType" in patch else str(base.get("certSubType") or "")

    cert_date: int = int(base.get("certDate") or 0)
    cert_date_fmt: str = str(base.get("certDateFormat") or "")
    hit_dt, raw_dt = _pick(patch, "certDateFormat", "certDate", "date")
    if hit_dt:
        if raw_dt in (None, "", 0, "0"):
            cert_date, cert_date_fmt = 0, ""
        else:
            parsed = norm_ym_ms_fmt(raw_dt)
            if not parsed or parsed[2]:
                errors.append(f"无效获证时间: {raw_dt!r}（须为合法 YYYY-MM 或留空）")
            else:
                cert_date, cert_date_fmt = parsed[0], parsed[1]

    if errors:
        return None, errors
    return {
        "path": cert_path,
        "certUserdefName": name,
        "certificateId": cid,
        "certType": cert_type,
        "certSubType": cert_sub_type,
        "certDate": cert_date,
        "certDateFormat": cert_date_fmt,
    }, []


def build_pro_skill_payload(
    baseline_skill: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 ProfessionalSkill 节点 updateResumeAction values（时长严控纯数字月数防 NaN月）。"""
    errors: list[str] = []
    skill_path = _resolve_baseline_path(baseline_skill, "专业技能", errors)
    base = baseline_skill or {}

    name = str(patch.get("proskillName") or patch.get("name") or base.get("proskillName") or "").strip()
    if not name:
        errors.append("缺少必填字段 proskillName（技能名称）")
    elif len(name) > 40:
        errors.append(f"技能名称超过 40 字上限（当前 {len(name)} 字）")

    level = str(patch.get("proskillLevel") or patch.get("level") or base.get("proskillLevel") or "").strip()
    if level not in PROFICIENCY_LEVELS:
        errors.append(f"掌握程度无效: {level!r}（仅支持 {'/'.join(PROFICIENCY_LEVELS)}）")

    raw_time = patch["proskillUseTime"] if "proskillUseTime" in patch else (
        patch["use_months"] if "use_months" in patch else base.get("proskillUseTime")
    )
    if raw_time in (None, ""):
        clean_time = ""
    else:
        clean_time = normalize_use_months(raw_time)
        if clean_time is None:
            errors.append(f"无效技能使用时长: {raw_time!r}（请传正整数月数或 'N年'，防官网显示 NaN月）")

    if errors:
        return None, errors
    return {
        "path": skill_path,
        "eduFullTime": "-1",
        "proskillName": name,
        "proskillLevel": level,
        "proskillType": base.get("proskillType") or 13,
        "proskillUseTime": clean_time,
    }, []

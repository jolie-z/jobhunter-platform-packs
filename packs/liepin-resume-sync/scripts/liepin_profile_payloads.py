#!/usr/bin/env python3
"""猎聘在线简历回传 · 标量与集合模块（基本信息/期望/证书/标签/语言/文本）安全构造器。"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from liepin_codes import (  # noqa: E402
    LOCKED_BASE_INFO_KEYS,
    POLITICAL_MAP,
    STUDENT_STATUS_MAP,
    WORK_STATUS_MAP,
    lookup_code,
    norm_ym,
    norm_ymd,
    normalize_months,
    parse_salary_yuan,
)
from liepin_section_payloads import (  # noqa: E402
    _pick,
    _require_fields,
    _resolve_city,
    _resolve_industry,
    _resolve_job,
    _str_or_empty,
)

_ALLOWED_SET_MODES: frozenset[str] = frozenset({"merge", "replace"})


def _is_truthy(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in ("true", "1", "yes")


def build_base_info_payload(
    res_id: str,
    baseline_bi: dict[str, Any],
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, str] | None, list[str]]:
    """以完整 web-resume-detail.baseInfo 为底稿构造 save-base-info 表单。"""
    locked = [k for k in patch if k in LOCKED_BASE_INFO_KEYS]
    if locked:
        return None, [f"字段 '{k}' 属于实名/验证锁定字段，禁止脚本自动覆写" for k in locked]

    # 校验底稿完整性：必须包含 web-resume-detail.baseInfo 的关键保留键，防止残缺底稿误清官网字段
    missing_base_keys = [k for k in ("realName", "houseHold", "nationality") if k not in baseline_bi]
    if missing_base_keys:
        return None, [f"baseInfo 底稿不完整，缺少键: {', '.join(missing_base_keys)}（请直接传入完整 web-resume-detail.baseInfo）"]

    errors: list[str] = []
    form: dict[str, str] = {
        "encryResId": res_id,
        "langKind": "0",
        "realName": _str_or_empty(baseline_bi.get("realName")),
        "sex": _str_or_empty(baseline_bi.get("sex")),
        "birthday": _str_or_empty(baseline_bi.get("birthday")),
        "cityCode": _str_or_empty(baseline_bi.get("cityCode")),
        "politicalStatusCode": _str_or_empty(baseline_bi.get("politicalStatusCode")),
        "workStatusCode": _str_or_empty(baseline_bi.get("workStatusCode")),
        "wechat": _str_or_empty(baseline_bi.get("wechat")),
        "nowSalary": _str_or_empty(baseline_bi.get("nowSalary")),
        "nowSalaryMonths": _str_or_empty(baseline_bi.get("nowSalaryMonths")),
        "nowSalarySecret": _str_or_empty(baseline_bi.get("nowSalarySecret") if baseline_bi.get("nowSalarySecret") is not None else "0"),
        "namePrivacy": _str_or_empty(baseline_bi.get("namePrivacy") if baseline_bi.get("namePrivacy") is not None else "0"),
        "startJobYear": _str_or_empty(baseline_bi.get("startJob")),
        "startJobMonth": _str_or_empty(baseline_bi.get("startJobMonth")),
    }
    for extra in ("houseHold", "nationality"):
        if baseline_bi.get(extra) not in (None, ""):
            form[extra] = str(baseline_bi[extra])

    hit, val = _pick(patch, "sex", "gender")
    if hit:
        g = str(val or "").strip()
        if g not in ("男", "女"):
            errors.append(f"无效性别: {g!r}（仅支持 '男' / '女'）")
        else:
            form["sex"] = g

    hit, val = _pick(patch, "birthday", "birth")
    if hit:
        ymd = norm_ymd(val)
        if not ymd:
            errors.append("无效出生年月，无法归一化为真实日历 YYYYMMDD")
        else:
            form["birthday"] = ymd

    hit, val = _pick(patch, "cityCode", "city")
    if hit:
        code = _resolve_city(val, dicts.get("cities", {}))
        if not code:
            errors.append(f"城市未命中猎聘字典: {val!r}")
        else:
            form["cityCode"] = code

    hit, val = _pick(patch, "workStatusCode", "job_status")
    if hit:
        raw_st = _str_or_empty(val).strip()
        is_student = _is_truthy(baseline_bi.get("fromStudent"))
        st_map = STUDENT_STATUS_MAP if is_student else WORK_STATUS_MAP
        allowed_codes = set(st_map.values())
        code = raw_st if raw_st in allowed_codes else st_map.get(raw_st)
        if not code:
            role_label = "在校生(4~7)" if is_student else "职场人(0~3)"
            errors.append(f"求职状态与当前身份[{role_label}]不匹配或未命中码表: {raw_st!r}")
        else:
            form["workStatusCode"] = code

    hit, val = _pick(patch, "politicalStatusCode", "political_status")
    if hit:
        raw_pol = _str_or_empty(val).strip()
        code = raw_pol if raw_pol in set(POLITICAL_MAP.values()) else POLITICAL_MAP.get(raw_pol)
        if not code:
            errors.append(f"政治面貌未命中猎聘码表: {raw_pol!r}")
        else:
            form["politicalStatusCode"] = code

    if "work_start_date" in patch:
        ym = norm_ym(patch["work_start_date"])
        if not ym or ym == "999999":
            errors.append("无效参加工作时间，无法归一化为 YYYYMM")
        else:
            form["startJobYear"], form["startJobMonth"] = ym[:4], ym[4:6]

    if "wechat" in patch:
        form["wechat"] = str(patch["wechat"] or "").strip()

    hit, val = _pick(patch, "nowSalary", "current_salary_month")
    if hit:
        sal = parse_salary_yuan(val)
        if sal is None:
            errors.append(f"无效目前月薪: {val!r}")
        else:
            form["nowSalary"] = str(sal)

    hit, val = _pick(patch, "nowSalaryMonths", "current_salary_months")
    if hit:
        m_val = normalize_months(val)
        if m_val is None:
            errors.append(f"无效薪资月数: {val!r}（须为 1~36 整数）")
        else:
            form["nowSalaryMonths"] = str(m_val)

    hit, val = _pick(patch, "nowSalarySecret", "salary_confidential")
    if hit:
        form["nowSalarySecret"] = "1" if _is_truthy(val) else "0"

    hit, val = _pick(patch, "namePrivacy", "show_gender_suffix")
    if hit:
        form["namePrivacy"] = "1" if _is_truthy(val) else "0"

    return (None, errors) if errors else (form, [])


def build_job_want_payload(
    res_id: str,
    baseline_jw: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 save-job-want.v4 payload（baseline_jw 非空为更新，None 为新增）。"""
    errors: list[str] = []
    base = baseline_jw or {}
    cities, industries, jobs = dicts.get("cities", {}), dicts.get("industries", {}), dicts.get("jobs", {})
    base_inds = base.get("industryCodes") or []
    base_ind_str = ",".join(str(x) for x in base_inds if x) if isinstance(base_inds, list) else str(base_inds)

    body: dict[str, Any] = {
        "encryResId": res_id,
        "dqCode": str(base.get("dqCode") or ""),
        "jobtitleCode": str(base.get("jobtitleCode") or base.get("jobTitleCode") or ""),
        "wantSalaryLow": base.get("wantSalaryLow"),
        "wantSalaryHigh": base.get("wantSalaryHigh"),
        "wantSalaryMonths": base.get("wantSalaryMonths") if base.get("wantSalaryMonths") is not None else 12,
        "otherExpectDqCodes": list(base.get("otherExpectDqCodes") or []),
        "industryCodes": base_ind_str or "000",
    }
    if base.get("id"):
        body["id"] = base["id"]

    hit, val = _pick(patch, "dqCode", "city")
    if hit:
        code = _resolve_city(val, cities)
        if not code:
            errors.append(f"期望城市未命中猎聘字典: {val!r}")
        else:
            body["dqCode"] = code

    hit, val = _pick(patch, "jobtitleCode", "position")
    if hit:
        code = _resolve_job(val, jobs)
        if not code:
            errors.append(f"期望职位未命中猎聘7位三级职位字典: {val!r}（请降级页面DOM搜索点选）")
        else:
            body["jobtitleCode"] = code

    hit, val = _pick(patch, "otherExpectDqCodes", "other_cities")
    if hit:
        raw_others = [s.strip() for s in re.split(r"[,，/、\s]+", val) if s.strip()] if isinstance(val, str) else (val or [])
        other_codes: list[str] = []
        for oc in raw_others:
            code = _resolve_city(oc, cities)
            if not code:
                errors.append(f"其他期望城市未命中字典: {oc!r}")
            elif code not in other_codes:
                other_codes.append(code)
        body["otherExpectDqCodes"] = other_codes

    hit, val = _pick(patch, "industryCodes", "industries")
    if hit:
        raw_inds = [s.strip() for s in re.split(r"[,，/、\s]+", val) if s.strip()] if isinstance(val, str) else (val or [])
        ind_codes: list[str] = []
        for ic in raw_inds:
            code = _resolve_industry(ic, industries)
            if not code:
                errors.append(f"期望行业未命中字典: {ic!r}")
            elif code not in ind_codes:
                ind_codes.append(code)
        body["industryCodes"] = ",".join(ind_codes) if ind_codes else "000"

    for p_keys, b_key, label in (
        (("wantSalaryLow", "salary_min"), "wantSalaryLow", "期望薪资下限"),
        (("wantSalaryHigh", "salary_max"), "wantSalaryHigh", "期望薪资上限"),
    ):
        hit, val = _pick(patch, *p_keys)
        if hit:
            parsed = parse_salary_yuan(val)
            if parsed is None:
                errors.append(f"无效{label}")
            else:
                body[b_key] = parsed

    hit, val = _pick(patch, "wantSalaryMonths", "salary_months")
    if hit:
        m_val = normalize_months(val)
        if m_val is None:
            errors.append(f"无效期望薪资月数: {val!r}（须为 1~36 整数）")
        else:
            body["wantSalaryMonths"] = m_val

    _require_fields(body, (("dqCode", "期望城市"), ("jobtitleCode", "7位三级职位码")), errors)
    if body.get("jobtitleCode") and len(str(body["jobtitleCode"])) < 7:
        errors.append("jobtitleCode 须为 ≥7 位三级职位码")
    if body.get("wantSalaryLow") and body.get("wantSalaryHigh") and body["wantSalaryLow"] > body["wantSalaryHigh"]:
        errors.append("期望薪资下限不能大于上限")
    return (None, errors) if errors else (body, [])


def build_credential_payload(
    res_id: str,
    baseline_cred: dict[str, Any] | None,
    target_names: list[str],
    dicts: dict[str, Any],
    *,
    mode: str = "merge",
) -> tuple[dict[str, str] | None, list[str]]:
    """构造 save-credential 表单（credentialCodes 为 JSON 数组字符串；任意未命中即中止保护官网证书）。"""
    if mode not in _ALLOWED_SET_MODES:
        return None, [f"不支持的 mode: {mode!r}（仅支持 'merge' / 'replace'）"]

    certs = dicts.get("certs", {})
    valid_cert_codes = set(certs.values())
    codes: list[str] = list((baseline_cred or {}).get("codes") or []) if mode == "merge" else []
    unmapped: list[str] = []
    for raw in target_names:
        name = str(raw or "").strip()
        if not name:
            continue
        code = name if name in valid_cert_codes else lookup_code(name, certs)
        if not code:
            unmapped.append(name)
        elif code not in codes:
            codes.append(code)
    if unmapped:
        return None, [f"以下证书未命中猎聘字典，已中止整表替换以保护官网证书: {', '.join(unmapped)}"]
    if not codes:
        return None, ["证书列表为空，已跳过提交以避免清空官网证书"]
    return {"encryResId": res_id, "credentialCodes": json.dumps(codes, ensure_ascii=False)}, []


def build_skill_tags_payload(
    res_id: str,
    baseline_labels: list[dict[str, Any]] | None,
    tags: list[str],
    *,
    mode: str = "merge",
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 save-personal-labels JSON（默认以官网 labels 为底稿做并集，上限 10 个，单标签 ≤ 15 字符）。"""
    if mode not in _ALLOWED_SET_MODES:
        return None, [f"不支持的 mode: {mode!r}（仅支持 'merge' / 'replace'）"]

    errors: list[str] = []
    labels: list[dict[str, Any]] = []
    seen: set[str] = set()

    if mode == "merge":
        for item in baseline_labels or []:
            lbl = str((item.get("label") if isinstance(item, dict) else item) or "").strip()
            if lbl and lbl not in seen:
                seen.add(lbl)
                lbl_type = item.get("type", 1) if isinstance(item, dict) else 1
                labels.append({"label": lbl, "type": lbl_type})

    for raw in tags:
        s = str(raw or "").strip()
        if not s or s in seen:
            continue
        if len(s) > 15:
            errors.append(f"技能标签超过 15 字符上限: {s!r}（{len(s)} 字）")
            continue
        seen.add(s)
        labels.append({"label": s, "type": 1})

    if len(labels) > 10:
        errors.append(f"技能标签数量超过官网上限 10 个（当前 {len(labels)} 个）")
    if not labels and not errors:
        errors.append("技能标签列表为空，已跳过以避免清空官网标签")
    return (None, errors) if errors else ({"encryResId": res_id, "labels": labels}, [])


def build_language_payload(
    res_id: str,
    baseline_langs: list[dict[str, Any]],
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 save-language JSON（支持新增语种与更新已有语种熟练度/等级证书）。"""
    errors: list[str] = []
    langs = dicts.get("languages", {})
    lang_name = str(patch.get("language") or patch.get("name") or "").strip()
    lang_code = str(patch.get("code") or "").strip() or next(
        (c for c, e in langs.items() if e.get("name") == lang_name), ""
    )
    if not lang_code or lang_code not in langs:
        return None, [f"未识别猎聘语言代码: {lang_name or lang_code!r}"]

    entry = langs[lang_code]
    existing = next((x for x in baseline_langs if str(x.get("code")) == lang_code), None)
    body: dict[str, Any] = {"encryResId": res_id, "code": lang_code}
    if existing:
        body["originalCode"] = lang_code
        for k in ("degreeCode", "levelCode"):
            if existing.get(k):
                body[k] = existing[k]

    hit, val = _pick(patch, "degreeCode", "proficiency")
    if hit:
        raw_deg = str(val or "").strip()
        deg_map = entry.get("degrees") or {}
        d_code = raw_deg if raw_deg in set(deg_map.values()) else deg_map.get(raw_deg)
        if not d_code:
            errors.append(f"语言 {entry.get('name')} 熟练度未命中字典: {raw_deg!r}")
        else:
            body["degreeCode"] = d_code

    hit, val = _pick(patch, "levelCode", "level", "certificate")
    if hit:
        raw_lvl = str(val or "").strip()
        if not raw_lvl:
            body.pop("levelCode", None)
        else:
            lvl_map = entry.get("levels") or {}
            l_code = raw_lvl if raw_lvl in set(lvl_map.values()) else None
            if not l_code:
                for seg in re.split(r"[;；,，、/]+", raw_lvl):
                    norm_seg = re.sub(r"[-\s]+", "", seg).upper()
                    l_code = next((cv for nk, cv in lvl_map.items() if re.sub(r"[-\s]+", "", nk).upper() == norm_seg), None)
                    if l_code:
                        break
            if not l_code:
                errors.append(f"语言 {entry.get('name')} 等级证书未命中字典: {raw_lvl!r}")
            else:
                body["levelCode"] = l_code

    if not body.get("degreeCode"):
        errors.append(f"缺少必填字段 degreeCode（{entry.get('name')} 掌握程度）")
    return (None, errors) if errors else (body, [])


def build_text_module_payload(res_id: str, module: str, text: str) -> tuple[dict[str, Any] | None, list[str]]:
    """构造优势亮点（self_assessment）或附加信息（additional_info）payload（≤1000字）。"""
    clean = str(text or "").strip()
    if not clean:
        return None, [f"{module} 内容为空，已跳过提交以避免清空官网内容"]
    if len(clean) > 1000:
        return None, [f"{module} 超过 1000 字上限（当前 {len(clean)} 字），请精简后再提交"]
    if module == "self_assessment":
        return {"encryResId": res_id, "selfAssessment": clean}, []
    if module == "additional_info":
        return {"encryResId": res_id, "additionInfo": clean}, []
    return None, [f"不支持的文本模块: {module!r}"]

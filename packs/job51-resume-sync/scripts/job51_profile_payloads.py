#!/usr/bin/env python3
"""前程无忧 51job 在线简历回传 · 基本信息/个人优势/求职意向安全构造器。"""
from __future__ import annotations

import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from job51_codes import (  # noqa: E402
    IDENTITY_MAP,
    LOCKED_BASE_INFO_KEYS,
    POLITICAL_MAP,
    PRO_STATUS_MAP,
    STUDENT_STATUS_MAP,
    WORK_TYPE_MAP,
    norm_ym,
    normalize_months,
    parse_salary_yuan,
)
from job51_common import (  # noqa: E402
    init_entry_body,
    pick,
    prepare_baseline,
    require_fields,
    resolve_dict_code,
    str_or_empty,
)

_REQUIRED_ACCOUNT_KEYS: tuple[str, ...] = (
    "cName", "sex", "birthday", "personAsLabel", "area", "currentSituation",
)


def _extract_area_id(val: Any) -> str:
    if isinstance(val, dict):
        return str_or_empty(val.get("id")).strip()
    return str_or_empty(val).strip()


def build_base_info_payload(
    baseline_ai: dict[str, Any],
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """以完整 resumeInfo.accountInfo 为底稿构造 editBaseInfo 载荷（拦截实名/绑定锁定字段）。"""
    if not isinstance(patch, dict):
        return None, ["基本信息 patch 格式非法（须为对象）"]
    locked = [k for k in patch if k in LOCKED_BASE_INFO_KEYS]
    if locked:
        return None, [f"字段 '{k}' 属于 51job 实名/绑定锁定字段，禁止脚本自动覆写" for k in locked]

    if not isinstance(baseline_ai, dict):
        return None, ["accountInfo 底稿格式非法（须为对象）"]
    missing = [k for k in _REQUIRED_ACCOUNT_KEYS if k not in baseline_ai]
    if missing:
        return None, [f"accountInfo 底稿不完整，缺少键: {', '.join(missing)}（请传入完整 resumeInfo.accountInfo）"]
    for real_k in ("cName", "sex", "birthday"):
        if not str_or_empty(baseline_ai.get(real_k)).strip():
            return None, [f"accountInfo 底稿实名保留字段 {real_k} 为空，禁止提交以防触发 100004 或清空实名信息"]

    errors: list[str] = []
    cities = dicts.get("cities", {})

    base_wym = norm_ym(baseline_ai.get("workYearMonth"))
    wym = "" if (not base_wym or base_wym == "PRESENT") else base_wym
    base_identity = str_or_empty(baseline_ai.get("personAsLabel")).strip()
    base_status = str_or_empty(
        baseline_ai.get("newCurrentSituation")
        if baseline_ai.get("newCurrentSituation") not in (None, "")
        else baseline_ai.get("currentSituation")
    ).strip()

    body: dict[str, Any] = {
        "cName": str_or_empty(baseline_ai.get("cName")).strip(),
        "sex": str_or_empty(baseline_ai.get("sex")).strip(),
        "birthday": str_or_empty(baseline_ai.get("birthday")).strip(),
        "workYearMonth": wym,
        "isNoWorkExperience": not bool(wym),
        "workYear": wym[:4] if len(wym) >= 4 else str_or_empty(baseline_ai.get("workYear")).strip(),
        "personAsLabel": base_identity,
        "politicsStatus": str_or_empty(baseline_ai.get("politicsStatus")).strip(),
        "area": _extract_area_id(baseline_ai.get("area")),
        "currentSituation": base_status,
        "wechatId": str_or_empty(baseline_ai.get("wechatId")).strip(),
        "household": _extract_area_id(baseline_ai.get("household")),
    }

    hit_id, val_id = pick(patch, "personAsLabel", "identity")
    if hit_id:
        raw_id = str_or_empty(val_id).strip()
        code = raw_id if raw_id in ("1", "2") else IDENTITY_MAP.get(raw_id)
        if not code:
            errors.append(f"无效身份 personAsLabel: {raw_id!r}（仅支持 职场人/1 或 在校生/2）")
        else:
            body["personAsLabel"] = code
    elif body["personAsLabel"] not in ("1", "2"):
        errors.append(f"底稿身份 personAsLabel 非法或为空: {body['personAsLabel']!r}（须为 1=职场人 或 2=在校生）")

    hit_st, val_st = pick(patch, "currentSituation", "newCurrentSituation", "job_status")
    if hit_st:
        raw_st = str_or_empty(val_st).strip()
        if body["personAsLabel"] not in ("1", "2"):
            errors.append(f"身份 personAsLabel 无效，无法校验求职状态 {raw_st!r}")
        else:
            is_student = body["personAsLabel"] == "2"
            st_map = STUDENT_STATUS_MAP if is_student else PRO_STATUS_MAP
            allowed = set(st_map.values())
            code = raw_st if raw_st in allowed else st_map.get(raw_st)
            if not code:
                role_label = "在校生(4~6)" if is_student else "职场人(1~3)"
                errors.append(f"求职状态与当前身份[{role_label}]不匹配或未命中官方码表: {raw_st!r}")
            else:
                body["currentSituation"] = code
    else:
        cur_st = body["currentSituation"]
        if body["personAsLabel"] == "2":
            if cur_st not in ("4", "5", "6"):
                errors.append(f"当前求职状态 {cur_st!r} 不符合在校生合法值(4~6)，请同步传入对应身份的求职状态")
        elif body["personAsLabel"] == "1":
            if cur_st not in ("1", "2", "3"):
                errors.append(f"当前求职状态 {cur_st!r} 不符合职场人合法值(1~3)，请同步传入对应身份的求职状态")
        elif cur_st not in ("1", "2", "3", "4", "5", "6"):
            errors.append(f"当前求职状态 {cur_st!r} 非法（严禁传 '0' 或空值，须为 1~3 或 4~6）")

    hit, val = pick(patch, "workYearMonth", "work_start_date")
    if hit:
        if str_or_empty(val).strip() == "":
            body["workYearMonth"] = ""
            body["workYear"] = ""
            body["isNoWorkExperience"] = True
        else:
            ym = norm_ym(val)
            if not ym or ym == "PRESENT":
                errors.append(f"无效参加工作时间: {val!r}（须为合法 YYYY-MM）")
            else:
                body["workYearMonth"] = ym
                body["workYear"] = ym[:4]
                body["isNoWorkExperience"] = False

    hit, val = pick(patch, "area", "city")
    if hit:
        code = resolve_dict_code(val, cities, strip_city=True)
        if not code:
            errors.append(f"居住地未命中 51job 城市字典: {val!r}")
        else:
            body["area"] = code

    hit, val = pick(patch, "household", "hukou_city")
    if hit:
        if str_or_empty(val).strip() == "":
            body["household"] = ""
        else:
            code = resolve_dict_code(val, cities, strip_city=True)
            if not code:
                errors.append(f"户口所在地未命中 51job 城市字典: {val!r}")
            else:
                body["household"] = code

    hit, val = pick(patch, "politicsStatus", "political_status")
    if hit:
        raw_pol = str_or_empty(val).strip()
        code = raw_pol if raw_pol in set(POLITICAL_MAP.values()) else POLITICAL_MAP.get(raw_pol)
        if not code:
            errors.append(f"政治面貌未命中 51job 官方码表(01~06): {raw_pol!r}")
        else:
            body["politicsStatus"] = code

    hit, val = pick(patch, "wechatId", "wechat")
    if hit:
        wx = str_or_empty(val).strip()
        if len(wx) > 40:
            errors.append(f"微信号超过 40 字上限（当前 {len(wx)} 字）")
        else:
            body["wechatId"] = wx

    require_fields(body, (("area", "居住地"), ("currentSituation", "求职状态")), errors)
    return (None, errors) if errors else (body, [])


def build_self_intro_payload(text: str) -> tuple[dict[str, str] | None, list[str]]:
    """构造 editSelfIntroduction 载荷（≤2000 字，非空）。"""
    clean = str_or_empty(text).strip()
    if not clean:
        return None, ["个人优势内容为空，已跳过提交以避免清空官网内容"]
    if len(clean) > 2000:
        return None, [f"个人优势超过 51job 2000 字上限（当前 {len(clean)} 字），请精简后再提交"]
    return {"selfIntroduction": clean, "api_key": "51job"}, []


def build_intention_payload(
    baseline_int: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
    *,
    current_count: int | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 intentions 节点 addIntention / editIntention 载荷（上限 3 条）。"""
    if not isinstance(patch, dict):
        return None, ["求职意向 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_int, "求职意向", errors)
    if not ok:
        return None, errors

    if baseline_int is None:
        if not isinstance(current_count, int) or isinstance(current_count, bool) or current_count < 0:
            errors.append("新增求职意向必须显式传入非负整数 current_count 以校验 3 条上限")
        elif current_count >= 3:
            errors.append(f"51job 求职意向已达上限 3 条（当前 {current_count} 条），不可继续新增")

    body = init_entry_body(base, is_new=baseline_int is None)
    body["salaryType"] = 1
    body["isEnglish"] = False
    body.setdefault("intentionPreference", {})

    hit, val = pick(patch, "seekType", "job_nature")
    if hit:
        raw_st = str_or_empty(val).strip()
        code = raw_st if raw_st in ("0", "1", "2") else WORK_TYPE_MAP.get(raw_st)
        if not code:
            errors.append(f"无效工作类型 seekType: {raw_st!r}（仅支持 全职/0、兼职/1、实习/2）")
        else:
            body["seekType"] = code

    hit, val = pick(patch, "expectArea", "city")
    if hit:
        code = resolve_dict_code(val, dicts.get("cities", {}), strip_city=True)
        if not code:
            errors.append(f"期望城市未命中 51job 城市字典: {val!r}")
        else:
            body["expectArea"] = code

    hit, val = pick(patch, "expectFunction", "position")
    if hit:
        code = resolve_dict_code(val, dicts.get("jobs", {}))
        if not code:
            errors.append(f"期望职位未命中 51job 职能字典: {val!r}（请降级页面职位弹窗搜索点选）")
        else:
            body["expectFunction"] = code
            if str_or_empty(val).strip() != code:
                body["expectFunctionName"] = str_or_empty(val).strip()

    hit, val = pick(patch, "expectFunctionName", "position_name")
    if hit:
        pn = str_or_empty(val).strip()
        if len(pn) > 50:
            errors.append(f"期望职位名超过 50 字上限（当前 {len(pn)} 字）")
        else:
            body["expectFunctionName"] = pn or None

    hit, val = pick(patch, "expectIndustry", "industry")
    if hit:
        raw_ind = str_or_empty(val).strip()
        if raw_ind in ("", "不限"):
            body["expectIndustry"] = None
        else:
            code = resolve_dict_code(raw_ind, dicts.get("industries", {}))
            if not code:
                errors.append(f"期望行业未命中 51job 行业字典: {raw_ind!r}")
            else:
                body["expectIndustry"] = code

    for p_keys, b_key, label in (
        (("minSalary", "salary_min"), "minSalary", "期望薪资下限"),
        (("maxSalary", "salary_max"), "maxSalary", "期望薪资上限"),
    ):
        hit, val = pick(patch, *p_keys)
        if hit:
            yuan = parse_salary_yuan(val)
            if yuan is None:
                errors.append(f"无效{label}: {val!r}")
            else:
                body[b_key] = yuan

    hit, val = pick(patch, "salaryMonth", "salary_months")
    if hit:
        m_val = normalize_months(val)
        if m_val is None:
            errors.append(f"无效薪资月数: {val!r}（须为 1~36 整数）")
        else:
            body["salaryMonth"] = m_val
    elif "salaryMonth" not in body or body.get("salaryMonth") in (None, ""):
        body["salaryMonth"] = 12

    require_fields(
        body,
        (("seekType", "工作类型"), ("expectArea", "期望城市"), ("expectFunction", "期望职位"), ("minSalary", "最低薪资"), ("maxSalary", "最高薪资")),
        errors,
    )
    if body.get("minSalary") and body.get("maxSalary") and int(body["minSalary"]) > int(body["maxSalary"]):
        errors.append("期望薪资下限不能大于上限")
    if base_id is not None:
        body["id"] = base_id
    return (None, errors) if errors else (body, [])

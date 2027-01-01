#!/usr/bin/env python3
"""牛客（知页）在线简历回传 · 标量与配置模块 Payload 构造器。

覆盖 7 个模块：base / target / introduction / custom / skill / hobby / postgraduate。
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
    IDENTITY_MAP,
    LOCKED_BASE_INFO_KEYS,
    MARITAL_MAP,
    POLITICAL_MAP,
    SEX_MAP,
    SKILL_LEVEL_ID_TO_META,
    SKILL_LEVEL_MAP,
    format_rich_text_html,
    lookup_city,
    make_base_location,
    parse_salary_k,
    to_ms_timestamp,
)
from nowcoder_common import (  # noqa: E402
    apply_rich_desc,
    parse_int_strict,
    pick,
    prepare_baseline,
    set_short_text,
    str_or_empty,
)

_LOCATION_REQUIRED_KEYS: tuple[str, ...] = (
    "provName", "provId", "cityName", "cityId",
    "districtName", "districtId", "detail", "name",
)


def _validate_base_location_dict(val: dict[str, Any], label: str, errors: list[str]) -> dict[str, Any] | None:
    missing = [k for k in _LOCATION_REQUIRED_KEYS if k not in val]
    if missing:
        errors.append(f"{label}省市对象缺少必填键: {', '.join(missing)}")
        return None
    prov_id = parse_int_strict(val.get("provId"), min_value=1)
    city_id = parse_int_strict(val.get("cityId"), min_value=1)
    dist_id = parse_int_strict(val.get("districtId"), min_value=0)
    if prov_id is None or city_id is None or dist_id is None:
        errors.append(f"{label}省市对象 ID 字段须为合法整数")
        return None
    prov_name = val.get("provName")
    city_name = val.get("cityName")
    dist_name = val.get("districtName")
    detail = val.get("detail")
    disp_name = val.get("name")
    if (
        not isinstance(prov_name, str) or not prov_name.strip()
        or not isinstance(city_name, str) or not city_name.strip()
        or not isinstance(disp_name, str) or not disp_name.strip()
        or not isinstance(dist_name, str)
        or not isinstance(detail, str)
    ):
        errors.append(f"{label}省市对象文本字段格式非法")
        return None
    return {
        "provName": prov_name.strip(),
        "provId": prov_id,
        "cityName": city_name.strip(),
        "cityId": city_id,
        "districtName": dist_name.strip(),
        "districtId": dist_id,
        "detail": detail.strip(),
        "name": disp_name.strip(),
    }


def _resolve_int_enum(raw: Any, mapping: dict[str, int]) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    parsed = parse_int_strict(raw, min_value=1)
    if parsed is not None:
        return parsed if parsed in set(mapping.values()) else None
    s = str(raw).strip()
    if not s:
        return None
    return mapping.get(s) or mapping.get(s.lower())


def build_base_info_payload(
    baseline: dict[str, Any],
    patch: dict[str, Any],
    flat_dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造基本信息（base）写回载荷：锁定手机/邮箱/头像，强制守护职场人 startWorkTime。"""
    errors: list[str] = []
    if not isinstance(baseline, dict):
        return None, ["基本信息底稿必须为官网完整 base.item 字典"]
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]

    base, _, ok = prepare_baseline(baseline, "基本信息", errors)
    if not ok:
        return None, errors

    for key in LOCKED_BASE_INFO_KEYS:
        if key in patch:
            errors.append(f"字段 {key} 属于账号绑定/头像锁定项，禁止自动修改")
    if errors:
        return None, errors

    body = copy.deepcopy(base)

    found, val = pick(patch, "userName", "name")
    if found:
        set_short_text(body, "userName", val, "姓名", 40, errors)

    for patch_keys, field_key, mapping, label in (
        (("sex", "gender"), "sex", SEX_MAP, "性别"),
        (("curIdentity", "identity"), "curIdentity", IDENTITY_MAP, "当前身份"),
        (("marital", "marital_status"), "marital", MARITAL_MAP, "婚姻状况"),
        (("political", "political_status"), "political", POLITICAL_MAP, "政治面貌"),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            code = _resolve_int_enum(val, mapping)
            if code is None:
                errors.append(f"未知{label}: {val!r}")
            else:
                body[field_key] = code

    for patch_keys, field_key, label in (
        (("birth", "birthday"), "birth", "出生日期"),
        (("startWorkTime", "work_start_date", "start_work_time"), "startWorkTime", "参加工作时间"),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            ts = to_ms_timestamp(val, allow_present=False)
            if ts is None:
                errors.append(f"{label}格式无法解析: {val!r}")
            else:
                body[field_key] = ts

    for patch_keys, field_key, label in (
        (("location", "city", "current_city"), "location", "当前所在地"),
        (("originLocation", "hometown", "native_place"), "originLocation", "籍贯"),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            if isinstance(val, dict):
                validated_loc = _validate_base_location_dict(val, label, errors)
                if validated_loc is not None:
                    body[field_key] = validated_loc
            else:
                rec = lookup_city(val, flat_dicts)
                if rec is None:
                    errors.append(f"{label}无法精确命中牛客官方省市码表: {val!r}")
                else:
                    body[field_key] = make_base_location(rec)

    for patch_keys, field_key, label, max_len in (
        (("nationality", "ethnicity"), "nationality", "民族", 20),
        (("wechat", "wechatId"), "wechat", "微信号", 60),
        (("qq",), "qq", "QQ号", 30),
        (("credentialName",), "credentialName", "证件名称", 30),
        (("credentialNum",), "credentialNum", "证件号", 40),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            set_short_text(body, field_key, val, label, max_len, errors)

    for patch_keys, field_key, label, lo, hi in (
        (("height",), "height", "身高(cm)", 100, 250),
        (("weight",), "weight", "体重(kg)", 30, 200),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            iv = parse_int_strict(val, min_value=1)
            if iv is None:
                errors.append(f"{label}须为整数: {val!r}")
            elif not (lo <= iv <= hi):
                errors.append(f"{label}超出合理范围 ({lo}~{hi}): {iv}")
            else:
                body[field_key] = iv

    # 2027-01 真机实测保护：职场人（curIdentity == 2）必须保留有效毫秒时间戳 startWorkTime
    raw_swt = body.get("startWorkTime")
    if body.get("curIdentity") == 2 and (
        isinstance(raw_swt, bool)
        or not isinstance(raw_swt, int)
        or to_ms_timestamp(raw_swt, allow_present=False) is None
    ):
        errors.append("当前身份为职场人（curIdentity=2）时必须携带有效 startWorkTime，防止服务端清空参加工作时间")

    return (None, errors) if errors else (body, [])


def build_target_payload(
    baseline: dict[str, Any],
    patch: dict[str, Any],
    flat_dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造求职意向（target）写回载荷，校验薪资范围 (min, 2*min] 与城市码表。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    base, _, ok = prepare_baseline(baseline, "求职意向", errors)
    if not ok:
        return None, errors
    body = copy.deepcopy(base)

    found_loc, val_loc = pick(patch, "targetLocationList", "cities", "expected_city", "city")
    if found_loc:
        raw_items = val_loc if isinstance(val_loc, list) else [val_loc]
        locs: list[dict[str, Any]] = []
        for item in raw_items:
            if isinstance(item, dict):
                cid = parse_int_strict(item.get("id"), min_value=1)
                cname = item.get("name")
                if cid is None or not isinstance(cname, str) or not cname.strip():
                    errors.append(f"期望城市对象缺少合法正整数 id 或 name: {item!r}")
                else:
                    locs.append({"id": cid, "name": cname.strip()})
            else:
                rec = lookup_city(item, flat_dicts)
                if rec is None:
                    errors.append(f"期望城市无法命中牛客官方码表: {item!r}")
                else:
                    locs.append({"id": int(rec["cityId"]), "name": str(rec["cityName"])})
        if locs:
            body["targetLocationList"] = locs

    found_pos, val_pos = pick(patch, "targetPositionList", "positions", "expected_role", "position")
    if found_pos:
        raw_pos = val_pos if isinstance(val_pos, list) else [val_pos]
        pos_list: list[dict[str, Any]] = []
        for item in raw_pos:
            if isinstance(item, dict):
                raw_pid = item.get("id", 0)
                pid = 0 if raw_pid in (None, "") else parse_int_strict(raw_pid, min_value=0)
                pname = item.get("name")
                if pid is None or not isinstance(pname, str) or not pname.strip():
                    errors.append(f"期望职位对象 id 或 name 非法: {item!r}")
                else:
                    pos_list.append({"id": pid, "name": pname.strip()})
            elif isinstance(item, str) and item.strip():
                pos_list.append({"id": 0, "name": item.strip()})
            else:
                errors.append(f"期望职位条目格式非法: {item!r}")
        if pos_list:
            body["targetPositionList"] = pos_list

    found_neg, val_neg = pick(patch, "salaryNegotiable", "negotiable")
    found_min, val_min = pick(patch, "targetMinSalary", "salary_min", "min_salary")
    found_max, val_max = pick(patch, "targetMaxSalary", "salary_max", "max_salary")

    if found_neg and val_neg in (True, 1, "1", "面议"):
        body["salaryNegotiable"] = 1
        body["targetMinSalary"] = "-1"
        body["targetMaxSalary"] = ""
    elif found_min or found_max:
        k_min = parse_salary_k(val_min) if found_min else parse_salary_k(body.get("targetMinSalary"))
        if k_min == -1:
            body["salaryNegotiable"] = 1
            body["targetMinSalary"] = "-1"
            body["targetMaxSalary"] = ""
        else:
            k_max = parse_salary_k(val_max) if found_max else parse_salary_k(body.get("targetMaxSalary"))
            if k_min is None or k_max is None or k_max == -1:
                errors.append(f"期望薪资须为 1~50k 整数或面议: min={val_min!r}, max={val_max!r}")
            elif k_max <= k_min or k_max > 2 * k_min:
                errors.append(f"牛客官网薪资上限须满足 (min, 2*min]（当前 {k_min}k~{k_max}k）")
            else:
                body["salaryNegotiable"] = 0
                body["targetMinSalary"] = str(k_min)
                body["targetMaxSalary"] = str(k_max)

    found_state, val_state = pick(patch, "targetState", "job_status")
    if found_state:
        set_short_text(body, "targetState", val_state, "求职状态", 400, errors)

    return (None, errors) if errors else (body, [])


def build_introduction_payload(
    baseline: dict[str, Any] | None,
    text: Any,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造自我评价（introduction）写回载荷。"""
    errors: list[str] = []
    base, _, ok = prepare_baseline(baseline, "自我评价", errors)
    if not ok:
        return None, errors
    html_str, err = format_rich_text_html(text, max_plain_len=9999)
    if err:
        return None, [f"自我评价{err}"]
    if not html_str:
        return None, ["自我评价正文不能为空"]
    body = copy.deepcopy(base)
    if baseline is None:
        body["id"] = -1
    body["desc"] = html_str
    body["boolContentRtf"] = 1
    return (None, errors) if errors else (body, [])


def build_custom_module_payload(
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造自定义模块（custom，如个人技能/论文发表等）写回载荷。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    base, _, ok = prepare_baseline(baseline, "自定义模块", errors)
    if not ok:
        return None, errors
    body = copy.deepcopy(base)
    if baseline is None:
        body["id"] = -1
    found_name, val_name = pick(patch, "name", "moduleName", "title")
    if found_name:
        set_short_text(body, "name", val_name, "自定义模块名称", 60, errors)
    apply_rich_desc(body, patch, ("desc", "content", "description"), "自定义模块正文", errors, required=True)
    return (None, errors) if errors else (body, [])


def build_skill_payload(
    baseline: dict[str, Any] | None,
    skills: list[dict[str, Any] | str],
    *,
    show_level: bool | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造技能熟练度（skill）整表对象载荷（{isShowSkillLevel, list}）。"""
    errors: list[str] = []
    if baseline is not None:
        if not isinstance(baseline, dict) or not isinstance(baseline.get("list"), list):
            return None, ["技能熟练度底稿必须为包含 list 数组的完整对象或 None"]
    if not isinstance(skills, list):
        return None, ["skills 必须为列表"]
    body = copy.deepcopy(baseline) if isinstance(baseline, dict) else {"isShowSkillLevel": 1, "list": []}
    if show_level is not None:
        body["isShowSkillLevel"] = 1 if show_level else 0
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(skills):
        if isinstance(raw, str):
            title = raw.strip()
            if not title:
                errors.append(f"第 {idx + 1} 项技能名称为空")
                continue
            items.append({"title": title, "levelId": 3, "levelName": "掌握", "levelPercent": 60})
            continue
        if not isinstance(raw, dict):
            errors.append(f"第 {idx + 1} 项技能格式非法")
            continue
        title = str_or_empty(raw.get("title") or raw.get("name")).strip()
        if not title:
            errors.append(f"第 {idx + 1} 项技能缺少名称")
            continue
        raw_lvl = raw.get("levelId") if raw.get("levelId") is not None else raw.get("level")
        parsed_lvl = parse_int_strict(raw_lvl, min_value=1)
        if raw_lvl is None or raw_lvl == "":
            lid, lname, lpct = 3, "掌握", 60
        elif parsed_lvl is not None and parsed_lvl in SKILL_LEVEL_ID_TO_META:
            lid = parsed_lvl
            lname, lpct = SKILL_LEVEL_ID_TO_META[lid]
        else:
            meta = SKILL_LEVEL_MAP.get(str(raw_lvl).strip())
            if meta is None:
                errors.append(f"第 {idx + 1} 项技能熟练度非法: {raw_lvl!r}")
                continue
            lid, lname, lpct = meta
        entry = {"title": title, "levelId": lid, "levelName": lname, "levelPercent": lpct}
        if isinstance(raw.get("id"), int) and not isinstance(raw.get("id"), bool) and raw["id"] > 0:
            entry["id"] = raw["id"]
        items.append(entry)
    body["list"] = items
    return (None, errors) if errors else (body, [])


def build_hobby_payload(
    baseline: dict[str, Any] | None,
    hobbies: list[str | dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造兴趣爱好（hobby）整表对象载荷（{list: [{title}]}）。"""
    errors: list[str] = []
    if baseline is not None:
        if not isinstance(baseline, dict) or not isinstance(baseline.get("list"), list):
            return None, ["兴趣爱好底稿必须为包含 list 数组的完整对象或 None"]
    if not isinstance(hobbies, list):
        return None, ["hobbies 必须为列表"]
    body = copy.deepcopy(baseline) if isinstance(baseline, dict) else {"list": []}
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(hobbies):
        title = raw.strip() if isinstance(raw, str) else (
            str_or_empty(raw.get("title") or raw.get("name")).strip() if isinstance(raw, dict) else ""
        )
        if not title:
            errors.append(f"第 {idx + 1} 项兴趣爱好为空")
            continue
        if len(title) > 100:
            errors.append(f"第 {idx + 1} 项兴趣爱好超过 100 字上限")
            continue
        items.append({"title": title})
    body["list"] = items
    return (None, errors) if errors else (body, [])


def build_postgraduate_payload(
    baseline: dict[str, Any] | None,
    patch: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造考研信息（postgraduate）写回载荷（新增须显式传 baseline=None；编辑底稿缺正整数 id 阻断）。"""
    errors: list[str] = []
    if not isinstance(patch, dict):
        return None, ["patch 必须为字典"]
    is_new = baseline is None
    base, _, ok = prepare_baseline(baseline, "考研信息", errors)
    if not ok:
        return None, errors
    body: dict[str, Any] = {"id": -1, "dscoreList": []} if is_new else copy.deepcopy(base)

    for patch_keys, field_key, label, max_len in (
        (("schoolName", "school"), "schoolName", "报考院校", 100),
        (("majorName", "major"), "majorName", "报考专业", 100),
        (("fscore", "total_score"), "fscore", "初试总分", 20),
    ):
        found, val = pick(patch, *patch_keys)
        if found:
            set_short_text(body, field_key, val, label, max_len, errors)

    found_ds, val_ds = pick(patch, "dscoreList", "subjects")
    if found_ds:
        if not isinstance(val_ds, list):
            errors.append("dscoreList 必须为科目成绩列表")
        else:
            parsed_ds: list[dict[str, str]] = []
            for item in val_ds:
                if not isinstance(item, dict) or not str_or_empty(item.get("name")).strip():
                    errors.append("dscoreList 条目必须包含有效科目 name")
                    continue
                parsed_ds.append({"name": str(item["name"]).strip(), "score": str_or_empty(item.get("score")).strip()})
            body["dscoreList"] = parsed_ds

    apply_rich_desc(body, patch, ("desc", "description"), "考研详情", errors, required=False)
    if not str_or_empty(body.get("schoolName")).strip():
        errors.append("缺少必填字段 schoolName（报考院校）")
    return (None, errors) if errors else (body, [])

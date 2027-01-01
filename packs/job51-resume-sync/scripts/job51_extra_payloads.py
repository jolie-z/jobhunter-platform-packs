#!/usr/bin/env python3
"""前程无忧 51job 在线简历回传 · 语言能力/专业技能/资格证书安全构造器。"""
from __future__ import annotations

import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from job51_codes import LANG_ABILITY_MAP, SKILL_ABILITY_MAP, lookup_code, norm_ym  # noqa: E402
from job51_common import pick, prepare_baseline, str_or_empty  # noqa: E402


def build_language_payload(
    baseline_lang: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 language 节点 languageAdd / languageEdit 载荷（编辑态强制校验并锁定原语种）。"""
    if not isinstance(patch, dict):
        return None, ["语言能力 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_lang, "语言能力", errors)
    if not ok:
        return None, errors

    langs = dicts.get("languages", {})
    code_to_entry = {str(e["code"]): (lname, e) for lname, e in langs.items() if isinstance(e, dict) and e.get("code")}
    base_code = str_or_empty(base.get("skillType")).strip()

    if baseline_lang is not None and (not base_code or base_code not in code_to_entry):
        errors.append("语言能力底稿缺少有效语种 skillType，无法校验编辑态语种锁定")

    hit_lang, raw_lang = pick(patch, "skillType", "language")
    if hit_lang:
        rl = str_or_empty(raw_lang).strip()
        if rl in code_to_entry:
            target_code = rl
        elif rl in langs:
            target_code = str(langs[rl]["code"])
        else:
            target_code = ""
            errors.append(f"语种未命中 51job 30 语种官方列表: {rl!r}")
        if baseline_lang is not None and target_code and target_code != base_code:
            errors.append("51job 编辑已有语言能力时语种字段锁定不可变更，如需新增请走新增入口")
        skill_code = target_code
    else:
        skill_code = base_code
        if baseline_lang is None and (not skill_code or skill_code not in code_to_entry):
            errors.append("缺少有效语种 skillType")

    hit_ab, raw_ab = pick(patch, "ability", "proficiency")
    if hit_ab:
        ra = str_or_empty(raw_ab).strip()
        ability = ra if ra in ("4", "5", "6") else LANG_ABILITY_MAP.get(ra, "")
        if not ability:
            errors.append(f"语言熟练度无效: {ra!r}（仅支持 4=简单沟通/读写、5=读写熟练、6=听说读写流利）")
    else:
        ability = str_or_empty(base.get("ability")).strip()
        if ability not in ("4", "5", "6"):
            errors.append(f"底稿语言熟练度无效: {ability!r}，请显式传入 4/5/6")

    cert_queries: list[dict[str, str]] = []
    if skill_code in code_to_entry:
        lang_name, lang_entry = code_to_entry[skill_code]
        cert_map = lang_entry.get("certs") or {}
        valid_cert_codes = set(cert_map.values())
        hit_c, raw_certs = pick(patch, "skillCertificationQueries", "certifications")
        src_certs = raw_certs if hit_c else (base.get("skillCertificationQueries") or [])
        if not isinstance(src_certs, list):
            errors.append("语言证书 certifications 须为列表")
        else:
            seen_c: set[str] = set()
            for c in src_certs:
                if isinstance(c, dict):
                    cc = str_or_empty(c.get("cert") or c.get("code")).strip()
                    cn = str_or_empty(c.get("certString") or c.get("name")).strip()
                    if not cc and cn:
                        cc = lookup_code(cn, cert_map) or ""
                else:
                    raw_s = str_or_empty(c).strip()
                    cc = raw_s if raw_s in valid_cert_codes else (lookup_code(raw_s, cert_map) or "")
                    cn = "" if raw_s in valid_cert_codes else raw_s
                if not cc or cc not in valid_cert_codes:
                    errors.append(f"语言证书未命中 {lang_name} 官方证书表: {c!r}")
                elif cc not in seen_c:
                    seen_c.add(cc)
                    cert_queries.append({"cert": cc, "certString": cn})

    if errors:
        return None, errors
    body: dict[str, Any] = {
        "skillType": skill_code,
        "ability": ability,
        "isEnglish": False,
        "skillCertificationQueries": cert_queries,
    }
    if base_id is not None:
        body["id"] = base_id
    return body, []


def build_skill_payload(
    baseline_sk: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 skills 节点 getSkillItAdd / getSkillItEdit 载荷（81 项官方 IT 技能库，熟练度 0/1/3/2）。"""
    if not isinstance(patch, dict):
        return None, ["专业技能 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_sk, "专业技能", errors)
    if not ok:
        return None, errors

    it_skills = dicts.get("it_skills", {})
    code_to_name = {str(v): k for k, v in it_skills.items()}

    hit_sk, raw_sk = pick(patch, "skillType", "skillName", "name")
    if hit_sk:
        rs = str_or_empty(raw_sk).strip()
        if rs.startswith("22"):
            errors.append(f"码值 {rs!r} 属于语言能力而非专业技能，请走 language 模块")
            skill_code, skill_name = "", ""
        elif rs in code_to_name:
            skill_code, skill_name = rs, code_to_name[rs]
        else:
            hit_code = lookup_code(rs, it_skills)
            if not hit_code:
                errors.append(f"技能未命中 51job 官方 IT 技能字典: {rs!r}")
                skill_code, skill_name = "", ""
            else:
                skill_code, skill_name = hit_code, code_to_name[hit_code]
    else:
        skill_code = str_or_empty(base.get("skillType")).strip()
        skill_name = code_to_name.get(skill_code) or str_or_empty(base.get("skillName") or base.get("skillTypeString")).strip()
        if not skill_code or skill_code not in code_to_name:
            errors.append("缺少有效官方 IT 技能 skillType")

    hit_ab, raw_ab = pick(patch, "ability", "level")
    if hit_ab:
        ra = str_or_empty(raw_ab).strip()
        ability = ra if ra in ("0", "1", "2", "3") else SKILL_ABILITY_MAP.get(ra, "")
        if not ability:
            errors.append(f"专业技能熟练度无效: {ra!r}（官方真值：0=精通、1=熟练、3=良好、2=一般）")
    else:
        ability = str_or_empty(base.get("ability")).strip()
        if ability not in ("0", "1", "2", "3"):
            errors.append(f"底稿专业技能熟练度无效: {ability!r}，请显式传入 0/1/3/2")

    if errors:
        return None, errors
    body: dict[str, Any] = {
        "skillType": skill_code,
        "skillName": skill_name,
        "ability": ability,
        "isEnglish": False,
    }
    if base_id is not None:
        body["id"] = base_id
    return body, []


def build_cert_payload(
    baseline_cert: dict[str, Any] | None,
    patch: dict[str, Any],
    dicts: dict[str, Any],
    *,
    current_count: int | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """构造 certifications 节点 getCertificatedd / getCertificateEdit 单条载荷（上限 20 条）。"""
    if not isinstance(patch, dict):
        return None, ["资格证书 patch 格式非法（须为对象）"]
    errors: list[str] = []
    base, base_id, ok = prepare_baseline(baseline_cert, "资格证书", errors)
    if not ok:
        return None, errors

    if baseline_cert is None:
        if not isinstance(current_count, int) or isinstance(current_count, bool) or current_count < 0:
            errors.append("新增资格证书必须显式传入非负整数 current_count 以校验 20 条上限")
        elif current_count >= 20:
            errors.append(f"51job 资格证书已达上限 20 条（当前 {current_count} 条），不可继续新增")

    certs = dicts.get("certs", {})
    code_to_name = {str(v): k for k, v in certs.items()}

    hit_c, raw_c = pick(patch, "cert", "certName", "name")
    if hit_c:
        rc = str_or_empty(raw_c).strip()
        if rc in code_to_name:
            cert_code, cert_name = rc, code_to_name[rc]
        else:
            hit_code = lookup_code(rc, certs)
            if not hit_code:
                errors.append(f"证书未命中 51job 官方证书字典(489 项): {rc!r}")
                cert_code, cert_name = "", ""
            else:
                cert_code, cert_name = hit_code, code_to_name[hit_code]
    else:
        cert_code = str_or_empty(base.get("cert")).strip()
        cert_name = code_to_name.get(cert_code) or str_or_empty(base.get("certName") or base.get("certString")).strip()
        if not cert_code or cert_code not in code_to_name:
            errors.append("缺少有效证书代码 cert")

    start_time = str_or_empty(base.get("startTime")).strip()
    hit_dt, raw_dt = pick(patch, "startTime", "date")
    if hit_dt:
        if str_or_empty(raw_dt).strip() == "":
            start_time = ""
        else:
            ym = norm_ym(raw_dt)
            if not ym or ym == "PRESENT":
                errors.append(f"无效获证时间: {raw_dt!r}（须为合法 YYYY-MM 或留空）")
            else:
                start_time = ym

    if errors:
        return None, errors
    body: dict[str, Any] = {
        "cert": cert_code,
        "certName": cert_name,
        "isEnglish": False,
        "startTime": start_time,
    }
    if base_id is not None:
        body["id"] = base_id
    return body, []

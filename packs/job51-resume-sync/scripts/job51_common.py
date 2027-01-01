#!/usr/bin/env python3
"""前程无忧 51job 在线简历回传 · Payload 构造共享校验与底稿合并工具。"""
from __future__ import annotations

import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from job51_codes import lookup_code, norm_ym  # noqa: E402

ADD_STRIP_KEYS: frozenset[str] = frozenset({
    "id", "resumeId", "accountId", "createTime", "updateTime",
    "complete", "moduleId", "logoUrl", "diagnosis",
})

_TRUE_WORDS = {"true", "1", "y", "yes", "是", "有", "全日制", "统招", "统招全日制", "实习", "实习经历"}
_FALSE_WORDS = {"false", "0", "n", "no", "否", "无", "非全日制", "非统招", "全职", "非实习"}


def str_or_empty(val: Any) -> str:
    return "" if val is None else str(val)


def pick(patch: dict[str, Any], *keys: str) -> tuple[bool, Any]:
    for k in keys:
        if k in patch:
            return True, patch[k]
    return False, None


def prepare_baseline(
    baseline: Any,
    label: str,
    errors: list[str],
) -> tuple[dict[str, Any], str | None, bool]:
    """校验底稿类型与非空 id。

    返回 `(base_dict, base_id, ok)`：
    - `baseline is None`（新增模式）返回 `({}, None, True)`
    - `baseline` 非 dict 时记录错误并返回 `({}, None, False)`，调用方须立即 fail-closed 返回
    - `baseline` 为 dict 但缺有效 `id` 时记录错误，仍返回 `(baseline, None, True)` 以便收集其余字段校验错误
    """
    if baseline is None:
        return {}, None, True
    if not isinstance(baseline, dict):
        errors.append(f"{label}底稿格式非法（须为对象或 None）")
        return {}, None, False
    bid = str_or_empty(baseline.get("id")).strip()
    if not bid:
        errors.append(f"{label}底稿缺少有效 id，禁止静默转为新增，请传入完整官网原条目")
        return baseline, None, True
    return baseline, bid, True


def init_entry_body(base: dict[str, Any], *, is_new: bool) -> dict[str, Any]:
    """复制底稿并移除只读/诊断键，新增模式剥离 id 等服务端生成键。"""
    body: dict[str, Any] = {k: v for k, v in base.items() if k != "diagnosis"}
    if is_new:
        for sk in ADD_STRIP_KEYS:
            body.pop(sk, None)
    return body


def set_short_text(
    body: dict[str, Any],
    key: str,
    val: Any,
    label: str,
    max_len: int,
    errors: list[str],
) -> None:
    """校验短文本长度，超限报错而非静默截断。"""
    clean = str_or_empty(val).strip()
    if len(clean) > max_len:
        errors.append(f"{label}超过 {max_len} 字上限（当前 {len(clean)} 字），请精简后再提交")
    else:
        body[key] = clean


def parse_bool_flag(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return bool(val) if val in (0, 1) else None
    if isinstance(val, str):
        key = val.strip().lower()
        if key in _TRUE_WORDS:
            return True
        if key in _FALSE_WORDS:
            return False
    return None


def require_fields(body: dict[str, Any], specs: tuple[tuple[str, str], ...], errors: list[str]) -> None:
    for key, label in specs:
        if body.get(key) in (None, ""):
            errors.append(f"缺少必填字段 {key}（{label}）")


def resolve_dict_code(raw: Any, mapping: dict[str, str], *, strip_city: bool = False) -> str | None:
    s = str_or_empty(raw).strip()
    if not s:
        return None
    if s in set(mapping.values()):
        return s
    return lookup_code(s, mapping, strip_city_suffix=strip_city)


def apply_date_range(
    body: dict[str, Any],
    patch: dict[str, Any],
    *,
    is_new: bool,
    allow_present_end: bool,
    start_label: str,
    end_label: str,
    errors: list[str],
) -> None:
    """统一归一化起止时间；新增模式按官网格式填充 *TimeString，更新模式一律剔除旧派生字符串。"""
    hit, val = pick(patch, "startTime", "start_date")
    if hit:
        ym = norm_ym(val)
        if not ym or ym == "PRESENT":
            errors.append(f"{start_label}无效（须为合法 YYYY-MM）")
        else:
            body["startTime"] = ym
            if is_new:
                body["startTimeString"] = ym.replace("-", ".")
            else:
                body.pop("startTimeString", None)

    hit, val = pick(patch, "endTime", "end_date")
    if hit:
        ym = norm_ym(val)
        if not ym:
            hint = "YYYY-MM 或 '至今'" if allow_present_end else "合法 YYYY-MM"
            errors.append(f"{end_label}无效（须传 {hint}）")
        elif ym == "PRESENT":
            if not allow_present_end:
                errors.append(f"{end_label}无效（51job 教育经历需具体 YYYY-MM）")
            else:
                body["endTime"] = None
                if is_new:
                    body["endTimeString"] = "至今"
                else:
                    body.pop("endTimeString", None)
        else:
            body["endTime"] = ym
            if is_new:
                body["endTimeString"] = ym.replace("-", ".")
            else:
                body.pop("endTimeString", None)

    start_val = body.get("startTime")
    end_val = body.get("endTime")
    if isinstance(start_val, str) and isinstance(end_val, str) and start_val and end_val and start_val > end_val:
        errors.append(f"{start_label}({start_val})不能晚于{end_label}({end_val})")

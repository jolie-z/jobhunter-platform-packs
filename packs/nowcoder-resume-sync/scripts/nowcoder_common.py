#!/usr/bin/env python3
"""牛客（知页）在线简历回传 · Payload 构造共享校验与底稿合并工具。"""
from __future__ import annotations

import copy
import os
import sys
from typing import Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from nowcoder_codes import format_rich_text_html, to_ms_timestamp  # noqa: E402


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
) -> tuple[dict[str, Any], int | None, bool]:
    """校验底稿类型与正整数 id。

    - `baseline is None`（新增模式）返回 `({}, None, True)`
    - `baseline` 非 dict 时记录错误并返回 `({}, None, False)`，调用方须立即 fail-closed 返回
    - `baseline` 为 dict 但缺有效正整数 `id` 时记录错误，防止服务端把编辑静默转成新增写重
    """
    if baseline is None:
        return {}, None, True
    if not isinstance(baseline, dict):
        errors.append(f"{label}底稿格式非法（须为对象或 None）")
        return {}, None, False
    raw_id = baseline.get("id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id <= 0:
        errors.append(f"{label}底稿缺少有效正整数 id，禁止静默转为新增，请传入完整官网原条目")
        return {}, None, False
    return copy.deepcopy(baseline), raw_id, True


def parse_int_strict(val: Any, *, min_value: int = 0) -> int | None:
    """严格解析整数（拒绝 bool、浮点及非 ASCII/非数字字符串如 '²'）。"""
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val >= min_value else None
    if isinstance(val, str):
        s = val.strip()
        if s.isascii() and s.isdigit():
            iv = int(s)
            return iv if iv >= min_value else None
    return None


def set_short_text(
    body: dict[str, Any],
    key: str,
    val: Any,
    label: str,
    max_len: int,
    errors: list[str],
) -> None:
    clean = str_or_empty(val).strip()
    if len(clean) > max_len:
        errors.append(f"{label}超过 {max_len} 字上限（当前 {len(clean)} 字），请精简后再提交")
    else:
        body[key] = clean


def apply_rich_desc(
    body: dict[str, Any],
    patch: dict[str, Any],
    keys: tuple[str, ...],
    label: str,
    errors: list[str],
    *,
    required: bool = False,
    max_len: int = 9999,
) -> None:
    found, val = pick(patch, *keys)
    if found:
        html_str, err = format_rich_text_html(val, max_plain_len=max_len)
        if err:
            errors.append(f"{label}{err}")
            return
        body["desc"] = html_str or ""
        body["boolContentRtf"] = 1
    if required and not str_or_empty(body.get("desc")).strip():
        errors.append(f"缺少必填字段 desc（{label}）")


def apply_date_range(
    body: dict[str, Any],
    patch: dict[str, Any],
    *,
    allow_present_end: bool,
    start_label: str,
    end_label: str,
    errors: list[str],
    require_end: bool = True,
) -> None:
    found_s, val_s = pick(patch, "startTime", "start_date", "startDate")
    if found_s:
        ts = to_ms_timestamp(val_s, allow_present=False)
        if ts is None:
            errors.append(f"{start_label}格式无法解析: {val_s!r}")
        else:
            body["startTime"] = ts
    else:
        existing_s = body.get("startTime")
        if (
            isinstance(existing_s, bool)
            or not isinstance(existing_s, int)
            or to_ms_timestamp(existing_s, allow_present=False) is None
        ):
            errors.append(f"缺少有效必填字段 startTime（{start_label}）")

    found_e, val_e = pick(patch, "endTime", "end_date", "endDate")
    if found_e:
        ts_e = to_ms_timestamp(val_e, allow_present=allow_present_end)
        if ts_e is None:
            errors.append(f"{end_label}格式无法解析或不允许为至今: {val_e!r}")
        else:
            body["endTime"] = ts_e
    elif require_end:
        existing_e = body.get("endTime")
        valid_e = (
            not isinstance(existing_e, bool)
            and isinstance(existing_e, int)
            and to_ms_timestamp(existing_e, allow_present=allow_present_end) is not None
        )
        if not valid_e:
            errors.append(f"缺少有效必填字段 endTime（{end_label}）")

    s_ts = body.get("startTime")
    e_ts = body.get("endTime")
    if (
        not isinstance(s_ts, bool)
        and isinstance(s_ts, int)
        and not isinstance(e_ts, bool)
        and isinstance(e_ts, int)
        and e_ts != -1
        and e_ts < s_ts
    ):
        errors.append(f"{end_label}不能早于{start_label}")


def require_non_empty(body: dict[str, Any], specs: tuple[tuple[str, str], ...], errors: list[str]) -> None:
    for key, label in specs:
        val = body.get(key)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors.append(f"缺少必填字段 {key}（{label}）")


def wrap_save_request(
    resume_id: str,
    module_type: str,
    item: dict[str, Any],
    *,
    i18n_id: int = 1,
) -> dict[str, Any]:
    """组装统一 saveOrUpdate 请求体（不含任何删除语义）。"""
    rid = str(resume_id or "").strip()
    mt = str(module_type or "").strip()
    if not rid or not mt:
        raise ValueError("resume_id 与 module_type 均不能为空")
    if not isinstance(item, dict):
        raise ValueError("item 必须为字典对象")
    return {
        "resumeId": rid,
        "moduleType": mt,
        "item": item,
        "i18nId": int(i18n_id),
    }

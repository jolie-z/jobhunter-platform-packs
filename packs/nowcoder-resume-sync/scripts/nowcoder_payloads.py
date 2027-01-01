#!/usr/bin/env python3
"""牛客（知页）在线简历回传（nowcoder-resume-sync）全 15 模块安全 Payload 构造统一入口。"""
from __future__ import annotations

import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from nowcoder_common import wrap_save_request  # noqa: E402, F401
from nowcoder_profile_payloads import (  # noqa: E402, F401
    build_base_info_payload,
    build_custom_module_payload,
    build_hobby_payload,
    build_introduction_payload,
    build_postgraduate_payload,
    build_skill_payload,
    build_target_payload,
)
from nowcoder_section_payloads import (  # noqa: E402, F401
    SIMPLE_RECORD_MODULES,
    build_edu_exp_payload,
    build_edu_experience_payload,
    build_project_exp_payload,
    build_simple_record_payload,
    build_work_exp_payload,
    merge_project_3_to_1,
)

__all__ = [
    "SIMPLE_RECORD_MODULES",
    "build_base_info_payload",
    "build_custom_module_payload",
    "build_edu_exp_payload",
    "build_edu_experience_payload",
    "build_hobby_payload",
    "build_introduction_payload",
    "build_postgraduate_payload",
    "build_project_exp_payload",
    "build_simple_record_payload",
    "build_skill_payload",
    "build_target_payload",
    "build_work_exp_payload",
    "merge_project_3_to_1",
    "wrap_save_request",
]

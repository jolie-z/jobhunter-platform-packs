#!/usr/bin/env python3
"""猎聘在线简历回传（liepin-resume-sync）10 大模块安全 Payload 构造统一入口。"""
from __future__ import annotations

import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from liepin_profile_payloads import (  # noqa: E402, F401
    build_base_info_payload,
    build_credential_payload,
    build_job_want_payload,
    build_language_payload,
    build_skill_tags_payload,
    build_text_module_payload,
)
from liepin_section_payloads import (  # noqa: E402, F401
    build_edu_exp_payload,
    build_project_exp_payload,
    build_work_exp_payload,
)

__all__ = [
    "build_base_info_payload",
    "build_credential_payload",
    "build_edu_exp_payload",
    "build_job_want_payload",
    "build_language_payload",
    "build_project_exp_payload",
    "build_skill_tags_payload",
    "build_text_module_payload",
    "build_work_exp_payload",
]

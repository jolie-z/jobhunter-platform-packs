#!/usr/bin/env python3
"""前程无忧 51job 在线简历回传（job51-resume-sync）9 大模块安全 Payload 构造统一入口。"""
from __future__ import annotations

import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from job51_extra_payloads import (  # noqa: E402, F401
    build_cert_payload,
    build_language_payload,
    build_skill_payload,
)
from job51_profile_payloads import (  # noqa: E402, F401
    build_base_info_payload,
    build_intention_payload,
    build_self_intro_payload,
)
from job51_section_payloads import (  # noqa: E402, F401
    build_edu_exp_payload,
    build_project_exp_payload,
    build_work_exp_payload,
)

__all__ = [
    "build_base_info_payload",
    "build_cert_payload",
    "build_edu_exp_payload",
    "build_intention_payload",
    "build_language_payload",
    "build_project_exp_payload",
    "build_self_intro_payload",
    "build_skill_payload",
    "build_work_exp_payload",
]

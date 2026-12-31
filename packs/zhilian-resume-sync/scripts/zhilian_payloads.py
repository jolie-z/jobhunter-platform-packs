#!/usr/bin/env python3
"""智联招聘在线简历回传（zhilian-resume-sync）11 大模块安全 Payload 构造统一入口。"""
from __future__ import annotations

import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from zhilian_profile_payloads import (  # noqa: E402, F401
    build_certificate_payload,
    build_job_status_payload,
    build_language_payload,
    build_pro_skill_payload,
    build_profile_payload,
    build_self_eval_payload,
    build_wanna_payload,
)
from zhilian_section_payloads import (  # noqa: E402, F401
    build_edu_exp_payload,
    build_project_exp_payload,
    build_training_exp_payload,
    build_work_exp_payload,
)

__all__ = [
    "build_certificate_payload",
    "build_edu_exp_payload",
    "build_job_status_payload",
    "build_language_payload",
    "build_pro_skill_payload",
    "build_profile_payload",
    "build_project_exp_payload",
    "build_self_eval_payload",
    "build_training_exp_payload",
    "build_wanna_payload",
    "build_work_exp_payload",
]

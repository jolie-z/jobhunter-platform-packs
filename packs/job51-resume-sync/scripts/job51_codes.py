#!/usr/bin/env python3
"""前程无忧 51job 在线简历回传（job51-resume-sync）码表查询与格式归一化助手。

纯 Python 标准库实现，不依赖 JobHunter 后端源码路径，随 Skill 自包含分发。
查码未命中或歧义时一律返回 None（绝不做泛化子串猜测或瞎填默认码）。
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
from typing import Any

DEFAULT_DICT_PATH = Path(__file__).resolve().parent.parent / "references" / "job51_flat_dicts.json"

# 2026-12 真机提取自 51job PCResume / dictStore 并实测验证通过的官方枚举真值
IDENTITY_MAP: dict[str, str] = {
    "职场人": "1",
    "在职": "1",
    "在校生": "2",
    "学生": "2",
}

# 职场人求职状态（PCBaseInfo.allCurrentSition, type=1）
PRO_STATUS_MAP: dict[str, str] = {
    "离职-周内到岗": "1",
    "离职-随时到岗": "1",
    "离职-正在找工作": "1",
    "离职": "1",
    "在职-月内到岗": "2",
    "在职-正在找工作": "2",
    "在职-急寻新工作": "2",
    "在职-观望机会": "3",
    "在职-考虑机会": "3",
    "在职-看看机会": "3",
    "在职-暂不考虑": "3",
}

# 学生求职状态（PCBaseInfo.allCurrentSition, type=2）
STUDENT_STATUS_MAP: dict[str, str] = {
    "周内到岗": "4",
    "周内到岗（学生）": "4",
    "月内到岗": "5",
    "月内到岗（学生）": "5",
    "观望机会": "6",
    "观望机会（学生）": "6",
}

# 政治面貌官方真值（dictStore.d_politics —— 注意 06=中共预备党员，05=普通公民/群众）
POLITICAL_MAP: dict[str, str] = {
    "中共党员": "01",
    "党员": "01",
    "共青团员": "02",
    "团员": "02",
    "民主党派人士": "03",
    "民主党派": "03",
    "无党派民主人士": "04",
    "无党派人士": "04",
    "普通公民": "05",
    "群众": "05",
    "中共预备党员": "06",
    "预备党员": "06",
}

# 学历官方真值（EducationalExperience.options8 —— MBA/EMBA 另设 isMba=True）
DEGREE_MAP: dict[str, str] = {
    "初中及以下": "1",
    "初中": "1",
    "高中": "2",
    "中技/中专": "4",
    "中专/中技": "4",
    "中专": "4",
    "中技": "4",
    "大专": "5",
    "专科": "5",
    "大学专科": "5",
    "本科": "6",
    "大学本科": "6",
    "硕士": "7",
    "硕士研究生": "7",
    "研究生": "7",
    "博士": "8",
    "博士研究生": "8",
}

WORK_TYPE_MAP: dict[str, str] = {
    "全职": "0",
    "兼职": "1",
    "实习": "2",
}

# IT 技能熟练度官方真值（真机核验：0=精通, 1=熟练, 3=良好, 2=一般）
SKILL_ABILITY_MAP: dict[str, str] = {
    "精通": "0",
    "熟练": "1",
    "一般": "2",
    "良好": "3",
}

# 语言能力熟练度官方真值（LanguageAbility.abilityOptions）
LANG_ABILITY_MAP: dict[str, str] = {
    "简单沟通/读写": "4",
    "一般": "4",
    "基础沟通": "4",
    "读写熟练": "5",
    "良好": "5",
    "熟练": "5",
    "听说读写流利": "6",
    "精通": "6",
    "流利": "6",
}

# 实名 / 绑定锁定字段：51job 实名账号改姓名/性别/生日报 100004，手机/邮箱走独立验证弹窗
LOCKED_BASE_INFO_KEYS: frozenset[str] = frozenset({
    "cName", "name", "realName", "sex", "gender", "birthday", "birth",
    "mobile", "phone", "email", "avatar", "avatarUrl", "photo",
})


def load_flat_dicts(dict_path: str | Path = DEFAULT_DICT_PATH) -> dict[str, Any]:
    """加载随 Skill 打包的精简扁平字典。"""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("job51_flat_dicts.json 格式错误：根节点必须为对象")
    return data


def norm_ym(value: Any) -> str | None:
    """将年月归一化为 'YYYY-MM'，'至今'/present/current 转为 'PRESENT'；非法返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    v = str(value).strip()
    if not v:
        return None
    if v.lower() in ("至今", "现在", "今", "present", "current", "999999", "9999-99"):
        return "PRESENT"
    if "T" in v:
        v = v.split("T", 1)[0]
    m = re.search(r"(\d{4})\s*[-./年]\s*(\d{1,2})", v)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return f"{year:04d}-{month:02d}"
        return None
    digits = re.sub(r"\D", "", v)
    if len(digits) == 6:
        year, month = int(digits[:4]), int(digits[4:6])
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return f"{year:04d}-{month:02d}"
        return None
    if len(digits) == 4:
        year = int(digits)
        if 1900 <= year <= 2100:
            return f"{year:04d}-01"
    return None


def parse_salary_yuan(value: Any) -> int | None:
    """将薪资归一化为正整数元（如 15k -> 15000，2.5万 -> 25000，25000 -> 25000）。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value) or value <= 0:
            return None
        return int(round(value * 1000)) if value < 100 else int(round(value))
    s = str(value).strip().lower()
    if not s:
        return None
    m_wan = re.search(r"(\d+(?:\.\d+)?)\s*万", s)
    if m_wan:
        val = float(m_wan.group(1)) * 10000
        return int(round(val)) if val > 0 else None
    m_k = re.search(r"(\d+(?:\.\d+)?)\s*[k千]", s)
    if m_k:
        val = float(m_k.group(1)) * 1000
        return int(round(val)) if val > 0 else None
    m_num = re.search(r"\d+(?:\.\d+)?", s)
    if m_num:
        raw = float(m_num.group(0))
        if not math.isfinite(raw) or raw <= 0:
            return None
        return int(round(raw * 1000)) if raw < 100 else int(round(raw))
    return None


def normalize_months(value: Any, *, min_m: int = 1, max_m: int = 36) -> int | None:
    """规范化薪资月数为合法整数（1~36），拒绝 bool / 超范围。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if min_m <= value <= max_m else None
    s = str(value).strip()
    m = re.fullmatch(r"(\d+)(?:\s*薪|\s*个月)?", s)
    if not m:
        return None
    num = int(m.group(1))
    return num if min_m <= num <= max_m else None


def lookup_code(
    name: str,
    mapping: dict[str, str],
    *,
    strip_city_suffix: bool = False,
) -> str | None:
    """严格精确查码：精确 -> 忽略空白大小写 -> 括号缩写唯一精确 -> 拆段唯一精确；绝不做泛化子串猜测。"""
    clean = str(name or "").strip()
    if not clean:
        return None

    candidates = [clean]
    if strip_city_suffix and clean.endswith("市") and len(clean) >= 3:
        candidates.append(clean[:-1])

    for cand in candidates:
        if cand in mapping:
            return str(mapping[cand]).strip()
        norm_target = re.sub(r"\s+", "", cand).lower()
        for k, v in mapping.items():
            if re.sub(r"\s+", "", k).lower() == norm_target:
                return str(v).strip()

    norm_main = re.sub(r"\s+", "", clean).lower()
    paren_hits: set[str] = set()
    for k, v in mapping.items():
        for abbr in re.findall(r"[（(]([^（）()]+)[）)]", k):
            if re.sub(r"\s+", "", abbr).lower() == norm_main:
                paren_hits.add(str(v).strip())
    if len(paren_hits) == 1:
        return next(iter(paren_hits))
    if len(paren_hits) > 1:
        return None

    seg_hits: set[str] = set()
    for seg in (s.strip() for s in re.split(r"[（()）/／、,，\s]+", clean) if len(s.strip()) >= 2):
        if seg in mapping:
            seg_hits.add(str(mapping[seg]).strip())
    if len(seg_hits) == 1:
        return next(iter(seg_hits))
    return None


def _emit_output(payload: dict[str, Any], output_path: str | None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered.strip())


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="前程无忧 51job 在线简历码表查询助手")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lu = sub.add_parser("lookup", help="查询 51job 城市/行业/职能/技能/证书/公司规模与性质码")
    p_lu.add_argument(
        "--kind",
        required=True,
        choices=["cities", "industries", "jobs", "it_skills", "certs", "company_sizes", "company_types"],
    )
    p_lu.add_argument("--name", required=True)
    p_lu.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lu.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    p_lg = sub.add_parser("lookup-lang", help="查询 51job 语种与语言证书码")
    p_lg.add_argument("--language", required=True)
    p_lg.add_argument("--dict-file", default=str(DEFAULT_DICT_PATH))
    p_lg.add_argument("--output", default="", help="可选：将查询结果 JSON 写入指定文件")

    args = parser.parse_args(argv)
    dicts = load_flat_dicts(args.dict_file)
    if args.cmd == "lookup":
        code = lookup_code(args.name, dicts.get(args.kind, {}), strip_city_suffix=(args.kind == "cities"))
        _emit_output({"kind": args.kind, "name": args.name, "code": code}, args.output or None)
        return 0 if code else 1
    if args.cmd == "lookup-lang":
        entry = dicts.get("languages", {}).get(args.language)
        if entry:
            _emit_output({"language": args.language, **entry}, args.output or None)
            return 0
        _emit_output({"language": args.language, "code": None}, args.output or None)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

"""zhilian-resume-sync 平台包契约与 helper 单测（零第三方依赖）。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent.parent / "packs" / "zhilian-resume-sync"
SCRIPTS_DIR = PACK_DIR / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class ZhilianResumeSyncPackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = _load("zhilian_codes", SCRIPTS_DIR / "zhilian_codes.py")
        _load("zhilian_section_payloads", SCRIPTS_DIR / "zhilian_section_payloads.py")
        _load("zhilian_profile_payloads", SCRIPTS_DIR / "zhilian_profile_payloads.py")
        cls.payloads = _load("zhilian_payloads", SCRIPTS_DIR / "zhilian_payloads.py")
        cls.dicts = cls.codes.load_flat_dicts()

    def test_dicts_and_normalizers(self) -> None:
        self.assertEqual(self.dicts["cities"]["广州"], "763")
        self.assertEqual(self.dicts["city_to_province"]["763"], "548")
        self.assertEqual(self.dicts["certs"]["大学英语六级"], "20")
        self.assertEqual(self.codes.lookup_code("工程师", self.dicts["jobs"]), None)
        self.assertEqual(self.codes.norm_ym_ms_fmt("至今"), (0, "1970/01/01 08:00:00", True))
        self.assertEqual(self.codes.normalize_use_months("2年"), "24")
        self.assertEqual(self.codes.parse_salary_yuan("2.5万"), 25000)

    def test_cli_output_file_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "lookup.json"
            rc = self.codes._cli(["lookup", "--kind", "cities", "--name", "深圳", "--output", str(out_file)])
            self.assertEqual(rc, 0)
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(parsed["code"], "765")
            self.assertEqual(parsed["province_code"], "548")

    def test_payload_guards(self) -> None:
        base_profile = {
            "path": "Profile[0]", "name": "测试用户", "gender": 2, "currentIdentity": "2",
            "birthyear": "1996", "birthmonth": "7", "currentProvince": "548", "currentCity": "763",
            "currentStatus": "2", "foreign": False,
        }
        p_ok, e_ok = self.payloads.build_profile_payload(
            base_profile, {"city": "深圳", "political_status": "中共党员", "job_status": "在职-看看机会"}, self.dicts
        )
        self.assertEqual(e_ok, [])
        self.assertEqual(p_ok["currentCity"], "765")
        self.assertEqual(p_ok["politicalAffiliation"], "1")
        self.assertEqual(p_ok["currentStatus"], "4")

        # 锁定字段与国外/国内矛盾拦截
        self.assertIsNone(self.payloads.build_profile_payload(base_profile, {"name": "改名"}, self.dicts)[0])
        self.assertIsNone(self.payloads.build_profile_payload(base_profile, {"foreign": False, "city": "国外"}, self.dicts)[0])

        # 全职 3/3 上限拦截与缺 path 底稿 fail-closed
        self.assertIsNone(
            self.payloads.build_wanna_payload(
                None, {"position": "全栈工程师", "city": "广州", "salary_min": "15k", "salary_max": "25k"},
                self.dicts, current_fulltime_count=3,
            )[0]
        )
        self.assertIsNone(
            self.payloads.build_certificate_payload({"certUserdefName": "大学英语六级"}, {"name": "自定义"}, self.dicts)[0]
        )

        # 官方学历码真值（MBA=10 / 中专中技=12）
        p_edu, e_edu = self.payloads.build_edu_exp_payload(
            None,
            {
                "school": "示例大学", "degree": "MBA/EMBA", "is_tongzhao": True,
                "overseas_experience": False, "has_degree_cert": True,
                "start_date": "2020-09", "end_date": "2022-06",
            },
        )
        self.assertEqual(e_edu, [])
        self.assertEqual(p_edu["eduBackground"], "10")


if __name__ == "__main__":
    unittest.main()

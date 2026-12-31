"""liepin-resume-sync 平台包契约与 helper 单测（零第三方依赖）。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent.parent / "packs" / "liepin-resume-sync"
SCRIPTS_DIR = PACK_DIR / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class LiepinResumeSyncPackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = _load("liepin_codes", SCRIPTS_DIR / "liepin_codes.py")
        _load("liepin_section_payloads", SCRIPTS_DIR / "liepin_section_payloads.py")
        _load("liepin_profile_payloads", SCRIPTS_DIR / "liepin_profile_payloads.py")
        cls.payloads = _load("liepin_payloads", SCRIPTS_DIR / "liepin_payloads.py")
        cls.dicts = cls.codes.load_flat_dicts()

    def test_dicts_and_normalizers(self) -> None:
        self.assertEqual(self.dicts["cities"]["深圳"], "050090")
        self.assertEqual(self.dicts["certs"]["大学英语六级"], "C0002")
        self.assertEqual(self.codes.norm_ymd("19960708"), "19960708")
        self.assertIsNone(self.codes.norm_ymd("1996-02-31"))
        self.assertEqual(self.codes.parse_salary_yuan(2.5), 2500)
        self.assertEqual(self.codes.parse_salary_yuan("2.5万"), 25000)

    def test_cli_output_file_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "lookup.json"
            rc = self.codes._cli(["lookup", "--kind", "cities", "--name", "深圳", "--output", str(out_file)])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out_file.read_text(encoding="utf-8"))["code"], "050090")

    def test_payload_guards(self) -> None:
        base_work = {
            "id": "w1", "compName": "示例科技", "title": "研发", "dept": "",
            "dqCode": "050020", "industryCode": "H0017", "jobtitleCode": "N000141",
            "duty": "负责核心平台开发与高可用稳定性建设工作。", "start": "202201", "end": "999999",
            "workType": 1, "shieldComp": True, "report": "", "subordinate": "", "salaryMonths": "",
        }
        p_locked, e_locked = self.payloads.build_work_exp_payload("r1", base_work, {"shieldComp": False}, self.dicts)
        self.assertIsNone(p_locked)
        self.assertTrue(e_locked)

        p_unlocked, e_unlocked = self.payloads.build_work_exp_payload(
            "r1", base_work, {"shieldComp": "否"}, self.dicts, allow_shield_change=True
        )
        self.assertEqual(e_unlocked, [])
        self.assertIs(p_unlocked["shieldComp"], False)

        # other_cities 字符串切分与证书 JSON 字符串输出
        p_jw, e_jw = self.payloads.build_job_want_payload(
            "r1",
            {"id": "j1", "dqCode": "050020", "jobtitleCode": "N000141", "wantSalaryLow": 20000, "wantSalaryHigh": 30000, "wantSalaryMonths": 14, "industryCodes": ["H0017"]},
            {"other_cities": "上海、深圳"},
            self.dicts,
        )
        self.assertEqual(e_jw, [])
        self.assertEqual(p_jw["otherExpectDqCodes"], ["020", "050090"])

        p_cred, e_cred = self.payloads.build_credential_payload("r1", {"codes": ["C0002"]}, ["大学英语四级"], self.dicts)
        self.assertEqual(e_cred, [])
        self.assertEqual(json.loads(p_cred["credentialCodes"]), ["C0002", "C0001"])


if __name__ == "__main__":
    unittest.main()

"""job51-resume-sync 平台包契约与 helper 单测（零第三方依赖）。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent.parent / "packs" / "job51-resume-sync"
SCRIPTS_DIR = PACK_DIR / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class Job51ResumeSyncPackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = _load("job51_codes", SCRIPTS_DIR / "job51_codes.py")
        _load("job51_common", SCRIPTS_DIR / "job51_common.py")
        _load("job51_section_payloads", SCRIPTS_DIR / "job51_section_payloads.py")
        _load("job51_profile_payloads", SCRIPTS_DIR / "job51_profile_payloads.py")
        _load("job51_extra_payloads", SCRIPTS_DIR / "job51_extra_payloads.py")
        cls.payloads = _load("job51_payloads", SCRIPTS_DIR / "job51_payloads.py")
        cls.dicts = cls.codes.load_flat_dicts()

    def test_dicts_and_normalizers(self) -> None:
        self.assertEqual(self.dicts["cities"]["广州"], "030200")
        self.assertEqual(self.dicts["cities"]["深圳"], "040000")
        self.assertEqual(self.dicts["it_skills"]["Python"], "0413")
        self.assertEqual(self.dicts["certs"]["C1驾照"], "0815")
        self.assertEqual(self.dicts["languages"]["英语"]["code"], "2201")
        self.assertIsNone(self.codes.lookup_code("工程师", self.dicts["jobs"]))
        self.assertEqual(self.codes.norm_ym("至今"), "PRESENT")
        self.assertEqual(self.codes.parse_salary_yuan("2.5万"), 25000)
        self.assertEqual(self.codes.normalize_months("14薪"), 14)

    def test_cli_output_file_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "lookup.json"
            rc = self.codes._cli(["lookup", "--kind", "cities", "--name", "深圳", "--output", str(out_file)])
            self.assertEqual(rc, 0)
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(parsed["code"], "040000")

    def test_payload_guards(self) -> None:
        base_ai = {
            "cName": "测试用户", "sex": "1", "birthday": "1996-07-01",
            "workYearMonth": "2019-07", "workYear": "2019", "personAsLabel": "1",
            "politicsStatus": "05", "area": {"id": "030200", "label": "广州"},
            "household": {"id": "030200", "label": "广州"},
            "currentSituation": "1", "newCurrentSituation": "1", "wechatId": "wx_demo",
        }
        p_ok, e_ok = self.payloads.build_base_info_payload(
            base_ai,
            {"city": "深圳市", "political_status": "中共预备党员", "job_status": "在职-观望机会"},
            self.dicts,
        )
        self.assertEqual(e_ok, [])
        self.assertEqual(p_ok["area"], "040000")
        self.assertEqual(p_ok["politicsStatus"], "06")
        self.assertEqual(p_ok["currentSituation"], "3")

        # 实名锁定与非法状态拦截
        self.assertIsNone(self.payloads.build_base_info_payload(base_ai, {"cName": "改名"}, self.dicts)[0])
        self.assertIsNone(self.payloads.build_base_info_payload(base_ai, {"currentSituation": "0"}, self.dicts)[0])

        # 3 条求职意向 / 20 条证书上限 & 非 dict 底稿 fail-closed
        self.assertIsNone(
            self.payloads.build_intention_payload(
                None,
                {"seekType": "全职", "city": "广州", "position": "全栈工程师", "salary_min": "15k", "salary_max": "25k"},
                self.dicts,
                current_count=3,
            )[0]
        )
        self.assertIsNone(self.payloads.build_cert_payload(None, {"name": "C1驾照"}, self.dicts, current_count=20)[0])
        self.assertIsNone(self.payloads.build_work_exp_payload("bad_baseline", {}, self.dicts)[0])

        # 教育 MBA 切回本科清除 isMba，IT 技能 3=良好
        p_ed, e_ed = self.payloads.build_edu_exp_payload(
            {
                "id": "ed_1", "schoolName": "示例大学", "degree": "7", "isMba": True,
                "isFullTime": True, "isOverseas": False, "startTime": "2020-09", "endTime": "2022-06",
            },
            {"degree": "本科"},
        )
        self.assertEqual(e_ed, [])
        self.assertEqual(p_ed["degree"], "6")
        self.assertFalse(p_ed["isMba"])

        p_sk, e_sk = self.payloads.build_skill_payload(None, {"name": "Python", "level": "良好"}, self.dicts)
        self.assertEqual(e_sk, [])
        self.assertEqual(p_sk["skillType"], "0413")
        self.assertEqual(p_sk["ability"], "3")


if __name__ == "__main__":
    unittest.main()

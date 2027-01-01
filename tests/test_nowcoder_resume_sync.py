"""nowcoder-resume-sync 平台包契约与 helper 单测（零第三方依赖）。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent.parent / "packs" / "nowcoder-resume-sync"
SCRIPTS_DIR = PACK_DIR / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class NowcoderResumeSyncPackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codes = _load("nowcoder_codes", SCRIPTS_DIR / "nowcoder_codes.py")
        _load("nowcoder_common", SCRIPTS_DIR / "nowcoder_common.py")
        _load("nowcoder_profile_payloads", SCRIPTS_DIR / "nowcoder_profile_payloads.py")
        _load("nowcoder_section_payloads", SCRIPTS_DIR / "nowcoder_section_payloads.py")
        cls.payloads = _load("nowcoder_payloads", SCRIPTS_DIR / "nowcoder_payloads.py")
        cls.dicts = cls.codes.load_flat_dicts()

    def test_dicts_and_normalizers(self) -> None:
        self.assertEqual(self.codes.lookup_city("广州", self.dicts)["cityId"], 440100)
        self.assertEqual(self.codes.lookup_city("北京市", self.dicts)["cityId"], 110100)
        self.assertEqual(self.codes.lookup_city("香港", self.dicts)["cityId"], 810000)
        self.assertIsNone(self.codes.lookup_city("不存在的火星城XYZ", self.dicts))
        self.assertEqual(self.codes.to_ms_timestamp("2019-07"), 1561910400000)
        self.assertEqual(self.codes.to_ms_timestamp("至今", allow_present=True), -1)
        self.assertIsNone(self.codes.to_ms_timestamp("1800-01-01"))
        self.assertEqual(self.codes.parse_salary_k("2.5万"), 25)
        self.assertEqual(self.codes.parse_salary_k("面议"), -1)

    def test_cli_output_file_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "lookup.json"
            rc = self.codes._cli(["lookup", "--kind", "cities", "--name", "广州", "--output", str(out_file)])
            self.assertEqual(rc, 0)
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(parsed["record"]["cityId"], 440100)

    def test_payload_guards(self) -> None:
        base_item = {
            "id": 1001, "userName": "示例用户", "sex": 1, "curIdentity": 2,
            "startWorkTime": 1561910400000, "phone": "13800000000", "email": "demo@example.invalid",
            "location": {
                "provName": "广东省", "provId": 440000, "cityName": "广州市", "cityId": 440100,
                "districtName": "", "districtId": 0, "detail": "", "name": "广东省 广州市",
            },
        }
        p_ok, e_ok = self.payloads.build_base_info_payload(
            base_item, {"city": "深圳市", "political": "共青团员", "height": 175}, self.dicts
        )
        self.assertEqual(e_ok, [])
        self.assertEqual(p_ok["location"]["cityId"], 440300)
        self.assertEqual(p_ok["political"], 2)

        # 锁定字段、职场人缺 startWorkTime、非 ASCII 数字、残缺底稿 fail-closed
        self.assertIsNone(self.payloads.build_base_info_payload(base_item, {"phone": "x"}, self.dicts)[0])
        self.assertIsNone(self.payloads.build_base_info_payload({**base_item, "startWorkTime": True}, {"wechat": "wx"}, self.dicts)[0])
        self.assertIsNone(self.payloads.build_base_info_payload(base_item, {"height": "²"}, self.dicts)[0])
        self.assertIsNone(self.payloads.build_postgraduate_payload({"id": None}, {"school": "示例大学"})[0])
        self.assertIsNone(self.payloads.build_skill_payload({}, ["Python"])[0])
        self.assertIsNone(self.payloads.build_hobby_payload({}, ["阅读"])[0])

        # 3→1 项目拼合与教育部分 patch 保留底稿嵌套键
        p_proj, e_proj = self.payloads.build_project_exp_payload(
            None,
            {"title": "检索系统", "start_date": "2024-01", "end_date": "至今", "description": "重构", "responsibilities": "研发", "achievement": "提速 3 倍"},
        )
        self.assertEqual(e_proj, [])
        self.assertEqual(p_proj["endTime"], -1)
        self.assertIn("【核心业绩】", p_proj["desc"])

        p_edu, e_edu = self.payloads.build_edu_exp_payload(
            {
                "id": 99, "schoolName": "示例大学", "degreeId": 3, "degreeName": "本科",
                "startTime": 1472659200000, "endTime": 1590940800000,
                "doubleDegree": {"collegeName": "经管", "collegeId": 12, "majorName": "经济", "extra": 1},
                "paper": {"id": 7, "title": "旧论文", "boolContentRtf": 1, "desc": "<p>旧</p>"},
            },
            {"schoolLevel": {"schoolLevelId": "1"}, "schoolAdmissionWayId": "1", "doubleDegree": {"majorName": "金融"}},
        )
        self.assertEqual(e_edu, [])
        self.assertEqual(p_edu["schoolLevel"]["schoolLevelId"], 1)
        self.assertEqual(p_edu["schoolAdmissionWayId"], 1)
        self.assertEqual(p_edu["doubleDegree"], {"collegeName": "经管", "collegeId": 12, "majorName": "金融", "extra": 1})
        self.assertIsNone(self.payloads.build_edu_exp_payload(p_edu, {"schoolLevel": {"schoolLevelId": True}})[0])


if __name__ == "__main__":
    unittest.main()

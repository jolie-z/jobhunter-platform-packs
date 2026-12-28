"""鱼泡 skill+helper 的确定性抽取脚本测试（stdlib unittest，零依赖）。"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "packs" / "yupao-playwright-scrape" / "scripts" / "extract.py"

_spec = importlib.util.spec_from_file_location("yupao_extract", SCRIPT)
extract_mod = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(extract_mod)


def _detail(**overrides):
    base = {
        "url": "https://www.yupao.com/zhaogong/509609207/A6in7Wm85r1Z7v28rmVhsgEe7X.html?recallAddressId=1",
        "job_id": "509609207",
        "title": "AI<span style='color:#0099ff'> Agent</span>开发工程师",
        "salary": "1.2-1.8万/月",
        "tags": ["3-5年", "本科", "Python", "Agent"],
        "occ": "数据标注/AI训练师",
        "desc": "岗位职责：负责 Agent 应用开发与 LLM 工作流搭建，要求熟悉 Python。",
        "hrName": "顾女士",
        "hrPosition": "人事",
        "activeStr": "7日内活跃",
        "address": "成都武侯区高新智汇园-2栋2楼",
        "city": "成都",
        "county": "武侯区",
        "companyName": "勤为科技",
        "companyBrand": "勤为科技",
        "establishTime": "2003-02-14",
        "legalRep": "杨利强",
        "companyDesc": "一家做 AI 数据服务的公司。",
        "education": "本科",
        "experience": "3-5年",
        "headcount": "1-2人",
        "validity": "职位30天内有效",
        "jobAddress": "成都武侯区高新智汇园2栋",
    }
    base.update(overrides)
    return base


def _list_item(**overrides):
    base = {
        "id": "509609207",
        "title": "AI Agent开发工程师",
        "salary": "1.2-1.8万/月",
        "tags": ["3-5年", "本科"],
        "company": "勤为科技",
        "location": "成都·武侯区",
        "dateStr": "2026-12-22 13:41",
    }
    base.update(overrides)
    return base


class SalaryParseTest(unittest.TestCase):
    def test_units_and_ranges(self) -> None:
        self.assertEqual(extract_mod.parse_salary_k("1.2-1.8万/月"), (12.0, 18.0))
        self.assertEqual(extract_mod.parse_salary_k("8千-1.5万/月"), (8.0, 15.0))
        self.assertEqual(extract_mod.parse_salary_k("1-2.5万/月"), (10.0, 25.0))
        self.assertEqual(extract_mod.parse_salary_k("15-20K"), (15.0, 20.0))
        self.assertEqual(extract_mod.parse_salary_k("8000-12000元/月"), (8.0, 12.0))
        self.assertIsNone(extract_mod.parse_salary_k("120-210元/天"))
        self.assertIsNone(extract_mod.parse_salary_k(""))
        self.assertIsNone(extract_mod.parse_salary_k("面议"))


class ExtractTest(unittest.TestCase):
    def _raw(self):
        return {
            "list": [
                _list_item(),
                _list_item(id="2", location="沈阳·和平区"),
                _list_item(id="3", location="成都·高新区"),
                _list_item(id="4", location="成都·高新区"),
                _list_item(id="5", location="成都·高新区"),
                _list_item(id="6", location="成都·高新区"),
            ],
            "details": [
                _detail(),
                _detail(job_id="2", url="https://www.yupao.com/zhaogong/2/abc.html", city="沈阳", address="沈阳和平区"),
                _detail(job_id="3", url="https://www.yupao.com/zhaogong/3/abc.html", salary="6千-9千/月"),
                _detail(job_id="4", url="https://www.yupao.com/zhaogong/509609207/A6in7Wm85r1Z7v28rmVhsgEe7X.html"),
                _detail(job_id="5", url="https://www.yupao.com/zhaogong/5/abc.html", desc="太短"),
                _detail(job_id="6", url="https://www.yupao.com/zhaogong/6/abc.html", desc="本岗位无底薪，按单分成，请谨慎投递。"),
            ],
        }

    def test_filters_mapping_and_custom_fields(self) -> None:
        jobs, stats = extract_mod.extract(
            self._raw(), city="成都", salary_min=15, salary_max=20, require_keywords=["agent"], limit=10
        )
        self.assertEqual(stats["kept"], 1)
        self.assertEqual(stats["skipped_city"], 1)
        self.assertEqual(stats["skipped_salary"], 1)
        self.assertEqual(stats["skipped_invalid"], 1)
        self.assertEqual(stats["skipped_excluded"], 1)
        self.assertEqual(stats["skipped_duplicate"], 1)

        job = jobs[0]
        self.assertEqual(job["company_name"], "勤为科技")
        self.assertEqual(job["job_title"], "AI Agent 开发工程师")
        self.assertEqual(job["source_url"], "https://www.yupao.com/zhaogong/509609207/A6in7Wm85r1Z7v28rmVhsgEe7X.html")
        self.assertEqual(job["city"], "成都")
        self.assertEqual(job["salary"], "1.2-1.8万/月")
        self.assertEqual(job["publish_date"], "2026-12-22")
        self.assertEqual(job["platform"], "鱼泡直聘")
        self.assertEqual(job["role"], "HR")
        self.assertEqual(job["hr_skill_tags"], "Python,Agent")
        self.assertEqual(job["source_agent"], "zcode")
        self.assertEqual(job["custom_fields"]["职位分类"], "数据标注/AI训练师")
        self.assertEqual(job["custom_fields"]["区县"], "武侯区")
        self.assertEqual(job["custom_fields"]["招聘有效期"], "职位30天内有效")
        self.assertNotIn("公司名称", job["custom_fields"])
        self.assertLessEqual(len(job["custom_fields"]), 20)

    def test_no_filters_keeps_all_valid_and_limit_truncates(self) -> None:
        raw = {
            "list": [_list_item()],
            "details": [
                _detail(),
                _detail(job_id="8", url="https://www.yupao.com/zhaogong/8/abc.html", title="Java开发", desc="负责 Java 后端服务开发与维护工作。"),
            ],
        }
        jobs, stats = extract_mod.extract(raw, limit=10)
        self.assertEqual(stats["kept"], 2)
        jobs_limited, stats2 = extract_mod.extract(raw, limit=1)
        self.assertEqual(stats2["kept"], 1)
        self.assertEqual(len(jobs_limited), 1)

    def test_fallback_url_from_list_href_and_list_company(self) -> None:
        raw = {
            "list": [_list_item(id="9", href="/zhaogong/9/xyz.html", company="列表公司名", location="成都·武侯区")],
            "details": [_detail(job_id="9", url="", companyName="", companyBrand="", city="", address="")],
        }
        jobs, stats = extract_mod.extract(raw, city="成都")
        self.assertEqual(stats["kept"], 1)
        self.assertEqual(jobs[0]["source_url"], "https://www.yupao.com/zhaogong/9/xyz.html")
        self.assertEqual(jobs[0]["company_name"], "列表公司名")
        self.assertEqual(jobs[0]["city"], "成都")

    def test_cli_writes_jobs_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            raw_path = tmp / "yupao_raw.json"
            out_path = tmp / "out" / "jobs.json"
            raw_path.write_text(json.dumps(self._raw(), ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable, str(SCRIPT),
                    "--input", str(raw_path),
                    "--output", str(out_path),
                    "--city", "成都",
                    "--salary-min", "15",
                    "--salary-max", "20",
                    "--require-keywords", "agent",
                    "--limit", "10",
                    "--source-agent", "zcode",
                ],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            summary = json.loads(proc.stdout.strip())
            self.assertEqual(summary["kept"], 1)
            jobs = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]["job_title"], "AI Agent 开发工程师")


if __name__ == "__main__":
    unittest.main()

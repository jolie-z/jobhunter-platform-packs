"""实习僧 script 包（scraper.py）的 NUXT 解析与字段映射测试（stdlib unittest，零依赖）。"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "packs" / "shixiseng_http_api_scrape" / "scraper.py"

_spec = importlib.util.spec_from_file_location("shixiseng_scraper", SCRIPT)
scraper = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(scraper)

LIST_HTML = """<script>window.__NUXT__=(function(a,b){return {data:[{interns:{total:2,pageNumber:20,data:[
{uuid:"inn_1",city:"成都",cname:"甲",i_tags:["实习津贴"],skill:["Python"],minsal:"x",minsalary:100,maxsalary:200},
{uuid:"inn_2",city:"全国",cname:"乙",i_tags:[],skill:[],minsal:"y",minsalary:180,maxsalary:250}
]}}]}}(false,0));</script>"""

DETAIL_HTML = """<script>window.__NUXT__=(function(a,b,g){g.iname="AI Agent 实习生";g.cname="甲";g.info="<p>岗位职责：负责 Agent 应用开发与评测。</p>";g.salary_desc="200-250/天";g.address="成都武侯区";g.degree="本科";g.day=5;g.month=3;g.scale="15人以下";g.industry="互联网/游戏/软件";g.refresh="2026-08-17 20:10:14";g.endtime="2027-08-18";g.overdue=a;g.company_status="normal";g.job="算法";g.skills=[];g.city="成都";return {state:{internInfo:g}}}(false,0,{}));</script>"""


class NuxtParserTest(unittest.TestCase):
    def test_parse_list_payload(self) -> None:
        root = scraper.eval_nuxt(LIST_HTML)
        interns = root["data"][0]["interns"]
        self.assertEqual(interns["total"], 2)
        self.assertEqual([it["uuid"] for it in interns["data"]], ["inn_1", "inn_2"])
        self.assertEqual(interns["data"][0]["city"], "成都")

    def test_parse_detail_payload_with_assignments(self) -> None:
        root = scraper.eval_nuxt(DETAIL_HTML)
        info = root["state"]["internInfo"]
        self.assertEqual(info["iname"], "AI Agent 实习生")
        self.assertEqual(info["day"], 5)
        self.assertEqual(info["overdue"], False)
        self.assertEqual(info["endtime"], "2027-08-18")

    def test_missing_nuxt_raises(self) -> None:
        with self.assertRaises(ValueError):
            scraper.eval_nuxt("<html>no nuxt</html>")


class MappingTest(unittest.TestCase):
    def test_strip_html_and_expired(self) -> None:
        self.assertEqual(scraper.strip_html("<p>a<br/>b</p>"), "a\nb")
        self.assertFalse(scraper.is_expired({"overdue": "0", "endtime": "2999-01-01"}))
        self.assertTrue(scraper.is_expired({"overdue": "1", "endtime": "2999-01-01"}))
        self.assertTrue(scraper.is_expired({"overdue": "0", "endtime": "2020-01-01"}))

    def test_build_job_mapping(self) -> None:
        root = scraper.eval_nuxt(DETAIL_HTML)
        info = root["state"]["internInfo"]
        list_item = scraper.eval_nuxt(LIST_HTML)["data"][0]["interns"]["data"][0]
        job = scraper.build_job(info, list_item, "agent")
        assert job is not None
        self.assertEqual(job["company_name"], "甲")
        self.assertEqual(job["job_title"], "AI Agent 实习生")
        self.assertEqual(job["jd_text"], "岗位职责：负责 Agent 应用开发与评测。")
        self.assertEqual(job["source_url"], "https://www.shixiseng.com/intern/inn_1")
        self.assertEqual(job["city"], "成都")
        self.assertEqual(job["salary"], "200-250/天")
        self.assertEqual(job["work_address"], "成都武侯区")
        self.assertEqual(job["education_req"], "本科")
        self.assertEqual(job["publish_date"], "2026-08-17")
        self.assertEqual(job["company_size"], "15人以下")
        self.assertEqual(job["industry"], "互联网/游戏/软件")
        self.assertEqual(job["welfare_tags"], "实习津贴")
        self.assertEqual(job["hr_skill_tags"], "Python")
        self.assertEqual(job["role"], "算法")
        self.assertEqual(job["platform"], "实习僧")
        self.assertEqual(job["custom_fields"]["每周出勤"], "5天/周")
        self.assertEqual(job["custom_fields"]["实习时长"], "3个月")
        self.assertEqual(job["custom_fields"]["截止日期"], "2027-08-18")
        self.assertEqual(job["custom_fields"]["岗位类别"], "算法")
        self.assertEqual(job["custom_fields"]["匹配关键词"], "agent")
        self.assertEqual(job["custom_fields"]["实习僧UUID"], "inn_1")

    def test_scrape_filters_city_and_expired_with_fake_fetch(self) -> None:
        detail_other_city = DETAIL_HTML.replace('g.city="成都"', 'g.city="北京"')
        responses = {
            scraper.search_url("agent", "成都", 1): LIST_HTML,
            "https://www.shixiseng.com/intern/inn_1": DETAIL_HTML,
            "https://www.shixiseng.com/intern/inn_2": detail_other_city,
        }
        original_fetch = scraper.fetch_html
        original_sleep = scraper.time.sleep
        try:
            scraper.fetch_html = lambda url: responses[url]
            scraper.time.sleep = lambda _seconds: None
            jobs = scraper.scrape("agent", "成都", 5)
        finally:
            scraper.fetch_html = original_fetch
            scraper.time.sleep = original_sleep
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["job_title"], "AI Agent 实习生")


if __name__ == "__main__":
    unittest.main()

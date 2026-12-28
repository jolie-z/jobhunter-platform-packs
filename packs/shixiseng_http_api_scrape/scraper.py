#!/usr/bin/env python3
"""实习僧（shixiseng.com）纯 HTTP 采集适配器（模式 B）。

- 直抓 SSR 页面内嵌的 window.__NUXT__（纯 Python 解析 JS IIFE，零 Node / 浏览器 / 字体解密）；
- CLI 契约：--keyword --city --limit --output，输出 JobHunter 标准 jobs.json 数组；
- 先列表后详情：详情间 random.uniform(3, 8)s、翻页间 random.uniform(10, 30)s，单线程串行；
- 仅访问 shixiseng.com；不读本地文件、不写 --output 以外的文件、不绕过登录/验证码。
- 注：模式 B 沙箱禁用 os，无法读取 JH_SCRAPE_FAST；样例 3 条总耗时在 60s 超时内。
"""
from __future__ import annotations

import argparse
import html
import json
import random
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

BASE_URL = "https://www.shixiseng.com"
PLATFORM = "实习僧"
MAX_JD_CHARS = 20000
MAX_TAGS_CHARS = 300
MAX_CUSTOM_VALUE_CHARS = 500
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


# ===== window.__NUXT__ 纯 Python 解析（JS IIFE 字面量求值） =====

def _tokenize(src: str) -> list[tuple[str, Any]]:
    tokens: list[tuple[str, Any]] = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        if ch.isspace():
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            buf: list[str] = []
            while i < n:
                c = src[i]
                if c == "\\":
                    i += 1
                    if i >= n:
                        break
                    esc = src[i]
                    if esc == "u" and i + 4 < n:
                        buf.append(chr(int(src[i + 1:i + 5], 16)))
                        i += 5
                        continue
                    mapping = {
                        "n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
                        "\\": "\\", "/": "/", '"': '"', "'": "'",
                    }
                    buf.append(mapping.get(esc, esc))
                    i += 1
                    continue
                if c == quote:
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append(("str", "".join(buf)))
            continue
        if ch.isdigit() or (ch == "-" and i + 1 < n and src[i + 1].isdigit()):
            j = i + 1
            while j < n and (src[j].isdigit() or src[j] == "."):
                j += 1
            raw = src[i:j]
            tokens.append(("num", float(raw) if "." in raw else int(raw)))
            i = j
            continue
        if ch.isalpha() or ch in ("_", "$"):
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in ("_", "$")):
                j += 1
            tokens.append(("ident", src[i:j]))
            i = j
            continue
        if ch in "{}[]():,;=.":
            tokens.append((ch, ch))
            i += 1
            continue
        raise ValueError(f"unexpected char {ch!r} at {i}")
    return tokens


class _Cursor:
    def __init__(self, tokens: list[tuple[str, Any]]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> tuple[str, Any]:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ("eof", None)

    def next(self) -> tuple[str, Any]:
        tok = self.peek()
        self.pos += 1
        return tok

    def expect(self, kind: str) -> tuple[str, Any]:
        tok = self.next()
        if tok[0] != kind:
            raise ValueError(f"expected {kind}, got {tok}")
        return tok


def _parse_value(cur: _Cursor, env: dict[str, Any]) -> Any:
    kind, val = cur.next()
    if kind in ("str", "num"):
        return val
    if kind == "ident":
        if val == "true":
            return True
        if val == "false":
            return False
        if val in ("null", "undefined"):
            return None
        if val == "void":
            _parse_value(cur, env)
            return None
        if val in env:
            return env[val]
        raise ValueError(f"unknown identifier {val}")
    if kind == "{":
        obj: dict[str, Any] = {}
        while True:
            k = cur.peek()
            if k[0] == "}":
                cur.next()
                break
            if k[0] in ("ident", "str", "num"):
                key = str(cur.next()[1])
            else:
                raise ValueError(f"bad object key {k}")
            cur.expect(":")
            obj[key] = _parse_value(cur, env)
            sep = cur.peek()
            if sep[0] == ",":
                cur.next()
                continue
            if sep[0] == "}":
                cur.next()
                break
            raise ValueError(f"bad object separator {sep}")
        return obj
    if kind == "[":
        arr: list[Any] = []
        while True:
            k = cur.peek()
            if k[0] == "]":
                cur.next()
                break
            arr.append(_parse_value(cur, env))
            sep = cur.peek()
            if sep[0] == ",":
                cur.next()
                continue
            if sep[0] == "]":
                cur.next()
                break
            raise ValueError(f"bad array separator {sep}")
        return arr
    if kind == "(":
        value = _parse_value(cur, env)
        cur.expect(")")
        return value
    raise ValueError(f"unexpected token {kind}, {val}")


def eval_nuxt(html_text: str) -> dict[str, Any]:
    """解析 SSR 页面中的 `window.__NUXT__=(function(a,b,...){...}(args))` 为 Python 字典。"""
    match = re.search(r"window\.__NUXT__=(.*?)</script>", html_text, re.S)
    if not match:
        raise ValueError("页面缺少 window.__NUXT__（可能被重定向/验证页拦截）")
    src = match.group(1).strip().rstrip(";")
    cur = _Cursor(_tokenize(src))
    cur.expect("(")
    kind, val = cur.next()
    if kind != "ident" or val != "function":
        raise ValueError("不支持的 __NUXT__ 形态（非 function IIFE）")
    cur.expect("(")
    params: list[str] = []
    while True:
        k = cur.peek()
        if k[0] == ")":
            cur.next()
            break
        params.append(str(cur.expect("ident")[1]))
        if cur.peek()[0] == ",":
            cur.next()
    cur.expect("{")
    body: list[tuple[str, Any]] = []
    depth = 1
    while cur.pos < len(cur.tokens):
        tok = cur.tokens[cur.pos]
        cur.pos += 1
        if tok[0] == "{":
            depth += 1
        elif tok[0] == "}":
            depth -= 1
            if depth == 0:
                break
        body.append(tok)
    cur.expect("(")
    args: list[Any] = []
    while True:
        k = cur.peek()
        if k[0] == ")":
            cur.next()
            break
        args.append(_parse_value(cur, {}))
        if cur.peek()[0] == ",":
            cur.next()
    cur.expect(")")
    env: dict[str, Any] = {params[i]: args[i] for i in range(min(len(params), len(args)))}
    body_cur = _Cursor(body)
    result: Any = None
    while True:
        k = body_cur.peek()
        if k[0] == "eof":
            break
        if k[0] == "ident" and k[1] == "return":
            body_cur.next()
            result = _parse_value(body_cur, env)
            if body_cur.peek()[0] == ";":
                body_cur.next()
            break
        target = str(body_cur.expect("ident")[1])
        body_cur.expect(".")
        prop = str(body_cur.expect("ident")[1])
        body_cur.expect("=")
        value = _parse_value(body_cur, env)
        if body_cur.peek()[0] == ";":
            body_cur.next()
        if target not in env or not isinstance(env[target], dict):
            env[target] = {}
        env[target][prop] = value
    if not isinstance(result, dict):
        raise ValueError("__NUXT__ 解析结果不是对象")
    return result


# ===== 字段清洗与映射 =====

def _s(value: Any) -> str:
    return str(value if value is not None else "").strip()


def strip_html(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.replace("\r\n", "\n").split("\n")]
    joined = "\n".join(line for line in lines if line)
    return re.sub(r"\n{3,}", "\n\n", joined).strip()


def is_expired(info: dict[str, Any]) -> bool:
    overdue = _s(info.get("overdue"))
    if overdue not in ("", "0", "false", "False", "None"):
        return True
    endtime = _s(info.get("endtime"))[:10]
    if re.match(r"^\d{4}-\d{2}-\d{2}$", endtime):
        return endtime < date.today().isoformat()
    return False


def build_job(info: dict[str, Any], list_item: dict[str, Any], keyword: str) -> dict[str, Any] | None:
    uuid = _s(list_item.get("uuid")) or _s(info.get("uuid"))
    title = _s(info.get("iname"))
    company = _s(info.get("cname")) or _s(list_item.get("cname"))
    desc = strip_html(_s(info.get("info")))[:MAX_JD_CHARS]
    city = _s(info.get("city"))
    if not (uuid and title and company and len(desc) >= 10 and city):
        return None
    salary = _s(info.get("salary_desc")) or "面议"
    refresh = _s(info.get("refresh"))
    publish_date = refresh.split(" ")[0] if refresh else ""
    i_tags = list_item.get("i_tags") if isinstance(list_item.get("i_tags"), list) else []
    skills = info.get("skills") if isinstance(info.get("skills"), list) else []
    if not skills:
        skills = list_item.get("skill") if isinstance(list_item.get("skill"), list) else []
    welfare_tags = ",".join(_s(t) for t in i_tags if _s(t))[:MAX_TAGS_CHARS]
    hr_skill_tags = ",".join(_s(t) for t in skills if _s(t))[:MAX_TAGS_CHARS]
    custom_fields: dict[str, str] = {}

    def _put(key: str, value: Any) -> None:
        text = _s(value)
        if text:
            custom_fields[key] = text[:MAX_CUSTOM_VALUE_CHARS]

    day = info.get("day")
    month = info.get("month")
    if day not in (None, "", 0):
        _put("每周出勤", f"{day}天/周")
    if month not in (None, "", 0):
        _put("实习时长", f"{month}个月")
    _put("截止日期", info.get("endtime"))
    _put("岗位类别", info.get("job"))
    _put("公司状态", info.get("company_status"))
    _put("匹配关键词", keyword)
    _put("实习僧UUID", uuid)
    return {
        "company_name": company[:120],
        "job_title": title[:160],
        "jd_text": desc,
        "source_url": f"{BASE_URL}/intern/{uuid}",
        "city": city[:64],
        "salary": salary[:64],
        "work_address": _s(info.get("address"))[:240],
        "education_req": _s(info.get("degree"))[:64],
        "publish_date": publish_date[:64],
        "company_size": _s(info.get("scale"))[:64],
        "industry": _s(info.get("industry"))[:80],
        "welfare_tags": welfare_tags,
        "hr_skill_tags": hr_skill_tags,
        "role": _s(info.get("job"))[:40],
        "platform": PLATFORM,
        "source_agent": "custom_adapter",
        "custom_fields": custom_fields,
    }


# ===== 抓取 =====

def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": f"{BASE_URL}/interns"})
    # 显式禁用系统代理：沙箱只放行公网连接，本机代理（127.0.0.1）会被审计钩子拦截
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def search_url(keyword: str, city: str, page: int) -> str:
    query = urllib.parse.urlencode({"page": str(page), "type": "new", "keyword": keyword, "city": city})
    return f"{BASE_URL}/interns?{query}"


def scrape(keyword: str, city: str, limit: int) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    page = 1
    first_detail = True
    while len(jobs) < limit and page <= 5:
        list_html = fetch_html(search_url(keyword, city, page))
        root = eval_nuxt(list_html)
        data_root = root.get("data")
        interns: dict[str, Any] = {}
        if isinstance(data_root, list) and data_root and isinstance(data_root[0], dict):
            candidate = data_root[0].get("interns")
            if isinstance(candidate, dict):
                interns = candidate
        items = interns.get("data") if isinstance(interns.get("data"), list) else []
        total = interns.get("total") if isinstance(interns.get("total"), int) else len(items)
        if not items:
            break
        for item in items:
            if len(jobs) >= limit:
                break
            if not isinstance(item, dict):
                continue
            uuid = _s(item.get("uuid"))
            if not uuid or uuid in seen:
                continue
            seen.add(uuid)
            item_city = _s(item.get("city"))
            if city and item_city and city not in item_city and item_city not in ("全国", "远程"):
                continue
            if not first_detail:
                time.sleep(random.uniform(3, 8))
            first_detail = False
            info: dict[str, Any] | None = None
            for attempt in range(2):
                try:
                    detail_html = fetch_html(f"{BASE_URL}/intern/{uuid}")
                    detail_root = eval_nuxt(detail_html)
                    state = detail_root.get("state")
                    candidate_info = state.get("internInfo") if isinstance(state, dict) else None
                    if isinstance(candidate_info, dict):
                        info = candidate_info
                        break
                except Exception:  # noqa: BLE001
                    info = None
                if attempt == 0:
                    time.sleep(2.5)
            if not isinstance(info, dict):
                continue
            if is_expired(info):
                continue
            if city and city not in _s(info.get("city")):
                continue
            job = build_job(info, item, keyword)
            if job is not None:
                jobs.append(job)
        page += 1
        if len(jobs) < limit and page * 20 <= total and len(items) >= 20:
            time.sleep(random.uniform(10, 30))
        else:
            break
    return jobs[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="实习僧（shixiseng.com）纯 HTTP 采集适配器")
    parser.add_argument("--keyword", default="", help="搜索关键词（如 agent / AI）")
    parser.add_argument("--city", default="", help="目标城市（中文，如 成都）")
    parser.add_argument("--limit", type=int, default=10, help="最多输出条数（1~100）")
    parser.add_argument("--output", required=True, help="输出 jobs.json 路径")
    args = parser.parse_args()
    keyword = _s(args.keyword)
    city = _s(args.city)
    limit = max(1, min(int(args.limit), 100))
    jobs = scrape(keyword, city, limit)
    out_path = Path(args.output)
    out_path.write_text(json.dumps(jobs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"platform": PLATFORM, "keyword": keyword, "city": city, "kept": len(jobs)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""거꾸로캠퍼스 새 홈페이지(거꾸로캠퍼스.kr)의 졸업생 인터뷰 페이지에서 서술형 글을 모은다.

대상: https://xn--v69a75dvtk24kj6oj1g.kr/exit-interview  (robots.txt 가 허용하는 주소)

페이지 구조 (2026-12-04 확인)
  - 맨 위 글 한 편은 본문이 HTML 에 그대로 있다: 제목(인용문) → "별명 (실명)" → 근황 줄 → "YYYY EXIT" → "#소제목"과 문단들.
  - 아래 '다른 졸업생 Interview'는 접힌 게시판(아코디언)이다. HTML 에는 "별명 (실명)#근황 줄 | YYYY EXIT" 한 줄만 있고,
    본문은 항목을 눌러야 자바스크립트가 불러온다. → --with-accordion 을 주면 브라우저 자동화(Playwright)로 눌러서 읽는다.
    게시물 번호(p20250916…) 앞 8자리를 등록일로 본다. 맨 위 글은 페이지에 날짜가 없다.

저장: data/raw/gschool_new_exit_interview.json  (data/ 는 git 에 올라가지 않는다. 실명이 들어 있으니 다른 곳에 옮기지 않는다)
DB 에 넣기: 이 스크립트는 모으기만 한다. 넣을 때는 관리자 '인터뷰 넣기'로 올린다 (docs/DATA.md 6장. 실명은 본문·제목에서 빼고 올린다).

실행
  python collect_gschool_new.py                    # 맨 위 글 본문 + 접힌 글의 제목 줄
  python collect_gschool_new.py --with-accordion   # 접힌 글의 본문까지 (pip install playwright && playwright install chromium 필요)
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

URL = "https://xn--v69a75dvtk24kj6oj1g.kr/exit-interview"
USER_AGENT = "Mozilla/5.0 (compatible; research-crawler)"
OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "gschool_new_exit_interview.json"

HEAD_RE = re.compile(r"^(?P<nickname>.+?) \((?P<real_name>.+?)\)$")
CARD_RE = re.compile(r"^(?P<nickname>.+?) \((?P<real_name>.+?)\)\s*#?(?P<status>.+?) \| (?P<year>\d{4}) EXIT$")


def visible_lines(page_html: str) -> list[str]:
    """화면에 보이는 글만 줄 단위로 (스크립트·스타일·주석 제외)."""
    body = page_html[page_html.find("<body"):]
    body = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", "", body, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<(br|/p|/div|/h\d|/li)[^>]*>", "\n", body)))
    return [re.sub(r"\s+", " ", line).strip() for line in text.split("\n") if line.strip()]


def parse_page(page_html: str) -> list[dict]:
    lines = visible_lines(page_html)
    start = lines.index("Interview")  # 메뉴가 끝나고 본문이 시작되는 표시
    end = next(i for i, line in enumerate(lines) if line.startswith("다른 졸업생"))
    block = lines[start + 1:end]
    head_at = next(i for i, line in enumerate(block) if HEAD_RE.match(line))
    head = HEAD_RE.match(block[head_at])
    items = [{
        "nickname": head["nickname"], "real_name": head["real_name"],
        "title": " ".join(block[:head_at]),
        "status_line": block[head_at + 1],
        "exit_label": block[head_at + 2],  # 페이지 표기 그대로 (예: "2024 EXIT"). 실제 엑시트 연도와 다를 수 있다
        "body": "\n\n".join(block[head_at + 3:]),
        "date": None, "url": URL, "body_source": "static_html",
    }]
    for line in lines[end:]:
        card = CARD_RE.match(line)
        if card:
            items.append({
                "nickname": card["nickname"], "real_name": card["real_name"], "title": None,
                "status_line": card["status"].strip(), "exit_label": f"{card['year']} EXIT",
                "body": None, "date": None, "url": URL, "body_source": "accordion_not_fetched",
            })
    return items


def fetch_accordion() -> list[dict]:
    """접힌 게시물을 하나씩 눌러 펼쳐 본문을 읽는다 (사람이 누르는 것과 같은 요청)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("--with-accordion 은 Playwright 가 필요해요: pip install playwright && playwright install chromium")
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900}, user_agent=USER_AGENT)
        page.goto(URL, wait_until="networkidle", timeout=60_000)
        rows = page.locator(".acd_row")
        for i in range(rows.count()):
            row = rows.nth(i)
            heading = row.locator(".acd_heading a").first
            heading.scroll_into_view_if_needed()
            heading.click()
            page.wait_for_timeout(3000)  # 본문을 불러올 시간
            out.append({
                "heading": " ".join(heading.inner_text().split()),
                "text": row.locator(".board_contents").inner_text(),
                "code": row.locator(".acd_collapse").get_attribute("data-code") or "",
            })
        browser.close()
    return out


def merge_accordion(items: list[dict], opened: list[dict]) -> None:
    for post in opened:
        nickname = post["heading"].split(" (")[0]
        item = next((it for it in items if it["nickname"] == nickname), None)
        if item is None:
            continue
        lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in post["text"].split("\n")]
        item["body"] = "\n\n".join(line for line in lines if line)
        item["body_source"] = "accordion_js"
        code_date = re.match(r"p(\d{4})(\d{2})(\d{2})", post["code"])
        if code_date:
            item["date"] = "-".join(code_date.groups())
            item["date_note"] = "게시물 번호에서 읽은 등록일"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--with-accordion", action="store_true", help="접힌 글의 본문까지 읽는다 (Playwright 필요)")
    args = parser.parse_args()

    response = requests.get(URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    response.encoding = "utf-8"
    items = parse_page(response.text)
    if args.with_accordion:
        merge_accordion(items, fetch_accordion())

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": URL, "items": items},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    # 화면에는 실명·본문을 찍지 않는다 (별명과 글자 수만)
    for item in items:
        body = item["body"] or ""
        print(f"- {item['nickname']}: {item['exit_label']} | 본문 {len(body):,}자 | 소제목 {len(re.findall(r'^#', body, flags=re.M))}개 | {item['body_source']}")
    print(f"저장: {OUT}")


if __name__ == "__main__":
    main()

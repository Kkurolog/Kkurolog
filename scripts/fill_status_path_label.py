"""기존 글의 '택한 길'과 '인터뷰 당시 근황'을 DB에 넣는다 (값: scripts/seed/status_path_label.json).

  택한 길 → people.path_label                         (그 글의 인물)
  근황   → interview_status.status_at_interview       (그 글 + 인물)

사용
  python fill_status_path_label.py --dry-run     # 읽기만. 무엇이 어디에 들어갈지 보여 준다 (0011 실행 전에도 된다)
  python fill_status_path_label.py --apply       # 실제로 쓴다 (0011_status_path_label.sql 을 먼저 실행해야 한다)
  python fill_status_path_label.py --apply --overwrite   # 이미 다른 값이 있는 곳도 바꾼다

- 값은 넣기 전에 규칙(backend/app/ingest/card_labels.py)으로 검사한다: 길이, 문장 끝말, 그 인물의 기관 이름.
  하나라도 어기면 아무것도 쓰지 않는다.
- 한 글에 졸업생이 여러 명이면(공동 인터뷰) 건너뛴다 (사람마다 값이 필요하다).
- 한 트랜잭션으로 쓴다. 중간에 오류가 나면 전부 취소된다. 접속 주소·비밀번호·별명·실명은 출력하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import unquote

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.ingest.card_labels import banned_words, path_label_problems, status_problems  # noqa: E402
from run_sql import parse_db_url  # noqa: E402

SEED_PATH = Path(__file__).resolve().parent / "seed" / "status_path_label.json"


def connect() -> psycopg.Connection:
    load_dotenv(Path(__file__).resolve().parent / ".env")
    info = parse_db_url(os.environ["SUPABASE_DB_URL"])
    raw = info.pop("password")
    last: Exception | None = None
    for pw in dict.fromkeys([raw, unquote(raw)]):
        try:
            return psycopg.connect(**info, password=pw, connect_timeout=15, row_factory=dict_row)
        except psycopg.OperationalError as err:
            last = err
    sys.exit(f"❌ 접속 실패: {last}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="기존 글의 택한 길·근황 넣기")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="읽기만 (쓰지 않는다)")
    mode.add_argument("--apply", action="store_true", help="실제로 쓴다")
    ap.add_argument("--overwrite", action="store_true", help="이미 다른 값이 있는 곳도 바꾼다")
    args = ap.parse_args()

    items = json.loads(SEED_PATH.read_text(encoding="utf-8"))["items"]
    ids = [i["source_id"] for i in items]
    if len(set(ids)) != len(ids):
        sys.exit("❌ 값 파일에 같은 글번호가 두 번 있어요.")

    conn = connect()
    if args.dry_run:
        conn.read_only = True  # 쓰기가 DB에서 거부된다
    with conn, conn.cursor() as cur:
        cur.execute("select to_regclass('public.interview_status') is not null as has_table, "
                    "exists(select 1 from information_schema.columns where table_schema='public' and table_name='people' "
                    "and column_name='path_label') as has_column")
        ready = cur.fetchone()
        migrated = ready["has_table"] and ready["has_column"]
        if args.apply and not migrated:
            sys.exit("❌ 0011_status_path_label.sql 을 먼저 실행해 주세요 (people.path_label 칸·interview_status 표가 없어요).")

        cur.execute("""select c.source_id, c.person_id, count(*) as chunks, s.published_at, p.organizations
                         from public.chunks c join public.sources s on s.id = c.source_id join public.people p on p.id = c.person_id
                        where c.source_id = any(%s) group by c.source_id, c.person_id, s.published_at, p.organizations""", (ids,))
        by_source: dict[str, list[dict]] = {}
        for row in cur.fetchall():
            by_source.setdefault(row["source_id"], []).append(row)
        old_labels: dict[str, str | None] = {}
        old_status: dict[tuple[str, str], str] = {}
        if migrated:
            cur.execute("select id, path_label from public.people where id = any(%s)", ([r["person_id"] for rows in by_source.values() for r in rows],))
            old_labels = {r["id"]: r["path_label"] for r in cur.fetchall()}
            cur.execute("select source_id, person_id, status_at_interview from public.interview_status where source_id = any(%s)", (ids,))
            old_status = {(r["source_id"], r["person_id"]): r["status_at_interview"] for r in cur.fetchall()}

        plan: list[dict] = []
        problems: list[str] = []
        skipped: list[str] = []
        label_of_person: dict[str, str] = {}
        for item in items:
            sid = item["source_id"]
            rows = by_source.get(sid, [])
            if not rows:
                skipped.append(f"{sid}: DB에 이 글의 조각이 없어요")
                continue
            if len(rows) > 1:
                skipped.append(f"{sid}: 졸업생이 {len(rows)}명인 글이에요 (사람마다 값이 필요해요)")
                continue
            row = rows[0]
            pid = row["person_id"]
            banned = banned_words(row["organizations"] or [])
            for message in status_problems(item["status"], banned) + path_label_problems(item["path_label"], banned):
                problems.append(f"{sid}: {message}")
            if label_of_person.setdefault(pid, item["path_label"]) != item["path_label"]:
                problems.append(f"{sid}: 같은 인물({pid})의 다른 글과 택한 길이 달라요")
            plan.append({**item, "person_id": pid, "chunks": row["chunks"], "published_at": row["published_at"],
                         "old_label": old_labels.get(pid), "old_status": old_status.get((sid, pid))})

        print(f"값 파일 {len(items)}개 → 넣을 수 있는 글 {len(plan)}개, 건너뜀 {len(skipped)}개, 규칙 문제 {len(problems)}개 "
              f"(0011 실행 {'됨' if migrated else '전'})")
        print(f"{'글번호':<11}{'글 날짜':<12}{'인물 id':<26}{'조각':>4}  택한 길 → people.path_label  |  근황 → interview_status")
        for p in plan:
            mark = ""
            if p["old_label"] and p["old_label"] != p["path_label"]:
                mark += f"  [지금 택한 길: {p['old_label']}]"
            if p["old_status"] and p["old_status"] != p["status"]:
                mark += f"  [지금 근황: {p['old_status']}]"
            print(f"{p['source_id']:<11}{str(p['published_at'] or ''):<12}{p['person_id']:<26}{p['chunks']:>4}  {p['path_label']}  |  {p['status']}{mark}")
        for line in skipped:
            print("건너뜀 ·", line)
        for line in problems:
            print("❌", line)
        if problems:
            sys.exit("규칙 문제가 있어서 아무것도 쓰지 않았어요.")
        if args.dry_run:
            print("dry-run: 아무것도 쓰지 않았어요.")
            return

        labels = statuses = kept = 0
        for p in plan:
            if not p["old_label"] or (args.overwrite and p["old_label"] != p["path_label"]):
                cur.execute("update public.people set path_label = %s where id = %s", (p["path_label"], p["person_id"]))
                labels += cur.rowcount
            elif p["old_label"] != p["path_label"]:
                kept += 1
            if not p["old_status"] or (args.overwrite and p["old_status"] != p["status"]):
                cur.execute("""insert into public.interview_status (source_id, person_id, status_at_interview) values (%s, %s, %s)
                               on conflict (source_id, person_id) do update set status_at_interview = excluded.status_at_interview, updated_at = now()""",
                            (p["source_id"], p["person_id"], p["status"]))
                statuses += cur.rowcount
            elif p["old_status"] != p["status"]:
                kept += 1
        print(f"✅ 택한 길 {labels}개, 근황 {statuses}개를 썼어요. 이미 다른 값이 있어 그대로 둔 곳 {kept}개 (--overwrite 로 바꿀 수 있어요).")


if __name__ == "__main__":
    main()

"""
관리자 '체험해 보기' 화면에 넣을 인터뷰 분석 결과를 미리 만들어 둔다.

체험 화면은 서버를 부르지 않는다. 그래서 지어낸 예시 인터뷰(frontend/public/demo/sample-interview.txt)를
실제 서버와 같은 순서로 한 번만 돌려서 결과를 파일로 남겨 둔다 (frontend/src/lib/demo/sampleImport.json).

  올린 글 → 한 가지 모양으로(무료) → 훑기(AI) → 권한 처리 그대로 적용(무료) → 조각 나누기(AI) → 멘토 초안(AI)

DB 에는 아무것도 쓰지 않는다. 예시 인터뷰를 고쳤을 때만 다시 돌리면 된다.

사용법 (backend 의 Python 환경에서, ANTHROPIC_API_KEY 는 backend/.env 에서 읽는다)
  python scripts/bake_admin_demo.py                 # 무료: AI 를 부르지 않고 글 모양만 확인
  python scripts/bake_admin_demo.py --fake          # 무료: 가짜 AI 로 파일 모양만 만든다 (화면 개발용. 커밋하지 않는다)
  python scripts/bake_admin_demo.py --confirm-cost  # 유료: AI 3번 (훑기 1 · 분석 1 · 멘토 초안 1)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SAMPLE = ROOT / "frontend" / "public" / "demo" / "sample-interview.txt"
OUT = ROOT / "frontend" / "src" / "lib" / "demo" / "sampleImport.json"
FILENAME = "도토리 인터뷰.txt"
IMPORT_ID = "imp-20261201-d0d0d0"  # 체험 화면에 처음부터 '공개됨'으로 보이는 글의 번호
KST = timezone(timedelta(hours=9))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-cost", action="store_true", help="실제 AI 를 부른다 (유료)")
    parser.add_argument("--fake", action="store_true", help="가짜 AI 로 파일 모양만 만든다 (무료)")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(ROOT / "backend" / ".env")

    from app.ingest import mentor_draft as mentorlib
    from app.ingest import scan as scanlib
    from app.ingest import text as textlib
    from app.ingest import transcript, upload_meta, usage as usagelib
    from app.ingest.draft import build_draft
    from app.rag.config import RagSettings

    meta = upload_meta.UploadMeta(title="도토리 인터뷰", date="2026-11-20", nickname="도토리", visibility="L2",
                                  mask_request="yes", mask_note="가게 이야기, 병원 다닌 이야기, 회사 이름")
    wrong = upload_meta.problem(meta)
    if wrong:
        sys.exit(wrong)
    std = transcript.standardize(upload_meta.apply(SAMPLE.read_text(encoding="utf-8"), meta))
    lines = textlib.lines_of(std.text)
    print(f"글: {len(std.text)}자 · {len(lines)}줄 · {transcript.describe(std.report)}")
    if not (args.confirm_cost or args.fake):
        print("AI 를 부르지 않았어요. 실제로 만들려면 --confirm-cost 를 붙이세요 (AI 3번).")
        return

    settings = RagSettings.from_env()
    used: list[dict] = []
    at = datetime.now(KST)

    def record(step: str, worker) -> None:
        u = worker.last_usage
        if u is None:
            return
        entry = usagelib.UsageEntry(step=step, model=u.model or worker.model, input_tokens=u.input_tokens,
                                    output_tokens=u.output_tokens, at=at)
        used.append(entry.model_dump(mode="json"))
        print(f"  {step}: {entry.model} 입력 {u.input_tokens} · 출력 {u.output_tokens} 토큰")

    # 1. 훑기
    scanner = FakeScanner() if args.fake else scanlib.ClaudeScanner(settings.import_model, timeout=settings.import_timeout_seconds)
    try:
        ai_scan = scanner.scan(FILENAME, lines)
    finally:
        record("scan", scanner)
    state = scanlib.build_state(lines, ai_scan, scanner.model)

    # 2. AI·규칙이 권한 처리를 그대로 고른 것으로 치고 원문에 적용한다 (고쳐 쓰기는 사람이 써야 하므로 '그대로')
    chosen = [f.model_copy(update={"action": "keep" if f.suggestion == "rewrite" else f.suggestion}) for f in state.findings]
    cleaned, stats = scanlib.apply(lines, chosen, carry_labels=std.report.format != "plain")
    prep = std.report.model_copy(update={"cleaned": stats})

    # 3. 조각 나누기
    from app.admin.imports import _apply_header
    from app.ingest.analyzer import ClaudeAnalyzer

    analyzer = FakeAnalyzer() if args.fake else ClaudeAnalyzer(settings.import_model, timeout=settings.import_timeout_seconds)
    try:
        ai = analyzer.analyze(FILENAME, cleaned)
    finally:
        record("analysis", analyzer)
    draft = build_draft(cleaned, ai, filename=FILENAME, id_suffix=IMPORT_ID[len("imp-"):], model=analyzer.model)
    draft.prep = prep
    _apply_header(draft)

    # 4. 멘토 추가 창: 미리 채울 값(무료) + 경험 요약 초안(AI)
    alumni = next((p for p in draft.people if p.role == "alumni"), None)
    mentor = None
    if alumni is not None:
        person = alumni.model_dump(mode="json")
        chunks = [c.model_dump(mode="json") for c in draft.chunks if c.speaker == alumni.ref]
        statuses = [{"status_at_interview": alumni.status_at_interview, "sources": {"published_at": draft.source.published_at}}]
        hints = mentorlib.build_hints(person, chunks, statuses)
        writer = FakeWriter() if args.fake else mentorlib.ClaudeMentorWriter(settings.mentor_draft_model)
        written = writer.draft(person, chunks)
        mu = writer.last_usage
        mentor_usage = None if mu is None else {"model": mu.model or writer.model, "input_tokens": mu.input_tokens, "output_tokens": mu.output_tokens}
        if mentor_usage:
            print(f"  mentor_draft: {mentor_usage['model']} 입력 {mu.input_tokens} · 출력 {mu.output_tokens} 토큰")
        price = usagelib.price_of(mentor_usage["model"]) if mentor_usage else None
        mentor = {
            "hints": hints.model_dump(mode="json"),
            "draft": {
                "summary": written.summary, "topics": written.topics,
                "warnings": mentorlib.name_warnings(written, person),
                "usage": None if mentor_usage is None else {
                    "model": mentor_usage["model"], "input_tokens": mentor_usage["input_tokens"],
                    "output_tokens": mentor_usage["output_tokens"],
                    "cost_usd": None if price is None else round(
                        (mentor_usage["input_tokens"] * price[0] + mentor_usage["output_tokens"] * price[1]) / 1_000_000, 4),
                },
            },
        }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "filename": FILENAME,
        "raw_text": std.text,  # 원문 확인 화면에 보이는 글 (한 가지 모양으로 바꾼 뒤)
        "prep": std.report.model_dump(mode="json"),
        "scan": state.model_dump(mode="json"),
        "cleaned_text": "\n".join(cleaned),  # 권한 처리를 그대로 적용한 글 (검토 화면의 원문)
        "draft": draft.model_dump(mode="json"),
        "fake": args.fake,  # true 면 가짜 AI 로 만든 임시 파일 (커밋하지 않는다)
        "usage": [u.model_dump(mode="json") for u in usagelib.lines(used)],
        "mentor": mentor,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"저장: {OUT.relative_to(ROOT)} · 찾은 곳 {len(state.findings)}개 · 인물 {len(draft.people)}명 · 조각 {len(draft.chunks)}개")


# ---------------------------------------------------------------- 가짜 AI (--fake: 화면을 만들 때 파일 모양만 필요해서)
class _Fake:
    model = "fake"
    last_usage = None


class FakeScanner(_Fake):
    def scan(self, filename, lines):
        from app.ingest.scan import AiFinding, AiScan

        found = []
        for n, line in enumerate(lines, start=1):
            for text, kind in (("한서윤", "name"), ("한빛대학교", "school"), ("스튜디오 파도", "company")):
                if text in line:
                    found.append(AiFinding(kind="pii", start=n, end=n, text=text, pii_kind=kind, suggestion="mask", reason="가짜 결과"))
            if "빼주세요" in line:
                found.append(AiFinding(kind="requested", start=n, end=n, suggestion="drop", reason="가짜 결과: 빼 달라고 한 곳"))
        return AiScan(findings=found, note="가짜 AI 결과예요.")


class FakeAnalyzer(_Fake):
    def analyze(self, filename, lines):
        from app.ingest.draft import AiResult, AiSegment, AiSpeaker

        turns = [(n, line.split(":", 1)[0]) for n, line in enumerate(lines, start=1) if line.startswith("참석자")]
        ends = {n: (turns[i + 1][0] - 2 if i + 1 < len(turns) else len(lines)) for i, (n, _) in enumerate(turns)}
        segments = []
        for i, (n, who) in enumerate(turns):
            if who == "참석자 2" and i and sum(len(x) for x in lines[n - 1 : ends[n]]) > 200:
                q = turns[i - 1][0]
                segments.append(AiSegment(speaker="S2", question_start=q, question_end=ends[q], answer_start=n, answer_end=ends[n], topics=["career_decision"]))
        return AiResult(title="도토리 인터뷰", speakers=[
            AiSpeaker(ref="S1", role="interviewer", label="참석자 1"),
            AiSpeaker(ref="S2", role="alumni", label="참석자 2", nickname="도토리", id_hint="dotori",
                      path_summary="엑시트 → 일하며 영상 외주 → 대학 영상 전공", path_label="일하다 대학에 간 길",
                      status_at_interview="대학 영상 전공 3학년", career_paths=["work_then_college"], career_fields=["media"]),
        ], segments=segments[:8], note="가짜 AI 결과예요.")


class FakeWriter(_Fake):
    def draft(self, person, chunks):
        from app.ingest.mentor_draft import MentorDraft

        return MentorDraft(summary="가짜 초안이에요. 엑시트 뒤 일하며 영상 외주를 하다가 대학에 갔어요.", topics=["진로 결정", "외주 일"])


if __name__ == "__main__":
    main()

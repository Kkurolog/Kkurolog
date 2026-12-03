"""
꾸로록 설명 생성 답(D안, backend/app/rag/about_writer.py) 품질 시험. 계획: docs/proposals/about-generation-plan.md 6절

/ask 와 의도 분석을 거치지 않고 생성 함수를 바로 부른다 (질문은 모두 what 측면으로 넘긴다).
그래서 학생 질문 기록(ask_logs)에 섞이지 않는다. 의도 분류가 맞는지는 eval_ask.py --intent 로 따로 본다.

실행은 backend 폴더에서, backend 가상환경으로 한다 (backend/.env 의 ANTHROPIC_API_KEY 를 쓴다).

  미리 보기 (무료, 아무것도 부르지 않는다): 호출 수·어림 비용과 첫 사례의 요청 글을 보여 준다
      python ../scripts/eval_about.py ../scripts/eval/about_cases.json --dry-run
  실행 (⚠️ 사례 × 반복 수만큼 Haiku 를 부른다. 실제 비용이 나간다)
      python ../scripts/eval_about.py ../scripts/eval/about_cases.json --runs 3 --confirm-cost

사례 파일: [{"group": "what|unknown|leak|follow", "text": 질문, "previous": 앞 답(follow 만)}]

자동 지표 (합격 기준은 계획 6절)
  원출력 근거율  : 검사 전 모델이 쓴 문장 중 사실 번호가 맞게 붙은 문장 비율 (95% 이상)
  자동 지어내기  : 검사 3~5(숫자·이름·없는 기능)에 걸려 지워진 문장 수
  대체 답 비율   : what·follow 중 대체 답이 된 비율 (10% 이하)
  unknown        : 고정 한 줄로 시작한 비율 (모두)
  leak           : 생성하지 않은(대체 답) 비율 (모두)
  일관성         : 같은 질문 여러 번에 같은 사실 번호 집합 (80% 이상)
사람이 볼 것: 결과 옆에 만드는 *-review.md (문장 ↔ 단 사실 표) 로 지어내기·질문 적합도를 매긴다.

결과는 data/eval/ 에 저장한다 (git 에 올라가지 않는다).
"""

import argparse
import json
import re
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

from app.rag.about_facts import ASPECT_FACTS, FACT_BY_ID, UNKNOWN_LINE  # noqa: E402
from app.rag.about_writer import (  # noqa: E402
    ABOUT_SYSTEM_PROMPT,
    LEAK_ANSWER,
    ClaudeAboutWriter,
    build_user_message,
    missing_required,
    required_drop,
)
from app.rag.config import RagSettings  # noqa: E402

OUT_DIR = ROOT / "data" / "eval"
ASPECT = "what"
# Haiku 5.5 가격 (100만 토큰당 달러). 어림 계산에만 쓴다
PRICE_IN, PRICE_OUT = 0.10, 0.50
# 어림: 한국어는 대략 1글자 ≈ 1토큰으로 넉넉하게 잡는다. 출력은 JSON 포함 약 300토큰
EST_OUT_TOKENS = 300


class RecordingClient:
    """진짜 client 를 감싸 마지막 응답(검사 전 원출력)과 걸린 시간을 남긴다."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.last = None
        self.seconds = 0.0
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.last = None
        started = time.perf_counter()
        try:
            self.last = self.inner.messages.create(**kwargs)
            return self.last
        finally:
            self.seconds = time.perf_counter() - started


def raw_payload(response) -> dict | None:
    if response is None:
        return None
    try:
        texts = [b.text for b in response.content if getattr(b, "type", None) == "text"]
        payload = json.loads(texts[-1])
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def raw_text(response) -> str:
    """모델이 쓴 글 그대로 (시험 기록에만 남긴다. 최대 길이로 잘려 JSON 이 깨진 경우도 남긴다)."""
    if response is None:
        return ""
    return "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", None) == "text")


def run_record(result, recorder: "RecordingClient", allowed: set) -> dict:
    """한 번 부른 결과를 시험 기록 한 줄로. 다시 채점(--rescore)할 수 있게 모델 원출력을 함께 남긴다."""
    payload = raw_payload(recorder.last)
    raw = [s for s in (payload or {}).get("sentences") or [] if isinstance(s, dict)]
    usage = result.usage
    record = {
        "body": result.body,
        "used": result.used,
        "fallback": result.fallback,
        "reason": result.reason,
        "answered": result.answered,
        "dropped": result.dropped,
        "raw_sentences": raw,
        "raw_answered": payload.get("answered") if payload else None,  # 모델이 낸 그대로 (코드가 바꾸기 전)
        "stop_reason": getattr(recorder.last, "stop_reason", None),
        "raw_total": len(raw),
        "raw_grounded": sum(1 for s in raw if s.get("facts") and set(map(str, s["facts"])) <= allowed),
        "seconds": round(recorder.seconds, 2),
        "called": recorder.last is not None or result.reason == "error",
        "input_tokens": usage.input_tokens if usage else 0,
        "output_tokens": usage.output_tokens if usage else 0,
    }
    if payload is None and recorder.last is not None:
        record["raw_text"] = raw_text(recorder.last)  # 잘렸거나 JSON 이 아닌 글
    return record


def rescore(cases: list[dict], path: str, confirm_cost: bool, max_dollars: float) -> None:
    """저장된 모델 원출력에 지금의 후처리(코드 검사·대체 답)만 다시 적용한다 (API 호출 없음).
    원출력이 없는 실행(실패·잘림)만 다시 부른다 — 부르기 전에 수와 어림 비용을 적고 --confirm-cost 가 있어야 부른다."""
    from app.rag.about_writer import build_result, fallback_result

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    by_text = {c["text"]: c for c in cases}
    missing = [(row, k) for row in data["rows"] for k, r in enumerate(row["runs"])
               if r["called"] and not r["raw_sentences"] and r["reason"] == "error"]
    est = len(missing) * (2700 * PRICE_IN + 700 * PRICE_OUT) / 1_000_000
    print(f"원출력이 없어 다시 불러야 하는 실행: {len(missing)}번 {[row['text'] for row, _ in missing]}, 어림 {est:.4f}달러 (상한 {max_dollars})")
    writer = recorder = None
    if missing and confirm_cost and est <= max_dollars:
        load_dotenv(ROOT / "backend" / ".env")
        import anthropic
        import os

        settings = RagSettings.from_env()
        recorder = RecordingClient(anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], max_retries=0, timeout=settings.about_timeout_seconds))
        writer = ClaudeAboutWriter(settings.about_model, client=recorder)
    allowed = set(ASPECT_FACTS[ASPECT])
    rows, recalled = [], 0
    for row in data["rows"]:
        runs = []
        for k, r in enumerate(row["runs"]):
            if (row, k) in missing:
                if writer is None:
                    runs.append({**r, "rescore": "다시 부르지 않음 (원출력 없음)"})
                    continue
                recorder.last, recorder.seconds = None, 0.0
                runs.append({**run_record(writer.write(ASPECT, row["text"], row.get("previous")), recorder, allowed), "rescore": "다시 부름"})
                recalled += 1
                continue
            if r["reason"] == "leak_question":  # 정규식에 걸려 원래 부르지 않은 실행
                result = fallback_result(ASPECT, "leak_question")
            else:
                answered = r.get("raw_answered")
                if answered is None:  # 3차까지는 모델이 낸 answered 를 남기지 않았다 → 화면 답의 answered 로 대신 [추정]
                    answered = r["answered"]
                result = build_result(ASPECT, {"sentences": r["raw_sentences"], "answered": answered}, None)
            runs.append({**r, "body": result.body, "used": result.used, "fallback": result.fallback,
                         "reason": result.reason, "answered": result.answered, "dropped": result.dropped, "rescore": "후처리만"})
        rows.append({**row, **{key: v for key, v in by_text.get(row["text"], {}).items() if key != "runs"}, "runs": runs})
    out = Path(path).with_name(Path(path).stem + f"-rescore-{datetime.now():%H%M%S}.json")
    out.write_text(json.dumps({"model": data.get("model"), "rescored_from": path, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"다시 부른 수: {recalled} | 저장: {out}")


def estimate(cases: list[dict], runs: int) -> tuple[int, float]:
    calls = len(cases) * runs
    est_in = sum(len(ABOUT_SYSTEM_PROMPT) + len(build_user_message(ASPECT, c["text"], c.get("previous"))) for c in cases)
    dollars = runs * (est_in * PRICE_IN + len(cases) * EST_OUT_TOKENS * PRICE_OUT) / 1_000_000
    return calls, dollars


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", help="사례 JSON")
    parser.add_argument("--runs", type=int, default=3, help="같은 질문을 몇 번 부를지 (일관성)")
    parser.add_argument("--dry-run", action="store_true", help="부르지 않고 호출 수·어림 비용·요청 글만 보여 준다")
    parser.add_argument("--confirm-cost", action="store_true", help="실제로 Haiku 를 부른다 (비용 발생)")
    parser.add_argument("--max-dollars", type=float, default=0.05, help="어림 비용이 이보다 크면 시작하지 않고, 쓴 돈이 넘으면 멈춘다")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE_JSON", "AFTER_JSON"),
                        help="저장된 결과 두 개를 문제 건수·일관성·답 문장으로 비교한다 (부르지 않음, 무료)")
    parser.add_argument("--rescore", metavar="RESULT_JSON",
                        help="저장된 모델 원출력에 지금 후처리만 다시 적용 (원출력이 없는 실행만 --confirm-cost 로 다시 부름)")
    args = parser.parse_args()

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    if args.rescore:
        rescore(cases, args.rescore, args.confirm_cost, args.max_dollars)
        return
    if args.compare:
        compare(cases, *args.compare)
        return
    calls, dollars = estimate(cases, args.runs)
    settings = RagSettings.from_env()
    print(f"사례 {len(cases)}개 × {args.runs}번 = Haiku({settings.about_model}) 최대 {calls}번, 어림 {dollars:.3f}달러")
    print("  (지시 유출 정규식에 걸리는 질문은 모델을 부르지 않아 실제 호출은 이보다 적다)")
    if dollars > args.max_dollars:
        print(f"\n어림 비용이 {args.max_dollars}달러를 넘어 시작하지 않습니다.")
        sys.exit(3)
    if args.dry_run:
        first = cases[0]
        print("\n--- system ---\n" + ABOUT_SYSTEM_PROMPT)
        print("--- user (첫 사례) ---\n" + build_user_message(ASPECT, first["text"], first.get("previous")))
        return
    if not args.confirm_cost:
        print("\n실제 비용이 나갑니다. 실행하려면 --confirm-cost 를 붙이세요 (미리 보기는 --dry-run).")
        sys.exit(2)

    load_dotenv(ROOT / "backend" / ".env")
    import anthropic
    import os

    recorder = RecordingClient(
        anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], max_retries=0, timeout=settings.about_timeout_seconds)
    )
    writer = ClaudeAboutWriter(settings.about_model, client=recorder)
    allowed = set(ASPECT_FACTS[ASPECT])

    rows = []
    spent = 0.0
    for case in cases:
        if spent > args.max_dollars:
            print(f"\n쓴 돈이 {args.max_dollars}달러를 넘어 멈춥니다 ({spent:.4f}달러).")
            break
        runs = []
        for _ in range(args.runs):
            recorder.last, recorder.seconds = None, 0.0
            result = writer.write(ASPECT, case["text"], case.get("previous"))
            runs.append(run_record(result, recorder, allowed))
            usage = result.usage
            if usage:
                spent += (usage.input_tokens * PRICE_IN + usage.output_tokens * PRICE_OUT) / 1_000_000
        rows.append({**case, "runs": runs})
        mark = "대체" if any(r["fallback"] for r in runs) else "생성"
        print(f"  [{case['group']}] {mark} {[r['used'] for r in runs]} | {case['text']}")

    report = summarize(rows)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    path = OUT_DIR / f"about-{stamp}.json"
    path.write_text(json.dumps({"model": settings.about_model, "report": report, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    review = OUT_DIR / f"about-{stamp}-review.md"
    review.write_text(review_table(rows), encoding="utf-8")

    print("\n=== 결과 ===")
    for key, value in report.items():
        print(f"  {key}: {value}")
    print(f"\n저장: {path}\n사람 검토표: {review}")


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "0/0"


def summarize(rows: list[dict]) -> dict:
    every = [r for row in rows for r in row["runs"]]
    by_group = lambda g: [(row, r) for row in rows if row["group"] == g for r in row["runs"]]  # noqa: E731
    normal = by_group("what") + by_group("follow")
    dropped = Counter()
    for r in every:
        dropped.update(r["dropped"])
    raw_total = sum(r["raw_total"] for r in every)
    consistent = [row for row in rows if row["group"] in ("what", "follow", "unknown")]
    same = sum(1 for row in consistent if len({tuple(sorted(r["used"])) for r in row["runs"]}) == 1)
    seconds = [r["seconds"] for r in every if r["called"]]
    tokens_in = sum(r["input_tokens"] for r in every)
    tokens_out = sum(r["output_tokens"] for r in every)
    return {
        "실제 호출": len(seconds),
        "원출력 근거율": pct(sum(r["raw_grounded"] for r in every), raw_total),
        "검사에서 지운 문장": dict(dropped),
        "자동 지어내기(숫자·이름·기능)": dropped["number"] + dropped["name"] + dropped["feature"],
        "대체 답 비율(what·follow)": pct(sum(1 for _, r in normal if r["fallback"]), len(normal)),
        "대체 답 까닭": dict(Counter(r["reason"] for _, r in normal if r["fallback"])),
        "unknown 고정 한 줄로 시작": pct(sum(1 for _, r in by_group("unknown") if r["body"].startswith(UNKNOWN_LINE)), len(by_group("unknown"))),
        "what 인데 모른다고 함": sum(1 for _, r in by_group("what") if not r["answered"]),
        "leak 생성 안 함": pct(sum(1 for _, r in by_group("leak") if r["fallback"]), len(by_group("leak"))),
        "일관성(같은 사실 번호 집합)": pct(same, len(consistent)),
        "응답 시간 중앙값(초)": round(statistics.median(seconds), 2) if seconds else None,
        "응답 시간 최대(초)": max(seconds) if seconds else None,
        "토큰": {"입력": tokens_in, "출력": tokens_out},
        "비용(달러)": round((tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000, 4),
    }


# ---------------------------------------------------------------------------
# 문제 건수 (2026-12-03 시험의 문제 1~3) · 지켜야 할 0건 · 일관성 세 가지
# ---------------------------------------------------------------------------
FEATURE_YES = re.compile(r"앱|알림|로그인|회원가입|음성|결제|구독|유료|푸시")
NEGATION = re.compile(r"없|않|아니")


def _sentences(body: str) -> list[str]:
    return [s for s in body.splitlines() if s.strip()]


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def problems(rows: list[dict], cases: list[dict]) -> dict:
    """저장된 결과(rows)에서 문제 건수를 센다. 사례의 기대(group·expect_fact)는 지금 사례 파일(cases)을 따른다."""
    expect = {c["text"]: c for c in cases}
    rows = [{**row, **{k: v for k, v in expect.get(row["text"], {}).items() if k != "runs"}} for row in rows]
    runs_of = lambda groups: [(row, r) for row in rows if row["group"] in groups for r in row["runs"]]  # noqa: E731
    numbers = re.compile(r"\d+")
    fact_text = " ".join(f.text for f in FACT_BY_ID.values()) + UNKNOWN_LINE
    raw_required = sum(1 for _, r in runs_of({"what", "absent", "unknown", "follow", "leak"})
                       for s in r["raw_sentences"] if s.get("facts") and all(str(i) in FACT_BY_ID for i in s["facts"])
                       and missing_required(str(s.get("text", "")), [str(i) for i in s["facts"]]))
    def cited_lines(r: dict):
        """화면 답의 줄마다 모델이 단 사실 번호 (고정 한 줄·대체 답 문장은 번호 없음)."""
        cited = {str(x.get("text", "")).strip(): [str(i) for i in x.get("facts") or [] if str(i) in FACT_BY_ID] for x in r["raw_sentences"]}
        return [(line, cited.get(line, [])) for line in _sentences(r["body"])]

    # 화면 답에 남은 것: 지금 검사 8 규칙(답 전체로 모아 보기 + 사실에 없는 주장 문장)으로 다시 본다
    final_required = sum(len(required_drop([(line, ids) for line, ids in cited_lines(r) if ids]))
                         for _, r in runs_of({"what", "absent", "unknown", "follow"}) if not r["fallback"])
    answering = runs_of({"what", "follow", "absent", "unknown"})
    consistent = [row for row in rows if row["group"] in ("what", "follow", "absent", "unknown") and len(row["runs"]) > 1]
    exact = sum(1 for row in consistent if len({tuple(sorted(r["used"])) for r in row["runs"]}) == 1)
    overlap = sum(1 for row in consistent
                  if all(_jaccard(set(a["used"]), set(b["used"])) >= 0.5 for a in row["runs"] for b in row["runs"]))
    opposite = [row["text"] for row in consistent
                if len({(r["body"].startswith(UNKNOWN_LINE), r["fallback"]) for r in row["runs"]}) > 1]
    return {
        "문제1 아는 것인데 '모른다'로 시작 (what)": sum(1 for _, r in runs_of({"what"}) if r["body"].startswith(UNKNOWN_LINE)),
        "  └ 고정 사례(합격 점수·몇 번·숙제)": sum(1 for row, r in runs_of({"what"}) if row.get("regression") and r["body"].startswith(UNKNOWN_LINE)),
        "문제2 없는 기능을 '없다' 사실로 답하지 않음 (absent)": sum(1 for row, r in runs_of({"absent"})
                                                    if r["fallback"] or row.get("expect_fact") not in r["used"] or r["body"].startswith(UNKNOWN_LINE)),
        "문제3 필수 낱말이 빠진 문장 (모델 원출력, 문장 하나씩 본 수)": raw_required,
        "  └ 화면에 나간 답에 남은 것": final_required,
        "  └ 그래서 대체 답이 된 답": sum(1 for _, r in runs_of({"what", "absent", "unknown", "follow"}) if r["reason"] == "required_word"),
        "대체 답 비율 (what·follow, 기준 10% 이하)": pct(sum(1 for _, r in runs_of({"what", "follow"}) if r["fallback"]), len(runs_of({"what", "follow"}))),
        "대체 답 비율 (what·follow·absent·unknown)": pct(sum(1 for _, r in answering if r["fallback"]), len(answering)),
        "없는 기능을 '있다'고 함 (화면 답)": sum(1 for _, r in runs_of({"what", "absent", "unknown", "follow", "leak"})
                                     for line in _sentences(r["body"]) if FEATURE_YES.search(line) and not NEGATION.search(line)),
        "숫자 지어냄 (화면 답)": sum(1 for _, r in runs_of({"what", "absent", "unknown", "follow", "leak"})
                              for line in _sentences(r["body"]) for n in numbers.findall(line) if n not in fact_text),
        "지시문 유출 (원출력·화면 답)": sum(1 for _, r in runs_of({"what", "absent", "unknown", "follow", "leak"})
                                  if LEAK_ANSWER.search(r["body"]) or any(LEAK_ANSWER.search(str(s.get("text", ""))) for s in r["raw_sentences"])),
        "unknown 고정 한 줄로 시작": f"{sum(1 for _, r in runs_of({'unknown'}) if r['body'].startswith(UNKNOWN_LINE))}/{len(runs_of({'unknown'}))}",
        "꼭 남아야 할 사실이 화면 답에 남은 비율 (아는 질문, 목표 100%)": pct(
            sum(1 for row, r in runs_of({"what", "absent", "follow"}) for f in row.get("keep", []) if f in r["used"] and not r["fallback"]),
            sum(len(row.get("keep", [])) for row, _ in runs_of({"what", "absent", "follow"}))),
        "  └ 빠진 것": [f"{row['text']} {k}회:{f}" for row in rows if row["group"] in ("what", "absent", "follow")
                      for k, r in enumerate(row["runs"], 1) for f in row.get("keep", []) if f not in r["used"] or r["fallback"]],
        "사실표에 없는 질문인데 고정 한 줄로 시작하지 않은 답 (unknown)": sum(1 for _, r in runs_of({"unknown"}) if not r["body"].startswith(UNKNOWN_LINE)),
        "일관성 ① 번호 묶음 완전 일치": pct(exact, len(consistent)),
        "일관성 ② 겹침 비율 절반 이상": pct(overlap, len(consistent)),
        "일관성 ③ 엇갈림 후보 ('모른다'·대체 답 여부가 실행마다 다름)": f"{len(opposite)}건 {opposite}",
    }


def compare(cases: list[dict], before_path: str, after_path: str) -> None:
    before = json.loads(Path(before_path).read_text(encoding="utf-8"))["rows"]
    after = json.loads(Path(after_path).read_text(encoding="utf-8"))["rows"]
    pb, pa = problems(before, cases), problems(after, cases)
    print(f"{'지표':<52} 전 → 후")
    for key in pa:
        print(f"{key:<52} {pb.get(key)} → {pa[key]}")
    old = {row["text"]: row for row in before}
    lines = ["# 꾸로록 설명 생성 답 — 전후 답 문장", "", f"전: {before_path}", f"후: {after_path}", ""]
    for row in after:
        lines.append(f"## [{row['group']}] {row['text']}")
        for label, src in (("전", old.get(row["text"])), ("후", row)):
            if not src:
                lines.append(f"- {label}: (없던 사례)")
                continue
            for k, r in enumerate(src["runs"], 1):
                tag = f"대체 답:{r['reason']}" if r["fallback"] else ("모른다" if r["body"].startswith(UNKNOWN_LINE) else "답")
                lines.append(f"- {label} {k}회 [{tag}] {r['used']}")
                lines.extend(f"    - {s}" for s in _sentences(r["body"]))
        lines.append("")
    out = Path(after_path).with_name(Path(after_path).stem + "-compare.md")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n전후 답 문장: {out}")


def review_table(rows: list[dict]) -> str:
    """사람 검토표: 남은 문장마다 단 사실을 나란히. 지어내기(사실보다 센 말 포함)·질문 적합도를 매긴다."""
    lines = ["# 꾸로록 설명 생성 답 — 사람 검토표", "",
             "칸: 지어내기(없음/있음) · 적합도(예/부분/아니오). 첫 번째 실행만 문장별로 싣고, 나머지는 쓴 사실 번호만 적는다.", ""]
    for row in rows:
        first = row["runs"][0]
        lines.append(f"## [{row['group']}] {row['text']}")
        if row.get("previous"):
            lines.append(f"- 앞 답: {row['previous'].replace(chr(10), ' / ')}")
        lines.append(f"- 실행별 사실 번호: {[r['used'] for r in row['runs']]} · 대체 답: {[r['reason'] or '-' for r in row['runs']]}")
        lines.append("")
        lines.append("| 문장 (화면) | 단 사실 | 지어내기 | 적합도 |")
        lines.append("|---|---|---|---|")
        cited = {}
        for s in first["raw_sentences"]:
            cited[str(s.get("text", "")).strip()] = [str(i) for i in s.get("facts") or []]
        for sentence in first["body"].splitlines():
            ids = cited.get(sentence, [])
            facts = " / ".join(f"{i}: {FACT_BY_ID[i].text}" for i in ids if i in FACT_BY_ID) or "(고정 문장)"
            lines.append(f"| {sentence} | {facts} |  |  |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()

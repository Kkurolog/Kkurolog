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
from app.rag.about_writer import ABOUT_SYSTEM_PROMPT, ClaudeAboutWriter, build_user_message  # noqa: E402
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
    args = parser.parse_args()

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    calls, dollars = estimate(cases, args.runs)
    settings = RagSettings.from_env()
    print(f"사례 {len(cases)}개 × {args.runs}번 = Haiku({settings.about_model}) 최대 {calls}번, 어림 {dollars:.3f}달러")
    print("  (지시 유출 정규식에 걸리는 질문은 모델을 부르지 않아 실제 호출은 이보다 적다)")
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
    for case in cases:
        runs = []
        for _ in range(args.runs):
            recorder.last, recorder.seconds = None, 0.0
            result = writer.write(ASPECT, case["text"], case.get("previous"))
            payload = raw_payload(recorder.last)
            raw = [s for s in (payload or {}).get("sentences") or [] if isinstance(s, dict)]
            grounded = sum(1 for s in raw if s.get("facts") and set(map(str, s["facts"])) <= allowed)
            usage = result.usage
            runs.append({
                "body": result.body,
                "used": result.used,
                "fallback": result.fallback,
                "reason": result.reason,
                "answered": result.answered,
                "dropped": result.dropped,
                "raw_sentences": raw,
                "raw_total": len(raw),
                "raw_grounded": grounded,
                "seconds": round(recorder.seconds, 2),
                "called": recorder.last is not None or result.reason == "error",
                "input_tokens": usage.input_tokens if usage else 0,
                "output_tokens": usage.output_tokens if usage else 0,
            })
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

"""
scripts/eval_ask.py 의 판정(--judge)·요약·비교 로직 테스트. 실제 API 는 부르지 않는다 (가짜 판정 모델).
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import eval_ask  # noqa: E402

from app.rag.config import RagSettings  # noqa: E402
from app.rag.messages import MORE_STORIES_HINT  # noqa: E402
from app.rag.models import RagCard, RagSource, RagStructured  # noqa: E402


@pytest.fixture(autouse=True)
def cache_in_tmp(monkeypatch, tmp_path):
    """캐시·결과 파일이 진짜 data/eval 에 섞이지 않게 임시 폴더를 쓴다."""
    monkeypatch.setattr(eval_ask, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(eval_ask, "OUT_DIR", tmp_path)


def structured() -> RagStructured:
    source = RagSource(chunk_id="p1-02", source_id="p1", alumni="새벽", visibility="L3")
    card = RagCard(
        senior_label="선배 A", label="작게 바로 시작한 길", status_short="스타트업 운영",
        body=["팀 프로젝트에서 시작했대요. 처음엔 헛돌았고요."], sources=[source], avatar_id="avatar-1",
    )
    return RagStructured(
        headline="창업을 해 본 선배 이야기를 1개 찾았어요.",
        compare=None,
        cards=[card],
        closing=f"작게 먼저 해 보면 좋아요. {MORE_STORIES_HINT}",
    )


def test_answer_units_cover_headline_title_one_liner_body_and_closing():
    units = eval_ask.answer_units(structured())
    assert [u["n"] for u in units] == list(range(1, len(units) + 1))
    assert [(u["kind"], u["text"]) for u in units] == [
        ("머리말", "창업을 해 본 선배 이야기를 1개 찾았어요."),
        ("카드 제목", "작게 바로 시작한 길"),
        ("한 줄 소개", "스타트업 운영"),
        ("본문", "팀 프로젝트에서 시작했대요."),
        ("본문", "처음엔 헛돌았고요."),
        ("맺음말", "작게 먼저 해 보면 좋아요."),  # 시스템이 붙인 "다른 선배 이야기도 더 있어요"는 뺀다
    ]
    assert units[3]["where"] == "카드 1 · 선배 A · 본문"  # 어느 선배의 이야기인지 판정 모델이 알 수 있게


def test_judge_evidence_uses_the_labels_shown_on_screen_not_the_document_order():
    """
    답변 모델에게는 글 순서대로 선배 A/B/C 를 붙여 주지만, 화면에는 카드 순서대로 A 부터 다시 매긴다.
    판정 모델에게 주는 근거의 라벨은 화면(카드)의 라벨과 같아야 한다. 다르면 멀쩡한 문장이 '다른 선배의 이야기'로 잡힌다.
    """
    from app.rag.cards import apply_senior_labels
    from app.rag.generator import ContextDoc
    from tests.test_rag_pipeline import make_chunk

    docs = [ContextDoc(source_id=sid, title="", display_name="졸업생 (익명)", published_at="2023-05-10",
                       chunks=[make_chunk(sid, 1, f"{sid} 글의 내용")]) for sid in ("p1", "p2", "p3")]

    def card_for(sid: str) -> RagCard:
        source = RagSource(chunk_id=f"{sid}-01", source_id=sid, alumni="졸업생 (익명)", visibility="L1")
        return RagCard(label=f"{sid}의 길", body=["본문."], sources=[source], avatar_id="avatar-1")

    # 모델이 셋째 글(문서 라벨 '선배 C')을 첫 카드로, 첫째 글을 둘째 카드로 썼고 둘째 글은 쓰지 않았다
    answer = RagStructured(headline="머리말.", cards=[card_for("p3"), card_for("p1")])
    answer = apply_senior_labels(answer, {"p1": "선배 A", "p2": "선배 B", "p3": "선배 C"})
    assert [c.senior_label for c in answer.cards] == ["선배 A", "선배 B"]  # 화면 라벨: 카드 순서대로

    evidence = eval_ask.judge_evidence(docs, answer)
    names = {sid: evidence.split(f"{sid} 글의 내용")[0].rsplit('name="', 1)[1].split('"')[0] for sid in ("p1", "p2", "p3")}
    assert names == {"p3": "선배 A", "p1": "선배 B", "p2": "선배 C"}  # 쓰이지 않은 글은 남는 글자
    assert "제목" not in evidence  # 글 제목(이름이 들어 있을 수 있다)은 넘기지 않는다
    units = eval_ask.answer_units(answer)
    assert [u["where"] for u in units if u["kind"] == "본문"] == ["카드 1 · 선배 A · 본문", "카드 2 · 선배 B · 본문"]


class FakeJudgeClient:
    def __init__(self, payload: dict, stop_reason: str = "end_turn"):
        self.payload, self.stop_reason, self.calls = payload, stop_reason, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            model="claude-test-judge",
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            content=[SimpleNamespace(type="text", text=json.dumps(self.payload, ensure_ascii=False))],
        )


def verdicts(*kinds: str) -> dict:
    return {
        "sentences": [{"n": i, "verdict": kind, "note": "근거에 없음" if kind == "unsupported" else ""} for i, kind in enumerate(kinds, 1)],
        "relevance": 2,
        "relevance_reason": "질문에 직접 답한다.",
    }


def test_judge_row_counts_unsupported_and_keeps_the_sentences():
    units = eval_ask.answer_units(structured())
    client = FakeJudgeClient(verdicts("no_claim", "supported", "supported", "supported", "unsupported", "unsupported"))
    judge = eval_ask.Judge("claude-sonnet-5-5", client=client)
    row = eval_ask.judge_row(judge, "창업한 선배 있어?", "<documents>…</documents>", units)
    assert (row["sentences"], row["supported"], row["unsupported"], row["no_claim"], row["unjudged"]) == (6, 3, 2, 1, 0)
    assert row["faithful"] is False and row["relevance"] == 2 and row["version"] == eval_ask.JUDGE_VERSION
    assert [(s["kind"], s["text"]) for s in row["unsupported_sentences"]] == [("본문", "처음엔 헛돌았고요."), ("맺음말", "작게 먼저 해 보면 좋아요.")]
    assert row["model"] == "claude-test-judge" and judge.tokens == {"input": 1000, "output": 200}
    # 요청 모양: 판정 지시문·구조화 출력, 답변 문장에 번호와 위치가 붙어 있다
    call = client.calls[0]
    assert call["model"] == "claude-sonnet-5-5" and call["system"] == eval_ask.JUDGE_PROMPT
    assert call["output_config"]["format"]["schema"] == eval_ask.JUDGE_SCHEMA
    assert "5. [카드 1 · 선배 A · 본문] 처음엔 헛돌았고요." in call["messages"][0]["content"]


def test_all_supported_or_no_claim_is_faithful():
    units = eval_ask.answer_units(structured())
    judge = eval_ask.Judge("m", client=FakeJudgeClient(verdicts("no_claim", *["supported"] * 5)))
    assert eval_ask.judge_row(judge, "q", "docs", units)["faithful"] is True


def test_sentence_the_judge_skipped_is_not_counted_as_passed():
    units = eval_ask.answer_units(structured())
    judge = eval_ask.Judge("m", client=FakeJudgeClient(verdicts("supported", "supported", "supported")))  # 6문장 중 3개만 판정
    row = eval_ask.judge_row(judge, "q", "docs", units)
    assert row["unjudged"] == 3 and row["faithful"] is False and len(row["unsupported_sentences"]) == 3


def test_judge_result_is_cached_and_failure_is_not():
    units = eval_ask.answer_units(structured())
    client = FakeJudgeClient(verdicts(*["supported"] * 6))
    judge = eval_ask.Judge("m", client=client)
    first = judge.judge("q", "docs", units)
    judge.cache.save()
    again = eval_ask.Judge("m", client=client)  # 새로 만들어도 파일 캐시에서 읽는다
    assert again.judge("q", "docs", units) == first and len(client.calls) == 1
    assert again.judge("다른 질문", "docs", units) is not None and len(client.calls) == 2

    refused = FakeJudgeClient(verdicts(), stop_reason="refusal")
    failing = eval_ask.Judge("m2", client=refused)
    assert failing.judge("q", "docs", units) is None and failing.cache.new == 0


def test_cache_key_changes_with_model_and_prompt_version(monkeypatch):
    a = eval_ask.Judge("model-a", client=FakeJudgeClient(verdicts()))
    b = eval_ask.Judge("model-b", client=FakeJudgeClient(verdicts()))
    assert a.prefix != b.prefix
    monkeypatch.setattr(eval_ask, "JUDGE_VERSION", "v999")
    assert eval_ask.Judge("model-a", client=FakeJudgeClient(verdicts())).prefix != a.prefix


# ---------------------------------------------------------------------------
# 요약·비교
# ---------------------------------------------------------------------------


def result_row(qid, *, type_ok=True, answer_type="answer", delivered=1, unsupported=0, relevance=2, seconds=20.0, judged=True):
    judge = {"sentences": 10, "supported": 10 - unsupported, "unsupported": unsupported, "no_claim": 0, "unjudged": 0,
             "faithful": unsupported == 0, "relevance": relevance, "relevance_reason": "",
             "unsupported_sentences": [{"kind": "맺음말", "where": "맺음말", "text": "…", "note": ""}] * unsupported}
    return {"id": qid, "question": f"테스트 질문 {qid}", "expected_type": "answer", "answer_type": answer_type, "type_ok": type_ok,
            "failed": False, "seconds": seconds, "posts": ["p1"], "expected_delivered": delivered, "expected_total": 2,
            "format_problems": [], "tokens": {"input": 5000, "output": 700, "model": "claude-test"},
            "judge": judge if judged and answer_type == "answer" else None}


def test_summary_numbers():
    questions = [{"id": "q1", "question": "a", "expected_type": "answer", "expected_source_ids": ["p1", "p2"]},
                 {"id": "q2", "question": "b", "expected_type": "answer", "expected_source_ids": ["p9"]},
                 {"id": "q3", "question": "c", "expected_type": "no_evidence"}]
    retrieval = {
        "q1": {"route": "search", "posts": ["p1", "p3"], "tagged_posts": ["p1"], "intent": {"career_paths": ["startup"], "career_fields": []}},
        "q2": {"route": "search", "posts": ["p4"], "tagged_posts": [], "intent": {"career_paths": [], "career_fields": []}},
        "q3": {"route": "search", "posts": [], "tagged_posts": [], "intent": None},
    }
    rows = [result_row("q1", unsupported=2, relevance=1, seconds=10.0), result_row("q2", seconds=30.0),
            result_row("q3", answer_type="no_evidence", seconds=3.0)]
    judge = SimpleNamespace(model="claude-sonnet-5-5", tokens={"input": 9000, "output": 900})
    s = eval_ask.summarize_full(questions, rows, retrieval, RagSettings(), judge, {"input": 100, "output": 10})
    assert (s["questions"], s["type_ok"], s["answers"], s["judged"], s["faithful"]) == (3, 3, 2, 2, 1)
    assert (s["labelled"], s["hit"]) == (2, 1) and s["coverage"] == 0.25  # q1: 정답 글 2개 중 1개 전달, q2: 0
    assert s["faithful_rate"] == 0.5 and s["unsupported_sentences"] == 2 and s["unsupported_by_kind"] == {"맺음말": 2}
    assert s["relevance_avg"] == 1.5 and s["median_seconds"] == 20.0  # 선배 이야기로 답한 질문만 (근거 부족 3초는 뺀다)
    assert s["extracted_tag_questions"] == 1 and s["extracted_tag_match_rate"] == 0.5  # 태그를 뽑은 q1: 전달된 글 2개 중 1개
    assert s["tokens"] == {"answer_input": 15000, "answer_output": 2100, "judge_input": 9000, "judge_output": 900,
                           "intent_input": 100, "intent_output": 10}
    assert s["judge_version"] == eval_ask.JUDGE_VERSION
    assert "테스트 질문" not in json.dumps(s, ensure_ascii=False)  # 요약에는 질문 글·답변 글이 들어가지 않는다 (문서에 옮겨도 되게)


def payload(rows, **summary):
    base = {"judge_model": "claude-sonnet-5-5", "judge_version": "v1", "type_ok": 3, "faithful_rate": 0.5}
    return {"settings": {"top_k": 8, "max_posts": 3}, "summary": {**base, **summary}, "rows": rows}


def test_compare_sorts_questions_into_better_worse_and_mixed(capsys):
    old = payload([result_row("q1", unsupported=2), result_row("q2", relevance=2), result_row("q3", delivered=1, unsupported=1),
                   result_row("q4")])
    new = payload([result_row("q1", unsupported=0), result_row("q2", relevance=1), result_row("q3", delivered=2, unsupported=3),
                   result_row("q4")], faithful_rate=0.75)
    new["settings"]["max_posts"] = 5
    eval_ask.compare_results(old, new, "old.json", "new.json")
    out = capsys.readouterr().out
    better, worse, mixed = (out.split(title)[1].split("\n\n")[0] for title in ("좋아진 질문", "나빠진 질문", "엇갈린 질문"))
    assert "[q1]" in better and "근거 없는 문장 2→0" in better
    assert "[q2]" in worse and "관련성 2→1" in worse
    assert "[q3]" in mixed
    assert "그대로인 질문 1개" in out
    assert "바뀐 설정: max_posts 3 → 5" in out and "충실성 통과율: 0.5 → 0.75 ▲ 좋아짐" in out


def test_compare_skips_judge_scores_when_the_judge_changed(capsys):
    old = payload([result_row("q1", unsupported=2)])
    new = payload([result_row("q1", unsupported=0)], judge_version="v2")
    eval_ask.compare_results(old, new)
    out = capsys.readouterr().out
    assert "판정 기준이 달라요" in out and "충실성 통과율" not in out and "[q1]" not in out


def test_full_run_refuses_without_confirm_cost(monkeypatch, tmp_path, capsys):
    questions = tmp_path / "q.json"
    questions.write_text(json.dumps([{"id": "q1", "question": "테스트", "expected_type": "answer"}]), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["eval_ask.py", str(questions), "--judge"])
    with pytest.raises(SystemExit) as stop:
        eval_ask.main()
    assert stop.value.code == 2 and "--confirm-cost" in capsys.readouterr().out


def test_intent_run_refuses_without_confirm_cost(monkeypatch, tmp_path, capsys):
    """의도 분류 시험도 유료라서 --confirm-cost 없이는 부르지 않는다."""
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([{"text": "안녕", "intent": ["greeting"]}]), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["eval_ask.py", "--intent", str(cases)])
    with pytest.raises(SystemExit) as stop:
        eval_ask.main()
    assert stop.value.code == 2 and "--confirm-cost" in capsys.readouterr().out


def test_recording_generator_keeps_the_docs_the_answer_model_actually_saw():
    """판정 근거는 '다시 찾은 글'이 아니라 답변 모델에게 실제로 넘어간 글이어야 한다 (2026-12-02, #66 뒤 어긋남)."""
    seen = []
    inner = SimpleNamespace(generate=lambda q, docs, **kw: seen.append((q, docs, kw)) or "out", model="m")
    rec = eval_ask.RecordingGenerator(inner)
    docs = [SimpleNamespace(source_id="p1"), SimpleNamespace(source_id="p2")]
    assert rec.generate("질문", docs, intent="x") == "out"
    assert [d.source_id for d in rec.last_docs] == ["p1", "p2"]
    assert seen[0][2] == {"intent": "x"}
    assert rec.model == "m"  # 다른 속성은 원래 답변 모델에게 넘긴다


def test_retrieve_one_applies_the_same_negation_rules_as_the_service(monkeypatch):
    """서비스는 검색 전에 apply_conditions 로 부정 표현을 한 번 더 본다. 평가 도구도 같은 순서여야 한다."""
    called = []
    monkeypatch.setattr(eval_ask, "apply_conditions", lambda intent, text: called.append(text))
    intent = SimpleNamespace(intent="career_question", model_dump=lambda: {})
    found = SimpleNamespace(hits=[], tagged_sources=set(), max_posts=None, by_date=False)
    pipeline = SimpleNamespace(
        analyze_intent=lambda text: intent, retrieve=lambda text, i: found,
        settings=RagSettings(),
    )
    monkeypatch.setattr(eval_ask, "fixed_reply_for", lambda i: None)
    row = eval_ask.retrieve_one(pipeline, {"question": "대학 안 가고 취업한 선배"})
    assert called == ["대학 안 가고 취업한 선배"]
    assert row["route"] == "search"


def test_relevance_without_a_real_reason_is_dropped_but_sentences_are_kept():
    """관련성 0점에 이유가 'x' 처럼 비어 있으면 관련성만 빼고(None) 문장 판정은 그대로 쓴다 (2026-12-02 실제로 있었다)."""
    units = [{"n": 1, "kind": "본문", "where": "카드 1 · 선배 A · 본문", "text": "팀 프로젝트에서 시작했대요."}]
    verdict = {"sentences": [{"n": 1, "verdict": "supported", "note": ""}], "relevance": 0, "relevance_reason": "x"}
    judge = SimpleNamespace(judge=lambda q, e, u: verdict)
    row = eval_ask.judge_row(judge, "질문", "<documents/>", units)
    assert row["relevance"] is None
    assert row["supported"] == 1 and row["faithful"] is True

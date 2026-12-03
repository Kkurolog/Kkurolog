"""인터뷰 넣기 사용량·어림 비용 계산 (app/ingest/usage.py). AI·DB 를 부르지 않는다."""

from app.ingest import usage


def entry(model, i, o, step="analysis"):
    return {"step": step, "model": model, "input_tokens": i, "output_tokens": o, "at": "2026-12-03T10:00:00+09:00"}


def test_price_matches_model_name_with_suffix():
    assert usage.price_of("claude-sonnet-5-5") == (2.0, 10.0)
    assert usage.price_of("claude-sonnet-5-5-20261201") == (2.0, 10.0)
    assert usage.price_of("모르는-모델") is None


def test_summary_and_lines():
    raw = [entry("claude-sonnet-5-5", 20_000, 4_000, "scan"), entry("claude-sonnet-5-5", 30_000, 6_000),
           entry("text-embedding-3-small", 5_000, 0, "embedding"), entry("모르는-모델", 1, 1), {"step": "이상한 값"}]
    total = usage.summarize(raw)
    assert (total.calls, total.input_tokens, total.output_tokens, total.unpriced_calls) == (4, 55_001, 10_001, 1)
    assert total.cost_usd == 0.2001  # 0.08 + 0.12 + 0.0001
    assert [line.cost_usd for line in usage.lines(raw)] == [0.08, 0.12, 0.0001, None]


def test_no_records_means_none():
    assert usage.summarize(None) is None and usage.summarize([]) is None and usage.lines(None) == []

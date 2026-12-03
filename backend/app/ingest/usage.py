"""
인터뷰 넣기에서 AI·임베딩을 부를 때마다 쓴 토큰 수를 남기고, 어림 비용(달러)을 계산한다.

- 기록: import_files.usage (jsonb 목록, supabase/migrations/0009_import_usage.sql). 부를 때마다 한 줄씩 쌓는다.
  '다시 훑기'·'다시 분석'·공개 다시 시도도 따로 쌓여서, 그 파일에 실제로 든 비용 전부가 보인다.
  숫자만 남긴다 (원문·이름은 넣지 않는다).
- 0009 를 실행하기 전 DB(usage 칸이 없음)에서는 기록을 건너뛴다. 업로드·분석·공개는 그대로 된다.
- 비용은 아래 가격표로 계산한 **어림값**이다. 실제 청구액은 Anthropic·OpenAI 콘솔이 정확하다.
  가격이 바뀌면 PRICES_PER_MTOK 와 PRICES_CHECKED 만 고친다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Step = Literal["scan", "analysis", "embedding"]
STEP_NAMES: dict[str, str] = {"scan": "훑기", "analysis": "분석", "embedding": "임베딩"}

# 100만 토큰당 달러 (입력, 출력). Claude: platform.claude.com 가격표 / OpenAI: openai.com 가격표
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-haiku-5-5": (0.10, 0.50),  # 입력 100K 토큰 이하일 때
    "text-embedding-3-small": (0.02, 0.0),
}
PRICES_CHECKED = "2026-12-03"


class UsageEntry(BaseModel):
    """AI·임베딩을 한 번 부른 기록 (import_files.usage 의 한 줄)."""

    step: Step
    model: str
    input_tokens: int = 0
    output_tokens: int = 0  # Claude 는 생각(thinking) 토큰도 출력에 들어간다
    at: datetime


class UsageLine(UsageEntry):
    """화면에 보여 줄 한 줄: 기록 + 어림 비용 (가격표에 없는 모델이면 None)."""

    cost_usd: float | None = None


class UsageSummary(BaseModel):
    """파일 하나의 합계 (목록 화면 한 칸)."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0  # 가격표에 있는 모델만 더한 값
    unpriced_calls: int = 0  # 가격표에 없는 모델로 부른 횟수 (있으면 비용이 실제보다 적게 보인다)
    prices_checked: str = PRICES_CHECKED


def price_of(model: str) -> tuple[float, float] | None:
    """모델 이름으로 가격을 찾는다. 응답의 모델 이름에 날짜 등이 붙어 있어도 앞부분이 같으면 같은 모델로 본다."""
    if model in PRICES_PER_MTOK:
        return PRICES_PER_MTOK[model]
    for name, price in PRICES_PER_MTOK.items():
        if model.startswith(name):
            return price
    return None


def cost_of(entry: UsageEntry) -> float | None:
    price = price_of(entry.model)
    if price is None:
        return None
    return (entry.input_tokens * price[0] + entry.output_tokens * price[1]) / 1_000_000


def parse_entries(raw) -> list[UsageEntry]:
    """DB 값(jsonb 목록) → 기록. 형식이 이상한 줄은 건너뛴다 (보기 기능이 기록 하나 때문에 깨지지 않게)."""
    out: list[UsageEntry] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            out.append(UsageEntry.model_validate(item))
        except ValueError:
            continue
    return out


def lines(raw) -> list[UsageLine]:
    return [UsageLine(**e.model_dump(), cost_usd=_round(cost_of(e))) for e in parse_entries(raw)]


def summarize(raw) -> UsageSummary | None:
    """기록이 없으면 None (0009 전 DB이거나 아직 AI를 부르지 않음)."""
    entries = parse_entries(raw)
    if not entries:
        return None
    total = UsageSummary(calls=len(entries))
    for e in entries:
        total.input_tokens += e.input_tokens
        total.output_tokens += e.output_tokens
        cost = cost_of(e)
        if cost is None:
            total.unpriced_calls += 1
        else:
            total.cost_usd += cost
    total.cost_usd = _round(total.cost_usd) or 0.0
    return total


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)

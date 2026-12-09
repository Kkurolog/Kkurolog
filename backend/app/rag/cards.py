"""
카드형 답변 조립: Claude 가 쓴 카드를 검증해서 학생에게 보여줄 모양으로 만든다. (LLM 이 아니라 코드가 한다)

  1. 인용 검증 (조각 단위)
     - 근거 chunk 가 없거나, Claude 에게 준 적 없는 id 만 단 조각은 버린다
     - 조각이 하나도 안 남은 카드는 통째로 버린다
     - 카드가 0장이면 호출한 쪽(pipeline)이 '근거 부족'으로 바꾼다
  2. 카드별 출처: 살아남은 조각이 인용한 chunk 만 그 카드의 출처가 된다 (하단에 하나로 뭉치지 않는다)
  3. 별명: 공개 등급 L3 인 선배만 별명을 보여 준다. 그 외에는 None → 화면에는 길 이름(label)만 보인다
     - 별명은 식별자가 아니다. 같은 별명을 쓰는 다른 사람이 있을 수 있다 (내부 식별은 person_id)
     - 서로 다른 사람이 같은 별명으로 함께 나오면, 구분할 기수 정보가 아직 없어서 둘 다 None 으로 둔다
  4. 선배 수·인사: headline 의 {n} 을 실제 카드 수로 바꾸고, 학생이 인사했으면 인사 한마디를 앞에 붙인다
  5. 아바타: 선배마다 고정된 번호(avatar-1~7)를 붙인다 (app/avatars.py). 화면이 번호에 맞는 그림을 보여 준다
     - 한 답변 안에서 서로 다른 선배끼리 그림이 겹치면 뒤쪽 선배를 다음 번호로 바꾼다
  6. 글로 풀어 쓰기: 카드를 그리지 못하는 화면도 읽을 수 있게 answer 문자열을 만든다
"""

import logging
import re
from string import ascii_uppercase

from app.avatars import avatar_id_for_key, avatar_ids_without_repeats
from app.rag.models import Chunk, GeneratedCard, GeneratorOutput, RagCard, RagSource, RagStructured

logger = logging.getLogger("uvicorn.error")

MAX_CARDS = 4
MAX_PARAGRAPHS = 2  # 카드 한 장의 본문 문단 수. 문단이 길어진 만큼 수를 줄였다 (지시문 6번과 같다)


# 근황(status_short)과 길 이름(label)은 데이터에 정해 둔 값을 먼저 쓴다 (Chunk.status_at_interview, Chunk.path_label).
# 같은 선배가 질문마다 다르게 보이지 않고, 학교·회사 이름이 섞이지 않게 사람이 확인한 값이다 (docs/DATA.md 1장).
# 값이 없는 글(아직 채우지 않은 글)만 답변 모델이 쓴 label·one_liner 를 쓴다.
STATUS_SHORT_MAX_CHARS = 15  # app/ingest/card_labels.py 의 STATUS_MAX_CHARS 와 같게


# 인터뷰 글은 그 시점의 이야기다. "지금은 ~"처럼 현재로 단정하면 몇 년 전 이야기가 오늘 일처럼 읽힌다.
# 답변 모델에도 쓰지 말라고 하지만(지시문 5·6번), 새어 나온 말은 여기서 '인터뷰 당시'로 바꾼다.
_NOW = re.compile(r"(?<![가-힣])(지금|현재)(은|는|도)(?![가-힣])")


# 이런 문장의 '지금'은 바꾸지 않는다. 바꾸면 뜻이 뒤집힌다.
#   - 모른다고 말하는 문장: "선배가 지금은 어떤지는 알 수 없어요" → "인터뷰 당시에는 어떤지 알 수 없어요" (틀린 말)
#   - 학생에게 건네는 말: "지금은 관심 분야를 넓게 살펴보세요" (학생의 지금이다)
#   - 이미 시점을 밝힌 문장: "인터뷰 당시에는 대학생이었고, 지금은 알 수 없어요"
_KEEP_NOW = re.compile(
    r"알 수 없|알기 어렵|모르|모른|나와 있지 않|나오지 않|글에 없|남아 있지 않|전해지지 않|확인할 수 없"
    r"|보세요|해 봐요|보면 좋|보면 어떨|어때요|어떨까요|해 보는 것도|인터뷰 당시"
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def as_of_interview(text: str | None) -> str | None:
    """
    선배 이야기 문장의 '지금은·현재는·지금도' → '인터뷰 당시에는·인터뷰 당시에도'. 문장마다 따로 본다.
    모른다고 말하는 문장, 학생에게 건네는 문장, 이미 '인터뷰 당시'가 있는 문장은 그대로 둔다 (_KEEP_NOW).
    """
    if not text:
        return text

    def fix(sentence: str) -> str:
        if _KEEP_NOW.search(sentence):
            return sentence
        return _NOW.sub(lambda m: "인터뷰 당시에도" if m.group(2) == "도" else "인터뷰 당시에는", sentence)

    parts = _SENTENCE_END.split(text)
    spaces = _SENTENCE_END.findall(text)
    out = fix(parts[0])
    for space, sentence in zip(spaces, parts[1:]):
        out += space + fix(sentence)
    return out


def apply_interview_tense(structured: "RagStructured") -> "RagStructured":
    """
    머리말·작은 제목·비교·문단형 답변(summary)에 as_of_interview 를 적용한다.
    - 맺음말(closing)은 학생에게 건네는 말이라 적용하지 않는다 ("지금 할 수 있는 것"은 학생의 지금이다).
    - 카드 본문은 선배 1인칭 과거형으로 쓰게 했으므로(지시문 6번) 적용하지 않는다.
      1인칭 문장의 '지금은'을 '인터뷰 당시에는'으로 바꾸면 선배 말투가 어색해진다.
    """
    structured.headline = as_of_interview(structured.headline) or ""
    structured.sub_headline = as_of_interview(structured.sub_headline)
    structured.compare = as_of_interview(structured.compare)
    structured.summary = [as_of_interview(p) for p in structured.summary]
    return structured


RESULT_LINE_CONTINUED = "앞의 선배 이야기를 이어서 가져왔어요"


def result_line_for(structured: RagStructured, is_follow_up: bool, previous_source_ids: list[str]) -> str | None:
    """
    머리말 위 작은 회색 한 줄. 카드가 있는 답변에만 붙인다 (문단형·고정 문구·근거 부족에는 None).
    - 이어지는 질문이고 카드가 모두 앞 답변의 선배면: "앞의 선배 이야기를 이어서 가져왔어요"
      (선배 라벨은 넣지 않는다. 라벨은 답변마다 다시 붙어서 앞 답변과 다를 수 있다)
    - 그 밖: "선배 이야기 N개를 찾았어요" (N = 근거 검증을 통과한 카드 수)
    """
    if not structured.cards:
        return None
    previous = set(previous_source_ids)
    if is_follow_up and previous and all(c.sources and c.sources[0].source_id in previous for c in structured.cards):
        return RESULT_LINE_CONTINUED
    return f"선배 이야기 {len(structured.cards)}개를 찾았어요"


def longest_copy(text: str, source: str) -> int:
    """두 글에서 그대로 겹치는 가장 긴 연속 글자 수 (공백은 하나로 줄여서 센다). 본문이 원문을 얼마나 베꼈는지 본다."""
    a, b = " ".join(text.split()), " ".join(source.split())

    def shares(k: int) -> bool:  # 길이 k 의 같은 조각이 있는가
        pieces = {b[i : i + k] for i in range(len(b) - k + 1)}
        return any(a[i : i + k] in pieces for i in range(len(a) - k + 1))

    # 길이 k 가 겹치면 그보다 짧은 것도 겹친다 → 이분 탐색 (글자마다 비교하면 긴 원문에서 느리다)
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if shares(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def card_copy_lengths(structured: RagStructured, given: dict[str, Chunk]) -> list[int]:
    """
    카드마다: 본문 문단과 그 카드가 인용한 chunk 원문 사이의 가장 긴 연속 일치 글자 수 (가장 큰 값).
    지금은 기록만 하고 막지 않는다. 기준값은 eval30 결과를 보고 정한다.
    """
    out = []
    for card in structured.cards:
        texts = [given[s.chunk_id].content for s in card.sources if s.chunk_id in given]
        out.append(max((longest_copy(p, t) for p in card.body for t in texts), default=0))
    return out


def interview_year(sources: list[RagSource]) -> int | None:
    """카드의 첫 출처가 쓰인 해. 화면이 "2022년 인터뷰" 배지로 보여 준다. 날짜를 모르면 None."""
    for s in sources:
        match = re.match(r"(\d{4})", s.published_at or "")
        if match:
            return int(match.group(1))
    return None


def fixed_card_text(chunks: list[Chunk]) -> tuple[str | None, str | None]:
    """
    카드가 인용한 조각들에서 데이터에 정해 둔 (택한 길, 근황)을 찾는다. 없으면 None.
    카드 한 장은 선배 한 명이다 → 첫 조각과 같은 사람·같은 글의 값만 본다 (공동 인터뷰에서 다른 사람 값이 섞이지 않게).
    """
    if not chunks:
        return None, None
    first = chunks[0]
    same_person = [c for c in chunks if c.person_id == first.person_id]
    label = next((c.path_label.strip() for c in same_person if (c.path_label or "").strip()), None)
    status = next((c.status_at_interview.strip() for c in same_person
                   if c.source_id == first.source_id and (c.status_at_interview or "").strip()), None)
    return label, status


def status_short_for(chunks: list[Chunk], written: str | None) -> str | None:
    """데이터에 정해 둔 근황이 있으면 그 값, 없으면 답변 모델이 쓴 것(written)."""
    return fixed_card_text(chunks)[1] or (written or "").strip() or None


def label_for(chunks: list[Chunk], written: str | None) -> str:
    """데이터에 정해 둔 택한 길이 있으면 그 값, 없으면 답변 모델이 쓴 것(written)."""
    return fixed_card_text(chunks)[0] or (written or "").strip()


GREETING_PREFIX = "안녕하세요! "


def _avatar_key(chunk: Chunk) -> str:
    """아바타를 정할 때 쓰는 사람 key: person_id, 없으면 글번호. 밖으로 내보내지 않는다."""
    return chunk.person_id or chunk.source_id


def avatar_id_for(chunk: Chunk) -> str:
    """
    선배마다 고정된 아바타 번호 ('avatar-1'~'avatar-7'). 같은 선배는 어느 답변에서든 같은 값이 나온다.
    내부 ID(person_id, 없으면 글번호)로 정한다. 내부 ID 자체는 내보내지 않는다. (계산은 app/avatars.py)
    한 답변 안의 겹침 피하기는 compose 에서 avatar_ids_without_repeats 로 한다.
    """
    return avatar_id_for_key(_avatar_key(chunk))


def fill_headline(headline: str, count: int, greeted: bool) -> str:
    """
    headline 의 {n} 자리를 실제 카드 수로 바꾼다 (근거 검증에서 카드가 빠질 수 있어서 Claude 가 세지 않는다).
    학생이 인사했으면 인사 한마디를 앞에 붙인다.
    """
    text = headline.strip().replace("{n}", str(count))
    return GREETING_PREFIX + text if greeted and text else text


def assemble_cards(
    output: GeneratorOutput, given: dict[str, Chunk], to_source, greeted: bool = False
) -> RagStructured | None:
    """
    given: Claude 에게 넘긴 chunk (id → Chunk). to_source: 공개 등급 규칙을 적용해 출처로 바꾸는 함수.
    greeted: 학생이 인사를 했는지 (1차 의도 분석). 보여줄 카드가 하나도 없으면 None.
    """
    kept: list[tuple[GeneratedCard, list[str], list[str]]] = []  # (카드, 살아남은 조각, 인용한 chunk id)
    unknown: list[str] = []
    for card in output.cards:
        pieces: list[str] = []
        ids: list[str] = []
        for piece in card.body:
            text = piece.text.strip()
            valid = [i for i in piece.chunk_ids if i in given]
            unknown += [i for i in piece.chunk_ids if i not in given]
            if text and valid:
                if len(pieces) == MAX_PARAGRAPHS:  # 넘치는 문단은 버린다 (그 문단의 출처도 붙이지 않는다)
                    logger.warning("문단이 %d개보다 많이 왔어요. 앞의 것만 씁니다.", MAX_PARAGRAPHS)
                    break
                pieces.append(text)
                ids += valid
        if pieces and label_for([given[i] for i in dict.fromkeys(ids)], card.label):
            kept.append((card, pieces, list(dict.fromkeys(ids))))
    if unknown:
        logger.warning("Claude 가 근거에 없는 chunk id 를 냈어요: %s", unknown)
    if len(kept) > MAX_CARDS:
        logger.warning("카드가 %d장 왔어요. 앞의 %d장만 씁니다.", len(kept), MAX_CARDS)
        kept = kept[:MAX_CARDS]
    if not kept:
        return None

    people = [_public_person(ids, given) for _, _, ids in kept]
    # 한 답변 안에서 서로 다른 선배끼리 같은 그림이 나오지 않게 한다 (같은 선배는 같은 그림)
    avatars = avatar_ids_without_repeats([_avatar_key(given[ids[0]]) for _, _, ids in kept])
    cards = []
    for (card, pieces, ids), person, avatar in zip(kept, people, avatars):
        sources = [to_source(given[i]) for i in ids]
        cited = [given[i] for i in ids]
        status = status_short_for(cited, card.one_liner)
        cards.append(
            RagCard(
                nickname=None,  # 별명은 보여 주지 않는다. 화면에는 '선배 A' 라벨(senior_label)이 나온다 → apply_senior_labels
                label=label_for(cited, card.label),
                one_liner=status,  # 예전 화면이 읽는 칸. status_short 와 같은 값을 넣는다
                status_short=status,
                interview_year=interview_year(sources),
                body=pieces,
                sources=sources,
                avatar_id=avatar,
            )
        )
    return RagStructured(
        headline=fill_headline(output.headline, len(cards), greeted),
        compare=(output.compare or "").strip() or None if len(cards) > 1 else None,
        cards=cards,
        closing=(output.closing or "").strip() or None,
    )


_LABEL = re.compile(r"선배 ([A-Z])(?![A-Za-z])")


def apply_senior_labels(
    structured: RagStructured, doc_labels: dict[str, str], known: dict[str, str] | None = None
) -> RagStructured:
    """
    별명 대신 '선배 A/B/C' 라벨을 붙인다. 화면에 나오는 순서대로 A 부터 매긴다.
    doc_labels: 답변 모델에게 글을 줄 때 붙인 라벨 {글번호: '선배 B'}. 모델은 글에서 이 라벨로 선배를 부른다.
    답변에 실제로 쓰인 글만 남으므로(예: B·C 만 쓰임), 보이는 순서(카드 → 문단 출처)대로 A·B 로 바꿔 붙이고
    본문·머리말·맺음말 속 라벨도 같이 바꾼다. 카드 제목, 출처, 본문의 라벨이 서로 같은 선배를 가리키게 된다.
    known: 이 대화에서 글마다 이미 보여 준 라벨 {글번호: '선배 C'}. 있으면 한 대화 안에서 같은 글에 같은 라벨을 쓴다:
           이미 보여 준 글은 그 라벨 그대로 두고, 처음 나오는 글에만 아직 쓰지 않은 글자를 보이는 순서대로 붙인다.
           (doc_labels 는 app/rag/pointing.py labels_for_posts 가 만든 것: 보여 준 글 = 그때 라벨, 새 글 = 안 쓴 글자)
    """
    order = [s.source_id for card in structured.cards for s in card.sources[:1]]
    order += [s.source_id for s in structured.summary_sources]
    order = list(dict.fromkeys(order))
    if known:
        kept = {sid: label for sid, label in doc_labels.items() if known.get(sid) == label}  # 이미 보여 준 글
        free = [c for c in ascii_uppercase if f"선배 {c}" not in set(known.values()) | set(kept.values())]
        final = {sid: kept.get(sid) or f"선배 {free.pop(0)}" for sid in order if sid in kept or free}
        spare = free  # 답변에 안 쓰인 새 글의 라벨은 남은 글자로 민다
    else:
        kept = {}
        final = {sid: f"선배 {chr(ord('A') + i)}" for i, sid in enumerate(order)}
        spare = [chr(ord("A") + i) for i in range(len(order), 26)]
    # 모델이 쓴 라벨(글 순서 기준) → 화면 라벨. 답변에 안 쓰인 글의 라벨은 뒤쪽 글자로 밀어 겹치지 않게 한다
    mapping = {doc_labels[sid][-1]: final[sid][-1] for sid in order if sid in doc_labels and sid in final}
    for sid, label in doc_labels.items():
        if sid not in final and sid not in kept and spare:
            mapping[label[-1]] = spare.pop(0)

    def relabel(text: str | None) -> str | None:
        return _LABEL.sub(lambda m: f"선배 {mapping.get(m.group(1), m.group(1))}", text) if text else text

    structured.headline = relabel(structured.headline) or ""
    structured.compare = relabel(structured.compare)
    structured.sub_headline = relabel(structured.sub_headline)
    structured.closing = relabel(structured.closing)
    structured.summary = [relabel(p) for p in structured.summary]
    for card in structured.cards:
        card.body = [relabel(p) for p in card.body]
        card.senior_label = final.get(card.sources[0].source_id, "") if card.sources else ""
        for src in card.sources:
            src.senior_label = final.get(src.source_id, card.senior_label)
    for src in structured.summary_sources:
        src.senior_label = final.get(src.source_id, "")
    return structured


def valid_summary(output: GeneratorOutput, given: dict[str, Chunk], limit: int) -> tuple[list[str], list[str]]:
    """근거가 확인된 summary 문단과, 그 문단들이 인용한 chunk id (최대 limit 문단)."""
    paragraphs: list[str] = []
    ids: list[str] = []
    for piece in output.summary:
        text = piece.text.strip()
        valid = [i for i in piece.chunk_ids if i in given]
        if text and valid and len(paragraphs) < limit:
            paragraphs.append(text)
            ids += valid
    return paragraphs, list(dict.fromkeys(ids))


_INSTEAD = re.compile(r"^(대신\s[^.!?]*?있어요[.!]?)\s*")


def lift_sub_headline(structured: RagStructured, compare: str | None) -> RagStructured:
    """
    글이 물은 주제를 직접 다루지 않을 때(유형 F) "대신 ~ 이야기가 있어요."를 머리말 아래의 작은 제목으로 올린다.
    모델이 compare 에 썼으면 그것을, 첫 문단의 첫 문장으로 썼으면 그 문장을 떼어 온다 (본문에 두 번 나오지 않게).
    """
    text = (compare or "").strip()
    if structured.summary:
        match = _INSTEAD.match(structured.summary[0])
        if match:
            text = text or match.group(1)
            rest = structured.summary[0][match.end():].strip()
            structured.summary = ([rest] if rest else []) + structured.summary[1:]
    if text:
        structured.sub_headline = text
        if structured.compare and structured.compare.strip() == text:
            structured.compare = None  # 같은 문장을 회색 한 줄로 또 보여 주지 않는다
    return structured


MAX_MIXED_SUMMARY_PARAGRAPHS = 1  # 혼합형 답변에서 카드 위에 두는 공통 방법 문단 수
MAX_SUMMARY_PARAGRAPHS = 3  # 정리형 답변의 문단 수 (지시문 17번과 같다)


def assemble_summary(output: GeneratorOutput, given: dict[str, Chunk], to_source, greeted: bool) -> RagStructured | None:
    """
    정리형 답변(방법·팁 질문) 조립. 선배별 카드로 나누지 않고 문단 글로 답한다.
    카드와 같은 규칙으로 검증한다: 근거 chunk 가 없는 문단은 버리고, 하나도 안 남으면 None (→ 근거 부족).
    출처는 살아남은 문단이 인용한 chunk 만 모아 답변 맨 아래에 한 번 보여 준다.
    """
    paragraphs: list[str] = []
    ids: list[str] = []
    unknown: list[str] = []
    for piece in output.summary:
        text = piece.text.strip()
        valid = [i for i in piece.chunk_ids if i in given]
        unknown += [i for i in piece.chunk_ids if i not in given]
        if text and valid and len(paragraphs) < MAX_SUMMARY_PARAGRAPHS:
            paragraphs.append(text)
            ids += valid
    if unknown:
        logger.warning("Claude 가 근거에 없는 chunk id 를 냈어요: %s", unknown)
    if not paragraphs:
        return None
    return RagStructured(
        headline=fill_headline(output.headline, len(paragraphs), greeted),
        compare=None,
        cards=[],
        summary=paragraphs,
        summary_sources=[to_source(given[i]) for i in dict.fromkeys(ids)],
        closing=(output.closing or "").strip() or None,
    )


def _public_person(ids: list[str], given: dict[str, Chunk]) -> tuple[str, str] | None:
    """
    카드가 인용한 chunk 가 모두 같은 사람의 것이고 전부 L3 일 때만 (person_id, 별명).
    한 조각이라도 익명 글에서 왔으면 None (별명을 붙이면 익명 글의 주인이 드러난다).
    """
    chunks = [given[i] for i in ids]
    person_ids = {c.person_id for c in chunks}
    if len(person_ids) != 1 or any(c.visibility != "L3" for c in chunks):
        return None
    nickname = chunks[0].nickname.strip()
    return (chunks[0].person_id, nickname) if nickname else None


def _nickname(person: tuple[str, str] | None, people: list[tuple[str, str] | None]) -> str | None:
    if person is None:
        return None
    same_name_other_person = any(p is not None and p[1] == person[1] and p[0] != person[0] for p in people)
    return None if same_name_other_person else person[1]


# ---------------------------------------------------------------------------
# 글로 풀어 쓰기
# ---------------------------------------------------------------------------
_DATE = re.compile(r"^(\d{4})(?:-(\d{1,2}))?")


def format_when(published_at: str | None) -> str | None:
    """'2024-11-06' → '2024년 11월', '2022' → '2022년'. 모르면 None."""
    match = _DATE.match(published_at or "")
    if not match:
        return None
    return f"{match[1]}년 {int(match[2])}월" if match[2] else f"{match[1]}년"


def source_text(sources: list[RagSource]) -> str:
    """카드 한 장의 출처를 한 줄로. 같은 글은 한 번만. 예: '2024년 11월 글', '2024년 4월, 「글 제목」'"""
    seen: dict[str, str] = {}
    for s in sources:
        when = format_when(s.published_at)
        if s.title:
            label = f"{when}, 「{s.title}」" if when else f"「{s.title}」"
        else:
            label = f"{when} 글" if when else "선배 글"
        seen.setdefault(s.source_id, label)
    return " · ".join(seen.values())


def card_title(card: RagCard) -> str:
    return f"{card.senior_label} · {card.label}" if card.senior_label else card.label


def compose_text(structured: RagStructured) -> str:
    """카드형 답변을 문단형 글로 푼다. 문단 사이는 빈 줄 (화면이 빈 줄로 문단을 나눈다)."""
    parts = [p for p in (structured.result_line, structured.headline) if p]  # 결과 줄은 머리말 위 (generator.previous_gist 가 건너뛴다)
    if structured.sub_headline:
        parts.append(structured.sub_headline)
    if structured.compare:
        parts.append(structured.compare)
    parts += structured.summary  # 문단형이면 문단들만, 혼합형이면 공통 방법 문단이 카드 위에 온다
    for n, card in enumerate(structured.cards, start=1):
        lines = [f"{n}. {card_title(card)}"]
        badge = f"[{card.interview_year}년 인터뷰]" if card.interview_year else ""
        status_line = " ".join(filter(None, [badge, card.status_short]))
        if status_line:
            lines.append(status_line)
        lines += card.body
        lines.append(f"({source_text(card.sources)})")
        parts.append("\n".join(lines))
    if structured.closing:
        parts.append(structured.closing)
    if structured.summary_sources:  # 정리형 답변의 출처는 맨 아래에 한 번
        parts.append(f"({source_text(structured.summary_sources)})")
    return "\n\n".join(parts)

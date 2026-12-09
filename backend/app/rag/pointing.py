"""
학생이 바로 앞 답변의 선배를 가리켰는지 찾는다 ("선배 C는 대학에 갔어?", "두 번째 선배 얘기 더 해줘").

왜 필요한가: 답변의 선배는 '선배 A/B/C' 라벨로만 보인다. 학생이 그 라벨로 다시 물으면,
           검색은 글자가 비슷한 글을 새로 찾을 뿐이라 가리킨 선배의 글이 빠지거나 다른 선배가 답으로 나왔다.
           그래서 가리킨 선배의 글번호를 찾아, 그 글로 답하게 한다 (pipeline 이 그 글을 고정한다).

- 규칙(정규식)으로만 찾는다. 모델을 부르지 않는다.
- 화면이 앞 답변의 글번호(previous_source_ids)와 그 글의 라벨(previous_source_labels)을 함께 보낸다.
  "선배 C" 같은 글자는 라벨로, "두 번째 선배" 같은 순번은 보인 순서로 찾는다.
  라벨이 오지 않으면(예전 화면·예전에 저장된 대화) 보인 순서대로 A·B·C 로 본다.
- 멘토 요청("두 번째 선배 프로필 추천해줘")은 의도 분석의 shown_index 가 따로 처리한다 (pipeline.mentor_answer).
"""

import re
from typing import NamedTuple

MAX_POINTED = 3  # 한 번에 가리킬 수 있는 선배 수 ("선배 A랑 선배 C 비교해줘")

_ORDINALS = {"첫": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5}
_WHO = r"(?:선배|분|사람|카드)"
# "선배 C", "선배C" / "C 선배", "C선배" (앞에 영문이 붙어 있으면 낱말의 일부다: "IT 선배"는 아니다)
_LETTER_AFTER = re.compile(r"선배\s*([A-Za-z])(?![A-Za-z])")
_LETTER_BEFORE = re.compile(r"(?<![A-Za-z])([A-Za-z])\s*선배")
# "두 번째 선배", "첫번째 분" / "2번 선배", "3번째 사람"
_ORDINAL = re.compile(rf"(첫|두|둘|세|셋|네|넷|다섯)\s*번째\s*{_WHO}")
_NUMBER = re.compile(rf"([1-9])\s*번(?:째)?\s*{_WHO}")
_LAST = re.compile(rf"마지막\s*{_WHO}")
# 가리킨 말 바로 뒤에 오면 '그 선배를 빼 달라'는 뜻이다 ("선배 A 말고 다른 선배")
_NOT_THIS = re.compile(r"\s*(?:은|는|이|가|도)?\s*(?:말고|빼고|제외|외에|아닌|아니고)")
# 화면이 보낸 라벨로 받아들이는 모양. 이 모양이 아니면 쓰지 않는다 (라벨은 답변 모델에 넘기는 글의 이름이 된다)
_SENIOR_LABEL = re.compile(r"^선배 [A-Z]$")
LAST = -1  # '마지막 선배'


class Pointed(NamedTuple):
    """가리킨 선배 한 명: 그 선배의 글번호와 앞 답변에서의 라벨."""

    source_id: str
    label: str  # "선배 C"


def pointers(text: str) -> list[tuple[str, int]]:
    """
    학생의 말에서 선배를 가리킨 말을 나온 순서대로 찾는다.
    ("letter", 3) = "선배 C" / ("order", 2) = "두 번째 선배" / ("order", LAST) = "마지막 선배"
    """
    found: list[tuple[int, tuple[str, int]]] = []  # (말에서의 위치, 가리킨 것)

    def add(match: re.Match, kind: str, number: int) -> None:
        if _NOT_THIS.match(text, match.end()):  # "선배 A 말고"
            return
        found.append((match.start(), (kind, number)))

    for m in _LETTER_AFTER.finditer(text):
        add(m, "letter", ord(m.group(1).upper()) - ord("A") + 1)
    for m in _LETTER_BEFORE.finditer(text):
        add(m, "letter", ord(m.group(1).upper()) - ord("A") + 1)
    for m in _ORDINAL.finditer(text):
        add(m, "order", _ORDINALS[m.group(1)])
    for m in _NUMBER.finditer(text):
        add(m, "order", int(m.group(1)))
    for m in _LAST.finditer(text):
        add(m, "order", LAST)
    return list(dict.fromkeys(pointer for _, pointer in sorted(found)))


def shown_seniors(source_ids: list[str] | None, labels: list[str] | None = None) -> list[Pointed]:
    """
    앞 답변에 보인 선배들 (보인 순서, 선배마다 첫 글 하나).
    라벨이 글번호와 짝이 맞게 왔으면 그 라벨을 쓴다. 카드 한 장이 글 두 편을 인용해도 한 선배로 센다.
    짝이 안 맞거나 모양이 다르면 글번호 순서대로 A·B·C 로 본다.
    """
    ids = list(source_ids or [])
    given = list(labels or [])
    if ids and len(given) == len(ids) and all(_SENIOR_LABEL.match(label) for label in given):
        first: dict[str, str] = {}
        for source_id, label in zip(ids, given):
            first.setdefault(label, source_id)
        return [Pointed(source_id, label) for label, source_id in first.items()]
    distinct = list(dict.fromkeys(ids))[:26]
    return [Pointed(source_id, f"선배 {chr(ord('A') + i)}") for i, source_id in enumerate(distinct)]


def pointed_seniors(
    text: str, previous_source_ids: list[str] | None, previous_source_labels: list[str] | None = None
) -> list[Pointed]:
    """
    학생이 가리킨 앞 답변의 선배들 (가리키지 않았으면 빈 목록). 앞 답변에 보인 순서대로 돌려준다.
    앞 답변에 없는 선배("선배 E"인데 선배가 세 명)는 버린다. 가리킨 선배가 너무 많으면 고정하지 않는다.
    """
    shown = shown_seniors(previous_source_ids, previous_source_labels)
    if not shown:
        return []
    by_label = {senior.label: senior for senior in shown}
    picked: list[Pointed] = []
    for kind, number in pointers(text):
        if kind == "letter":
            senior = by_label.get(f"선배 {chr(ord('A') + number - 1)}")
        elif number == LAST:
            senior = shown[-1]
        else:
            senior = shown[number - 1] if 1 <= number <= len(shown) else None
        if senior is not None and senior not in picked:
            picked.append(senior)
    if not picked or len(picked) > MAX_POINTED:
        return []
    return [senior for senior in shown if senior in picked]

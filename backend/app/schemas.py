"""
API에서 주고받는 데이터의 "모양"을 정의하는 파일.

- 프론트엔드는 이 모양을 기준으로 화면을 그린다.
  (frontend/src/lib/api.ts 의 타입과 맞춰야 한다)
- 나중에 가짜 답변을 실제 RAG로 바꿔도 이 모양은 그대로 유지한다.
  모양을 바꿔야 하면 프론트엔드 담당자와 먼저 이야기하자.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SeniorLabel(BaseModel):
    """글 하나와 그 글의 선배를 화면에서 부른 라벨 (AskRequest.senior_labels)."""

    source_id: str = Field(..., min_length=1, max_length=40, description="글 번호 (Source.interview_id)")
    label: str = Field(..., min_length=1, max_length=10, description="선배 라벨", examples=["선배 C"])


class AskRequest(BaseModel):
    """
    학생이 보내는 질문.

    저장: question 과 그 답변은 이름 없이 ask_logs 에 저장한다 (app/asklog, 서비스 품질을 높이는 데에만 쓴다).
    그 밖의 값(previous_*, seen_source_ids, *_shown)은 이번 답을 만드는 데만 쓰고 따로 저장하지 않는다.
    IP·브라우저 익명 ID·이름·메일도 저장하지 않는다.
    """

    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="학생이 입력한 질문",
        examples=["대학을 바로 가지 않고 취업한 선배들은 왜 그렇게 선택했어?"],
    )
    # [추가] 같은 대화에서 바로 앞에 한 질문. "더 자세히 알려줘" 같은 이어지는 질문을 이해하는 데만 쓴다.
    # 이 값은 따로 저장하지 않는다 (그 질문을 보냈을 때 이미 한 줄로 기록됐다). 안 보내도 된다 (그러면 질문을 따로따로 이해한다)
    previous_question: str | None = Field(None, max_length=1000, description="바로 앞 질문 (없으면 null)")
    # [추가] 그 앞 질문에 꾸로록이 한 답(글). 이어지는 질문에 같은 답을 되풀이하지 않게 하는 데만 쓴다. 이 값은 따로 저장하지 않는다
    previous_answer: str | None = Field(None, max_length=6000, description="바로 앞 답변 (없으면 null)")
    # [추가] 이 대화에서 이미 본 글 번호(Source.interview_id). "다른 선배 얘기도 들려줘"일 때 그 글을 빼고 찾는다. 저장하지 않는다
    seen_source_ids: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=60, description="이 대화에서 이미 보여 준 글 번호"
    )
    # [추가] 이 대화의 앞 답변들이 근거로 삼은 조각 번호 (AskResponse.used_chunk_ids 를 모은 것). 같은 선배가 다시 나올 때
    # 이미 보여 준 문장을 되풀이하지 않게 답변 모델에 알린다. 저장하지 않는다
    seen_chunk_ids: list[Annotated[str, Field(max_length=60)]] = Field(
        default_factory=list, max_length=200, description="이 대화에서 이미 답변에 쓰인 조각 번호"
    )
    # [추가] 이 대화에서 상담 번호 안내를 이미 받았는지. true 면 같은 긴 안내를 되풀이하지 않고 짧게 준다
    safety_notice_shown: bool = Field(False, description="상담 번호 안내를 이미 보여 줬는지")
    # [추가] 이 대화에서 '위기 안내 전체 문구'를 이미 받았는지. true 일 때만 위기 안내를 짧은 형태(번호만)로 준다.
    # (가벼운 안내의 번호 한 줄만 본 학생에게는 처음 위기 안내를 전체로 보여 줘야 해서 따로 둔다)
    crisis_notice_shown: bool = Field(False, description="위기 안내 전체 문구를 이미 보여 줬는지")
    # [추가] 이 대화에서 "다른 선배 이야기도 더 있어요"를 이미 봤는지. true 면 다시 붙이지 않는다 (대화당 한 번)
    more_hint_shown: bool = Field(False, description="'다른 선배 이야기도 더 있어요'를 이미 보여 줬는지")
    # [추가] 바로 앞 답변에 쓴 글 번호 (화면에 보인 순서). "첫 번째 선배 프로필 추천해줘"처럼 멘토를 찾을 때,
    # 그 선배와 같은 길·분야의 멘토를 고르는 데 쓴다. 저장하지 않는다
    previous_source_ids: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=10, description="바로 앞 답변에 쓴 글 번호"
    )
    # [추가] 위 글들의 선배 라벨 ("선배 A"). previous_source_ids 와 같은 순서·같은 개수. "선배 C는 대학에 갔어?"처럼
    # 앞 답변의 선배를 가리켜 다시 물었을 때 그 선배의 글로 답하는 데 쓴다 (app/rag/pointing.py). 저장하지 않는다.
    # 보내지 않으면 보인 순서대로 A·B·C 로 본다 (예전 화면도 그대로 동작)
    previous_source_labels: list[Annotated[str, Field(max_length=10)]] = Field(
        default_factory=list, max_length=10, description="바로 앞 답변에 쓴 글의 선배 라벨"
    )
    # [추가] 이 대화에서 글마다 보여 준 선배 라벨 (처음 보인 순서). 한 대화 안에서 같은 글에 같은 라벨을 쓰는 데 쓴다:
    # 앞에서 '선배 C'였던 글은 뒤의 답에서도 '선배 C'로, 처음 나오는 글은 아직 쓰지 않은 글자로 부른다. 저장하지 않는다
    senior_labels: list[SeniorLabel] = Field(
        default_factory=list, max_length=60, description="이 대화에서 글마다 보여 준 선배 라벨"
    )


class Source(BaseModel):
    """
    답변의 근거가 된 인터뷰 구간 하나.

    공개 등급(visibility, docs/DATA.md):
      - L0: 사용 불가 → 출처로 만들 수 없다 (만들려고 하면 오류)
      - L1: 익명으로 답변 근거만 → excerpt 를 자동으로 비운다 (원문 비공개)
      - L2: 익명 원문 구간 노출 → excerpt 는 채운다
      - L3: 실명·멘토 연결 가능 → excerpt 를 채우고 url·title 도 보여준다
    url(원문 글 주소)과 title(글 제목)은 L3 일 때만 남긴다. gschool.kr 원문에는 작성자 이름이 있어서,
    L1·L2(익명) 글의 링크를 주면 누구인지 드러나기 때문이다.
    visibility 를 안 주면(None) 예전처럼 excerpt 를 그대로 보여준다. (demo·하위 호환, url 은 비움)
    """

    alumni: str = Field(..., description="화면에 보여줄 이름 (예: '졸업생 A'). 공개 등급에 따라 익명")
    excerpt: str | None = Field(
        None, description="인터뷰에서 가져온 관련 구간. L1(원문 비공개)이면 null, 그 외에는 항상 채운다"
    )
    interview_id: str = Field(..., description="원본 인터뷰를 찾기 위한 ID")
    # --- 아래는 새로 추가한 선택 필드 (docs/proposals/ask-plan.md) ---
    visibility: Literal["L1", "L2", "L3"] | None = Field(None, description="공개 등급. 없으면 demo 데이터")
    senior_label: str | None = Field(None, description="이 글의 선배를 부르는 라벨 ('선배 A'). 본문·카드 제목의 라벨과 같다")
    date: str | None = Field(None, description="글·인터뷰 날짜 (예: '2021-05'). 오래된 정보인지 알려주는 용도")
    url: str | None = Field(None, description="원문 글 주소. L3 일 때만 채우고, 그 외에는 null (익명 보호)")
    title: str | None = Field(
        None, description="원문 글 제목. 제목에 졸업생 이름이 들어 있을 수 있어 L3 일 때만 채운다 (url 과 같은 규칙)"
    )

    @model_validator(mode="before")
    @classmethod
    def _apply_visibility(cls, data: object) -> object:
        """공개 등급 규칙을 여기서 강제한다. 실수로 L1 원문이나 익명 글의 링크가 응답에 나가는 일을 막는다."""
        if isinstance(data, dict):
            visibility = data.get("visibility")
            if visibility == "L0":
                raise ValueError("L0(사용 불가) 자료는 출처로 쓸 수 없어요")
            if visibility == "L1":
                data = {**data, "excerpt": None}
            if visibility != "L3":
                data = {**data, "url": None, "title": None}
            elif not data.get("title"):
                data = {**data, "title": None}  # 빈 문자열은 null 로 통일
        return data


# 답변 종류 (프론트가 화면을 다르게 그릴 때 쓴다)
#   answer      : 근거를 바탕으로 한 일반 답변
#   no_evidence : 근거 부족 → 멘토 추천으로 연결
#   off_topic   : 진로·경험과 무관한 질문 → 정중히 안내
#   safety      : 위기 신호(자해·학대 등) → 상담 안내. 멘토 추천을 띄우지 않는 게 좋다
AnswerType = Literal["answer", "no_evidence", "off_topic", "safety"]

# 1차 의도 분석 결과 (app/rag/intent.py 의 Intent 와 같아야 한다)
#   greeting        : 인사만
#   about_service   : 꾸로록이 뭔지·뭘 할 수 있는지·어떻게 쓰는지
#   career_question : 진로·거캠 생활 질문 (검색 + 답변 생성)
#   smalltalk       : 감사·칭찬·웃음처럼 묻지 않는 가벼운 말
#   unclear         : 막연해서 분야를 못 잡음 → 되묻기
#   out_of_scope    : [추가] 진로·거캠 밖의 질문·부탁 (교과 개념·시사·실시간 정보·과제 대행 등) → 고정 문구.
#                     answer_type 은 off_topic. 이어 줄 진로 분야가 있으면 follow_ups 에 추천 질문 하나
Intent = Literal["greeting", "about_service", "career_question", "mentor_request", "smalltalk", "unclear", "out_of_scope"]

# about_service 안에서 무엇을 묻는지 (app/rag/intent.py 의 AboutAspect 와 같아야 한다)
#   what: 뭘 할 수 있어 / why: 왜 만들었어 / who: 누가·어디서 만들었어
#   who_team: [추가] 만든 학생들이 어떤 학생들인지 / who_detail: [추가] 팀원 개인에 대한 더 깊은 질문 (알려 주지 않음)
#   data: 자료가 어디서 났어 / trust: 믿어도 돼 / privacy: 내 질문 저장돼 / privacy_who: 내 질문 누가 봐
#   contact: [추가] 선배에게 보낸 메일이 어떻게 전해지는지 (바로 가는지, 답장은 어디로 오는지)
AboutAspect = Literal[
    "what", "name", "why", "story", "survey", "difference", "goal", "stage", "who", "who_team", "who_detail", "data",
    "trust", "privacy", "privacy_who", "contact",
]


class AnswerCard(BaseModel):
    """
    카드형 답변의 카드 한 장 = 선배 한 명의 이야기.
    실명과 내부 ID 는 넣지 않는다. 별명도 공개 등급 L3 인 선배만 넣는다.
    """

    id: str = Field(..., description="카드 ID (예: 'card-1'). 화면에서 목록 key 와 순번으로 쓴다")
    nickname: str | None = Field(
        None, description="선배 별명 (예: '꿍이'). 공개 등급 L3 일 때만. null 이면 label 을 제목으로 쓴다"
    )
    senior_label: str | None = Field(None, description="'선배 A' 같은 라벨. 카드 제목에 별명 대신 보여 준다")
    label: str = Field(..., description="그 선배가 택한 길 = 어떻게 갔나 (예: '작게 바로 시작한 길')")
    one_liner: str | None = Field(None, description="status_short 와 같은 값. 예전 화면용이라 새 화면은 쓰지 않는다")
    status_short: str | None = Field(
        None, description="인터뷰 당시의 상태. 명사형 15자 이내, 회사·학교 이름 없음 (예: '대학생 · 프로젝트 활동'). 모르면 null"
    )
    interview_year: int | None = Field(None, description="그 글이 쓰인 해 (예: 2022). 화면이 '2022년 인터뷰' 배지로 보여 준다")
    body: list[str] = Field(..., description="본문 문단 1~2개. 근거가 확인된 것만 남는다. 선배 1인칭 해요체('~했어요')로 쓴 글이다")
    sources: list[Source] = Field(..., description="이 카드가 인용한 글 (카드별 출처, 보통 1개)")
    avatar_id: str = Field(
        ..., description="'avatar-1'~'avatar-7'. 같은 선배는 어느 답변에서든 같은 값 (그림: frontend/public/avatars)"
    )


class StructuredAnswer(BaseModel):
    """카드형 답변. 제목만 읽어도 선배들의 길이 어떻게 다른지 보이게 한다."""

    # [추가] 머리말 위의 작은 회색 한 줄. 카드가 있는 답변에만 온다 (문단형·안내 문구에는 null)
    result_line: str | None = Field(
        None, description="머리말 위 작은 한 줄: '선배 이야기 2개를 찾았어요' / '앞의 선배 이야기를 이어서 가져왔어요'"
    )
    headline: str = Field(..., description="질문에 대한 한 문장 답")
    # [추가] 머리말 바로 아래의 작은 제목. 글이 물은 주제를 직접 다루지 않을 때 "대신 ~ 이야기가 있어요."가 온다
    sub_headline: str | None = Field(None, description="머리말 아래 작은 제목 (주제를 직접 다룬 글이 적을 때)")
    compare: str | None = Field(None, description="선배들의 길이 어떻게 다른지 한 줄. 카드가 2장 이상일 때만")
    cards: list[AnswerCard] = Field(..., description="선배별 카드 (1~4장). 정리형 답변이면 빈 목록")
    # [추가] 정리형 답변: 방법·팁을 묻는 질문에는 선배별로 나누지 않고 문단 글로 답한다.
    # 값이 있으면 cards 는 비어 있고, 출처는 응답의 sources 를 답변 맨 아래에 보여 준다
    summary: list[str] = Field(default_factory=list, description="정리형 답변의 문단 (2~3개). 카드형이면 빈 목록")
    closing: str | None = Field(None, description="다음에 해 볼 만한 것 한 문장")


class AskResponse(BaseModel):
    """질문에 대한 답변."""

    answer: str = Field(
        ..., description="학생에게 보여줄 답변 (글). structured 가 있으면 같은 내용을 글로 풀어 쓴 것이다"
    )
    structured: StructuredAnswer | None = Field(
        None, description="카드형 답변. answer_type 이 answer 이고 실제 RAG 일 때만 온다 (demo·안내 문구는 null)"
    )
    sources: list[Source] = Field(default_factory=list, description="답변에 사용한 출처 목록")
    has_enough_evidence: bool = Field(
        ...,
        description=(
            "근거가 충분한지. false면 프론트에서 '멘토 찾아보기' 안내를 보여준다. "
            "answer_type 이 no_evidence 일 때만 false (off_topic·safety 는 안내 문구가 보이도록 true)"
        ),
    )
    answer_type: AnswerType = Field("answer", description="답변 종류 (새 필드, 선택)")
    # [추가] 이어지는 질문에 더 전할 이야기가 없을 때 true (answer_type 은 no_evidence).
    # 화면은 "자료만으로는 답하기 어려워요" 대신 "여기까지예요"로 안내한다
    # [추가] 상담 번호가 들어 있는 안내(위기 안내 등)를 이번 답에 보여 줬는지.
    # 프론트는 이걸 받으면 같은 대화의 다음 요청부터 safety_notice_shown=true 를 보낸다
    safety_notice: bool = Field(False, description="상담 번호 안내가 들어 있는 답인지")
    # [추가] 위기 안내(answer_type safety)였는지. 받으면 다음 요청부터 crisis_notice_shown=true 를 보낸다
    crisis_notice: bool = Field(False, description="위기 안내였는지")
    # [추가] 민감한 답인지 (위기 안내, 감정 안내 T1~T3, 들어주기 버튼 등). 질문 기록의 민감 판정(asklog/recorder.is_sensitive)과 같은 기준.
    # 프론트는 이걸 받으면 그 대화의 제목을 학생 글 대신 중립 제목("12월 2일 대화")으로 고정한다
    sensitive: bool = Field(False, description="민감한 답인지 (위기·감정 안내). 대화 제목에 학생 글을 쓰지 않는다")
    # [추가] 맺음말에 "다른 선배 이야기도 더 있어요"를 붙였는지. 받으면 다음 요청부터 more_hint_shown=true 를 보낸다
    more_hint: bool = Field(False, description="'다른 선배 이야기도 더 있어요'를 붙였는지")
    # [추가] 카드 답변 위에 붙이는 한 줄 (감정이 담긴 진로 고민일 때 "막막한 게 당연해요. …"). 없으면 null
    preface: str | None = Field(None, description="카드 답변 위에 붙이는 한 줄")
    # [추가] 답의 모양. 선배 이야기로 답했을 때만 (그 외에는 null)
    #   paragraph: 문단형 (방법·팁 질문) / cards: 선배별 카드 / mixed: 위에 공통 방법 문단 + 아래 선배별 카드
    answer_format: Literal["paragraph", "cards", "mixed"] | None = Field(None, description="답의 모양")
    question_type: str | None = Field(None, description="질문 유형: how_to | choice | experience | mixed | compare")
    # [추가] 글이 물은 주제를 직접 다루지 않아 가까운 이야기로 답했는지. true 면 show_mentors 도 true 다 (멘토를 함께 권한다)
    topic_indirect: bool = Field(False, description="주제를 직접 다룬 글이 적어 가까운 이야기로 답했는지")
    # [추가] 학생이 멘토·프로필·연락할 선배를 찾았을 때 true (intent 는 mentor_request).
    # 화면은 answer 아래에 멘토 카드를 그린다. 멘토는 mentor_query 로 /mentors/recommend 를 불러서 받는다
    show_mentors: bool = Field(False, description="멘토 카드를 보여 줄 답인지")
    mentor_query: str | None = Field(
        None,
        description="멘토 추천(/mentors/recommend)에 그대로 넘길 말. show_mentors 일 때, 그리고 no_more 답에서 "
        "앞 답변의 선배와 같은 길의 멘토를 고를 때. "
        "'학생의 질문 ‖ 백엔드가 덧붙인 말' 모양일 수 있다 (화면에 보여 주지 않는다)",
    )
    no_more: bool = Field(False, description="이어지는 질문에 더 전할 이야기가 없는지")
    # [추가] 이 답이 근거로 삼은 조각 번호. 화면에 보여 주지 않는다. 화면이 대화 동안 모아 두었다가
    # 다음 요청의 seen_chunk_ids 로 돌려보낸다 (같은 문장을 되풀이하지 않게)
    used_chunk_ids: list[str] = Field(default_factory=list, description="이 답이 근거로 삼은 조각 번호")
    temporary_error: bool = Field(
        False,
        description=(
            "서버 쪽 문제(검색·AI 호출 실패 등)로 답하지 못했는지. true 면 answer_type 은 no_evidence 이지만 "
            "'자료가 없다'가 아니라 '잠깐 문제가 생겼다'로 안내해야 한다. 원인은 서버 로그에 남는다"
        ),
    )
    intent: Intent | None = Field(
        None,
        description=(
            "학생의 말을 어떻게 이해했는지 (1차 의도 분석). 분석하지 않았으면 null. "
            "greeting·about_service·smalltalk·unclear 는 고정 안내 문구로 답하며 answer_type 은 off_topic 이다"
        ),
    )
    user_context: str | None = Field(
        None,
        description=(
            "학생이 질문에서 스스로 밝힌 상황 요약 (예: '18세, 창업 준비 중'). 없으면 null. "
            "질문 기록(ask_logs)에 질문과 함께 저장한다"
        ),
    )
    title: str | None = Field(
        None,
        description=(
            "대화 목록에 보일 제목 (질문을 15자 안팎으로 줄인 명사구, 예: '대학 대신 취업한 이유'). "
            "인사·잡담·애매한 말, 감정 안내로 답하는 말이거나 분석하지 않았으면 null → 화면이 질문 글로 제목을 정한다"
        ),
    )
    about_aspect: AboutAspect | None = Field(
        None,
        description=(
            "꾸로록 자신에 대한 질문(intent=about_service)에 고정 문구로 답했을 때 어느 측면인지. 그 외에는 null. "
            "선배 글이 아니라 꾸로록이 직접 하는 설명이므로 sources 는 비어 있다"
        ),
    )
    follow_ups: list[str] = Field(
        default_factory=list,
        description=(
            "다음에 물어볼 만한 예시 질문. about_service 일 때 2개(answer 글에도 들어 있다), "
            "감정 안내일 때 버튼 문구, out_of_scope 이고 이어 줄 진로 분야가 있을 때 1개(answer 글에는 없다)"
        ),
    )
    emphasis: str | None = Field(
        None,
        description=(
            "answer 안에서 굵게 강조해 보여 줄 문장 (글자 그대로 answer 에 들어 있다). 없으면 null. "
            "answer 글에는 강조 기호를 넣지 않는다"
        ),
    )
    # [추가] 이 질문·답변을 저장한 기록의 번호 (ask_logs.id). 좋아요/싫어요를 보낼 때 이 번호를 쓴다.
    # 저장하지 않았으면(기록 꺼짐, Supabase 키 없음) null → 화면은 평가 버튼을 보이지 않는다
    log_id: str | None = Field(None, description="질문 기록 번호. 저장하지 않았으면 null")


# ---------------------------------------------------------------------------
# 답변 평가 (좋아요·싫어요)
# ---------------------------------------------------------------------------
FeedbackRating = Literal["up", "down"]

# 싫어요의 이유. 고르는 값만 받는다 (자유 입력 없음). 화면 문구는 frontend/src/lib/api.ts 의 FEEDBACK_REASONS
#   not_relevant: 질문과 안 맞아요 / too_shallow: 내용이 부족해요 / hard_to_read: 이해하기 어려워요 / seems_wrong: 틀린 것 같아요
FeedbackReason = Literal["not_relevant", "too_shallow", "hard_to_read", "seems_wrong"]


class AskProgress(BaseModel):
    """
    /ask/stream 이 답을 기다리는 동안 보내는 진행 단계 (한 줄에 하나, NDJSON).
    화면은 이것으로 '지금 하는 일' 한 줄과 답이 올 자리의 뼈대(스켈레톤) 모양을 정한다.
      start     : 요청을 받았다 (바로 보낸다. 화면이 연결됐음을 안다)
      searching : 질문 분석이 끝나 선배 글을 찾기 시작했다 → format·topic
      writing   : 글을 찾아 답을 쓰기 시작했다 → posts·seniors
    고정 문구(인사·감정 안내 등)로 끝나는 질문은 start 뒤에 바로 답이 온다.
    """

    type: Literal["progress"] = "progress"
    stage: Literal["start", "searching", "writing"]
    format: Literal["paragraph", "cards", "mixed"] | None = Field(None, description="답의 모양 (searching). 모르면 null")
    topic: str | None = Field(None, description="질문 주제 (searching, 예: '대학 대신 취업한 이유'). 감정이 섞인 질문이면 null")
    posts: int | None = Field(None, description="찾은 글 수 (writing)")
    seniors: int | None = Field(None, description="찾은 글을 쓴 선배 수 (writing)")


class FeedbackRequest(BaseModel):
    """답변 아래 좋아요·싫어요. 누가 눌렀는지는 받지 않는다 (기록 번호만)."""

    log_id: UUID = Field(..., description="평가할 답변의 기록 번호 (/ask 응답의 log_id)")
    rating: FeedbackRating = Field(..., description="up = 좋아요, down = 싫어요")
    reason: FeedbackReason | None = Field(None, description="싫어요의 이유 (선택). 좋아요에는 보낼 수 없다")

    @model_validator(mode="after")
    def _reason_only_for_down(self) -> "FeedbackRequest":
        if self.rating == "up" and self.reason is not None:
            raise ValueError("이유는 싫어요(down)일 때만 보낼 수 있어요")
        return self


class FeedbackResponse(BaseModel):
    """평가 저장 결과."""

    status: Literal["saved"] = Field(..., description="저장했으면 saved")


# ---------------------------------------------------------------------------
# 멘토
# ---------------------------------------------------------------------------
# 주의: 멘토의 이메일(email)과 동의 여부(consent)는 일부러 여기에 넣지 않는다.
#       응답 스키마에 없는 필드는 API 응답에 절대 나가지 않는다.


class Mentor(BaseModel):
    """학생에게 보여줄 멘토 프로필 (공개해도 되는 필드만)."""

    id: str = Field(..., description="멘토 ID")
    name: str = Field(..., description="화면에 보여줄 이름 또는 별명")
    exit_year: int = Field(..., description="엑시트(졸업) 연도")
    career_paths: list[str] = Field(
        ...,
        description="진로 경로 (대학 진학 / 해외 대학 / 취업 / 창업 / 디자인·예술 / 개발 / 기타 경로)",
    )
    path_summary: str = Field(..., description="진로 경로 한 줄 요약 (멘토 추천·검색에 쓴다. 근황이 없을 때만 화면에 보인다)")
    status_short: str = Field(
        default="",
        description=(
            "근황 한 줄 (예: 대학 졸업 준비). 인터뷰 인물과 연결된 멘토면 그 인물의 가장 최근 인터뷰 당시 근황이다 "
            "(선배 카드의 근황과 같은 값). 연결이 없거나 근황이 없으면 빈 글자 → 화면이 path_summary 를 대신 보여 준다"
        ),
    )
    status_year: int | None = Field(default=None, description="그 근황이 쓰인 인터뷰의 해 (예: 2024). 근황이 없으면 null")
    summary: str = Field(..., description="경험 요약 1~2줄")
    tags: list[str] = Field(default_factory=list, description="주요 경험 태그")
    topics: list[str] = Field(default_factory=list, description="답변 가능 주제")
    available: bool = Field(..., description="지금 연락을 받을 수 있는지")
    avatar_id: str = Field(
        ...,
        description=(
            "'avatar-1'~'avatar-7'. person_id(인터뷰 인물과 연결된 멘토)로 정해서 답변 카드의 같은 선배와 같은 그림이 나온다. "
            "연결이 없으면 멘토 ID 로 정한다"
        ),
    )


class RecommendRequest(BaseModel):
    """멘토 추천 요청: 학생이 한 질문."""

    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="학생이 입력한 질문",
        examples=["창업하다가 대학에 간 선배 이야기가 궁금해"],
    )


class RecommendedMentor(BaseModel):
    """
    채팅 추천에 싣는 멘토 프로필. Mentor 에서 summary(경험 요약)를 뺐다.
    summary 는 관리자가 쓰는 소개 글이고 학생 화면(MentorCard·ContactModal)은 쓰지 않는다 (3단계, 2026-11-30).
    """

    id: str = Field(..., description="멘토 ID")
    name: str = Field(..., description="화면에 보여줄 이름 또는 별명")
    exit_year: int = Field(..., description="엑시트(졸업) 연도")
    career_paths: list[str] = Field(..., description="진로 경로")
    path_summary: str = Field(..., description="진로 경로 한 줄 요약 (근황이 없을 때만 화면에 보인다)")
    # 근황이 빠지면 채팅 추천 카드만 긴 경로 요약으로 보인다 (멘토 찾아보기·연락하기 창과 달라진다)
    status_short: str = Field(default="", description="근황 한 줄 (Mentor 와 같다). 없으면 빈 글자")
    status_year: int | None = Field(default=None, description="그 근황이 쓰인 인터뷰의 해 (Mentor 와 같다)")
    tags: list[str] = Field(default_factory=list, description="주요 경험 태그")
    topics: list[str] = Field(default_factory=list, description="답변 가능 주제")
    available: bool = Field(..., description="지금 연락을 받을 수 있는지")
    avatar_id: str = Field(..., description="'avatar-1'~'avatar-7' (Mentor 와 같다)")

    @classmethod
    def from_mentor(cls, mentor: Mentor) -> "RecommendedMentor":
        return cls.model_validate(mentor.model_dump(exclude={"summary"}))


class MentorRecommendation(BaseModel):
    """추천 멘토 한 명 + 추천 이유."""

    mentor: RecommendedMentor
    reason: str = Field(..., description="이 멘토를 추천한 이유 한 줄")
    matched_tags: list[str] = Field(
        default_factory=list,
        description="이번 질문과 실제로 맞은 이 멘토의 경험 태그·진로 경로 (최대 2개). 맞는 멘토가 없어 대신 보여 줄 때는 빈 목록",
    )


class RecommendResponse(BaseModel):
    """멘토 추천 결과."""

    recommendations: list[MentorRecommendation] = Field(default_factory=list, description="추천 멘토 (최대 3명)")
    is_fallback: bool = Field(
        ...,
        description="질문과 맞는 멘토를 못 찾아서 진로 경로가 서로 다른 멘토를 대신 보여주는지 (이때 matched_tags 는 비어 있다)",
    )


# ---------------------------------------------------------------------------
# 멘토에게 첫 연락 (연락 요청)
# ---------------------------------------------------------------------------

# 간단한 이메일 형식 검사 (아이디@도메인.끝). 추가 패키지 없이 정규식으로 검사한다.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class ContactRequest(BaseModel):
    """학생이 멘토에게 보내는 첫 연락. 꾸로록이 멘토의 이메일로 전달한다."""

    model_config = ConfigDict(str_strip_whitespace=True)  # 앞뒤 공백은 자동으로 지운다

    mentor_id: str = Field(..., min_length=1, max_length=50, description="연락할 멘토 ID")
    sender_name: str = Field(..., min_length=1, max_length=30, description="학생 이름 또는 별명")
    reply_email: str = Field(
        ..., max_length=254, pattern=EMAIL_PATTERN, description="멘토가 답장을 보낼 학생 이메일"
    )
    subject: str = Field(..., min_length=1, max_length=100, description="메일 제목")
    message: str = Field(..., min_length=10, max_length=2000, description="질문 내용 (10~2000자)")


class ContactResponse(BaseModel):
    """연락 요청 결과."""

    status: Literal["delivered"] = Field(..., description="전달 결과")
    message: str = Field(..., description="학생에게 보여줄 안내 문구")

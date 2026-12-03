"""
용어 사전 테스트 (app/glossary.py, 답변 쪽 연결 generator.format_glossary). AI·DB 를 부르지 않는다.
"""

import json

from app import glossary
from app.glossary import Term, parse_terms, stt_corrections, terms_in
from app.rag.generator import ContextDoc, build_user_message, format_glossary
from app.rag.models import Chunk

TERMS = parse_terms({"terms": [
    {"term": "엑시트", "aliases": ["Exit", "엑싯"], "stt": [], "definition": "졸업을 부르는 말.", "confirmed": True},
    {"term": "몰라 코치", "aliases": [], "stt": ["몰러 코치"], "definition": "초안 설명", "confirmed": False},
    {"term": "홈커밍데이", "aliases": ["홈커밍"], "stt": [], "definition": "", "confirmed": True},
    {"term": "", "definition": "이름 없는 줄"}, "글자만 있는 줄", {"term": "거캠", "stt": ["버캠", "거캠", 3], "definition": "x <y>", "confirmed": "yes"},
]})


def doc(content: str, question: str = "") -> ContextDoc:
    chunk = Chunk(chunk_id="s1-01", source_id="s1", chunk_index=1, question=question, content=content, visibility="L1")
    return ContextDoc(source_id="s1", title="글", display_name="선배", published_at=None, chunks=[chunk])


def test_parse_skips_broken_rows():
    assert [t.term for t in TERMS] == ["엑시트", "몰라 코치", "홈커밍데이", "거캠"]
    assert TERMS[3].stt == ("버캠",) and TERMS[3].confirmed is False  # true 가 아니면 확인 안 된 것으로 본다
    assert parse_terms(None) == [] and parse_terms({"terms": []}) == []


def test_only_confirmed_terms_with_definition_reach_answers():
    texts = ["엑싯하고 몰라 코치님이랑 홈커밍 얘기를 했어요. 거캠이 그리워요."]
    assert [t.term for t in terms_in(texts, TERMS)] == ["엑시트"]  # 초안·설명 없는 용어·확인 안 된 용어는 빠진다
    assert terms_in(["exit 준비"], TERMS)[0].term == "엑시트"  # 영어는 대소문자를 가리지 않는다
    assert terms_in(["대학 얘기"], TERMS) == []


def test_stt_corrections_ignore_confirmation():
    assert stt_corrections(TERMS) == {"몰라 코치": ["몰러 코치"], "거캠": ["버캠"]}


def test_format_glossary_block():
    block = format_glossary("엑시트 준비 어떻게 했어?", [doc("천천히 준비했어요.")], TERMS)
    assert block == '<glossary>\n<term name="엑시트">졸업을 부르는 말.</term>\n</glossary>\n\n'
    assert format_glossary("대학 어떻게 갔어?", [doc("Exit 한 뒤에 정했어요.")], TERMS).startswith("<glossary>")  # 근거 글에만 나와도
    assert format_glossary("대학 어떻게 갔어?", [doc("천천히 정했어요.")], TERMS) == ""
    confirmed = [Term(term="거캠", definition="x <y>", confirmed=True)]
    assert "x &lt;y&gt;" in format_glossary("거캠", [], confirmed)  # 설명 글자가 태그로 읽히지 않게


def test_user_message_puts_glossary_before_question():
    msg = build_user_message("엑시트하고 뭐 했어?", [doc("인턴을 했어요.")])
    assert msg.index("</documents>") < msg.index("<glossary>") < msg.index("<question>")


def test_shipped_terms_file():
    data = json.loads(glossary.TERMS_PATH.read_text(encoding="utf-8"))
    terms = parse_terms(data)
    assert len(terms) == len(data["terms"])  # 깨진 줄이 없다
    names = [name for t in terms for name in (t.term, *t.aliases, *t.stt)]
    assert len(names) == len(set(names))  # 같은 말이 두 용어에 걸리지 않는다
    assert all(t.definition for t in terms if t.confirmed)  # 확인했다고 표시한 용어에는 설명이 있다
    assert {t.term for t in glossary.load_terms() if t.usable} >= {"거캠", "엑시트"}


# ---- 검색 넓히기 (expand_for_search) ----
MTA_SEARCH = "MTA LEINN 몬드라곤 팀 아카데미"


def test_expand_for_search_real_dictionary_mta_names():
    """실제 사전: MTA 를 어떤 이름으로 물어도 같은 말이 한 번만 붙는다."""
    for q in ["MTA 간 선배 있어요?", "mta 어때요", "몬드라곤 간 선배", "몬드라곤 팀 아카데미 다닌 선배", "Mondragon Team Academy",
              "몬드라곤 서울랩 다닌 선배", "서울랩에서 뭐 해요?", "레인 과정 해 본 선배", "레인을 고른 이유", "LEINN 다닌 선배",
              "MTA Seoul 다닌 선배", "MTA 서울 어때요", "LEINN Seoul", "몬드라곤 레인 서울"]:
        assert glossary.expand_for_search(q) == f"{q} ({MTA_SEARCH})", q


def test_expand_for_search_skips_parts_of_other_words():
    """'레인'이 다른 말의 일부(브레인·트레인·드레인)이거나 MTA 가 영어 낱말의 일부면 넓히지 않는다."""
    for q in ["브레인스토밍 잘하는 법", "트레인 타고 여행한 선배", "드레인 공사", "SMTA 자격증", "MTAX 프로그램", "대학 고민"]:
        assert glossary.expand_for_search(q) == q, q


def test_expand_for_search_needs_confirmed_and_search():
    terms = parse_terms({"terms": [
        {"term": "갑", "aliases": ["갑갑"], "confirmed": True, "search": "갑 넓힘"},
        {"term": "을", "confirmed": False, "search": "을 넓힘"},  # 확인 안 됨 → 안 넓힘
        {"term": "병", "confirmed": True},  # search 없음 → 안 넓힘
        {"term": "정", "confirmed": True, "search": "갑 넓힘"},  # 같은 말은 한 번만
    ]})
    assert glossary.expand_for_search("갑 을 병 정", terms) == "갑 을 병 정 (갑 넓힘)"
    assert glossary.expand_for_search("을 병", terms) == "을 병"
    assert glossary.expand_for_search("x", []) == "x"


def test_pipeline_expands_only_search_text():
    """검색 임베딩에는 넓힌 글이, 답변 모델에는 학생 질문 그대로가 간다."""
    from app.rag.config import RagSettings
    from app.rag.models import GeneratorOutput
    from app.rag.pipeline import RagPipeline
    from app.rag.store import InMemoryVectorStore

    class RecordingEmbedder:
        def __init__(self):
            self.texts = []

        def embed(self, texts):
            self.texts += texts
            return [[1.0] for _ in texts]

    class Gen:
        questions = []

        def generate(self, question, docs, intent=None):
            self.questions.append(question)
            return GeneratorOutput(answer_type="no_evidence")

    emb, gen = RecordingEmbedder(), Gen()
    RagPipeline(emb, InMemoryVectorStore([]), gen, RagSettings()).answer("서울랩 다닌 선배 있어요?")
    assert emb.texts == [f"서울랩 다닌 선배 있어요? ({MTA_SEARCH})"]
    assert all(MTA_SEARCH not in q for q in gen.questions)


def test_expand_for_search_mondragon_and_exit():
    """Mondragon 은 MTA 로, Exit 는 엑시트로 넓힌다. 덧붙일 말이 질문에 이미 있으면 그대로 둔다."""
    assert glossary.expand_for_search("Mondragon 다닌 선배") == f"Mondragon 다닌 선배 ({MTA_SEARCH})"
    assert glossary.expand_for_search("Exit 하고 뭐 했어요?") == "Exit 하고 뭐 했어요? (엑시트)"
    assert glossary.expand_for_search("EXIT 준비") == "EXIT 준비 (엑시트)"
    for q in ["엑시트하고 뭐 했어요?", "엑시트 후 진로", "졸업하고 뭐 해요?", "exiting 은 무슨 뜻", "MTA LEINN 몬드라곤 팀 아카데미 다 알려줘"]:
        assert glossary.expand_for_search(q) == q, q

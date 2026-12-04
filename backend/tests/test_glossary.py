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


# ---- 일상어와 겹치는 용어 (docs_only): 근거 글에 나올 때만 뜻을 준다 ----
COMMON = parse_terms({"terms": [
    {"term": "코치", "aliases": ["코칭 교사"], "definition": "거캠 교사.", "confirmed": True, "docs_only": True},
    {"term": "학생자치회", "aliases": ["학생회", "총회"], "definition": "학생 자치 조직.", "confirmed": True, "docs_only": True},
    {"term": "알파랩", "definition": "랩 과정 묶음.", "confirmed": True},
    {"term": "엑시트", "aliases": ["Exit"], "definition": "졸업.", "confirmed": True},
]})


def test_docs_only_terms_need_the_interview_text():
    assert COMMON[0].docs_only and not COMMON[2].docs_only
    # 학생 질문에만 있는 일상어에는 붙지 않는다
    assert terms_in(["축구 코치가 되고 싶어요"], COMMON, docs=["대학 이야기"]) == []
    assert terms_in(["아파트 총회 같은 거 해 본 선배"], COMMON) == []
    # 근거 글(인터뷰)에 나오면 붙는다
    assert [t.term for t in terms_in(["학생회 해 본 선배 있어요?"], COMMON, docs=["학생회 활동을 하면서 알게 됐어요"])] == ["학생자치회"]
    assert [t.term for t in terms_in(["진로 고민"], COMMON, docs=["코칭 교사께서 추천해 주셨어요"])] == ["코치"]
    # 일반 용어는 질문에만 있어도 붙는다 (예전과 같음)
    assert [t.term for t in terms_in(["알파랩 어때요?"], COMMON, docs=[])] == ["알파랩"]


def test_english_names_match_whole_words_only():
    assert [t.term for t in terms_in(["Exit 준비 중"], COMMON)] == ["엑시트"]
    assert [t.term for t in terms_in(["exit하고 뭐 했어요?"], COMMON)] == ["엑시트"]  # 뒤에 한글 조사는 괜찮다
    assert terms_in(["exiting the program"], COMMON) == []


def test_generator_glossary_uses_docs_only_rule():
    common_doc = doc("학생회 활동을 오래 했어요.")
    assert "학생자치회" in format_glossary("학생회 해 본 선배?", [common_doc], COMMON)
    assert format_glossary("축구 코치가 되고 싶어요", [doc("대학 이야기")], COMMON) == ""


def test_real_dictionary_marks_common_words():
    real = {t.term: t for t in glossary.load_terms()}
    assert all(real[n].docs_only for n in ["코치", "모듈", "학생자치회"])
    assert "캡스톤" not in real and "몰라 코치" not in real

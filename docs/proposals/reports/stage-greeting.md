# 인사말 판별 ②단계(뿌리 규칙) 보고서

> 날짜: 2026-12-02 · 브랜치: `feat/greeting-rules` (#73 `fix/intent-out-of-scope` `17a6676`에서 만듦) · PR은 #73 위에 쌓아 올림 (base `fix/intent-out-of-scope`)
> 계획: [../greeting-plan.md](../greeting-plan.md) (3판) · ③ 의미 라우터는 넣지 않았다 (요청대로 ②까지)
> AI 호출: **0번** (Anthropic·OpenAI 모두). 시험은 규칙 함수만 직접 실행했다.

## 0. 정리 (요청 1번) — 앞 단계에서 끝남

`fix/about-wording` (#73 `17a6676` 위) 에 커밋 두 개. push 안 함.

| 커밋 | 파일 |
|---|---|
| `2380131` feat(rag): 꾸로록을 만든 팀 안내 — who 문구 교체, 새 측면 who_team·who_detail | `backend/app/rag/intent.py`, `backend/app/schemas.py`, `backend/tests/test_intent.py`, `frontend/src/lib/api.ts`, `frontend/src/lib/adminApi.ts`, `scripts/eval/intent_cases.json` |
| `26e30e7` docs(proposals): 사실표·생성 계획, 인사말 판별 계획, 온보딩 투어 사실 확인 | `docs/proposals/about-facts-draft.md`, `about-generation-plan.md`, `greeting-plan.md`, `tour-facts.md` |

- 커밋하지 않은 문서는 **4개**였다. 앞에서 "5개"라고 한 것은 잘못 센 것이다.

## 1. 진단

| 항목 | 내용 |
|---|---|
| 종류 | **빠짐** — 빠른 인사 경로가 글자가 똑같은 8개만 잡는다 |
| 증상 (관찰한 사실) | ① `ask_logs`의 인사 4줄 중 2줄(끝말을 바꾼 '안녕', 반복한 '하이')이 Haiku를 거쳐 2.3초·1.9초 걸렸다 ② 같은 88개 시험에서 고치기 전 처리율이 **10/40**이다 (아래 3절) ③ 작별·감사·웃음·안부는 빠른 경로가 아예 없어, 모두 Haiku를 거쳐 greeting이나 smalltalk 문구로 갔다 |
| 확인 방법 | `intent.py:155-164`(고치기 전 `FAST_GREETINGS`) · `ask_logs` 읽기(글은 옮기지 않음) · 시험 스크립트: 고치기 전 로직을 그대로 옮겨 같은 88개에 실행 |
| 확실도 | **[확인함]** |
| 원인 | 빠른 경로가 "목록과 글자가 같음" 하나뿐이다. 정규화(반복·문장부호)도, 끝말 변형도, kind 구분도 없다 |

### 겹침 확인 (요청 2번): #73과 이 작업이 고치는 곳 [확인함]

`git diff main...fix/intent-out-of-scope`(#73)와 `git diff fix/intent-out-of-scope`(이 작업)의 위치를 비교했다. 줄 번호는 이 브랜치 기준이다.

| 파일 | #73이 고친 곳 | 이 작업이 고친 곳 | 겹침 |
|---|---|---|---|
| `backend/app/rag/intent.py` 맨 위 설명 | `:19-20` (out_of_scope 갈래 설명 추가) | `:11-12` (빠른 경로 설명 바꿈) | 다른 줄. 6줄 떨어져 있다 |
| `intent.py` import | 없음 | `:33-34` (`greeting` 모듈) | 없음 |
| `intent.py` `IntentResult` | `:130-133` (`oos_kind`·`topic`·`bridge_field`) | `:136-139` (`greeting_kind`·`decided_by`) | **바로 붙어 있다.** #73이 리뷰 중 이 칸들을 바꾸면 이 브랜치를 옮길 때 충돌할 수 있다 |
| `intent.py` 빠른 경로 | 없음 | `:155-170` (`FAST_GREETINGS`·`_EDGE_PUNCTUATION` 지우고 `fast_path_intent`가 `greeting.match_greeting` 사용) | 없음 |
| `intent.py` `fixed_reply_for` | `:695-696` (out_of_scope 분기) | `:703-705` (greeting kind 문구 분기) | 같은 함수, 8줄 떨어져 있다. 충돌 가능성 낮음 **[추정함]** |
| `intent.py` 지시문·스키마·후처리 | `:741-776`, `:925-1000`, `:1067-1072` | 없음 | 없음 |
| `backend/app/rag/pipeline.py` | `:554`, `:559-561` (고정 문구 기록 키 `oos:*`) | `:521-522` (`trace.intent_stage`) | 없음 |
| `backend/app/rag/models.py` `AnswerTrace` | 없음 | `:65-66` (`intent_stage`) | 없음 |
| `backend/app/asklog/recorder.py` | 없음 | `:80-81` (`intent_model`) | 없음 |
| `backend/app/services/answer.py` (AI 없이 도는 데모 화면) | 없음 | `:30`, `:278-284` | 없음 |

- **이웃 브랜치 `fix/about-wording`과는 겹치지 않는다.**
  - `fix/about-wording`이 고친 곳: `AboutAspect`(`:47`), `ABOUT` 문구(`:340-370`), 지시문의 측면 설명(`:811` 근처), `intent_cases.json`.
  - 이 작업은 그 어디도 고치지 않았다. 시험 사례도 새 파일(`greeting_cases.json`)에 두었다.

## 2. 해결

### 바꾼 것

**새 파일 `backend/app/rag/greeting.py`** (규칙만, AI 없음)
- `normalize`: 판정용 글을 만든다. 원문은 바꾸지 않는다.
  - 문장부호·이모지를 지운다. 끝 물음표 하나는 남기고, 가운데 물음표는 그대로 둔다.
  - 공백을 정리하고 영문은 소문자로 바꾼다.
  - 같은 글자가 3번 넘게 이어지면 2번으로, 글 전체가 같은 덩어리의 반복이면 하나로 줄인다.
- `restore_english_typing`: 두벌식 자판 변환. 받침이 다음 글자로 넘어가는 것까지 처리한다 ("dkssud" → "안녕", "dkssudgktpdy" → "안녕하세요").
- `match_greeting`:
  1. 판정용 글로 kind 정규식에 **전체 일치**하는지 본다.
  2. 안 맞고, 원문이 영어 원문 목록(`hi·hello·hey·ok·okay·thx·thanks·thank you·lol·bye`)이 아니면 영타로 복원해 다시 본다.
  3. 복원한 글은 kind에 전체 일치할 때만 쓴다.
- 막는 조건 (하나라도 걸리면 Haiku로):
  - 판정용 글이 12자 넘음 (공백·끝 물음표 빼고 센다)
  - ㅠ·ㅜ 포함
  - 막는 낱말 포함: 설정 파일 13개 + 진로 태그 낱말(`conditions.TERMS`) + IT 낱말(`IT_WORDS`). 합쳐서 52개다.
  - 감정 낱말 포함 (`intent.has_emotion_word`)
- 판정 주체 `stage`: `rule:bye`, `rule:hello(영타)`

**새 파일 `backend/app/rag/intent_rules.json`** (설정. `data/` 밖)
- 12자, ㅠ·ㅜ, 막는 낱말 13개, 영어 원문 목록, kind 정규식 5개
- kind별 답 문구 4개 (hello는 코드의 `INTRO_MESSAGE`)
- 정규식은 계획서 3판 그대로다. hello에 끝 늘임 `[오요]{0,2}`, `하이룽`·`헬로`를 더했다.

**`backend/app/rag/intent.py`**
- 고치기 전:
  ```python
  FAST_GREETINGS = {"안녕", "안녕하세요", "하이", "hi", "ㅎㅇ", "ㅎㅇㅎㅇ", "방가", "반가워"}
  def fast_path_intent(question):  # 목록과 글자가 같을 때만 greeting
  ```
- 고친 뒤: `fast_path_intent`가 `match_greeting`을 부른다. 결과는 `IntentResult(intent="greeting", has_greeting=True, greeting_kind=kind, decided_by="rule:kind")`다.
- `IntentResult`에 칸 두 개를 더했다.
  - `greeting_kind`: 규칙이 정했을 때만 채운다. 분석 모델 스키마에는 넣지 않았다.
  - `decided_by`: `model_dump`에서 뺀다 (`exclude=True`).
- `fixed_reply_for`: greeting이고 kind가 howareyou·bye·thanks·laugh면 그 문구를 쓴다. hello와, 분석 모델이 greeting으로 판정한 경우는 지금처럼 `INTRO_MESSAGE`다.
- 버튼은 붙이지 않았다 (howareyou 포함. 요청대로).

**`backend/app/rag/models.py`·`pipeline.py`·`asklog/recorder.py`** (판정 주체 기록)
- `AnswerTrace.intent_stage`를 더했다. 파이프라인이 `intent.decided_by`를 옮겨 적는다.
- recorder는 `intent_model = trace.intent_stage or (분석 모델 이름)`으로 쓴다.
- `intent`·`fixed_reply` 칸은 **`greeting` 그대로**다.

**`backend/tests/test_intent.py`** (기대 1개)
- 고치기 전: `"안녕히 계세요"`는 빠른 경로가 잡지 않아야 한다 (`test_fast_path_passes_everything_else_to_llm`).
- 고친 뒤: 그 줄을 빼고, "작별(bye)로 잡는다 → test_greeting_rules.py" 주석을 남겼다. 작별 kind를 넣기로 한 결정 때문이다.

**새 파일 `scripts/eval/greeting_cases.json`**
- 인사 40개 + 인사가 아닌 짧은 말 48개.
- 모두 지어낸 문장이거나 계획 검토에서 받은 예다. 실제 로그 글은 없다.

**새 파일 `backend/tests/test_greeting_rules.py`** (94개)
- 설정 파일 검사
- 88개 사례 (기대 kind / 오포착 없음)
- 정규화
- 영타 복원
- 영어 원문 미복원
- kind별 답 문구·버튼 없음
- 파이프라인이 `rule:thanks`를 질문 기록에 남기는지

### 요청 밖 변경 (따로 적음)
- **`backend/app/services/answer.py`** (RAG를 끈 데모 화면)
  - 데모도 같은 `fast_path_intent`를 쓴다. 그대로 두면 "고마워"에도 꾸로록 소개가 나간다.
  - 그래서 kind별 문구(`template_for`)를 쓰게 3줄을 바꿨다.
- 관리자 화면 이름표는 고치지 않았다. 칸 값이 `greeting` 그대로라 이름표 변경이 필요 없다.

### 버린 대안
- **목록에 낱말을 더하는 방식** (지금 구조 유지): 변형마다 항목이 늘어난다. "안녕!!", "안녕하세요오오" 같은 반복·끝말을 끝없이 적어야 한다.
- **길이만으로 인사 확정** ("12자 이하면 인사"): `ask_logs`에서 12자 이하 23줄 중 진로 질문 7줄, 꾸로록 설명 요청 6줄이 있었다 (계획서 1-2) [확인함].

## 3. 결과

### 같은 88개로 고치기 전 / 후 (AI 호출 없음)

측정: 고치기 전 로직(목록 8개 + 앞뒤 문장부호 제거)을 그대로 옮긴 함수와 지금 `match_greeting`을 같은 88개에 실행했다. 시간은 88개 × 2,000번 반복의 평균이다 (로컬 PC).

| 지표 | 고치기 전 | 고친 뒤 |
|---|---|---|
| **처리율** (인사 40개 중 규칙에서 끝남) | **10/40** (목록 그대로 8, "안녕!!"·"안녕?" 2) | **40/40** |
| kind 정확도 (처리한 것 중) | 10/10 (모두 hello) | 40/40 |
| **오포착** (인사 아닌 48개 중 잡은 수) | 0/48 | **0/48** |
| 문장당 판정 시간 | 0.6µs | 7.7µs (① 정규화 1.8µs, 영타 복원 0.8µs 포함) |
| 규칙이 못 잡아 Haiku로 가면 | 의도 분석 1.96초 (ask_logs 중앙값, 69건) | 같음 |

묶음별 처리 (고친 뒤): 목록 그대로 8, 변형 8, 처음 보는 것 2(안뇽·하잇), 영타 2, 안부 6, 작별 5, 감사 5, 웃음 4.

인사가 아닌 48개는 하나도 잡지 않았다. "뭐해야 돼?", "뭐하지", "이제 뭐해?", "그럼 난 뭐해?" 4개를 포함한다 [확인함: `pytest tests/test_greeting_rules.py` 94개 통과].

### ⚠️ 시험 밖 변형 (같은 규칙, AI 호출 없음)

시험 88개는 규칙과 함께 만든 것이라 처리율 40/40은 너무 좋게 나왔을 수 있다. 시험에 없던 인사 20개를 넣어 봤다.

| 잡힘 (2개) | 못 잡음 → Haiku (18개) |
|---|---|
| 감사감사(thanks), 안녕안녕(hello) | 안녕하세용, 하이요, 반가워용, 고마워용, ㄳ, 잘자, 굿밤, 안냥, 헬로우, ㅎㅇㅎ, 땡큐요, 잘 있어, 또 봐, ㅋ, ㅎ, 오 고마워, 안녕 꾸로록, 꾸로록 안녕 |

- 시험 밖 변형 20개 중 잡힌 것은 **2개**다 [확인함]. 실제 학생 입력에서의 처리율도 시험 88개보다 낮을 것이다 **[추정함]**.
- 다만 못 잡은 것은 모두 지금처럼 Haiku로 가서 **틀린 답은 나지 않는다** (오포착 0 유지).
- "안녕 꾸로록"은 막는 낱말 "꾸로록" 때문에 빠진다. 꾸로록을 부르며 하는 인사라 넣을지 정해야 한다 (4절).

### 추천 질문 상수 표 (howareyou 버튼을 고르실 때)

이전 결과 파일에서 같은 글자를 찾았다:
- `data/eval/*.json`
- 지난 세션의 비교 결과 (`…/fa19913e…/scratchpad/compare/results.json`)
- 의도 분류 시험

**모두 11월 18일~12월 2일의 예전 코드 결과다.** 지금 코드로 다시 돌리지 않았다.

| 상수 (`intent.py`) | 문장 원문 | 이전 결과: 갈래(칸) | 이전 결과: answer_type | 출처 |
|---|---|---|---|---|
| `Q_JOB` | 엑시트하고 바로 취업한 선배는 왜 대학 대신 회사를 골랐어요? | career_question (태그: 취업) | answer (모델 3가지 설정 모두) | compare/results.json |
| `Q_BUSINESS` | 직접 브랜드나 사업을 시작한 선배는 어떻게 시작했어요? | career_question (태그: 창업) | answer (모델 3가지 설정 모두) | compare/results.json, 의도 분류 시험 12-02 |
| `Q_TRIAL` | 창업을 해 본 선배는 어떤 시행착오를 겪었어요? | 결과 없음 | 결과 없음 | - |
| `Q_DEV` | 개발자가 된 선배들은 거캠에서 개발을 어떻게 시작했어요? | career_question (태그: 취업, 개발·IT) | answer | compare/results.json |
| `Q_ABROAD` | 해외 대학 입시를 준비한 선배들은 어떻게 준비했어요? | career_question | answer (카드 2장) | data/eval/full-20261118-221625.json |
| `Q_TEAM` | 거캠 팀 프로젝트는 어떤가요? | 결과 없음 | 결과 없음 | - |
| `Q_REST` | 엑시트하고 여행 다니면서 쉬는 시간을 가진 선배는 뭘 얻었어? | 결과 없음 | 결과 없음 | - |
| `Q_STARTUP_STORY` | 창업한 선배 이야기 들려줘 | 결과 없음 (검색만: 전달된 글 3개 중 창업 선배 1개, answer-quality-audit.md 0장) | 결과 없음 | - |
| `Q_WORRY_STORY` | 진로를 고민했던 선배 이야기 들려줘 | 결과 없음 | 결과 없음 | - |

- 지금 꾸로록 설명 답의 버튼으로 가장 많이 쓰는 것은 `Q_JOB`·`Q_TRIAL`이다.
- answer 결과가 있는 것은 `Q_JOB`·`Q_BUSINESS`·`Q_DEV`·`Q_ABROAD`다.

### 직접 확인하는 방법
1. `cd backend && pytest`: **652개 통과** (기존 558 + 인사 규칙 94).
2. `cd backend && python -c "from app.rag.greeting import match_greeting as m; print(m('안녕하세요오오'), m('고마워 근데 다른 선배는?'))"`: 첫째는 hello, 둘째는 None.
3. 질문 기록이 켜진 서버에서 "고마워"를 보내면, 관리자 상세 창에 "의도 분석: rule:thanks"로 보인다. 답은 "도움이 되었다니 기뻐요. …"다.
   - RAG를 켠 서버에서 확인해야 하지만, 이 경로는 AI를 부르지 않는다. 규칙이 Haiku보다 먼저 끝나기 때문이다.

## 4. 남은 것

**#73이 합쳐진 뒤 할 일**
1. 이 브랜치를 main 위로 옮긴다 (`git rebase main`).
   - 아직 push하지 않아서 강제 push 없이 정리할 수 있다.
   - #73이 리뷰 중 `IntentResult`의 범위 밖 칸(`:130-133`)을 바꿨다면, 바로 아래 `greeting_kind`·`decided_by`(`:136-139`)에서 충돌을 손으로 푼다.
2. 옮긴 뒤 다시 시험한다: `pytest` 전체, `greeting_cases.json` 88개, 그리고 의도 분류 시험 중 인사·잡담 사례.
   - 의도 분류 시험은 Haiku 호출이라 허락이 필요하다.
3. `fix/about-wording`도 같은 방법으로 main 위로 옮긴다. 두 브랜치는 겹치는 곳이 없다 (1절).

**새로 생길 수 있는 문제**
- **시험 밖 변형은 대부분 못 잡는다** (2/20, 3절). 지금은 Haiku로 넘어가 안전하다. 처리율을 올리려면 ③ 의미 라우터나 정규식 보강이 필요하다.
- **영어 원문 목록 밖의 짧은 영어**("yo", "sup")가 영타로 바뀌어 우연히 인사 패턴에 맞을 가능성 **[추정함: 시험에는 없었다]**.
- **"뭐해?" 단독은 안부로 잡힌다.** 학생이 앞 답 뒤에 "뭐해?"라고 물으면(예: "그럼 뭐해?"의 줄임) 안부 문구가 나간다. 계획대로 ②는 앞 대화를 보지 않는다.

**손대지 않은 것**
- ③ 의미 라우터 (② 결과를 보고 정하기로 했다)
- howareyou 버튼 (위 표를 보고 고르시면 붙인다)
- 짧은 대답(ㅇㅇ·응), "알아듣지 못함" (mismatch-analysis C4)
- 지시문의 greeting 정의 (`intent.py` 지시문). 규칙이 먼저 잡아서 바꿀 필요가 없었다.

**확인하지 못한 가정**
- 실제 학생 입력에서의 처리율. `ask_logs` 72줄에 규칙 함수를 돌려 보면(글은 옮기지 않음) greeting 4줄은 **4/4** 잡히고, 다른 갈래 68줄은 **하나도 잡지 않는다(오포착 0)** [확인함]. 다만 인사 줄이 4개뿐이라 표본이 작다.
- 운영 서버에서의 시간 (규칙은 µs 단위라 차이가 없을 것으로 본다).

## 5. 정해 주셔야 할 것
1. howareyou 버튼 (위 추천 질문 표에서 2개)
2. 시험 밖 변형(안녕하세용·하이요·고마워용·잘자·또 봐 등) 처리: 정규식에 끝말 변형(`용`·`요`)과 작별 낱말을 더할지, ③ 라우터로 갈지
3. "안녕 꾸로록"·"꾸로록 안녕"처럼 이름을 부르는 인사를 잡을지 (지금은 "꾸로록"이 막는 낱말)
4. 커밋 여부 (지금은 커밋 안 함)

---

## 6. 후속: 안부(howareyou) 버튼 (2026-12-02)

### Q_WORRY_STORY `/ask` 1회 확인
- 테스트 서버: 8001번, `--reload` 없음, `ASK_LOG_ENABLED=false`, 이 브랜치 코드.
- 새 코드인지는 "고마워"를 먼저 보내 확인했다. 규칙이 잡아 AI를 부르지 않는 경로이고, 답 "도움이 되었다니 기뻐요. …" 7.5초가 나왔다. 첫 요청이라 서버가 처음 준비하는 시간으로 본다 **[추정함]**.
- 보낸 질문: "진로를 고민했던 선배 이야기 들려줘" **1번**. 호출은 의도 분석 Haiku 1 + 임베딩 1 + 답변 Opus 1이다. 34.0초 걸렸다.

| 항목 | 결과 |
|---|---|
| 갈래(칸) | career_question (질문 유형 experience) |
| answer_type | **answer** (answer_format cards, topic_indirect false) |
| 카드 수 | 3 |
| 검색된 글 | 선배 A `123170387` 2024-10-23 「다음 선택을 하는 힘」 · 선배 B `16551349` 2023-10-10 「그 자체로 빛나는 '보통의 나'를 음악으로 탐구하는 이야기」 · 선배 C `16376101` 2023-09-18 「거캠에서 경험한 스스로 만드는 학습이 가장 즐거운 기억이라는 이야기」 |

답 원문 전체:
```
선배 이야기 3개를 찾았어요

고민 속에서도 직접 부딪히며 길을 찾았어요.

고민을 풀어 간 방식이 서로 달라요.

1. 선배 A · 전공을 끝까지 해 보고 바꾼 길
[2024년 인터뷰] 병원 마케팅 업무
입학 전부터 거캠에 다니는 내내 자동차에 관심이 많아서 자동차학과에 갔어요. 그런데 막상 공부해 보니 이론이 생각보다 훨씬 어렵고 복잡하더라고요. 일로 삼으려니 벽도 느껴져서 후회하고 그만둘지까지 고민했죠. 그래도 끝까지 알아보자는 마음으로 졸업까지 이어 갔어요.
졸업 뒤엔 평생 할 일이라기보다 해 봐야 안다는 마음으로 10개월 동안 청년 인턴으로 일했어요. 그 뒤엔 여행하며 진로를 고민했고요. 사실 거캠 문제해결 프로젝트 때부터 두 번째 관심사가 있었거든요. 그때 여러 분야를 직접 해 본 경험 덕분에 과감하게 다음을 고를 수 있었다고 생각해요.
(2024년 10월, 「다음 선택을 하는 힘」)

2. 선배 B · 나를 들여다보며 찾은 길
[2023년 인터뷰] 베이스 연주 · 음악 탐구
원래 관심사들에 흥미가 떨어졌을 때 우연히 통기타를 만나 음악에 끌렸어요. 주변 권유로 베이스를 배워 보니 제 성향과도 잘 맞았고요. 거캠엔 나를 곰곰이 생각할 시간이 많아서 그때 진로를 구체적으로 상상하기 시작했죠. 그러다 저를 움직이는 게 성과보다 안정감이라는 걸 알게 됐어요.
나를 찾는 게 어려웠던 순간들이 잘못된 게 아니라 원래 어려운 시간이었다는 걸 깨달았어요. 그게 큰 위로가 됐죠. 그래서 언젠가 밴드를 만들어 못난 부분까지 솔직하게 담은 음악으로 공연하고 싶었어요.
(2023년 10월, 「그 자체로 빛나는 '보통의 나'를 음악으로 탐구하는 이야기」)

3. 선배 C · 흔들려도 배움을 즐긴 길
[2023년 인터뷰]
거캠에서 만난 친구들이 자기 생각을 정말 잘 표현해서 몰래 부러워했어요. 그래서 배움장터나 개인 주제 프로젝트를 할 때도 제 능력에 자신이 없었죠. 그래도 직접 만들어 가는 학습은 늘 설렜어요. 공감하는 문제를 찾고 그게 사회와 이어져 있다는 걸 깨닫는 일이 즐거웠거든요.
잘했다는 말도 피드백이라는 걸 잊지 말고 스스로를 더 격려해 주면 좋겠어요. 부족함을 알았다면 감정의 웅덩이에 오래 머물지 말고 빨리 다음을 실행해 보세요. 그 속에서 나를 다치게 하며 버티는 건 좋지 않더라고요.
(2023년 9월, 「거캠에서 경험한 스스로 만드는 학습이 가장 즐거운 기억이라는 이야기」)

요즘 마음이 가는 관심사를 하나 골라 작게라도 직접 해 보면 좋겠어요.
```

**판정: 붙인다.** answer가 나왔고 선배 이야기가 진로 고민과 맞는다.
- 선배 A: 전공을 그만둘지 고민하다 진로를 바꿨다.
- 선배 B: 자신을 들여다보며 진로를 상상했다.
- 선배 C: 진로보다 자신감·배움 이야기에 가깝다 (근황 칸도 비어 있다).

### 붙인 것
- `intent.py`에 `GREETING_FOLLOW_UPS = {"howareyou": [Q_WORRY_STORY, Q_JOB]}`를 두었다. 순서는 Q_WORRY_STORY → Q_JOB이다.
- `fixed_reply_for`가 안부 답에 이 버튼을 붙인다. 작별·감사·웃음은 버튼 없이 문구만이다.
- 버튼 문장은 답 글에 넣지 않는다. 화면은 응답의 `follow_ups`로 버튼을 그린다 (`ChatMessageView.tsx:204-215`).
- 테스트: 안부 버튼 2개와 순서, 감사·웃음은 버튼 없음. `pytest` **652개 통과**.

### 추천 질문 상수 사용처 (확인만, 고치지 않음)

| 상수 | 쓰는 곳 (이 브랜치 `backend/app/rag/intent.py`) |
|---|---|
| `Q_JOB` | 꾸로록 설명 what `:259`·survey `:311`·trust `:375`의 버튼, 잡담 문구 `SMALLTALK_MESSAGE` 본문 `:421`, 안부 버튼 `:685` |
| `Q_BUSINESS` | why `:273`·stage `:343`·privacy `:391`의 버튼 |
| **`Q_TRIAL`** | what `:259`·difference `:323`의 버튼, **잡담 문구 본문 `:422`** (글 안에 직접 들어 있다) |
| `Q_DEV` | who `:353`·data `:363`의 버튼 |
| `Q_ABROAD` | data `:363`의 버튼 |
| **`Q_TEAM`** | privacy `:391`·privacy_who `:403`의 버튼 |
| `Q_REST` | goal `:333`·trust `:375`의 버튼 |
| **`Q_STARTUP_STORY`** | 감정 안내 T5("고민 상담도 해 줘?")의 버튼 `:679` |
| `Q_WORRY_STORY` | 감정 안내 T5의 버튼 `:679`, 안부 버튼 `:685` |

- 줄 번호는 이 브랜치 기준이다. `fix/about-wording`은 who 버튼이 `[Q_WHO_TEAM, Q_DEV]`이고, who_team·who_detail에 `[Q_JOB, Q_TRIAL]`이 더 있다.
- 테스트·스크립트에서 이 상수를 직접 부르는 곳은 없다 (`grep`, `backend/tests`·`scripts`).
- 프론트는 상수를 쓰지 않는다. 다만 메인 화면 추천 질문 목록에 같은 문장 3개를 글자로 따로 적어 두었다: Q_JOB(`frontend/src/app/(student)/page.tsx:40`), Q_BUSINESS(`:41`), Q_ABROAD(`:43`).
- **Q_TRIAL·Q_TEAM·Q_STARTUP_STORY**는 `/ask` 답 결과 기록이 없다 (5절 표). Q_STARTUP_STORY는 예전 검색 측정에서 전달된 글 3개 중 창업 선배가 1개뿐이었다 (answer-quality-audit.md 0장). 별도 작업으로 다룬다.

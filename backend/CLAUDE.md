# backend (Python + FastAPI)

## 구조
```
backend/
├─ app/
│  ├─ main.py            # 앱 시작점: CORS 설정, 모든 라우트
│  ├─ schemas.py         # 요청/응답 형식 (Pydantic). 프론트 lib/api.ts 타입과 맞춘다
│  ├─ avatars.py         # 선배 아바타 번호(avatar-1~7). 답변 카드·멘토 카드가 같이 쓴다
│  ├─ glossary.py        # 거캠 용어 사전 읽기. 받아쓰기 교정(ingest)과 답변(rag/generator)이 같이 쓴다
│  ├─ glossary_terms.json # 용어·설명·틀리게 받아쓴 말. 확인된(confirmed) 설명만 답변에 쓰인다 (docs/DATA.md 8장)
│  ├─ data/
│  │  └─ mentors_demo.json  # 가짜 멘토 10명 (이메일 포함 = 내부 전용, mt-10은 동의 안 함)
│  ├─ services/
│  │  ├─ answer.py       # 답변 생성 로직. 지금은 demo, 나중에 실제 RAG로 교체할 곳
│  │  ├─ mentors.py      # 멘토 목록(동의한 멘토만) + 추천. MAIL_ENABLED=true 면 Supabase mentors, 아니면 demo JSON
│  │  └─ contact.py      # 첫 연락 전달. MAIL_ENABLED=true 면 app/mail 로 실제 메일, 아니면 로그만
│  ├─ asklog/            # 질문 기록: /ask 의 질문·답변을 이름 없이 Supabase ask_logs 에 저장 (docs/DATA.md 7장)
│  │  ├─ config.py       # 환경변수 (ASK_LOG_ENABLED 기본 켜짐, ASK_LOG_RETENTION_DAYS 기본 0 = 자동 삭제 꺼짐)
│  │  ├─ store.py        # Supabase 쓰기. 키가 없으면 저장을 건너뜀. 테스트는 가짜로 바꿔 끼움
│  │  ├─ recorder.py     # 요청·응답·처리 과정 → 표 한 줄, 답변을 보낸 뒤 백그라운드 저장
│  │  └─ feedback.py     # 좋아요·싫어요를 그 답변의 기록에 적기 (24시간 안, 선배 이야기·근거 부족 답변만)
│  └─ mail/              # 멘토 문의 메일 (Supabase + 메일 웹앱). 설계: apps-script/docs/SUPABASE_PLAN.md
│     ├─ config.py       # 환경변수 (MAIL_ENABLED 등)
│     ├─ store.py        # Supabase 읽기·쓰기 (REST API, httpx). 테스트는 가짜로 바꿔 끼움
│     ├─ apps_script.py  # 메일 웹앱 호출 sendMail·getQuota (apps-script/docs/API.md v1.0)
│     ├─ mail_settings.py # 메일 문구·숫자 설정 (Supabase mail_settings + 기본값)
│     ├─ templates.py    # 메일 제목·본문 만들기
│     ├─ reply_parser.py # 멘토·학생 답장에서 문의번호 찾기·인용문 지우기
│     ├─ contact_flow.py # 문의 보내기 (횟수 제한 → 번호 → 저장 → 멘토 메일 → 학생 사본)
│     ├─ inbound.py      # 답장 처리: 멘토 → 학생, 학생 → 멘토 (여러 번 왕복). 관리자에겐 첫 왕복만
│     ├─ reminders.py    # 10일째 리마인드
│     ├─ models.py       # 내부 API 요청·응답 형식 (프론트와 무관)
│     └─ router.py       # 내부 API /internal/mail/* (Apps Script 전용, 비밀 헤더 필요)
│  └─ admin/             # 관리자 API /admin/* (명세: apps-script/docs/ADMIN_API.md)
│     ├─ auth.py         # 공용 비밀번호(ADMIN_PASSWORD) 로그인 → 12시간 로그인 표, 10분 10회 시도 제한
│     ├─ models.py       # 관리자 요청·응답 형식 (학생용 schemas.py 와 분리)
│     ├─ router.py       # 문의 목록·상세, 확인필요 목록, 멘토 목록·추가·수정·삭제(문의 기록 없는 멘토만), 설정 보기·수정
│     ├─ imports.py      # 인터뷰 넣기 /admin/imports/* (txt 업로드 → AI 초안 → 검토 → 공개)
│     └─ questions.py    # 학생 질문 /admin/questions/* (질문 기록 목록·상세·요약. 보기 전용, 민감 기록은 목록에서 글을 가림)
│  └─ ingest/            # 인터뷰 넣기 규칙·AI·저장 (설명: docs/DATA.md 6장)
│     ├─ tags.py         # 쓸 수 있는 태그 (docs/TAGS.md 와 같게)
│     ├─ models.py       # 초안(draft)·요청·응답 형식
│     ├─ text.py         # 줄 번호, 말머리 떼기, 긴 답변 나누기, 개인정보 규칙(전화·메일)
│     ├─ transcript.py   # 받아쓰기 대본을 올릴 때 한 가지 모양으로 (형식 알아보기, 맞장구 빼기, 받아쓰기 교정, 머리말)
│     ├─ scan.py         # '훑기' 단계: 가리거나 뺄 곳 찾기(AI), 사람이 고른 처리를 원문에 적용 (IMPORT_SCAN_STAGE)
│     ├─ card_labels.py  # 선배 카드에 보이는 말(근황·택한 길) 규칙 검사: 길이, 문장 끝말, 이름·기관 이름 금지
│     ├─ upload_meta.py  # 올리기 화면 입력 칸(날짜·별명·공개등급·가려달라는요청·메모) → 머리말을 만들어 원문 맨 위에 붙이기
│     ├─ usage.py        # AI·임베딩을 부를 때마다 토큰 수 기록(import_files.usage) + 가격표로 어림 비용(달러)
│     ├─ draft.py        # AI 결과 → 초안, 공개 전 검사, 공개할 행(sources·people·chunks) 만들기
│     ├─ analyzer.py     # Claude 로 초안 받기 (줄 번호만, 태그는 목록 안에서만)
│     ├─ mentor_draft.py # 멘토 추가 창: 인물 정보로 태그·주제·근황 미리 채우기(AI 없음) + 경험 요약 AI 초안(단추를 누를 때만, Haiku)
│     └─ store.py        # Supabase import_files·people 읽기·쓰기, publish_import 함수 부르기
├─ tests/                # pytest 테스트 (API마다 하나씩)
├─ pytest.ini            # pytest 설정
├─ requirements.txt      # Python 패키지 목록
└─ .env.example          # 환경변수 예시 (복사해서 .env로)
```

## API
| 주소 | 요청 | 응답 |
|---|---|---|
| `GET /health` | - | `{"status": "ok"}` |
| `POST /ask` | `{question, previous_question?, previous_answer?, seen_source_ids?, seen_chunk_ids?, safety_notice_shown?, crisis_notice_shown?, more_hint_shown?, previous_source_ids?, previous_source_labels?, senior_labels?}` (대화 맥락은 선택이고 따로 저장하지 않음. `previous_source_ids`·`previous_source_labels` = 바로 앞 답변의 글 번호와 선배 라벨: "선배 C는?"처럼 앞 답의 선배를 가리키면 그 선배의 글로 답한다, `rag/pointing.py`. `senior_labels` = 이 대화에서 글마다 보여 준 라벨 `[{source_id, label}]`: 한 대화 안에서는 같은 글에 같은 라벨을 쓴다. `seen_chunk_ids` = 이 대화의 앞 답변들이 쓴 조각 번호(응답의 `used_chunk_ids`를 모은 것): 같은 선배가 다시 나올 때 같은 문장을 되풀이하지 않게 한다. 질문과 답변은 이름 없이 `ask_logs`에 저장) | `{answer, sources[], has_enough_evidence, …, used_chunk_ids[], log_id}` (형식 고정. `log_id` = 질문 기록 번호, 저장하지 않았으면 null) |
| `POST /ask/stream` | `/ask` 와 같음 | NDJSON(한 줄에 JSON 하나): `{type:"progress", stage:"start"}` → `{…stage:"searching", format, topic}` → `{…stage:"writing", posts, seniors}` → 마지막 줄 `{type:"answer", answer:{/ask 응답}}` 또는 `{type:"error"}`. 422·429 는 `/ask` 와 같이 상태코드로. 고정 문구로 끝나는 질문은 start 다음 바로 answer. 화면의 '지금 하는 일' 한 줄과 뼈대 모양에 쓴다 (AI 호출·비용은 `/ask` 와 같음) |
| `POST /ask/feedback` | `{log_id, rating: "up"\|"down", reason?}` (reason 은 `not_relevant`·`too_shallow`·`hard_to_read`·`seems_wrong` 중 하나, 싫어요에만) | 200 `{status: "saved"}` / 404 없는 기록 / 409 평가를 받지 않는 답변(위기·감정·고정 문구·일시 오류) / 410 24시간 지난 기록 / 422 값 오류 / 429 너무 자주 / 502 DB 문제 |
| `GET /mentors` | - | `Mentor[]` (동의한 멘토만. `email`, `consent` 필드 없음) |
| `POST /mentors/recommend` | `{question}` | `{recommendations: [{mentor, reason, matched_tags}], is_fallback}` 최대 3명, 연락 가능한 멘토만. `matched_tags` = 질문과 실제로 맞은 경험 태그(최대 2개, 대신 보여 줄 때는 빈 목록) |
| `POST /contact-requests` | `{mentor_id, sender_name, reply_email, subject, message}` | 201 `{status: "delivered", message}` / 404 없는 멘토 / 409 연락 불가 / 422 입력 오류 / 429 같은 인터넷(IP)·전체에서 문의가 너무 많음 (`rate_limit.limit_contact`) / (MAIL_ENABLED) 429 같은 메일로 너무 자주·503 발송 실패·502 연결 문제 (`detail`에 학생용 문구) |
| `POST /internal/mail/inbound` | Apps Script 전용. 헤더 `X-Kkurolog-Mail-Secret` | 멘토·학생 답장 후보 처리 결과 (apps-script/docs/API.md 2장) |
| `POST /internal/mail/reminders` | Apps Script 전용. 헤더 `X-Kkurolog-Mail-Secret` | `{summary}` |
| `POST /admin/login` 외 `/admin/*` | 관리자 페이지 전용. `Authorization: Bearer <token>` | apps-script/docs/ADMIN_API.md |
| `/admin/imports/*` | 인터뷰 넣기 (txt 업로드·AI 초안·검토·공개). 관리자 로그인 필요 | apps-script/docs/ADMIN_API.md 7장 |
| `GET /admin/questions`, `/admin/questions/summary`, `/admin/questions/{id}` | 학생 질문 기록 보기 (목록·요약·상세). 관리자 로그인 필요. 수정·삭제 없음 | apps-script/docs/ADMIN_API.md 8장 |

## 실행
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload    # http://localhost:8000/docs
pytest                           # 테스트
```

## 멘토 문의 메일 (MAIL_ENABLED)
- 기본은 꺼짐(demo): 멘토는 `mentors_demo.json`, 문의는 로그만. 키가 없어도 개발·테스트할 수 있다.
- 켜려면 `.env`에 `MAIL_ENABLED=true` + `SUPABASE_URL`, `SUPABASE_KEY`, `APPS_SCRIPT_URL`, `APPS_SCRIPT_API_KEY`, `MAIL_WEBHOOK_SECRET` (`.env.example` 참고).
  Supabase `mentors` 테이블에 데이터가 있어야 멘토 목록이 보인다.
- 테스트는 `tests/conftest.py`가 메일 관련 환경변수를 지워서 항상 demo로 돈다. 메일 테스트(`test_mail_*.py`)는 가짜 저장소·가짜 메일을 끼운다. 진짜 메일·DB는 부르지 않는다.
- 멘토 이메일·학생 이메일은 로그에 그대로 남기지 않는다 (`mask_email`).
- 관리자 API(`/admin/*`)는 `MAIL_ENABLED=true`와 `ADMIN_PASSWORD`(12자 이상)가 있어야 동작한다. 학생 질문(`/admin/questions/*`)은 `MAIL_ENABLED`와 상관없이 `SUPABASE_URL`·`SUPABASE_KEY`만 있으면 된다. 인터뷰 넣기(`/admin/imports/*`)도 `MAIL_ENABLED`와 상관없이 `SUPABASE_URL`·`SUPABASE_KEY`·`ANTHROPIC_API_KEY`·`OPENAI_API_KEY`(+ `requirements-rag.txt`)가 필요하다. 응답에 학생·멘토 메일이 들어 있으니 학생용 API 에 섞지 않는다.
- 관리자 응답의 시각은 모두 한국 시간(`+09:00`)이다 (`admin/models.py`의 `KstDatetime`). 새 시각 필드도 이 타입을 쓴다.
- 운영 구조·인수인계: `apps-script/README.md`, `apps-script/docs/HANDOVER.md`

## 질문 기록 (ask_logs)
- `/ask`(main.py)가 답변을 돌려준 뒤 `asklog/recorder.py`로 한 줄을 저장한다. 위기 정규식·인사·demo·고정 문구·검색 답변·일시 오류가 모두 기록된다 (429는 기록하지 않음).
- 기록 실패가 답변을 막으면 안 된다. 실패는 서버 로그에 오류 종류만 남긴다. **질문 글·답변 글을 로그에 찍지 않는다.**
- 저장하지 않는 것: IP, `X-Client-Id`, 이름·메일, `previous_*`·`seen_source_ids` 같은 요청 보조 값. 기록 함수에 `Request` 객체를 넘기지 않는다.
- pipeline 은 처리 과정(`RagAnswer.trace`: 어느 길로 끝났는지, 검색 결과, 단계별 시간, 토큰 수)을 결과에 붙인다. 응답에는 나가지 않는다. 새 분기를 만들면 `trace.route`·`trace.fixed_reply`도 채운다.
- 학생에게 하는 저장 안내(`rag/intent.py`의 `ABOUT["privacy"]`, `ABOUT["privacy_who"]`)는 실제 동작과 같아야 한다. 저장 방식을 바꾸면 문구와 `tests/test_intent.py`를 같이 고친다.
- 좋아요·싫어요(`POST /ask/feedback`, `asklog/feedback.py`)는 새 줄을 만들지 않고 그 답변의 줄에 `rating`·`rating_reason`·`rated_at`을 적는다. 다시 보내면 덮어쓴다 (화면은 한 번 누르면 고정). 이유는 고르는 값만 받고 자유 입력은 받지 않는다. 호출 횟수 제한은 `/ask`와 같은 방식이되 카운터가 따로다 (`rate_limit.limit_feedback`, 수치는 `config.py`의 `FEEDBACK_LIMIT_*`).
- 관리자 '학생 질문'(`admin/questions.py`)은 기록을 **보기만** 한다. `MAIL_ENABLED`와 상관없이 Supabase 키와 `ADMIN_PASSWORD`만 있으면 동작한다. 민감 기록(`sensitive`)은 목록 응답에서 질문 글을 지워서 주고(`question: null`), 상세에서만 보여 준다. demo 줄(`route = demo`)은 목록·요약에서 뺀다. 요약 숫자는 DB 함수 `ask_logs_summary`(`supabase/migrations/0006`)가 계산한다. '답하지 못한 질문'의 조건은 `asklog/store.py`의 `UNANSWERED_FILTER`와 그 DB 함수 두 곳에 있으니 바꿀 때 같이 바꾼다.
- 테스트는 `tests/conftest.py`가 Supabase 키를 지워서 진짜 표에 쓰지 않는다. 기록 테스트(`test_ask_log.py`)는 가짜 저장소를 끼우고, 지어낸 질문만 쓴다.

## 규칙
- 응답 형식(`schemas.py`)을 바꾸면 `frontend/src/lib/api.ts`도 같이 바꾼다.
- 데모 데이터가 아닌 실제 인터뷰 원문이나 API 키는 코드에 넣지 않는다 (.env 사용).
- 멘토를 밖으로 내보낼 때는 항상 `services/mentors.py`의 함수를 거친다 (동의 필터 + 이메일 제거).
- 새 API를 만들면 `tests/`에 테스트를 하나 추가한다.

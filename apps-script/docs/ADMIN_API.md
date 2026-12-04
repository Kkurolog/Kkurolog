# 관리자 API 명세 — 관리자 페이지 담당자용

관리자 페이지가 문의 기록을 보고, 멘토와 메일 설정을 고칠 때 부르는 **팀 백엔드** API입니다.
(구현: `backend/app/admin/`, 설계: [SUPABASE_PLAN.md](./SUPABASE_PLAN.md))

## 공통
- 주소: 팀 백엔드 주소 + `/admin/...` (예: `https://YOUR_BACKEND.onrender.com/admin/inquiries`)
- 백엔드 환경변수 `MAIL_ENABLED=true`(+ Supabase·메일 설정)와 `ADMIN_PASSWORD`(12자 이상)가 있어야 동작합니다. 없으면 503.
- 로그인(`POST /admin/login`)을 뺀 모든 요청에 헤더 `Authorization: Bearer <token>`이 필요합니다. 없거나 틀리거나 만료되면 **401 → 로그인 화면으로** 보냅니다.
- 백엔드 `/docs` 화면에서 직접 시험할 때는 오른쪽 위 **Authorize**(자물쇠) 버튼에 token만 넣으면 모든 관리자 요청에 자동으로 붙습니다.
- 실패하면 `{"detail": "화면에 보여 줄 문구"}` (FastAPI 기본 형식). 422는 입력 형식 오류(FastAPI가 만든 목록 형식일 수도 있음).
- 시각은 ISO 8601 **한국 시간**(`+09:00`)으로, 초 단위까지 돌려줍니다. 예: `2026-11-17T15:03:00+09:00`
  (DB는 UTC로 저장하지만 백엔드가 바꿔서 돌려줍니다. 관리자 페이지는 받은 값을 그대로 보여 줘도 한국 시간입니다)
- 응답에 **학생 이름·메일, 멘토 메일**이 들어 있습니다. 화면을 캡처해 공유하거나 브라우저 저장소(localStorage)에 기록 내용을 남기지 않습니다.

## 1. 로그인
`POST /admin/login`
```json
{ "password": "YOUR_ADMIN_PASSWORD" }
```
```json
{ "token": "eyJleHAiOi...", "expires_at": "2026-11-18T12:00:00+09:00" }
```
- 관리자 모두가 같은 비밀번호(공용)를 씁니다. 누가 로그인했는지 구분하지 않고, 변경 기록도 남기지 않습니다.
- 로그인 표(`token`)는 **12시간** 유효합니다. 관리자 페이지는 표를 메모리나 `sessionStorage`에 두고, 401이 오면 다시 로그인하게 합니다.
- 같은 IP에서 10분에 10번까지만 시도할 수 있습니다. 넘으면 429 "로그인 시도가 너무 많아요. 10분 후 다시 시도해 주세요."
- 서버의 `ADMIN_PASSWORD`를 바꾸면 이전에 받은 표는 모두 쓸 수 없게 됩니다 (유출이 의심될 때 비밀번호만 바꾸면 됨).
- 틀린 비밀번호: 401 "비밀번호가 맞지 않아요."

## 2. 문의 목록
`GET /admin/inquiries?replied=false&page=1&page_size=20`

| 쿼리 | 뜻 |
|---|---|
| `replied` | `true` 답장 받음 / `false` 답장 전 / 생략 전체 |
| `page` | 1부터 (기본 1) |
| `page_size` | 1~100 (기본 20) |

```json
{ "total": 57, "page": 1, "page_size": 20,
  "items": [ {
    "id": "q20261117-0001", "created_at": "2026-11-17T15:03:00+09:00",
    "mentor_id": "mt-01", "mentor_name": "새벽",
    "student_name": "테스트학생", "student_email": "student@example.com",
    "title": "진로 고민이 있어요", "body": "문의 내용",
    "replied": false, "replied_at": null, "reminded_at": null } ] }
```
- 최신순 (보낸 일시가 늦은 것부터).

| 관리자 화면 항목 | 필드 |
|---|---|
| 학생 이름 | `student_name` |
| 학생 메일 | `student_email` |
| 멘토 이름 | `mentor_name` (멘토가 없으면 null) |
| 메일 제목 | `title` |
| 메일 내용 | `body` |
| 보낸 일시 | `created_at` |
| 멘토 답변 여부 | `replied` |
| 멘토 답변 일시 | `replied_at` (첫 답장, 없으면 null) |
| (추가) 리마인드 보낸 시각 | `reminded_at` (없으면 null) |

## 3. 문의 상세 + 답장 내역
`GET /admin/inquiries/{id}` (예: `q20261117-0001`, 대소문자 상관없음)
```json
{ "item": { "...": "2번 items 한 건과 같음" },
  "replies": [ {
    "message_id": "18c2f…", "inquiry_id": "q20261117-0001", "from_email": "mentor@example.com",
    "received_at": "2026-11-17T15:20:00+09:00",
    "status": "forwarded", "reason": null, "reply_text": "학생에게 전달한 본문" } ] }
```
- `replies`: 이 문의의 **첫 왕복**(멘토 첫 답장까지) 답장 처리 기록 (오래된 순). 그 뒤 학생·멘토가 더 주고받은 메일은 나오지 않습니다 (내용도 저장 안 함). `status`: `forwarded` 학생에게 전달함 / `needs_review` 사람이 봐야 함
- `reason`: `sender_mismatch` 그 문의의 멘토·학생 메일이 아닌 주소에서 옴, `empty_body` 전달할 내용이 없음
- 형식이 틀리면 422, 없으면 404.

## 4. 확인필요 목록
`GET /admin/replies/review?page=1&page_size=20`
```json
{ "total": 1, "page": 1, "page_size": 20,
  "items": [ { "message_id": "…", "inquiry_id": "q20261117-0001", "from_email": "someone@example.com",
               "received_at": "…", "status": "needs_review", "reason": "sender_mismatch", "reply_text": null,
               "followup": false,
               "inquiry_title": "진로 고민이 있어요", "student_name": "테스트학생", "mentor_id": "mt-01" } ] }
```
- 자동으로 전달하지 못한 답장입니다. 첫 왕복 이후 대화에서 생긴 것도 나옵니다 (`followup: true`, 본문은 저장하지 않아 `reply_text`는 항상 null). 전달이 멈춘 메일이 조용히 사라지지 않게 하기 위해서입니다. 관리자가 중계 Gmail 메일함(라벨 `메일자동화/확인필요`)에서 원문을 보고 처리합니다.
  예: 멘토가 다른 주소로 답장했다면 멘토의 메일 주소를 고친 뒤 멘토에게 다시 '답장'을 부탁합니다.

## 5. 멘토
`GET /admin/mentors` → 멘토 전체 (참여 동의 안 한 멘토 포함, **메일 주소 포함**)
```json
[ { "id": "mt-01", "name": "새벽", "exit_year": 2020, "career_paths": ["창업"], "path_summary": "…",
    "summary": "…", "tags": ["창업"], "topics": ["창업"], "consent": true, "available": true,
    "email": "mentor@example.com" } ]
```

`POST /admin/mentors` → 추가 (201)
```json
{ "id": "mt-11", "name": "새 멘토", "exit_year": 2022, "career_paths": [], "path_summary": "", "summary": "",
  "tags": [], "topics": [], "consent": true, "available": true, "email": "mentor@example.com" }
```
- `id`: 영어 소문자·숫자·`-`, 50자 이하. **정하면 바꿀 수 없습니다** (문의 기록이 이 값으로 멘토를 찾음). 같은 id가 있으면 409.
- `exit_year` 1990~2100 또는 null. `name` 1~50자.

`PATCH /admin/mentors/{id}` → 수정 (보낸 칸만 바뀜)
```json
{ "available": false }
```
- 쉬게 할 때는 `available: false`.
- `email`에 빈 글자나 `null`을 보내면 메일 주소를 지웁니다.
- **규칙**: `available: true`이려면 `consent: true`이고 `email`이 있어야 합니다. 어기면 422 "연락 가능으로 두려면 참여 동의와 메일 주소가 모두 있어야 해요."
- 학생 화면(사이트)에는 바로 반영됩니다: `consent: false`면 어디에도 안 보이고, `available: false`면 "지금 연락을 받지 않아요".

`DELETE /admin/mentors/{id}` → 삭제 (204, 2026-11-27 추가)
- **문의 기록이 없는 멘토만** 지울 수 있습니다. 기록이 있으면 409 "문의 기록이 있는 멘토는 지울 수 없어요. 쉬게 하려면 '수정'에서 연락 가능을 꺼 주세요." (DB 규칙 `inquiries.mentor_id on delete restrict`가 학생 문의 기록을 지킵니다)
- 없는 멘토면 404. 지우면 되돌릴 수 없습니다.

## 6. 메일 설정
`GET /admin/settings` → 18개
```json
[ { "key": "mentorFooter", "value": "답장을 보내실 때, …", "description": "멘토에게 가는 메일 맨 아래 안내 문구" } ]
```

`PATCH /admin/settings` → 값 수정, 고친 뒤 전체 목록을 돌려줌
```json
{ "values": { "mentorSubjectPrefix": "[꾸로록 문의]", "rateLimitPerDay": "5" } }
```
- 바로 다음 메일부터 적용됩니다.
- 없는 키는 422. 숫자 키(`rateLimitMinutes`, `rateLimitPerWindow`, `rateLimitPerDay`, `reminderDays`)는 0 이상의 정수 글자만. 값은 1000자까지.
- 값을 비우면 기본값으로 동작합니다.

| 키 | 하는 일 |
|---|---|
| serviceName / senderName | 서비스 이름 / 메일 '보낸 사람' 이름 |
| mentorSubjectPrefix / mentorFooter | 멘토 메일 제목 말머리 / 맨 아래 안내 문구 |
| mentorReminderSubjectPrefix / mentorReminderIntro | 리마인드 메일 말머리 / 맨 위 문구 |
| studentSubjectPrefix / studentForwardIntro / studentForwardFooter | 학생에게 전달하는 답장 메일 |
| mentorFollowupSubjectPrefix / mentorFollowupIntro | 학생이 다시 답장했을 때 멘토에게 가는 "추가 질문" 메일 말머리 / 맨 위 문구 |
| studentCopySubjectPrefix / studentCopyIntro / studentCopyFooter | 학생에게 가는 "보낸 문의 사본" |
| rateLimitMinutes / rateLimitPerWindow / rateLimitPerDay | 같은 학생 메일 횟수 제한 (기본 10분에 3건, 하루 5건, 0이면 제한 없음) |
| reminderDays | 답장 없을 때 며칠째에 멘토에게 다시 보낼지 (기본 10, 0이면 안 보냄) |

## 7. 인터뷰 넣기 (txt 업로드)
설명: docs/DATA.md 6장. 구현: backend/app/admin/imports.py, 형식: backend/app/ingest/models.py.
필요한 환경변수: `SUPABASE_URL`, `SUPABASE_KEY`, `ANTHROPIC_API_KEY`(분석), `OPENAI_API_KEY`(공개할 때 임베딩). 빠지면 503 (빠진 이름만 알려 줌). `MAIL_ENABLED`와는 상관없습니다.

| 주소 | 하는 일 |
|---|---|
| `POST /admin/imports` `{files: [{filename, text, meta?}]}` | 201 `ImportItem[]` (status `analyzing`). 뒤에서 AI 분석 → `review` 또는 `failed` |
| `GET /admin/imports?page=&page_size=` | `{total, page, page_size, items: ImportItem[]}` (원문·초안 없음) |
| `GET /admin/imports/people` | 연결할 인물 목록 `{id, nickname, path_summary, career_paths, career_fields, path_label, as_of_date, exit_year, source_count, chunk_count, …}[]` (실명 없음) |
| `GET /admin/imports/people/{person_id}/mentor-hints` | 멘토 추가 창이 미리 채울 값 `{tags[], topics[], status_short, status_year, chunk_count}` (AI 없음). 없는 인물 404 |
| `POST /admin/imports/people/{person_id}/mentor-draft` | **유료 (AI 1번)**. 경험 요약·주제 초안 `{summary, topics[], warnings[], usage}`. 저장하지 않는다. 404 없는 인물 / 409 공개된 조각 없음 / 502 AI 실패 / 503 키 없음 |
| `GET /admin/imports/{id}` | `{item, raw_text, draft}` |
| `PUT /admin/imports/{id}/draft` | 초안 저장 (`review`일 때만, 아니면 409) |
| `POST /admin/imports/{id}/analyze` | 다시 분석 (`failed`·`review`, 또는 15분 넘게 `analyzing`인 것) |
| `POST /admin/imports/{id}/publish` | 200 `{source_id, people, chunks}` / 422 남은 할 일 / 409 같은 ID·이미 공개 / 502 임베딩·DB 실패 (아무것도 저장 안 됨) |
| `POST /admin/imports/{id}/republish` | 수정: 본문에 고친 초안(`PUT …/draft`와 같은 모양). 공개한 글을 내리지 않고 고친 내용으로 바꾼다 (임베딩 다시 = 유료). 200 `{source_id, people, chunks}` / 409 공개한 파일이 아님 / 422 공개 전 검사에 걸림 / 502 임베딩 실패 / 503 DB 설정 0014 필요. 실패하면 아무것도 바뀌지 않는다 |
| `POST /admin/imports/{id}/unpublish` | 공개 취소. 200 `{source_id, chunks, people, sources}`(지운 개수) → 파일은 `review`로, `draft.pii_checked`는 false로 / 409 공개한 파일이 아님 / 503 DB 함수 없음(`0010_import_unpublish.sql` 실행 전). 이미 학생에게 나간 답변은 되돌리지 못함. 취소한 파일은 원문이 없어 `…/analyze`가 409 |
| `DELETE /admin/imports/{id}` | 204. 공개한 데이터는 그대로 (내리려면 먼저 공개 취소) |

**훑기 → 원문 확인** (`IMPORT_SCAN_STAGE=true`일 때만. 설명: docs/DATA.md 6장, 형식: backend/app/ingest/scan.py)

| 주소 | 하는 일 |
|---|---|
| `GET /admin/imports/{id}/scan` | `{scan, problems, cleaned_text}` (`cleaning`일 때만, 아니면 409). `cleaned_text` = 지금 고른 처리를 적용한 미리 보기 |
| `PUT /admin/imports/{id}/scan` `{findings, header_ack}` | 찾은 곳 전체를 통째로 저장 (사람이 더하거나 뺀 것 포함). 응답은 위와 같음. 줄 번호·이름표가 이상하면 422 |
| `POST /admin/imports/{id}/scan/confirm` | 확정 → `analyzing`. 남은 할 일이 있으면 422. 원문이 바뀌고 되돌릴 수 없음 |
| `POST /admin/imports/{id}/scan/rerun` | 다시 훑기 → `scanning` (`cleaning`이거나 원문 확인 전에 `failed`인 것만, 아니면 409). 고른 처리는 버려짐 |

- `status`에 `scanning`(AI가 찾는 중), `cleaning`(원문 확인 중)이 더해집니다. `GET /admin/imports/{id}`의 응답에 `scan`이 더해집니다 (`cleaning`일 때만 값이 있음).
- `Finding`: `{id, kind, start, end, text, pii_kind, reason, suggestion, by, action, replacement}`. `kind`: `pii`·`requested`·`consent_talk`·`trim`·`sensitive`·`conflict`. `action`: `drop`·`mask`·`rewrite`·`keep`·`null`(아직 안 고름). `suggestion`은 AI가 권하는 처리.
- `POST …/analyze`(다시 분석)는 `cleaning`이면 409, 원문 확인 전에 실패한 파일이면 훑기부터 다시 합니다.

`ImportItem`: `{id, filename, status, error, summary: {people, chunks, confirmed, pii} | null, source_id, created_at, updated_at, analyzed_at, published_at, usage: UsageSummary | null}`

- **AI 사용량** (`backend/app/ingest/usage.py`, 칸: `supabase/migrations/0009_import_usage.sql`): 훑기·분석·공개할 때 임베딩을 부를 때마다 토큰 수를 한 줄씩 남깁니다 (다시 훑기·다시 분석·실패한 호출 포함, 숫자만).
  - `ImportItem.usage`: `{calls, input_tokens, output_tokens, cost_usd, unpriced_calls, prices_checked}`. 기록이 없으면 `null`.
  - `GET /admin/imports/{id}` 응답의 `usage`: `[{step: "scan"|"analysis"|"embedding", model, input_tokens, output_tokens, at, cost_usd | null}]`.
  - `cost_usd`는 backend 가격표로 계산한 **어림 달러**입니다. 가격표에 없는 모델은 `null`이고 합계에서 빠집니다 (`unpriced_calls`).
  - 0009를 실행하기 전 DB에서는 기록을 건너뛰고 `usage`가 `null`/`[]`입니다. 나머지 동작은 같습니다.

- **올리기 `meta`** (선택, `backend/app/ingest/upload_meta.py`): 올리기 화면에서 파일마다 입력한 머리말 값입니다.
  `{title, date: "YYYY-MM-DD" | null, date_unknown: bool, nickname, visibility: "L1"|"L2"|"L3", mask_request: "yes"|"no"|"unknown", mask_note, memo}`
  - 서버가 이 값으로 머리말(`---` 사이)을 만들어 원문 맨 위에 붙입니다. txt에 있던 머리말은 떼고, `화자` 줄만 옮깁니다.
  - 검사: 날짜와 `date_unknown` 중 하나만, 날짜는 실제 있는 날, 등급·요청은 위 값 중 하나, 별명 50자·메모 200자까지, 줄바꿈·`#` 금지, `mask_note`는 요청 `yes`일 때만, 모르는 칸 금지. 틀리면 422 `"파일이름: 문제"` (하나라도 틀리면 아무것도 저장하지 않음).
  - `title`(100자까지, 줄바꿈·`#` 금지)이 비어 있지 않으면 머리말 `제목:` 줄이 되고, 초안의 `source.title`과 저장되는 `filename`(`title` + `.txt`)이 이 값이 됩니다. 비우면 예전처럼(AI 제목, 올린 파일 이름).
  - `meta`가 없으면 지금처럼 txt 머리말을 그대로 읽습니다.
- `raw_text`는 올린 글 그대로가 아니라 **자동 정리를 거친 글**입니다 (받아쓰기 대본이면 `이름: 말` 모양, 맞장구·시간 표시 없음, 받아쓰기 교정 적용). 줄 번호도 이 글 기준입니다.
- `draft.prep`: 올릴 때 자동으로 한 정리 기록 `{format, turns, dropped_backchannels, removed_footer_lines, header, corrections: [{line, before, after}], corrections_total} | null`. 서버가 채웁니다. `PUT …/draft`로 다른 값을 보내도 서버 기록으로 덮어씁니다.

## 8. 학생 질문 (질문 기록, 보기 전용)
설명: docs/DATA.md 7장. 구현: backend/app/admin/questions.py, 형식: backend/app/admin/models.py의 `Question*`.
필요한 환경변수: `SUPABASE_URL`, `SUPABASE_KEY`. 없으면 503. `MAIL_ENABLED`와는 상관없습니다. 수정·삭제 주소는 없습니다.

- 학생이 꾸로록에게 한 질문과 답변을 **이름 없이** 저장한 기록입니다. 누가 물었는지는 응답 어디에도 없습니다. 그래도 학생의 말이므로 화면을 밖에 공유하지 않습니다.
- RAG를 끈 채(demo 모드) 로컬에서 테스트로 한 질문(`route = demo`)은 목록·요약에서 빠집니다.

| 주소 | 하는 일 |
|---|---|
| `GET /admin/questions/summary?days=7` | 요약 숫자 `QuestionSummary` |
| `GET /admin/questions?days=&answer_type=&rating=&unanswered=&include_sensitive=&page=&page_size=` | `{total, page, page_size, items: QuestionItem[]}` (최신순) |
| `GET /admin/questions/{id}` | 기록 하나 `QuestionDetail` / 404 없는 기록 / 422 번호 형식 오류 |

| 쿼리 | 뜻 |
|---|---|
| `days` | `7` 최근 7일 / `30` 최근 30일 / 생략 전체 기간 (다른 값은 422) |
| `answer_type` | `answer` 선배 이야기로 답함 / `no_evidence` 근거 부족 / `off_topic` 안내 문구 / `safety` 위기 안내 / 생략 전체 |
| `rating` | `down` 싫어요만 / `up` 좋아요만 / 생략 전체 |
| `unanswered` | `true`면 **답하지 못한 질문**만 = 근거 부족 + 주제를 직접 다루지 못함(`topic_indirect`) + 싫어요 + 일시 오류 (하나라도 해당) |
| `include_sensitive` | `true`면 민감 기록도 포함. 기본은 빼고 줍니다 |
| `page`, `page_size` | 1부터, 1~100 (기본 20) |

`QuestionItem`: `{id, created_at, question, is_follow_up, answer_type, route, fixed_reply, topic_indirect, temporary_error, no_more, sensitive, rating, rating_reason, total_ms}`
- **민감 기록(`sensitive: true`, 위기·감정 안내가 나간 줄)은 목록에서 `question`이 `null`로 옵니다.** 상세(`/{id}`)를 열어야 글이 보입니다.
- `fixed_reply`: 고정 문구로 답했으면 그 종류 (`safety`, `T1`, `greeting`, `about:privacy`, `no_evidence` …). 고정 문구는 글을 다시 저장하지 않습니다.

`QuestionDetail`: `QuestionItem` + `{standalone_question, answer, intent, about_aspect, question_type, answer_format, emotional_state, user_context, posts, hits, tag_search, career_paths, career_fields, used_source_ids, used_chunk_ids, timings, answer_model, intent_model, input_tokens, output_tokens, settings, rated_at}`
- `posts`: 답변 모델에게 전달된 글 `{source_id, nicknames, score, tagged, used}[]`. 선배는 **별명과 글 번호**로만 나옵니다 (실명·원문 없음). `used`는 답변에 실제로 쓰였는지.
- `timings`: 단계별 시간(ms) `{intent, retrieve, context, generate, total}`. `settings`: 그때의 설정값.

`QuestionSummary`: `{days, total, searched, answered, no_evidence, temporary_error, topic_indirect, unanswered, answered_rate, no_evidence_rate, thumbs_up, thumbs_down, crisis, sensitive, median_ms, input_tokens, output_tokens}`
- `searched` = 선배 글을 찾은 질문 수(`answer` + `no_evidence`, 일시 오류 포함). **비율의 분모**입니다. 인사·꾸로록 소개·잡담·위기 안내는 넣지 않습니다.
- `answered_rate` = `answered / searched`, `no_evidence_rate` = `no_evidence / searched` (0~1, 분모가 0이면 null).
- `median_ms` = 선배 이야기로 답한 질문의 응답 시간 중앙값. `unanswered` = 답하지 못한 질문 수 (목록의 `unanswered=true` 건수와 같은 규칙).
- 계산은 DB 함수 `ask_logs_summary`가 합니다 (`supabase/migrations/0006_ask_logs_summary.sql`).

## CORS
백엔드는 `FRONTEND_ORIGINS`에 있는 주소에서 오는 `GET`, `POST`, `PATCH`, `PUT`, `DELETE` 요청만 받습니다 (`PUT`은 인터뷰 넣기, `DELETE`는 인터뷰 넣기·멘토 삭제). 관리자 페이지가 학생 사이트와 다른 주소라면 `FRONTEND_ORIGINS`에 추가합니다.

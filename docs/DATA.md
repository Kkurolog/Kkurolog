# 데이터 구조

> 실제 데이터를 받아 보면서 계속 고친다. 태그 값의 기준은 [TAGS.md](./TAGS.md)다.
> 인터뷰 원문과 개인정보는 **절대 git에 올리지 않는다** (`data/` 폴더 전체가 .gitignore에 포함됨).

## 1. Experience DB (Supabase)

테이블 정의: [`supabase/migrations/0001_experience_tables.sql`](../supabase/migrations/0001_experience_tables.sql).
현재 데이터: gschool.kr "Exit 오깔" 졸업생 인터뷰·에세이 39개 글 → 인물 40명 → 조각 274개 (2026-11-09 적재, 임베딩 전).

```
sources (글) 1 ──< chunks (조각) >── 1 people (인물)
```

### sources: 글 단위 (원문 출처)
| 칸 | 설명 | 예 |
|---|---|---|
| `id` | 글번호 | `134676010` |
| `title`, `url` | 원문 제목과 주소 (출처 표시용) | |
| `published_at` | 게시일 | `2024-12-18` |
| `source_type` | 자료 종류 | `졸업생 인터뷰` / `졸업생 에세이` |
| `site` | 출처 사이트 | `gschool.kr` |
| `visibility` | 공개 등급 (아래 2장) | `L1` |

### people: 인물 단위
| 칸 | 설명 | 예 |
|---|---|---|
| `id` | 별명 기반 ID | `p-chashu` |
| `nickname` | 별명 (화면·검색 결과에는 이것만 쓴다) | `차슈` |
| `real_name` | 실명. DB에만 두고 **검색 결과·화면에 내보내지 않는다** | |
| `speaker_type` | 누가 한 말인가 | `alumni` |
| `path_summary` | 진로 경로를 순서대로 한 줄 | `거캠 엑시트 → 특성화고 재입학 → 졸업 앞두고 취업` |
| `career_paths` / `path_detail` | 경로 태그 / 기타·보충 설명 | `["etc","employment"]` / `["특성화고 재입학"]` |
| `career_fields` / `field_detail` | 분야 태그 / 구체적인 전공 등 | `["humanities_social"]` / `["사회학"]` |
| `organizations` | 학교·기관 이름 (태그 아님) | `["MTA LEINN"]` |
| `as_of_date` | 진로 정보 기준일 = 인터뷰 게시일 | `2024-12-18` |
| `is_mentor` | 멘토로 연결 가능 여부 (지금은 전부 false) | `false` |
| `source_ids` | 나온 글 | `["134676010"]` |

### chunks: 조각 단위 (검색 대상)
| 칸 | 설명 |
|---|---|
| `id` | `{글번호}-{순서 두 자리}` (예: `134676010-03`) |
| `source_id`, `person_id` | 글·인물 외래키 |
| `chunk_index` | 글 안에서의 순서 (1부터) |
| `question` | 인터뷰 질문 (에세이는 빈 값) |
| `content` | 답변 원문 |
| `embed_text` | 임베딩에 넣을 글: `[별명 \| 진로 경로 요약 \| 기관: … \| 질문: …]` + 줄바꿈 + 답변. 실명 없음. 기관·질문이 없으면 그 부분은 뺌 |
| `topics` / `topic_detail` | 주제 태그 1~2개 / 기타일 때 상세 |
| `career_paths`, `career_fields` | 인물 태그를 복사 (필터 검색용) |
| `speaker_type`, `visibility`, `char_count` | |
| `embedding` | `vector(1536)`, `embed_chunks.py`로 채움 |
| `embedding_model` | 예: `text-embedding-3-small` |

### 검색 함수 `match_chunks`
- 입력: 질문 임베딩, 개수(`match_count`, 최대 50), 선택 필터(`filter_career_paths`, `filter_career_fields`, `filter_topics` — 하나라도 겹치면 통과)
- 출력: 조각 + 출처(`title`, `url`, `published_at`) + 별명·경로 요약 + 유사도(`similarity`)
- visibility가 L1~L3인 조각·글만 나온다 (L0은 절대 안 나옴). 실명은 내보내지 않는다.

### 보안
- 세 테이블 모두 RLS를 켰고 정책은 없다 → anon·authenticated는 읽기·쓰기 불가.
- service_role(백엔드·스크립트)에게만 권한을 명시적으로 준다. `match_chunks` 실행 권한도 service_role만.

## 2. 공개 등급

| 등급 | 의미 | 답변 근거로 사용 | 원문 구간 노출 | 실명·멘토 연결 |
|---|---|---|---|---|
| **L0** | 사용 불가 | ✗ | ✗ | ✗ |
| **L1** | 익명으로 답변 근거만 | ○ | ✗ | ✗ |
| **L2** | 익명 원문 구간 노출 | ○ | ○ (익명) | ✗ |
| **L3** | 실명·멘토 프로필 연결 | ○ | ○ | ○ |

- 등급은 인터뷰 대상자의 동의 범위에 따라 정한다. 확실하지 않으면 더 낮은 등급으로 둔다.
- gschool.kr 데이터는 학교 사용 허락 전이라 전부 **L1**이다.

## 3. Mentor/Profile DB: 멘토 프로필

**참여에 동의한 졸업생만** 저장하고 노출한다.

> **운영 멘토는 Supabase `mentors` 테이블에 있다** (2026-11-20 적용, 기록: [apps-script/docs/SUPABASE_PLAN.md](../apps-script/docs/SUPABASE_PLAN.md)).
> 테이블 정의: [`supabase/migrations/0002_mail_tables.sql`](../supabase/migrations/0002_mail_tables.sql)
> - `mentors`: 아래 필드 + `email`(백엔드 전용) + `person_id`(인터뷰 인물 `people`과 같은 사람이면 연결, 선택).
>   `available = true`이려면 `consent = true`이고 `email`이 있어야 한다 (DB가 막는다).
> - 멘토 문의 메일 기록도 같은 파일에 있다: `inquiries`(문의), `mail_replies`(멘토·학생 답장 처리 기록, 첫 왕복 이후는 `followup`), `mail_settings`(메일 문구·숫자 설정), `inquiry_counters`(문의번호 순번).
> - 백엔드는 `MAIL_ENABLED=true`(운영)이면 이 테이블을, 아니면(로컬 개발·테스트) 아래 demo JSON을 읽는다. 멘토 추가·수정은 관리자 API로 한다 ([HANDOVER.md](../apps-script/docs/HANDOVER.md)).

| 필드 | 설명 |
|---|---|
| 이름 또는 별명 | 공개할 이름 |
| 엑시트 연도 | 졸업 연도 |
| 진로 경로 | 진학 / 취업 / 창업 / 기타 (여러 개 가능) |
| 주요 경험 태그 | 예: `해외 대학`, `디자인`, `창업 후 진학` |
| 답변 가능 주제 | 예: 포트폴리오, 갭이어, 해외 지원 |
| 멘토 참여 동의 | 예/아니오 (아니오면 노출하지 않음) |
| 연락 가능 여부 | 지금 연락을 받을 수 있는지 |

- 연락처(이메일)는 학생에게 직접 보여주지 않는다. 꾸로록이 첫 연락을 전달한다.
- demo 데이터(`backend/app/data/mentors_demo.json`)의 필드 이름: `id`, `name`, `exit_year`, `career_paths`,
  `path_summary`(경로 한 줄 요약), `summary`(경험 요약), `tags`, `topics`, `consent`, `available`, `email`(내부 전용).
  `career_paths` 값은 지금 `대학 진학 / 해외 대학 / 취업 / 창업 / 디자인·예술 / 개발 / 기타 경로` 중에서 고른다 (멘토 찾기 탭과 같음).
  → TAGS.md code로 바꾸고 경로·분야를 나누는 일은 DECISIONS.md "나중에 할 일"에 있다.

## 4. 최소 사실 데이터
기본 진로 경로, 인터뷰 시점, 주요 프로젝트, 출처 정보. 정량 정보는 핵심이 아니므로 최소한으로만 둔다.

## 5. 처리 흐름 (`scripts/`, 자세한 실행법은 scripts/README.md)

| 단계 | 스크립트 | 결과 |
|---|---|---|
| 1. 수집 | `collect_gschool.py` | `data/raw/gschool_exit_okkal.json` |
| 2. 조각 나누기 | `chunk_gschool.py` (규칙 기반, 같은 입력 → 같은 결과) | `data/processed/base/` |
| 3. 태깅 | 사람이 TAGS.md 기준으로 작성 | `data/processed/tags/batch_*.json` |
| 4. 합치기·검수 CSV | `build_dataset.py` | `data/processed/{sources,people,chunks}.json`, `review_*.csv` |
| 5. 태그 검사 | `check_tags.py` | 문제 목록, 승격 후보 |
| 6. 테이블 만들기 | `run_sql.py` + `supabase/migrations/*.sql` | Supabase 테이블·함수 |
| 7. 적재 | `load_to_supabase.py` (id 기준 upsert) | Supabase 데이터 |
| 8. 임베딩 | `embed_chunks.py` (OpenAI `text-embedding-3-small`, 비어 있는 조각만) | `chunks.embedding`, `chunks.embedding_model` |

## 6. 관리자 페이지 '인터뷰 넣기' (txt 업로드)

스크립트 없이 관리자 페이지(`/admin/imports`)에서 새 인터뷰를 넣는 길. 코드: `backend/app/ingest/`, API: `backend/app/admin/imports.py`, 테이블: `supabase/migrations/0004_imports.sql`.

| 단계 | 누가 | 하는 일 |
|---|---|---|
| 1. 올리기 | 관리자 | txt 여러 개 (한 번에 20개, 파일당 10만 자). UTF-8이 아니면 화면이 EUC-KR로 다시 읽는다 |
| 1-1. 자동 정리 | backend (규칙, AI 아님) | 받아쓰기 대본을 한 가지 모양으로 바꾼다 (아래 '받아쓰기 대본' 참고). 줄 번호는 바꾼 뒤 글 기준이다 |
| 2. 분석 | AI (Claude, `KKUROLOG_IMPORT_MODEL`, 기본 `claude-sonnet-5-5`) | 말한 사람(졸업생·인터뷰어·그 밖), 조각의 **줄 번호**, 태그 추천, 개인정보 의심 부분. 조각 글은 줄 번호로 원문에서 잘라 온다 (AI가 지어낸 문장이 섞이지 않게). 1,000자가 넘으면 문단에서 나눈다 |
| 3. 검토 | 관리자 | 개인정보 확인(필요하면 조각 내용에서 지움), 사람마다 '새 인물' 또는 'DB에 있는 인물에 연결', 태그 확인, 조각 합치기·빼기·추가 |
| 4. 공개 | backend | 남은 할 일이 없을 때만. 임베딩을 먼저 만든 뒤 `publish_import()` 한 번으로 sources·people·chunks에 넣는다 (한 트랜잭션). 원문(`raw_text`)은 지운다 |

- 원문은 검토하는 동안만 `import_files`에 있다 (RLS, service_role만). 공개하면 지운다.
- 글 번호는 `up-날짜-6자리` (예: `up-20261125-a1b2c3`), 조각 번호는 `{글 번호}-01`. `site`는 `관리자 업로드`, `url`은 빈 값.
- 공개 등급 기본값은 L1. 졸업생 말만 조각이 되고, 인터뷰어·그 밖의 사람의 말은 조각이 되지 않는다.
- 태그 규칙은 스크립트와 같다 (TAGS.md, 기타면 상세 칸 필수, 인물 경로 태그 1개 이상, 조각 주제 1~2개).
- 공개한 뒤 고칠 일이 있으면 지금은 Supabase에서 직접 고친다.

### 받아쓰기 대본 (클로바노트 등)

올리는 txt의 생김새가 달라도 올릴 때 한 가지 모양으로 바꾼다. 그 뒤(AI 분석·검토·공개)는 기사형 인터뷰와 같은 길을 간다. 코드: `backend/app/ingest/transcript.py`.

| 원문 생김새 | 바꾼 뒤 |
|---|---|
| `이름 / 00:14` 줄 다음에 말 | `이름: 말` (말한 사람이 바뀔 때마다 빈 줄) |
| `참석자 1 00:06` 줄 다음에 말 | `참석자 1: 말` |
| `00:14` 줄 다음에 말 (말한 사람 표시 없음) | 말만 (차례가 바뀔 때마다 빈 줄). 누가 말했는지는 AI가 내용으로 짐작 → 검토 때 꼭 확인 |
| 그 밖 (기사형 인터뷰, 에세이, 문단만 있는 대본) | 그대로 |

- 가능하면 **말한 사람 구분을 켜고** 내보낸다. 말한 사람 표시가 없는 대본은 검토할 것이 훨씬 많다.
- 같이 하는 일: 시간 표시 지우기, "네"·"음" 같은 **맞장구만 있는 말 빼기**, 맨 끝의 `clovanote.naver.com` 줄 빼기, **받아쓰기 교정**.
  - 맞장구는 다른 사람의 말 중간에 끼어들었을 때만 뺀다 (앞뒤가 같은 사람의 말). 질문(`?`) 바로 뒤의 "네."는 대답이라 남기고, 말한 사람 표시가 없는 대본에서는 빼지 않는다.
  - 차례 시작 줄(`이름 / 00:14` 등)이 3개 이상이고 글이 있는 줄의 20% 이상일 때만 대본으로 본다. 기사 속 시간표 몇 줄은 그대로 둔다.
- 받아쓰기 교정은 용어 사전 `backend/app/glossary_terms.json`의 `stt` 칸에 있는 말만 자동으로 바꾼다 (예: 버캠 → 거캠, 8장). 다른 뜻으로도 쓰이는 말(예: 게임)은 넣지 않는다.
- 무엇을 했는지(알아본 형식, 뺀 맞장구 수, 교정한 줄과 말)는 초안의 `prep`에 남기고 검토 화면 '글 정보'에 보여 준다. 화면에서 바꿀 수 없다.
- AI 지시문(`analyzer.py`)에 대본용 규칙이 있다: 인사·끝난 뒤 잡담·공개 범위를 의논하는 대화·멘토 연락 동의는 조각으로 만들지 않는다, 긴 답은 주제가 바뀌는 줄에서 나눈다, 진행자의 실명도 개인정보로 표시한다.

### 훑기 → 원문 확인 (`IMPORT_SCAN_STAGE=true` 일 때, 기본 꺼짐)

조각을 나누기 **전에** 가리거나 빼거나 고쳐야 할 곳을 먼저 찾고 사람이 처리한다. 먼저 원문을 깨끗하게 만들고 그 글로 조각을 나누기 때문에, 가린 내용이 조각·질문·인물 정보 어디에도 처음부터 들어가지 않는다. 코드: `backend/app/ingest/scan.py`, 테이블 변경: `supabase/migrations/0008_import_scan.sql`.

| 상태 | 누가 | 하는 일 |
|---|---|---|
| `scanning` | AI 1회 | **찾기만** 한다 (줄 번호). 조각은 만들지 않는다 |
| `cleaning` | 관리자 | 찾은 곳마다 처리를 고른다: 빼기(`drop`) / 가리기(`mask`) / 고쳐 쓰기(`rewrite`) / 그대로(`keep`). 놓친 곳은 직접 더한다 |
| (확정) | backend | 고른 처리를 원문에 적용해 저장한다 (되돌릴 수 없다). 찾은 곳 목록은 지우고 개수만 남긴다 |
| `analyzing` → `review` → `published` | | 위 표의 2~4단계와 같다 (고친 원문으로) |

찾는 것 6가지: 개인정보(`pii`), 졸업생이 가려 달라고 한 내용(`requested`), 공개 범위·운영 이야기(`consent_talk`), 인터뷰가 아닌 구간(`trim`), 민감한 일화(`sensitive`), 서로 다른 사실(`conflict`).

- 하나라도 처리를 고르지 않으면 확정할 수 없다.
- 같은 줄을 두 곳에서 '고쳐 쓰기'로 고르면 확정할 수 없다 (한 곳만 고쳐 쓰고 나머지는 '그대로'). 겹치면 앞의 고쳐 쓴 글만 쓰이고 뒤의 것이 알림 없이 버려지기 때문이다.
- 머리말에 `가려달라는요청`이 있는데 가리거나 고친 `requested` 구간이 없으면 확정할 수 없다 (AI가 놓쳤을 때를 위한 안전장치. 정말 없으면 "확인했음"을 표시한다).
- 졸업생이 "그대로 나가요?"라고 물은 인터뷰는 원문 구간이 그대로 보이는 L2·L3로 올리기 전에 약속한 내용과 맞는지 확인한다.
- AI는 여기서도 줄 번호만 준다. 원문이 바뀌는 것은 사람이 고른 처리를 코드가 적용할 때뿐이다.
- 처리가 겹치면 빼기 > 고쳐 쓰기 > 가리기 순이다. 다만 고쳐 쓴 글에도 가리기를 적용한다 (원문을 붙여 넣고 고친 글에 가린 이름이 남지 않게).
- 개인정보를 '가리기'로 고르면 그 글자는 **원문 전체**(머리말 포함)에서 가린다. AI가 한 줄만 찾았어도 다른 줄에 남지 않게 하려는 것이다. 어떤 줄만 그대로 두려면 그 줄을 찾은 곳으로 더하고 '그대로'를 고른다. 개인정보가 아닌 찾은 곳의 가리기는 그 범위 줄에서만 한다.
- 화면(`frontend/src/components/admin/ImportScanReview.tsx`): 왼쪽 원문(찾은 곳 색 표시, 줄 번호를 눌러 골라 찾은 곳 더하기) ↔ 처리 미리 보기, 오른쪽 확인 안내 → 남은 할 일 → 가려 달라고 한 내용(줄 범위 고치기) → 개인정보(같은 글자끼리 묶어 한 번에 처리, 다른 줄에 같은 글자가 있으면 알려 줌) → 그 밖의 찾은 곳. 저장해야 남은 할 일과 미리 보기가 다시 계산되고, 남은 할 일이 없어야 확정 버튼이 켜진다.
- 켜는 순서: ① `0008_import_scan.sql` 실행 → ② 원문 확인 화면이 있는 frontend 배포 → ③ backend에 `IMPORT_SCAN_STAGE=true`. 순서가 바뀌면 올리기가 실패하거나 화면이 새 상태를 모른다.
- 비용: 파일 하나에 AI를 두 번 부른다 (입력이 약 2배). 실제 토큰 수는 처음 넣을 때 재서 여기에 적는다.
  - 파일마다 AI·임베딩을 부를 때마다 토큰 수가 `import_files.usage`에 쌓인다 (`backend/app/ingest/usage.py`, `0009_import_usage.sql`). 다시 훑기·다시 분석·실패한 호출도 들어간다. 숫자만 남긴다.
  - 관리자 화면: 목록의 'AI 비용 (어림)' 칸, 파일 화면의 'AI 사용량' 표. 달러는 코드의 가격표(`PRICES_PER_MTOK`, 확인한 날 `PRICES_CHECKED`)로 계산한 어림값이다. 가격이 바뀌면 그 표만 고친다. 정확한 청구액은 Anthropic·OpenAI 콘솔.

**머리말**: 파일마다 사람이 적는 정보. **이제 올리기 화면의 입력 칸에서 넣는다** (`frontend/src/components/admin/UploadMetaForm.tsx`).
서버가 입력 값으로 아래 모양의 머리말을 만들어 원문 맨 위에 붙인다 (`backend/app/ingest/upload_meta.py`). 그 뒤 과정은 같다.

| 입력 칸 | 필수 | 머리말 줄 |
|---|---|---|
| 인터뷰 날짜 | 날짜 또는 "모름" | `인터뷰날짜: 2026-11-20` / `인터뷰날짜: 모름` (모름이면 AI가 원문에서 찾은 날짜, 없으면 빈칸) |
| 별명 | 선택 | `별명: 감자` (비우면 줄 없음 → AI가 짐작) |
| 공개 등급 | 필수, 기본 L1 | `공개등급: L1` |
| 가려 달라는 요청 | 있음·없음·모름 중 필수 | `가려달라는요청: 있음 - 학교 이름` / `없음` / `모름` |
| 메모 | 선택 | `메모: …` |

- txt에 이미 머리말이 있으면 화면이 그 값으로 칸을 **미리 채운다** (읽지 못한 줄은 개수를 알려 준다). 올릴 때는 txt 머리말을 떼고 입력 칸 값으로 만든 머리말을 쓴다. 화면에 칸이 없는 `화자` 줄만 txt 것을 그대로 옮긴다.
- `가려달라는요청: 모름`은 확정을 막는 안전장치를 켜지 않는다. 대신 원문 확인 화면에 "가려 달라고 했는지 모르는 인터뷰"라고 노란 상자로 알린다.
- 입력 칸이 없는 요청(옛 화면·스크립트)은 지금처럼 txt 머리말을 그대로 읽는다. 아래는 그 모양이다.

```
---
인터뷰날짜: 2026-11-20
별명: 감자
화자: 참석자 1=진행자, 참석자 2=졸업생
공개등급: L1
가려달라는요청: 있음 (학교 이름)
메모: 뒤쪽 10분은 잡담
---
```

- `인터뷰날짜`·`공개등급`은 초안에 그대로 들어간다 (AI 추측보다 먼저). `별명`·`화자`는 AI가 읽고 따른다. `#` 뒤는 설명으로 보고 읽지 않는다.
- 머리말에 실명·연락처·학교·회사 이름을 적지 않는다 ("별빛대 이름" 대신 "학교 이름"). 머리말도 DB에 남는다 (#86).
- 개인정보를 '가리기'로 고르면 머리말 줄도 가려진다. 가릴 글자가 별명 안에 들어 있으면 머리말의 별명도 ○○가 된다 (예: 별명 "감자"인데 "감자"를 가림). 실명이 별명보다 길면(실명 "김감자") 별명은 그대로다.

## 7. 학생 질문 기록 (`ask_logs`)

학생이 무엇을 물었고 꾸로록이 어떻게 답했는지 **이름 없이** 남긴다. 어디서 답을 못 했는지 보고 검색·데이터·지시문을 고치기 위한 것이다 (서비스 품질 용도. AI 모델 학습에 쓰지 않는다).
코드: `backend/app/asklog/`, 테이블: [`supabase/migrations/0005_ask_logs.sql`](../supabase/migrations/0005_ask_logs.sql), 결정: DECISIONS.md 2026-11-29.

- `/ask`가 답변을 돌려준 **뒤에** 한 줄을 저장한다 (질문 1개 = 1줄). 저장이 실패해도 답변은 나간다.
- 위기 정규식, 인사, demo 답변, 고정 문구, 검색 답변, 일시 오류가 모두 기록된다. 횟수 제한(429)으로 막힌 요청은 답변이 없어 기록하지 않는다.
- `scripts/eval_ask.py`(성능 측정)는 `/ask`를 거치지 않아 기록에 섞이지 않는다.

| 묶음 | 칸 | 설명 |
|---|---|---|
| 기본 | `id`, `created_at` | 기록 번호(`/ask` 응답의 `log_id`), 시각 |
| 질문 | `question`, `is_follow_up`, `standalone_question` | 질문 글, 이어지는 질문인지, 혼자서도 뜻이 통하게 고쳐 쓴 질문 |
| 답변 종류 | `answer_type`, `route` | `answer / no_evidence / off_topic / safety`, 어느 길로 끝났는지 (`crisis_regex`, `crisis_intent`, `crisis_generator`, `emotional`, `listen_button`, `fixed`, `mentor`, `search`, `error`, `demo`) |
| 분석 | `intent`, `about_aspect`, `question_type`, `answer_format`, `emotional_state`, `user_context` | 의도, 질문 유형, 답의 모양, 감정 단계(T0~T5), 학생이 스스로 밝힌 상황 요약 |
| 표시 | `topic_indirect`, `temporary_error`, `no_more`, `sensitive` | 주제를 직접 다루지 못함, 일시 오류, 더 전할 이야기 없음, 민감 기록 |
| 답변 글 | `answer`, `fixed_reply` | 모델이 쓴 답변은 글을, 고정 문구는 **종류만** (예: `safety`, `T1`, `greeting`, `about:privacy`, `no_evidence`) |
| 검색 | `retrieval`, `used_source_ids`, `used_chunk_ids` | 전달된 글 번호·점수·별명, 태그 검색 여부와 뽑힌 태그 / 답변에 실제로 쓴 글·조각 번호 |
| 시간·비용 | `total_ms`, `timings`, `answer_model`, `intent_model`, `input_tokens`, `output_tokens`, `usage` | 전체·단계별 시간(ms), 모델 이름, 토큰 수 |
| 설정 | `settings` | 그때의 top_k, max_posts, 유사도 하한, 태그 자리 수, 모델 |
| 평가 | `rating`, `rating_reason`, `rated_at` | 학생이 답변 아래에서 누른 좋아요(`up`)·싫어요(`down`), 싫어요의 이유, 누른 시각. 누르지 않았으면 비어 있다 |

**민감 기록 (`sensitive = true`)**: 위기 안내(T0) 또는 감정을 받아 주는 답변(T1·T2·T3, "조금 더 이야기할래요" 버튼)이 나간 줄. 저장은 똑같이 하고, 관리자 화면이 목록에서 글을 가려 보여 주는 데 쓴다. T4(감정 낱말이 붙은 진로 고민 → 선배 이야기로 답함)와 T5("상담도 해 줘?")는 민감이 아니다.

**평가 (좋아요·싫어요)**: `POST /ask/feedback`이 새 줄을 만들지 않고 그 답변의 줄에 적는다 (`backend/app/asklog/feedback.py`).
- 버튼은 선배 이야기로 답한 경우(`answer`)와 근거 부족(`no_evidence`)에만 보인다. 위기·감정 안내, 인사·소개, 일시 오류에는 없고, 번호를 직접 보내도 받지 않는다.
- 답변을 받은 뒤 24시간 안에만 받는다. 화면에서는 한 번 누르면 바꿀 수 없다.
- 싫어요의 이유(`rating_reason`)는 고르는 값 4개뿐이다: `not_relevant` 질문과 안 맞아요 / `too_shallow` 내용이 부족해요 / `hard_to_read` 이해하기 어려워요 / `seems_wrong` 틀린 것 같아요. 자유 입력은 없다. 고르지 않으면 비어 있다.
- 누가 눌렀는지는 남기지 않는다.

**관리자 화면 '학생 질문' (`/admin/questions`)**: 이 기록을 보기만 하는 화면이다 (수정·삭제 없음). API: `apps-script/docs/ADMIN_API.md` 8장.
- 위에 요약 숫자(질문 수, 선배 이야기로 답한 비율, 근거 부족 비율, 좋아요·싫어요, 응답 시간 중앙값, 토큰 합계, 위기 안내 건수), 아래에 목록. 기본 탭은 **답하지 못한 질문** = 근거 부족 + 주제를 직접 다루지 못함 + 싫어요 + 일시 오류.
- 비율의 분모는 **선배 글을 찾은 질문**(`answer` + `no_evidence`)이다. 인사·꾸로록 소개·잡담·위기 안내는 넣지 않는다.
- 민감 기록은 기본 목록에 없다. '민감 기록 보기'를 켜면 나오되 글은 가려져 있고, 눌러서 열어야 보인다.
- demo 줄(`route = demo`, RAG를 끈 채 로컬에서 한 테스트)은 화면과 숫자에서 뺀다. DB에는 남아 있다.
- 요약 숫자는 DB 함수 `ask_logs_summary(p_days)`가 계산한다 ([`0006_ask_logs_summary.sql`](../supabase/migrations/0006_ask_logs_summary.sql)).

**저장하지 않는 것**: IP, 브라우저 익명 ID(`X-Client-Id`), 이름·메일, 요청에 딸려 오는 앞 질문·앞 답변(`previous_*`)과 이미 본 글 번호. 대화를 묶는 번호도 없어 한 학생의 질문들을 이어 볼 수 없다. 조각 원문·글 제목·실명도 넣지 않는다 (글 번호와 별명만).

**주의**
- 학생 질문 글은 이 표에만 둔다. 서버 로그(Render Logs), 테스트 파일, 문서, PR 설명에 실제 학생 질문을 옮기지 않는다.
- 질문 글 속 전화번호·메일은 가리지 않고 그대로 저장한다. 화면에서 "이름이나 연락처는 적지 않는 게 좋아요"라고 안내한다.
- 로컬 개발에서 운영 Supabase 키로 한 질문도 같은 표에 쌓인다 (`route`가 `demo`이면 RAG를 끈 채 한 질문). 섞이기 싫으면 로컬 `.env`에 `ASK_LOG_ENABLED=false`.

**환경변수** (backend)

| 이름 | 기본 | 뜻 |
|---|---|---|
| `ASK_LOG_ENABLED` | `true` | `false`면 저장하지 않는다 (`log_id`는 null) |
| `ASK_LOG_RETENTION_DAYS` | `0` (꺼짐) | 숫자를 넣으면 그 일수보다 오래된 기록을 하루에 한 번 지운다. 지금은 쓰지 않는다 |
| `SUPABASE_URL`, `SUPABASE_KEY` | - | 없으면 오류 없이 저장만 건너뛴다 |

오래된 기록을 직접 지우려면: `cd scripts && python run_sql.py --query "select public.purge_ask_logs(180)"` (180일보다 오래된 기록 삭제, 지운 개수가 나온다).

**보안**: RLS를 켜고 정책 없음, service_role만 접근 (다른 표와 같다). 읽는 것은 관리자 로그인을 통과한 요청에서만 한다.

## 8. 용어 사전 (`backend/app/glossary_terms.json`)

거꾸로캠퍼스에서만 쓰는 말과 활동 이름(엑시트, 몰라 코치, 홈커밍데이 …)을 한 파일에 모은다. 코드: `backend/app/glossary.py`.

| 칸 | 뜻 |
|---|---|
| `term` | 바른 말 |
| `aliases` | 같은 뜻으로 쓰는 다른 말 (예: 엑시트 = Exit, 엑싯) |
| `stt` | 받아쓰기가 틀리게 적는 말. 인터뷰를 올릴 때 `term`으로 자동 교정한다 (6장) |
| `definition` | 한두 문장 설명 (200자까지) |
| `confirmed` | 팀이나 학교가 설명을 확인했으면 `true` |
| `note` | 출처, 확인할 것 (코드는 읽지 않는다) |

쓰이는 곳
1. **받아쓰기 교정**: `stt` → `term`. `confirmed`와 상관없이 쓴다 (말만 바꾸는 것이라).
2. **답변**: 학생 질문이나 근거 글에 나온 용어의 설명을 답변 AI에게 `<glossary>`로 함께 준다 (한 번에 8개까지).
   **`confirmed: true`이고 `definition`이 있는 용어만** 준다. 확인 안 된 초안은 답변에 쓰이지 않는다.
   설명은 AI가 질문과 근거 글을 **이해하는 데만** 쓴다. 답변에 용어 설명을 덧붙이지 않는다 (답변의 모든 사실은 근거 글에서 와야 하고, 평가 도구의 판정도 근거 글만 본다).

규칙
- 설명은 지어내지 않는다. 모르면 `definition`을 비우고 `note`에 "설명 필요"라고 적는다.
- 초안을 확인했으면 설명을 고친 뒤 `confirmed`를 `true`로 바꾼다 (PR로). 그때부터 답변에 쓰인다.
- 실명·연락처·특정 졸업생의 이야기는 넣지 않는다. 용어의 뜻만 적는다.
- 답변에 쓰이는 용어를 늘리거나 설명을 바꾸면 답변이 달라질 수 있다. 여러 개를 한꺼번에 바꿨으면 평가(`scripts/eval_ask.py`)로 다시 재 본다.

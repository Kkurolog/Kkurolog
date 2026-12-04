# 꾸로록 (Kkurolog)

거꾸로캠퍼스 졸업생·코치의 경험(선택의 이유, 고민, 시행착오)을 기록하고, 재학생이 질문으로 꺼내볼 수 있게 하는 프로토타입.
프로젝트 배경과 원칙: @docs/CONTEXT.md

## 폴더 구조
- `frontend/`: Next.js(App Router) + TypeScript + Tailwind. 학생이 보는 화면 (Vercel 배포 예정)
- `backend/`: Python + FastAPI (Render 배포 예정). `/health`, `/ask`(demo 답변), `/mentors`, `/mentors/recommend`, `/contact-requests`(멘토 문의 메일), `/admin/*`(관리자 API). `MAIL_ENABLED=true`(운영)면 멘토·문의는 Supabase + 메일 웹앱(`apps-script/`)으로 실제 메일을 보내고, 꺼져 있으면(로컬 기본) `backend/app/data/mentors_demo.json` 가짜 멘토 + 로그만
- `apps-script/`: 멘토 문의 메일 자동화 (중계 Gmail 쪽 Apps Script 코드 + 운영·인수인계 문서). 안내: `apps-script/README.md`
- `docs/`: CONTEXT(맥락), DECISIONS(결정 기록), DATA(데이터·테이블 구조), DB_TABLES(DB 표·칸이 어디에 쓰이는지 + 지금 들어 있는 데이터), TAGS(태그 기준), WORKFLOW(브랜치·PR 작업 방법), RAG_SETUP(실제 RAG 켜기·키 연결·측정 결과)
- `scripts/`: 데이터 수집·청킹·태그 검사·Supabase 적재 스크립트 (Python 환경은 `scripts/.venv`로 backend와 따로). 사용법은 `scripts/README.md`
- `supabase/migrations/`: Supabase 테이블·함수 SQL. `python scripts/run_sql.py <파일>`로 실행
- `data/`: 수집·가공한 데이터 (git에 올리지 않음)

## 실행
```bash
# backend (터미널 1) → http://localhost:8000/docs
cd backend && source .venv/bin/activate && uvicorn app.main:app --reload

# frontend (터미널 2) → http://localhost:3000
cd frontend && npm run dev
```
처음 설치 방법은 README.md를 본다.

## Git·PR 규칙 (main 보호됨, 자세한 건 `docs/WORKFLOW.md`)
- main에서 작업하지 않는다. 작업 시작 시 main이면 먼저 최신 main을 받고 브랜치를 만든다 (`feat/`, `fix/`, `docs/`, `chore/` + 짧은 설명, 이슈가 있으면 번호 포함).
- main에 push하지 않는다. force push도 하지 않는다 (GitHub에서도 막혀 있다).
- push한 뒤에는 사용자에게 "GitHub에 올렸지만 아직 main에 합쳐지지 않았다"고 알리고, PR 만드는 방법을 안내하거나 직접 만들어 준다. 리뷰어(본인 말고 다른 팀원 1명) 지정도 안내한다.
- PR 설명은 `.github/pull_request_template.md` 양식으로 채운다.
- 커밋 작성자가 사용자 본인으로 기록되지 않는 환경(예: 웹 Claude Code)이면, 첫 커밋 전에 사용자의 GitHub 이름과 이메일을 물어보고 모든 커밋 메시지 끝에 `Co-authored-by: 이름 <이메일>` 줄을 넣는다. 로컬에서는 `git config user.email`이 비어 있으면 설정 방법(WORKFLOW.md 7번)을 안내한다.
- 이미 승인된 PR에 새 커밋을 올리면 승인이 취소된다. 올리기 전에 사용자에게 미리 알려준다.

## 작업 습관
- 처음 개발하는 팀원도 읽을 수 있게 변경 내용을 쉽게 설명한다.
- 중요한 결정이 생기면 `docs/DECISIONS.md`에 한 줄 추가를 제안한다.
- DB를 바꾸면 `docs/DB_TABLES.md`도 같은 PR에서 고친다. DB를 직접 볼 수 없는 팀원이 이 문서로 구조를 파악하기 때문이다.
  - 해당하는 것: 표·칸·함수를 더하거나 빼거나 이름을 바꾸는 migration(`supabase/migrations/`), 칸의 뜻이나 쓰이는 곳이 바뀌는 코드 변경 (예: 어느 값을 먼저 보여 줄지).
  - 데이터를 많이 넣거나 지웠으면(글·인물·멘토) 1장 '지금 들어 있는 데이터'의 숫자와 날짜도 고친다. 몇 줄 바뀐 정도면 그대로 둔다.
  - 실제 값(실명·메일 주소·학생 질문 글)은 이 문서에 적지 않는다.
- API 키, 인터뷰 원문, 개인정보는 커밋하지 않는다 (`.env`, `data/` 폴더 전체가 .gitignore에 있다).
- 학생의 질문과 답변은 이름 없이 Supabase `ask_logs`에 저장하고 서비스 품질을 높이는 데에만 쓴다 (`backend/app/asklog/`, `docs/DATA.md` 7장). 실제 학생 질문 글은 DB에만 둔다. 서버 로그·테스트 파일·문서·PR 설명에 옮기지 않는다. IP·이름·메일처럼 누구인지 알 수 있는 정보는 기록에 넣지 않는다.
- API 요청·응답 형식을 바꾸면 `backend/app/schemas.py`와 `frontend/src/lib/api.ts`를 함께 바꾼다.
- 멘토 이메일 등 연락처는 어떤 API 응답에도 넣지 않는다. 참여 동의(`consent`)가 false인 멘토는 어디에도 노출하지 않는다.
- backend를 바꾸면 `cd backend && pytest`, frontend를 바꾸면 `npm run lint && npm run build`로 확인한다.

## 유료 API 호출 (OpenAI·Anthropic)
- 실제 API를 부르는 실행은 **하기 전에 사용자에게 알리고 허락을 받는다.** 무엇을 하는지, 모델별 호출 수, 대략의 금액을 함께 말한다.
  - 해당하는 것: `scripts/eval_ask.py`의 `--confirm-cost`(전체·판정)와 `--intent`(의도 분류 시험), `scripts/embed_chunks.py`, `RAG_ENABLED=true`로 띄운 backend에 질문 보내기, 관리자 '인터뷰 넣기'의 분석·공개, 그 밖에 `ANTHROPIC_API_KEY`·`OPENAI_API_KEY`를 쓰는 모든 실행.
  - 허락은 그 실행 한 번에만 유효하다. 다시 돌리거나, 호출 수가 말한 것보다 늘거나, 대상이 바뀌면 다시 묻는다.
  - 금액은 측정값을 기준으로 말한다 (`docs/proposals/answer-quality-audit.md` 13-4: 학생 질문 하나 약 0.1달러, 평가 질문 29개 전체 + 판정 약 2.9달러). 어림이면 어림이라고 말한다.
  - 끝나면 실제 호출 수와 토큰 수를 알린다.
- 무료로 확인할 수 있으면 그것부터 한다: 검색만(`--retrieval-only`), `--dry-run`, 캐시, 가짜 모델을 끼운 테스트.
- 화면을 확인하려고 backend를 띄울 때는 `RAG_ENABLED=false`(demo)로 띄운다. 로컬 `backend/.env`에 `RAG_ENABLED=true`가 있으면 채팅 한 번마다 실제 비용이 나간다.
- `pytest`는 실제 API를 부르지 않는다 (`backend/tests/conftest.py`가 막는다). 새 테스트도 가짜 클라이언트를 쓴다.
- 답변 모델·effort·`max_posts`처럼 질문 하나당 비용을 바꾸는 설정을 고칠 때도 미리 알린다.

## 태그 관리
- 데이터(조각·인물)에 쓰는 태그는 반드시 `docs/TAGS.md`에 있는 것만 쓴다. 저장은 영어 `code`, 화면·embed_text에는 한글 이름을 쓴다. `python scripts/check_tags.py`로 확인한다.
- 맞는 태그가 없으면 `etc` + 상세 칸(`topic_detail`, `path_detail`, `field_detail`)에 구체적인 내용을 적는다. 새 태그를 바로 만들지 않는다.
- 같은 상세 값이 career는 인물 3명 이상, topic은 조각 5개 이상 모이면 정식 태그로 승격한다 (TAGS.md 표·변경 기록 수정 + 기존 데이터 다시 태깅). 2명 이하뿐인 태그는 만들지 않는다. 승격 후보는 check_tags.py가 보여준다.
- 태그를 추가·변경·폐기하면 TAGS.md의 해당 표와 "변경 기록"을 같이 고치고, 기존 데이터도 새 태그로 바꾼다.
- 폐기된 태그는 지우지 않고 TAGS.md의 "폐기된 태그" 표로 옮긴다.

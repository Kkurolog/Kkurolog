@AGENTS.md

# frontend (Next.js + TypeScript + Tailwind)

## 구조
```
frontend/src/
├─ app/
│  ├─ layout.tsx          # 모든 페이지 공통 틀 (html·body·글꼴·배경색만)
│  ├─ (student)/          # 학생 화면 묶음 (괄호 폴더는 주소에 나오지 않는다)
│  │  ├─ layout.tsx       # 왼쪽 사이드바(NavBar) + 페이지 내용. ChatProvider로 대화 상태를 감싼다
│  │  ├─ page.tsx         # "/": 대화 전 인사 화면(캐릭터·스티커) → 대화 중 채팅 화면 + 오른쪽 출처 패널
│  │  └─ mentors/page.tsx # "/mentors": 멘토 찾아보기 (카테고리 필 + 편지봉투 그리드, 넓은 화면에서 한 줄에 3명)
│  ├─ not-found.tsx       # 없는 주소일 때 (거꾸로 매달린 꾸로록)
│  ├─ admin/              # 관리자 화면 (noindex, 학생 화면에서 링크하지 않음). 로그인 전엔 어느 주소든 로그인 창
│  │  ├─ layout.tsx       # noindex + AdminShell(로그인 확인·관리자 사이드바)
│  │  ├─ page.tsx         # "/admin" → "/admin/inquiries" 로 보냄
│  │  ├─ inquiries/       # 문의 목록(숫자 카드·필터·표·쪽 번호) + 줄을 누르면 문의 상세 창(모달). [id]/ 는 예전 전체 화면 주소 → ?open= 으로 보냄. '확인 필요' 필터 = 자동 전달 못 한 멘토 답장(ReviewTable)
│  │  ├─ review/          # 예전 확인 필요 목록 주소 → "/admin/inquiries?status=review" 로 보냄
│  │  ├─ mentors/         # 멘토 목록 + 추가·수정 창 (화면에서 삭제는 하지 않음)
│  │  ├─ imports/         # 인터뷰 넣기: txt 고르기 → 파일마다 머리말 칸 채우기(UploadMetaForm) → 올리기 + 파일 목록, [id]/ 는 파일별 화면: 원문 확인(cleaning, 원문 | 찾은 곳 처리) 또는 검토(원문 | 글 정보·개인정보·사람·조각)
│  │  ├─ questions/       # 학생 질문 (보기 전용): 기간(7일·30일·전체) → 요약 숫자 타일 8개 → 탭(답하지 못한 질문·전체·싫어요) + 답변 종류 + '민감 기록 보기' → 표 → 줄을 누르면 상세 창. 민감 기록은 목록에서 글이 가려져 있다
│  │  └─ settings/        # 메일 설정 (탭 6개). 메일 문구를 바꿔 저장하면 "이대로 저장할까요?" 미리보기 창(MailPreview)이 먼저 뜬다
│  └─ globals.css         # 전체 공통 스타일 + 디자인 토큰(색·글꼴, @theme) + paper-lines(화면 전체 노트 줄 바탕. 채팅 화면은 가린다) + note-lines(채팅의 선배 이야기 본문에만 긋는 줄) + envelope-grid(멘토 봉투 그리드)
├─ components/
│  ├─ NavBar.tsx          # 사이드바: 닫힘(72px 아이콘 레일 + 툴팁) / 열림(280px 메뉴 + 최근 대화 기록, 대화 지우기)
│  ├─ Logo.tsx            # 꾸로록 로고 (노란 얼굴 + 눈)
│  ├─ Kkuro.tsx           # 꾸로록 캐릭터 '빼꼼 꾸로록' 눈·작은 돔. 표정: 기본/듣는 중/생각 중/찾았다!/거꾸로
│  ├─ FirstVisitIntro.tsx # 처음 방문 인트로 (이 브라우저로 처음 온 사람, 메인 화면에서 한 번): 노트 종이 → 노란 돔이 올라와 깜빡·두리번 → 꾸로록 말풍선 첫 인사(온보딩 투어 시작 화면) + 회색 막, 화면 요소는 같이 페이드인 (투어를 이미 봤으면 첫 인사 없이 메인 화면). app/layout.tsx 의 <head> 스크립트가 처음인지 먼저 판단
│  ├─ QuestionForm.tsx    # 질문 입력창 + 보내기 (Enter 보내기, Shift+Enter 줄바꿈)
│  ├─ ChatMessageView.tsx # 채팅 메시지 하나 (질문 말풍선 / 답변 글 + 출처 링크 / 근거 부족 시 추천 멘토)
│  ├─ LoadingStatus.tsx   # 답을 기다리는 동안: 눈 감은 꾸로록 + '지금 하는 일' 한 줄(backend 가 /ask/stream 으로 알려 주는 실제 진행 단계, 못 받으면 타이머 문구) + 뼈대(AnswerSkeleton)
│  ├─ AnswerSkeleton.tsx  # 답이 올 자리의 뼈대(스켈레톤). 질문 유형을 알면 카드형·문단형·혼합형 모양으로. 카드 뼈대는 선배 수와 상관없이 1장
│  ├─ AnswerFeedback.tsx  # 답변 아래 작은 좋아요·싫어요 (선배 이야기·근거 부족 답변에만, log_id 가 있을 때만). 싫어요를 누르면 이유 4개. 한 번 누르면 고정
│  ├─ GuidePage.tsx       # 메인 화면 오른쪽 아래 접힌 귀퉁이 → 넘기면 나오는 사용 가이드 (파란 바탕 + 찢은 노트 종이 `public/guide/paper.webp` + 포스트잇 3장)
│  ├─ SourcePanel.tsx     # 출처 링크를 누르면 오른쪽에 열리는 인터뷰 출처 패널
│  ├─ MentorCard.tsx      # 멘토 추천 카드 하나 (가로형: 꾸라미 아바타 → 이름·소개·추천 이유 → 메일 보내기 버튼). 채팅의 추천 멘토에서 쓴다. KkuramiPhoto(꾸라미 아바타)는 메일 쓰기 창도 쓴다
│  ├─ MentorEnvelope.tsx  # 멘토 봉투 하나 (멘토 찾아보기). 이름·경험 태그 2개 → 마우스를 올리면 편지지가 올라와 경력·엑시트 연도·메일 보내기
│  ├─ ContactModal.tsx    # 멘토에게 메일 쓰기 창 (작성 → 전송 중 → 완료, 닫기 확인. 머리 아바타: 멘토 찾아보기에서 열면 선배 아바타(눈), 채팅 추천 카드에서 열면 그 카드의 꾸라미)
│  ├─ SeniorAvatar.tsx    # 선배 아바타 (파스텔 원 + 꾸로록 눈). 멘토 찾아보기의 메일 쓰기 창에서 쓴다 (채팅의 선배 이야기 머리에서는 2026-12-09에 뺐다)
│  ├─ ConfirmDialog.tsx   # 확인 창 ("새 채팅을 시작할까요?", "작성을 그만둘까요?")
│  ├─ icons.tsx           # 선 아이콘 모음 (이모지 대신 사용)
│  ├─ PaperLines.tsx      # 노트 줄 바탕. 화면에 고정된 층(position: fixed)이라 스크롤해도 줄은 그대로. 학생 화면 공통 틀·없는 주소·관리자 로그인에서 쓴다
│  └─ admin/              # 관리자 화면 조각: AdminShell(틀·사이드바), AdminLogin, InquiryDetailModal(문의 상세 창, 메일 쓰기 창과 같은 톤), QuestionDetailModal(학생 질문 상세 창: 답변·평가·전달된 글·시간·토큰), ReviewTable(확인 필요 표), MentorFormModal, MailPreview(메일 설정 저장 전 미리보기: backend/app/mail/templates.py 와 같은 메일 모양), ImportReview(인터뷰 검토), ImportScanReview(인터뷰 원문 확인: 상태 cleaning 일 때 검토 화면 대신. 찾은 곳마다 빼기·가리기·고쳐 쓰기·그대로), importUi(인터뷰 화면 공용: 상태 pill·화면 틀·Section·Field·버튼 모양), ui(표·pill·쪽 번호)
└─ lib/
   ├─ api.ts              # backend 호출 함수 + 응답 타입 (backend/app/schemas.py와 맞춤). 질문은 askQuestionStream(/ask/stream, 진행 단계를 받으며 기다림. 예전 서버면 /ask 로)
   ├─ reveal.ts           # 방금 받은 답변을 덩어리별(제목 → 비교 → 선배 이름 줄 → 문단 → 출처)로 차례차례 나타나게 하는 도우미 (globals.css chunk-in)
   ├─ adminApi.ts         # 관리자 API 호출 + 타입 (backend/app/admin/models.py와 맞춤). token 은 sessionStorage, 401 이면 로그아웃. 테스트 모드에 들어가면 backend 대신 `lib/demo/` 를 부른다
   ├─ demo/               # 관리자 테스트 모드(체험용): 브라우저 안의 가짜 관리자 서버. adminDemo(주소별 처리), fixtures(가짜 문의·멘토·질문), demoImports(인터뷰 넣기), scanRules(backend ingest/scan.py 규칙을 옮긴 것), sampleImport.json(`scripts/bake_admin_demo.py` 로 만든 예시 분석 결과). 예시 원문은 `public/demo/sample-interview.txt`
   ├─ importChecks.ts     # 인터뷰 넣기: 공개 전 남은 할 일(backend draft.publish_problems 와 같은 규칙), txt 읽기(UTF-8/EUC-KR)
   ├─ tags.ts             # 태그 code → 한글 이름 (docs/TAGS.md 와 같게)
   ├─ mentor.ts           # 멘토를 학생 화면에 소개하는 한 줄 (mentorStatusLine: 연결된 인터뷰 인물의 근황이 있으면 그것, 없으면 경로 요약). 편지봉투·추천 카드·연락하기 창이 같이 쓴다
   ├─ avatar.ts           # 아바타 그림 주소 (public/avatars). 선배 = 파스텔 원 + senior-eyes.svg, 멘토 = 파스텔 원 + kkurami-*.svg 7개(카드 순번·멘토 고유 순번으로 고른다). 예전 사람 일러스트 avatar-01~07.svg 는 이제 쓰지 않는다
   ├─ types.ts            # 채팅 메시지 타입 (ChatMessage)
   └─ useChat.ts          # 대화 상태 (ChatProvider + useChat 훅). 대화 목록은 이 브라우저 localStorage 에만 저장(최대 30개). 질문·답변 자체는 backend 가 이름 없이 저장한다(사용 가이드와 "내 질문 저장돼?"의 답으로 안내). 자기소개·인사는 온보딩 답변
```
- 새 학생 페이지는 `app/(student)/폴더명/page.tsx`로 만든다 (예: `app/(student)/mentors/page.tsx` → `/mentors`). 관리자 페이지는 `app/admin/` 아래.
- `next.config`의 `cacheComponents`가 켜져 있다. 주소를 읽는 훅(`usePathname`·`useSearchParams`·`useParams`)을 쓰는 클라이언트 컴포넌트는 `<Suspense>`로 감싼다. 안 감싸면 `npm run build`가 멈춘다 (특히 `[id]` 같은 동적 주소).
- 스타일은 `className`에 Tailwind 클래스로 쓴다.
- 색은 `globals.css`의 `@theme`에 정한 이름을 쓴다 (A안 "종이 위 블루 라인"):
  `brand`(블루: 선·제목·버튼), `accent`(옐로: 큰 도형·스티커 하이라이트, 글자색 금지), `butter`(키워드 pill),
  `sky`(hover·선택), `sky-strong`(학생 사이드바·질문 말풍선 바탕, 위에 회색 글자 금지), `canvas`(크림 바탕), `surface`(흰색 입력창), `line`, `ink`/`body`/`muted`/`placeholder`(글자),
  `danger`(토마토: 오류 표시와 지우기 버튼에만, 한 화면에 한 곳). `gray-500`, `indigo-600` 같은 Tailwind 기본 색을 직접 쓰지 않는다. 색을 바꿀 땐 `@theme`만 고친다.
- 큰 제목은 `font-display`(Jua), 나머지는 기본 `font-sans`(Noto Sans KR).
- 움직임은 `globals.css`의 `--animate-*`에 정해 두고 `motion-safe:animate-이름`으로 쓴다 (예: `motion-safe:animate-pop-in`). `motion-safe:`를 붙이면 '동작 줄이기'를 켠 사람에게는 움직이지 않는다.
- 넓은 화면 기준은 `lg`(1024px). 그보다 좁으면 열린 사이드바·출처 패널이 화면 위에 겹쳐 뜨고, 메인 화면의 스티커는 숨겨진다.
- 휴대폰 기준은 `sm`(640px) 미만. 왼쪽 레일 대신 위쪽 막대(메뉴·로고·새 채팅), 출처 패널·메일 창은 아래에서 올라오는 시트, 멘토 봉투는 한 줄에 1개.
  - 손가락으로 누르는 버튼은 최소 44px(`size-11`). 아이폰 노치·홈 막대는 `env(safe-area-inset-*)` 여백으로 피한다.
  - CSS 만으로 못 바꾸는 것(입력창 안내 문구 등)은 `lib/useMediaQuery.ts`, 키보드가 올라왔는지는 `lib/useKeyboardOpen.ts`로 확인한다.

## 관리자 화면 규칙
- 비밀번호는 코드·`.env`·Vercel 환경변수(특히 `NEXT_PUBLIC_`)에 넣지 않는다. 화면에서 입력받아 `POST /admin/login` 으로 보내기만 한다.
- token 은 `sessionStorage` 에만 두고 요청마다 `Authorization: Bearer` 로 보낸다. 401 이면 token 을 지우고 로그인 창('다시 로그인해 주세요.')으로.
- 학생(미성년자) 이름·메일은 필요한 곳에만 보여주고 `console.log` 로 찍지 않는다. 학생 질문 기록(이름 없이 저장된 질문·답변)도 마찬가지로 찍지 않고, 브라우저 저장소에 남기지 않는다.
- 학생용 사이드바(NavBar)는 `/admin` 에서 스스로 숨는다. 학생 화면에 `/admin` 링크를 두지 않는다.
- 진짜 보안은 backend(`require_admin`)가 지킨다. 화면에서 막는 건 보여주기만이다.
- **테스트 모드**: 로그인 화면의 '테스트 모드로 둘러보기' 버튼(비밀번호 로그인 아래) → 지어낸 데이터로 관리자 기능을 모두 눌러 볼 수 있다. backend·DB·AI 를 부르지 않고, 바꾼 내용은 그 탭의 메모리에만 있다가 새로고침하면 사라진다. 테스트 중에는 위쪽 노란 띠가 보인다. 버튼은 기본으로 보이고 `NEXT_PUBLIC_ADMIN_DEMO=false` 면 숨는다. 화면 문구를 테스트용으로 바꿀 때는 `isAdminDemo()` 로 확인한다.
  - 관리자 API 응답 모양을 바꾸면 `lib/demo/` 의 가짜 응답도 같이 고친다. backend `ingest/scan.py` 의 적용·검사 규칙을 바꾸면 `lib/demo/scanRules.ts` 도 고친다.
  - 가짜 데이터에는 실명·실제 메일·실제 학생 질문을 넣지 않는다 (메일은 `example.com`).

## 실행
```bash
cd frontend
npm install
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                  # http://localhost:3000
```
- 검사: `npm run lint`, 배포 전 확인: `npm run build`

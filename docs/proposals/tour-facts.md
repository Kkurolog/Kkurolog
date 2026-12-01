# 온보딩 투어 전 사실 확인

> 날짜: 2026-12-01 · 기준: **최신 main (`55c6ff2`)** 코드를 읽기만 했다 (수정·설치·`/ask` 호출 없음)
> 작업 브랜치 `fix/ask-answer-quality`에는 main의 최근 프론트 변경(#60 출처 칩, #61, #63, #64 편지봉투 멘토, #65)이 아직 없다. 투어는 main 기준으로 만드는 게 맞다.
> 줄 번호는 main 기준이다.

## A. 대화 저장

| # | 질문 | 답 | 근거 |
|---|---|---|---|
| A1 | 사이드바의 지난 대화 목록은 어디에 저장되나 | **이 브라우저의 localStorage**. 키 이름은 `kkurolog-chats-v1`. 최대 30개, 넘으면 오래된 것부터 지운다 | `frontend/src/lib/useChat.ts:6`, `:19`(키), `:20`(30개), `:26`·`:36`(읽기·쓰기) |
| A2 | 학생 질문이 서버에도 남나 | **남는다.** `/ask`가 답한 뒤 질문·답변을 이름 없이 Supabase `ask_logs`에 저장한다 | `backend/app/main.py:95`, `frontend/src/lib/useChat.ts:8-9` |
| A2 | 운영(Render)에서 켜져 있나 | **코드상 기본값이 켜짐**이다. `ASK_LOG_ENABLED`가 없으면 `true`고, `false`일 때만 끈다. 다만 `SUPABASE_URL`·`SUPABASE_KEY`가 없으면 저장을 건너뛴다. 배포 안내도 "넣지 않아도 된다 (기본 true)"라고 한다. 저장소에 `render.yaml`은 없어서, Render에 실제로 어떤 값이 들어 있는지는 대시보드에서만 확인할 수 있다 | `backend/app/asklog/config.py:16-17`, `backend/app/asklog/store.py:155-156`, `docs/RAG_SETUP.md:86`, `docs/DECISIONS.md:28` |
| A3 | 지우기 버튼은 서버 기록도 지우나 | **브라우저 목록만** 지운다. 서버 `ask_logs`는 그대로다. 버튼은 휴지통이 아니라 대화마다 붙은 **X 버튼**이고, 누르면 확인 창이 뜬다. 학생이 서버 기록을 지우는 API는 없다 | `frontend/src/components/NavBar.tsx:220-228`(X 버튼), `:244-254`(확인 창 → `remove`), `frontend/src/lib/useChat.ts:258-261`(`remove` = 목록에서 빼기만), `:9`("여기서 대화를 지워도 그 기록은 지워지지 않는다") |

참고: 입력창 아래에 있던 저장 안내 한 줄은 #61에서 뺐다. 지금 화면에서 "질문이 저장된다"고 알리는 곳은 꾸로록에게 개인정보를 물었을 때 나오는 답(`ABOUT["privacy"]`)뿐이다. 투어에서 알려 줄지 정하면 된다.

## B. 메일 보내기

| # | 질문 | 답 | 근거 |
|---|---|---|---|
| B1 | 메일 창에서 보내면 어떻게 전달되나 | 학생 → `POST /contact-requests` → backend → (`MAIL_ENABLED=true`면) Supabase `inquiries`에 저장 → 메일 웹앱(Apps Script, 중계 Gmail)으로 **선배에게 메일**을 보내고 학생에게 사본을 보낸다. 선배 메일의 Reply-To는 중계 계정+문의번호다. `MAIL_ENABLED`가 꺼져 있으면(로컬 기본) 로그만 남긴다 | `frontend/src/components/ContactModal.tsx:68`, `frontend/src/lib/api.ts:291-294`, `backend/app/main.py:124`, `backend/app/services/contact.py:4`·`:29-33`, `backend/app/mail/contact_flow.py:1-12` |
| B2 | 선배 메일 주소가 학생 화면·응답에 보이나 | **보이지 않는다.** 학생용 `Mentor` 형식에 `email`이 없다. 멘토 카드·봉투·메일 창 코드에도 선배 주소가 없다. 메일 창의 `email` 입력은 학생 본인의 답장 받을 주소다 | `backend/app/schemas.py:277-281`("email과 consent는 일부러 넣지 않는다"), `frontend/src/components/ContactModal.tsx:71`·`:159-164` |
| B3 | 선배의 답장은 학생이 적은 메일로 가나 | **간다.** 메일 창에 적은 `reply_email`을 문의의 `student_email`로 저장한다. 선배가 답장하면 Apps Script가 5분마다 넘기고, backend가 그 주소로 전달한다. 학생이 다시 답장하면 선배에게 간다(여러 번 왕복). 선배·학생 모두 중계 계정을 거쳐서 서로의 주소를 직접 보지 않는다 | `backend/app/mail/contact_flow.py:72`·`:97`, `backend/app/mail/inbound.py:1-15`·`:90-95`·`:116` |

## C. 도움말

| # | 질문 | 답 | 근거 |
|---|---|---|---|
| C1 | 오른쪽 위 ? 버튼이 있나 | **없다.** '?'는 **오른쪽 아래 접힌 종이 귀퉁이**(파란 뒷장 + '?')에 있다. 누르거나 왼쪽 위로 끌면 종이가 넘어가며 사용 가이드가 나온다. 처음 방문하면 "넘겨서 사용 가이드 보기" 말풍선이 뜨고, 닫으면 localStorage `kkurolog-guide-hint-dismissed`에 기억한다 | `frontend/src/components/GuidePage.tsx:1-7`, `:20`(키), `:302`(버튼), `:341`(말풍선) |
| C2 | "사용 가이드" 페이지·창이 있나 | **있다. 별도 주소가 아니라 메인 화면 위에 덮이는 창이다.** **대화 전 첫 화면에만** 있다. 대화를 시작하면 사라지고, 휴대폰 키보드가 올라와도 숨는다. 가이드 안에는 ←(닫기)와 '시작하기'(닫고 입력창으로)가 있고, Esc로도 닫힌다 | `frontend/src/app/(student)/page.tsx:189`(대화 전 화면 분기), `:253`, `frontend/src/components/GuidePage.tsx:196-205` |

## D. 화면 구조

| # | 질문 | 답 | 근거 |
|---|---|---|---|
| D1 | PC 사이드바 접힘·펼침 상태값 | `NavBar` 안의 **지역 상태 하나** `const [open, setOpen] = useState(false)`다. 닫힘은 72px 레일, 열림은 280px이다. 새로 열면 늘 닫힘이다(저장 안 함). **밖에서 바꿀 방법은 지금 없다**(prop·context로 내보내지 않음). 투어에서 잠깐 펼쳤다 되돌리려면 이 상태를 밖으로 꺼내는 수정이 필요하다. 꺼내면 열고 원래 값으로 되돌리는 건 쉽다 | `frontend/src/components/NavBar.tsx:2-8`, `:40`, `:110`(열기), `:163`(닫기) |
| D2 | 휴대폰 메뉴(서랍)를 코드로 열고 닫을 수 있나 | **D1과 같은 `open` 상태**를 쓴다. 휴대폰(sm 미만)은 위쪽 막대의 메뉴 버튼이 `setOpen(true)`를 부르고, 열린 서랍은 화면 위에 겹쳐 뜬다(뒤 어두운 막을 누르면 닫힘). 지금은 밖에서 열 수 없어서 D1과 같은 수정이 필요하다 | `frontend/src/components/NavBar.tsx:84-87`, `:140`, `:153` |
| D3 | 메일 버튼 없이 코드로 메일 창을 열 수 있나 | 메일 창(`ContactModal`)은 **페이지마다 상태 하나로 연다.** 상태에 멘토를 넣으면 창이 뜬다. 채팅 화면은 `contact`, 멘토 찾아보기는 `contactMentor`다. 같은 페이지 안에서는 그 setter를 부르면 되지만, 투어 같은 바깥 컴포넌트가 부르려면 setter를 넘겨주는 수정이 필요하다. 창을 띄우려면 실제 `Mentor` 값이 하나 있어야 한다 | `frontend/src/app/(student)/page.tsx:123`, `:269`, `:298`, `frontend/src/app/(student)/mentors/page.tsx:33`, `:97`, `:107` |
| D4 | 노란 꾸로록 버튼과 질문 추천 | **있다.** 대화 전 첫 화면 아래쪽의 노란 반원 캐릭터다(aria-label "꾸로록에게 추천 질문 받기"). 누를 때마다 **고정 목록 5개**를 차례로 입력창에 한 글자씩 써 준다. 보내기는 학생이 한다. 실제 학생들이 자주 묻는 질문을 집계한 게 아니다. 검색 측정에서 답이 잘 나오는 질문으로 골라 코드에 적어 둔 목록이다 | `frontend/src/app/(student)/page.tsx:34-44`(목록과 고른 기준), `:70`, `:146-149`, `:244-245` |
| D5 | PC·휴대폰 화면 폭 기준 | Tailwind 기본값을 그대로 쓴다(`@theme`에서 바꾸지 않음). **휴대폰 = 640px 미만**(`sm`): 위쪽 막대, 한 줄에 멘토 2명, 아래에서 올라오는 시트. **넓은 화면 = 1024px 이상**(`lg`): 그보다 좁으면 열린 사이드바·출처 패널이 화면 위에 겹쳐 뜬다. 코드에도 `max-width: 639px`, `min-width: 1024px`가 직접 쓰여 있다 | `frontend/CLAUDE.md`(화면 기준), `frontend/src/app/(student)/page.tsx:117`, `frontend/src/components/GuidePage.tsx:51`, `frontend/src/components/NavBar.tsx:46` |
| D6 | 투어·말풍선 라이브러리가 있나 | **없다.** 의존성은 `next`, `react`, `react-dom`뿐이고, 나머지는 개발 도구(Tailwind, TypeScript, ESLint)다. 지금 있는 말풍선(가이드 힌트, 레일 툴팁)은 직접 만든 것이다 | `frontend/package.json`(dependencies·devDependencies), `frontend/src/components/GuidePage.tsx:57` |

## E. 로딩 문구

| # | 질문 | 답 | 근거 |
|---|---|---|---|
| E1 | 로딩 문구는 어디서 어떻게 바뀌나 | `LoadingStatus` 컴포넌트가 **화면 타이머로만** 바꾼다. 서버가 어느 단계인지와는 상관이 없다(서버는 단계를 알려 주지 않는다). 컴포넌트가 화면에 올라온 순간부터 센다: **0초** "질문을 살펴보고 있어요" → **2초** "선배들의 기록을 찾는 중이에요" → **6초** "찾은 이야기를 정리하는 중이에요" → **20초** "조금만 더 기다려 주세요" (문구 끝에 "..."). 질문에 나온 "질문을 분석하고 있어요"·"선배 이야기를 찾고 있어요"라는 문구는 코드에 없다 | `frontend/src/components/LoadingStatus.tsx:1-4`(설명), `:11-16`(`STAGES` 표), `:22`(`setTimeout`), `:39-41`(표시) |
| E1 | 언제 보이나 | `loading`이 참인 동안 채팅 화면 맨 아래에 뜬다. `loading`은 지금 대화에 기다리는 요청이 있으면 참이다. 기다리는 요청은 `/ask` + `/mentors/recommend`를 함께 보낸 것이고, 필요하면 멘토 추천을 한 번 더 부른다. 최대 180초를 기다리면 안내 문구로 끝낸다 | `frontend/src/app/(student)/page.tsx:276`, `frontend/src/lib/useChat.ts:150`, `:59-71`, `frontend/src/lib/api.ts:133-135`·`:170` |
| E2 | 고정 문구 답은 AI 호출 전에 정해지나 | **대부분은 작은 AI(의도 분석, Claude Haiku) 한 번을 부른 뒤, 큰 AI(답변 생성)·검색 없이 정해진다.** AI를 하나도 부르지 않는 건 두 경우뿐이다. ① 위기 정규식에 걸린 말 ② 입력 전체가 인사말 목록과 똑같은 말("안녕" 등). 그 밖의 인사·자기소개·범위 밖 잡담·감정 안내·돌려 말한 위기는 **의도 분석 결과**로 고정 문구를 고른다. 단, **무관한 질문(off_topic)은 다르다.** 진로 질문으로 분류된 뒤 검색 + 답변 AI까지 거치고, 답변 AI가 off_topic이라고 판단해야 나온다 | `backend/app/rag/pipeline.py:400-402`(위기 정규식, 모델 전), `:412-413`(의도 분석), `:422-424`(위기 판단), `:425-435`(감정 고정 문구), `:448-460`(인사·소개·잡담 고정 문구, "검색·큰 모델 호출 없음"), `:493`(off_topic은 답변 생성 뒤), `backend/app/rag/intent.py:11-17`(빠른 인사 경로·갈래) |
| E2 | 몇 초 안에 오나 (코드로 추정) | **추정이다. 측정한 게 아니다.** ①② AI 없음: 서버 처리 0.1초 미만 + 네트워크. 그런데 화면은 `/mentors/recommend`도 함께 기다린다(`Promise.all`). ③ 의도 분석 한 번: Haiku에 짧은 JSON 하나(`max_tokens=300`)라 보통 1~3초쯤이다. 의도 분석 시간 제한은 10초이고, 넘기면 분석 없이 진로 질문 흐름으로 간다(그럼 훨씬 오래 걸린다). 진로 질문 답은 13~40초다(코드 주석). Render 무료 플랜이 잠들어 있으면 첫 요청에 서버가 깨어나는 시간이 더해진다. 그 시간은 코드에 없다. 실제 단계별 시간(`timings`)은 `ask_logs`에 남아서 관리자 '학생 질문' 상세에서 볼 수 있다 | `backend/app/rag/config.py:43-44`, `backend/app/rag/intent.py:842`, `frontend/src/lib/useChat.ts:63-65`, `frontend/src/components/LoadingStatus.tsx:2` |
| E3 | "0.7초 뒤 첫 문구, 3초 뒤 두 번째, 15초 뒤 서버 깨우는 중 안내"로 바꾸려면 | **`frontend/src/components/LoadingStatus.tsx` 한 파일**만 고치면 된다. ① `STAGES` 표(`:11-16`)의 초와 문구를 바꾼다: `[0.7, 첫 문구]`, `[3, 두 번째]`, `[15, "서버를 깨우는 중이에요…"]`. ② 지금 코드는 **0번째 문구를 0초에 바로 보여 주고** 1번째부터 타이머를 건다(`STAGES.slice(1)`, `:22`). 0.7초 전에는 문구를 비우려면 "아직 아무 문구도 없음" 단계(예: `stage = -1`로 시작)를 두고, 모든 단계에 타이머를 걸도록 `:19`·`:22`·`:39-41`을 함께 고친다. 점 세 개와 꾸로록은 처음부터 보여도 된다. ③ 시간은 지금처럼 `setTimeout`(초×1000)으로 쓰면 되고, 소수(0.7)도 그대로 된다. 다른 파일(`page.tsx:276`, `useChat.ts`)은 바꿀 필요가 없다. 참고로 "서버 깨우는 중"은 타이머 추측이다. 15초는 보통 진로 질문도 아직 오는 중인 시간이라, 잠들어 있지 않은 서버에서도 이 문구가 뜬다 | `frontend/src/components/LoadingStatus.tsx:11-16`, `:19`, `:22`, `:39-41` |

## 투어를 만들 때 미리 알아 둘 것 (사실에서 나온 것만)

- 사이드바 펼치기(D1·D2)와 메일 창 열기(D3)는 지금 구조로는 바깥에서 조작할 수 없다. 상태를 꺼내는 작은 수정이 필요하다.
- 사용 가이드(C2)와 노란 꾸로록(D4)은 대화 전 첫 화면에만 있다. 투어가 대화 중 화면에서 시작하면 둘 다 보이지 않는다.
- 저장 안내(A2·A3): 대화 목록은 이 브라우저에만 있고, X로 지워도 서버의 이름 없는 질문 기록은 남는다. 화면의 저장 안내 한 줄은 #61에서 빠졌다.

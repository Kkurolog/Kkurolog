// backend API를 호출하는 함수와 응답 타입을 모아둔 파일.
// 타입은 backend/app/schemas.py 와 똑같이 맞춰야 한다.

// backend 주소. .env.local 의 NEXT_PUBLIC_API_URL 값을 사용한다.
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// [백엔드 제안 브랜치 feat/ask-plan-draft에서 수정: docs/proposals/ask-plan.md]
// 새 필드는 모두 선택(?) 필드라서, 이 필드를 안 쓰는 기존 화면 코드는 그대로 동작한다.

// 답변의 근거가 된 인터뷰 구간 하나
export type Source = {
  alumni: string;
  // 공개 등급 L1(원문 비공개)이면 null. 그 외에는 지금처럼 항상 문자열이다.
  // [수정] string → string | null. 실제 L1 데이터가 들어오기 전까지 null 은 오지 않는다.
  excerpt: string | null;
  interview_id: string;
  visibility?: "L1" | "L2" | "L3" | null; // [추가] 공개 등급
  senior_label?: string | null; // [추가] 이 글의 선배를 부르는 라벨 ("선배 A"). 본문·카드 제목의 라벨과 같다
  date?: string | null; // [추가] 글·인터뷰 날짜 (오래된 정보 표시용)
  url?: string | null; // [추가] 원문 주소. L3(실명 공개)일 때만 오고, 그 외에는 null (익명 보호)
  title?: string | null; // [추가] 원문 글 제목. url 과 같이 L3 일 때만 오고, 그 외에는 null
};

// [추가] 답변 종류. safety(위기 신호)면 멘토 추천 대신 상담 안내를 보여주는 게 좋다.
export type AnswerType = "answer" | "no_evidence" | "off_topic" | "safety";

// [추가] 카드형 답변의 카드 한 장 = 선배 한 명의 이야기
export type AnswerCard = {
  id: string; // "card-1" (목록 key, 순번)
  senior_label?: string | null; // [추가] "선배 A" 같은 라벨. 카드 제목에 별명 대신 보여 준다
  nickname: string | null; // 선배 별명. 공개 등급 L3 일 때만 오고, 그 외에는 null → label 을 제목으로 쓴다
  label: string; // 그 선배가 택한 길 = 어떻게 갔나 (예: "작게 바로 시작한 길")
  one_liner: string | null; // status_short 와 같은 값 (예전 화면용). 새 화면은 status_short 를 쓴다
  status_short?: string | null; // 인터뷰 당시의 상태. 명사형 15자 이내, 회사·학교 이름 없음 (예: "대학생 · 프로젝트 활동")
  interview_year?: number | null; // 그 글이 쓰인 해. "2022년 인터뷰" 배지로 보여 준다
  body: string[]; // 본문 문단 1~2개 (선배 1인칭 해요체 "~했어요")
  sources: Source[]; // 이 카드가 인용한 글 (카드별 출처, 보통 1개)
  avatar_id: string; // "avatar-1"~"avatar-7". 같은 선배는 항상 같은 값. 그림은 lib/avatar.ts 가 고른다
};

// [추가] 카드형 답변. components/AnswerCards.tsx 가 그린다
export type StructuredAnswer = {
  // [추가] 머리말 위 작은 회색 한 줄 ("선배 이야기 2개를 찾았어요" / "앞의 선배 이야기를 이어서 가져왔어요"). 카드가 있을 때만 온다.
  // 디자인팀 확정안(C안)부터 화면에는 그리지 않는다 (AnswerCards). backend 는 그대로 보내므로 값은 남겨 둔다
  result_line?: string | null;
  headline: string; // 질문에 대한 한 문장 답
  sub_headline?: string | null; // [추가] 머리말 바로 아래 작은 제목 ("대신 ~ 이야기가 있어요."). 머리말보다 작고 덜 굵게 그린다
  compare: string | null; // 선배들의 길이 어떻게 다른지 한 줄 (카드 2장 이상일 때만)
  cards: AnswerCard[]; // 1~4장. 정리형 답변이면 빈 목록
  // [추가] 정리형 답변의 문단 (방법·팁을 묻는 질문). 값이 있으면 선배별 카드 대신 문단 글로 그리고,
  // 출처는 응답의 sources 를 답변 맨 아래에 모아 보여 준다
  summary?: string[];
  closing: string | null; // 다음에 해 볼 만한 것 한 문장
};

// /ask 응답
export type AskResponse = {
  answer: string; // structured 가 있으면 같은 내용을 글로 풀어 쓴 것
  structured?: StructuredAnswer | null; // [추가] 카드형 답변. 실제 답변일 때만 오고, 안내 문구·demo 는 null
  sources: Source[];
  has_enough_evidence: boolean; // no_evidence 일 때만 false
  answer_type?: AnswerType; // [추가]
  // [추가] 서버 쪽 문제로 답하지 못했는지. true 면 has_enough_evidence 는 false 지만
  // "자료가 없어요"가 아니라 "잠깐 문제가 생겼어요"로 안내한다
  temporary_error?: boolean;
  // [추가] 이어지는 질문("다른 선배 얘기도 들려줘")에 더 전할 이야기가 없는지. true 면 "여기까지예요"로 안내한다
  // [추가] 학생이 멘토·프로필·연락할 선배를 찾았을 때 true. 답변 글 아래에 멘토 카드를 그린다.
  // 멘토는 mentor_query 로 recommendMentors 를 불러서 받는다 (이어지는 말이면 앞 질문의 주제가 들어 있다).
  // "여기까지예요"(no_more) 답에도 mentor_query 가 올 수 있다: 앞 답변에 나온 선배의 길·분야가 붙은 말 (show_mentors 는 false)
  // [추가] 답의 모양. 선배 이야기로 답했을 때만 온다
  //   paragraph: 문단형 (방법·팁 질문) / cards: 선배별 카드 / mixed: 위에 공통 방법 문단 + 아래 선배별 카드
  answer_format?: "paragraph" | "cards" | "mixed" | null;
  question_type?: string | null; // [추가] 질문 유형: how_to | choice | experience | mixed | compare
  // [추가] 글이 물은 주제를 직접 다루지 않아 가까운 이야기로 답했는지. true 면 show_mentors 도 true 다
  topic_indirect?: boolean;
  show_mentors?: boolean;
  // 멘토 추천에 그대로 넘기는 말. "학생의 질문 ‖ 백엔드가 덧붙인 말" 모양일 수 있다. 화면에 보여 주지 않는다
  mentor_query?: string | null;
  no_more?: boolean;
  // [추가] 이 답이 근거로 삼은 조각 번호. 화면에 보여 주지 않고, 다음 요청의 seen_chunk_ids 로 돌려보낸다
  used_chunk_ids?: string[];
  // [추가] 상담 번호가 들어 있는 안내(위기 안내 등)였는지. 받으면 같은 대화의 다음 요청부터 safety_notice_shown 을 보낸다
  safety_notice?: boolean;
  more_hint?: boolean; // [추가] 맺음말에 "다른 선배 이야기도 더 있어요"가 붙었는지. 받으면 다음 요청부터 more_hint_shown 을 보낸다
  crisis_notice?: boolean; // [추가] 위기 안내였는지. 받으면 다음 요청부터 crisis_notice_shown 을 보낸다
  sensitive?: boolean; // [추가] 민감한 답인지 (위기·감정 안내, 들어주기 등). 참이면 이 대화의 제목을 중립 제목으로 고정한다 (lib/useChat.ts)
  // [추가] 카드 답변 위에 붙이는 한 줄 (감정이 담긴 진로 고민일 때 "막막한 게 당연해요. …"). 없으면 null
  preface?: string | null;
  intent?: Intent | null; // [추가] 학생의 말을 어떻게 이해했는지. 분석하지 않았으면 null
  // [추가] 대화 목록에 보일 제목 (질문을 15자 안팎으로 줄인 것, 예: "대학 대신 취업한 이유").
  // 인사·잡담·감정 안내로 답하는 말이거나 분석하지 않았으면 null → 질문 글로 제목을 정한다 (lib/useChat.ts)
  title?: string | null;
  user_context?: string | null; // [추가] 학생이 질문에서 스스로 밝힌 상황 (예: "18세, 창업 준비 중"). 없으면 null
  // [추가] 꾸로록 자신에 대한 질문(왜·누가 만들었는지, 자료, 신뢰, 질문 저장, 누가 보는지)에 고정 문구로 답했을 때 어느 측면인지.
  // 선배 글이 아니라 꾸로록의 설명이라 sources 는 비어 있다. answer 끝에 "꾸로록이 직접 알려드리는 내용이에요."가 붙는다
  about_aspect?: AboutAspect | null;
  follow_ups?: string[]; // [추가] 다음에 물어볼 예시 질문 (about_service 일 때 2개, answer 글에도 있음 / out_of_scope 이고 이어 줄 분야가 있으면 1개, answer 글에는 없음)
  emphasis?: string | null; // [추가] answer 안에서 굵게 강조할 문장 (글자 그대로 answer 에 들어 있다). 없으면 null
  // [추가] 이 질문·답변을 backend 가 저장한 기록의 번호. 좋아요/싫어요를 보낼 때 쓴다.
  // 저장하지 않았으면(기록 꺼짐 등) null → 평가 버튼을 보이지 않는다
  log_id?: string | null;
};

// [추가] backend/app/schemas.py 의 AboutAspect 와 같다
export type AboutAspect =
  | "what"
  | "name" // 이름의 뜻
  | "why"
  | "story" // 어떻게 시작됐는지
  | "survey" // 학생들에게 물어본 것
  | "difference" // 다른 AI 와 다른 점
  | "goal" // 바라는 것
  | "stage" // 지금 어느 단계인지
  | "who"
  | "who_team" // [추가] 만든 학생들이 어떤 학생들인지 (전공·팀 소개)
  | "who_detail" // [추가] 팀원 개인에 대한 더 깊은 질문 (이름·학년·연락처 등은 알려 주지 않음)
  | "data"
  | "trust"
  | "privacy" // 질문이 저장되는지
  | "privacy_who" // 질문을 누가 보는지 (직접 물었을 때만)
  | "contact"; // [추가] 선배에게 보낸 메일이 어떻게 전해지는지 (바로 가는지, 답장은 어디로 오는지)

// [추가] 1차 의도 분석 결과 (backend/app/schemas.py 의 Intent 와 같다)
// greeting·about_service·smalltalk·unclear 는 backend 가 고정 안내 문구로 답한다 (answer_type 은 off_topic)
// out_of_scope: [추가] 진로·거캠 밖의 질문·부탁 (교과 개념·시사·실시간 정보·과제 대행). answer_type 은 off_topic
export type Intent = "greeting" | "about_service" | "career_question" | "mentor_request" | "smalltalk" | "unclear" | "out_of_scope";

// [추가] 브라우저별 익명 ID. backend 가 '학생 한 명당 질문 횟수'를 셀 때 쓴다.
// 학교 와이파이는 모두 IP가 같아서 IP로는 학생을 구분할 수 없다.
// 이름·이메일 같은 개인정보는 들어 있지 않은 무작위 값이다.
// (쿠키는 프론트·백엔드 도메인이 달라 브라우저가 막을 수 있어서 localStorage + 헤더를 쓴다)
const CLIENT_ID_KEY = "kkurolog-client-id";

function getClientId(): string | null {
  try {
    let id = localStorage.getItem(CLIENT_ID_KEY);
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem(CLIENT_ID_KEY, id);
    }
    return id;
  } catch {
    // 사생활 보호 모드 등으로 저장이 막히면 헤더 없이 보낸다 (backend 는 IP 기준 제한만 적용)
    return null;
  }
}

// [추가] 답변을 기다리는 최대 시간. backend 의 최악 대기 시간(약 160초, backend/app/rag/config.py)보다 조금 길게 둔다.
// 이 시간이 지나면 기다리기를 그만두고 안내 문구를 보여준다 (화면이 끝없이 '찾는 중'으로 남지 않게)
const ASK_TIMEOUT_MS = 180_000;

// 질문과 함께 보내는 '이 대화의 맥락'. 모두 선택이고, 이번 답을 만드는 데만 쓴다 (backend 가 이 값들을 따로 저장하지 않는다).
// 질문과 답변 자체는 backend 가 이름 없이 저장한다 (서비스 품질을 높이는 용도. backend/app/asklog).
export type AskContext = {
  previousQuestion?: string | null; // 바로 앞 질문 ("더 자세히 알려줘" 같은 이어지는 질문을 이해하게)
  previousAnswer?: string | null; // 그 질문에 꾸로록이 한 답 (같은 답을 되풀이하지 않게)
  seenSourceIds?: string[]; // 이미 본 글 번호 ("다른 선배 얘기도 들려줘"일 때 그 글을 빼고 찾게)
  // [추가] 이 대화의 앞 답변들이 근거로 삼은 조각 번호. 같은 선배가 다시 나올 때 이미 보여 준 문장을 되풀이하지 않게
  seenChunkIds?: string[];
  safetyNoticeShown?: boolean; // 상담 번호를 이미 받았는지 (가벼운 안내의 번호 줄을 되풀이하지 않게)
  previousSourceIds?: string[]; // 바로 앞 답변에 쓴 글 번호 (보인 순서). 멘토를 찾을 때 그 선배와 비슷한 멘토를 고르게
  // [추가] 위 글들의 선배 라벨 ("선배 A", 같은 순서·같은 개수). "선배 C는 대학에 갔어?"처럼 앞 답의 선배를 가리켜
  // 다시 물으면 backend 가 그 선배의 글로 답한다. 라벨이 없는 글이 하나라도 있으면 보내지 않는다 (빈 목록)
  previousSourceLabels?: string[];
  // [추가] 이 대화에서 글마다 보여 준 선배 라벨 (처음 보인 순서). backend 가 같은 글에 같은 라벨을 다시 붙인다
  // (앞에서 '선배 C'였던 글은 뒤의 답에서도 '선배 C'. 처음 나오는 글은 아직 쓰지 않은 글자)
  seniorLabels?: { source_id: string; label: string }[];
  moreHintShown?: boolean; // "다른 선배 이야기도 더 있어요"를 이미 봤는지 (대화당 한 번만 붙이게)
  crisisNoticeShown?: boolean; // 위기 안내 전체 문구를 이미 받았는지 (받았을 때만 짧은 형태로 다시 준다)
};

// [추가] 질문을 보내다 실패한 까닭. 화면이 이 종류로 안내 문구를 정한다 (lib/useChat.ts askErrorMessage)
//   waking  : 서버에 닿지 못했거나(상태코드 없음) 502·503·504. 무료 서버가 잠들었다 깨어나는 동안 이렇게 실패한다
//   server  : 그 밖의 서버 오류 (500 등)
//   timeout : 180초 안에 답이 오지 않음
//   input   : 422. 질문이 비었거나 너무 길다
//   limit   : 429. 질문 횟수 초과. backend 가 보낸 안내문(detail)을 그대로 보여 준다
//   noReply : 답을 기다리는 중에 새로고침·탭 닫기로 요청이 끊김 (useChat 의 withMissingReplies 가 붙인다)
export type AskErrorKind = "waking" | "server" | "timeout" | "input" | "limit" | "noReply";

export class AskError extends Error {
  kind: AskErrorKind;
  status: number | null; // 서버가 보낸 상태코드. 서버에 닿지 못했으면 null (개발자용. 화면에는 보이지 않는다)
  constructor(kind: AskErrorKind, status: number | null, message = "") {
    super(message || `질문 요청 실패 (${kind}${status ? ` ${status}` : ""})`);
    this.name = "AskError";
    this.kind = kind;
    this.status = status;
  }
}

// [추가] backend 가 받는 질문 길이 (backend/app/schemas.py AskRequest.question 의 max_length 와 같게)
export const QUESTION_MAX_CHARS = 1000;

// /ask 와 /ask/stream 에 보내는 요청 (몸통·머리글이 같다)
function askInit(question: string, context: AskContext): RequestInit {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const clientId = getClientId(); // [추가]
  if (clientId) headers["X-Client-Id"] = clientId;
  return {
    method: "POST",
    headers,
    body: JSON.stringify({
      question,
      previous_question: context.previousQuestion ?? null,
      previous_answer: context.previousAnswer ? context.previousAnswer.slice(0, 6000) : null, // backend 가 받는 최대 길이
      seen_source_ids: (context.seenSourceIds ?? []).slice(-60), // backend 가 받는 최대 개수
      seen_chunk_ids: (context.seenChunkIds ?? []).slice(-200), // backend 가 받는 최대 개수 (최근 것부터 남긴다)
      safety_notice_shown: context.safetyNoticeShown ?? false,
      crisis_notice_shown: context.crisisNoticeShown ?? false,
      more_hint_shown: context.moreHintShown ?? false,
      previous_source_ids: (context.previousSourceIds ?? []).slice(0, 10),
      previous_source_labels: (context.previousSourceLabels ?? []).slice(0, 10),
      senior_labels: (context.seniorLabels ?? []).slice(0, 60), // backend 가 받는 최대 개수
    }),
    signal: AbortSignal.timeout(ASK_TIMEOUT_MS),
  };
}

// fetch 자체가 실패했을 때 (응답을 받기 전). 실패한 까닭을 종류로 나눠 던진다. 학생에게 보일 문구는 useChat 이 정한다
function networkError(err: unknown): AskError {
  if (err instanceof DOMException && err.name === "TimeoutError") return new AskError("timeout", null);
  // 서버에 아예 닿지 못한 경우 (잠든 서버가 깨어나는 중이거나 인터넷이 끊김)
  return new AskError("waking", null);
}

// 응답이 성공(2xx)이 아닐 때
async function statusError(res: Response): Promise<AskError> {
  // 429(질문 횟수 초과)는 backend 가 한국어 안내(detail)를 보내준다.
  if (res.status === 429) {
    const body = await res.json().catch(() => null);
    return new AskError("limit", 429, typeof body?.detail === "string" ? body.detail : "잠시 후 다시 시도해 주세요.");
  }
  if (res.status === 422) return new AskError("input", 422);
  // 502·503·504: 우리 서버가 아니라 그 앞단이 대신 답한 것. 서버가 깨어나는 동안 온다
  if (res.status === 502 || res.status === 503 || res.status === 504) return new AskError("waking", res.status);
  return new AskError("server", res.status);
}

// 질문을 backend로 보내고 답변을 받아온다. 실패하면 AskError 를 던진다.
export async function askQuestion(question: string, context: AskContext = {}): Promise<AskResponse> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/ask`, askInit(question, context));
  } catch (err) {
    throw networkError(err);
  }
  if (!res.ok) throw await statusError(res);
  return res.json();
}

// [추가] 답을 기다리는 동안 backend 가 알려 주는 진행 단계 (backend/app/schemas.py AskProgress 와 같게)
//   start     : 요청을 받았다
//   searching : 질문 분석이 끝나 선배 글을 찾기 시작했다. format = 답의 모양, topic = 질문 주제 (감정이 섞인 질문이면 없음)
//   writing   : 글을 찾아 답을 쓰기 시작했다. posts = 찾은 글 수, seniors = 그 글을 쓴 선배 수
// 고정 문구(인사·감정 안내 등)로 끝나는 질문은 start 뒤에 바로 답이 온다.
export type AskProgress = {
  stage: "start" | "searching" | "writing";
  format?: "paragraph" | "cards" | "mixed" | null;
  topic?: string | null;
  posts?: number | null;
  seniors?: number | null;
};

// /ask/stream 이 보내는 한 줄 (NDJSON)
type StreamLine = ({ type: "progress" } & AskProgress) | { type: "answer"; answer: AskResponse } | { type: "error" };

// [추가] 질문을 보내고, 기다리는 동안 진행 단계를 onProgress 로 알려 준다 (/ask/stream). 답은 /ask 와 같다.
// - backend 가 아직 /ask/stream 을 모르면(404·405, 예전 서버) /ask 로 다시 보낸다 (진행 단계 없이)
// - 스트림이 답 없이 끊기거나 backend 가 error 줄을 보내면 '서버 오류'로 본다
export async function askQuestionStream(
  question: string,
  context: AskContext = {},
  onProgress?: (progress: AskProgress) => void,
): Promise<AskResponse> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/ask/stream`, askInit(question, context));
  } catch (err) {
    throw networkError(err);
  }
  if (res.status === 404 || res.status === 405) return askQuestion(question, context);
  if (!res.ok) throw await statusError(res);

  const got: { answer: AskResponse | null } = { answer: null }; // 마지막 줄의 답 (아래 handle 이 채운다)
  const handle = (line: string) => {
    if (!line.trim()) return;
    const event = JSON.parse(line) as StreamLine;
    if (event.type === "progress") onProgress?.(event);
    else if (event.type === "answer") got.answer = event.answer;
    else throw new AskError("server", res.status, "답변 스트림 오류");
  };
  try {
    if (!res.body) {
      (await res.text()).split("\n").forEach(handle); // 스트림을 못 읽는 브라우저: 다 받은 뒤 한꺼번에
    } else {
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const parts = buffer.split("\n");
        buffer = parts.pop() ?? ""; // 아직 끝나지 않은 줄은 다음 조각과 이어 붙인다
        parts.forEach(handle);
        if (done) break;
      }
      handle(buffer);
    }
  } catch (err) {
    if (err instanceof AskError) throw err;
    if (err instanceof DOMException && err.name === "TimeoutError") throw new AskError("timeout", null);
    throw new AskError("server", res.status, "답변 스트림이 끊겼어요");
  }
  if (!got.answer) throw new AskError("server", res.status, "답변 없이 스트림이 끝났어요");
  return got.answer;
}

// ---- 답변 평가 (좋아요·싫어요). backend/app/schemas.py 의 FeedbackRequest 와 맞춘다 ----
export type FeedbackRating = "up" | "down";
export type FeedbackReason = "not_relevant" | "too_shallow" | "hard_to_read" | "seems_wrong";

// 싫어요를 눌렀을 때 고를 수 있는 이유 (자유 입력은 없다). 값(code)을 바꾸려면 backend 와 DB(ask_logs.rating_reason)도 같이 바꾼다
export const FEEDBACK_REASONS: { code: FeedbackReason; label: string }[] = [
  { code: "not_relevant", label: "질문과 안 맞아요" },
  { code: "too_shallow", label: "내용이 부족해요" },
  { code: "hard_to_read", label: "이해하기 어려워요" },
  { code: "seems_wrong", label: "틀린 것 같아요" },
];

const FEEDBACK_RETRY_MS = 2000;

// 답변 하나에 대한 평가를 보낸다. logId = /ask 응답의 log_id. 누가 눌렀는지는 보내지 않는다.
// 실패하면 오류를 던진다 (부르는 쪽이 조용히 넘어간다. 평가 때문에 대화가 막히면 안 된다).
export async function sendFeedback(logId: string, rating: FeedbackRating, reason?: FeedbackReason): Promise<void> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const clientId = getClientId(); // 호출 횟수를 세는 데만 쓴다 (기록에는 남지 않는다)
  if (clientId) headers["X-Client-Id"] = clientId;
  const send = () =>
    fetch(`${API_URL}/ask/feedback`, {
      method: "POST",
      headers,
      body: JSON.stringify({ log_id: logId, rating, ...(reason ? { reason } : {}) }),
    });

  let res = await send();
  if (res.status === 404) {
    // backend 는 답변을 보낸 '뒤에' 기록을 저장한다. 답변을 받자마자 누르면 아직 저장 전일 수 있어 한 번만 다시 보낸다
    await new Promise((resolve) => setTimeout(resolve, FEEDBACK_RETRY_MS));
    res = await send();
  }
  if (!res.ok) throw new Error(`평가 저장 실패 (${res.status})`);
}

// 멘토 프로필 (공개해도 되는 필드만. 이메일은 backend가 절대 보내지 않는다)
export type Mentor = {
  id: string;
  name: string; // 이름 또는 별명
  exit_year: number; // 엑시트(졸업) 연도
  career_paths: string[]; // 진로 경로 (대학 진학 / 해외 대학 / 취업 / 창업 / 디자인·예술 / 개발 / 기타 경로)
  path_summary: string; // 진로 경로 한 줄 요약 (근황이 없을 때만 화면에 보인다. 추천·검색용)
  status_short?: string; // 근황 한 줄. 인터뷰 인물과 연결된 멘토면 그 인물의 가장 최근 인터뷰 당시 근황, 아니면 "" (lib/mentor.ts)
  status_year?: number | null; // 그 근황이 쓰인 인터뷰의 해
  summary?: string; // 경험 요약 1~2줄. 학생 화면은 쓰지 않는다. 채팅 추천(/mentors/recommend)에는 오지 않는다 (backend RecommendedMentor)
  tags: string[]; // 경험 태그
  topics: string[]; // 답변 가능 주제
  available: boolean; // 지금 연락 가능한지
  avatar_id?: string; // [추가] "avatar-1"~"avatar-7". 답변 카드의 같은 선배와 같은 그림 (lib/avatar.ts)
};

// 멘토 목록을 받아온다 (참여에 동의한 멘토만 온다).
// prefetchMentors 로 미리 받아 둔 것(또는 아직 받는 중인 것)이 있으면 그걸 한 번 쓴다 (실패했으면 새로 받는다).
export async function fetchMentors(): Promise<Mentor[]> {
  const warm = warmMentors;
  warmMentors = null;
  if (warm && isWarm(warm)) {
    try {
      return await warm.promise;
    } catch {
      // 미리 받기가 실패했으면 아래에서 다시 받는다
    }
  }
  return loadMentors();
}

// 멘토 화면으로 가기 전에 목록을 미리 받아 둔다. 온보딩 투어가 두 번 부른다:
//   1) 투어를 시작할 때 — 한동안 쓰지 않아 잠든 서버는 첫 응답에 30초~1분이 걸린다. 멘토 단계까지 가는 동안 깨어나게 일찍 한 번 부른다
//   2) 멘토 단계 바로 앞에서 — 1)이 오래돼 버려졌거나 실패했으면 다시 받는다 (서버가 깨어 있으면 1초 안)
// 받는 중인 요청은 시간이 오래 걸려도 그대로 기다려 쓴다 (다시 보내면 깨어나길 기다린 시간이 버려진다).
// 다 받은 목록은 30초 동안만 쓴다 (그 뒤에는 멘토 정보가 바뀌었을 수 있다)
const WARM_MENTORS_MS = 30_000;
type WarmMentors = { promise: Promise<Mentor[]>; doneAt: number | null }; // doneAt: 다 받은 시각 (받는 중이면 null)
let warmMentors: WarmMentors | null = null;

function isWarm(warm: WarmMentors): boolean {
  return warm.doneAt === null || Date.now() - warm.doneAt < WARM_MENTORS_MS;
}

export function prefetchMentors(): void {
  if (warmMentors && isWarm(warmMentors)) return;
  const warm: WarmMentors = { promise: loadMentors(), doneAt: null };
  warm.promise.then(
    () => {
      warm.doneAt = Date.now();
    },
    () => {
      // 실패하면 버린다 → 다음 prefetchMentors·fetchMentors 가 새로 받는다 (여기서는 조용히. 자동으로 다시 보내지 않는다)
      if (warmMentors === warm) warmMentors = null;
    },
  );
  warmMentors = warm;
}

async function loadMentors(): Promise<Mentor[]> {
  const res = await fetch(`${API_URL}/mentors`);
  if (!res.ok) {
    throw new Error(`서버 오류 (${res.status})`);
  }
  return res.json();
}

// 추천 멘토 한 명 + 추천 이유
export type MentorRecommendation = {
  mentor: Mentor;
  reason: string;
  // 이번 질문과 실제로 맞은 경험 태그 (최대 2개). 맞는 멘토가 없어 대신 보여 줄 때는 빈 목록.
  // 지금 채팅 카드(C안)는 태그 칩이 없어 쓰지 않는다. 예전에 저장된 대화에는 이 칸이 없을 수 있다
  matched_tags?: string[];
};

// /mentors/recommend 응답
export type RecommendResponse = {
  recommendations: MentorRecommendation[];
  is_fallback: boolean; // 질문과 맞는 멘토가 없어 진로 경로가 서로 다른 멘토를 대신 보여주는지 (matched_tags 는 빈 목록)
};

// 멘토 추천을 기다리는 최대 시간. 답변은 이미 받은 뒤에 부르므로, 추천이 멈춰도 이 시간 뒤에는 답변을 멘토 카드 없이 보여 준다
const RECOMMEND_TIMEOUT_MS = 10_000;

// 질문에 맞는 멘토를 추천받는다 (/ask 와 따로 부른다. 멘토 카드를 그리는 답변에서만: lib/useChat.ts buildReply).
export async function recommendMentors(question: string): Promise<RecommendResponse> {
  const res = await fetch(`${API_URL}/mentors/recommend`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
    signal: AbortSignal.timeout(RECOMMEND_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`서버 오류 (${res.status})`);
  }
  return res.json();
}

// /contact-requests 요청: 학생 → 꾸로록 → 멘토 첫 연락
export type ContactRequest = {
  mentor_id: string;
  sender_name: string; // 내 이름 또는 별명 (1~30자)
  reply_email: string; // 답장 받을 이메일
  subject: string; // 메일 제목 (1~100자)
  message: string; // 질문 내용 (10~2000자)
};

// /contact-requests 응답
export type ContactResponse = {
  status: "delivered";
  message: string; // 학생에게 보여줄 안내 문구
};

// 멘토에게 첫 연락을 보낸다. 실패하면 화면에 보여줄 문구를 담아 오류를 던진다.
export async function sendContactRequest(request: ContactRequest): Promise<ContactResponse> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/contact-requests`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
  } catch {
    // 서버에 아예 닿지 못한 경우 (backend 가 꺼져 있거나 인터넷 문제)
    throw new Error("메일 보낼 준비를 하고 있어요. 잠시 후 다시 시도해 주세요.");
  }

  if (!res.ok) {
    // 404, 409 는 backend 가 한국어 안내(detail)를 보내준다. 422 는 입력 형식 오류.
    const body = await res.json().catch(() => null);
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : res.status === 422
          ? "입력한 내용을 다시 확인해 주세요. (이메일 형식, 질문은 10자 이상)"
          : "메일 보낼 준비를 하고 있어요. 잠시 후 다시 시도해 주세요."; // [수정] 학생 화면에 상태코드를 보이지 않는다
    if (typeof body?.detail !== "string" && res.status !== 422) console.warn(`[꾸로록] 메일 보내기 실패: 상태코드 ${res.status}`);
    throw new Error(detail);
  }
  return res.json();
}

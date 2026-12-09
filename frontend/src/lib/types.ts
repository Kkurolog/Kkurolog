// 채팅 화면에서 쓰는 메시지·대화 타입을 한 곳에 모아둔 파일.
// 대화 기록은 이 모양 그대로 브라우저(localStorage)에 저장한다 (lib/useChat.ts).
import type {
  AskErrorKind,
  AboutAspect,
  AnswerType,
  FeedbackRating,
  FeedbackReason,
  Intent,
  MentorRecommendation,
  Source,
  StructuredAnswer,
} from "./api";

// 학생이 보낸 질문
export type UserMessage = {
  id: string;
  role: "user";
  content: string; // 질문 내용
};

// 꾸로록의 답변
export type AssistantMessage = {
  id: string;
  role: "assistant";
  content: string; // 답변 내용 (오류일 때는 오류 안내 문구)
  question: string; // 이 답변이 어떤 질문에 대한 것인지
  sources: Source[]; // 답변에 쓴 출처
  structured?: StructuredAnswer | null; // 카드형 답변 (선배 이야기일 때만). 있으면 content 대신 카드로 그린다
  aboutAspect?: AboutAspect | null; // 꾸로록 자신에 대한 설명일 때 (왜·누가 만들었는지 등). 있으면 '설명 블록'으로 그린다
  followUps?: string[]; // 다음에 물어볼 예시 질문. 있으면 답변 아래에 버튼으로 그린다
  emphasis?: string | null; // content 안에서 굵게 강조할 문장 (없으면 강조 없음)
  hasEnoughEvidence: boolean; // 근거가 충분한지
  safetyNotice?: boolean; // 상담 번호가 들어 있는 안내였는지 (같은 대화에서 긴 안내를 되풀이하지 않으려고 기억한다)
  moreHint?: boolean; // 맺음말에 "다른 선배 이야기도 더 있어요"가 붙었는지 (대화당 한 번만 붙이려고 기억한다)
  crisisNotice?: boolean; // 위기 안내였는지 (같은 대화에서 전체 문구를 되풀이하지 않으려고 기억한다)
  sensitive?: boolean; // 민감한 답인지 (위기·감정 안내 등). 참이면 이 대화의 제목을 중립 제목으로 고정한다
  suggestedTitle?: string | null; // backend 가 질문을 줄여 붙인 대화 제목 (예: "대학 대신 취업한 이유"). 없으면 질문 글로 정한다
  intent?: Intent | null; // backend 가 학생의 말을 어떻게 이해했는지. 인사·잡담이면 대화 제목을 아직 정하지 않는다
  preface?: string | null; // 카드 답변 위에 붙이는 한 줄 (감정이 담긴 진로 고민일 때)
  showMentors?: boolean; // 멘토·프로필을 찾는 말에 대한 답인지. true 면 답변 글 아래에 멘토 카드를 그린다
  noMore?: boolean; // 이어지는 질문에 더 전할 이야기가 없는지 ("여기까지예요"로 안내한다)
  temporaryError?: boolean; // 서버 쪽 문제로 답하지 못했는지 (근거 부족과 구분해서 안내한다)
  // 이 답이 근거로 삼은 조각 번호 (화면에 보이지 않는다). 같은 대화의 다음 질문에 함께 보내서, 같은 선배가 다시 나와도
  // 이미 보여 준 문장을 되풀이하지 않게 한다. 예전에 저장된 답에는 없다
  usedChunkIds?: string[];
  mentors: MentorRecommendation[]; // 관련 경험을 가진 추천 멘토 (0~3명)
  isError?: boolean; // backend 호출이 실패했는지
  errorKind?: AskErrorKind; // 실패한 까닭 (lib/api.ts AskErrorKind). 안내 문구를 정한다. 예전에 저장된 오류에는 없다
  failCount?: number; // 이 대화에서 연결 실패가 연달아 몇 번째인지 (1부터). 다음 질문도 실패하면 문구를 바꾸려고 적어 둔다
  // ---- 답변 평가 (좋아요·싫어요). components/AnswerFeedback.tsx 가 그린다 ----
  answerType?: AnswerType; // 답변 종류. 선배 이야기(answer)와 근거 부족(no_evidence)에만 평가 버튼을 보여 준다
  logId?: string | null; // backend 가 이 답변을 저장한 기록의 번호. 없으면(저장 안 함·예전 대화) 평가 버튼을 보이지 않는다
  rating?: FeedbackRating | null; // 학생이 누른 평가. 한 번 누르면 바꿀 수 없다
  ratingReason?: FeedbackReason | null; // 싫어요의 이유 (고르지 않았으면 없음)
  ratingFailed?: boolean; // 평가를 저장하지 못했는지 (버튼 대신 짧은 안내만 보여 준다)
};

export type ChatMessage = UserMessage | AssistantMessage;

// 대화 하나 (사이드바 '최근 대화'의 한 줄)
// 제목 (lib/useChat.ts):
// - 처음에는 중립 제목("12월 2일 대화")이다. 학생 글을 답이 오기 전에 제목으로 저장하지 않는다
// - 인사·잡담이 아닌 첫 답이 오면 그 질문 글로 정하고, 그 뒤로는 바꾸지 않는다
// - 민감한 답(위기·감정 안내)이 한 번이라도 오면 중립 제목으로 고정한다 (질문 글로 정한 뒤라도)
export type Conversation = {
  id: string;
  title: string; // 질문 글 앞부분 또는 중립 제목("12월 2일 대화")
  titlePending?: boolean; // 아직 질문 글로 제목을 정하지 않았는지 (인사·잡담만 오간 대화). 없으면 정해진 제목
  titleNeutral?: boolean; // 민감한 답 때문에 중립 제목으로 고정했는지. 참이면 제목을 다시 바꾸지 않는다
  createdAt?: number; // 대화를 만든 시각 (ms). 중립 제목의 날짜. 예전 대화에는 없다
  updatedAt: number; // 마지막으로 메시지가 쌓인 시각 (ms)
  messages: ChatMessage[];
};

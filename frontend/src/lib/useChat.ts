// 채팅 대화 상태를 한 곳에서 관리한다.
// layout.tsx 가 <ChatProvider>로 모든 페이지를 감싸고, 화면에서는 useChat() 으로 꺼내 쓴다.
//
// 대화 기록(히스토리):
// - 대화는 여러 개(conversations)를 갖고, 지금 보고 있는 대화(currentId)가 하나 있다.
// - 대화 기록(대화별 묶음·제목·'최근 대화' 목록)은 이 브라우저의 localStorage 에만 저장한다.
//   (같은 기기를 쓰는 사람에겐 보이니 사이드바에서 대화마다 지울 수 있게 했다)
// - 그와 별개로, backend 는 질문과 답변을 한 건씩 이름 없이 저장한다 (서비스 품질을 높이는 용도. 누가 물었는지,
//   어느 대화였는지는 남지 않는다 → backend/app/asklog). 여기서 대화를 지워도 그 기록은 지워지지 않는다.
// - '새 채팅'은 지금 대화를 기록에 남겨 두고 빈 화면으로 간다. 사이드바의 '최근 대화'에서 다시 열 수 있다.
// - 지금 보는 대화 id 는 이 탭의 sessionStorage 에 적어 두고, 새로고침하면 그 대화를 다시 연다 (새 채팅·지우기면 지운다).
// - 대화 제목은 중립 제목("12월 2일 대화")으로 시작해 첫 진짜 질문으로 정한다. 위기·감정 대화는 중립 제목 그대로 (withReplyTitle).
// - backend 에는 지금 질문과 '바로 앞 질문과 그 답 하나'만 보낸다 (이어지는 질문을 이해하는 용도. 이 값은 따로 저장하지 않는다).
"use client";

import { createContext, createElement, useContext, useEffect, useRef, useState } from "react";
import { AskError, QUESTION_MAX_CHARS, askQuestionStream, recommendMentors, sendFeedback } from "./api";
import type { AskContext, AskErrorKind, AskProgress, FeedbackRating, FeedbackReason, Intent } from "./api";
import type { AssistantMessage, ChatMessage, Conversation } from "./types";

const STORAGE_KEY = "kkurolog-chats-v1"; // 대화 기록을 저장하는 브라우저 저장소 이름 (형식이 바뀌면 v2 로)
const CURRENT_KEY = "kkurolog-current-chat"; // 지금 보는 대화 id (sessionStorage: 이 탭에서만, 새로고침 뒤 다시 열려고)
const MAX_CONVERSATIONS = 30; // 이보다 많으면 오래된 대화부터 지운다

// 답을 기다리는 동안 마지막으로 받은 진행 단계 + 받은 시각(ms). components/LoadingStatus.tsx 가 그린다
export type PendingProgress = AskProgress & { at: number };

// 브라우저 저장소는 막혀 있거나(시크릿 모드 등) 내용이 망가져 있을 수 있어서, 실패해도 화면이 멈추지 않게 감싼다.
// 저장소를 읽을 수 없으면 null 을 돌려준다 (그때는 화면이 들고 있는 목록을 그대로 쓴다)
function loadConversations(): Conversation[] | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) return [];
    const list = parsed as Conversation[];
    const fixed = list.map(neutralizeOldSensitiveTitle);
    // 예전 위기 대화의 제목을 바꿨으면 바로 저장해서, 학생 글이 저장소에 제목으로 남지 않게 한다
    if (fixed.some((c, i) => c !== list[i])) saveConversations(fixed);
    return fixed;
  } catch {
    return null;
  }
}

// 이 기능 전에 저장된 대화: 첫 질문이 그대로 제목이다. 위기 안내(crisisNotice)나 민감한 답이 들어 있으면 중립 제목으로 바꾼다.
// (예전 대화에는 감정 단계가 저장돼 있지 않아서, 감정 안내 T1~T3 만 있었던 대화는 구분할 수 없다)
function neutralizeOldSensitiveTitle(conversation: Conversation): Conversation {
  if (conversation.titleNeutral || !Array.isArray(conversation.messages)) return conversation;
  const sensitive = conversation.messages.some((m) => m.role === "assistant" && (m.crisisNotice || m.sensitive));
  if (!sensitive) return conversation;
  return { ...conversation, title: neutralTitle(conversationStart(conversation)), titleNeutral: true, titlePending: false };
}

// 지금 보는 대화 id 읽기·쓰기 (null 이면 지운다). 저장소를 못 쓰면 조용히 넘어간다 (새로고침하면 새 채팅 화면)
function readCurrentId(): string | null {
  try {
    return sessionStorage.getItem(CURRENT_KEY);
  } catch {
    return null;
  }
}

function rememberCurrentId(id: string | null) {
  try {
    if (id) sessionStorage.setItem(CURRENT_KEY, id);
    else sessionStorage.removeItem(CURRENT_KEY);
  } catch {
    // 막혀 있으면 기억하지 않는다
  }
}

function saveConversations(conversations: Conversation[]) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations));
  } catch {
    // 저장소가 가득 찼거나 막혀 있으면 이번 방문 동안만 기억한다
  }
}

// ---- 대화 제목 (사이드바 '최근 대화'에 보이는 글. 같은 기기를 쓰는 사람도 열지 않고 볼 수 있다) ----
// 1. 새 대화는 중립 제목("12월 2일 대화")으로 만든다. 학생 글은 답이 오기 전에 제목으로 저장하지 않는다
//    (위기 표현이 답을 기다리는 동안 목록·저장소에 들어가지 않게)
// 2. 인사·잡담·막연한 말(greeting·smalltalk·unclear)이 아닌 첫 답이 오면 제목을 정한다.
//    backend 가 질문을 줄인 제목(suggestedTitle, 예: "대학 대신 취업한 이유")을 주면 그것을, 없으면 질문 글을 쓴다 (titleFrom)
// 3. 민감한 답(sensitive: 위기·감정 안내, 들어주기)이 한 번이라도 오면 중립 제목으로 고정한다. 그 뒤로는 바꾸지 않는다
// 계획: docs/proposals/chat-title-plan.md
const TITLE_MAX_CHARS = 30;
const TITLE_WAIT_INTENTS: ReadonlySet<Intent> = new Set<Intent>(["greeting", "smalltalk", "unclear"]);

// 질문 글로 만든 제목: 30자까지 자른다. 글자 단위(Array.from)로 잘라 이모지가 반쪽으로 깨지지 않게 한다
export function titleFrom(question: string) {
  const chars = Array.from(question.replace(/\s+/g, " ").trim());
  return chars.length > TITLE_MAX_CHARS ? `${chars.slice(0, TITLE_MAX_CHARS).join("")}…` : chars.join("");
}

// 중립 제목: 대화를 만든 날짜 ("12월 2일 대화"). 이 브라우저의 시간대로 센다
export function neutralTitle(time: number) {
  const date = new Date(time);
  return `${date.getMonth() + 1}월 ${date.getDate()}일 대화`;
}

// 대화를 만든 시각. 예전 대화에는 createdAt 이 없어서 첫 메시지 id 앞부분(만든 시각, newId)을 읽고, 그것도 없으면 updatedAt
export function conversationStart(conversation: Conversation) {
  if (conversation.createdAt) return conversation.createdAt;
  const first = Number(conversation.messages[0]?.id.split("-")[0]);
  return Number.isFinite(first) && first > 0 ? first : conversation.updatedAt;
}

// 답 하나가 온 뒤의 대화 제목 (위 2·3번 규칙)
export function withReplyTitle(conversation: Conversation, reply: AssistantMessage): Conversation {
  if (conversation.titleNeutral) return conversation; // 이미 중립 제목으로 고정
  if (reply.sensitive) {
    return { ...conversation, title: neutralTitle(conversationStart(conversation)), titleNeutral: true, titlePending: false };
  }
  if (!conversation.titlePending || reply.isError) return conversation; // 이미 정했거나, 답을 받지 못했다
  if (reply.intent && TITLE_WAIT_INTENTS.has(reply.intent)) return conversation; // 인사·잡담이면 다음 질문을 기다린다
  const suggested = reply.suggestedTitle?.trim();
  return { ...conversation, title: titleFrom(suggested || reply.question), titlePending: false };
}

// ---- 답을 받지 못한 질문 ----
// 답을 기다리는 중에 새로고침하거나 탭을 닫으면 요청이 끊겨, 대화에는 질문만 남는다.
// 그 대화를 다시 열면 질문 아래에 오류 안내(isError, 화면은 ChatMessageView 의 기존 오류 모양)를 끼워 보여 준다.
// - 저장소에는 넣지 않는다. 다른 탭이 아직 답을 기다리는 중일 수 있어서다 (답이 오면 저장소가 바뀌고 안내가 사라진다)
// - 바로 뒤가 답이 아닌 질문(다시 보낸 질문이 이어짐)과, 마지막 질문인데 이 탭에서 기다리는 중이 아닌 것에 붙인다
// - isError 라서 다음 질문의 '바로 앞 답'으로 보내지 않는다 (ask 의 previousAnswer)
export const NO_REPLY_MESSAGE = "답을 받지 못했어요. 같은 질문을 다시 보내 주세요.";

export function withMissingReplies(messages: ChatMessage[], waiting: boolean): ChatMessage[] {
  const out: ChatMessage[] = [];
  messages.forEach((message, i) => {
    out.push(message);
    if (message.role !== "user") return;
    const next = messages[i + 1];
    const missing = next ? next.role === "user" : !waiting;
    if (missing) {
      out.push({
        id: `${message.id}-no-reply`,
        role: "assistant",
        content: NO_REPLY_MESSAGE,
        question: message.content,
        sources: [],
        hasEnoughEvidence: true,
        mentors: [],
        isError: true,
        errorKind: "noReply",
      });
    }
  });
  return out;
}

// ---- 질문을 보내다 실패했을 때의 안내 문구 ----
// 무료 서버는 한동안 쓰지 않으면 잠들고, 깨어나는 1분쯤은 요청이 실패한다 (콜드스타트).
// 학생이 "서비스가 고장 났다"가 아니라 "기다렸다 다시 보내면 된다"로 이해하게 쓴다. 개발자용 말(backend, 상태코드)은 넣지 않는다.
// failCount: 이 대화에서 연결 실패가 연달아 몇 번째인지 (1부터). 바로 앞 질문도 같은 까닭으로 실패했으면 1씩 늘고, 답을 받으면 다시 1부터 센다
const WAKING_MESSAGES = [
  "꾸로록이 깨어나는 중이에요. 1분쯤 뒤에 질문을 다시 보내 주세요.",
  "거의 다 깨어났어요. 30초만 더 기다린 뒤 질문을 다시 보내 주세요.",
  "지금은 꾸로록에 연결이 잘 안 돼요. 몇 분 뒤에 다시 와 주세요.",
];
export const SERVER_ERROR_MESSAGE = "답을 만드는 중에 잠깐 문제가 생겼어요. 잠시 후 같은 질문을 다시 보내 주세요.";
export const TIMEOUT_MESSAGE =
  "답을 만드는 데 시간이 너무 오래 걸려서 멈췄어요. 잠시 후 다시 보내 주세요. 질문을 조금 짧게 바꿔 보내도 좋아요.";
export const EMPTY_QUESTION_MESSAGE = "질문을 적어 주세요.";
export const LONG_QUESTION_MESSAGE = "질문이 너무 길어요. 조금 짧게 바꾸어 보내도 좋아요.";
const INPUT_ERROR_MESSAGE = "질문을 보내지 못했어요. 질문을 다시 확인해 주세요."; // 422 인데 비지도 길지도 않은 경우 (드묾)

// 글자 수: backend(파이썬)와 같게 글자 단위로 센다 (이모지 하나를 2로 세지 않게)
export function questionLength(question: string) {
  return Array.from(question).length;
}

export function askErrorMessage(kind: AskErrorKind, failCount: number, question: string, serverMessage = ""): string {
  if (kind === "waking") return WAKING_MESSAGES[Math.min(Math.max(failCount, 1), WAKING_MESSAGES.length) - 1];
  if (kind === "timeout") return TIMEOUT_MESSAGE;
  if (kind === "limit") return serverMessage || "잠시 후 다시 시도해 주세요.";
  if (kind === "noReply") return NO_REPLY_MESSAGE;
  if (kind === "input") {
    if (!question.trim()) return EMPTY_QUESTION_MESSAGE;
    return questionLength(question) > QUESTION_MAX_CHARS ? LONG_QUESTION_MESSAGE : INPUT_ERROR_MESSAGE;
  }
  return SERVER_ERROR_MESSAGE;
}

// 지금 시각 (ms). 질문을 보낼 때(ask)만 부른다. 화면을 그리는 중에는 부르지 않는다
function nowMs() {
  return Date.now();
}

// 메시지마다 붙이는 고유 ID (화면에서 목록을 그릴 때 key 로 쓴다)
function newId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

// 인사("안녕")·자기소개 요청("넌 누구야")도 backend 로 보낸다.
// backend 가 문맥으로 판단해서(1차 의도 분석, backend/app/rag/intent.py) 꾸로록 소개 문구로 답한다.
// 예전에는 여기서 키워드로 골랐는데, "창업한 선배는 누구야?" 같은 진짜 질문까지 소개로 답하는 문제가 있었다.

// 질문 하나에 대한 답변 메시지를 만든다 (인사·자기소개도 backend 가 답한다)
// context: 이 대화의 맥락 (바로 앞 질문·답, 이미 본 글, 상담 안내를 받았는지). lib/api.ts 의 AskContext 참고
// failedBefore: 이 대화에서 바로 앞까지 연결 실패가 연달아 난 횟수 (바로 앞 질문이 연결 실패가 아니었으면 0)
async function buildReply(
  question: string,
  context: AskContext,
  failedBefore = 0,
  onProgress?: (progress: AskProgress) => void, // 기다리는 동안 backend 가 알려 주는 진행 단계 (components/LoadingStatus.tsx 가 그린다)
): Promise<AssistantMessage> {
  try {
    const result = await askQuestionStream(question, context, onProgress);
    // 멘토 카드는 근거 부족 답변과, 멘토를 찾는 답(show_mentors)에서만 그린다 (components/ChatMessageView.tsx).
    // 그래서 그런 답일 때만 멘토를 추천받는다. 예전에는 질문마다 답변과 함께 요청하고 둘 다 오기를 기다려서,
    // 멘토 카드를 그리지 않는 답변도 추천이 늦으면 같이 늦게 떴다.
    // backend 가 정리해 준 말(mentor_query)이 있으면 그 말로 추천받는다: 멘토·프로필을 찾는 말, 그리고 "여기까지예요" 답
    // ("프로필 추천해줘", "선배 C는 뭐 해?"처럼 이어지는 말에는 주제가 없어서, 질문 글로 추천받으면 아무 멘토나 나온다.
    //  mentor_query 에는 앞 답변에 나온 선배의 길·분야가 붙어 있다).
    // 추천이 실패해도 답변은 보여 준다 (빈 목록).
    let mentors: AssistantMessage["mentors"] = [];
    if (!result.has_enough_evidence || result.show_mentors) {
      const recommend = await recommendMentors(result.mentor_query || question).catch(() => null);
      mentors = recommend?.recommendations ?? [];
      // "여기까지예요": 앞 답변의 선배와 닮은 멘토가 없으면(is_fallback) 아무 멘토나 대신 보여 주지 않는다.
      // 화면은 멘토 카드 없이 '멘토 리스트에서 찾아보기'만 남긴다 (components/ChatMessageView.tsx)
      if (result.no_more && recommend?.is_fallback) mentors = [];
    }
    return {
      id: newId(),
      role: "assistant",
      content: result.answer,
      question,
      sources: result.sources,
      structured: result.structured ?? null,
      aboutAspect: result.about_aspect ?? null,
      followUps: result.follow_ups ?? [],
      emphasis: result.emphasis ?? null,
      hasEnoughEvidence: result.has_enough_evidence,
      showMentors: result.show_mentors ?? false,
      noMore: result.no_more ?? false,
      safetyNotice: result.safety_notice ?? false,
      crisisNotice: result.crisis_notice ?? false,
      sensitive: result.sensitive ?? false,
      intent: result.intent ?? null,
      suggestedTitle: result.title ?? null,
      moreHint: result.more_hint ?? false,
      preface: result.preface ?? null,
      temporaryError: result.temporary_error ?? false,
      usedChunkIds: result.used_chunk_ids ?? [],
      mentors,
      answerType: result.answer_type,
      logId: result.log_id ?? null,
    };
  } catch (err) {
    // 실패한 까닭(lib/api.ts AskError)에 맞는 안내를 만든다. 까닭을 모르는 오류는 '잠깐 문제'로 본다
    const kind: AskErrorKind = err instanceof AskError ? err.kind : "server";
    const failCount = failedBefore + 1;
    // 개발자용 정보는 화면이 아니라 콘솔에만 남긴다. 학생의 질문 글은 찍지 않는다
    console.warn(`[꾸로록] 질문 요청 실패: ${kind}, 상태코드 ${err instanceof AskError ? (err.status ?? "없음") : "없음"}, ${failCount}번째`);
    return {
      id: newId(),
      role: "assistant",
      content: askErrorMessage(kind, failCount, question, err instanceof AskError && kind === "limit" ? err.message : ""),
      question,
      sources: [],
      hasEnoughEvidence: true,
      mentors: [],
      isError: true,
      errorKind: kind,
      failCount,
    };
  }
}

function useChatState() {
  const [conversations, setConversations] = useState<Conversation[]>([]); // 최근 대화가 앞쪽
  const [currentId, setCurrentIdState] = useState<string | null>(null); // 지금 보고 있는 대화 (null 이면 새 채팅 화면)
  // 보고 있는 대화를 바꿀 때마다 이 탭의 sessionStorage 에도 적는다 (새로고침 뒤 같은 대화를 다시 열려고).
  // 새 채팅·로고·지운 대화(null)면 지운다. 탭을 닫으면 sessionStorage 는 사라진다
  function setCurrentId(id: string | null) {
    setCurrentIdState(id);
    rememberCurrentId(id);
  }
  const [pendingIds, setPendingIds] = useState<string[]>([]); // 답변을 기다리는 대화들
  // 답변을 기다리는 대화마다 backend 가 마지막으로 알려 준 진행 단계 (저장하지 않는다. 답이 오면 지운다)
  const [progressById, setProgressById] = useState<Record<string, PendingProgress>>({});
  // 이 화면에서 방금 받은 답변의 id. 이 답변만 덩어리별로 차례차례 나타난다 (저장된 지난 답변은 그대로 보인다)
  const [freshReplyId, setFreshReplyId] = useState<string | null>(null);
  const memory = useRef<Conversation[]>([]); // 저장소를 못 쓸 때를 대비해 화면이 들고 있는 목록
  const leaving = useRef(false); // 페이지를 떠나는 중인지 (새로고침 등). 뒤로 가기로 돌아오면 다시 false

  // 대화 목록 바꾸기: 항상 '저장소의 최신 목록'을 읽어서 고친 뒤 저장한다.
  // (탭을 여러 개 열어 둬도, 한 탭이 들고 있던 옛 목록으로 덮어써서 지운 대화가 되살아나지 않게)
  function mutate(change: (list: Conversation[]) => Conversation[]) {
    const next = change(loadConversations() ?? memory.current);
    memory.current = next;
    saveConversations(next);
    setConversations(next);
  }

  useEffect(() => {
    // 처음 열 때 저장된 대화 기록을 불러온다 (localStorage 는 브라우저에서만 읽을 수 있어서 화면이 뜬 뒤에 읽는다)
    const timer = setTimeout(() => {
      memory.current = loadConversations() ?? [];
      setConversations(memory.current);
      // 새로고침 전에 보던 대화가 아직 목록에 있으면 다시 연다. 없으면(지워졌거나 30개를 넘어 밀려남) 새 채팅 화면
      const remembered = readCurrentId();
      if (remembered && memory.current.some((c) => c.id === remembered)) setCurrentIdState(remembered);
      else if (remembered) rememberCurrentId(null);
    }, 0);
    // 다른 탭에서 대화를 보내거나 지우면 이 탭의 목록도 맞춘다
    function handleStorage(e: StorageEvent) {
      if (e.key !== STORAGE_KEY && e.key !== null) return;
      memory.current = loadConversations() ?? memory.current;
      setConversations(memory.current);
    }
    window.addEventListener("storage", handleStorage);
    // 페이지를 떠나는 중(새로고침·다른 주소)이면 표시한다. 그때 끊긴 요청은 '실패 답'으로 저장하지 않는다 (ask)
    function handleLeave() {
      leaving.current = true;
    }
    function handleShow() {
      leaving.current = false; // 뒤로 가기 캐시에서 돌아온 경우
    }
    window.addEventListener("beforeunload", handleLeave);
    window.addEventListener("pagehide", handleLeave);
    window.addEventListener("pageshow", handleShow);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("storage", handleStorage);
      window.removeEventListener("beforeunload", handleLeave);
      window.removeEventListener("pagehide", handleLeave);
      window.removeEventListener("pageshow", handleShow);
    };
  }, []);

  const current = conversations.find((c) => c.id === currentId) ?? null;
  const loading = currentId !== null && pendingIds.includes(currentId);
  // 답을 받지 못한 질문 아래에는 안내를 끼워 보여 준다 (저장하지 않는다. withMissingReplies)
  const messages = withMissingReplies(current?.messages ?? [], loading);
  const progress = loading && currentId ? (progressById[currentId] ?? null) : null;

  // 대화 하나에 메시지를 붙이고, 그 대화를 목록 맨 앞으로 올린다. 답이면 제목도 정한다 (withReplyTitle)
  function append(conversationId: string, message: ChatMessage) {
    mutate((list) => {
      const target = list.find((c) => c.id === conversationId);
      if (!target) return list; // 기다리는 사이 지워진 대화면 버린다 (되살리지 않는다)
      const appended = { ...target, messages: [...target.messages, message], updatedAt: Date.now() };
      const updated = message.role === "assistant" ? withReplyTitle(appended, message) : appended;
      return [updated, ...list.filter((c) => c.id !== conversationId)];
    });
  }

  // 질문과 함께 보낼 '이 대화의 맥락'을 그 질문 앞의 메시지들(before)로 만든다 (lib/api.ts AskContext)
  function contextFrom(before: ChatMessage[]): AskContext {
    // 이 대화에서 바로 앞에 한 질문 (새 채팅이면 없음)
    const previousQuestion = before.findLast((m) => m.role === "user")?.content ?? null;
    // 그 질문에 꾸로록이 한 답 (오류 안내는 답이 아니라서 보내지 않는다)
    const lastReply = before.findLast((m) => m.role === "assistant");
    const previousAnswer = lastReply && !lastReply.isError ? lastReply.content : null;
    // 이 대화에서 이미 본 글 번호 ("다른 선배 얘기도 들려줘"라고 하면 backend 가 이 글들을 빼고 찾는다)
    const seenSourceIds = [
      ...new Set(before.flatMap((m) => (m.role === "assistant" ? m.sources.map((s) => s.interview_id) : []))),
    ];
    // 이 대화의 앞 답변들이 근거로 삼은 조각 번호. 같은 선배가 다시 나오면 backend 가 답변 모델에
    // '이미 보여 준 내용'이라고 알려서 같은 문장을 되풀이하지 않게 한다
    const seenChunkIds = [
      ...new Set(before.flatMap((m) => (m.role === "assistant" ? (m.usedChunkIds ?? []) : []))),
    ];
    // 이 대화에서 상담 번호 안내를 이미 받았는지 (받았으면 backend 가 같은 긴 안내를 되풀이하지 않는다)
    const safetyNoticeShown = before.some((m) => m.role === "assistant" && m.safetyNotice);
    // 바로 앞 답변에 쓴 글 (보인 순서). "첫 번째 선배 프로필 추천해줘"에서 그 선배와 비슷한 멘토를 고르는 데 쓴다
    const previousSources = lastReply && !lastReply.isError ? lastReply.sources : [];
    const previousSourceIds = previousSources.map((s) => s.interview_id);
    // 그 글들의 선배 라벨 ("선배 A"). "선배 C는 대학에 갔어?"처럼 앞 답의 선배를 가리켜 다시 물으면 backend 가 그 선배의 글로 답한다.
    // 라벨이 없는 글이 하나라도 있으면 보내지 않는다 (backend 는 그때 보인 순서대로 A·B·C 로 본다)
    const previousSourceLabels = previousSources.every((s) => s.senior_label)
      ? previousSources.map((s) => s.senior_label as string)
      : [];
    // 이 대화에서 글마다 보여 준 선배 라벨 (처음 보인 것). backend 가 같은 글에 같은 라벨을 다시 붙인다:
    // 앞에서 '선배 C'였던 글은 뒤의 답에서도 '선배 C', 처음 나오는 글은 아직 쓰지 않은 글자.
    const seniorLabels: { source_id: string; label: string }[] = [];
    for (const m of before) {
      if (m.role !== "assistant") continue;
      // 앞 답변들이 이미 쓴 라벨. 예전 답변(답마다 A 부터 다시 붙이던 때)의 라벨이 다른 글과 겹치면 처음 것만 보낸다.
      // 한 답변 안에서는 두 글이 같은 라벨일 수 있다 (한 선배의 글 두 편).
      const taken = new Set(seniorLabels.map((x) => x.label));
      for (const s of m.sources) {
        if (!s.senior_label || taken.has(s.senior_label)) continue;
        if (seniorLabels.some((x) => x.source_id === s.interview_id)) continue;
        seniorLabels.push({ source_id: s.interview_id, label: s.senior_label });
      }
    }
    const moreHintShown = before.some((m) => m.role === "assistant" && m.moreHint);
    const crisisNoticeShown = before.some((m) => m.role === "assistant" && m.crisisNotice);
    return {
      previousQuestion,
      previousAnswer,
      seenSourceIds,
      seenChunkIds,
      safetyNoticeShown,
      crisisNoticeShown,
      moreHintShown,
      previousSourceIds,
      previousSourceLabels,
      seniorLabels,
    };
  }

  async function ask(question: string) {
    // 1. 새 채팅 화면이면 대화를 새로 만들고, 학생 질문을 먼저 쌓는다
    let conversationId = currentId;
    const context = contextFrom(messages);
    const userMessage: ChatMessage = { id: newId(), role: "user", content: question };
    if (conversationId === null) {
      // 제목은 중립 제목으로 시작한다. 질문 글은 답을 받은 뒤에야 제목이 될 수 있다 (withReplyTitle)
      const now = nowMs();
      const created: Conversation = {
        id: newId(),
        title: neutralTitle(now),
        titlePending: true,
        createdAt: now,
        updatedAt: now,
        messages: [userMessage],
      };
      conversationId = created.id;
      mutate((list) => [created, ...list].slice(0, MAX_CONVERSATIONS));
      setCurrentId(created.id);
    } else {
      append(conversationId, userMessage);
    }
    const id = conversationId;
    setPendingIds((prev) => [...prev, id]);

    // 2. 답변을 받아 '질문했던 그 대화'에 붙인다 (기다리는 사이 다른 대화를 열어도 섞이지 않는다)
    // 바로 앞 질문도 연결 실패였으면 이어서 센다 ("깨어나는 중" → "거의 다 깨어났어요" → "연결이 잘 안 돼요")
    const lastReply = messages.findLast((m) => m.role === "assistant");
    const failedBefore = lastReply?.isError && lastReply.errorKind === "waking" ? (lastReply.failCount ?? 1) : 0;
    const reply = await buildReply(question, context, failedBefore, (step) =>
      setProgressById((prev) => ({
        ...prev,
        [id]: { ...step, at: Date.now() },
      })),
    );
    // 새로고침으로 요청이 끊겨 실패한 것이면 저장하지 않는다. 질문만 남고, 다시 열면 "답을 받지 못했어요" 안내가 보인다
    // (저장하면 "꾸로록이 깨어나는 중이에요"라는 맞지 않는 안내가 대화에 남는다)
    if (reply.isError && leaving.current) return;
    append(id, reply);
    if (!reply.isError) setFreshReplyId(reply.id);
    setPendingIds((prev) => prev.filter((p) => p !== id));
    setProgressById((prev) => {
      const rest = { ...prev };
      delete rest[id];
      return rest;
    });
  }

  // 답변 하나의 평가 상태를 고친다 (어느 대화에 있든 찾아서. 대화 순서는 바꾸지 않는다)
  function patchMessage(messageId: string, changes: Partial<AssistantMessage>) {
    mutate((list) =>
      list.map((c) =>
        c.messages.some((m) => m.id === messageId)
          ? { ...c, messages: c.messages.map((m) => (m.id === messageId && m.role === "assistant" ? { ...m, ...changes } : m)) }
          : c,
      ),
    );
  }

  // 답변 평가 (좋아요·싫어요). 누르는 즉시 화면에 표시하고 backend 에 보낸다.
  // - 한 번 누른 평가는 바꿀 수 없다. 싫어요를 누른 뒤 이유를 고르면 이유만 덧붙여 한 번 더 보낸다
  // - 저장에 실패해도 대화는 그대로 이어진다 (버튼 자리에 짧은 안내만 남긴다)
  async function rate(messageId: string, rating: FeedbackRating, reason?: FeedbackReason) {
    const target = messages.find((m) => m.id === messageId);
    if (!target || target.role !== "assistant" || !target.logId) return;
    const addingReason = target.rating === "down" && rating === "down" && Boolean(reason);
    if (target.rating && !addingReason) return; // 이미 평가한 답변
    patchMessage(messageId, { rating, ratingReason: reason ?? null });
    try {
      await sendFeedback(target.logId, rating, reason);
    } catch {
      // 이유만 덧붙이다 실패한 경우에는 싫어요가 이미 저장돼 있으므로 알리지 않는다
      if (!addingReason) patchMessage(messageId, { ratingFailed: true });
    }
  }

  // 새 채팅: 지금 대화는 기록에 남겨 두고 빈 화면으로
  function startNew() {
    setCurrentId(null);
  }

  // 로고를 눌렀을 때: 메인(첫) 화면으로. 새 채팅과 같고, 열려 있던 사용 가이드 등 메인 화면 상태도 처음으로 되돌린다
  // (homeVersion 이 바뀌면 메인 화면이 가이드를 새로 그려서 닫힌 상태가 된다)
  const [homeVersion, setHomeVersion] = useState(0);
  function goHome() {
    setCurrentId(null);
    setHomeVersion((v) => v + 1);
  }

  // 최근 대화 하나 열기
  function open(conversationId: string) {
    setCurrentId(conversationId);
  }

  // 대화 하나 지우기 (지금 보던 대화면 새 채팅 화면으로)
  function remove(conversationId: string) {
    mutate((list) => list.filter((c) => c.id !== conversationId));
    if (conversationId === currentId) setCurrentId(null);
  }

  return {
    conversations,
    currentId,
    messages,
    loading,
    progress,
    freshReplyId,
    ask,
    rate,
    startNew,
    goHome,
    homeVersion,
    open,
    remove,
  };
}

type ChatState = ReturnType<typeof useChatState>;

const ChatContext = createContext<ChatState | null>(null);

export function ChatProvider({ children }: { children: React.ReactNode }) {
  const chat = useChatState();
  return createElement(ChatContext.Provider, { value: chat }, children);
}

export function useChat(): ChatState {
  const chat = useContext(ChatContext);
  if (!chat) throw new Error("useChat 은 <ChatProvider> 안에서만 쓸 수 있어요.");
  return chat;
}

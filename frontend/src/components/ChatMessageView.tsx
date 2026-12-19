// 채팅 메시지 하나를 그린다. (와이어프레임 02-1, 02-2)
// - 학생 질문: 오른쪽 정렬, 진한 스카이(sky-strong) 말풍선
// - 꾸로록 답변은 세 가지 모양 중 하나로 그린다:
//     1) 선배 이야기(structured 에 카드가 있음) → 선배별 카드 (AnswerCards). 출처는 카드 안에만
//     2) 꾸로록 자신에 대한 설명(aboutAspect 가 있음) → 설명 블록 + "꾸로록이 직접 알려드리는 내용이에요."
//     3) 그 외 → 글(문단) + 아래에 '출처 · …' 링크 (누르면 오른쪽에 출처 패널이 열린다)
//   예시 질문(followUps)이 있으면 답변 아래에 버튼으로 그린다.
// - 근거가 부족하면(hasEnoughEvidence=false) 안내 문구와 함께 이 경험을 가진 선배(멘토)를 보여준다.
// - 선배 이야기로 답했거나 근거가 부족했던 답변 맨 아래에는 작은 좋아요·싫어요 버튼이 붙는다 (AnswerFeedback).
import Link from "next/link";
import type { FeedbackRating, FeedbackReason, Mentor, MentorRecommendation, Source } from "@/lib/api";
import type { AssistantMessage, ChatMessage } from "@/lib/types";
import { NO_REPLY_MESSAGE } from "@/lib/useChat";
import AnswerCards, { SourceLinks, formatSourceDate, revealCount } from "./AnswerCards";
import { reveal } from "@/lib/reveal";
import AnswerFeedback from "./AnswerFeedback";
import { MiniKkuro } from "./Kkuro";
import { ChevronRightIcon } from "./icons";
import MentorCard from "./MentorCard";
import { pickMentorFaces } from "@/lib/avatar";

type Props = {
  message: ChatMessage;
  onOpenSource: (source: Source) => void; // 출처 링크를 눌렀을 때
  // 멘토의 메일 버튼을 눌렀을 때 (메일 내용 칸은 비어 있는 채로 열린다). order·face: 그 카드의 순번과 꾸라미 얼굴 번호 (메일 창에 카드와 같은 아바타를 보여 준다)
  onContact: (mentor: Mentor, order: number, face: number) => void;
  isLatest?: boolean; // 가장 최근 메시지인지 (방금 도착한 답변에는 '찾았다!' 꾸로록이 빼꼼 나온다)
  fresh?: boolean; // 이 화면에서 방금 받은 답변인지. 참이면 덩어리별로 차례차례 나타난다 (lib/reveal.ts)
  onAsk?: (question: string) => void; // 예시 질문 버튼을 눌렀을 때 (그 질문을 바로 보낸다)
  askDisabled?: boolean; // 답변을 기다리는 동안에는 예시 질문 버튼을 누를 수 없다
  onRate?: (messageId: string, rating: FeedbackRating, reason?: FeedbackReason) => void; // 좋아요·싫어요를 눌렀을 때
};

// 꾸로록 자신에 대한 설명(왜·누가 만들었는지 등) 아래에 붙이는 안내. 선배 글이 아니라 꾸로록이 하는 말이라는 표시다.
const ABOUT_NOTICE = "꾸로록이 직접 알려드리는 내용이에요.";

// 문단 안에 강조할 문장이 있으면 그 문장만 굵게 그린다. (backend 가 '어느 문장인지'를 emphasis 로 알려 준다)
function withEmphasis(paragraph: string, emphasis: string | null | undefined) {
  if (!emphasis) return paragraph;
  const at = paragraph.indexOf(emphasis);
  if (at < 0) return paragraph;
  return (
    <>
      {paragraph.slice(0, at)}
      <strong className="font-bold">{emphasis}</strong>
      {paragraph.slice(at + emphasis.length)}
    </>
  );
}

// 설명 블록에 그릴 문단만 고른다.
// backend 의 answer 글에는 (본문) + (예시 질문 문단) + (안내 한 줄)이 함께 들어 있다.
// 예시 질문은 버튼으로, 안내는 블록 아래 작은 글씨로 따로 그리므로 글에서는 뺀다 (같은 내용이 두 번 나오지 않게).
function aboutParagraphs(content: string, followUps: string[]) {
  return content.split(/\n\s*\n/).filter((paragraph) => {
    if (paragraph.trim() === ABOUT_NOTICE) return false;
    if (followUps.length > 0 && followUps.every((q) => paragraph.includes(q))) return false;
    return true;
  });
}

// 출처 링크 문구. (카드형 답변은 카드 안에 출처가 있어서 이 문구를 쓰지 않는다)
// - 제목이 있으면(L3): "출처 · 2024년 7월 · 「글 제목」 · 새벽"
// - 제목이 없으면(익명): "출처 · 2024년 7월 글 · 졸업생 (익명)"
// - 날짜도 없으면(demo): "출처 · 졸업생 A (demo) · demo-1"
export function sourceLabel(source: Source) {
  const when = source.date ? formatSourceDate(source.date) : null;
  if (source.title) return ["출처", when, `「${source.title}」`, source.alumni].filter(Boolean).join(" · ");
  if (when) return `출처 · ${when} 글 · ${source.alumni}`;
  return `출처 · ${source.alumni} · ${source.interview_id}`;
}

// 멘토 찾아보기(/mentors)로 가는 글자 링크. 멘토 카드 아래, 또는 보여 줄 멘토 카드가 없을 때 쓴다.
function MentorListLink({ label }: { label: string }) {
  return (
    <p className="mt-1 text-[15px] leading-[22px]">
      <Link
        href="/mentors"
        className="inline-flex items-center gap-[3px] font-bold text-c-blue underline-offset-4 hover:underline focus-visible:underline"
      >
        {label}
        <ChevronRightIcon className="size-[15px]" />
      </Link>
    </p>
  );
}

// 추천 멘토 카드 묶음 (최대 3명). 근거 부족일 때와, 학생이 멘토·프로필을 찾았을 때(showMentors) 쓴다.
// 디자인팀 확정안('C안 · 가로형 카드'): 멘토마다 가로로 긴 카드 하나, 카드 3개를 세로로 쌓는다 (카드 사이 10px).
function MentorGrid({ mentors, onContact }: { mentors: MentorRecommendation[]; onContact: Props["onContact"] }) {
  if (mentors.length === 0) return null;
  // 꾸라미 얼굴 7가지를 멘토마다 다르게: 멘토마다 정해진 얼굴을 쓰되, 같은 화면의 카드끼리는 겹치지 않게 고른다
  const faces = pickMentorFaces(mentors.map((rec) => rec.mentor));
  return (
    <div className="mt-2 flex flex-col gap-2.5">
      {mentors.map((rec, i) => (
        <MentorCard key={rec.mentor.id} mentor={rec.mentor} reason={rec.reason} onContact={onContact} order={i + 1} face={faces[i]} />
      ))}
    </div>
  );
}

// 예전에 저장된 실패 안내에는 개발자용 문장("backend 서버가 켜져 있는지…")이 들어 있다. 학생 화면에는 지금 문구로 바꿔 보여 준다
function errorText(message: AssistantMessage) {
  return !message.errorKind && message.content.includes("backend") ? NO_REPLY_MESSAGE : message.content;
}

export default function ChatMessageView({
  message,
  onOpenSource,
  onContact,
  isLatest = false,
  fresh = false,
  onAsk,
  askDisabled = false,
  onRate,
}: Props) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end motion-safe:animate-rise-in">
        <p className="max-w-[85%] rounded-[20px] bg-sky-strong px-5 py-3 text-[15px] leading-[26px] whitespace-pre-wrap text-ink">
          {message.content}
        </p>
      </div>
    );
  }

  if (message.isError) {
    return (
      <p role="alert" className="motion-safe:animate-rise-in border-l-4 border-danger py-1 pl-4 text-[15px] leading-[26px] text-ink">
        {errorText(message)}
      </p>
    );
  }

  // 답변 맨 아래의 좋아요·싫어요. 보여 줄 답변인지는 AnswerFeedback 이 스스로 판단한다 (아니면 아무것도 그리지 않는다)
  // (방금 받은 답변이면 답변 글이 다 나타난 뒤 나타나도록 아래에서 appear 를 정한다)
  const feedbackView = (appear?: ReturnType<typeof reveal>) =>
    onRate && (
      <AnswerFeedback
        message={message}
        onRate={(rating, reason) => onRate(message.id, rating, reason)}
        appear={appear}
      />
    );

  // 근거 부족: 지어내지 않고, 선배에게 직접 묻도록 안내한다.
  // 서버 쪽 문제(temporaryError)로 답하지 못한 경우는 "자료가 없다"고 하지 않는다. 자료는 있는데 잠깐 못 찾은 것이다.
  if (!message.hasEnoughEvidence) {
    return (
      <div className="flex flex-col gap-3.5 text-[15px] leading-[26px] text-ink motion-safe:animate-rise-in">
        <p>
          <span className="bg-[linear-gradient(transparent_55%,var(--color-butter)_55%)] font-bold">
            {message.temporaryError
              ? "답을 만드는 중에 잠깐 문제가 생겼어요."
              : message.noMore
                ? "지금 찾을 수 있는 선배 이야기는 여기까지예요."
                : "지금 자료만으로는 답하기 어려워요."}
          </span>
        </p>
        {message.temporaryError ? (
          <p>
            잠시 후 같은 질문을 다시 보내 주세요. 기다리는 동안 비슷한 경험을 가진 선배에게 직접 물어볼 수도 있어요. 첫
            연락은 꾸로록이 대신 전달해요.
          </p>
        ) : (
          <p>
            {message.noMore ? "더 궁금한 점은 비슷한 경험을 가진" : "이 경험을 가진"} 선배에게 직접 물어볼 수 있어요. 첫
            연락은 꾸로록이 대신 전달해요.
          </p>
        )}
        <MentorGrid mentors={message.mentors} onContact={onContact} />
        {/* "여기까지예요"인데 앞 답변의 선배와 닮은 멘토가 없을 때: 아무 멘토나 대신 보여 주지 않고 멘토 리스트로 안내한다 */}
        {message.noMore && message.mentors.length === 0 && <MentorListLink label="멘토 리스트에서 찾아보기" />}
        {feedbackView()}
      </div>
    );
  }

  // 답변을 어떤 모양으로 그릴지 고른다. 아래 3) 문단 표시는 지우면 안 된다:
  // 근거 부족·위기 안내·무관한 질문은 structured 가 없고, 예전 backend 는 structured 를 아예 보내지 않는다.
  // 정리형 답변(summary, 방법·팁 질문)도 같은 컴포넌트가 그린다
  const cards =
    message.structured && (message.structured.cards.length > 0 || (message.structured.summary?.length ?? 0) > 0)
      ? message.structured
      : null;
  const isAbout = Boolean(message.aboutAspect);
  const followUps = message.followUps ?? [];
  // 덩어리별로 나타나기 (방금 받은 답변만): 답변 글의 덩어리가 다 나온 뒤(tail) 멘토 카드·예시 질문·출처·평가 버튼이 나온다
  const aboutTexts = isAbout ? aboutParagraphs(message.content, followUps) : [];
  const plainTexts = !cards && !isAbout ? message.content.split(/\n\s*\n/) : [];
  const tail = cards ? revealCount(cards) : isAbout ? aboutTexts.length + 1 : plainTexts.length;
  const after = reveal(fresh, tail);

  return (
    <div className="flex flex-col gap-3.5 text-[15px] leading-[26px] text-ink motion-safe:animate-rise-in">
      {/* 방금 도착한 답변: 꾸로록이 눈을 반짝이며 빼꼼 (지난 답변은 기본 표정) */}
      <div className="flex items-end gap-2">
        <MiniKkuro mood={isLatest ? "found" : "default"} className="w-[72px] motion-safe:animate-pop-in" />
      </div>
      {/* 1) 카드형 답변: 선배별 카드로 그린다. 출처는 카드 안에만 있으므로 아래 출처 목록은 그리지 않는다 */}
      {/* 감정이 담긴 진로 고민이면 카드 위에 한 줄로 먼저 받아 준다 ("막막한 게 당연해요. …") */}
      {cards && message.preface && <p>{message.preface}</p>}
      {cards && <AnswerCards answer={cards} onOpenSource={onOpenSource} sources={message.sources} fresh={fresh} />}

      {/* 2) 꾸로록 자신에 대한 설명: 다른 답변처럼 바탕 없이 글로 그린다 (흰 상자를 두지 않는다. 노트 줄 바탕을 가린다).
             선배 글이 아니라서 출처 대신 작은 안내 한 줄을 붙인다 */}
      {!cards && isAbout && (
        <>
          {aboutTexts.map((paragraph, i) => (
            <p key={i} className={`whitespace-pre-wrap ${reveal(fresh, i).className}`} style={reveal(fresh, i).style}>
              {withEmphasis(paragraph, message.emphasis)}
            </p>
          ))}
          <p
            className={`text-xs leading-5 text-muted ${reveal(fresh, aboutTexts.length).className}`}
            style={reveal(fresh, aboutTexts.length).style}
          >
            {ABOUT_NOTICE}
          </p>
        </>
      )}

      {/* 3) 그 외(근거 부족이 아닌 안내 문구·demo·예전 backend): 빈 줄로 나뉜 덩어리마다 문단 하나 (문단 사이 14px) */}
      {plainTexts.map((paragraph, i) => (
        <p key={i} className={`whitespace-pre-wrap ${reveal(fresh, i).className}`} style={reveal(fresh, i).style}>
          {paragraph}
        </p>
      ))}

      {/* 학생이 멘토·프로필·연락할 선배를 찾았을 때: 인터뷰 글 대신 멘토 카드를 보여 준다 */}
      {message.showMentors && (
        <div className={`flex flex-col gap-3.5 ${after.className}`} style={after.style}>
          {/* 선배 이야기 답변 아래에 붙는 경우(물은 주제를 직접 다룬 글이 적을 때): 멘토에게 직접 물어볼 수 있다고 알린다 */}
          {cards && <p>이 주제는 비슷한 경험을 가진 선배에게 직접 물어볼 수도 있어요. 첫 연락은 꾸로록이 대신 전해요.</p>}
          {/* 학생이 답변 속 선배를 가리켰을 때: 그 선배의 글 (누르면 원문이 열린다). 카드 답변은 출처가 이미 위에 있다 */}
          {!cards && <SourceLinks sources={message.sources} onOpenSource={onOpenSource} />}
          {message.mentors.length === 0 && <p>지금은 연락할 수 있는 멘토를 찾지 못했어요.</p>}
          <MentorGrid mentors={message.mentors} onContact={onContact} />
          <MentorListLink label="멘토 리스트에서 더 찾아보기" />
        </div>
      )}

      {/* 다음에 물어볼 예시 질문: 누르면 그 질문을 바로 보낸다 */}
      {followUps.length > 0 && onAsk && (
        <ul className={`flex flex-wrap gap-[9px] ${after.className}`} style={after.style}>
          {followUps.map((question) => (
            <li key={question} className="max-w-full">
              <button
                type="button"
                onClick={() => onAsk(question)}
                disabled={askDisabled}
                className="inline-flex max-w-full min-h-10 items-center rounded-full border-[1.5px] border-c-blue bg-surface px-4 py-1.5 text-left text-sm leading-6 font-bold text-c-blue hover:bg-sky focus-visible:bg-sky disabled:cursor-not-allowed disabled:opacity-50"
              >
                {question}
              </button>
            </li>
          ))}
        </ul>
      )}

      {!cards && !isAbout && !message.showMentors && message.sources.length > 0 && (
        <ul className={`flex flex-col gap-1 ${after.className}`} style={after.style}>
          {message.sources.map((source) => (
            <li key={source.interview_id} className="flex flex-col items-start">
              {source.excerpt || source.url ? (
                <button
                  type="button"
                  onClick={() => onOpenSource(source)}
                  className="py-1.5 text-left text-brand underline-offset-4 hover:underline focus-visible:underline sm:py-0"
                >
                  {sourceLabel(source)}
                </button>
              ) : (
                // 원문을 보여 주지 않는 글(L1): 패널에 보여 줄 게 없어서 눌리지 않는 글자로만
                <span className="py-1.5 text-left text-muted sm:py-0">{sourceLabel(source)}</span>
              )}
              {/* 원문 주소는 공개 등급 L3 글에만 온다 (익명 글은 링크가 없다) */}
              {source.url && (
                <a
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sm break-all text-brand underline underline-offset-4"
                >
                  원문 보기: {source.url}
                </a>
              )}
            </li>
          ))}
        </ul>
      )}

      {feedbackView(after)}
    </div>
  );
}

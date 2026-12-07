// 멘토 추천 카드 하나 (디자인팀 확정안 'C안 · 가로형 카드'). 채팅에서 멘토를 추천할 때 쓴다.
// 가로로 긴 흰 카드: 왼쪽 꾸라미 아바타(56px) → 글(이름 + 소개 한 줄 / 추천 이유 한 줄) → 오른쪽 끝 '메일 보내기' 버튼.
// 카드 3개는 세로로 쌓인다 (ChatMessageView 의 MentorGrid). 휴대폰처럼 좁으면 버튼이 글 아래로 내려간다.
// 태그 칩은 '이번 질문과 실제로 맞은 경험 태그'(matchedTags, backend 가 고름)만 이름 줄 아래에 둔다 (최대 2개).
//   멘토의 태그를 질문과 상관없이 보여 주면 "재수 질문에 #개발"처럼 엉뚱해 보여서 바꿨다 (2026-12-07 팀 피드백).
//   맞는 멘토가 없어 대신 보여 줄 때는 빈 목록이라 칩이 없다. 멘토 찾아보기 봉투의 태그는 그대로다.
// - reason: backend 가 준 추천 이유. '{경험}이 있어서 추천해요.' 로 바꿔 보여 준다 (아래 reasonParts)
// - order: 1부터 센 카드 순번. 아바타 원 색을 순서대로 돌려 쓰는 데 쓴다
// - face: 꾸라미 얼굴 번호(1~7). 멘토마다 다르게 정해서 넘긴다 (lib/avatar.ts pickMentorFaces). 없으면 order 를 쓴다
// 연락이 불가능한 멘토(available=false)는 메일 버튼이 흐리게 보이고 누를 수 없다.
import type { Mentor } from "@/lib/api";
import { kkuramiSrc } from "@/lib/avatar";
import { MailIcon } from "./icons";
import { mentorStatusLine } from "@/lib/mentor";

type Props = {
  mentor: Mentor;
  onContact: (mentor: Mentor, order: number, face: number) => void; // 메일 버튼을 눌렀을 때 (부모가 메일 작성 창을 연다. order·face 는 창에 같은 아바타를 보여 주려고 넘긴다)
  reason?: string;
  matchedTags?: string[];
  order?: number;
  face?: number;
};

// 추천 이유를 "{경험}이 있어서 추천해요." 모양으로 나눈다. {경험} 부분만 굵게 + 형광펜으로 그린다.
// backend 가 주는 이유는 세 가지 모양이다 (backend/app/services/mentors.py). 문구는 backend 를 바꾸지 않고 화면에서만 다듬는다.
//   "질문 속 '창업' 관련 경험이 있어요 (#창업)" → [질문 속 '창업' 관련 경험] 이 있어서 추천해요.
//   "찾는 길과 닮은 경험이 있어요 (#취업)"      → [찾는 길과 닮은 경험] 이 있어서 추천해요.
//   "딱 맞는 경험을 적어 둔 선배는 아직 없지만, …" → 모양이 달라 그대로 (맞는 멘토가 없어 대신 보여 줄 때)
// 끝의 "(#취업)" 같은 태그는 뺀다. 모르는 모양이면 강조 없이 그대로 보여 준다 (experience 가 null).
function reasonParts(reason: string): { experience: string | null; rest: string } {
  const text = reason.replace(/\s*\(#[^)]*\)\s*$/, "").trim();
  const match = /^(.+?경험)(?:이 있어요|을 가진 선배예요)/.exec(text);
  if (!match) return { experience: null, rest: text };
  return { experience: match[1], rest: "이 있어서 추천해요." };
}

// 멘토 아바타 (C안). 파스텔 원 안에 꾸라미 얼굴(원의 78% 크기)을 가운데 둔다. 사람 일러스트는 쓰지 않는다.
// 추천 카드와 메일 쓰기 창 머리는 56px(md). 72px(lg)는 지금 쓰는 곳이 없다.
// order: 원 색(분홍 → 하늘 → 민트)을 고르는 순번. face: 꾸라미 얼굴 번호(1~7, 없으면 order).
//   추천 카드는 원 색은 카드 순서, 얼굴은 멘토마다 다르게(pickMentorFaces). 멘토 찾아보기에서 연 메일 창은 멘토 고유 번호(mentorFaceOrder).
// 이름이 바로 곁에 있으니 화면 읽기 프로그램에는 읽히지 않게 한다 (alt="", aria-hidden).
const MENTOR_CIRCLE = ["bg-pastel-pink", "bg-pastel-sky", "bg-pastel-mint"];

export function KkuramiPhoto({ order, face: faceOrder = order, size = "lg" }: { order: number; face?: number; size?: "lg" | "md" }) {
  const circle = MENTOR_CIRCLE[(Math.max(1, order) - 1) % MENTOR_CIRCLE.length];
  const face = size === "lg" ? 56 : 44; // 원 지름의 78%
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center rounded-full ${size === "lg" ? "size-[72px]" : "size-14"} ${circle}`}
    >
      {/* 작은 SVG 파일이라 next/image 의 최적화가 필요 없다 → 일반 img 를 쓴다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={kkuramiSrc(faceOrder)} alt="" aria-hidden="true" width={face} height={face} className={size === "lg" ? "size-[56px]" : "size-11"} />
    </span>
  );
}

export default function MentorCard({ mentor, onContact, reason, matchedTags = [], order = 1, face = order }: Props) {
  const why = reason ? reasonParts(reason) : null;

  return (
    // 카드 하나: 흰 바탕 + 2px 남색 테두리 + 모서리 14px, 안쪽 여백 위아래 16px·좌우 20px. 아바타·글·버튼을 세로 가운데로 맞춘다
    <article className="flex w-full items-center gap-3.5 rounded-[14px] border-2 border-c-card-line bg-surface px-5 py-4">
      <KkuramiPhoto order={order} face={face} size="md" />
      {/* 글 + 버튼. 넓은 화면은 한 줄(버튼이 오른쪽 끝), 휴대폰(sm 미만)은 버튼이 글 아래로 내려간다 */}
      <div className="flex min-w-0 flex-1 flex-col items-start gap-2.5 sm:flex-row sm:items-center sm:justify-between sm:gap-3.5">
        {/* break-keep: 낱말 중간에서 줄이 바뀌지 않게 (word-break: keep-all) */}
        <div className="min-w-0 break-keep">
          {/* 첫 줄: 이름(굵게, 파랑) + 소개 한 줄 */}
          <h3 className="flex flex-wrap items-baseline gap-x-2 leading-[26px]">
            <span className="text-[19px] font-black text-c-blue">{mentor.name}</span>
            <span className="text-[15px] font-normal text-c-card-body">{mentorStatusLine(mentor)}</span>
          </h3>
          {/* 이번 질문과 맞은 경험 태그 (있을 때만). 화면 읽기 프로그램에는 "맞은 경험" 목록으로 읽힌다 */}
          {matchedTags.length > 0 && (
            <ul aria-label="질문과 맞은 경험" className="mt-1.5 flex flex-wrap gap-1.5">
              {matchedTags.map((tag) => (
                <li key={tag} className="rounded-full border border-c-chip-line px-2.5 py-0.5 text-xs leading-5 font-medium text-c-blue">
                  #{tag}
                </li>
              ))}
            </ul>
          )}
          {/* 둘째 줄: "{경험}이 있어서 추천해요." 경험 부분만 굵게 + 답변 제목과 같은 형광펜(글자 아래쪽 절반) */}
          {why && (
            <p className="mt-1 text-sm leading-5 text-c-card-body">
              {why.experience && (
                <strong className="box-decoration-clone bg-[linear-gradient(transparent_50%,var(--color-c-highlight)_50%,var(--color-c-highlight)_90%,transparent_90%)] -mx-[3px] px-[3px] font-bold text-c-navy">
                  {why.experience}
                </strong>
              )}
              {why.rest}
            </p>
          )}
        </div>
        {/* '메일 보내기': 흰 알약 버튼 + 1.5px 파란 테두리. 누르면 부모가 메일 쓰기 창을 연다 */}
        <button
          type="button"
          onClick={() => onContact(mentor, order, face)}
          disabled={!mentor.available}
          aria-label={mentor.available ? `${mentor.name}에게 메일 보내기` : `${mentor.name}은(는) 지금 연락을 받지 않아요`}
          title={mentor.available ? "메일 보내기" : "지금은 연락을 받지 않아요"}
          // 휴대폰에서 손가락으로 누르기 쉽게 높이 44px, 넓은 화면에서는 40px
          className="inline-flex h-11 shrink-0 items-center justify-center gap-[7px] rounded-full border-[1.5px] border-c-blue bg-surface px-[18px] text-sm font-bold whitespace-nowrap text-c-blue hover:bg-sky focus-visible:bg-sky disabled:pointer-events-none disabled:opacity-30 sm:h-10"
        >
          <MailIcon className="size-[15px]" />
          메일 보내기
        </button>
      </div>
    </article>
  );
}

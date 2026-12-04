// 멘토 추천 카드 하나 (디자인팀 확정안 C안). 채팅에서 멘토를 추천할 때 쓴다.
// 멘토마다 따로 된 흰 카드 하나: 꾸라미 아바타 / 이름 / 소개 한 줄 / 키워드 pill / 추천 이유 / '메일 보내기' 버튼.
// (예전에는 큰 테두리 상자 하나에 멘토 3명이 함께 들어 있었다 → ChatMessageView 의 MentorGrid 가 카드 3개로 나눈다)
// - reason: 추천 이유 한 줄 (채팅 추천에서만 넘긴다)
// - order: 1부터 센 카드 순번. 아바타 원 색과 꾸라미 얼굴을 순서대로 돌려 쓰는 데 쓴다
// 연락이 불가능한 멘토(available=false)는 메일 버튼이 흐리게 보이고 누를 수 없다.
import type { Mentor } from "@/lib/api";
import { kkuramiSrc } from "@/lib/avatar";
import { MailIcon } from "./icons";
import { mentorInterviewNote, mentorStatusLine } from "@/lib/mentor";

type Props = {
  mentor: Mentor;
  onContact: (mentor: Mentor, order: number) => void; // 메일 버튼을 눌렀을 때 (부모가 메일 작성 창을 연다. order 는 창에 같은 얼굴을 보여 주려고 넘긴다)
  reason?: string;
  order?: number;
};

// 진로 경로 → 짧은 키워드. 예: "대학 진학" → "#대학"
function toKeyword(path: string) {
  return `#${path.replace(/\s*진학$/, "")}`;
}

// 멘토 아바타 (C안). 파스텔 원 안에 꾸라미 얼굴(원의 78% 크기)을 가운데 둔다. 사람 일러스트는 쓰지 않는다.
// 추천 카드는 지름 72px(lg), 메일 쓰기 창 머리는 56px(md).
// order: 원 색(분홍 → 하늘 → 민트)과 얼굴(kkuramiSrc)을 고르는 순번.
//   추천 카드는 카드 순서(한 화면에서 겹치지 않게), 멘토 찾아보기에서 연 메일 창은 멘토 고유 순번(mentorFaceOrder)을 넘긴다.
// 이름이 바로 곁에 있으니 화면 읽기 프로그램에는 읽히지 않게 한다 (alt="", aria-hidden).
const MENTOR_CIRCLE = ["bg-pastel-pink", "bg-pastel-sky", "bg-pastel-mint"];

export function KkuramiPhoto({ order, size = "lg" }: { order: number; size?: "lg" | "md" }) {
  const circle = MENTOR_CIRCLE[(Math.max(1, order) - 1) % MENTOR_CIRCLE.length];
  const face = size === "lg" ? 56 : 44; // 원 지름의 78%
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center rounded-full ${size === "lg" ? "size-[72px]" : "size-14"} ${circle}`}
    >
      {/* 작은 SVG 파일이라 next/image 의 최적화가 필요 없다 → 일반 img 를 쓴다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={kkuramiSrc(order)} alt="" aria-hidden="true" width={face} height={face} className={size === "lg" ? "size-[56px]" : "size-11"} />
    </span>
  );
}

export default function MentorCard({ mentor, onContact, reason, order = 1 }: Props) {
  const keywords = mentor.career_paths.slice(0, 3).map(toKeyword);
  const interviewNote = mentorInterviewNote(mentor);

  return (
    // 카드 하나: 흰 바탕 + 2px 남색 테두리 + 모서리 14px, 안쪽 여백 위아래 24px·좌우 16px, 가운데 정렬
    <article className="flex w-full flex-col items-center gap-3 rounded-[14px] border-2 border-c-card-line bg-surface px-4 py-6 text-center">
      <KkuramiPhoto order={order} />
      <div className="flex w-full flex-col items-center gap-1.5">
        <h3 className="text-base font-black text-c-blue sm:text-lg">{mentor.name}</h3>
        <p className="text-[13px] leading-snug font-normal text-c-card-body sm:text-sm">
          {mentorStatusLine(mentor)}
          {/* 인터뷰한 해는 근황 아래 작은 글씨로 (근황 한 줄이 끝까지 보이게) */}
          {interviewNote && <span className="block pt-0.5 text-[11px] text-c-gray sm:text-xs">{interviewNote}</span>}
        </p>
        {keywords.length > 0 && (
          <ul className="flex flex-wrap justify-center gap-1.5 pt-1 sm:gap-2">
            {keywords.map((keyword) => (
              <li key={keyword} className="rounded-3xl bg-butter px-2.5 py-1 text-xs font-medium text-ink sm:px-3 sm:py-[5px] sm:text-[13px]">
                {keyword}
              </li>
            ))}
          </ul>
        )}
        {reason && <p className="pt-1 text-[13px] leading-relaxed text-c-gray">{reason}</p>}
      </div>
      {/* '메일 보내기': 흰 알약 버튼 + 1.5px 파란 테두리. 누르면 부모가 메일 쓰기 창을 연다 */}
      <button
        type="button"
        onClick={() => onContact(mentor, order)}
        disabled={!mentor.available}
        aria-label={mentor.available ? `${mentor.name}에게 메일 보내기` : `${mentor.name}은(는) 지금 연락을 받지 않아요`}
        title={mentor.available ? "메일 보내기" : "지금은 연락을 받지 않아요"}
        // 휴대폰에서 손가락으로 누르기 쉽게 높이 44px, 넓은 화면에서는 40px
        className="mt-auto inline-flex h-11 items-center justify-center gap-1.5 rounded-full border-[1.5px] border-c-blue bg-surface px-4 text-sm font-bold text-c-blue hover:bg-sky focus-visible:bg-sky disabled:pointer-events-none disabled:opacity-30 sm:h-10"
      >
        <MailIcon className="size-[18px]" />
        메일 보내기
      </button>
    </article>
  );
}

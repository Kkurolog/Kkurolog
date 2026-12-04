// 멘토 추천 카드 하나 (디자인팀 확정안 C안). 채팅에서 멘토를 추천할 때 쓴다.
// 멘토마다 따로 된 흰 카드 하나: 꾸라미 아바타 / 이름 / 소개 한 줄 / 키워드 pill / 추천 이유 / '메일 보내기' 버튼.
// (예전에는 큰 테두리 상자 하나에 멘토 3명이 함께 들어 있었다 → ChatMessageView 의 MentorGrid 가 카드 3개로 나눈다)
// - reason: 추천 이유 한 줄 (채팅 추천에서만 넘긴다)
// - order: 1부터 센 카드 순번. 아바타 원 색과 꾸라미 얼굴을 순서대로 돌려 쓰는 데 쓴다
// 연락이 불가능한 멘토(available=false)는 메일 버튼이 흐리게 보이고 누를 수 없다.
import type { Mentor } from "@/lib/api";
import { avatarSrc, kkuramiSrc } from "@/lib/avatar";
import { MailIcon } from "./icons";
import { mentorInterviewNote, mentorStatusLine } from "@/lib/mentor";

type Props = {
  mentor: Mentor;
  onContact: (mentor: Mentor) => void; // 메일 버튼을 눌렀을 때 (부모가 메일 작성 창을 연다)
  reason?: string;
  order?: number;
};

// 진로 경로 → 짧은 키워드. 예: "대학 진학" → "#대학"
function toKeyword(path: string) {
  return `#${path.replace(/\s*진학$/, "")}`;
}

// 멘토 아바타 (예전 모양: 사람 일러스트). 지금은 메일 쓰기 창(ContactModal)에서만 쓴다.
// avatarId("avatar-1"~"avatar-7")에 맞는 그림(public/avatars)을 보여주고, 번호를 모르면 이름 첫 글자를 보여준다.
export function MentorPhoto({ name, avatarId, size = "lg" }: { name: string; avatarId?: string | null; size?: "lg" | "md" }) {
  const src = avatarSrc(avatarId);
  const box = size === "lg" ? "size-[72px]" : "size-14";
  if (src) {
    // 작은 SVG 파일이라 next/image 의 최적화가 필요 없다 → 일반 img 를 쓴다
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={src} alt="" aria-hidden="true" width={72} height={72} className={`${box} shrink-0 rounded-full`} />;
  }
  return (
    <span
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center rounded-full border-2 border-brand bg-sky font-display text-brand ${box} ${
        size === "lg" ? "text-[28px]" : "text-2xl"
      }`}
    >
      {name.charAt(0)}
    </span>
  );
}

// 멘토 카드 아바타 (C안). 지름 72px 파스텔 원 안에 꾸라미 얼굴(원의 78% 크기)을 가운데 둔다.
// 원 색은 카드 순서대로 분홍 → 하늘 → 민트, 얼굴은 kkuramiSrc 가 순서대로 골라서 한 화면에서 겹치지 않는다.
// 이름이 바로 아래에 있으니 화면 읽기 프로그램에는 읽히지 않게 한다 (alt="", aria-hidden).
const MENTOR_CIRCLE = ["bg-pastel-pink", "bg-pastel-sky", "bg-pastel-mint"];

function KkuramiPhoto({ order }: { order: number }) {
  const circle = MENTOR_CIRCLE[(Math.max(1, order) - 1) % MENTOR_CIRCLE.length];
  return (
    <span
      aria-hidden="true"
      className={`flex size-[72px] shrink-0 items-center justify-center rounded-full ${circle}`}
    >
      {/* 작은 SVG 파일이라 next/image 의 최적화가 필요 없다 → 일반 img 를 쓴다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={kkuramiSrc(order)} alt="" aria-hidden="true" width={56} height={56} className="size-[56px]" />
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
        onClick={() => onContact(mentor)}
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

// 멘토 카드 하나. (와이어프레임 03-1 Mentor Card)
// 아바타 / 이름 + 메일 쓰기 버튼 / 한 줄 소개 / 키워드 pill 2~3개를 가운데 정렬로 쌓는다.
// 멘토 리스트 화면과, 채팅에서 근거가 부족할 때 추천 멘토로 함께 쓴다.
// - reason: 추천 이유 한 줄 (채팅 추천에서만 넘긴다)
// 연락이 불가능한 멘토(available=false)는 메일 버튼이 흐리게 보이고 누를 수 없다.
import type { Mentor } from "@/lib/api";
import { avatarSrc } from "@/lib/avatar";
import { MailIcon } from "./icons";
import { mentorInterviewNote, mentorStatusLine } from "@/lib/mentor";

type Props = {
  mentor: Mentor;
  onContact: (mentor: Mentor) => void; // 메일 버튼을 눌렀을 때 (부모가 메일 작성 창을 연다)
  reason?: string;
};

// 진로 경로 → 짧은 키워드. 예: "대학 진학" → "#대학"
function toKeyword(path: string) {
  return `#${path.replace(/\s*진학$/, "")}`;
}

// 멘토 아바타. avatarId("avatar-1"~"avatar-7")에 맞는 그림(public/avatars)을 보여준다.
// 답변 카드에 나온 같은 선배와 같은 그림이다 (번호는 backend 가 정한다).
// 번호를 모르면 예전처럼 이름 첫 글자를 동그라미 안에 보여준다.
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

export default function MentorCard({ mentor, onContact, reason }: Props) {
  const keywords = mentor.career_paths.slice(0, 3).map(toKeyword);
  const interviewNote = mentorInterviewNote(mentor);

  return (
    <article className="flex w-full flex-col items-center gap-3 text-center sm:gap-4">
      <MentorPhoto name={mentor.name} avatarId={mentor.avatar_id} />
      <div className="flex flex-col items-center gap-1.5">
        <div className="flex items-center gap-1 sm:gap-2">
          <h3 className="text-base font-bold text-ink sm:text-lg">{mentor.name}</h3>
          <button
            type="button"
            onClick={() => onContact(mentor)}
            disabled={!mentor.available}
            aria-label={mentor.available ? `${mentor.name}에게 메일 쓰기` : `${mentor.name}은(는) 지금 연락을 받지 않아요`}
            title={mentor.available ? "메일 쓰기" : "지금은 연락을 받지 않아요"}
            // 휴대폰에서는 손가락으로 누르기 쉽게 44px
            className="inline-flex size-11 shrink-0 items-center justify-center rounded-full border-[1.5px] border-brand text-brand hover:bg-brand hover:text-white disabled:pointer-events-none disabled:opacity-30 sm:size-8"
          >
            <MailIcon className="size-[18px]" />
          </button>
        </div>
        <p className="text-[13px] leading-snug text-body sm:text-sm">
          {mentorStatusLine(mentor)}
          {/* 인터뷰한 해는 근황 아래 작은 글씨로 (근황 한 줄이 끝까지 보이게) */}
          {interviewNote && <span className="block pt-0.5 text-[11px] text-muted sm:text-xs">{interviewNote}</span>}
        </p>
        {keywords.length > 0 && (
          <ul className="flex flex-wrap justify-center gap-1.5 pt-1 sm:gap-2 sm:pt-1.5">
            {keywords.map((keyword) => (
              <li key={keyword} className="rounded-3xl bg-butter px-2.5 py-1 text-xs font-medium text-ink sm:px-3 sm:py-[5px] sm:text-[13px]">
                {keyword}
              </li>
            ))}
          </ul>
        )}
        {reason && <p className="pt-1 text-[13px] leading-relaxed text-muted">{reason}</p>}
      </div>
    </article>
  );
}

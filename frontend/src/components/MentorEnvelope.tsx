// 멘토 봉투 하나. 멘토 찾아보기 화면에서 멘토 1명을 편지봉투로 보여준다. (Figma '멘토리스트 – 개발 전달 (A안 확정)')
// - 처음에는 편지지 위쪽의 이름 + 태그 2개만 보인다.
// - 마우스를 올리면(또는 Tab 으로 고르면·손가락으로 탭하면) 봉투가 살짝 기울고 편지지가 80px 올라오면서
//   경력 → 졸업 연도 → '메일 보내기' 버튼이 나타난다.
// 봉투 색(파랑·노랑)은 globals.css 의 .envelope-grid 가 순서에 따라 정해 준다 (--env-front / --env-flap / --env-back).
// 연락이 불가능한 멘토(available=false)는 버튼이 흐리게 보이고 누를 수 없다.
// - 마우스가 있는 PC: 봉투 아무 데나 눌러도 메일 쓰기 창이 열린다. 커서를 봉투 밖으로 옮기면 봉투가 닫힌다.
// - 태블릿·휴대폰(손가락): 한 번 탭하면 봉투가 열리고, '메일 보내기' 버튼을 눌러야 메일 쓰기 창이 열린다.
//   (태블릿은 화면이 PC처럼 넓어도 커서가 없으므로 손가락 기준으로 동작한다. 화면 크기가 아니라 누른 도구로 구분)
// - 편지지의 태그 2개는 멘토마다 자유롭게 적은 '경험 태그'(tags)의 앞 2개다. 보여주고 싶은 단어를 앞에 적는다.
//   (카테고리 필은 정해진 보기인 '진로 경로'(career_paths)로 거른다: mentors/page.tsx)
import { useRef } from "react";
import type { Mentor } from "@/lib/api";

type Props = {
  mentor: Mentor;
  onContact: (mentor: Mentor) => void; // '메일 보내기'를 눌렀을 때 (부모가 메일 작성 창을 연다)
};

// 움직임 공통: 0.25초 ease-out. '동작 줄이기'를 켠 사람에게는 움직이지 않고 바로 바뀐다.
const MOVE = "transition-transform duration-[250ms] ease-out motion-reduce:transition-none";

export default function MentorEnvelope({ mentor, onContact }: Props) {
  const tags = mentor.tags.slice(0, 2).map((tag) => `#${tag}`);
  const pointerType = useRef<string>(""); // 마지막으로 누른 도구: "mouse" | "touch" | "pen"

  // 마우스로 봉투를 누르면 바로 메일 쓰기 (버튼을 누른 경우는 버튼이 처리)
  function handleClick(e: React.MouseEvent<HTMLElement>) {
    if (pointerType.current !== "mouse" || !mentor.available) return;
    if ((e.target as HTMLElement).closest("button")) return;
    onContact(mentor);
  }

  // 마우스 커서가 봉투 밖으로 나가면, 클릭으로 생긴 선택(포커스)을 풀어 봉투를 닫는다.
  // (키보드 Tab·손가락 탭으로 연 봉투는 그대로 열어 둔다)
  function handlePointerLeave(e: React.PointerEvent<HTMLElement>) {
    if (e.pointerType !== "mouse") return;
    const active = document.activeElement;
    if (active instanceof HTMLElement && e.currentTarget.contains(active)) active.blur();
  }

  return (
    // tabIndex: 키보드(Tab)와 휴대폰(탭)으로도 봉투를 열 수 있게 한다. 열린 뒤 Tab 을 한 번 더 누르면 버튼으로 간다.
    // 편지지가 봉투 밖으로 올라오므로 overflow 를 숨기지 않는다.
    <article
      tabIndex={0}
      aria-label={`${mentor.name} 멘토`}
      onPointerDown={(e) => (pointerType.current = e.pointerType)}
      onClick={handleClick}
      onPointerLeave={handlePointerLeave}
      // 마우스가 있는 기기에서만 손가락 모양 커서 (연락 가능한 멘토일 때)
      className={`group relative h-[274px] w-[250px] rounded-lg outline-offset-4 outline-brand focus-visible:outline-2 ${
        mentor.available ? "[@media(hover:hover)_and_(pointer:fine)]:cursor-pointer" : ""
      }`}
    >
      {/* 봉투 전체: 왼쪽 위를 기준으로 왼쪽 7px·아래 7px 이동 + 반시계 3° */}
      <div
        className={`absolute inset-0 origin-top-left ${MOVE} group-focus-within:-translate-x-[7px] group-focus-within:translate-y-[7px] group-focus-within:-rotate-3 group-hover:-translate-x-[7px] group-hover:translate-y-[7px] group-hover:-rotate-3`}
      >
        {/* 뒤: 뒷날개 삼각형 + 봉투 안쪽 */}
        <svg viewBox="0 0 250 274" width={250} height={274} aria-hidden="true" className="absolute inset-0 overflow-visible">
          <path d="M2 134 L125 62 L248 134 Z" fill="var(--env-flap)" stroke="var(--color-navy)" strokeWidth={2} strokeLinejoin="round" />
          <rect x={2} y={134} width={246} height={138} rx={8} fill="var(--env-back)" stroke="var(--color-navy)" strokeWidth={2} />
        </svg>

        {/* 편지지 */}
        <div
          className={`absolute top-[82px] left-[18px] h-[180px] w-[214px] rounded-lg border-2 border-navy bg-surface px-[14px] py-3 shadow-[0_3px_0_rgba(19,35,91,0.15)] ${MOVE} group-focus-within:-translate-y-20 group-hover:-translate-y-20`}
        >
          {/* 이름(왼쪽) + 태그 2개(오른쪽). 글자 기준선을 맞춘다 */}
          <div className="flex items-baseline justify-between gap-2">
            <h3 title={mentor.name} className="max-w-full shrink-0 truncate text-[26px] leading-[31px] font-black text-brand">
              {mentor.name}
            </h3>
            {tags.length > 0 && (
              // 이름이 먼저 자리를 차지하고, 남은 폭에 태그를 넣는다.
              // 두 번째 태그가 안 들어가면 다음 줄로 넘어가고, 그 줄은 높이(13px) 밖이라 보이지 않는다.
              <ul className="flex h-[13px] min-w-0 flex-wrap justify-end gap-x-1.5 overflow-hidden">
                {tags.map((tag) => (
                  // 형광펜: 글자 아래쪽 절반만 노랗게 칠한다
                  <li
                    key={tag}
                    className="max-w-full truncate rounded-[1px] bg-[linear-gradient(transparent_50%,var(--color-accent)_50%)] px-[3px] text-[13px] leading-[13px] font-bold whitespace-nowrap text-navy"
                  >
                    {tag}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* 숨긴 정보. 투명하게만 두면 마우스에 반응해 움직임이 끊기므로 invisible(visibility: hidden)로 숨긴다 */}
          <div className="invisible mt-2.5 opacity-0 transition-opacity duration-200 ease-out group-focus-within:visible group-focus-within:opacity-100 group-hover:visible group-hover:opacity-100 motion-reduce:transition-none">
            <p title={mentor.path_summary} className="truncate border-b border-line text-[13px] leading-[28px] font-bold text-navy">
              {mentor.path_summary}
            </p>
            <p className="border-b border-line text-xs leading-[28px] font-medium text-muted">{mentor.exit_year} 졸업</p>
            <button
              type="button"
              onClick={() => onContact(mentor)}
              disabled={!mentor.available}
              aria-label={mentor.available ? `${mentor.name}에게 메일 보내기` : `${mentor.name}은(는) 지금 연락을 받지 않아요`}
              title={mentor.available ? undefined : "지금은 연락을 받지 않아요"}
              // before: 버튼은 작지만(높이 21px) 손가락으로 누르기 쉽게 누르는 자리만 넓힌다
              className="relative mt-2.5 inline-flex cursor-pointer items-center gap-[5px] rounded-lg bg-mail px-[11px] py-1 text-[11px] leading-[13px] font-black text-white transition-colors before:absolute before:-inset-x-2 before:-inset-y-3 before:content-[''] hover:bg-mail-dark disabled:pointer-events-none disabled:opacity-40"
            >
              <svg viewBox="0 0 12 12" width={12} height={12} fill="none" stroke="currentColor" strokeWidth={1.3} aria-hidden="true" className="shrink-0">
                <path d="M2.5 2.5H9.5C10.0523 2.5 10.5 2.94772 10.5 3.5V8.5C10.5 9.05228 10.0523 9.5 9.5 9.5H2.5C1.94772 9.5 1.5 9.05228 1.5 8.5V3.5C1.5 2.94772 1.94772 2.5 2.5 2.5Z" />
                <path d="M1.5 3.5L6 6.5L10.5 3.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              메일 보내기
            </button>
          </div>
        </div>

        {/* 앞: V자 앞면 + 흰 절취선. 편지지 위를 덮지만 마우스는 통과시킨다 */}
        <svg viewBox="0 0 250 274" width={250} height={274} aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-visible">
          <path
            d="M2 134 L125 206 L248 134 L248 264 C248 269.3 245.3 272 240 272 L10 272 C4.7 272 2 269.3 2 264 Z"
            fill="var(--env-front)"
            stroke="var(--color-navy)"
            strokeWidth={2}
            strokeLinejoin="round"
          />
          <path d="M8 262 L100 191.4 M242 262 L150 191.4" stroke="#fff" strokeOpacity={0.5} strokeWidth={2} strokeLinecap="round" fill="none" />
        </svg>
      </div>
    </article>
  );
}

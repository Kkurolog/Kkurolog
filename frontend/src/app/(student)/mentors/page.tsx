// 멘토 리스트 화면 (주소 "/mentors", Figma '멘토리스트 – 개발 전달 (A안 확정)' 03-1)
// backend /mentors 에서 참여에 동의한 멘토 목록을 받아와 편지봉투로 보여준다 (넓은 화면에서 한 줄에 3명).
// 제목 아래 카테고리 필을 누르면 그 진로 경로(career_paths)의 멘토만 보인다 (기본: 전체).
// 휴대폰에서는 필 줄 대신 "카테고리 전체 ⌄" 버튼 하나만 두고, 누르면 아래에서 고르기 창(CategorySheet)이 올라온다
// (카테고리가 늘어도 봉투가 아래로 밀리지 않게). 넓은 화면은 필 줄이 여러 줄로 다 보인다.
// 편지지에 적힌 태그는 경험 태그(tags)라서, 필 이름과 태그가 달라도 괜찮다.
// 멘토가 모두 예시 데이터(이름 끝에 "(demo)")면 이름에서 "(demo)"를 빼고, 대신 제목 끝에 "(demo)"를 붙인다.
// 봉투에 마우스를 올리면 편지지가 올라오고, '메일 보내기'를 누르면 메일 작성 창(ContactModal)이 열린다.
"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import CategorySheet from "@/components/CategorySheet";
import ContactModal from "@/components/ContactModal";
import { ChevronDownIcon } from "@/components/icons";
import { MiniKkuro } from "@/components/Kkuro";
import MentorEnvelope from "@/components/MentorEnvelope";
import { fetchMentors, type Mentor } from "@/lib/api";
import { TOUR_SAMPLE_MENTORS } from "@/lib/tourMentors";

const ALL = "전체";

// 카테고리 필 순서. backend 의 진로 경로(career_paths) 값과 같다. 여기 없는 값은 맨 뒤에 붙는다.
const PATH_ORDER = ["대학 진학", "해외 대학", "취업", "창업", "디자인·예술", "개발", "기타 경로"];

// 받아온 멘토들이 실제로 가진 진로 경로만 필로 만든다 (누르면 아무도 안 나오는 필이 없게)
function toCategories(mentors: Mentor[]) {
  const paths = [...new Set(mentors.flatMap((m) => m.career_paths))];
  const rank = (path: string) => {
    const i = PATH_ORDER.indexOf(path);
    return i === -1 ? PATH_ORDER.length : i;
  };
  return [ALL, ...paths.sort((a, b) => rank(a) - rank(b))];
}

// 예시 멘토 이름의 끝 표시. 예: "새벽 (demo)" (backend/app/data/mentors_demo.json)
const DEMO_SUFFIX = /\s*\(demo\)\s*$/i;

// 멘토가 전부 예시 데이터일 때만 이름에서 "(demo)"를 뗀다.
// 실제 멘토와 섞여 있으면 어느 쪽이 예시인지 알아볼 수 있게 이름을 그대로 둔다.
function withoutDemoNames(mentors: Mentor[]) {
  const allDemo = mentors.length > 0 && mentors.every((m) => DEMO_SUFFIX.test(m.name));
  if (!allDemo) return { list: mentors, allDemo };
  return { list: mentors.map((m) => ({ ...m, name: m.name.replace(DEMO_SUFFIX, "") })), allDemo };
}

// 온보딩 투어가 떠 있는지. 투어는 떠 있는 동안 <html data-tour-open> 을 붙인다 (components/OnboardingTour.tsx)
function subscribeTourOpen(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-tour-open"] });
  return () => observer.disconnect();
}
// 투어가 없으면 null, 떠 있으면 "" 또는 "envelope"(첫 봉투를 열어 보여 주는 단계)
const tourState = () => document.documentElement.getAttribute("data-tour-open");

export default function MentorsPage() {
  // 투어 중에는 서버 목록 대신 늘 예시 선배를 그린다 (lib/tourMentors.ts): 서버가 느려도 투어가 멈추지 않게.
  // 진짜 목록은 그동안에도 뒤에서 받아 두고, 투어가 끝나면 그걸 보여 준다
  const tour = useSyncExternalStore(subscribeTourOpen, tourState, () => null);
  const touring = tour !== null;
  const [mentors, setMentors] = useState<Mentor[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [contactMentor, setContactMentor] = useState<Mentor | null>(null); // 메일 창을 연 멘토 (null 이면 닫힘)
  const [category, setCategory] = useState(ALL); // 고른 카테고리 필
  const [sheetOpen, setSheetOpen] = useState(false); // 휴대폰: 카테고리 고르기 창이 열렸는지
  const sheetButtonRef = useRef<HTMLButtonElement>(null);
  // 창을 닫으면 초점을 "카테고리" 버튼으로 돌려준다 (키보드·화면 읽기 프로그램이 자리를 잃지 않게)
  const closeSheet = useCallback(() => {
    setSheetOpen(false);
    sheetButtonRef.current?.focus();
  }, []);

  // 카테고리를 바꿔 멘토 수가 줄면 오른쪽 스크롤 막대가 사라져, 가운데 정렬된 제목·버튼이 옆으로 몇 px 움직였다.
  // 이 페이지에 있는 동안만 스크롤 막대 자리를 늘 비워 둔다 (다른 페이지는 그대로)
  useEffect(() => {
    const html = document.documentElement;
    html.style.scrollbarGutter = "stable";
    return () => {
      html.style.scrollbarGutter = "";
    };
  }, []);

  // 화면이 처음 열릴 때 멘토 목록을 한 번 받아온다
  useEffect(() => {
    fetchMentors()
      .then(setMentors)
      .catch(() => setError("꾸로록이 답할 준비를 하고 있어요. 1분쯤 뒤에 질문을 다시 보내 주세요."))
      .finally(() => setLoading(false));
  }, []);

  const { list, allDemo } = touring ? { list: TOUR_SAMPLE_MENTORS, allDemo: false } : withoutDemoNames(mentors);
  const categories = toCategories(list);
  const shown = category === ALL ? list : list.filter((m) => m.career_paths.includes(category));
  // 고르기 창의 칩 옆에 붙일 카테고리별 멘토 수
  const counts = Object.fromEntries(
    categories.map((name) => [name, name === ALL ? list.length : list.filter((m) => m.career_paths.includes(name)).length]),
  );

  return (
    <main className="w-full flex-1 px-4 pt-8 pb-[calc(3rem+env(safe-area-inset-bottom))] sm:px-10 sm:pt-16 sm:pb-20">
      {/* 제목·필터는 노트 바탕 줄(화면 위에서 63px, 그 뒤 64px 마다)에 맞춘다:
          제목 글자가 줄 바로 위에 앉고, 필터 버튼은 줄과 줄 사이 칸 가운데에 온다 (페이지 맨 위, 스크롤 전 기준) */}
      <div className="mx-auto flex w-full max-w-[878px] flex-col gap-2 sm:gap-0">
        {/* 멘토가 모두 예시 데이터면 제목 끝에 "(demo)" (제목과 같은 글꼴·크기·색) */}
        <h1 className="font-display text-[30px] leading-[40px] text-brand sm:flex sm:h-16 sm:items-end sm:pb-1.5 sm:text-[36px] sm:leading-none">
          멘토 찾아보기{allDemo && "(demo)"}
        </h1>

        {/* 불러오는 중·오류·빈 목록: 거꾸로 매달린 꾸로록 */}
        {!touring && (loading || error || mentors.length === 0) && (
          <div className="flex flex-col items-center gap-5 py-10 text-center" role={error ? "alert" : "status"}>
            <MiniKkuro mood="upside" className="w-40 motion-safe:animate-float" />
            {loading && (
              <p className="flex items-center gap-2 text-[15px] text-muted">
                멘토를 불러오고 있어요
                <span className="flex gap-1" aria-hidden="true">
                  {[0, 1, 2].map((i) => (
                    <span
                      key={i}
                      className="block size-1.5 rounded-full bg-brand motion-safe:animate-dot"
                      style={{ animationDelay: `${i * 0.15}s` }}
                    />
                  ))}
                </span>
              </p>
            )}
            {error && <p className="border-l-4 border-danger pl-3 text-left text-[15px] text-ink">{error}</p>}
            {!loading && !error && <p className="text-[15px] text-muted">아직 참여한 멘토가 없어요.</p>}
          </div>
        )}

        {list.length > 0 && (
          <>
            {/* 휴대폰: "카테고리 전체 ⌄" 버튼 36px + 위아래 4px = 44px 가 바탕 줄 칸 가운데에 온다. 누르면 고르기 창이 열린다.
                넓은 화면: 필 줄. 여러 줄로 넘어가도 줄마다 바탕 줄 칸(64px) 하나씩: 버튼 40px + 세로 간격 24px */}
            <div data-tour="mentor-filters" className="py-1 sm:py-3">
              <button
                ref={sheetButtonRef}
                type="button"
                aria-haspopup="dialog"
                aria-expanded={sheetOpen}
                onClick={() => setSheetOpen(true)}
                className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-full border-2 border-brand bg-surface pr-3 pl-3.5 text-[13px] font-bold text-brand active:bg-sky sm:hidden"
              >
                <span className="font-medium text-muted">카테고리</span>
                {category}
                <ChevronDownIcon className="size-4" />
              </button>
              <div role="group" aria-label="카테고리" className="hidden flex-wrap gap-x-2 gap-y-6 sm:flex">
                {categories.map((name) => (
                  <button
                    key={name}
                    type="button"
                    aria-pressed={category === name}
                    onClick={() => setCategory(name)}
                    className="h-10 cursor-pointer rounded-full border-2 border-brand bg-surface px-4 text-sm font-bold text-brand aria-pressed:bg-brand aria-pressed:text-white"
                  >
                    {name}
                  </button>
                ))}
              </div>
            </div>
            {sheetOpen && (
              <CategorySheet
                categories={categories}
                counts={counts}
                selected={category}
                onSelect={setCategory}
                onClose={closeSheet}
              />
            )}

            {/* 봉투 그리드. 열 수·간격·봉투 색은 globals.css 의 .envelope-grid */}
            <div className="envelope-grid-box mt-4">
              <ul className="envelope-grid" data-tour="envelope-grid">
                {shown.map((mentor, i) => (
                  // 첫 봉투는 온보딩 투어가 비춘다 (components/OnboardingTour.tsx)
                  <li key={mentor.id} data-tour={i === 0 ? "first-envelope" : undefined}>
                    {/* 예시 선배에게는 메일 창을 열지 않는다 */}
                    <MentorEnvelope
                      mentor={mentor}
                      onContact={touring ? () => {} : setContactMentor}
                      open={tour === "envelope" && i === 0} // 투어의 '메일 보내기' 단계: 첫 봉투를 열어 둔다
                    />
                  </li>
                ))}
              </ul>
            </div>
          </>
        )}
      </div>

      {contactMentor && !touring && (
        <ContactModal
          key={contactMentor.id}
          mentor={contactMentor}
          // 선배 아바타 원 색(연노랑 → 민트 → 연보라)을 전체 목록의 순서대로 돌려 쓴다 → 세 색이 고르게 나온다.
          // 카테고리로 걸러도 전체 목록 기준이라 같은 멘토는 늘 같은 색이다
          toneOrder={mentors.findIndex((m) => m.id === contactMentor.id) + 1}
          onClose={() => setContactMentor(null)}
        />
      )}
    </main>
  );
}

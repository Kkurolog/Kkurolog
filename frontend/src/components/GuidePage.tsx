// 메인 화면 오른쪽 아래의 '접힌 종이 귀퉁이' + 그 뒤에 숨어 있는 꾸로록 사용 가이드.
// - 평소: 귀퉁이가 살짝 접혀 있다 (흰 접힌 면 + 뒷장의 블루와 '?'). 마우스를 올리면 조금 더 들린다.
// - 귀퉁이를 왼쪽 위로 끌면 종이가 넘어가듯 뒷장(가이드)이 드러난다. 충분히 끌고 놓으면 끝까지 넘어가고,
//   조금만 끌고 놓으면 제자리로 돌아간다. 귀퉁이(흰 접힌 면이나 블루 '?' 어디든)를 눌러도 넘어간다.
//   손가락이 10px 안에서만 움직였으면 끌기가 아니라 누르기로 본다 (휴대폰에서 톡 눌러도 바로 펼쳐지게).
// - 가이드 왼쪽 위 ← 를 누르면 종이만 다시 덮인다.
// - 처음 방문 인트로(FirstVisitIntro) 중에는 귀퉁이가 펼쳐져(접히지 않은 상태) 있다가, 화면이 나타날 때 같이 접힌다.
// - 가이드에서 '시작하기'를 누르면 종이가 다시 덮이고 바로 질문을 쓸 수 있게 입력창에 커서가 간다.
//   Esc 를 누르면 종이만 다시 덮인다.
//
// 넘김 크기(peel): 오른쪽 아래 꼭짓점에서 접힌 선까지의 거리(px).
// 귀퉁이 꼭짓점이 (가로-peel, 세로-peel) 로 접혀 올라간다고 보고,
// 뒷장은 오른쪽 아래 삼각형만큼 보이고(clip-path), 접힌 면은 그 위의 삼각형으로 그린다.
"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { ArrowLeftIcon, CloseIcon } from "./icons";

// 평소 접힌 크기 / 마우스를 올렸을 때 크기. 휴대폰에서는 '눌러서 추천 질문 받기' 문구를 가리지 않게 작게
const SIZES = { wide: { rest: 96, hover: 128 }, narrow: { rest: 56, hover: 72 } };
const OPEN_RATIO = 0.3;
const HINT_KEY = "kkurolog-guide-hint-dismissed"; // 말풍선을 닫았는지 기억하는 브라우저 저장소 이름

// 브라우저 저장소는 막혀 있을 수도 있어서(시크릿 모드 등) 실패해도 화면이 멈추지 않게 감싼다
function hintDismissed() {
  try {
    return localStorage.getItem(HINT_KEY) === "1";
  } catch {
    return false;
  }
}
function rememberHintDismissed() {
  try {
    localStorage.setItem(HINT_KEY, "1");
  } catch {
    // 저장이 안 되면 이번 방문 동안만 숨긴다
  }
} // 화면 짧은 변의 30% 이상 끌고 놓으면 끝까지 넘긴다

// 천천히 시작해 빨라졌다가 천천히 멈추는 곡선
function easeInOut(t: number) {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

export default function GuidePage() {
  const areaRef = useRef<HTMLDivElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const cornerRef = useRef<HTMLButtonElement>(null);
  const sectionRef = useRef<HTMLElement>(null);
  const fitRef = useRef<HTMLDivElement>(null);
  const frame = useRef<number | null>(null);
  const dragging = useRef(false);
  const moved = useRef(false); // 끌었는지(=클릭이 아닌지)
  const start = useRef({ x: 0, y: 0 }); // 누르기 시작한 손가락(마우스) 위치. 이만큼 움직여야 '끌기'로 본다
  const opening = useRef(false); // 넘기는 중 (이때는 마우스 올림·나감으로 귀퉁이 크기를 바꾸지 않는다)
  const narrow = useMediaQuery("(max-width: 639px)");
  const { rest: REST, hover: HOVER } = narrow ? SIZES.narrow : SIZES.wide;
  // 넘김 크기. null 이면 '평소 접힌 크기(REST)' — 화면 크기가 바뀌면 그에 맞는 크기로 자동으로 따라간다
  const [peelState, setPeel] = useState<number | null>(null);
  const peel = peelState ?? REST;
  const [open, setOpen] = useState(false);
  const [showHint, setShowHint] = useState(false); // '넘겨서 사용 가이드 보기' 말풍선

  // 처음 방문 인트로 중이면: 귀퉁이를 펼친(0) 상태로 두고, 인트로가 화면을 보여줄 때 접는다.
  // 화면을 그리기 전에 바꿔야 접힌 귀퉁이가 잠깐 보이지 않는다 (useLayoutEffect)
  const [introPending, setIntroPending] = useState(false);
  // 접을 때는 '그때의' 크기·함수를 쓴다 (휴대폰인지는 화면이 뜬 뒤에 알게 돼서, 처음 값으로 접으면 PC 크기로 커졌다 줄어든다)
  const latest = useRef<{ rest: number; animateTo: (target: number, duration?: number, done?: () => void, toRest?: boolean) => void }>(
    { rest: REST, animateTo: () => {} },
  );
  useLayoutEffect(() => {
    if (!document.documentElement.hasAttribute("data-first-visit")) return;
    setPeel(0); // eslint-disable-line react-hooks/set-state-in-effect -- 그리기 전에 펼친 상태로 바꿔야 한다
    setIntroPending(true);
    function fold(e: Event) {
      setIntroPending(false);
      // 첫 인사(온보딩 투어)로 이어질 때는 접는 움직임 없이 접힌 채로 나타난다 (detail.instant)
      if ((e as CustomEvent<{ instant?: boolean }>).detail?.instant) setPeel(null);
      else latest.current.animateTo(latest.current.rest, 700, undefined, true);
    }
    window.addEventListener("kkurolog:intro-reveal", fold, { once: true });
    return () => window.removeEventListener("kkurolog:intro-reveal", fold);
  }, []);

  // 처음 온 학생에게만, 화면이 뜨고 잠시 뒤 말풍선을 띄운다 (인트로 중이면 인트로가 끝나고 귀퉁이가 접힌 뒤)
  useEffect(() => {
    if (introPending) return;
    const timer = setTimeout(() => setShowHint(!hintDismissed()), 900);
    return () => clearTimeout(timer);
  }, [introPending]);

  function dismissHint() {
    setShowHint(false);
    rememberHintDismissed();
  }

  // 화면(이 영역) 크기. 끝까지 넘기려면 가로+세로만큼 넘기면 된다
  function size() {
    const rect = areaRef.current?.getBoundingClientRect();
    return { w: rect?.width ?? 1200, h: rect?.height ?? 800, left: rect?.left ?? 0, top: rect?.top ?? 0 };
  }

  // peel 을 target 까지 부드럽게 바꾼다. '동작 줄이기'를 켠 기기에서는 바로 바꾼다
  // toRest: 끝나면 '평소 접힌 크기' 상태(null)로 돌려 둔다
  function animateTo(target: number, duration = 550, done?: () => void, toRest = false) {
    if (frame.current) cancelAnimationFrame(frame.current);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setPeel(toRest ? null : target);
      done?.();
      return;
    }
    const from = peelRef.current;
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      setPeel(from + (target - from) * easeInOut(t));
      if (t < 1) frame.current = requestAnimationFrame(step);
      else {
        frame.current = null;
        if (toRest) setPeel(null);
        done?.();
      }
    };
    frame.current = requestAnimationFrame(step);
  }

  // 애니메이션 중에도 최신 peel 값을 읽기 위해 ref 에도 담아 둔다
  const peelRef = useRef(peel);
  useEffect(() => {
    peelRef.current = peel;
  }, [peel]);

  function openGuide() {
    if (opening.current) return; // 누르기(pointerup)와 클릭(click)이 둘 다 와도 한 번만 넘긴다
    opening.current = true;
    dismissHint(); // 가이드를 한 번 열었으면 말풍선은 더 필요 없다
    const { w, h } = size();
    animateTo(w + h, 650, () => {
      opening.current = false;
      setOpen(true);
    });
  }

  // 가이드 닫기. startTyping 이면 다 덮인 뒤 질문 입력창으로 커서를 옮긴다 ('시작하기')
  function closeGuide(startTyping = false) {
    setOpen(false);
    animateTo(
      REST,
      650,
      () => {
        if (startTyping) document.getElementById("question")?.focus();
        else cornerRef.current?.focus();
      },
      true,
    );
  }

  // 다 넘어가면 가이드 제목으로 초점을 옮긴다 (화면 읽기 프로그램이 가이드부터 읽게)
  useEffect(() => {
    if (open) titleRef.current?.focus();
  }, [open]);

  // Esc 로 가이드 닫기
  useEffect(() => {
    if (!open) return;
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") closeGuide();
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  });

  // 넓은 화면(가이드 영역 1008px 이상)에서 화면 높이가 모자라면 가이드 전체(←·종이·시작하기)를 같은 비율로 조금 줄여
  // 스크롤 없이 한 화면에 들어가게 한다. 노트북마다(특히 윈도우 배율 125%·150%) 화면 높이가 달라서, 그때그때 재서 맞춘다.
  // 너무 작아지면 글이 읽기 어려우니 MIN_FIT 까지만 줄이고, 그보다 낮은 화면은 스크롤한다. 좁은 화면(세로로 쌓는 모양)은 그대로 스크롤
  useEffect(() => {
    const section = sectionRef.current;
    const box = fitRef.current;
    if (!section || !box) return;
    const MIN_FIT = 0.7;
    const EDGE = 32; // 위아래 최소 여백 (12px + 12px, 바깥 div 의 clamp 최솟값) + 줄일 때 생기는 반올림 오차 여유 8px
    function fit() {
      if (!section || !box) return;
      box.style.zoom = ""; // 원래 크기로 재기
      if (section.clientWidth < 1008) return;
      const need = box.offsetHeight + EDGE;
      const scale = Math.max(MIN_FIT, Math.min(1, section.clientHeight / need));
      if (scale < 1) box.style.zoom = String(scale);
    }
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(section);
    document.fonts?.ready.then(fit); // 글꼴이 늦게 오면 높이가 바뀔 수 있다
    return () => ro.disconnect();
  }, []);

  // 화면을 떠날 때 진행 중인 애니메이션 정리
  useEffect(() => {
    return () => {
      if (frame.current) cancelAnimationFrame(frame.current);
    };
  }, []);

  // --- 귀퉁이 끌기 ---
  // 손가락이 이보다 덜 움직이면 '끌기'가 아니라 '누르기'로 본다 (터치는 누르는 동안 몇 px 흔들린다)
  const TAP_SLOP = 10;

  function handlePointerDown(e: React.PointerEvent<HTMLButtonElement>) {
    if (open) return;
    dragging.current = true;
    moved.current = false;
    start.current = { x: e.clientX, y: e.clientY };
    // 여기서는 아직 붙잡지(setPointerCapture) 않는다. 그냥 클릭이면 붙잡을 필요가 없고,
    // 맥 사파리에서 누르자마자 붙잡으면 클릭으로 귀퉁이가 안 넘어가는 일이 있었다. 끌기 시작할 때 붙잡는다
  }

  function handlePointerMove(e: React.PointerEvent<HTMLButtonElement>) {
    if (!dragging.current) return;
    // 누른 자리에서 조금 움직인 건 무시한다. 전에는 손가락 위치와 지금 넘김 크기를 비교해서,
    // 휴대폰에서 귀퉁이를 톡 눌러도 '조금 끌다 놓음'으로 보고 제자리로 돌아가는 일이 잦았다
    if (!moved.current && Math.hypot(e.clientX - start.current.x, e.clientY - start.current.y) < TAP_SLOP) return;
    if (!moved.current) {
      // 끌기 시작: 이제부터 귀퉁이 밖으로 나가도 계속 따라오게 붙잡고, 들림 애니메이션은 멈춘다
      moved.current = true;
      if (frame.current) cancelAnimationFrame(frame.current);
      e.currentTarget.setPointerCapture(e.pointerId);
    }
    const { w, h, left, top } = size();
    // 꼭짓점이 손가락(마우스) 위치까지 접혀 올라간다고 보고, 가로·세로 거리의 평균으로 넘김 크기를 정한다
    const next = ((left + w - e.clientX) + (top + h - e.clientY)) / 2;
    setPeel(Math.max(REST, Math.min(next, w + h)));
  }

  function handlePointerUp() {
    if (!dragging.current) return;
    dragging.current = false;
    const { w, h } = size();
    // 끌지 않고 그냥 눌렀거나, 충분히 끌었으면 끝까지 넘긴다
    if (!moved.current || peelRef.current > Math.min(w, h) * OPEN_RATIO) openGuide();
    else animateTo(REST, 350, undefined, true);
  }

  useEffect(() => {
    latest.current = { rest: REST, animateTo };
  });

  const covering = open; // 가이드가 화면을 다 덮었는지
  // 넘길수록 '?'가 사라진다. 펼친 상태(인트로)에서 접힐 때는 귀퉁이가 커지면서 같이 나타난다
  const peekOpacity = Math.max(0, Math.min(1, peel / REST, 1 - (peel - HOVER) / 120));
  const clip = covering
    ? "none"
    : `polygon(100% calc(100% - ${peel}px), 100% 100%, calc(100% - ${peel}px) 100%)`;

  return (
    // data-intro-hide: 처음 방문 인트로 동안 숨겨 둔다 (그 사이 귀퉁이를 펼친 상태로 바꿔 둠)
    <div ref={areaRef} data-intro-hide className="pointer-events-none absolute inset-0 z-30">
      {/* 뒷장: 꾸로록 사용 가이드 (블루 바탕 위 찢은 노트 종이 + 포스트잇) */}
      <section
        ref={sectionRef}
        aria-labelledby="guide-title"
        aria-hidden={!open}
        inert={!open}
        className={`@container absolute inset-0 bg-brand ${open ? "pointer-events-auto overflow-y-auto" : "overflow-hidden"}`}
        style={{ clipPath: clip }}
      >
        {/* Figma '사용 가이드 — 노트 + 포스트잇': 파란 바탕 위에 찢은 노트 종이 한 장, 그 위에 포스트잇 세 장.
            가이드 영역이 1008px(종이 960 + 양옆 24) 이상이면 Figma(1280×832) 수치 그대로 놓고(@min-[1008px]: 로 시작하는 값),
            그보다 좁으면(휴대폰·태블릿·사이드바를 연 화면) 포스트잇을 세로로 쌓고 스크롤한다.
            화면이 Figma(832px)보다 낮으면 위아래 여백부터 줄인다 (종이·버튼 높이 734px 를 뺀 나머지를 6:4 로 나눔) */}
        <div className="mx-auto flex min-h-full w-full max-w-[1008px] flex-col justify-center px-4 pt-3 pb-[calc(24px+env(safe-area-inset-bottom))] @min-[1008px]:px-6 @min-[1008px]:pt-[clamp(12px,calc((100dvh_-_734px)*0.6125),60px)] @min-[1008px]:pb-[clamp(12px,calc((100dvh_-_734px)*0.3875),38px)]">
          {/* 화면 높이에 맞춰 줄이는 상자 (위 fit()). 넓은 화면에서는 종이 폭 960px 로 두고 가운데에 놓는다 */}
          <div ref={fitRef} className="flex flex-col @min-[1008px]:w-[960px] @min-[1008px]:self-center">
          {/* 뒤로가기(←) + 배지. 종이 위쪽 가장자리에 살짝 걸쳐 있다. 화살표는 글자의 세로 가운데에 맞춘다 (translate-y-px: 한글이 줄 가운데보다 1px 아래에 그려져서) */}
          <div className="relative z-10 flex h-11 items-center text-white @min-[1008px]:-mt-px @min-[1008px]:-mb-[11px] @min-[1008px]:ml-[34px] @min-[1008px]:h-[30px]">
            <button
              type="button"
              onClick={() => closeGuide()}
              aria-label="사용 가이드 닫고 돌아가기"
              className="-ml-2.5 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-white hover:bg-white/15 @min-[1008px]:ml-0"
            >
              <ArrowLeftIcon className="size-[22px] translate-y-px" />
            </button>
            <p className="rounded-full px-4 py-[5px] text-sm leading-5 font-medium @min-[1008px]:ml-px">꾸로록 사용 가이드</p>
          </div>

          {/* 노트 (찢은 종이). 종이 그림은 그림자까지 들어 있어서 상자보다 조금 크게 깐다 */}
          <div className="relative px-6 pt-14 pb-20 @min-[1008px]:px-[84px] @min-[1008px]:pt-[83px] @min-[1008px]:pb-[70px]">
            <div
              aria-hidden="true"
              className="absolute inset-[-2.62%_-3.75%_-7.12%_-3.75%] bg-[url(/guide/paper.webp)] bg-[length:100%_100%] bg-no-repeat"
            />
            {/* 노트 줄: 36px 마다 1px */}
            <div
              aria-hidden="true"
              className="absolute inset-x-6 top-[140px] bottom-[9%] bg-[repeating-linear-gradient(to_bottom,rgba(157,182,227,0.5)_0,rgba(157,182,227,0.5)_1px,transparent_1px,transparent_36px)] @min-[1008px]:inset-x-[41px] @min-[1008px]:top-[155.5px] @min-[1008px]:bottom-[75.5px]"
            />

            <div className="relative">
              <h2
                id="guide-title"
                ref={titleRef}
                tabIndex={-1}
                className="font-display text-[26px] leading-9 text-brand focus:outline-none sm:text-[32px] sm:leading-[44px] @min-[1008px]:text-[36px] @min-[1008px]:leading-[64px] @min-[1008px]:whitespace-nowrap"
              >
                거캐머의 경험이 <br className="sm:hidden" />
                다음 학생의 선택지가 되도록
              </h2>
              {/* 휴대폰에서는 세로 공간이 부족해 소개 문단을 빼고 포스트잇·약속만 보여준다 */}
              <p className="mt-3 hidden max-w-[760px] text-[15px] leading-7 font-bold text-body sm:block @min-[1008px]:mt-[13px] @min-[1008px]:leading-9">
                꾸로록은 거꾸로캠퍼스를 먼저 엑시트한 선배들의 인터뷰를 바탕으로, <br className="hidden @min-[1008px]:inline" />
                어떤 길을 왜 골랐고 무슨 고민과 시행착오가 있었는지 들려주는 진로 상담 챗봇이에요.
              </p>

              {/* 포스트잇 세 장 (노랑·파랑·노랑, 조금씩 기울어 있다). 색은 Figma 값 그대로 */}
              <ol className="mt-6 flex flex-wrap justify-center gap-5 @min-[1008px]:mt-[39px] @min-[1008px]:flex-nowrap @min-[1008px]:justify-start @min-[1008px]:gap-7">
                {[
                  {
                    n: "1",
                    title: "질문하고 출처 확인하기",
                    body: "고민을 떠오르는대로 적어 보아요. 하단 꾸로록을 누르면 추천 질문으로 시작할 수 있어요. '출처'를 통해 인터뷰 원문도 확인해보아요.",
                    className: "-rotate-[2.2deg] bg-[#fce58b]",
                  },
                  {
                    n: "2",
                    title: "대화하며 멘토 추천받기",
                    body: "질문에 답변할 수 있는 데이터가 없을 때에는 채팅창에서 바로 멘토를 연결해드려요.",
                    className: "rotate-[1.6deg] bg-[#bfd1f6]",
                  },
                  {
                    n: "3",
                    title: "선배에게 메일 보내기",
                    body: "멘토 리스트에서 진로 관련 상담을 받고 싶은 선배에게 메일을 보내요. 따로 연락할 필요 없이, 꾸로록이 전달하고 본인 메일로 답변을 받아요.",
                    className: "-rotate-[1.4deg] bg-[#fce58b]",
                  },
                ].map((step) => (
                  <li
                    key={step.n}
                    className={`relative min-h-[176px] w-[244px] shrink-0 overflow-hidden rounded-[2px] px-[18px] pt-[34px] pb-2 shadow-[0px_2px_3px_0px_rgba(5,20,56,0.12),0px_10px_16px_-2px_rgba(5,20,56,0.16)] ${step.className}`}
                  >
                    {/* 접착 띠 + 오른쪽 아래가 살짝 들린 음영 */}
                    <span aria-hidden="true" className="absolute inset-x-0 top-0 h-[30px] bg-ink/5" />
                    <span
                      aria-hidden="true"
                      className="absolute inset-0 bg-[linear-gradient(144.2deg,rgba(10,38,89,0)_58.571%,rgba(10,38,89,0.05)_85.714%)]"
                    />
                    <div className="relative flex h-[38px] items-start">
                      <span className="w-7 shrink-0 font-display text-[30px] leading-[38px] text-brand">{step.n}</span>
                      <h3 className="mt-2 text-base leading-6 font-bold whitespace-nowrap text-ink">{step.title}</h3>
                    </div>
                    <p className="relative mt-2 text-[13px] leading-[22px] text-body">{step.body}</p>
                  </li>
                ))}
              </ol>

              <div className="mt-7 @min-[1008px]:mt-[39px]">
                <h3 className="relative inline-block text-base leading-9 font-bold text-ink">
                  {/* 형광펜 */}
                  <span aria-hidden="true" className="absolute -inset-x-[5px] top-[17px] h-[13px] bg-accent/85" />
                  <span className="relative">꾸로록이 지키는 약속</span>
                </h3>
                <ul className="flex flex-col gap-1.5 text-sm leading-6 text-body @min-[1008px]:gap-0 @min-[1008px]:leading-9 @min-[1008px]:whitespace-nowrap">
                  <li>• 인터뷰에 없는 내용은 지어내지 않아요. 자료가 부족하면 솔직하게 말하고 답변 가능한 선배를 추천해요.</li>
                  {/* Figma 의 "서버가 아니라 이 브라우저에만 저장돼요"는 사실과 달라서 쓰지 않는다 (질문·답변은 이름 없이 서버에 저장된다) */}
                  <li>
                    • 질문과 답변은 이름 없이 저장되고, 답변 품질을 높이는 데에만 쓰여요. &apos;최근 대화&apos; 목록은 이 브라우저에서만 보여요.
                  </li>
                </ul>
              </div>
            </div>
          </div>

          <div className="relative z-10 flex justify-end @min-[1008px]:pr-[31px]">
            <button
              type="button"
              onClick={() => closeGuide(true)}
              className="rounded-full border-2 border-brand bg-accent px-8 py-3 leading-6 font-bold text-brand hover:brightness-95"
            >
              시작하기
            </button>
          </div>
          </div>
        </div>
      </section>

      {!covering && (
        <>
          {/* 접힌 면 (종이 뒷면). 넘김 크기만큼의 상자 중 왼쪽 위 삼각형 */}
          <svg
            aria-hidden="true"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="absolute right-0 bottom-0 drop-shadow-[-6px_-6px_10px_rgba(11,37,89,0.18)]"
            style={{ width: peel, height: peel }}
          >
            {/* 평소(살짝 접힌 상태)에는 블루 삼각형도 여기서 직접 그린다.
                뒷장(section)의 clip-path 로만 보이게 하면, 아이폰 사파리처럼 아래 주소창이 화면을 덮는 브라우저에서
                뒷장과 귀퉁이 위치가 어긋나 블루 자리에 크림색 종이가 비쳐 보였다. 더 넘기면 뒷장이 그대로 드러난다 */}
            {peel <= HOVER && <polygon points="100,0 100,100 0,100" fill="var(--color-brand)" />}
            <polygon
              points="0,0 100,0 0,100"
              fill="var(--color-surface)"
              stroke="var(--color-brand)"
              strokeWidth="2"
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
            />
          </svg>

          {/* 귀퉁이 손잡이: 흰 접힌 면 + 블루 삼각형 전체. 끌거나 누르면 넘어간다 */}
          <button
            ref={cornerRef}
            type="button"
            aria-label="종이를 넘겨 꾸로록 사용 가이드 보기"
            data-tour="guide-corner"
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            // 클릭으로도 넘긴다. 브라우저마다 pointerup 이 빠지거나 늦게 오는 경우가 있어서 (맥 사파리) 한 번 더 받는다
            onClick={() => !moved.current && openGuide()}
            // 마우스를 올렸을 때만 살짝 들린다 (터치는 누르기 직전에 enter 가 와서 넘김과 엉킨다)
            onPointerEnter={(e) => e.pointerType === "mouse" && !dragging.current && !opening.current && peelRef.current <= HOVER && animateTo(HOVER, 250)}
            onPointerLeave={(e) => e.pointerType === "mouse" && !dragging.current && !opening.current && peelRef.current <= HOVER && animateTo(REST, 250, undefined, true)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                openGuide();
              }
            }}
            className="pointer-events-auto absolute right-0 bottom-0 cursor-grab touch-none focus-visible:outline-none active:cursor-grabbing max-sm:before:absolute max-sm:before:-top-4 max-sm:before:-left-4 max-sm:before:right-0 max-sm:before:bottom-0"
            style={{ width: Math.max(peel, REST), height: Math.max(peel, REST) }}
          >
            {/* 휴대폰: 누르는 자리를 위·왼쪽으로 16px 넓힌다 (before, 보이지 않음). 귀퉁이가 56px 라 손가락이 빗나가기 쉽다 */}
            {/* 휴대폰은 귀퉁이가 작아서(56px) '?'를 작게, 꼭짓점 쪽으로 붙인다. 안 그러면 흰 접힌 면에 겹쳐 잘려 보인다 */}
            <span
              aria-hidden="true"
              className="absolute right-2 bottom-1.5 font-display text-xl leading-none text-white sm:right-3 sm:bottom-2 sm:text-2xl sm:leading-8"
              style={{ opacity: peekOpacity }}
            >
              ?
            </span>
          </button>

          {/* 말풍선: 귀퉁이를 가리키는 꼬리. 누르면 가이드가 열리고, X 를 누르면 사라진다 */}
          {showHint && (
            <div
              data-guide-hint
              className="pointer-events-auto absolute right-3 motion-safe:animate-pop-in sm:right-5"
              // 휴대폰에서는 노란 반원(꾸로록 눈)을 가리지 않게 반원 위쪽에 띄운다
              style={{
                bottom: narrow ? "calc(clamp(120px, 24dvh, 200px) + 12px)" : REST + 20,
                opacity: peekOpacity,
                visibility: peekOpacity === 0 ? "hidden" : "visible",
              }}
            >
              <div className="relative flex items-center gap-1 rounded-2xl border-2 border-brand bg-surface py-1.5 pr-1.5 pl-4 shadow-[0_6px_16px_rgba(11,37,89,0.12)] motion-safe:animate-float">
                <button type="button" onClick={openGuide} className="text-sm font-bold whitespace-nowrap text-brand hover:underline">
                  넘겨서 사용 가이드 보기
                </button>
                <button
                  type="button"
                  onClick={dismissHint}
                  aria-label="안내 말풍선 닫기"
                  className="inline-flex size-9 shrink-0 items-center justify-center rounded-full text-brand hover:bg-sky sm:size-7"
                >
                  <CloseIcon className="size-4" />
                </button>
                {/* 꼬리: 오른쪽 아래(귀퉁이 쪽)를 가리킨다 */}
                <span
                  aria-hidden="true"
                  className="absolute right-9 -bottom-[9px] size-4 rotate-45 border-r-2 border-b-2 border-brand bg-surface"
                />
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

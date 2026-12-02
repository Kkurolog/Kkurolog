// 온보딩 투어: 꾸로록의 주요 기능을 실제 화면 위에서 하나씩 비추며 안내한다.
// 계획: docs/proposals/onboarding-tour-plan.md · 기준 시연: docs/proposals/tour-live-demo.js · 단계 표: lib/tour.ts
//
// 그리는 것 (모두 화면 맨 위, 처음 방문 인트로 z-[200] 보다 위)
//  - 클릭 막이: 화면 전체를 덮는 투명한 막. 구멍 자리를 포함해 뒤 화면이 눌리지 않는다 (서랍·봉투·메일 창을 열지 않는다)
//  - 어두운 막: 남색 반투명(흐림 없음). 비출 곳만 SVG mask 로 구멍을 낸다 (막이 구멍 안쪽을 덮지 않는다)
//    흐림(backdrop-blur)은 넣지 않는다: 단계를 넘길 때마다 화면 전체를 다시 흐리게 그려 초당 10~20프레임으로 버벅였다
//  - 스포트라이트 테두리: 구멍 둘레의 노란(accent) 테두리
//  - 말풍선: 진행 점 · "n / 5" · 제목 · 본문 · 건너뛰기(1단계만) · 이전 · 다음(마지막은 "시작하기")
//  - 시작 화면(첫 인사): 메인 화면이면 노란 꾸로록(돔) 위에 꼬리 달린 말풍선으로 뜬다. 돔은 막에 구멍을 내 밝게 둔다 (노란 테두리 없음).
//    말풍선은 꾸로록 쪽에서 톡 튀어나오고, 회색 막은 GREET_FADE_MS 동안 페이드인. 돔이 없는 화면이면 가운데에 꼬리 없이
// 키보드: → 다음, ← 이전, Esc 건너뛰기. Tab 은 말풍선 안에서만 돈다. '동작 줄이기'면 움직임 없이.
// 화면 이동: 멘토 화면은 router.push("/mentors"), 첫 화면은 로고와 같이 goHome() + router.push("/") (페이지를 새로 부르지 않는다).
// 이동 뒤에는 비출 요소가 나타날 때까지 기다린다. 멘토 목록은 최대 15초 ("선배 목록을 불러오고 있어요"), 없으면 3·4단계를 건너뛴다.
// 이어 하기: 지금 단계를 sessionStorage(kkurolog-tour-session)에 두고, 같은 탭에서 새로고침하면 그 단계부터 다시 띄운다.
// 지금은 개발용 ?tour=1 과 다시 보기 신호(kkurolog:tour-start)로만 새로 뜬다 (처음 방문 조건은 다음 단계).
"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  MENTOR_LOADING_TEXT,
  MENTOR_STEPS,
  MENTOR_WAIT_MS,
  SCREEN_WAIT_MS,
  TOUR_DONE_EVENT,
  TOUR_SIDEBAR_EVENT,
  TOUR_DONE_KEY,
  TOUR_SESSION_KEY,
  TOUR_START_EVENT,
  TOUR_STEPS,
  TOUR_VERSION,
  TOUR_WELCOME,
  GREET_FADE_MS,
  type TourHole,
  type TourPlace,
} from "@/lib/tour";
import { prefetchMentors } from "@/lib/api";
import { useChat } from "@/lib/useChat";
import { useMediaQuery } from "@/lib/useMediaQuery";

type Spot = { shape: "rect" | "circle"; x: number; y: number; w: number; h: number; r: number };
type Pos = { left: number; top: number };

const WELCOME = -1; // 시작 화면
// 시작 화면이 뜨는 움직임: 말풍선이 꾸로록 쪽(아래 가운데)에서 톡 튀어나오고, 어두운 막은 GREET_FADE_MS 동안 나타난다
const POP_MS = 480;
const POP_DELAY_MS = 120;
const VEIL_FADE_MS = GREET_FADE_MS; // 어두운 막이 나타나는 시간 (처음 방문 인트로가 화면 요소를 같은 속도로 나타나게 한다)
const WELCOME_ABOVE_DOME = 24; // 첫 인사 말풍선 꼬리 끝과 꾸로록 머리 사이 (px)
const TAIL = 12; // 말풍선 꼬리 높이 (px)
const GAP = 16; // 말풍선과 구멍 사이
const EDGE = 16; // 화면 가장자리 여백
// 멘토 목록을 이만큼 기다려도 안 오면 "불러오고 있어요" 문구를 띄운다. 금방 오면 문구가 깜빡이지 않게 늦게 띄운다
const MENTOR_LOADING_DELAY_MS = 1000;
const SIDEBAR_SLIDE_MAX_MS = 400; // 사이드바가 나오는 움직임(NavBar animate-slide-left 0.25초)을 기다리는 최대 시간
const TARGET_POLL_MS = 60; // 비출 요소가 나타났는지 다시 보는 간격
// 단계를 넘길 때: 말풍선이 옛 자리에서 옛 글 그대로 사라지고(TIP_OUT_MS) → 뒤에서 구멍·노란 테두리(스포트라이트)만
// 새 자리로 미끄러져 간 뒤(GLIDE_MS) → 말풍선이 새 자리에서 TIP_RISE_PX 아래에서 떠오르며 나타난다(TIP_IN_MS)
const TIP_OUT_MS = 120;
const TIP_IN_MS = 200;
const TIP_RISE_PX = 8;
const GLIDE_MS = 380;
const FIRST_GLIDE_MS = 460; // 시작 화면 → 1단계 (꾸로록 → 입력창)만 조금 더 천천히
// 스포트라이트를 미끄러뜨리지 않는 넘김(단계 표의 glide: false)에서는 새 자리에 스포트라이트가 생긴 뒤
// 이만큼 더 기다렸다가 말풍선이 떠오른다 (비춘 곳을 먼저 보게)
const NO_GLIDE_HOLD_MS = 240;
// 화면이 바뀌는 넘김(사이드바를 열고 닫거나 다른 화면으로 감): 말풍선이 사라지는 동안 막을 잠깐 더 어둡게 하고(장막),
// 말풍선이 다 사라진 뒤(SCREEN_DIM_MS) 장막 뒤에서 화면을 바꾼다. 새 화면이 나타나면 장막이 걷히고 스포트라이트가 보인다.
// 예전에는 말풍선이 떠 있는 채로 사이드바가 툭 사라지고 화면이 밀리고 바뀌어 어색했다.
// 장막은 새 화면이 늦게 떠도 SCREEN_DIM_MAX_MS 넘게 두지 않는다 (새 자리를 다 잡을 때까지 두었더니, 화면 이동이 느릴 때
// 짙은 남색 화면이 최대 1.2초 이어졌다)
const SCREEN_DIM_MS = 150; // 장막이 내려오는 시간 = 화면을 바꾸기 전에 기다리는 시간 (말풍선 사라짐 TIP_OUT_MS 보다 길게)
const SCREEN_LIFT_MS = 200; // 장막이 걷히는 시간
const SCREEN_DIM_MAX_MS = 200; // 화면을 바꾼 뒤 장막을 두는 최대 시간
const SCREEN_DIM_OPACITY = 0.3; // 기본 막(38%) 위에 더하는 장막. 합치면 약 57% 어둡다
const RING_SLOTS = 3; // 노란 테두리 자리 수 (한 단계의 구멍 수보다 많게. 옮겨 가는 도중에는 두 단계 구멍 수 중 큰 쪽만큼 쓴다)

// 사이드바가 미끄러져 나오는 움직임이 끝난 순간 done 을 부른다 (움직임이 없으면 바로, 늦어도 SIDEBAR_SLIDE_MAX_MS).
// 예전에는 0.32초를 고정으로 기다려, 사이드바가 먼저 다 나와도 그만큼 멈춰 있었다
function afterSidebarSlide(done: () => void) {
  const sidebar = document.querySelector<HTMLElement>('[aria-label="사이드바"]');
  const running = sidebar?.getAnimations?.() ?? [];
  if (running.length === 0) {
    done();
    return;
  }
  let called = false;
  const once = () => {
    if (called) return;
    called = true;
    window.clearTimeout(fallback);
    done();
  };
  const fallback = window.setTimeout(once, SIDEBAR_SLIDE_MAX_MS);
  Promise.all(running.map((a) => a.finished)).then(once, once);
}

// 화면에 보이는 data-tour 요소 (같은 이름이 둘이면 크기가 있는 것만)
function visibleTargets(tour: string): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>(`[data-tour="${tour}"]`)].filter((el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
}

// 구멍 하나의 자리. 비출 요소가 없으면 null (있는 구멍만 그린다)
function measure(hole: TourHole): Spot | null {
  const rects: DOMRect[] = [];
  for (const target of hole.targets) {
    for (const el of visibleTargets(target.tour)) {
      if (target.firstRow) {
        const items = [...el.querySelectorAll<HTMLElement>(":scope > li")].map((li) => li.getBoundingClientRect());
        const top = items.length ? Math.min(...items.map((r) => r.top)) : 0;
        rects.push(...items.filter((r) => r.width > 0 && Math.abs(r.top - top) < 4));
      } else {
        rects.push(el.getBoundingClientRect());
      }
    }
  }
  if (!rects.length) return null;
  const left = Math.min(...rects.map((r) => r.left));
  const top = Math.min(...rects.map((r) => r.top));
  const right = Math.max(...rects.map((r) => r.right));
  const bottom = Math.max(...rects.map((r) => r.bottom));
  const p = hole.pad;
  if (hole.shape === "circle") {
    const size = right - left + p * 2;
    return { shape: "circle", x: left - p, y: top - p, w: size, h: size, r: size / 2 };
  }
  const w = right - left + p * 2;
  const h = bottom - top + p * 2;
  return { shape: "rect", x: left - p, y: top - p, w, h, r: Math.min(hole.radius ?? 14, w / 2, h / 2) };
}

// 어두운 막에 구멍을 내는 mask (화면 전체 사각형 + 구멍들, evenodd)
// 구멍 하나 = 모서리가 둥근 사각형 (동그라미는 반지름 = 폭의 절반). 구멍끼리 겹쳐도(옮겨 가는 도중) 구멍으로 남도록
// 흰 바탕에 검은 구멍을 그린 SVG <mask> 로 막을 오려 낸다 (evenodd 로 그리면 겹친 곳이 다시 막혔다)
function holePath({ x, y, w, h, r: radius }: Spot): string {
  const r = Math.max(0, Math.min(radius, w / 2, h / 2));
  return `M${x + r} ${y}H${x + w - r}A${r} ${r} 0 0 1 ${x + w} ${y + r}V${y + h - r}A${r} ${r} 0 0 1 ${x + w - r} ${y + h}H${x + r}A${r} ${r} 0 0 1 ${x} ${y + h - r}V${y + r}A${r} ${r} 0 0 1 ${x + r} ${y}Z`;
}

function maskStyle(spots: Spot[]): React.CSSProperties {
  const W = window.innerWidth;
  const H = window.innerHeight;
  const holes = spots.map((s) => `<path d='${holePath(s)}'/>`).join("");
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='${W}' height='${H}' viewBox='0 0 ${W} ${H}'><mask id='m'><rect width='${W}' height='${H}' fill='white'/><g fill='black'>${holes}</g></mask><rect width='${W}' height='${H}' mask='url(#m)'/></svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}") 0 0 / 100% 100% no-repeat`;
  return { mask: url, WebkitMask: url };
}

// 구멍이 옮겨 가는 도중의 모양: 앞 구멍 → 새 구멍 (개수가 다르면 남는 쪽은 상대의 첫 구멍에서 나오거나 그리로 합쳐진다)
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
function tweenSpots(from: Spot[], to: Spot[], t: number): Spot[] {
  if (!to.length) return [];
  if (!from.length) return to;
  return Array.from({ length: Math.max(from.length, to.length) }, (_, i) => {
    const a = from[i] ?? from[0];
    const b = to[i] ?? to[0];
    return { shape: "rect" as const, x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t), w: lerp(a.w, b.w, t), h: lerp(a.h, b.h, t), r: lerp(a.r, b.r, t) };
  });
}

function ringStyle(s: Spot | undefined): React.CSSProperties {
  return s ? { left: s.x, top: s.y, width: s.w, height: s.h, borderRadius: s.shape === "circle" ? "50%" : s.r } : { display: "none" };
}

// 말풍선 자리: 정한 쪽 → 아래 → 오른쪽 → 위 → 왼쪽 중 화면 안에 들어가는 곳. 그래도 넘치면 가장자리 안으로 민다
function placeTip(a: Spot | null, place: TourPlace, tw: number, th: number): Pos {
  const W = window.innerWidth;
  const H = window.innerHeight;
  if (!a) return { left: (W - tw) / 2, top: (H - th) / 2 };
  const tries: Record<TourPlace, [number, number]> = {
    below: [a.x + a.w / 2 - tw / 2, a.y + a.h + GAP],
    right: [a.x + a.w + GAP, a.y],
    above: [a.x + a.w - tw, a.y - th - GAP],
    left: [a.x - tw - GAP, a.y],
  };
  const fits = (p: TourPlace) => {
    const [x, y] = tries[p];
    return x >= 8 && y >= 8 && x + tw <= W - 8 && y + th <= H - 8;
  };
  const order: TourPlace[] = [place, "below", "right", "above", "left"];
  const [x, y] = tries[order.find(fits) ?? place];
  return {
    left: Math.max(EDGE, Math.min(x, W - tw - EDGE)),
    top: Math.max(EDGE, Math.min(y, H - th - EDGE)),
  };
}

// ---- 처음 방문 인트로(components/FirstVisitIntro.tsx, #67)와 겹치지 않게 ----
// 인트로가 도는 동안에는 <html data-first-visit> 가 붙어 있다 (layout.tsx 의 <head> 스크립트가 붙이고, 인트로가 끝날 때 뗀다).
// 인트로는 끝나는 순간부터 0.7초 동안 화면 요소를 나타나게 하고 가이드 귀퉁이를 접는다 (FirstVisitIntro APPEAR = 700ms).
// 그래서 속성이 사라지고 INTRO_SETTLE_MS 가 지난 뒤에 투어를 연다. 인트로 파일은 고치지 않는다.
// 속성이 없으면(두 번째 방문부터, '동작 줄이기') 바로 연다. 속성이 끝내 안 사라져도 INTRO_MAX_MS 뒤에는 연다.
const INTRO_SETTLE_MS = 800; // 인트로가 끝난 뒤 화면 요소가 다 나타날 때까지 (700ms + 여유)
const INTRO_MAX_MS = 8000; // 인트로가 멈춰도 투어가 영영 안 뜨지 않게

function afterIntro(run: () => void): () => void {
  const html = document.documentElement;
  let timer = 0;
  if (!html.hasAttribute("data-first-visit")) {
    timer = window.setTimeout(run, 0);
    return () => window.clearTimeout(timer);
  }
  let done = false;
  const start = (delay: number) => {
    if (done) return;
    done = true;
    observer.disconnect();
    window.clearTimeout(fallback);
    timer = window.setTimeout(run, delay);
  };
  const observer = new MutationObserver(() => {
    if (!html.hasAttribute("data-first-visit")) start(INTRO_SETTLE_MS);
  });
  observer.observe(html, { attributes: true, attributeFilter: ["data-first-visit"] });
  const fallback = window.setTimeout(() => start(0), INTRO_MAX_MS);
  return () => {
    done = true;
    observer.disconnect();
    window.clearTimeout(fallback);
    window.clearTimeout(timer);
  };
}

// 같은 탭 새로고침 때 이어 할 단계
function readSession(): number | null {
  try {
    const raw = sessionStorage.getItem(TOUR_SESSION_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as { step?: unknown };
    const n = typeof saved.step === "number" ? saved.step : NaN;
    return n === WELCOME || (Number.isInteger(n) && n >= 0 && n < TOUR_STEPS.length) ? n : null;
  } catch {
    return null;
  }
}

function writeSession(step: number) {
  try {
    sessionStorage.setItem(TOUR_SESSION_KEY, JSON.stringify({ step }));
  } catch {
    // 막혀 있으면 이어 하지 않는다
  }
}

// 사이드바 열기·닫기 (NavBar 가 받는다). 열면 예시 대화 하나가 보인다
function setSidebar(open: boolean) {
  window.dispatchEvent(new CustomEvent(TOUR_SIDEBAR_EVENT, { detail: { open } }));
}

function saveDone() {
  try {
    localStorage.setItem(TOUR_DONE_KEY, TOUR_VERSION);
    sessionStorage.removeItem(TOUR_SESSION_KEY);
  } catch {
    // 저장소를 못 쓰면 기억하지 않는다
  }
}

export default function OnboardingTour() {
  const mobile = useMediaQuery("(max-width: 639px)");
  const reduceMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const [step, setStep] = useState<number | null>(null); // null: 닫힘, -1: 시작 화면, 0~: 단계
  const [spots, setSpots] = useState<Spot[]>([]);
  const [pos, setPos] = useState<Pos | null>(null); // null 이면 아직 자리를 못 잡음 (보이지 않게)
  const [tailX, setTailX] = useState<number | null>(null); // 첫 인사 말풍선 꼬리의 가로 위치 (말풍선 안 기준). null 이면 꼬리 없음
  const [ready, setReady] = useState(false); // 이번 단계의 자리를 다 잡았는지 (잡는 동안은 흐리게)
  const [waiting, setWaiting] = useState(false); // 멘토 목록을 기다리는 중 (말풍선에 안내 문구)
  const [mentorsMissing, setMentorsMissing] = useState(false); // 멘토 목록을 못 불러와 3·4단계를 건너뛰었는지
  // 비교용: 주소에 blur=1 이 있으면 막 뒤 화면을 흐리게 (#97 에서 버벅임 때문에 뺀 3px 흐림). 처음 열 때 한 번만 읽는다
  const [blur] = useState(() => typeof window !== "undefined" && new URLSearchParams(window.location.search).get("blur") === "1");
  const tipRef = useRef<HTMLDivElement>(null);
  const primaryRef = useRef<HTMLButtonElement>(null);
  const veilRef = useRef<HTMLDivElement>(null);
  const risen = useRef(false); // 이번에 연 시작 화면이 이미 올라왔는지 (한 번만 올라온다)
  const sidebarShown = useRef(false); // 투어가 사이드바를 열어 둔 상태인지 (넘김이 사이드바를 열고 닫는지 알려고)
  // 말풍선에 보이고 있는 단계. 넘길 때 옛 글이 사라질 때까지(TIP_OUT_MS) step 보다 한 박자 늦게 따라간다
  const [shown, setShown] = useState<number | null>(null);
  const shownRef = useRef<number | null>(null);
  const settledRef = useRef(false); // 말풍선이 새 자리에 다 나타났는지 (사라지는 중에 또 누르면 한 단계를 건너뛰지 않게)
  // 옮겨 가기 (C안): 누른 순간의 구멍·말풍선 자리·높이를 적어 두고, 새 자리를 잡으면 거기서부터 같이 움직인다
  const ringRefs = useRef<(HTMLDivElement | null)[]>([]);
  const spotsRef = useRef<Spot[]>([]);
  const posRef = useRef<Pos | null>(null);
  const fromRef = useRef<{ spots: Spot[] } | null>(null);
  const holdRef = useRef(false); // 이번 넘김이 glide: false 라 말풍선을 NO_GLIDE_HOLD_MS 늦게 띄울지
  // 장막을 내린 넘김의 도착 단계 (화면이 바뀌는 넘김일 때만). 그 단계의 자리를 잡으면(ready) 걷힌다
  const [dimFor, setDimFor] = useState<number | null>(null);
  const dimRef = useRef<number | null>(null);
  const reduceMotionRef = useRef(reduceMotion);
  const [gliding, setGliding] = useState(false);
  useEffect(() => {
    spotsRef.current = spots;
    posRef.current = pos;
    reduceMotionRef.current = reduceMotion;
  });
  const router = useRouter();
  const { goHome } = useChat();
  // '이동·기다리기'가 다시 그릴 때마다 처음부터 시작하지 않게, 매번 새로 만들어지는 함수는 ref 로 본다
  const nav = useRef({ router, goHome });
  useEffect(() => {
    nav.current = { router, goHome };
  });

  const open = useCallback(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); // 휴대폰 키보드를 내린다
    setPos(null);
    setReady(false);
    setMentorsMissing(false);
    risen.current = false;
    fromRef.current = null;
    setStep(WELCOME);
  }, []);

  const finish = useCallback(() => {
    saveDone();
    sidebarShown.current = false;
    setSidebar(false);
    setStep(null);
    window.dispatchEvent(new Event(TOUR_DONE_EVENT));
  }, []);

  // 이전 단계 (멘토 단계를 건너뛰었으면 그 앞으로)
  const prevOf = useCallback(
    (from: number) => {
      let prev = from - 1;
      while (mentorsMissing && prev > 0 && MENTOR_STEPS.includes(prev)) prev -= 1;
      return prev;
    },
    [mentorsMissing],
  );

  const go = useCallback((next: number) => {
    if (!settledRef.current) return; // 말풍선이 사라지거나 나타나는 중이면 받지 않는다
    settledRef.current = false;
    // 지금 구멍 자리를 적어 둔다. 새 자리를 잡으면 스포트라이트가 여기서부터 미끄러져 간다.
    // 들어가거나 나오는 단계가 glide: false 면 적지 않는다 → 새 자리에 바로 생긴다 (말풍선만 떠오른다)
    const here = shownRef.current;
    const noGlide = [here, next].some((i) => i !== null && i >= 0 && TOUR_STEPS[i]?.glide === false);
    fromRef.current = reduceMotionRef.current || noGlide ? null : { spots: spotsRef.current };
    holdRef.current = noGlide && !reduceMotionRef.current;
    // 화면이 바뀌는 넘김이면 장막을 내리고, 화면은 말풍선이 사라진 뒤에 바꾼다 (아래 '이동·기다리기')
    const from = here !== null && here >= 0 ? TOUR_STEPS[here] : null;
    const to = TOUR_STEPS[next];
    const screenMoves = Boolean(from?.sidebar) !== Boolean(to?.sidebar) || (to !== undefined && window.location.pathname !== to.page);
    dimRef.current = screenMoves && !reduceMotionRef.current ? next : null;
    setDimFor(dimRef.current);
    setReady(false); // 옛 자리에서 옛 글 그대로 사라진다
    setStep(next);
  }, []);

  // 말풍선 글 바꾸기: 처음 열 때·'동작 줄이기'면 바로, 단계를 넘길 때는 옛 글이 다 사라진 뒤에
  useEffect(() => {
    if (step === null || shown === null || shown === step || reduceMotion) {
      setShown(step); // eslint-disable-line react-hooks/set-state-in-effect -- 넘김이 아닐 때는 기다리지 않는다
      return;
    }
    const timer = window.setTimeout(() => setShown(step), TIP_OUT_MS);
    return () => window.clearTimeout(timer);
  }, [step, shown, reduceMotion]);
  useEffect(() => {
    shownRef.current = shown;
  }, [shown]);

  // 여는 길: 같은 탭 새로고침 이어 하기, 개발용 ?tour=1, 다시 보기 신호.
  // 처음 방문 인트로(FirstVisitIntro, #67)가 도는 중이면 끝난 뒤에 연다 (afterIntro)
  useEffect(() => {
    const stop = afterIntro(() => {
      const resume = readSession();
      if (resume !== null) setStep(resume);
      else if (new URLSearchParams(window.location.search).get("tour") === "1") open();
    });
    window.addEventListener(TOUR_START_EVENT, open);
    return () => {
      stop();
      window.removeEventListener(TOUR_START_EVENT, open);
    };
  }, [open]);

  // 자리 잡기: 구멍과 말풍선 위치를 화면에서 잰다 (단계가 바뀌거나 화면 크기가 바뀔 때)
  const layout = useCallback(() => {
    if (step === null || !tipRef.current) return;
    const s = step === WELCOME ? null : TOUR_STEPS[step];
    const next = s ? s.holes(mobile).map(measure).filter((x): x is Spot => x !== null) : [];
    const tip = tipRef.current.getBoundingClientRect();
    if (!s) {
      // 시작 화면: 메인 화면의 노란 꾸로록 위에 말풍선 (돔은 구멍으로 밝게). 돔이 없으면 가운데
      const dome = measure({ targets: [{ tour: "kkuro-dome" }], shape: "circle", pad: 0 });
      if (dome) {
        const cx = dome.x + dome.w / 2;
        const left = Math.max(EDGE, Math.min(cx - tip.width / 2, window.innerWidth - tip.width - EDGE));
        const top = Math.max(EDGE, dome.y - WELCOME_ABOVE_DOME - TAIL - tip.height);
        setSpots([dome]);
        setPos({ left, top });
        setTailX(cx - left);
      } else {
        setSpots([]);
        setPos(placeTip(null, "below", tip.width, tip.height));
        setTailX(null);
      }
      setReady(true);
      return;
    }
    setTailX(null);
    setSpots(next);
    setPos(placeTip(next[0] ?? null, s.place(mobile), tip.width, tip.height));
    setReady(true);
  }, [step, mobile]);

  // 투어가 떠 있는 동안 <html data-tour-open> 을 붙인다. 가이드 귀퉁이의 '넘겨서 사용 가이드 보기' 말풍선이
  // 투어 말풍선과 겹쳐 보이지 않게 숨긴다 (globals.css). 투어를 닫으면 다시 보인다
  const tourOpen = step !== null;
  useEffect(() => {
    if (!tourOpen) return;
    const html = document.documentElement;
    html.setAttribute("data-tour-open", "");
    return () => html.removeAttribute("data-tour-open");
  }, [tourOpen]);

  // 단계가 바뀌면 지금 단계를 적어 둔다 (같은 탭 새로고침 때 이어 한다)
  useEffect(() => {
    if (step !== null) writeSession(step);
  }, [step]);

  // 이동·기다리기: 단계의 화면으로 옮기고, 비출 요소가 나타나면 자리를 잡는다
  const layoutRef = useRef(layout);
  useEffect(() => {
    layoutRef.current = layout;
  });
  useEffect(() => {
    if (step === null) return;
    const s = step === WELCOME ? null : TOUR_STEPS[step];
    // 다음 단계가 멘토 화면이면 목록과 화면 코드를 지금 미리 받아 둔다 (넘길 때 1~2초 멈추지 않게)
    if (TOUR_STEPS[step + 1]?.page === "/mentors" && window.location.pathname !== "/mentors") {
      prefetchMentors();
      nav.current.router.prefetch("/mentors");
    }
    // 다음 단계가 첫 화면이면 첫 화면 코드도 미리 받아 둔다 (멘토 화면 → 첫 화면 이동이 느려 장막이 길어지지 않게)
    if (TOUR_STEPS[step + 1]?.page === "/" && window.location.pathname !== "/") nav.current.router.prefetch("/");
    const switchScreen = () => {
      // 화면이 움직이는 넘김(사이드바를 열고 닫거나 다른 화면으로 감)이면 앞 단계의 구멍·테두리를 먼저 지운다.
      // 안 지우면 화면이 밀리는 동안 옛 자리(엉뚱한 곳)에 남아 있다가 새 자리로 툭 옮겨 가 버벅여 보였다.
      // 화면이 그대로인 넘김에서는 지우지 않는다 (금방 다시 그려져 막이 깜빡여 보인다)
      const wantSidebar = Boolean(s?.sidebar);
      if (wantSidebar !== sidebarShown.current || (s && window.location.pathname !== s.page)) setSpots([]);
      // 사이드바: 이 단계가 열어 두는 단계면 열고, 아니면 닫는다 (투어 전에 펼쳐져 있던 사이드바도 닫힌다)
      sidebarShown.current = wantSidebar;
      setSidebar(wantSidebar);
      if (s) {
        const here = window.location.pathname;
        if (s.page === "/mentors" && here !== "/mentors") nav.current.router.push("/mentors");
        // 첫 화면은 대화 전 화면이어야 한다 (입력창 감싸개 ask-form 은 대화 전 화면에만 있다)
        if (s.page === "/" && (here !== "/" || !document.querySelector('[data-tour="ask-form"]'))) {
          nav.current.goHome();
          nav.current.router.push("/");
        }
      }
      switched = true;
    };
    // 장막을 내린 넘김이면 말풍선이 사라지고 장막이 다 내려온 뒤에 화면을 바꾼다.
    // 바꾼 뒤 새 화면이 늦게 떠도 장막은 SCREEN_DIM_MAX_MS 뒤에 걷는다
    let switched = false;
    let liftTimer = 0;
    const dimmed = dimRef.current === step;
    const switchTimer = dimmed
      ? window.setTimeout(() => {
          switchScreen();
          liftTimer = window.setTimeout(() => setDimFor(null), SCREEN_DIM_MAX_MS);
        }, SCREEN_DIM_MS)
      : 0;
    if (!dimmed) switchScreen();
    const mentorStep = s?.page === "/mentors";
    const limit = mentorStep ? MENTOR_WAIT_MS : SCREEN_WAIT_MS;
    const first = s?.holes(window.innerWidth < 640)[0]?.targets[0]?.tour;
    const started = Date.now();
    let cancelled = false;
    let timer = 0;
    const settle = (delay = 0) =>
      window.setTimeout(
        () =>
          window.requestAnimationFrame(() => {
            if (cancelled) return;
            layoutRef.current();
            primaryRef.current?.focus({ preventScroll: true });
          }),
        delay,
      );
    const tick = () => {
      if (cancelled) return;
      const onPage = !s || window.location.pathname === s.page;
      // 말풍선 글이 새 단계로 바뀐 뒤에 잰다 (옛 글 크기로 자리를 잡지 않게)
      // 화면을 바꾼 뒤에 잰다 (장막을 내리는 동안 옛 화면에서 자리를 잡지 않게)
      if (switched && onPage && (!first || visibleTargets(first).length > 0) && shownRef.current === step) {
        if (mentorStep) window.scrollTo(0, 0);
        setWaiting(false);
        if (dimmed) setDimFor(null); // 새 화면이 떴다: 장막을 걷는다 (자리를 잡는 동안 같이 걷힌다)
        if (s?.sidebar) afterSidebarSlide(() => settle()); // 사이드바가 다 나온 순간 잰다
        else settle();
        return;
      }
      const waited = Date.now() - started;
      if (waited > limit) {
        setWaiting(false);
        if (mentorStep) {
          // 0명·실패·너무 느림: 멘토 단계를 건너뛰고 마지막(종이 귀퉁이) 단계로
          setMentorsMissing(true);
          setReady(false);
          setStep(MENTOR_STEPS[MENTOR_STEPS.length - 1] + 1);
        } else {
          settle(); // 있는 구멍만 그린다
        }
        return;
      }
      if (mentorStep && waited > MENTOR_LOADING_DELAY_MS) {
        // 기다리는 동안 말풍선 자리에 안내 문구 (구멍 없이 가운데)
        setWaiting(true);
        setSpots([]);
        const tip = tipRef.current?.getBoundingClientRect();
        if (tip) setPos(placeTip(null, "below", tip.width, tip.height));
      }
      timer = window.setTimeout(tick, TARGET_POLL_MS);
    };
    timer = window.setTimeout(tick, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      window.clearTimeout(switchTimer);
      window.clearTimeout(liftTimer);
    };
  }, [step]);

  // 화면 크기·스크롤이 바뀌면 다시 잰다
  useEffect(() => {
    if (step === null) return;
    let pending = 0;
    const onResize = () => {
      window.cancelAnimationFrame(pending);
      pending = window.requestAnimationFrame(layout);
    };
    window.addEventListener("resize", onResize);
    window.addEventListener("scroll", onResize, true);
    return () => {
      window.cancelAnimationFrame(pending);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", onResize, true);
    };
  }, [step, layout]);

  // 시작 화면: 자리를 잡은 순간(화면에 그리기 전) 말풍선이 꾸로록 쪽에서 톡 튀어나오고 어두운 막이 나타난다.
  // '동작 줄이기'면 움직이지 않는다
  useLayoutEffect(() => {
    if (step !== WELCOME || !ready || !pos || risen.current) return;
    risen.current = true;
    if (reduceMotion) return;
    tipRef.current?.animate(
      [
        { opacity: 0, transform: "translateY(16px) scale(0.6)" },
        { opacity: 1, transform: "translateY(-4px) scale(1.03)", offset: 0.7 },
        { opacity: 1, transform: "none" },
      ],
      { duration: POP_MS, delay: POP_DELAY_MS, easing: "ease-out", fill: "backwards" },
    );
    veilRef.current?.animate([{ opacity: 0 }, { opacity: 1 }], { duration: VEIL_FADE_MS, fill: "backwards" });
  }, [step, ready, pos, reduceMotion]);

  // 키보드: → 다음, ← 이전, Esc 건너뛰기. Tab 은 말풍선 안에서만
  useEffect(() => {
    if (step === null) return;
    function onKey(e: KeyboardEvent) {
      if (step === null) return;
      if (e.key === "Escape") {
        e.preventDefault();
        finish();
      } else if (e.key === "ArrowRight" && step !== WELCOME) {
        e.preventDefault();
        if (step === TOUR_STEPS.length - 1) finish();
        else go(step + 1);
      } else if (e.key === "ArrowLeft" && step > 0) {
        e.preventDefault();
        go(prevOf(step));
      } else if (e.key === "Tab" && tipRef.current) {
        const items = [...tipRef.current.querySelectorAll<HTMLElement>("button")];
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        const inside = tipRef.current.contains(document.activeElement);
        if (e.shiftKey && (document.activeElement === first || !inside)) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && (document.activeElement === last || !inside)) {
          e.preventDefault();
          first.focus();
        }
      }
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [step, finish, go, prevOf]);

  // 스포트라이트 옮기기: 새 자리를 잡은 순간(그리기 전) 누른 때의 구멍 자리에서 출발해, 구멍과 노란 테두리를
  // 한 프레임에서 같이 그린다 (React 를 거치지 않고 직접 그린다). 말풍선은 그동안 숨어 있다가 끝나면 떠오른다
  useLayoutEffect(() => {
    const from = fromRef.current;
    const veil = veilRef.current;
    if (!ready || !veil) return;
    if (!from) {
      // 미끄러지지 않는 넘김: 스포트라이트는 이미 새 자리에 있다. 말풍선만 조금 늦게 띄운다
      if (!holdRef.current) return;
      holdRef.current = false;
      setGliding(true); // 기다리는 동안 말풍선을 숨기고 버튼을 받지 않는다
      const timer = window.setTimeout(() => setGliding(false), NO_GLIDE_HOLD_MS);
      return () => {
        window.clearTimeout(timer);
        setGliding(false);
      };
    }
    fromRef.current = null;
    const toSpots = spots;
    const showRings = step !== WELCOME;
    const draw = (t: number) => {
      const e = easeInOut(t);
      const now = t >= 1 ? toSpots : tweenSpots(from.spots, toSpots, e);
      const mask = now.length ? maskStyle(now) : null;
      veil.style.setProperty("mask", mask ? String(mask.mask) : "");
      veil.style.setProperty("-webkit-mask", mask ? String(mask.mask) : "");
      ringRefs.current.forEach((ring, i) => {
        if (!ring) return;
        const s = showRings ? now[i] : undefined;
        const st = ringStyle(s);
        ring.style.display = s ? "" : "none";
        if (s) {
          ring.style.left = `${st.left}px`;
          ring.style.top = `${st.top}px`;
          ring.style.width = `${st.width}px`;
          ring.style.height = `${st.height}px`;
          ring.style.borderRadius = typeof st.borderRadius === "number" ? `${st.borderRadius}px` : String(st.borderRadius);
        }
      });
    };
    let raf = 0;
    const started = performance.now();
    const duration = step === 0 ? FIRST_GLIDE_MS : GLIDE_MS;
    const frame = (now: number) => {
      const t = Math.min(1, (now - started) / duration);
      draw(t);
      if (t < 1) raf = window.requestAnimationFrame(frame);
      else setGliding(false);
    };
    draw(0);
    setGliding(true); // 옮겨 가는 동안 말풍선을 숨기고 버튼을 받지 않는다
    raf = window.requestAnimationFrame(frame);
    return () => {
      // 도중에 화면 크기가 바뀌는 등으로 다시 잡으면 바로 끝 자리로
      window.cancelAnimationFrame(raf);
      draw(1);
      setGliding(false);
    };
  }, [ready, spots, step]);

  // 말풍선이 새 단계 글로 새 자리에 다 나타났는지 (멘토 목록을 기다리는 안내도 나타난 것으로 본다)
  const tipVisible = step !== null && shown === step && (ready || waiting) && !gliding;
  useEffect(() => {
    settledRef.current = tipVisible;
  }, [tipVisible]);

  if (step === null) return null;

  const view = shown ?? step; // 말풍선에 보이는 단계 (넘기는 동안 옛 단계)
  const current = view === WELCOME ? null : TOUR_STEPS[view];
  const total = TOUR_STEPS.length;
  const last = view === total - 1;
  // 말풍선 (A안과 같음): 자리는 안 보일 때만 바뀐다. 사라질 때는 불투명도만, 나타날 때는 불투명도 + 아래에서 떠오르기.
  // 글이 바뀐 뒤 아직 안 보일 때 TIP_RISE_PX 아래로 내려 두면(움직임 없이) 나타나면서 제자리로 올라온다
  const swapped = shown === step;
  const rise = !reduceMotion && step !== WELCOME && swapped && !tipVisible;
  const tipMotion: React.CSSProperties = reduceMotion
    ? {}
    : tipVisible
      ? { transition: `opacity ${TIP_IN_MS}ms ease-out, transform ${TIP_IN_MS}ms ease-out` }
      : swapped
        ? {}
        : { transition: `opacity ${TIP_OUT_MS}ms ease-in` };
  // 손가락으로 누르는 버튼은 휴대폰에서 44px (frontend/CLAUDE.md)
  const btn = "inline-flex h-11 items-center rounded-full text-sm font-bold sm:h-10";

  return (
    <div id="kkurolog-tour" data-step={step} className="fixed inset-0 z-[300]">
      {/* 클릭 막이: 투명. 뒤 화면(구멍 자리 포함)이 눌리지 않는다 */}
      <div className="absolute inset-0" aria-hidden="true" onPointerDown={(e) => e.preventDefault()} />
      {/* 어두운 막 + 구멍 */}
      <div
        ref={veilRef}
        aria-hidden="true"
        // 색은 잉크 네이비(--color-ink = rgba(11,37,89)) 38%. bg-[rgba(...)] 로 쓰면 빌드 CSS 에 클래스가 만들어지지 않아 막이 투명했다
        className={`pointer-events-none absolute inset-0 bg-ink/[0.38]${blur ? " backdrop-blur-[3px]" : ""}`}
        // 시작 화면은 자리(꾸로록 구멍)를 잡기 전에는 막을 그리지 않는다. 안 그러면 구멍 없는 막이
        // 한두 프레임 화면 전체(꾸로록 포함)를 덮었다가 사라진 뒤 다시 페이드인되어 '깜빡'으로 보인다
        style={{ ...(spots.length ? maskStyle(spots) : {}), ...(step === WELCOME && !ready ? { opacity: 0 } : {}) }}
      />
      {/* 스포트라이트 테두리 (시작 화면의 꾸로록 구멍에는 두르지 않는다) */}
      {/* 자리는 RING_SLOTS 개를 늘 두고 안 쓰는 건 숨긴다 (옮겨 가는 동안 구멍 수가 바뀌어도 같은 테두리가 움직이게) */}
      {Array.from({ length: RING_SLOTS }, (_, i) => (
        <div
          key={i}
          ref={(el) => {
            ringRefs.current[i] = el;
          }}
          aria-hidden="true"
          className="pointer-events-none absolute shadow-[0_0_0_3px_var(--color-accent),0_0_0_6px_rgba(247,222,95,.35)]"
          style={ringStyle(step !== WELCOME ? spots[i] : undefined)}
        />
      ))}
      {/* 장막: 화면이 바뀌는 넘김에서 잠깐 더 어둡게 덮는다 (구멍·테두리까지). 새 자리를 잡으면 걷힌다 */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-ink"
        style={{
          opacity: dimFor === step && !ready ? SCREEN_DIM_OPACITY : 0,
          transition: reduceMotion
            ? undefined
            : `opacity ${dimFor === step && !ready ? SCREEN_DIM_MS : SCREEN_LIFT_MS}ms ease-out`,
        }}
      />

      <div
        ref={tipRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="kkurolog-tour-title"
        aria-describedby="kkurolog-tour-body"
        className={`absolute w-[340px] max-w-[calc(100vw-32px)] rounded-2xl border-2 border-brand bg-surface px-5 pt-[18px] pb-3.5 text-ink shadow-[0_6px_16px_rgba(11,37,89,.12)] ${current ? "" : "sm:w-[360px]"}`}
        style={
          pos
            ? {
                left: pos.left,
                top: pos.top,
                opacity: tipVisible ? 1 : 0,
                transform: rise ? `translateY(${TIP_RISE_PX}px)` : undefined,
                ...tipMotion,
                transformOrigin: tailX !== null ? `${tailX}px 100%` : undefined,
              }
            : { left: 0, top: 0, opacity: 0 }
        }
      >
        {/* 첫 인사 말풍선 꼬리: 노란 꾸로록 쪽을 가리킨다 */}
        {current === null && tailX !== null && (
          <span
            aria-hidden="true"
            className="absolute -bottom-[13px] size-[22px] -translate-x-1/2 rotate-45 rounded-br-[4px] border-r-2 border-b-2 border-brand bg-surface"
            style={{ left: tailX }}
          />
        )}
        {current && waiting ? (
          // 멘토 목록을 기다리는 동안 (3단계라 건너뛰기 없음. 15초가 지나면 저절로 5단계로 간다)
          <div className="flex min-h-11 items-center">
            <p id="kkurolog-tour-title" role="status" className="text-[14.5px] text-body">
              {MENTOR_LOADING_TEXT}
              <span aria-hidden="true">…</span>
            </p>
            <span id="kkurolog-tour-body" className="sr-only">
              {total}단계 중 {view + 1}단계
            </span>
          </div>
        ) : current ? (
          <>
            <div className="mb-1.5 flex items-center justify-between">
              <div className="flex items-center gap-1" aria-hidden="true">
                {TOUR_STEPS.map((_, i) => (
                  <span
                    key={i}
                    className={`h-1.5 rounded-full ${i === view ? "w-4 bg-brand" : "w-1.5 bg-line"}${reduceMotion ? "" : " transition-[width] duration-300"}`}
                  />
                ))}
              </div>
              <span className="text-[12.5px] text-muted">
                <span className="sr-only">{total}단계 중 </span>
                {view + 1} / {total}
              </span>
            </div>
            <h3 id="kkurolog-tour-title" className="mt-0.5 mb-1.5 font-display text-xl text-brand">
              {current.title}
            </h3>
            <p id="kkurolog-tour-body" className="mb-2.5 text-[14.5px] leading-[1.65] break-keep text-body">
              {current.body(mobile)}
            </p>
            {/* 건너뛰기는 1단계에만 둔다. 2단계부터는 이전 · 다음(마지막은 "시작하기")만 */}
            <div className={`flex items-center ${view === 0 ? "justify-between" : "justify-end"}`}>
              {view === 0 && (
                <button type="button" onClick={finish} className={`${btn} px-1 font-medium text-muted`}>
                  건너뛰기
                </button>
              )}
              <div className="flex items-center gap-1">
                {view > 0 && (
                  <button type="button" onClick={() => go(prevOf(step))} className={`${btn} px-2.5 text-brand`}>
                    이전
                  </button>
                )}
                <button
                  ref={primaryRef}
                  type="button"
                  onClick={() => (last ? finish() : go(step + 1))}
                  className={`${btn} bg-brand px-5 text-white hover:bg-brand-dark`}
                >
                  {last ? "시작하기" : "다음"}
                </button>
              </div>
            </div>
          </>
        ) : (
          <>
            <h2 id="kkurolog-tour-title" className="mt-1 mb-2 font-display text-[26px] text-brand">
              {TOUR_WELCOME.title}
            </h2>
            <p id="kkurolog-tour-body" className="mb-4 text-[15px] leading-[1.65] break-keep text-body">
              {TOUR_WELCOME.body.map((line, i) => (
                <span key={i} className="block">
                  {line}
                </span>
              ))}
            </p>
            <div className="flex items-center justify-end gap-2">
              <button type="button" onClick={finish} className={`${btn} px-2 font-medium text-muted`}>
                건너뛰기
              </button>
              <button
                ref={primaryRef}
                type="button"
                onClick={() => go(0)}
                className={`${btn} bg-brand px-5 text-white hover:bg-brand-dark`}
              >
                둘러보기
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

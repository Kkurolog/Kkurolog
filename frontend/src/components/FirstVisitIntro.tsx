// 처음 방문한 사람에게만 한 번 보여주는 인트로 "빼꼼 꾸로록" (메인 화면 "/" 에서만, 약 2.5초)
// 흐름: 노트 줄 종이만 보임 → 아래에서 노란 돔(꾸로록)이 눈을 뜬 채 통통 올라와 메인 화면의 돔 자리에 앉음
//       → 한 번 깜빡, 좌우로 두리번 → 화면 요소가 나타남:
//         사이드바(data-intro="fade") 페이드인 + 가운데 글·입력창(data-intro="rise") 살짝 아래에서 떠오르며 페이드인 (같은 0.7초),
//         같은 순간 오른쪽 아래 가이드 귀퉁이도 펼쳐져 있다가 접히기 시작한다 (GuidePage 가 'kkurolog:intro-reveal' 신호를 받아 접음)
//   단, 온보딩 투어를 아직 안 봤으면(대부분의 처음 방문) 두리번 뒤 바로 첫 인사로 잇는다:
//         꾸로록 말풍선("꾸로록에 온 걸 환영해요!")이 뜨고 회색 막이 페이드인되며, 화면 요소도 같은 속도(GREET_FADE_MS)로 페이드인.
//         귀퉁이는 접힌 채로 같이 나타난다. 말풍선·막은 OnboardingTour 가 그린다 (TOUR_START_EVENT)
// 인트로 동안 화면 요소는 globals.css 가 숨겨 둔다 (html[data-first-visit] [data-intro] …). 바탕은 메인 화면의 노트 줄 그대로.
//
// '처음 방문'은 이 브라우저 기준이다: 방문 표시(VISITED_KEY)도 대화 기록도 없으면 처음으로 본다.
//  - 판단은 app/layout.tsx 의 <head> 작은 스크립트(FIRST_VISIT_SCRIPT)가 화면을 그리기 전에 한다.
//    처음이면 <html data-first-visit> 를 붙이고, globals.css 가 이 덮개를 처음부터 보이게 한다 (메인 화면이 먼저 번쩍 보이지 않게).
//  - 방문 표시는 학생 화면 어디든 한 번 열면 남긴다. 서버로 보내지 않는다.
//  - '동작 줄이기'를 켠 사람에게는 보여주지 않는다. 덮개를 누르거나 아무 키나 누르면 바로 건너뛴다.
"use client";

import { useEffect, useRef } from "react";
import { GREET_FADE_MS, TOUR_DONE_KEY, TOUR_START_EVENT, TOUR_VERSION } from "@/lib/tour";
import { KkuroEyes } from "./Kkuro";

export const VISITED_KEY = "kkurolog-visited";
const CHATS_KEY = "kkurolog-chats-v1"; // lib/useChat.ts 의 STORAGE_KEY (대화 기록이 있으면 이미 와 본 사람)

// <head> 에 넣는 스크립트 (React 보다 먼저 실행). 처음 방문 + 메인 화면 + 동작 줄이기 꺼짐이면 표시를 붙인다
export const FIRST_VISIT_SCRIPT = `try{if(location.pathname==="/"&&!localStorage.getItem("${VISITED_KEY}")&&!localStorage.getItem("${CHATS_KEY}")&&!matchMedia("(prefers-reduced-motion: reduce)").matches){document.documentElement.setAttribute("data-first-visit","")}}catch(e){}`;

export const INTRO_REVEAL_EVENT = "kkurolog:intro-reveal"; // GuidePage 가 이 신호에 귀퉁이를 접는다
const SOFT_OUT = "cubic-bezier(0.22, 1, 0.36, 1)"; // 빠르게 나와 부드럽게 멈춤
const APPEAR = 700; // 사이드바(페이드인)와 가운데 요소(떠오르기)가 함께 나타나는 시간 (ms). 귀퉁이도 같은 순간 접히기 시작
const BOUNCE = "cubic-bezier(0.34, 1.4, 0.64, 1)"; // 살짝 지나쳤다 돌아오는 '통통'
const EASE = "cubic-bezier(0.65, 0, 0.35, 1)";

export default function FirstVisitIntro() {
  const rootRef = useRef<HTMLDivElement>(null);
  const domeRef = useRef<HTMLDivElement>(null);
  const eyesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const html = document.documentElement;
    const showing = html.hasAttribute("data-first-visit");
    try {
      localStorage.setItem(VISITED_KEY, "1"); // 이 브라우저는 이제 와 본 곳
    } catch {
      /* 저장소를 못 쓰는 환경이면 다음에도 처음으로 보일 수 있다 (화면은 그대로 동작) */
    }
    if (!showing) return;

    const root = rootRef.current!;
    const dome = domeRef.current!;
    const eyesBox = eyesRef.current!;
    const animations: Animation[] = [];
    const timers: number[] = [];
    let done = false;

    // 온보딩 투어를 아직 안 봤는지 (봤으면 첫 인사 없이 원래대로 나타난다)
    function tourPending() {
      try {
        return localStorage.getItem(TOUR_DONE_KEY) !== TOUR_VERSION;
      } catch {
        return false;
      }
    }

    // 첫 인사로 잇기: 화면 요소(귀퉁이 포함)는 제자리에서 회색 막과 같은 속도로 페이드인, 귀퉁이는 접힌 채로.
    // 말풍선과 회색 막은 투어(OnboardingTour)가 같은 순간에 그린다
    function revealWithGreeting() {
      document.querySelectorAll<HTMLElement>("[data-intro], [data-intro-hide]").forEach((el) => {
        el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: GREET_FADE_MS, fill: "backwards" });
      });
      window.dispatchEvent(new CustomEvent(INTRO_REVEAL_EVENT, { detail: { instant: true } }));
      window.dispatchEvent(new Event(TOUR_START_EVENT));
    }

    // 화면 요소 나타내기: 숨김(CSS)을 풀고, 시작 모습(투명·살짝 아래)에서 애니메이션으로 제자리에
    function reveal() {
      document.querySelectorAll<HTMLElement>("[data-intro]").forEach((el) => {
        const rise = el.dataset.intro === "rise";
        el.animate(
          rise
            ? [{ opacity: 0, translate: "0 28px" }, { opacity: 1, translate: "0 0" }]
            : [{ opacity: 0 }, { opacity: 1 }],
          { duration: APPEAR, easing: SOFT_OUT, fill: "backwards" },
        );
      });
      // 가이드 귀퉁이도 같은 순간에 접히기 시작한다
      window.dispatchEvent(new Event(INTRO_REVEAL_EVENT));
    }

    function finish() {
      if (done) return;
      done = true;
      timers.forEach(clearTimeout);
      animations.forEach((a) => a.cancel());
      if (tourPending()) revealWithGreeting();
      else reveal();
      html.removeAttribute("data-first-visit");
      root.removeEventListener("pointerdown", finish);
      window.removeEventListener("keydown", finish);
    }
    root.addEventListener("pointerdown", finish);
    window.addEventListener("keydown", finish);

    // 메인 화면의 진짜 돔·눈 위치에 맞춰 덮개의 돔·눈을 놓는다 (끝나는 순간 그대로 이어지게)
    const realDome = document.querySelector<HTMLElement>("[data-kkuro-dome]");
    const realEyes = realDome?.querySelector("svg");
    if (!realDome || !realEyes) {
      finish();
      return;
    }
    const d = realDome.getBoundingClientRect();
    const e = realEyes.getBoundingClientRect();
    Object.assign(dome.style, { left: `${d.left}px`, top: `${d.top}px`, width: `${d.width}px`, height: `${d.height}px` });
    Object.assign(eyesBox.style, { left: `${e.left}px`, top: `${e.top}px`, width: `${e.width}px`, height: `${e.height}px` });
    dome.style.visibility = eyesBox.style.visibility = "visible";

    const rise = window.innerHeight - d.top + 40; // 화면 아래 밖에서 시작
    const up = [{ transform: `translateY(${rise}px)` }, { transform: "translateY(0)" }];
    animations.push(dome.animate(up, { duration: 650, delay: 200, easing: BOUNCE, fill: "both" }));
    animations.push(eyesBox.animate(up, { duration: 650, delay: 200, easing: BOUNCE, fill: "both" }));

    // 앉자마자 한 번 깜빡 → 좌우로 두리번
    const lids = eyesBox.querySelectorAll("svg > g > g");
    const pupils = eyesBox.querySelectorAll("circle");
    lids.forEach((lid) =>
      animations.push(
        lid.animate([{ transform: "scaleY(1)" }, { transform: "scaleY(0.06)", offset: 0.45 }, { transform: "scaleY(1)" }], {
          duration: 230,
          delay: 1000,
          easing: "ease-in-out",
        }),
      ),
    );
    pupils.forEach((p) =>
      animations.push(
        p.animate(
          [
            { translate: "0 0" },
            { translate: "-16px 4px", offset: 0.3 },
            { translate: "16px 4px", offset: 0.7 },
            { translate: "0 0" },
          ],
          { duration: 900, delay: 1350, easing: EASE },
        ),
      ),
    );

    // 두리번이 끝나면 화면 요소가 나타난다 (진짜 돔이 덮개의 돔과 같은 자리에서 이어받는다)
    timers.push(window.setTimeout(finish, 2300));

    return finish;
  }, []);

  return (
    <div ref={rootRef} aria-hidden="true" className="first-visit-intro fixed inset-0 z-[200] cursor-pointer">
      <div ref={domeRef} className="invisible absolute rounded-full bg-accent" />
      <div ref={eyesRef} className="invisible absolute">
        <KkuroEyes className="size-full" />
      </div>
    </div>
  );
}

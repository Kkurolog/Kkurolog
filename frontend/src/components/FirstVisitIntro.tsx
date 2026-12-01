// 처음 방문한 사람에게만 한 번 보여주는 인트로 "빼꼼 꾸로록" (메인 화면 "/" 에서만, 약 2.5초)
// 흐름: 노트 줄 종이만 보임 → 아래에서 노란 돔(꾸로록)이 눈을 뜬 채 통통 올라와 메인 화면의 돔 자리에 앉음
//       → 한 번 깜빡, 좌우로 두리번 → 종이가 스르르 사라지며 메인 화면이 나타남
//
// '처음 방문'은 이 브라우저 기준이다: 방문 표시(VISITED_KEY)도 대화 기록도 없으면 처음으로 본다.
//  - 판단은 app/layout.tsx 의 <head> 작은 스크립트(FIRST_VISIT_SCRIPT)가 화면을 그리기 전에 한다.
//    처음이면 <html data-first-visit> 를 붙이고, globals.css 가 이 덮개를 처음부터 보이게 한다 (메인 화면이 먼저 번쩍 보이지 않게).
//  - 방문 표시는 학생 화면 어디든 한 번 열면 남긴다. 서버로 보내지 않는다.
//  - '동작 줄이기'를 켠 사람에게는 보여주지 않는다. 덮개를 누르거나 아무 키나 누르면 바로 건너뛴다.
"use client";

import { useEffect, useRef } from "react";
import { KkuroEyes } from "./Kkuro";

export const VISITED_KEY = "kkurolog-visited";
const CHATS_KEY = "kkurolog-chats-v1"; // lib/useChat.ts 의 STORAGE_KEY (대화 기록이 있으면 이미 와 본 사람)

// <head> 에 넣는 스크립트 (React 보다 먼저 실행). 처음 방문 + 메인 화면 + 동작 줄이기 꺼짐이면 표시를 붙인다
export const FIRST_VISIT_SCRIPT = `try{if(location.pathname==="/"&&!localStorage.getItem("${VISITED_KEY}")&&!localStorage.getItem("${CHATS_KEY}")&&!matchMedia("(prefers-reduced-motion: reduce)").matches){document.documentElement.setAttribute("data-first-visit","")}}catch(e){}`;

const BOUNCE = "cubic-bezier(0.34, 1.4, 0.64, 1)"; // 살짝 지나쳤다 돌아오는 '통통'
const EASE = "cubic-bezier(0.65, 0, 0.35, 1)";

export default function FirstVisitIntro() {
  const rootRef = useRef<HTMLDivElement>(null);
  const paperRef = useRef<HTMLDivElement>(null);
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
    const paper = paperRef.current!;
    const dome = domeRef.current!;
    const eyesBox = eyesRef.current!;
    const animations: Animation[] = [];
    const timers: number[] = [];
    let done = false;

    function finish() {
      if (done) return;
      done = true;
      timers.forEach(clearTimeout);
      animations.forEach((a) => a.cancel());
      html.removeAttribute("data-first-visit");
      root.removeEventListener("pointerdown", finish);
      window.removeEventListener("keydown", finish);
    }
    root.addEventListener("pointerdown", finish);
    window.addEventListener("keydown", finish);

    // 메인 화면의 진짜 돔·눈 위치에 맞춰 덮개의 돔·눈을 놓는다 (끝나는 순간 그대로 이어지게)
    const realDome = document.querySelector<HTMLElement>("[data-kkuro-dome]");
    const realEyes = realDome?.querySelector("svg");
    const main = document.querySelector<HTMLElement>("main.paper-lines");
    if (!realDome || !realEyes) {
      finish();
      return;
    }
    const d = realDome.getBoundingClientRect();
    const e = realEyes.getBoundingClientRect();
    // 노트 줄을 메인 화면의 줄과 같은 높이에 맞춘다 (휴대폰은 위쪽 막대만큼 내려가 있다)
    if (main) paper.style.backgroundPosition = `0 ${main.getBoundingClientRect().top}px`;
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

    // 종이가 스르르 사라지며 메인 화면이 나타난다
    timers.push(
      window.setTimeout(() => {
        const fade = root.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 500, fill: "forwards" });
        animations.push(fade);
        fade.finished.then(finish).catch(() => {});
      }, 2200),
    );

    return finish;
  }, []);

  return (
    <div ref={rootRef} aria-hidden="true" className="first-visit-intro fixed inset-0 z-[200] cursor-pointer">
      <div ref={paperRef} className="paper-lines absolute inset-0 bg-canvas" />
      <div ref={domeRef} className="invisible absolute rounded-full bg-accent" />
      <div ref={eyesRef} className="invisible absolute">
        <KkuroEyes className="size-full" />
      </div>
    </div>
  );
}

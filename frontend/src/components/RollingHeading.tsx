// 대화 전 첫 화면의 큰 제목. 세 문구가 약 5초씩 번갈아 나온다.
// 바뀔 때는 글자가 왼쪽부터 하나씩 위아래로 뒤집히며 사라지고, 새 문구도 하나씩 뒤집히며 나타난다 (시안 C안).
// - 세 문구를 같은 칸에 겹쳐 두고 보이는 것만 바꾼다. 칸 크기는 가장 긴 문구에 맞춰지므로,
//   문구가 바뀌어도 아래 입력창이나 양옆 반짝이가 움직이지 않는다.
// - 노란 물결 밑줄은 문구마다 핵심 말 아래에 있고, 글자가 다 뒤집힌 뒤에 나타난다.
// - 화면 읽기 프로그램에는 첫 문구만 읽어 준다 (계속 바뀌는 글을 읽어 주면 시끄럽다).
// - 기기에서 '동작 줄이기'를 켠 사람에게는 첫 문구만 보여 주고 바꾸지 않는다.
"use client";

import { useEffect, useState } from "react";
import { useMediaQuery } from "@/lib/useMediaQuery";

// before + [밑줄 칠 말] + after. 휴대폰에서는 두 줄로 나눈다: 기본은 before 뒤, breakAfterUnderline 이면 밑줄 말 뒤 한 글자(조사) 다음
type Phrase = { before: string; underline: string; after: string; breakAfterUnderline?: boolean };

const PHRASES: Phrase[] = [
  { before: "무엇을 함께 ", underline: "고민해볼까요", after: "?" }, // 휴대폰: 무엇을 함께 / 고민해볼까요?
  { before: "선배의 ", underline: "어떤 경험", after: "이 궁금한가요?", breakAfterUnderline: true }, // 선배의 어떤 경험이 / 궁금한가요?
  { before: "어떤 ", underline: "진로 고민", after: "이 있나요?", breakAfterUnderline: true }, // 어떤 진로 고민이 / 있나요?
];

const HOLD_MS = 5000; // 한 문구가 머무는 시간
const CHAR_STAGGER_MS = 35; // 글자 하나하나가 뒤집히기 시작하는 간격
const OUT_MS = 300; // 글자 하나가 뒤집혀 사라지는 시간
const IN_DELAY_MS = 150; // 새 문구가 나타나기 시작하는 때 (사라지기 시작한 뒤)
const IN_MS = 350; // 글자 하나가 뒤집혀 나타나는 시간

type Mode = "still" | "in" | "out" | "hidden";

// 글자 애니메이션. 단어는 한 덩어리로 묶어 단어 중간에서 줄이 바뀌지 않게 한다
function Chars({ text, mode, start }: { text: string; mode: Mode; start: number }) {
  let k = start;
  return text.split(/(\s+)/).map((word, wi) => {
    if (word === "") return null;
    if (/^\s+$/.test(word)) {
      k += word.length;
      return " ";
    }
    return (
      <span key={wi} className="inline-block whitespace-nowrap">
        {[...word].map((ch, ci) => {
          const i = k++;
          const style =
            mode === "in"
              ? { animation: `char-flip-in ${IN_MS}ms ease-out ${IN_DELAY_MS + i * CHAR_STAGGER_MS}ms both` }
              : mode === "out"
                ? { animation: `char-flip-out ${OUT_MS}ms ease-in ${i * CHAR_STAGGER_MS}ms both` }
                : undefined;
          return (
            <span key={ci} className="inline-block" style={style}>
              {ch}
            </span>
          );
        })}
      </span>
    );
  });
}

function PhraseView({ phrase, mode }: { phrase: Phrase; mode: Mode }) {
  const underlineStart = phrase.before.length;
  const afterStart = underlineStart + phrase.underline.length;
  const total = afterStart + phrase.after.length;
  // 밑줄: 나타날 때는 글자가 거의 다 뒤집힌 뒤에, 사라질 때는 글자와 함께 바로
  const underlineStyle =
    mode === "in"
      ? { animation: `fade-in 300ms ease-out ${IN_DELAY_MS + total * CHAR_STAGGER_MS}ms both` }
      : mode === "out"
        ? { animation: `char-fade-out ${OUT_MS}ms ease-in both` }
        : undefined;
  const lineBreak = <br className="sm:hidden" />;
  return (
    <span aria-hidden="true" className={`col-start-1 row-start-1 [perspective:600px] ${mode === "hidden" ? "invisible" : ""}`}>
      <Chars text={phrase.before} mode={mode} start={0} />
      {!phrase.breakAfterUnderline && lineBreak}
      <span className="relative inline-block">
        <Chars text={phrase.underline} mode={mode} start={underlineStart} />
        <svg
          viewBox="0 0 233 15"
          aria-hidden="true"
          preserveAspectRatio="none"
          className="absolute -bottom-1 left-[-2%] h-[0.42em] w-[109%] text-accent sm:-bottom-3"
          style={underlineStyle}
        >
          <path
            d="M2 7.5c9-6 18-6 27 0s18 6 27 0 18-6 27 0 18 6 27 0 18-6 27 0 18 6 27 0 18-6 27 0 18 6 27 0 9 4 13 2"
            fill="none"
            stroke="currentColor"
            strokeWidth="4"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
      </span>
      {phrase.breakAfterUnderline ? (
        <>
          <Chars text={phrase.after.slice(0, 1)} mode={mode} start={afterStart} />{" "}
          {lineBreak}
          <Chars text={phrase.after.slice(1).trimStart()} mode={mode} start={afterStart + 1} />
        </>
      ) : (
        <Chars text={phrase.after} mode={mode} start={afterStart} />
      )}
    </span>
  );
}

export default function RollingHeading() {
  const reduceMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  // current: 지금 보이는 문구, previous: 막 사라지는 문구, turn: 바뀐 횟수 (같은 문구가 다시 와도 애니메이션이 새로 시작되게)
  const [state, setState] = useState({ current: 0, previous: -1, turn: 0 });

  useEffect(() => {
    if (reduceMotion) return;
    const id = setInterval(() => {
      setState((s) => ({ current: (s.current + 1) % PHRASES.length, previous: s.current, turn: s.turn + 1 }));
    }, HOLD_MS);
    return () => clearInterval(id);
  }, [reduceMotion]);

  const current = reduceMotion ? 0 : state.current;
  const animate = !reduceMotion && state.turn > 0;

  return (
    <>
      <span className="sr-only">
        {PHRASES[0].before}
        {PHRASES[0].underline}
        {PHRASES[0].after}
      </span>
      <span className="grid justify-items-center">
        {PHRASES.map((phrase, i) => {
          const mode: Mode =
            i === current ? (animate ? "in" : "still") : animate && i === state.previous ? "out" : "hidden";
          return <PhraseView key={`${i}-${mode === "hidden" ? "h" : state.turn}`} phrase={phrase} mode={mode} />;
        })}
      </span>
    </>
  );
}

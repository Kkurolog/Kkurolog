// 방금 받은 답변을 덩어리별로 차례차례 나타나게 하는 도우미.
// 한 글자씩 타자 치듯 쓰지 않고, 제목 → 비교 문장 → 선배 이름 줄 → 본문 문단 → 출처 순으로 덩어리마다
// 살짝 떠오르며 또렷해진다 (globals.css 의 chunk-in). 덩어리마다 STEP 만큼 늦게 시작한다.
// 이 화면에서 방금 받은 답변(useChat 의 freshReplyId)에만 쓴다. 저장된 지난 답변은 바로 다 보인다.
// '동작 줄이기'를 켠 사람에게는 motion-safe: 때문에 움직이지 않고 바로 다 보인다.
import type { CSSProperties } from "react";

export const REVEAL_STEP_MS = 160; // 덩어리 사이 간격

export type RevealProps = { className: string; style?: CSSProperties };

// index 번째 덩어리의 className·style. on 이 false 면 아무것도 붙이지 않는다
export function reveal(on: boolean, index: number): RevealProps {
  if (!on) return { className: "" };
  return {
    className: "motion-safe:animate-chunk-in",
    style: { animationDelay: `${index * REVEAL_STEP_MS}ms` },
  };
}

// 답변을 기다리는 동안 보여주는 표시: 눈 감은 꾸로록 + 통통 튀는 점 세 개 + '지금 하는 일' 한 줄 + 답이 올 자리의 뼈대.
// 진로 질문은 답이 오기까지 13~40초가 걸린다. 같은 문구만 계속 보이면 멈춘 것처럼 느껴져서 문구를 바꾼다.
// - backend 가 진행 단계를 알려 주면(/ask/stream → lib/api.ts AskProgress) 그 단계대로 바꾼다 (실제로 하는 일):
//     질문을 살펴보고 있어요 → ‘주제’ 이야기를 찾고 있어요 → 선배 2명의 글 3편을 찾았어요 → 선배 2명의 이야기를 정리하는 중이에요
// - 단계를 아직 받지 못했으면(연결이 느리거나 예전 backend) 화면의 타이머로만 바꾼다 (STAGES).
//   이때는 무엇을 하는 중인지 모르므로 "선배 글을 찾는 중"이라고 말하지 않는다. 인사·자기소개처럼 글을 찾지 않는 질문에도
//   "찾는 중"이 떴기 때문이다. "찾고 있어요"는 backend 가 searching 을 알려 줬을 때만 보인다.
// 문구 아래에는 답이 올 자리의 뼈대를 그린다 (components/AnswerSkeleton.tsx). 답이 오면 이 표시는 통째로 답변으로 바뀐다.
// 이 컴포넌트는 기다리는 동안에만 화면에 올라오므로, 올라온 순간부터 시간을 센다.
"use client";

import { useEffect, useState } from "react";
import type { PendingProgress } from "@/lib/useChat";
import AnswerSkeleton from "./AnswerSkeleton";
import { MiniKkuro } from "./Kkuro";

// 진행 단계를 받지 못할 때의 문구: [몇 초 뒤부터, 보여줄 문구]. 어떤 질문에도 맞는 말만 쓴다 (글을 찾는다고 짐작하지 않는다)
const STAGES: [number, string][] = [
  [0, "질문을 살펴보고 있어요"],
  [2, "답변을 생성하고 있어요"],
  [20, "조금만 더 기다려 주세요"],
];

const FOUND_SECONDS = 2.5; // "글 N편을 찾았어요"를 보여 주는 시간. 그 뒤 "정리하는 중이에요"로 바꾼다
const SLOW_SECONDS = 15; // 답을 쓰기 시작하고 이만큼 지나면 "조금만 더 기다려 주세요"

// 지금 보여 줄 문구. elapsed = 이 표시가 올라온 뒤 지난 초, now = 지금 시각(ms)
function stageText(progress: PendingProgress | null, elapsed: number, now: number): string {
  if (!progress) return STAGES.findLast(([seconds]) => elapsed >= seconds)![1];
  if (progress.stage === "searching") {
    return progress.topic ? `‘${progress.topic}’ 이야기를 찾고 있어요` : "선배들의 기록을 찾고 있어요";
  }
  if (progress.stage === "writing") {
    const writing = (now - progress.at) / 1000;
    const posts = progress.posts ?? 0;
    const seniors = progress.seniors ?? 0;
    const paragraph = progress.format === "paragraph";
    if (writing < FOUND_SECONDS) {
      return seniors > 1 && !paragraph
        ? `선배 ${seniors}명의 글 ${posts}편을 찾았어요`
        : `선배 글 ${posts}편을 찾았어요`;
    }
    if (writing >= SLOW_SECONDS) return "조금만 더 기다려 주세요";
    if (paragraph) return "찾은 방법을 모아 정리하는 중이에요";
    return seniors > 1 ? `선배 ${seniors}명의 이야기를 정리하는 중이에요` : "선배 이야기를 정리하는 중이에요";
  }
  return STAGES[0][1]; // start: 요청을 받았다 (질문 분석 중)
}

export default function LoadingStatus({ progress = null }: { progress?: PendingProgress | null }) {
  const [shownAt] = useState(() => Date.now());
  const [now, setNow] = useState(shownAt);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);

  const text = stageText(progress, (now - shownAt) / 1000, now);

  return (
    <div className="flex flex-col gap-3.5 motion-safe:animate-rise-in">
      <div className="flex items-end gap-3" role="status">
        <MiniKkuro mood="thinking" className="w-[72px] shrink-0" />
        <span className="flex shrink-0 gap-1.5 pb-1.5" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className="block size-2 rounded-full bg-brand motion-safe:animate-dot"
              style={{ animationDelay: `${i * 0.15}s` }}
            />
          ))}
        </span>
        {/* key 를 바꿔서 문구가 바뀔 때마다 살짝 떠오르게 한다 */}
        <p key={text} className="pb-0.5 text-[15px] break-keep text-muted motion-safe:animate-fade-in">
          {text}...
        </p>
      </div>
      <AnswerSkeleton progress={progress} />
    </div>
  );
}

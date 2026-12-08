// 답변 아래의 작은 좋아요·싫어요 버튼.
// - 선배 이야기로 답한 경우(answer)와 근거 부족(no_evidence)에만 보인다. 위기·감정 안내, 인사·소개, 일시 오류에는 보이지 않는다.
// - backend 가 이 답변을 저장하지 않았으면(logId 없음) 보이지 않는다.
// - 누르면 바로 저장하고 "고마워요"로 바뀐다. 한 번 누른 평가는 바꿀 수 없다.
// - 싫어요를 누르면 이유 4개가 나온다. 고르지 않아도 된다 (싫어요는 이미 저장됐다). 자유 입력은 없다.
// - 저장에 실패해도 대화는 그대로다. 버튼 자리에 짧은 안내만 남긴다.
// 누가 눌렀는지는 어디에도 남지 않는다 (backend/app/asklog/feedback.py).
"use client";

import { useState } from "react";
import { FEEDBACK_REASONS } from "@/lib/api";
import type { FeedbackRating, FeedbackReason } from "@/lib/api";
import type { RevealProps } from "@/lib/reveal";
import type { AssistantMessage } from "@/lib/types";
import { ThumbDownIcon, ThumbUpIcon } from "./icons";

type Props = {
  message: AssistantMessage;
  onRate: (rating: FeedbackRating, reason?: FeedbackReason) => void;
  appear?: RevealProps; // 방금 받은 답변이면 답변 글이 다 나타난 뒤에 나타난다 (lib/reveal.ts)
};

// 평가 버튼을 보여 줄 답변인지
export function canRate(message: AssistantMessage) {
  if (!message.logId || message.isError || message.temporaryError) return false;
  return message.answerType === "answer" || message.answerType === "no_evidence";
}

export default function AnswerFeedback({ message, onRate, appear }: Props) {
  // 방금 싫어요를 눌러 이유를 물어보는 중인지 (다시 열어 본 지난 대화에서는 묻지 않는다)
  const [askingReason, setAskingReason] = useState(false);
  if (!canRate(message)) return null;

  const rated = message.rating ?? null;
  if (message.ratingFailed) {
    return <p className="text-xs leading-5 text-muted">지금은 평가를 저장하지 못했어요.</p>;
  }

  const buttons: {
    rating: FeedbackRating;
    label: string;
    Icon: typeof ThumbUpIcon;
  }[] = [
    { rating: "up", label: "도움이 됐어요", Icon: ThumbUpIcon },
    { rating: "down", label: "아쉬워요", Icon: ThumbDownIcon },
  ];
  const showReasons = askingReason && rated === "down" && !message.ratingReason;

  return (
    <div
      className={`flex flex-col gap-2 text-xs leading-5 text-muted ${appear?.className ?? ""}`}
      style={appear?.style}
    >
      <div className="-ml-2.5 flex items-center gap-0.5 sm:-ml-2">
        {buttons.map(({ rating, label, Icon }) => (
          <button
            key={rating}
            type="button"
            aria-label={label}
            title={label}
            aria-pressed={rated === rating}
            disabled={rated !== null}
            onClick={() => {
              onRate(rating);
              setAskingReason(rating === "down");
            }}
            // 휴대폰에서는 손가락으로 누르기 쉽게 44px, 넓은 화면에서는 36px
            className={`inline-flex size-11 items-center justify-center rounded-full transition-colors sm:size-9 ${
              rated === rating
                ? "bg-sky text-brand"
                : rated !== null
                  ? "opacity-35"
                  : "hover:bg-sky hover:text-brand focus-visible:bg-sky focus-visible:text-brand"
            }`}
          >
            <Icon className="size-[18px]" />
          </button>
        ))}
        {rated !== null && (
          <span role="status" className="ml-1.5 motion-safe:animate-fade-in">
            고마워요.
          </span>
        )}
      </div>

      {showReasons && (
        <div className="flex flex-col gap-1.5 motion-safe:animate-fade-in">
          <p>어떤 점이 아쉬웠나요? 고르지 않아도 괜찮아요.</p>
          <ul className="flex flex-wrap gap-1.5">
            {FEEDBACK_REASONS.map(({ code, label }) => (
              <li key={code}>
                <button
                  type="button"
                  onClick={() => {
                    onRate("down", code);
                    setAskingReason(false);
                  }}
                  className="min-h-11 rounded-full border border-line bg-surface px-3.5 text-[13px] font-medium text-body hover:border-brand hover:bg-sky hover:text-brand focus-visible:border-brand focus-visible:bg-sky sm:min-h-8"
                >
                  {label}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// 답을 기다리는 동안 답이 올 자리에 미리 그리는 뼈대(스켈레톤). components/LoadingStatus.tsx 가 단계 문구 아래에 둔다.
// 모양은 backend 가 알려 주는 진행 단계(lib/api.ts AskProgress)를 따라 바뀐다:
//   - 아직 모름 (질문 분석 중, 1~2초)       : 짧은 회색 줄 3개
//   - 글을 찾기 시작 (searching, format)     : 답의 모양대로. 카드형 = 제목 + 선배 카드 1장 / 문단형 = 제목 + 문단 / 혼합형 = 제목 + 문단 + 카드
//   - 글을 찾음 (writing, seniors)           : 카드 수를 찾은 선배 수에 맞춘다 (최대 3장. 실제 카드는 이보다 적을 수 있다)
// 실제 답(components/AnswerCards.tsx)의 크기·간격과 비슷하게 그려서, 답이 오면 그 자리에 채워지는 것처럼 보이게 한다.
// 화면 읽기 프로그램에는 읽히지 않는다 (aria-hidden). 기다리는 중이라는 안내는 단계 문구(role="status")가 맡는다.
import type { CSSProperties } from "react";
import type { AskProgress } from "@/lib/api";

const BAR = "skeleton motion-safe:animate-shimmer"; // 회색 막대
const HL = "skeleton-hl motion-safe:animate-shimmer"; // 노란 막대 (답변 제목 자리)
const ROUND: CSSProperties = { borderRadius: 9999 }; // 아바타·출처 칩 자리

const MAX_CARDS = 3; // backend 가 답변 모델에 넘기는 글은 최대 3편 (backend/app/rag/config.py max_posts)

function Lines({ widths }: { widths: string[] }) {
  return (
    <div className="flex flex-col gap-[15px]">
      {widths.map((width, i) => (
        <div key={i} className={`h-3.5 ${BAR}`} style={{ width }} />
      ))}
    </div>
  );
}

// 답변 제목(형광펜 2줄) + 그 아래 회색 한 줄
function HeadSkeleton({ withCompare }: { withCompare: boolean }) {
  return (
    <div className="flex flex-col gap-2.5">
      <div className={`h-6 w-[86%] ${HL}`} />
      <div className={`h-6 w-[48%] ${HL}`} />
      {withCompare && <div className={`mt-1 h-4 w-[64%] ${BAR}`} />}
    </div>
  );
}

// 선배 카드 한 장 (아바타 + 이름 줄·해시태그 + 본문 3줄 + 출처 칩)
function CardSkeleton({ first }: { first: boolean }) {
  return (
    <div className="flex flex-col gap-5 motion-safe:animate-fade-in">
      {!first && <div className="h-0.5 bg-line" />}
      <div>
        <div className="flex items-center gap-3.5">
          <div className={`size-12 shrink-0 ${BAR}`} style={ROUND} />
          <div className="flex flex-1 flex-col gap-2">
            <div className={`h-4 w-[44%] ${BAR}`} />
            <div className={`h-3 w-[28%] ${BAR}`} />
          </div>
        </div>
        <div className="mt-5">
          <Lines widths={["100%", "93%", "58%"]} />
        </div>
        <div className={`mt-4 h-[34px] w-56 max-w-full ${BAR}`} style={ROUND} />
      </div>
    </div>
  );
}

export default function AnswerSkeleton({ progress }: { progress: AskProgress | null }) {
  const known = progress?.stage === "searching" || progress?.stage === "writing";
  if (!known) {
    // 아직 답의 모양을 모른다. 인사·잡담처럼 금방 끝나는 말도 많아서 작게만 그린다
    return (
      <div aria-hidden="true" className="motion-safe:animate-fade-in">
        <Lines widths={["88%", "72%", "46%"]} />
      </div>
    );
  }
  const format = progress.format ?? "cards"; // 의도 분석이 없는 설정이면 모양을 모른다 → 가장 흔한 카드형
  const seniors = progress.stage === "writing" ? (progress.seniors ?? 1) : 1;
  const cardCount = Math.min(Math.max(seniors, 1), MAX_CARDS);
  return (
    <div aria-hidden="true" className="flex flex-col">
      <HeadSkeleton withCompare={format !== "paragraph"} />
      {format !== "cards" && (
        // 문단형·혼합형의 문단 자리 (문단형은 3문단 + 맨 아래 출처 한 줄)
        <div className="mt-5 flex flex-col gap-6 motion-safe:animate-fade-in">
          <Lines widths={["100%", "96%", "42%"]} />
          {format === "paragraph" && (
            <>
              <Lines widths={["100%", "90%", "64%"]} />
              <Lines widths={["98%", "52%"]} />
              <div className={`h-3 w-[46%] ${BAR}`} />
            </>
          )}
        </div>
      )}
      {format !== "paragraph" && (
        <div className="mt-6 flex flex-col gap-5">
          {Array.from({ length: cardCount }, (_, i) => (
            <CardSkeleton key={i} first={i === 0} />
          ))}
        </div>
      )}
    </div>
  );
}

// 선배별 답변: 선배 한 명당 묶음 하나. (backend 응답의 structured 를 그린다)
//   headline  — 맨 위 큰 글씨, 굵기 600 (질문에 대한 한 문장 답). 아래쪽 절반에 노란 형광펜 띠
//               (result_line "선배 이야기 2개를 찾았어요" 칩은 디자인팀 확정안(C안)에서 뺐다. backend 는 그대로 보낸다)
//   compare   — 그 아래 회색 한 줄 (선배들이 무엇에서 갈리는지)
//   선배 묶음  — 바탕·상자 없이 글로. 묶음 사이는 구분선 하나 + 선배 아바타로 구분한다
//               (선배 사이에는 얇은 구분선 → Divider)
//   closing   — 맨 아래 (다음에 해 볼 것)
// 흰 상자나 색 바탕을 두지 않는다. 채팅 화면은 바탕 전체에 노트 줄을 깔지 않고, 선배 글 본문에만 줄을 긋는다 (C안, note-lines).
// 출처는 카드마다 그 카드 아래쪽에만 둔다. 답변 맨 아래에 따로 모으지 않는다 (같은 정보가 두 번 나오지 않게).
"use client";

import type { CSSProperties } from "react";
import type { AnswerCard, Source, StructuredAnswer } from "@/lib/api";
import { reveal } from "@/lib/reveal";
import SeniorAvatar from "./SeniorAvatar";

type Props = {
  answer: StructuredAnswer;
  onOpenSource: (source: Source) => void; // 카드의 출처를 눌렀을 때 (오른쪽 출처 패널이 열린다)
  sources?: Source[]; // 답변 전체의 출처. 정리형 답변(summary)일 때 맨 아래에 모아 보여 준다
  fresh?: boolean; // 방금 받은 답변인지. 참이면 덩어리별로 차례차례 나타난다 (lib/reveal.ts)
};

// 글 날짜를 읽기 쉽게. "2024-07-31" → "2024년 7월", "2021" → "2021년". 모양이 다르면 그대로 둔다.
export function formatSourceDate(date: string) {
  const match = /^(\d{4})(?:-(\d{1,2}))?/.exec(date);
  if (!match) return date;
  return match[2] ? `${match[1]}년 ${Number(match[2])}월` : `${match[1]}년`;
}

// 카드 아래쪽 출처 문구. 예: "#2024년 4월 글", 제목이 있으면 "#2024년 4월 글 · “글 제목”"
// 글 제목과 원문 주소는 backend 가 공개 등급 L3 글에만 보낸다 (제목과 원문에 졸업생 이름이 있어서, 익명 글에는 오지 않는다).
function cardSourceLabel(source: Source) {
  const when = source.date ? `#${formatSourceDate(source.date)} 글` : "#선배 글"; // 앞의 # 는 출처 표시
  const what = source.title ? `${when} · “${source.title}”` : when;
  // 본문에서 "선배 A"라고 부른 선배의 글이면 같은 라벨을 앞에 붙인다 (누구의 글인지 이어 볼 수 있게)
  return source.senior_label ? `${source.senior_label} · ${what}` : what;
}

// 인터뷰 당시의 상태(status_short, 예: "대학생 · 프로젝트 활동")를 해시태그로 바꾼다 → ["#대학생", "#프로젝트 활동"].
// 예전에 저장된 대화의 one_liner 처럼 긴 문장이면 # 를 붙이지 않고 그대로 한 줄로 둔다.
function statusTags(status: string): string[] {
  const parts = status
    .split(/\s*[·,]\s*/)
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length === 0 || parts.some((part) => part.length > 14)) return [status];
  return parts.map((part) => `#${part}`);
}

// 선배와 선배 사이의 구분선.
// 예전에는 노트 바탕 줄 하나를 굵게 만든 것처럼 바탕 줄 자리에 맞춰 앉혔는데,
// 이제 바탕 줄은 화면에 고정되고 글만 스크롤되므로(components/PaperLines.tsx) 맞출 수 없다. 보통 구분선으로 둔다.
function Divider() {
  return <div aria-hidden="true" className="h-0.5 bg-line" />;
}

// 출처 칩에 들어갈 글 정보. 예: "2024년 10월 「다음 선택을 하는 힘」". 날짜나 제목이 없으면 있는 것만 쓴다.
function chipSourceLabel(source: Source) {
  const when = source.date ? formatSourceDate(source.date) : null;
  const what = source.title ? `「${source.title}」` : null;
  return [when, what].filter(Boolean).join(" ") || "선배 글";
}

// 원문이 공개된 글(L3)의 출처 칩: "원문 보기 | 2024년 10월 「글 제목」 ↗"
// 디자인팀 확정안(C안): 흰 알약 + 1.5px 연한 파란 테두리 (그림자 없음). '원문 보기'는 굵게, 글 정보는 보통 굵기, 사이에 1px 세로 구분선.
// 글자 13px / 줄 20px / 위아래 7px / 왼쪽 16px·오른쪽 14px / 간격 8px / 구분선 높이 13px / 아이콘 12px.
// 마우스를 올리거나 키보드로 고르면(focus-visible): 바탕 #F4F8FE, 테두리 진하게, 글자 밑줄.
function SourceChip({ source, href }: { source: Source; href: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="group inline-flex max-w-full items-center gap-2 rounded-full border-[1.5px] border-c-chip-line bg-surface py-[7px] pr-3.5 pl-4 text-[13px] leading-5 text-c-blue transition-colors outline-none hover:border-c-blue hover:bg-chip-hover focus-visible:border-c-blue focus-visible:bg-chip-hover"
    >
      <span className="shrink-0 font-bold underline-offset-2 group-hover:underline group-focus-visible:underline">원문 보기</span>
      <span aria-hidden="true" className="h-[13px] w-px shrink-0 bg-c-chip-divider" />
      {/* 휴대폰처럼 좁은 화면에서 제목이 길면 두 줄이 되지 않게 끝을 "…"로 줄인다 (칩은 늘 한 줄 알약 모양) */}
      <span className="min-w-0 truncate underline-offset-2 group-hover:underline group-focus-visible:underline">
        {chipSourceLabel(source)}
      </span>
      {/* ↗ 아이콘. 새 탭으로 열린다는 표시라 화면 읽기 프로그램용 문구를 따로 둔다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/icons/arrow-up-right.svg" alt="" aria-hidden="true" width={12} height={12} className="size-3 shrink-0" />
      <span className="sr-only">(새 탭에서 열림)</span>
    </a>
  );
}

// 출처 목록. 선배 카드 아래와 정리형 답변 맨 아래에서 같이 쓴다.
// 원문이 공개된 글(L3)은 출처 칩(SourceChip), 원문 구간을 보여 주는 익명 글(L2)은 "#2024년 11월 글" 글자 링크(누르면 오른쪽 출처 패널),
// 원문을 보여 주지 않는 글(L1)은 같은 글자를 눌리지 않게 보여 준다.
export function SourceLinks({
  sources,
  onOpenSource,
  className = "",
  style,
}: {
  sources: Source[];
  onOpenSource: Props["onOpenSource"];
  className?: string;
  style?: CSSProperties;
}) {
  if (sources.length === 0) return null;
  return (
    <footer className={`flex flex-col items-start gap-2 text-xs leading-5 text-muted ${className}`} style={style}>
      {sources.map((source) => (
        <div key={source.interview_id} className="max-w-full">
          {source.visibility === "L3" && source.url ? (
            // 원문 주소가 있으면(공개 등급 L3): 출처 칩. 누르면 원문 글이 새 탭으로 열린다
            <SourceChip source={source} href={source.url} />
          ) : source.excerpt ? (
            // 원문 구간만 보여 주는 익명 글(L2): 누르면 오른쪽 출처 패널에 선배 말 구간이 열린다
            <button
              type="button"
              onClick={() => onOpenSource(source)}
              className="text-left underline-offset-4 hover:underline focus-visible:underline"
            >
              {cardSourceLabel(source)}
            </button>
          ) : (
            // 원문을 보여 주지 않는 글(L1): 열 것이 없어서 눌리지 않는 글자로만 보여 준다
            <span>{cardSourceLabel(source)}</span>
          )}
        </div>
      ))}
    </footer>
  );
}

// 카드 한 장이 몇 덩어리로 나타나는지: 이름 줄 + 본문 문단마다 + 출처
function cardChunks(card: AnswerCard) {
  return card.body.length + 2;
}

function Card({
  card,
  order,
  onOpenSource,
  fresh = false,
  start = 0,
}: {
  card: AnswerCard;
  order: number;
  onOpenSource: Props["onOpenSource"];
  fresh?: boolean; // 방금 받은 답변이면 덩어리별로 나타난다
  start?: number; // 이 카드의 첫 덩어리 순번 (lib/reveal.ts)
}) {
  // 카드 제목 앞에는 "선배 A" 라벨을 붙인다. (예전에 저장된 대화에는 라벨이 없어서 별명을 쓰고, 그것도 없으면 길 이름만 쓴다)
  const name = card.senior_label ?? (card.nickname ? `${card.nickname} 선배` : null);
  // 예전에 저장된 대화에는 status_short 가 없어서, 그때는 one_liner 를 그대로 보여 준다.
  const status = card.status_short ?? card.one_liner;

  return (
    // 바탕·상자 없이 그린다 (흰 상자는 노트 줄 바탕을 가려서 다른 답변과 어울리지 않는다).
    // 선배와 선배 사이에만 구분선을 둔다 (첫 번째 선배 위에는 두지 않는다).
    <li className="flex flex-col gap-5">
      {/* 구분선은 그 카드의 이름 줄과 함께 나타난다 */}
      {order > 1 && (
        <div {...reveal(fresh, start)}>
          <Divider />
        </div>
      )}
      <article>
        <header
          className={`flex items-center gap-3.5 ${reveal(fresh, start).className}`}
          style={reveal(fresh, start).style}
        >
          <SeniorAvatar order={order} />
          <div className="min-w-0">
            {/* 첫 줄: "선배 A · 창업을 꿈으로 키운 길". 라벨은 굵게, 길 이름은 보통 굵기 */}
            <h3 className="text-[17px] leading-7 break-keep text-ink">
              {name && (
                <>
                  <span className="font-bold">{name}</span>
                  <span aria-hidden="true" className="text-muted"> · </span>
                </>
              )}
              <span className={name ? "text-body" : "font-bold"}>{card.label}</span>
            </h3>
            {/* 둘째 줄: 그때의 상태를 회색 해시태그로 (C안). 인터뷰한 해는 '원문 보기' 칩에 이미 있어서 따로 쓰지 않는다 */}
            {status && (
              <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[13px] leading-6 text-c-gray">
                {statusTags(status).map((tag) => (
                  <span key={tag} className="break-keep">
                    {tag}
                  </span>
                ))}
              </p>
            )}
          </div>
        </header>

        {/* 본문 조각마다 문단 하나. 줄 노트(C안): 글 한 줄마다 아래에 연한 줄을 긋는다 (globals.css note-lines).
            줄 높이와 문단 사이 간격을 28px 로 같게 둬야 글자가 줄 위에 앉고, 문단 사이 빈 줄에도 줄이 이어진다 */}
        {/* 방금 받은 답변이면: 줄 노트 상자는 첫 문단과 함께 나타나고(줄만 먼저 보이지 않게), 그 뒤 문단은 하나씩 나타난다 */}
        <div
          className={`note-lines mt-4 flex flex-col gap-7 text-[15px] leading-7 break-keep text-ink ${reveal(fresh, start + 1).className}`}
          style={reveal(fresh, start + 1).style}
        >
          {card.body.map((piece, i) => (
            <p key={i} {...(i > 0 ? reveal(fresh, start + 1 + i) : {})}>
              {piece}
            </p>
          ))}
        </div>

        <SourceLinks
          sources={card.sources}
          onOpenSource={onOpenSource}
          className={`mt-3 ${reveal(fresh, start + 1 + card.body.length).className}`}
          style={reveal(fresh, start + 1 + card.body.length).style}
        />
      </article>
    </li>
  );
}

// 답변 제목 (C안). 글자 아래쪽 절반에 노란 형광펜 띠를 깐다.
// 띠는 글자 높이의 50%~90% 구간이고 좌우로 5px 더 나온다. 여러 줄로 넘어가도 줄마다 띠가 붙는다
// (box-decoration-clone = box-decoration-break: clone → 줄마다 바탕·여백을 따로 그린다).
function Headline({ text, fresh = false }: { text: string; fresh?: boolean }) {
  const r = reveal(fresh, 0); // 제목은 늘 첫 덩어리
  return (
    <h2 className={`mb-1 text-[22px] leading-8 font-semibold break-keep ${r.className}`} style={r.style}>
      <span className="-mx-[5px] box-decoration-clone bg-[linear-gradient(transparent_50%,var(--color-c-highlight)_50%,var(--color-c-highlight)_90%,transparent_90%)] px-[5px]">
        {text}
      </span>
    </h2>
  );
}

// 머리말 바로 아래의 작은 제목 ("대신 ~ 이야기가 있어요."). 머리말(22px, 굵기 600)과 본문(15px, 굵기 400) 사이인 17px·굵기 500 으로 그린다. (불러오는 굵기는 400·500·600·700 뿐이다)
function SubHeadline({ text, fresh = false, index = 1 }: { text?: string | null; fresh?: boolean; index?: number }) {
  if (!text) return null;
  const r = reveal(fresh, index);
  return (
    <p className={`mt-1 text-[17px] leading-7 font-medium break-keep text-ink ${r.className}`} style={r.style}>
      {text}
    </p>
  );
}

// reveal() 결과에 원래 className 을 붙인다
function withClass(r: ReturnType<typeof reveal>, className: string) {
  return { className: `${className} ${r.className}`.trim(), style: r.style };
}

// 방금 받은 답변이 모두 나타나기까지의 덩어리 수 (아래 AnswerCards 가 순번을 매기는 순서와 같게 센다).
// 답변 아래에 붙는 것(멘토 카드·예시 질문·평가 버튼)은 이 순번부터 나타난다 (components/ChatMessageView.tsx)
export function revealCount(answer: StructuredAnswer) {
  const summary = answer.summary ?? [];
  const head = (answer.headline ? 1 : 0) + (answer.sub_headline ? 1 : 0);
  if (summary.length > 0 && answer.cards.length === 0) {
    return head + summary.length + (answer.closing ? 1 : 0) + 1; // 마지막 1: 출처
  }
  const cards = answer.cards.reduce((sum, card) => sum + cardChunks(card), 0);
  return head + (answer.compare ? 1 : 0) + summary.length + cards + (answer.closing ? 1 : 0);
}

export default function AnswerCards({ answer, onOpenSource, sources = [], fresh = false }: Props) {
  const summary = answer.summary ?? [];
  // 덩어리 순번: 제목(0) → 작은 제목 → 비교 문장 → 공통 문단 → 카드마다(이름 줄·본문·출처) → 맺음말 (revealCount 와 같은 순서)
  const subIndex = answer.headline ? 1 : 0;
  const bodyStart = subIndex + (answer.sub_headline ? 1 : 0); // 제목들 다음 첫 덩어리
  const at = (index: number) => reveal(fresh, index);
  // 문단형 답변: 방법·팁을 묻는 질문. 선배별로 나누지 않고 문단 글로 보여 주고, 출처는 맨 아래에 모은다
  // (카드도 함께 있으면 혼합형이다 → 아래에서 문단을 카드 위에 그린다)
  if (summary.length > 0 && answer.cards.length === 0) {
    return (
      <section className="flex flex-col text-ink">
        {answer.headline && <Headline text={answer.headline} fresh={fresh} />}
        <SubHeadline text={answer.sub_headline} fresh={fresh} index={subIndex} />
        <div className="mt-4 flex flex-col gap-3 text-[15px] leading-[1.7] break-keep">
          {summary.map((paragraph, i) => (
            <p key={i} {...at(bodyStart + i)}>
              {paragraph}
            </p>
          ))}
          {answer.closing && <p {...at(bodyStart + summary.length)}>{answer.closing}</p>}
        </div>
        <SourceLinks
          sources={sources}
          onOpenSource={onOpenSource}
          {...withClass(at(bodyStart + summary.length + (answer.closing ? 1 : 0)), "mt-4")}
        />
      </section>
    );
  }

  // 카드형·혼합형: 비교 문장 → 공통 문단 → 카드마다 → 맺음말
  const summaryStart = bodyStart + (answer.compare ? 1 : 0);
  const cardStarts: number[] = [];
  let next = summaryStart + summary.length;
  for (const card of answer.cards) {
    cardStarts.push(next);
    next += cardChunks(card);
  }
  const closingIndex = next;

  return (
    <section className="flex flex-col text-ink">
      {answer.headline && <Headline text={answer.headline} fresh={fresh} />}
      <SubHeadline text={answer.sub_headline} fresh={fresh} index={subIndex} />
      {answer.compare && <p {...withClass(at(bodyStart), "text-[15px] leading-6 text-muted")}>{answer.compare}</p>}

      {/* 혼합형: 선배들에게 공통된 방법을 먼저 문단으로 보여 주고, 아래에 선배별 카드를 둔다 */}
      {summary.length > 0 && (
        <div className="mt-4 flex flex-col gap-3 text-[15px] leading-[1.7] break-keep">
          {summary.map((paragraph, i) => (
            <p key={i} {...at(summaryStart + i)}>
              {paragraph}
            </p>
          ))}
        </div>
      )}

      <ul className="mt-5 flex flex-col gap-5">
        {answer.cards.map((card, i) => (
          <Card
            key={card.id}
            card={card}
            order={i + 1}
            onOpenSource={onOpenSource}
            fresh={fresh}
            start={cardStarts[i]}
          />
        ))}
      </ul>

      {answer.closing && (
        <div {...withClass(at(closingIndex), "mt-5 flex flex-col gap-5")}>
          <Divider />
          <p className="text-[15px] leading-[1.7] text-ink">{answer.closing}</p>
        </div>
      )}
    </section>
  );
}

// 선배별 답변: 선배 한 명당 묶음 하나. (backend 응답의 structured 를 그린다)
//   headline  — 맨 위 큰 글씨, 굵기 600 (질문에 대한 한 문장 답). 아래쪽 절반에 노란 형광펜 띠
//               (result_line "선배 이야기 2개를 찾았어요" 칩은 디자인팀 확정안(C안)에서 뺐다. backend 는 그대로 보낸다)
//   compare   — 그 아래 회색 한 줄 (선배들이 무엇에서 갈리는지)
//   선배 묶음  — 바탕·상자 없이 글로. 묶음 사이는 구분선 하나 + 선배 아바타로 구분한다
//               (선배 사이에는 얇은 구분선 → Divider)
//   closing   — 맨 아래 (다음에 해 볼 것)
// 흰 상자나 색 바탕을 두지 않는다. 다른 답변처럼 노트 줄 바탕 위에 글만 올린다 (디자인 통일).
// 출처는 카드마다 그 카드 아래쪽에만 둔다. 답변 맨 아래에 따로 모으지 않는다 (같은 정보가 두 번 나오지 않게).
"use client";

import type { AnswerCard, Source, StructuredAnswer } from "@/lib/api";
import { SENIOR_EYES_SRC } from "@/lib/avatar";

type Props = {
  answer: StructuredAnswer;
  onOpenSource: (source: Source) => void; // 카드의 출처를 눌렀을 때 (오른쪽 출처 패널이 열린다)
  sources?: Source[]; // 답변 전체의 출처. 정리형 답변(summary)일 때 맨 아래에 모아 보여 준다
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

// 선배 아바타 (C안). 48px 파스텔 민무늬 원 안에 꾸로록 눈(senior-eyes.svg)을 꽉 차게 넣는다.
// 바탕색은 선배 순서대로 연노랑 → 민트 → 연보라를 돌려 쓴다. 사람 일러스트(avatar-0X.svg)는 쓰지 않는다.
// 바로 옆 제목에 내용이 있으니 화면 읽기 프로그램에는 읽히지 않게 한다 (alt="", aria-hidden).
const SENIOR_CIRCLE = ["bg-pastel-yellow", "bg-pastel-mint", "bg-pastel-purple"];

function CardAvatar({ order }: { order: number }) {
  const circle = SENIOR_CIRCLE[(Math.max(1, order) - 1) % SENIOR_CIRCLE.length];
  return (
    <span aria-hidden="true" className={`flex size-12 shrink-0 items-center justify-center overflow-hidden rounded-full ${circle}`}>
      {/* 작은 SVG 파일이라 next/image 의 최적화가 필요 없다 → 일반 img 를 쓴다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={SENIOR_EYES_SRC} alt="" aria-hidden="true" width={48} height={48} className="size-full" />
    </span>
  );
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
// Figma '꾸로록 출처 버튼 시안' > 출처 칩 (최종). 흰 알약 모양 + 옅은 그림자.
// 마우스를 올리거나 키보드로 고르면(focus-visible): 바탕 #F4F8FE, 그림자 진하게, 글자 밑줄.
// 크기는 본문보다 한 단계 작게 (Figma '출처 칩 크기 비교 · 권장'): 글자 = 본문의 약 85%, 높이 = 본문 글자의 약 2배.
// 꾸로록 본문 15px 기준 → 글자 13px / 높이 30px(위아래 6px + 줄 18px) / 좌우 여백 13px / 간격 7px / 구분선 11px / 아이콘 12px.
// (디자인 CSS 는 font-size: 0.85em; padding: 0.45em 1em 인데, 칩을 감싼 footer 가 12px 라서 em 대신 px 로 적었다.
//  본문 글자 크기를 바꾸면 여기 숫자도 같은 비율로 바꾼다.)
function SourceChip({ source, href }: { source: Source; href: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="group inline-flex max-w-full items-center gap-[7px] rounded-full bg-surface px-[13px] py-1.5 text-[13px] leading-[18px] text-chip-ink shadow-[0_2px_8px_rgba(20,41,84,0.10)] transition-[background-color,box-shadow] outline-none hover:bg-chip-hover hover:shadow-[0_3px_12px_rgba(20,41,84,0.16)] focus-visible:bg-chip-hover focus-visible:shadow-[0_3px_12px_rgba(20,41,84,0.16)]"
    >
      <span className="shrink-0 font-bold underline-offset-2 group-hover:underline group-focus-visible:underline">원문 보기</span>
      <span aria-hidden="true" className="shrink-0 text-[11px] font-light text-chip-divider">
        |
      </span>
      {/* 휴대폰처럼 좁은 화면에서 제목이 길면 두 줄이 되지 않게 끝을 "…"로 줄인다 (칩은 늘 한 줄 알약 모양) */}
      {/* 줄 높이가 18px 이라 밑줄을 2px 아래에 긋는다 (더 내리면 truncate 칸 밖으로 나가 잘린다) */}
      <span className="min-w-0 truncate font-medium underline-offset-2 group-hover:underline group-focus-visible:underline">
        {chipSourceLabel(source)}
      </span>
      {/* ↗ 아이콘 (Figma 에서 내보낸 그대로). 새 탭으로 열린다는 표시라 화면 읽기 프로그램용 문구를 따로 둔다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/icons/arrow-up-right.svg" alt="" aria-hidden="true" width={12} height={12} className="size-3 shrink-0" />
      <span className="sr-only">(새 탭에서 열림)</span>
    </a>
  );
}

// 출처 목록. 선배 카드 아래와 정리형 답변 맨 아래에서 같이 쓴다.
// 원문이 공개된 글은 출처 칩(SourceChip), 익명 글은 "#2024년 11월 글" 글자 링크(누르면 오른쪽 출처 패널)로 보여 준다.
export function SourceLinks({
  sources,
  onOpenSource,
  className = "",
}: {
  sources: Source[];
  onOpenSource: Props["onOpenSource"];
  className?: string;
}) {
  if (sources.length === 0) return null;
  return (
    <footer className={`flex flex-col items-start gap-2 text-xs leading-5 text-muted ${className}`}>
      {sources.map((source) => (
        <div key={source.interview_id} className="max-w-full">
          {source.visibility === "L3" && source.url ? (
            // 원문 주소가 있으면(공개 등급 L3): 출처 칩. 누르면 원문 글이 새 탭으로 열린다
            <SourceChip source={source} href={source.url} />
          ) : (
            // 원문 주소가 없으면(익명 글): 예전처럼 오른쪽 출처 패널을 연다 ("원문이 공개되지 않아요" 안내)
            <button
              type="button"
              onClick={() => onOpenSource(source)}
              className="text-left underline-offset-4 hover:underline focus-visible:underline"
            >
              {cardSourceLabel(source)}
            </button>
          )}
        </div>
      ))}
    </footer>
  );
}

function Card({ card, order, onOpenSource }: { card: AnswerCard; order: number; onOpenSource: Props["onOpenSource"] }) {
  // 카드 제목 앞에는 "선배 A" 라벨을 붙인다. (예전에 저장된 대화에는 라벨이 없어서 별명을 쓰고, 그것도 없으면 길 이름만 쓴다)
  const name = card.senior_label ?? (card.nickname ? `${card.nickname} 선배` : null);
  // 예전에 저장된 대화에는 status_short 가 없어서, 그때는 one_liner 를 그대로 보여 준다.
  const status = card.status_short ?? card.one_liner;

  return (
    // 바탕·상자 없이 그린다 (흰 상자는 노트 줄 바탕을 가려서 다른 답변과 어울리지 않는다).
    // 선배와 선배 사이에만 구분선을 둔다 (첫 번째 선배 위에는 두지 않는다).
    <li className="flex flex-col gap-5">
      {order > 1 && <Divider />}
      <article>
        <header className="flex items-center gap-3.5">
          <CardAvatar order={order} />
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

        {/* 본문 조각마다 문단 하나 (조각 사이 12px). 두 줄짜리 문장이라 점(·) 목록으로 그리지 않는다 */}
        <div className="mt-4 flex flex-col gap-3 text-[15px] leading-[1.7] break-keep text-ink">
          {card.body.map((piece, i) => (
            <p key={i}>{piece}</p>
          ))}
        </div>

        <SourceLinks sources={card.sources} onOpenSource={onOpenSource} className="mt-3" />
      </article>
    </li>
  );
}

// 답변 제목 (C안). 글자 아래쪽 절반에 노란 형광펜 띠를 깐다.
// 띠는 글자 높이의 50%~90% 구간이고 좌우로 5px 더 나온다. 여러 줄로 넘어가도 줄마다 띠가 붙는다
// (box-decoration-clone = box-decoration-break: clone → 줄마다 바탕·여백을 따로 그린다).
function Headline({ text }: { text: string }) {
  return (
    <h2 className="mb-1 text-[22px] leading-8 font-semibold break-keep">
      <span className="-mx-[5px] box-decoration-clone bg-[linear-gradient(transparent_50%,var(--color-c-highlight)_50%,var(--color-c-highlight)_90%,transparent_90%)] px-[5px]">
        {text}
      </span>
    </h2>
  );
}

// 머리말 바로 아래의 작은 제목 ("대신 ~ 이야기가 있어요."). 머리말(22px, 굵기 600)과 본문(15px, 굵기 400) 사이인 17px·굵기 500 으로 그린다. (불러오는 굵기는 400·500·600·700 뿐이다)
function SubHeadline({ text }: { text?: string | null }) {
  if (!text) return null;
  return <p className="mt-1 text-[17px] leading-7 font-medium break-keep text-ink">{text}</p>;
}

export default function AnswerCards({ answer, onOpenSource, sources = [] }: Props) {
  const summary = answer.summary ?? [];
  // 문단형 답변: 방법·팁을 묻는 질문. 선배별로 나누지 않고 문단 글로 보여 주고, 출처는 맨 아래에 모은다
  // (카드도 함께 있으면 혼합형이다 → 아래에서 문단을 카드 위에 그린다)
  if (summary.length > 0 && answer.cards.length === 0) {
    return (
      <section className="flex flex-col text-ink">
        {answer.headline && <Headline text={answer.headline} />}
        <SubHeadline text={answer.sub_headline} />
        <div className="mt-4 flex flex-col gap-3 text-[15px] leading-[1.7] break-keep">
          {summary.map((paragraph, i) => (
            <p key={i}>{paragraph}</p>
          ))}
          {answer.closing && <p>{answer.closing}</p>}
        </div>
        <SourceLinks sources={sources} onOpenSource={onOpenSource} className="mt-4" />
      </section>
    );
  }

  return (
    <section className="flex flex-col text-ink">
      {answer.headline && <Headline text={answer.headline} />}
      <SubHeadline text={answer.sub_headline} />
      {answer.compare && <p className="text-[15px] leading-6 text-muted">{answer.compare}</p>}

      {/* 혼합형: 선배들에게 공통된 방법을 먼저 문단으로 보여 주고, 아래에 선배별 카드를 둔다 */}
      {summary.length > 0 && (
        <div className="mt-4 flex flex-col gap-3 text-[15px] leading-[1.7] break-keep">
          {summary.map((paragraph, i) => (
            <p key={i}>{paragraph}</p>
          ))}
        </div>
      )}

      <ul className="mt-5 flex flex-col gap-5">
        {answer.cards.map((card, i) => (
          <Card key={card.id} card={card} order={i + 1} onOpenSource={onOpenSource} />
        ))}
      </ul>

      {answer.closing && (
        <div className="mt-5 flex flex-col gap-5">
          <Divider />
          <p className="text-[15px] leading-[1.7] text-ink">{answer.closing}</p>
        </div>
      )}
    </section>
  );
}

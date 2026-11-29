// 관리자 '학생 질문' (주소 "/admin/questions"). 질문 기록(ask_logs)을 보기만 한다. 수정·삭제는 없다.
// 위: 기간(최근 7일·30일·전체) → 요약 숫자 타일 → 탭(답하지 못한 질문 · 전체 · 싫어요) + 답변 종류 + '민감 기록 보기' → 표(10개씩) → 쪽 번호.
// - 기본 탭은 '답하지 못한 질문' = 근거 부족 + 주제를 직접 다루지 못함 + 싫어요 + 일시 오류.
// - 민감 기록(위기·감정 안내가 나간 줄)은 '민감 기록 보기'를 켰을 때만 목록에 나오고, 그때도 글은 가려져 있다.
//   줄을 눌러 상세 창(QuestionDetailModal)을 열어야 내용이 보인다. (backend 가 목록 응답에서 글을 지워서 준다)
// - demo 줄(RAG 를 끈 채 로컬에서 한 테스트)은 backend 가 목록·요약에서 뺀다.
// 필터·쪽·열린 기록은 주소(?days=&tab=&type=&sensitive=&page=&open=)에 남긴다 (새로고침·뒤로 가기에도 그대로).
"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import QuestionDetailModal from "@/components/admin/QuestionDetailModal";
import { AdminPage, ErrorNotice, PageTitle, Pagination, rowLink, tableWrap, td, th } from "@/components/admin/ui";
import { ThumbDownIcon, ThumbUpIcon } from "@/components/icons";
import {
  AdminApiError,
  ANSWER_TYPE_LABEL,
  fetchQuestions,
  fetchQuestionSummary,
  formatDateTime,
  formatSeconds,
  PAGE_SIZE,
  type Paged,
  type QuestionAnswerType,
  type QuestionDays,
  type QuestionItem,
  type QuestionSummary,
} from "@/lib/adminApi";
import { FEEDBACK_REASONS } from "@/lib/api";

const NOTICE = "이름 없이 저장된 기록이에요. 누가 물었는지는 알 수 없어요. 화면을 밖에 공유하지 마세요.";

const PERIODS: { value: QuestionDays; param: string | null; label: string }[] = [
  { value: 7, param: null, label: "최근 7일" }, // 기본값은 주소에 적지 않는다
  { value: 30, param: "30", label: "최근 30일" },
  { value: null, param: "all", label: "전체" },
];

type Tab = "unanswered" | "all" | "down";
const TABS: { value: Tab; label: string }[] = [
  { value: "unanswered", label: "답하지 못한 질문" },
  { value: "all", label: "전체" },
  { value: "down", label: "싫어요" },
];

const ANSWER_TYPES: QuestionAnswerType[] = ["answer", "no_evidence", "off_topic", "safety"];

const chip = (active: boolean) =>
  `h-9 rounded-full border px-4 text-[13px] transition-colors ${
    active ? "border-brand bg-brand font-bold text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"
  }`;

export default function QuestionsPage() {
  // useSearchParams 를 쓰는 화면은 Suspense 로 감싸야 한다 (Next.js 규칙)
  return (
    <Suspense fallback={null}>
      <Questions />
    </Suspense>
  );
}

function Questions() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const period = PERIODS.find((p) => p.param === params.get("days")) ?? PERIODS[0];
  const days = period.value;
  const tab: Tab = (["all", "down"] as const).find((t) => t === params.get("tab")) ?? "unanswered";
  const answerType = ANSWER_TYPES.find((t) => t === params.get("type")) ?? null;
  const showSensitive = params.get("sensitive") === "1";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const openId = params.get("open");

  const [list, setList] = useState<{ key: string; data?: Paged<QuestionItem>; error?: string } | null>(null);
  const [summary, setSummary] = useState<{ key: string; data?: QuestionSummary; error?: string } | null>(null);

  // 주소의 일부만 바꾼다 (값이 null 이면 지움)
  const setQuery = useCallback(
    (next: Partial<Record<"days" | "tab" | "type" | "sensitive" | "page" | "open", string | null>>) => {
      const q = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(next)) {
        if (v === null || v === undefined) q.delete(k);
        else q.set(k, v);
      }
      const s = q.toString();
      router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
    },
    [params, pathname, router],
  );

  // 표 내용 (필터·쪽이 바뀔 때마다)
  const listKey = `${days}-${tab}-${answerType}-${showSensitive}-${page}`;
  useEffect(() => {
    let alive = true;
    fetchQuestions({
      days,
      answerType,
      rating: tab === "down" ? "down" : null,
      unanswered: tab === "unanswered",
      includeSensitive: showSensitive,
      page,
    })
      .then((data) => alive && setList({ key: listKey, data }))
      .catch(
        (err) => alive && setList({ key: listKey, error: err instanceof AdminApiError ? err.message : "질문 기록을 불러오지 못했어요." }),
      );
    return () => {
      alive = false;
    };
  }, [days, tab, answerType, showSensitive, page, listKey]);

  // 요약 숫자 (기간이 바뀔 때마다)
  const summaryKey = String(days);
  useEffect(() => {
    let alive = true;
    fetchQuestionSummary(days)
      .then((data) => alive && setSummary({ key: summaryKey, data }))
      .catch(
        (err) => alive && setSummary({ key: summaryKey, error: err instanceof AdminApiError ? err.message : "요약을 불러오지 못했어요." }),
      );
    return () => {
      alive = false;
    };
  }, [days, summaryKey]);

  const current = list?.key === listKey ? list : null;
  const stats = summary?.key === summaryKey ? summary.data : undefined;
  const closeDetail = useCallback(() => setQuery({ open: null }), [setQuery]);

  return (
    <>
      <AdminPage>
        <PageTitle
          sub={NOTICE}
          action={
            <div role="group" aria-label="기간" className="flex shrink-0 flex-wrap justify-end gap-1.5">
              {PERIODS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  aria-pressed={p === period}
                  onClick={() => setQuery({ days: p.param, page: null })}
                  className={chip(p === period)}
                >
                  {p.label}
                </button>
              ))}
            </div>
          }
        >
          학생 질문
        </PageTitle>

        <SummaryTiles stats={stats} error={summary?.key === summaryKey ? summary.error : undefined} />

        {/* 탭 + 답변 종류 + 민감 기록 보기 */}
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <div role="group" aria-label="질문 거르기" className="flex flex-wrap gap-2">
            {TABS.map((t) => {
              const count = stats && { unanswered: stats.unanswered, all: null, down: stats.thumbs_down }[t.value];
              return (
                <button
                  key={t.value}
                  type="button"
                  aria-pressed={tab === t.value}
                  onClick={() => setQuery({ tab: t.value === "unanswered" ? null : t.value, page: null })}
                  className={chip(tab === t.value)}
                >
                  {t.label}
                  {count != null && (
                    <span aria-label={`${count}건`} className={`ml-1.5 font-bold ${tab === t.value ? "text-white/80" : "text-muted"}`}>
                      {count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-[13px] text-body">
              <span className="sr-only sm:not-sr-only">답변 종류</span>
              <select
                value={answerType ?? ""}
                onChange={(e) => setQuery({ type: e.target.value || null, page: null })}
                className="h-9 rounded-full border border-line bg-surface px-3 text-[13px] text-ink focus-visible:border-brand focus-visible:outline-none"
              >
                <option value="">전체</option>
                {ANSWER_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {ANSWER_TYPE_LABEL[t]}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex h-9 cursor-pointer items-center gap-2 text-[13px] text-body">
              <input
                type="checkbox"
                checked={showSensitive}
                onChange={(e) => setQuery({ sensitive: e.target.checked ? "1" : null, page: null })}
                className="size-4 accent-brand"
              />
              민감 기록 보기
            </label>
          </div>
        </div>

        {current?.error && <ErrorNotice message={current.error} />}

        {!current?.error && (
          <div className={tableWrap}>
            <table className="w-full min-w-[760px] table-fixed">
              <colgroup>
                <col className="w-[140px]" />
                <col />
                <col className="w-[190px]" />
                <col className="w-[64px]" />
                <col className="w-[72px]" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col" className={th}>물은 시각</th>
                  <th scope="col" className={th}>질문</th>
                  <th scope="col" className={th}>답변</th>
                  <th scope="col" className={th}>평가</th>
                  <th scope="col" className={`${th} text-right`}>걸린 시간</th>
                </tr>
              </thead>
              <tbody>
                {!current && (
                  <tr className="border-t border-line">
                    <td colSpan={5} className={`${td} text-center text-muted`}>
                      불러오는 중…
                    </td>
                  </tr>
                )}
                {current?.data?.items.length === 0 && (
                  <tr className="border-t border-line">
                    <td colSpan={5} className={`${td} text-center text-muted`}>
                      {answerType === "safety" && !showSensitive
                        ? "위기 안내는 민감 기록이에요. '민감 기록 보기'를 켜면 나와요."
                        : tab === "unanswered"
                          ? "이 기간에는 답하지 못한 질문이 없어요."
                          : "해당하는 기록이 없어요."}
                    </td>
                  </tr>
                )}
                {current?.data?.items.map((item) => (
                  <tr
                    key={item.id}
                    tabIndex={0}
                    aria-selected={openId === item.id}
                    onClick={() => setQuery({ open: item.id })}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setQuery({ open: item.id });
                      }
                    }}
                    className={`${rowLink} ${openId === item.id ? "bg-sky" : ""}`}
                  >
                    <td className={`${td} text-body tabular-nums`}>{formatDateTime(item.created_at)}</td>
                    <td className={`${td} truncate`}>
                      {item.sensitive ? (
                        // 민감 기록: 목록에는 글이 오지 않는다. 눌러서 열어야 보인다
                        <span className="flex items-center gap-2">
                          <SensitivePill />
                          <span className="truncate text-muted">글은 가려져 있어요. 눌러서 열면 보여요.</span>
                        </span>
                      ) : (
                        <span title={item.question ?? undefined}>{item.question}</span>
                      )}
                    </td>
                    <td className={`${td} truncate`}>
                      <AnswerSummary item={item} />
                    </td>
                    <td className={td}>
                      <RatingMark rating={item.rating} reason={item.rating_reason} />
                    </td>
                    <td className={`${td} text-right text-body tabular-nums`}>{formatSeconds(item.total_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {current?.data && (
          <Pagination page={page} total={current.data.total} pageSize={PAGE_SIZE} onChange={(p) => setQuery({ page: p === 1 ? null : String(p) })} />
        )}
      </AdminPage>

      {openId && <QuestionDetailModal id={openId} onClose={closeDetail} />}
    </>
  );
}

// ---------------------------------------------------------------- 요약 숫자
const percent = (rate: number | null) => (rate == null ? "—" : `${Math.round(rate * 100)}%`);
const count = (n: number) => n.toLocaleString("ko-KR");

// 숫자 타일 8개 (휴대폰 2칸, 넓은 화면 4칸). 색으로 뜻을 나누지 않는다: 숫자는 글자색, 설명은 옅은 글자색.
// 비율의 분모는 '선배 글을 찾은 질문'이다 (인사·소개·잡담·위기 안내는 뺀다).
function SummaryTiles({ stats, error }: { stats?: QuestionSummary; error?: string }) {
  if (error) {
    return (
      <div className="mb-5">
        <ErrorNotice message={error} />
      </div>
    );
  }
  const s = stats;
  const tiles: { label: string; value: React.ReactNode; sub: string }[] = [
    { label: "질문 수", value: s ? count(s.total) : "…", sub: s ? `선배 글을 찾은 질문 ${count(s.searched)}` : " " },
    { label: "선배 이야기로 답함", value: s ? percent(s.answered_rate) : "…", sub: s ? `${count(s.answered)} / ${count(s.searched)}` : " " },
    {
      label: "근거 부족",
      value: s ? percent(s.no_evidence_rate) : "…",
      sub: s ? `${count(s.no_evidence)} / ${count(s.searched)} · 일시 오류 ${count(s.temporary_error)}` : " ",
    },
    { label: "주제를 직접 못 다룸", value: s ? count(s.topic_indirect) : "…", sub: "가까운 이야기로 대신 답함" },
    {
      label: "평가",
      value: s ? (
        <span className="flex items-center gap-3">
          <span className="flex items-center gap-1" aria-label={`좋아요 ${s.thumbs_up}건`}>
            <ThumbUpIcon className="size-4 text-muted" />
            {count(s.thumbs_up)}
          </span>
          <span className="flex items-center gap-1" aria-label={`싫어요 ${s.thumbs_down}건`}>
            <ThumbDownIcon className="size-4 text-muted" />
            {count(s.thumbs_down)}
          </span>
        </span>
      ) : (
        "…"
      ),
      sub: "좋아요 · 싫어요",
    },
    { label: "응답 시간 중앙값", value: s ? formatSeconds(s.median_ms) : "…", sub: "선배 이야기로 답한 질문" },
    {
      label: "토큰 합계",
      value: s ? count(s.input_tokens + s.output_tokens) : "…",
      sub: s ? `입력 ${count(s.input_tokens)} · 출력 ${count(s.output_tokens)}` : " ",
    },
    { label: "위기 안내", value: s ? count(s.crisis) : "…", sub: s ? `민감 기록 ${count(s.sensitive)}` : " " },
  ];
  return (
    <dl className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
      {tiles.map((tile) => (
        <div key={tile.label} className="flex min-w-0 flex-col gap-0.5 rounded-2xl border border-line bg-surface px-4 py-3">
          <dt className="truncate text-[12px] text-muted">{tile.label}</dt>
          <dd className="text-[20px] leading-7 font-bold text-ink tabular-nums">{tile.value}</dd>
          <dd className="truncate text-[11px] leading-4 text-muted" title={tile.sub}>
            {tile.sub}
          </dd>
        </div>
      ))}
    </dl>
  );
}

// ---------------------------------------------------------------- 표의 작은 조각
function SensitivePill() {
  return (
    <span className="inline-flex h-6 shrink-0 items-center rounded-full bg-butter px-2.5 text-[12px] font-bold whitespace-nowrap text-ink">
      민감
    </span>
  );
}

// 답변 종류 + 눈여겨볼 표시 (주제 간접 · 더 전할 이야기 없음)
function AnswerSummary({ item }: { item: QuestionItem }) {
  const flags = [item.topic_indirect && "주제 간접", item.no_more && "더 없음"].filter((f): f is string => Boolean(f));
  return (
    <span className="flex items-center gap-1.5">
      <span className={item.answer_type === "answer" ? "text-ink" : "font-bold text-ink"}>
        {item.temporary_error ? "일시 오류" : ANSWER_TYPE_LABEL[item.answer_type]}
      </span>
      {flags.map((flag) => (
        <span key={flag} className="rounded-full border border-line px-2 text-[11px] leading-5 whitespace-nowrap text-body">
          {flag}
        </span>
      ))}
    </span>
  );
}

function RatingMark({ rating, reason }: { rating: QuestionItem["rating"]; reason: string | null }) {
  if (!rating) return <span className="text-line">—</span>;
  const reasonLabel = FEEDBACK_REASONS.find((r) => r.code === reason)?.label;
  const label = rating === "up" ? "좋아요" : reasonLabel ? `싫어요: ${reasonLabel}` : "싫어요";
  const Icon = rating === "up" ? ThumbUpIcon : ThumbDownIcon;
  return (
    <span title={label} aria-label={label} className="inline-flex items-center text-brand">
      <Icon className="size-[18px]" />
    </span>
  );
}

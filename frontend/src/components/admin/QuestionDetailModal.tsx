// 학생 질문 상세 창(모달). '학생 질문' 목록에서 줄을 누르면 뜬다. 보기 전용이다.
// 모양은 문의 상세 창(InquiryDetailModal)과 같다: 720px + 파란 테두리, 휴대폰에서는 아래에서 올라오는 시트. X·바깥 배경·Esc 로 닫는다.
// 내용: 질문 → 답변(고정 문구면 종류만) → 평가 → 전달된 글(별명·글 번호·점수) → 분석 결과 → 걸린 시간·토큰 → 그때의 설정값.
// 민감 기록(위기·감정)은 목록에서는 가려져 있고, 이 창을 열어야 글이 보인다.
// 이름 없이 저장된 기록이지만 학생의 말이다. 어디에도 로그로 남기지 않는다. 전달된 글은 별명과 글 번호만 보여 준다 (실명 없음).
"use client";

import { useEffect, useRef, useState } from "react";
import {
  AdminApiError,
  ANSWER_TYPE_LABEL,
  fetchQuestion,
  fixedReplyLabel,
  formatDateTime,
  formatSeconds,
  type QuestionDetail,
} from "@/lib/adminApi";
import { FEEDBACK_REASONS } from "@/lib/api";
import { FIELD_TAGS, PATH_TAGS } from "@/lib/tags";
import { CloseIcon, ThumbDownIcon, ThumbUpIcon } from "../icons";
import { ErrorNotice } from "./ui";

type Props = {
  id: string;
  onClose: () => void;
};

const rowPad = "px-5 py-4 sm:px-8 sm:py-5";

const INTENT_LABEL: Record<string, string> = {
  greeting: "인사",
  about_service: "꾸로록에 대한 질문",
  career_question: "진로·거캠 질문",
  mentor_request: "멘토 요청",
  smalltalk: "잡담",
  unclear: "막연한 고민",
  out_of_scope: "답변 범위 밖 질문",
};
const QUESTION_TYPE_LABEL: Record<string, string> = {
  how_to: "방법·팁",
  choice: "선택·경로",
  experience: "경험 탐색",
  mixed: "혼합",
  compare: "비교·판단",
};
const FORMAT_LABEL: Record<string, string> = { paragraph: "문단형", cards: "카드형", mixed: "문단 + 카드" };
const STEP_LABEL: [string, string][] = [
  ["intent", "의도 분석"],
  ["retrieve", "검색"],
  ["context", "앞뒤 조각 붙이기"],
  ["generate", "답변 생성"],
];
const SETTING_LABEL: Record<string, string> = {
  top_k: "찾는 조각 수",
  max_posts: "전달하는 글 수",
  similarity_floor: "유사도 하한",
  neighbor_window: "앞뒤 조각",
  tag_reserved_posts: "태그 자리 수",
  tag_top_k: "태그 조각 수",
  tag_similarity_floor: "태그 유사도 하한",
  embedding_model: "임베딩 모델",
  claude_model: "답변 모델",
  claude_effort: "답변 모델 effort",
  intent_model: "의도 분석 모델",
};

export default function QuestionDetailModal({ id, onClose }: Props) {
  // 어떤 기록의 결과인지 같이 기억해서, 다른 기록을 열면 이전 내용 대신 '불러오는 중'을 보여준다
  const [result, setResult] = useState<{ id: string; data?: QuestionDetail; error?: string } | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    fetchQuestion(id)
      .then((data) => alive && setResult({ id, data }))
      .catch((err) => alive && setResult({ id, error: err instanceof AdminApiError ? err.message : "기록을 불러오지 못했어요." }));
    return () => {
      alive = false;
    };
  }, [id]);

  // 열리면 창 자체에 초점
  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  // Esc 로 닫기 + 창이 열려 있는 동안 뒤 화면은 스크롤되지 않게
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, [onClose]);

  const current = result?.id === id ? result : null;
  const d = current?.data;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-ink/50 motion-safe:animate-fade-in sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="question-title"
        className="relative flex h-[92dvh] w-full max-w-[720px] flex-col overflow-hidden rounded-t-3xl border-2 border-b-0 border-brand bg-surface motion-safe:animate-slide-up sm:h-[720px] sm:max-h-[calc(100dvh-32px)] sm:rounded-3xl sm:border-b-2 sm:motion-safe:animate-pop-in focus:outline-none"
        onClick={(e) => e.stopPropagation()}
      >
        {/* 머리: 답변 종류·표시·시각 + 질문 글, 오른쪽 X */}
        <div className="flex items-start justify-between gap-3 px-5 pt-5 pb-4 sm:gap-4 sm:px-8 sm:pt-7 sm:pb-6">
          <div className="flex min-w-0 flex-col gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
              {d && <Tag strong>{d.temporary_error ? "일시 오류" : ANSWER_TYPE_LABEL[d.answer_type]}</Tag>}
              {d?.sensitive && <Tag butter>민감</Tag>}
              {d?.topic_indirect && <Tag>주제 간접</Tag>}
              {d?.no_more && <Tag>더 없음</Tag>}
              {d?.is_follow_up && <Tag>이어지는 질문</Tag>}
              {d && <span>{formatDateTime(d.created_at)}</span>}
            </div>
            <h2 id="question-title" className="text-lg font-bold break-words whitespace-pre-wrap text-ink sm:text-xl">
              {d ? d.question : "질문 기록"}
            </h2>
            {d?.standalone_question && (
              <p className="text-[13px] leading-5 text-muted">
                앞 질문과 합쳐 이렇게 이해했어요: <span className="text-body">{d.standalone_question}</span>
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="inline-flex size-11 shrink-0 items-center justify-center rounded-xl text-brand hover:bg-sky"
          >
            <CloseIcon className="size-6" />
          </button>
        </div>

        {/* 본문 (길면 이 안에서만 스크롤) */}
        <div className="min-h-0 flex-1 overflow-y-auto border-t border-brand/15 pb-[env(safe-area-inset-bottom)]">
          {!current && <p className={`${rowPad} text-[15px] text-muted`}>불러오는 중…</p>}
          {current?.error && (
            <div className={rowPad}>
              <ErrorNotice message={current.error} />
            </div>
          )}

          {d && (
            <>
              <section className={`flex flex-col gap-2 ${rowPad}`}>
                <h3 className="text-[15px] font-bold text-ink">답변</h3>
                {d.answer ? (
                  <p className="text-[15px] leading-relaxed whitespace-pre-wrap text-ink">{d.answer}</p>
                ) : (
                  <p className="text-[14px] leading-6 text-body">
                    고정 문구로 답했어요: <span className="font-bold text-ink">{fixedReplyLabel(d.fixed_reply)}</span>
                    <br />
                    <span className="text-[12px] text-muted">고정 문구는 글을 다시 저장하지 않고 종류만 남겨요.</span>
                  </p>
                )}
              </section>

              <dl className="divide-y divide-brand/15 border-t border-brand/15">
                <InfoRow label="평가">
                  {d.rating ? (
                    <span className="flex flex-wrap items-center gap-2">
                      {d.rating === "up" ? <ThumbUpIcon className="size-[18px] text-brand" /> : <ThumbDownIcon className="size-[18px] text-brand" />}
                      {d.rating === "up" ? "좋아요" : "싫어요"}
                      {d.rating_reason && <> · {FEEDBACK_REASONS.find((r) => r.code === d.rating_reason)?.label ?? d.rating_reason}</>}
                      <span className="text-[13px] text-muted">{formatDateTime(d.rated_at)}</span>
                    </span>
                  ) : (
                    <span className="text-muted">누르지 않음</span>
                  )}
                </InfoRow>
                <InfoRow label="이해한 내용">
                  {[
                    d.intent && (INTENT_LABEL[d.intent] ?? d.intent),
                    d.question_type && d.answer_type === "answer" && `질문 유형: ${QUESTION_TYPE_LABEL[d.question_type] ?? d.question_type}`,
                    d.answer_format && `답의 모양: ${FORMAT_LABEL[d.answer_format] ?? d.answer_format}`,
                    d.emotional_state && d.emotional_state !== "none" && `감정 단계: ${d.emotional_state}`,
                  ]
                    .filter(Boolean)
                    .join(" · ") || <span className="text-muted">분석하지 않음</span>}
                </InfoRow>
                {d.user_context && <InfoRow label="학생이 밝힌 상황">{d.user_context}</InfoRow>}
                <InfoRow label="걸린 시간">
                  {formatSeconds(d.total_ms)}
                  {STEP_LABEL.some(([key]) => d.timings[key] != null) && (
                    <span className="mt-1 block text-[13px] text-muted">
                      {STEP_LABEL.filter(([key]) => d.timings[key] != null)
                        .map(([key, label]) => `${label} ${formatSeconds(d.timings[key])}`)
                        .join(" · ")}
                    </span>
                  )}
                </InfoRow>
                <InfoRow label="토큰">
                  {d.input_tokens == null && d.output_tokens == null ? (
                    <span className="text-muted">모델을 부르지 않음</span>
                  ) : (
                    <>
                      입력 {(d.input_tokens ?? 0).toLocaleString("ko-KR")} · 출력 {(d.output_tokens ?? 0).toLocaleString("ko-KR")}
                      <span className="mt-1 block text-[13px] text-muted">
                        {[d.answer_model && `답변: ${d.answer_model}`, d.intent_model && `의도 분석: ${d.intent_model}`].filter(Boolean).join(" · ")}
                      </span>
                    </>
                  )}
                </InfoRow>
              </dl>

              <section className={`flex flex-col gap-3 border-t border-brand/15 ${rowPad}`}>
                <h3 className="text-[15px] font-bold text-ink">전달된 글</h3>
                {(d.career_paths.length > 0 || d.career_fields.length > 0) && (
                  <p className="text-[13px] text-muted">
                    질문에서 뽑은 태그:{" "}
                    <span className="text-body">
                      {[...d.career_paths.map((c) => PATH_TAGS[c] ?? c), ...d.career_fields.map((c) => FIELD_TAGS[c] ?? c)].join(", ")}
                    </span>
                    {d.tag_search ? " (태그가 맞는 선배의 글을 먼저 골랐어요)" : ""}
                  </p>
                )}
                {d.posts.length === 0 ? (
                  <p className="text-[14px] text-muted">
                    {d.route === "search" || d.route === "error" ? "답변 모델에게 전달된 글이 없어요." : "선배 글을 찾지 않은 질문이에요."}
                  </p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {d.posts.map((post) => (
                      <li
                        key={post.source_id}
                        className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl px-4 py-3 text-[14px] ${post.used ? "bg-sky" : "border border-line"}`}
                      >
                        <span className="font-bold text-ink">{post.nicknames.length > 0 ? post.nicknames.join(", ") : "별명 없음"}</span>
                        <span className="text-[13px] text-muted">글 {post.source_id}</span>
                        <span className="text-[13px] text-body tabular-nums">점수 {post.score == null ? "—" : post.score.toFixed(3)}</span>
                        {post.tagged && <Tag>태그 맞음</Tag>}
                        <span className={`ml-auto text-[12px] font-bold ${post.used ? "text-brand" : "text-muted"}`}>
                          {post.used ? "답변에 씀" : "쓰지 않음"}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {d.hits != null && <p className="text-[12px] text-muted">검색에 걸린 조각 {d.hits}개 가운데 위 글이 답변 모델에게 전달됐어요.</p>}
                {d.used_chunk_ids.length > 0 && (
                  <p className="text-[12px] break-all text-muted">답변이 근거로 삼은 조각: {d.used_chunk_ids.join(", ")}</p>
                )}
              </section>

              {Object.keys(d.settings).length > 0 && (
                <section className={`flex flex-col gap-2 border-t border-brand/15 ${rowPad}`}>
                  <h3 className="text-[15px] font-bold text-ink">그때의 설정값</h3>
                  <p className="text-[13px] leading-6 break-words text-body">
                    {Object.entries(d.settings)
                      .map(([key, value]) => `${SETTING_LABEL[key] ?? key} ${value}`)
                      .join(" · ")}
                  </p>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

// 머리의 작은 표시. strong = 답변 종류(파란 테두리), butter = 민감
function Tag({ children, strong, butter }: { children: React.ReactNode; strong?: boolean; butter?: boolean }) {
  const tone = butter
    ? "bg-butter font-bold text-ink"
    : strong
      ? "border border-brand font-bold text-brand"
      : "border border-line text-body";
  return <span className={`inline-flex h-6 items-center rounded-full px-2.5 text-[12px] whitespace-nowrap ${tone}`}>{children}</span>;
}

function InfoRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className={`flex gap-4 ${rowPad}`}>
      <dt className="w-[96px] shrink-0 text-[15px] text-muted sm:w-[120px]">{label}</dt>
      <dd className="min-w-0 text-[15px] break-words text-ink">{children}</dd>
    </div>
  );
}

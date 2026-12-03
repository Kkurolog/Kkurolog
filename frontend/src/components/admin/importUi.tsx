// 인터뷰 넣기 화면들이 같이 쓰는 조각: 상태 표시, 화면 틀, 칸·버튼 모양
// 검토 화면(ImportReview)과 원문 확인 화면(ImportScanReview)이 같은 모양을 쓰도록 여기에 모았다.
"use client";

import Link from "next/link";
import { formatDateTime, type ImportStatus, type UsageLine, type UsageStep, type UsageSummary } from "@/lib/adminApi";

const STATUS_LABEL: Record<ImportStatus, string> = {
  scanning: "가릴 곳 찾는 중",
  cleaning: "원문 확인 필요",
  analyzing: "분석 중",
  review: "검토 필요",
  published: "공개됨",
  failed: "분석 실패",
};

const STATUS_STYLE: Record<ImportStatus, string> = {
  scanning: "border-line bg-sky text-body",
  cleaning: "border-brand bg-surface text-brand",
  analyzing: "border-line bg-sky text-body",
  review: "border-brand bg-surface text-brand",
  published: "border-brand bg-brand text-white",
  failed: "border-danger/50 bg-surface text-danger",
};

export function ImportStatusPill({ status }: { status: ImportStatus }) {
  const working = status === "analyzing" || status === "scanning";
  return (
    <span className={`inline-flex h-6 items-center gap-1 rounded-full border px-3 text-[12px] font-bold whitespace-nowrap ${STATUS_STYLE[status]}`}>
      {working && <span className="size-1.5 rounded-full bg-brand motion-safe:animate-dot" aria-hidden="true" />}
      {STATUS_LABEL[status]}
    </span>
  );
}

export const inputCls =
  "h-10 w-full min-w-0 rounded-xl border border-line bg-surface px-3 text-[13px] text-ink placeholder:text-placeholder focus:border-brand focus:outline-none disabled:bg-canvas disabled:text-muted";
export const areaCls =
  "w-full min-w-0 resize-y rounded-xl border border-line bg-surface px-3 py-2 text-[13px] leading-6 text-ink placeholder:text-placeholder focus:border-brand focus:outline-none disabled:bg-canvas disabled:text-muted";
export const smallBtn = "h-8 rounded-full border border-line bg-surface px-3 text-[12px] text-body hover:border-brand hover:text-brand disabled:opacity-50";
export const saveBtn =
  "h-10 rounded-full border border-brand bg-surface px-5 text-[13px] font-bold text-brand hover:bg-sky disabled:border-line disabled:text-muted disabled:hover:bg-surface";
export const mainBtn = "h-10 rounded-full bg-brand px-6 text-[13px] font-bold text-white hover:bg-brand-dark disabled:bg-line disabled:text-muted";

export function Shell({ filename, status, actions, children }: { filename: string; status?: ImportStatus; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <main className="w-full px-4 pt-8 pb-16 sm:px-8">
      <div className="mx-auto w-full max-w-[1400px]">
        <nav aria-label="위치" className="flex items-center gap-1.5 text-[13px] text-muted">
          <Link href="/admin/imports" className="font-medium text-brand underline-offset-4 hover:underline">
            인터뷰 넣기
          </Link>
          <span aria-hidden="true">/</span>
          <span className="truncate">{filename}</span>
        </nav>
        <div className="mt-3 mb-6 flex flex-wrap items-center gap-3">
          <h1 className="min-w-0 truncate text-[22px] font-bold text-ink">{filename || "파일"}</h1>
          {status && <ImportStatusPill status={status} />}
          <div className="ml-auto flex items-center gap-2">{actions}</div>
        </div>
        {children}
      </div>
    </main>
  );
}

export function Section({ title, hint, action, children }: { title: string; hint?: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-[16px] font-bold text-ink">{title}</h2>
          {hint && <p className="mt-0.5 text-[12px] text-muted">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Field({ label, hint, className = "", children }: { label: string; hint?: string; className?: string; children: React.ReactNode }) {
  return (
    <label className={`flex min-w-0 flex-col gap-1.5 ${className}`}>
      <span className="text-[12px] font-bold text-body">{label}</span>
      {children}
      {hint && <span className="text-[11px] text-muted">{hint}</span>}
    </label>
  );
}

// 남은 할 일 상자 (검토 화면의 '공개 전에 남은 할 일'과 같은 모양)
export function ProblemsBox({ problems, doneText, todoTitle, note }: { problems: string[]; doneText: string; todoTitle: string; note?: string }) {
  return (
    <section aria-label="남은 할 일" className={`rounded-2xl px-5 py-4 ${problems.length ? "border border-line bg-surface" : "bg-sky"}`}>
      {problems.length === 0 ? (
        <p className="text-[13px] font-bold text-brand">{doneText}</p>
      ) : (
        <>
          <p className="text-[13px] font-bold text-ink">
            {todoTitle} {problems.length}개
          </p>
          <ul className="mt-2 flex list-disc flex-col gap-1 pl-5 text-[12px] text-body">
            {problems.slice(0, 6).map((p) => (
              <li key={p}>{p}</li>
            ))}
            {problems.length > 6 && <li>… 외 {problems.length - 6}개</li>}
          </ul>
        </>
      )}
      {note && <p className="mt-2 text-[12px] text-muted">{note}</p>}
    </section>
  );
}

// ---------------------------------------------------------------- AI 사용량 (backend/app/ingest/usage.py)
const USAGE_STEP: Record<UsageStep, string> = { scan: "훑기", analysis: "분석", embedding: "임베딩" };

export function formatUsd(value: number): string {
  if (value === 0) return "$0";
  if (value < 0.01) return "$0.01 미만";
  return `$${value.toFixed(2)}`;
}

const formatTokens = (n: number) => n.toLocaleString("ko-KR");

export function usageTitle(u: UsageSummary): string {
  return `AI·임베딩 ${u.calls}회 · 입력 ${formatTokens(u.input_tokens)} · 출력 ${formatTokens(u.output_tokens)} 토큰 (가격표 ${u.prices_checked} 기준 어림)`;
}

// 이 파일에 AI·임베딩을 부른 기록 (부를 때마다 한 줄, 다시 훑기·다시 분석 포함). 기록이 없으면 아무것도 그리지 않는다.
export function UsageNotice({ lines, summary }: { lines?: UsageLine[]; summary?: UsageSummary | null }) {
  if (!lines?.length || !summary) return null;
  return (
    <details className="mt-3 rounded-xl border border-line bg-surface px-3 py-2 text-[12px] leading-relaxed text-body">
      <summary className="cursor-pointer font-bold">
        AI 사용량: {summary.calls}회 · 약 {formatUsd(summary.cost_usd)}
        {summary.unpriced_calls > 0 && <span className="font-normal text-muted"> (가격표에 없는 모델 {summary.unpriced_calls}회 빠짐)</span>}
      </summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[420px] text-left">
          <thead className="text-muted">
            <tr>
              <th className="py-1 pr-3 font-normal">단계</th>
              <th className="py-1 pr-3 font-normal">시각</th>
              <th className="py-1 pr-3 text-right font-normal">입력 토큰</th>
              <th className="py-1 pr-3 text-right font-normal">출력 토큰</th>
              <th className="py-1 text-right font-normal">어림 비용</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((u, i) => (
              <tr key={i} className="border-t border-line">
                <td className="py-1 pr-3" title={u.model}>
                  {USAGE_STEP[u.step]}
                </td>
                <td className="py-1 pr-3">{formatDateTime(u.at)}</td>
                <td className="py-1 pr-3 text-right">{formatTokens(u.input_tokens)}</td>
                <td className="py-1 pr-3 text-right">{formatTokens(u.output_tokens)}</td>
                <td className="py-1 text-right">{u.cost_usd === null ? "—" : formatUsd(u.cost_usd)}</td>
              </tr>
            ))}
            <tr className="border-t border-line font-bold">
              <td className="py-1 pr-3" colSpan={2}>
                합계
              </td>
              <td className="py-1 pr-3 text-right">{formatTokens(summary.input_tokens)}</td>
              <td className="py-1 pr-3 text-right">{formatTokens(summary.output_tokens)}</td>
              <td className="py-1 text-right">{formatUsd(summary.cost_usd)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="mt-1 text-muted">
        가격표({summary.prices_checked} 확인)로 계산한 어림값이에요. 출력 토큰에는 AI가 생각한 토큰도 들어 있어요. 정확한 청구액은 Anthropic·OpenAI 콘솔에서 봐 주세요.
      </p>
    </details>
  );
}

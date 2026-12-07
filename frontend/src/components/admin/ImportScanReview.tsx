// 인터뷰 넣기: 원문 확인 화면 (상태 cleaning. backend IMPORT_SCAN_STAGE=true 일 때만 거친다)
// 조각을 나누기 전에, AI 가 찾은 '가리거나 뺄 곳'마다 사람이 처리를 고른다: 빼기 / 가리기 / 고쳐 쓰기 / 그대로.
// 왼쪽: 줄 번호가 붙은 원문 (찾은 곳은 종류별 색, 줄 번호를 눌러 골라 '찾은 곳 더하기') ↔ 처리 미리 보기
// 오른쪽: 확인 안내 → 남은 할 일 → 가려 달라고 한 내용(맨 위, 범위 고치기) → 개인정보(같은 글자끼리) → 그 밖의 찾은 곳
// 저장하면 서버가 남은 할 일(problems)과 미리 보기(cleaned_text)를 다시 계산한다. 남은 할 일이 없어야 확정할 수 있다.
// 확정은 되돌릴 수 없다 (원문을 고친 글로 덮어쓰고, 찾은 곳 목록은 지운다). 규칙: backend/app/ingest/scan.py
"use client";

import { type RefObject, useCallback, useEffect, useMemo, useRef, useState } from "react";
import ConfirmDialog from "../ConfirmDialog";
import { areaCls, Field, inputCls, mainBtn, ProblemsBox, saveBtn, Section, Shell, smallBtn, UsageNotice } from "./importUi";
import { ErrorNotice } from "./ui";
import {
  ADMIN_DEMO_ENABLED,
  AdminApiError,
  confirmScan,
  DEFAULT_MASK,
  fetchScan,
  MAX_FINDINGS,
  rerunScan,
  saveScan,
  type Finding,
  type FindingAction,
  type FindingKind,
  type FindingPiiKind,
  type ImportDetail,
  type ScanResult,
} from "@/lib/adminApi";

const KIND_NAME: Record<FindingKind, string> = {
  pii: "개인정보",
  requested: "가려 달라고 한 내용",
  consent_talk: "공개 범위·운영 이야기",
  trim: "인터뷰가 아닌 구간",
  sensitive: "민감한 일화",
  conflict: "서로 다른 사실",
};
const KIND_HINT: Partial<Record<FindingKind, string>> = {
  consent_talk: "공개 범위를 묻고 답한 대화, 멘토 연락·메일 동의 같은 운영 이야기예요. 보통 빼요.",
  trim: "시작 인사·녹음 안내·끝난 뒤 잡담이에요. 보통 빼요.",
  sensitive: "그대로 내보내면 졸업생이나 다른 사람이 곤란할 수 있는 이야기예요. 진로 고민·실패 자체는 민감한 일화가 아니에요.",
  conflict: "원문 안에서 서로 다른 사실이에요 (예: 졸업 연도). 어느 쪽이 맞는지 확인되면 고쳐 쓰고, 모르면 그대로 두세요.",
};
const OTHER_KINDS: FindingKind[] = ["sensitive", "consent_talk", "trim", "conflict"];
const ACTION_NAME: Record<FindingAction, string> = { drop: "빼기", mask: "가리기", rewrite: "고쳐 쓰기", keep: "그대로" };
const ACTIONS: FindingAction[] = ["drop", "mask", "rewrite", "keep"];
const PII_NAME: Record<FindingPiiKind, string> = {
  name: "이름",
  school: "학교",
  company: "회사·단체",
  phone: "전화번호",
  email: "메일",
  address: "주소",
  other: "기타",
};
const BY_NAME: Record<Finding["by"], string> = { ai: "AI", rule: "규칙", admin: "직접 더함" };
const DEFAULT_SUGGESTION: Record<FindingKind, FindingAction> = {
  pii: "mask",
  requested: "rewrite",
  consent_talk: "drop",
  trim: "drop",
  sensitive: "rewrite",
  conflict: "keep",
};
const KIND_PILL: Record<FindingKind, string> = {
  requested: "bg-accent text-ink",
  pii: "bg-butter text-ink",
  consent_talk: "bg-sky text-body",
  trim: "bg-sky text-body",
  sensitive: "bg-sky text-body",
  conflict: "bg-sky text-body",
};

// 머리말(맨 위 '---' 두 줄 사이)의 '가려달라는요청' 값 (backend transcript.split_header·scan.wants_masking 과 같은 규칙)
function readMaskRequest(lines: string[]): string | null {
  const first = lines.findIndex((l) => l.trim());
  if (first < 0 || lines[first].trim() !== "---") return null;
  for (let i = first + 1; i < Math.min(lines.length, first + 30); i += 1) {
    const line = lines[i];
    if (line.trim() === "---") return null;
    const sep = line.includes(":") ? ":" : line.includes("：") ? "：" : null;
    if (!sep) continue;
    const at = line.indexOf(sep);
    const key = line.slice(0, at).replace(/\s/g, "");
    const value = line.slice(at + 1).split("#")[0].trim();
    if (key === "가려달라는요청" && value) return value;
  }
  return null;
}
// backend scan.wants_masking 과 같게: '없음'·'모름'은 안전장치를 켜지 않는다 ('모름'은 화면이 따로 눈에 띄게 알린다)
const wantsMasking = (value: string | null) => !!value && !/^(없|아니|모름|모르|x|X|no|No|unknown)/.test(value);
const maskUnknown = (value: string | null) => !!value && /^(모름|모르|unknown)/.test(value);

const where = (f: Pick<Finding, "start" | "end">) => (f.start === f.end ? `${f.start}줄` : `${f.start}~${f.end}줄`);

export default function ImportScanReview({ id, detail, onChanged }: { id: string; detail: ImportDetail; onChanged: () => void }) {
  const [result, setResult] = useState<ScanResult | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [headerAck, setHeaderAck] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"save" | "confirm" | "rerun" | null>(null);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [confirm, setConfirm] = useState<"confirm" | "rerun" | null>(null);
  const [view, setView] = useState<"raw" | "preview">("raw");
  const [selection, setSelection] = useState<{ start: number; end: number } | null>(null);
  const rawRef = useRef<HTMLDivElement>(null);
  const addBarRef = useRef<HTMLDivElement>(null);

  const lines = useMemo(() => detail.raw_text.split("\n"), [detail.raw_text]);
  const maskRequest = useMemo(() => readMaskRequest(lines), [lines]);

  const apply = useCallback((r: ScanResult) => {
    setResult(r);
    setFindings(r.scan.findings);
    setHeaderAck(r.scan.header_ack);
    setDirty(false);
  }, []);

  useEffect(() => {
    fetchScan(id)
      .then((r) => {
        apply(r);
        setLoadError(null);
      })
      .catch((err) => setLoadError(err instanceof AdminApiError ? err.message : "찾은 곳을 불러오지 못했어요."));
  }, [id, apply]);

  // 줄을 고르면 '찾은 곳 더하기' 상자가 화면 안에 들어오게 (원문 칸 아래에 붙는다)
  const hasSelection = selection !== null;
  useEffect(() => {
    if (hasSelection) addBarRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [hasSelection]);

  // 저장하지 않고 나가려 하면 브라우저가 한 번 묻는다
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  // 줄마다 어떤 종류가 걸려 있는지 (왼쪽 색)
  const lineKinds = useMemo(() => {
    const map = new Map<number, Set<FindingKind>>();
    for (const f of findings) {
      for (let n = f.start; n <= f.end; n += 1) {
        if (!map.has(n)) map.set(n, new Set());
        map.get(n)!.add(f.kind);
      }
    }
    return map;
  }, [findings]);

  const requested = findings.filter((f) => f.kind === "requested");
  const piiGroups = useMemo(() => {
    const groups = new Map<string, Finding[]>();
    for (const f of findings) {
      if (f.kind !== "pii") continue;
      const key = f.text || "(글자 없음)";
      groups.set(key, [...(groups.get(key) ?? []), f]);
    }
    return [...groups.entries()];
  }, [findings]);
  const piiCount = findings.filter((f) => f.kind === "pii").length;
  const waiting = findings.filter((f) => f.action === null).length;
  const problems = result?.problems ?? [];

  // ---- 고치기
  function change(update: (fs: Finding[]) => Finding[]) {
    setFindings(update);
    setDirty(true);
    setMessage(null);
  }
  const updateFinding = (fid: string, patch: Partial<Finding>) => change((fs) => fs.map((f) => (f.id === fid ? { ...f, ...patch } : f)));
  const removeFinding = (fid: string) => change((fs) => fs.filter((f) => f.id !== fid));

  function newIds(fs: Finding[], count: number): string[] {
    const used = new Set(fs.map((f) => f.id));
    const out: string[] = [];
    for (let n = 1; out.length < count; n += 1) {
      const candidate = `a${String(n).padStart(3, "0")}`;
      if (!used.has(candidate)) out.push(candidate);
    }
    return out;
  }

  function addFindings(items: Omit<Finding, "id">[]): boolean {
    if (findings.length + items.length > MAX_FINDINGS) {
      setMessage({ text: `찾은 곳은 ${MAX_FINDINGS}개까지예요.`, error: true });
      return false;
    }
    change((fs) => {
      const ids = newIds(fs, items.length);
      return [...fs, ...items.map((f, i) => ({ ...f, id: ids[i] }))].sort((a, b) => a.start - b.start || a.end - b.end);
    });
    return true;
  }

  function pickLine(n: number, extend: boolean) {
    setSelection((sel) => (extend && sel ? { start: Math.min(sel.start, n), end: Math.max(sel.end, n) } : { start: n, end: n }));
  }

  // 아직 처리를 고르지 않은 곳으로: 접힌 묶음을 펼치고 그 카드와 원문 줄을 보여 준다
  function goToWaiting() {
    const next = findings.find((f) => f.action === null);
    if (!next) return;
    const card = document.getElementById(`finding-${next.id}`);
    const folded = card?.closest("details");
    if (folded) folded.open = true;
    window.setTimeout(() => card?.scrollIntoView({ block: "center", behavior: "smooth" }), 0);
    scrollToLine(next.start);
  }

  function scrollToLine(line: number) {
    setView("raw");
    window.setTimeout(() => {
      rawRef.current?.querySelector(`[data-line="${line}"]`)?.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 0);
  }

  // 같은 글자의 개인정보: 한꺼번에 처리 / 원문의 다른 줄에도 나오면 찾은 곳으로 더하기
  function setGroup(text: string, patch: Partial<Finding>) {
    change((fs) => fs.map((f) => (f.kind === "pii" && f.text === text ? { ...f, ...patch } : f)));
  }
  function otherLinesWith(text: string, group: Finding[]): number[] {
    if (!text) return [];
    const covered = new Set<number>();
    for (const f of group) for (let n = f.start; n <= f.end; n += 1) covered.add(n);
    return lines.flatMap((line, i) => (line.includes(text) && !covered.has(i + 1) ? [i + 1] : []));
  }
  function addSameText(text: string, group: Finding[]) {
    const base = group[0];
    addFindings(
      otherLinesWith(text, group).map((n) => ({
        kind: "pii" as const,
        start: n,
        end: n,
        text,
        pii_kind: base.pii_kind,
        reason: "같은 글자가 이 줄에도 있어요",
        suggestion: "mask" as const,
        by: "admin" as const,
        action: base.action,
        replacement: base.action === "mask" ? base.replacement : "",
      })),
    );
  }

  // ---- 저장·확정·다시 훑기
  async function save(): Promise<boolean> {
    setBusy("save");
    try {
      apply(await saveScan(id, { findings, header_ack: headerAck }));
      setMessage({ text: "저장했어요.", error: false });
      return true;
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "저장하지 못했어요.", error: true });
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function doConfirm() {
    setConfirm(null);
    setBusy("confirm");
    try {
      await confirmScan(id);
      setMessage(null);
      onChanged(); // 상태가 analyzing 으로 바뀌어 검토 화면의 '분석 중' 안내로 넘어간다
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "확정하지 못했어요.", error: true });
    } finally {
      setBusy(null);
    }
  }

  async function doRerun() {
    setConfirm(null);
    setBusy("rerun");
    try {
      await rerunScan(id);
      setMessage(null);
      onChanged();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "다시 훑지 못했어요.", error: true });
    } finally {
      setBusy(null);
    }
  }

  const canConfirm = !!result && !dirty && problems.length === 0 && busy === null;

  return (
    <Shell
      filename={detail.item.filename}
      status={detail.item.status}
      actions={
        <>
          <button type="button" onClick={() => setConfirm("rerun")} disabled={busy !== null} className={smallBtn}>
            {busy === "rerun" ? "요청하는 중…" : "다시 훑기"}
          </button>
          <button type="button" onClick={save} disabled={!dirty || busy !== null} className={saveBtn}>
            {busy === "save" ? "저장하는 중…" : dirty ? "저장" : "저장됨"}
          </button>
          <button
            type="button"
            onClick={() => setConfirm("confirm")}
            disabled={!canConfirm}
            title={dirty ? "먼저 저장해 주세요" : problems.length > 0 ? "남은 할 일을 먼저 끝내 주세요" : undefined}
            className={mainBtn}
          >
            {busy === "confirm" ? "확정하는 중…" : "확정"}
          </button>
        </>
      }
    >
      {message && (
        <p role={message.error ? "alert" : "status"} className={`mb-4 rounded-2xl px-4 py-3 text-[13px] ${message.error ? "border border-danger/40 bg-surface text-danger" : "bg-sky text-ink"}`}>
          {message.text}
        </p>
      )}
      {loadError && <ErrorNotice message={loadError} />}

      {!loadError && !result && <p className="text-[14px] text-muted">불러오는 중…</p>}

      {result && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          {/* 왼쪽: 원문 ↔ 처리 미리 보기 */}
          {/* 넓은 화면: 화면 높이에 맞춘 세로 칸. 원문 칸이 남은 높이를 채우고, 줄을 고르면 원문 칸이 줄어들어 아래 상자가 잘리지 않는다 */}
          <section aria-label="원문" className="flex flex-col lg:sticky lg:top-6 lg:h-[calc(100dvh-3rem)] lg:self-start">
            <div className="mb-2 flex shrink-0 flex-wrap items-center justify-between gap-2">
              <div role="tablist" aria-label="원문 보기" className="flex gap-1 rounded-full bg-sky p-1">
                {(["raw", "preview"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    role="tab"
                    aria-selected={view === v}
                    onClick={() => setView(v)}
                    className={`h-7 rounded-full px-3 text-[12px] font-bold ${view === v ? "bg-surface text-brand" : "text-body hover:text-brand"}`}
                  >
                    {v === "raw" ? "원문" : "처리 미리 보기"}
                  </button>
                ))}
              </div>
              {view === "raw" ? (
                <span className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                  <span className="rounded bg-accent/40 px-1">가려 달라고 한 내용</span>
                  <span className="rounded bg-butter px-1">개인정보</span>
                  <span className="rounded bg-line px-1">그 밖의 찾은 곳</span>
                </span>
              ) : (
                <span className="text-[11px] text-muted">{dirty ? "저장하면 미리 보기가 바뀌어요" : "확정하면 원문이 이 글로 바뀌어요"}</span>
              )}
            </div>

            {view === "raw" ? (
              <>
                <p className="mb-2 shrink-0 text-[11px] text-muted">줄 번호를 누르면 그 줄을 골라요. Shift를 누른 채 다른 줄 번호를 누르면 사이의 줄까지 골라요.</p>
                <div ref={rawRef} className="max-h-[60dvh] overflow-auto rounded-2xl border border-line bg-surface py-3 lg:max-h-none lg:min-h-0 lg:flex-1">
                  {lines.map((line, i) => {
                    const n = i + 1;
                    const kinds = lineKinds.get(n);
                    const selected = selection && n >= selection.start && n <= selection.end;
                    const tone = selected
                      ? "bg-sky shadow-[inset_3px_0_0_var(--color-brand)]"
                      : kinds?.has("requested")
                        ? "bg-accent/40"
                        : kinds?.has("pii")
                          ? "bg-butter"
                          : kinds
                            ? "bg-line/60"
                            : "";
                    return (
                      <div key={n} data-line={n} className={`flex gap-3 px-3 text-[13px] leading-6 ${tone}`}>
                        <button
                          type="button"
                          onClick={(e) => pickLine(n, e.shiftKey)}
                          aria-label={`${n}번째 줄 고르기`}
                          className="w-9 shrink-0 text-right text-[11px] leading-6 text-placeholder select-none hover:text-brand"
                        >
                          {n}
                        </button>
                        <span className="min-w-0 break-words whitespace-pre-wrap text-ink">{line || " "}</span>
                      </div>
                    );
                  })}
                </div>
                {selection && (
                  <AddBar
                    barRef={addBarRef}
                    selection={selection}
                    lines={lines}
                    onCancel={() => setSelection(null)}
                    onAdd={(item) => {
                      if (addFindings([item])) setSelection(null);
                    }}
                    onError={(text) => setMessage({ text, error: true })}
                  />
                )}
              </>
            ) : (
              <div className="max-h-[60dvh] overflow-auto rounded-2xl border border-line bg-surface py-3 lg:max-h-none lg:min-h-0 lg:flex-1">
                {result.cleaned_text.split("\n").map((line, i) => (
                  <div key={i} className="flex gap-3 px-3 text-[13px] leading-6">
                    <span className="w-9 shrink-0 text-right text-[11px] leading-6 text-placeholder select-none">{i + 1}</span>
                    <span className="min-w-0 break-words whitespace-pre-wrap text-ink">{line || " "}</span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 오른쪽: 찾은 곳 처리 */}
          <fieldset disabled={busy !== null} className="flex min-w-0 flex-col gap-8">
            <div className="rounded-2xl bg-sky px-5 py-4 text-[13px] leading-6 text-ink">
              <p className="font-bold">조각을 나누기 전에 원문을 먼저 깨끗하게 해요.</p>
              <ul className="mt-1 list-disc pl-5 text-body">
                <li>졸업생이 &quot;그대로 나가요?&quot;, &quot;빼 주세요&quot;라고 한 내용을 맨 위에서 꼭 확인해 주세요. AI가 범위를 잘못 잡았을 수 있어요.</li>
                <li>사람 이름·학교·회사 이름이 남아 있지 않나요? AI가 놓친 곳은 왼쪽 줄 번호를 눌러 직접 더해 주세요.</li>
                <li>찾은 곳마다 처리를 고르고 저장하세요. 확정하면 원문이 고친 글로 바뀌고 되돌릴 수 없어요.</li>
              </ul>
            </div>

            {result.scan.note && <p className="-mt-4 rounded-xl border border-line bg-surface px-3 py-2 text-[12px] text-body">AI 메모: {result.scan.note}</p>}
            {detail.usage && detail.usage.length > 0 && (
              <div className="-mt-7">
                <UsageNotice lines={detail.usage} summary={detail.item.usage} />
              </div>
            )}

            <div className="flex flex-col gap-2">
              <ProblemsBox
                problems={problems}
                doneText="모두 처리했어요. 확정할 수 있어요."
                todoTitle="확정 전에 남은 할 일"
                note={dirty ? `고친 내용을 저장하면 남은 할 일을 다시 계산해요. (아직 고르지 않은 곳 ${waiting}개)` : undefined}
              />
              {waiting > 0 && (
                <button type="button" onClick={goToWaiting} className={`${smallBtn} self-start`}>
                  고르지 않은 곳으로 가기 ({waiting}개)
                </button>
              )}
            </div>

            {/* 가려 달라고 한 내용 */}
            <section className="flex flex-col gap-3 rounded-2xl border-2 border-brand bg-surface p-4 sm:p-5">
              <div>
                <h2 className="text-[16px] font-bold text-ink">가려 달라고 한 내용 {requested.length}개</h2>
                <p className="mt-0.5 text-[12px] text-muted">
                  졸업생이 공개를 걱정한 이야기예요. 요청이 이야기보다 먼저 나올 때가 많아요. 줄 범위가 맞는지 원문에서 확인하고 고쳐 주세요.
                </p>
              </div>
              {maskRequest && maskUnknown(maskRequest) ? (
                <p className="rounded-xl border-2 border-accent bg-accent/30 px-3 py-2 text-[13px] text-ink">
                  <b>졸업생이 가려 달라고 했는지 모르는 인터뷰예요.</b> 올릴 때 &apos;모름&apos;을 골랐어요. &quot;그대로 나가요?&quot;, &quot;빼 주세요&quot; 같은 말이
                  없는지 원문을 끝까지 한 번 더 꼼꼼히 봐 주세요.
                </p>
              ) : (
                maskRequest && (
                  <p className="rounded-xl bg-accent/40 px-3 py-2 text-[13px] text-ink">
                    <b>올릴 때 적은 요청:</b> {maskRequest}
                  </p>
                )
              )}
              {requested.length === 0 && (
                <p className="text-[13px] text-body">
                  AI가 찾은 곳이 없어요. 원문에서 &quot;그대로 나가요?&quot;, &quot;이건 빼 주세요&quot; 같은 말을 한 번 더 찾아봐 주세요. 있으면 왼쪽에서 줄을 골라 &apos;가려 달라고 한 내용&apos;으로
                  더해 주세요.
                </p>
              )}
              {requested.map((f) => (
                <FindingCard
                  key={f.id}
                  finding={f}
                  lines={lines}
                  editableRange
                  onScroll={() => scrollToLine(f.start)}
                  onChange={(patch) => updateFinding(f.id, patch)}
                  onRemove={f.by === "admin" ? () => removeFinding(f.id) : undefined}
                />
              ))}
              {wantsMasking(maskRequest) && (
                <label className="flex cursor-pointer items-start gap-2 rounded-xl border border-line bg-canvas px-3 py-3 text-[13px] text-ink">
                  <input
                    type="checkbox"
                    checked={headerAck}
                    onChange={(e) => {
                      setHeaderAck(e.target.checked);
                      setDirty(true);
                      setMessage(null);
                    }}
                    className="mt-0.5 size-4 accent-brand"
                  />
                  <span>
                    원문을 확인했고, 머리말의 요청에 해당하는 구간이 없어요.
                    <span className="block text-[12px] text-muted">해당 구간이 있으면 체크하지 말고, 그 구간을 빼거나 가리거나 고쳐 써 주세요.</span>
                  </span>
                </label>
              )}
            </section>

            {/* 개인정보 */}
            <Section title={`개인정보 ${piiCount}개`} hint="같은 글자끼리 묶었어요. 묶음 단위로 한 번에 처리하거나, 펼쳐서 한 곳씩 고를 수 있어요.">
              {piiGroups.length === 0 ? (
                <p className="text-[13px] text-muted">찾은 곳이 없어요. 그래도 원문을 한 번 훑어봐 주세요.</p>
              ) : (
                <div className="flex flex-col gap-3">
                  {piiGroups.map(([text, group]) => (
                    <PiiGroup
                      key={text}
                      text={text}
                      group={group}
                      lines={lines}
                      more={otherLinesWith(group[0].text, group).length}
                      onGroup={(patch) => setGroup(group[0].text, patch)}
                      onAddMore={() => addSameText(group[0].text, group)}
                      onScroll={scrollToLine}
                      onChange={updateFinding}
                      onRemove={removeFinding}
                    />
                  ))}
                </div>
              )}
            </Section>

            {/* 그 밖의 찾은 곳 */}
            {OTHER_KINDS.map((kind) => {
              const list = findings.filter((f) => f.kind === kind);
              if (list.length === 0) return null;
              return (
                <Section key={kind} title={`${KIND_NAME[kind]} ${list.length}개`} hint={KIND_HINT[kind]}>
                  <div className="flex flex-col gap-3">
                    {list.map((f) => (
                      <FindingCard
                        key={f.id}
                        finding={f}
                        lines={lines}
                        editableRange
                        onScroll={() => scrollToLine(f.start)}
                        onChange={(patch) => updateFinding(f.id, patch)}
                        onRemove={f.by === "admin" ? () => removeFinding(f.id) : undefined}
                      />
                    ))}
                  </div>
                </Section>
              );
            })}
          </fieldset>
        </div>
      )}

      {confirm === "confirm" && (
        <ConfirmDialog
          title="원문 확인을 확정할까요?"
          body={ADMIN_DEMO_ENABLED
            ? "고른 처리를 예시 원문에 적용하고 준비된 조각을 검토 화면에서 보여줘요."
            : "고른 처리대로 원문을 고쳐 저장하고, 그 글로 AI가 조각을 나눠요 (AI 분석 1회)."}
          warning="확정은 되돌릴 수 없어요. 다시 하려면 파일을 다시 올려야 해요."
          tone="danger"
          cancelLabel="취소"
          confirmLabel="확정"
          onCancel={() => setConfirm(null)}
          onConfirm={doConfirm}
        />
      )}
      {confirm === "rerun" && (
        <ConfirmDialog
          title={ADMIN_DEMO_ENABLED ? "예시 탐지 결과를 다시 불러올까요?" : "AI가 다시 훑을까요?"}
          body={ADMIN_DEMO_ENABLED ? "미리 준비한 탐지 결과를 불러와요." : "AI가 원문을 처음부터 다시 훑어요 (AI 1회, 비용이 들어요)."}
          warning="지금까지 고른 처리와 직접 더한 곳은 모두 사라져요."
          cancelLabel="취소"
          confirmLabel="다시 훑기"
          onCancel={() => setConfirm(null)}
          onConfirm={doRerun}
        />
      )}
    </Shell>
  );
}

// ---------------------------------------------------------------- 찾은 곳 하나
function FindingCard({
  finding: f,
  lines,
  editableRange = false,
  compact = false,
  onScroll,
  onChange,
  onRemove,
}: {
  finding: Finding;
  lines: string[];
  editableRange?: boolean;
  compact?: boolean;
  onScroll: () => void;
  onChange: (patch: Partial<Finding>) => void;
  onRemove?: () => void;
}) {
  const original = lines.slice(f.start - 1, f.end).join("\n");
  const maskMissing = f.action === "mask" && !!f.text && !lines.slice(f.start - 1, f.end).some((l) => l.includes(f.text));

  function choose(action: FindingAction) {
    // 고쳐 쓰기를 처음 고르면 원래 줄을 채워 둔다 (거기서 고치면 된다)
    const patch: Partial<Finding> = { action };
    if (action === "rewrite" && !f.replacement.trim()) patch.replacement = original;
    if (action === "mask" && f.action === "rewrite") patch.replacement = "";
    onChange(patch);
  }

  function setRange(start: number, end: number) {
    const s = Math.max(1, Math.min(start || 1, lines.length));
    const e = Math.max(s, Math.min(end || s, lines.length));
    onChange({ start: s, end: e });
  }

  return (
    <article id={`finding-${f.id}`} className={`flex scroll-mt-6 flex-col gap-2 rounded-2xl border bg-surface ${compact ? "px-3 py-2" : "px-4 py-3"} ${f.action === null ? "border-brand/60" : "border-line"}`}>
      <div className="flex flex-wrap items-center gap-2 text-[12px]">
        {!compact && <span className={`rounded-full px-2 py-0.5 font-bold ${KIND_PILL[f.kind]}`}>{KIND_NAME[f.kind]}</span>}
        <button type="button" onClick={onScroll} className="font-bold text-brand underline-offset-2 hover:underline">
          {where(f)}
        </button>
        <span className="text-muted">
          {BY_NAME[f.by]} · 권함: {ACTION_NAME[f.suggestion]}
        </span>
        {f.action === null && <span className="font-bold text-brand">처리를 골라 주세요</span>}
        {onRemove && (
          <button type="button" onClick={onRemove} className="ml-auto text-muted hover:text-danger-dark">
            지우기
          </button>
        )}
      </div>
      {f.reason && <p className="text-[13px] text-body">{f.reason}</p>}

      {editableRange && (
        <div className="flex flex-wrap items-center gap-2 text-[12px] text-body">
          <span>줄 범위</span>
          <input
            type="number"
            min={1}
            max={lines.length}
            value={f.start}
            onChange={(e) => setRange(Number(e.target.value), Math.max(Number(e.target.value), f.end))}
            aria-label="시작 줄"
            className="h-8 w-20 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink focus:border-brand focus:outline-none"
          />
          <span>~</span>
          <input
            type="number"
            min={1}
            max={lines.length}
            value={f.end}
            onChange={(e) => setRange(f.start, Number(e.target.value))}
            aria-label="끝 줄"
            className="h-8 w-20 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink focus:border-brand focus:outline-none"
          />
          {!compact && (
            <details className="w-full">
              <summary className="cursor-pointer text-muted">이 범위의 원문 보기</summary>
              <p className="mt-1 max-h-40 overflow-auto rounded-lg bg-canvas px-2 py-1 text-[12px] whitespace-pre-wrap text-ink">{original}</p>
            </details>
          )}
        </div>
      )}

      <div role="radiogroup" aria-label="처리" className="flex flex-wrap gap-1.5">
        {ACTIONS.map((a) => (
          <button
            key={a}
            type="button"
            role="radio"
            aria-checked={f.action === a}
            onClick={() => choose(a)}
            className={`h-8 rounded-full border px-3 text-[12px] font-bold ${
              f.action === a ? "border-brand bg-brand text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"
            }`}
          >
            {ACTION_NAME[a]}
          </button>
        ))}
      </div>

      {f.action === "mask" && (
        <div className="grid gap-2 sm:grid-cols-2">
          <Field label="가릴 글자" hint={maskMissing ? "이 글자가 그 줄에 그대로 있지 않아요. '고쳐 쓰기'를 골라 주세요." : "원문에 있는 글자 그대로"}>
            <input className={inputCls} value={f.text} maxLength={200} onChange={(e) => onChange({ text: e.target.value })} />
          </Field>
          <Field label="바꿀 말" hint={`비우면 ${DEFAULT_MASK}`}>
            <input className={inputCls} value={f.replacement} maxLength={100} placeholder={DEFAULT_MASK} onChange={(e) => onChange({ replacement: e.target.value })} />
          </Field>
        </div>
      )}
      {f.action === "rewrite" && (
        <Field label="고쳐 쓴 글" hint="이 범위의 줄들이 이 글로 바뀌어요. 말머리(이름:)는 지워도 저절로 붙고, 같은 줄에서 가리기로 고른 글자는 이 글에서도 가려져요.">
          <textarea className={areaCls} rows={Math.min(8, Math.max(3, f.replacement.split("\n").length))} maxLength={5000} value={f.replacement} onChange={(e) => onChange({ replacement: e.target.value })} />
        </Field>
      )}
    </article>
  );
}

// ---------------------------------------------------------------- 같은 글자의 개인정보 묶음
function PiiGroup({
  text,
  group,
  lines,
  more,
  onGroup,
  onAddMore,
  onScroll,
  onChange,
  onRemove,
}: {
  text: string;
  group: Finding[];
  lines: string[];
  more: number;
  onGroup: (patch: Partial<Finding>) => void;
  onAddMore: () => void;
  onScroll: (line: number) => void;
  onChange: (id: string, patch: Partial<Finding>) => void;
  onRemove: (id: string) => void;
}) {
  const kind = group[0].pii_kind;
  const actions = new Set(group.map((f) => f.action));
  const common = actions.size === 1 ? group[0].action : null;
  const waiting = group.filter((f) => f.action === null).length;
  const replacement = group.find((f) => f.action === "mask")?.replacement ?? "";
  // 묶음 단추(모두 가리기·모두 그대로)로 나타낼 수 없는 처리 (고쳐 쓰기·빼기, 또는 곳마다 다르게 고름)
  const status = waiting
    ? null
    : common === "rewrite" || common === "drop"
      ? `처리함: ${ACTION_NAME[common]}`
      : common === null
        ? `처리함: ${[...actions].map((a) => ACTION_NAME[a as FindingAction]).join("·")} (곳마다 다름)`
        : null;

  return (
    <div className={`flex flex-col gap-2 rounded-2xl border bg-surface px-4 py-3 ${waiting ? "border-brand/60" : "border-line"}`}>
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className="rounded bg-butter px-1.5 font-bold text-ink">{text}</span>
        <span className="text-[12px] text-muted">
          {kind ? PII_NAME[kind] : "기타"} · {group.length}곳{waiting ? ` · 고르지 않은 곳 ${waiting}개` : ""}
        </span>
        {status && <span className="rounded-full bg-sky px-2 py-0.5 text-[12px] font-bold text-brand">{status}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => onGroup({ action: "mask", replacement })}
          className={`h-8 rounded-full border px-3 text-[12px] font-bold ${common === "mask" ? "border-brand bg-brand text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"}`}
        >
          모두 가리기
        </button>
        <button
          type="button"
          onClick={() => onGroup({ action: "keep" })}
          className={`h-8 rounded-full border px-3 text-[12px] font-bold ${common === "keep" ? "border-brand bg-brand text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"}`}
        >
          모두 그대로
        </button>
        {common === "mask" && (
          <input
            className="h-8 w-32 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink placeholder:text-placeholder focus:border-brand focus:outline-none"
            value={replacement}
            maxLength={100}
            placeholder={`바꿀 말 (${DEFAULT_MASK})`}
            aria-label="바꿀 말 (묶음 전체)"
            onChange={(e) => onGroup({ replacement: e.target.value })}
          />
        )}
      </div>
      {more > 0 && (
        <div className="text-[12px] text-body">
          <p>
            원문의 다른 줄에도 이 글자가 {more}번 더 나와요.{" "}
            {actions.has("mask") ? <b>가리기를 골라서 그 줄도 같이 가려져요.</b> : "가리기를 고르면 그 줄도 같이 가려져요."}
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-muted">
            어떤 줄만 그대로 두려면 그 줄을 찾은 곳으로 더한 뒤 &apos;그대로&apos;를 고르세요.
            <button type="button" onClick={onAddMore} className={smallBtn}>
              그 줄도 찾은 곳으로 더하기
            </button>
          </p>
        </div>
      )}
      <details>
        <summary className="cursor-pointer text-[12px] text-muted">한 곳씩 보기</summary>
        <div className="mt-2 flex flex-col gap-2">
          {group.map((f) => (
            <FindingCard
              key={f.id}
              finding={f}
              lines={lines}
              compact
              onScroll={() => onScroll(f.start)}
              onChange={(patch) => onChange(f.id, patch)}
              onRemove={f.by === "admin" ? () => onRemove(f.id) : undefined}
            />
          ))}
        </div>
      </details>
    </div>
  );
}

// ---------------------------------------------------------------- 고른 줄을 찾은 곳으로 더하기
function AddBar({
  barRef,
  selection,
  lines,
  onAdd,
  onCancel,
  onError,
}: {
  barRef: RefObject<HTMLDivElement | null>;
  selection: { start: number; end: number };
  lines: string[];
  onAdd: (item: Omit<Finding, "id">) => void;
  onCancel: () => void;
  onError: (text: string) => void;
}) {
  const [kind, setKind] = useState<FindingKind>("pii");
  const [text, setText] = useState("");
  const [piiKind, setPiiKind] = useState<FindingPiiKind>("name");

  function add() {
    const t = text.trim();
    if (kind === "pii") {
      if (!t) return onError("가릴 글자를 적어 주세요.");
      if (!lines.slice(selection.start - 1, selection.end).some((l) => l.includes(t))) return onError("고른 줄에 그 글자가 없어요. 원문 글자 그대로 적어 주세요.");
    }
    onAdd({
      kind,
      start: selection.start,
      end: selection.end,
      text: kind === "pii" ? t : "",
      pii_kind: kind === "pii" ? piiKind : null,
      reason: "직접 더함",
      suggestion: DEFAULT_SUGGESTION[kind],
      by: "admin",
      action: null,
      replacement: "",
    });
    setText("");
  }

  return (
    <div ref={barRef} className="mt-2 flex shrink-0 scroll-mb-4 flex-col gap-2 rounded-2xl border-2 border-brand bg-surface px-4 py-3">
      <p className="text-[13px] font-bold text-ink">{where(selection)} 고름 → 찾은 곳 더하기</p>
      <div className="flex flex-wrap items-center gap-2">
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value as FindingKind)}
          aria-label="종류"
          className="h-9 rounded-xl border border-line bg-surface px-2 text-[13px] text-ink focus:border-brand focus:outline-none"
        >
          {(Object.keys(KIND_NAME) as FindingKind[]).map((k) => (
            <option key={k} value={k}>
              {KIND_NAME[k]}
            </option>
          ))}
        </select>
        {kind === "pii" && (
          <>
            <select
              value={piiKind}
              onChange={(e) => setPiiKind(e.target.value as FindingPiiKind)}
              aria-label="개인정보 종류"
              className="h-9 rounded-xl border border-line bg-surface px-2 text-[13px] text-ink focus:border-brand focus:outline-none"
            >
              {(Object.keys(PII_NAME) as FindingPiiKind[]).map((k) => (
                <option key={k} value={k}>
                  {PII_NAME[k]}
                </option>
              ))}
            </select>
            <input
              value={text}
              maxLength={200}
              onChange={(e) => setText(e.target.value)}
              placeholder="가릴 글자 (원문 그대로)"
              className="h-9 min-w-0 flex-1 rounded-xl border border-line bg-surface px-3 text-[13px] text-ink placeholder:text-placeholder focus:border-brand focus:outline-none"
            />
          </>
        )}
      </div>
      <div className="flex gap-2">
        <button type="button" onClick={add} className="h-9 rounded-full bg-brand px-4 text-[12px] font-bold text-white hover:bg-brand-dark">
          찾은 곳 더하기
        </button>
        <button type="button" onClick={onCancel} className={smallBtn}>
          고르기 취소
        </button>
      </div>
    </div>
  );
}

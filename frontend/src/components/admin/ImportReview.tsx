// 인터뷰 넣기: 파일 하나 검토 화면 (/admin/imports/[id])
// 상태가 cleaning(원문 확인 필요)이면 이 화면 대신 원문 확인 화면(ImportScanReview)을 보여 준다.
// 왼쪽: 원문 (줄 번호, 개인정보 의심 줄은 노란색, 고른 조각의 줄은 하늘색)
// 오른쪽: 남은 할 일 → 글 정보 → 개인정보 확인 → 사람 → 조각
// AI 가 만든 값은 초안이다. 'AI 추천' 표시가 붙은 태그도 관리자가 확인해야 공개할 수 있다.
// 공개한 파일: 칸이 잠겨 있다. '수정'을 누르면 열리고, '수정한 내용 공개'를 누르면 내리지 않고 고친 내용으로 바로 바뀐다 (그 전까지는 공개된 내용 그대로).
// 저장 버튼으로 초안을 저장하고, 공개 버튼은 저장한 뒤 backend 에서 한 번 더 검사하고 sources·people·chunks 에 넣는다.
"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ConfirmDialog from "../ConfirmDialog";
import ImportScanReview from "./ImportScanReview";
import { areaCls, Field, inputCls, ProblemsBox, saveBtn, mainBtn, Section, Shell, smallBtn, UsageNotice } from "./importUi";
import { ErrorNotice } from "./ui";
import {
  ADMIN_DEMO_ENABLED,
  AdminApiError,
  fetchImport,
  fetchImportPeople,
  formatDateTime,
  publishImport,
  republishImport,
  reanalyzeImport,
  saveImportDraft,
  unpublishImport,
  type DraftChunk,
  type DraftPerson,
  type ImportDetail,
  type ImportDraft,
  type PersonOption,
  type PersonRole,
  type PrepReport,
} from "@/lib/adminApi";
import {
  alumniRefs,
  importProblems,
  isNewerThanPerson,
  joinList,
  MAX_TOPICS,
  PATH_LABEL_MAX_CHARS,
  personCardProblems,
  personName,
  splitList,
  STATUS_MAX_CHARS,
} from "@/lib/importChecks";
import { FIELD_TAGS, PATH_TAGS, TOPIC_TAGS } from "@/lib/tags";

const POLL_MS = 4000;

export { ImportStatusPill } from "./importUi"; // 목록 화면이 여기서 가져다 쓴다

const ROLE_LABEL: Record<PersonRole, string> = { alumni: "졸업생", interviewer: "인터뷰어", other: "그 밖의 사람" };
const PII_KIND: Record<string, string> = { name: "이름", school: "학교", phone: "전화번호", email: "메일", address: "주소", other: "기타" };

export default function ImportReview({ id }: { id: string }) {
  const [detail, setDetail] = useState<ImportDetail | null>(null);
  const [draft, setDraft] = useState<ImportDraft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [people, setPeople] = useState<PersonOption[] | null>(null);
  const [busy, setBusy] = useState<"save" | "publish" | "analyze" | "unpublish" | "republish" | null>(null);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [confirm, setConfirm] = useState<"publish" | "analyze" | "unpublish" | "republish" | null>(null);
  // 공개한 파일을 고치는 중 ('수정'을 누른 뒤). 저장은 '수정한 내용 공개'를 눌러야만 된다 (그 전에는 공개된 내용이 그대로다)
  const [editing, setEditing] = useState(false);
  const [activeChunk, setActiveChunk] = useState<string | null>(null);
  const rawRef = useRef<HTMLDivElement>(null);

  const load = useCallback(() => {
    fetchImport(id)
      .then((d) => {
        setDetail(d);
        setDraft(d.draft);
        setDirty(false);
        setLoadError(null);
      })
      .catch((err) => setLoadError(err instanceof AdminApiError ? err.message : "파일을 불러오지 못했어요."));
  }, [id]);

  useEffect(() => {
    load();
    fetchImportPeople()
      .then(setPeople)
      .catch(() => setPeople([]));
  }, [load]);

  // 분석 중이거나 가릴 곳을 찾는 중이면 몇 초마다 다시 확인
  const status = detail?.item.status;
  useEffect(() => {
    if (status !== "analyzing" && status !== "scanning") return;
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [status, load]);

  // 저장하지 않고 나가려 하면 브라우저가 한 번 묻는다
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  // 공개한 파일: 이 파일이 새로 만든 인물은 이미 DB에 있다. 고칠 때 '이미 있는 ID' 문제로 잡히지 않게 목록에서 뺀다
  const ownNewIds = useMemo(
    () =>
      new Set(
        detail?.item.status === "published"
          ? (detail.draft?.people ?? []).filter((p) => p.role === "alumni" && p.link === "new" && p.person_id).map((p) => p.person_id)
          : [],
      ),
    [detail],
  );
  const personOptions = useMemo(() => (people ?? []).filter((p) => !ownNewIds.has(p.id)), [people, ownNewIds]);
  const existingIds = useMemo(() => new Set(personOptions.map((p) => p.id)), [personOptions]);
  const problems = useMemo(() => (draft ? importProblems(draft, existingIds, personOptions) : []), [draft, existingIds, personOptions]);
  const lines = useMemo(() => (detail?.raw_text ? detail.raw_text.split("\n") : []), [detail]);
  const piiLines = useMemo(() => new Set(draft?.pii.map((f) => f.line) ?? []), [draft]);
  const activeRange = draft?.chunks.find((c) => c.key === activeChunk)?.lines;

  // ---- 초안 고치기
  function change(update: (d: ImportDraft) => ImportDraft) {
    setDraft((d) => (d ? update(d) : d));
    setDirty(true);
    setMessage(null);
  }
  const updatePerson = (ref: string, patch: Partial<DraftPerson>) =>
    change((d) => ({ ...d, people: d.people.map((p) => (p.ref === ref ? { ...p, ...patch } : p)) }));
  const updateChunk = (key: string, patch: Partial<DraftChunk>) =>
    change((d) => ({ ...d, chunks: d.chunks.map((c) => (c.key === key ? { ...c, ...patch } : c)) }));

  function removeChunk(key: string) {
    change((d) => ({ ...d, chunks: d.chunks.filter((c) => c.key !== key) }));
  }

  // 바로 위 조각과 합치기 (AI 가 한 답변을 둘로 잘못 나눴을 때)
  function mergeWithPrevious(key: string) {
    change((d) => {
      const i = d.chunks.findIndex((c) => c.key === key);
      if (i <= 0) return d;
      const prev = d.chunks[i - 1];
      const cur = d.chunks[i];
      const merged: DraftChunk = {
        ...prev,
        content: `${prev.content}\n\n${cur.content}`.trim(),
        question: prev.question || cur.question,
        lines:
          prev.lines.length === 2 && cur.lines.length === 2
            ? [Math.min(prev.lines[0], cur.lines[0]), Math.max(prev.lines[1], cur.lines[1])]
            : prev.lines.length === 2
              ? prev.lines
              : cur.lines,
        topics: Array.from(new Set([...prev.topics, ...cur.topics])).slice(0, MAX_TOPICS),
        confirmed: false,
      };
      return { ...d, chunks: [...d.chunks.slice(0, i - 1), merged, ...d.chunks.slice(i + 1)] };
    });
  }

  // AI 가 놓친 부분을 직접 넣을 때
  function addChunk() {
    change((d) => {
      const used = new Set(d.chunks.map((c) => c.key));
      let n = d.chunks.length + 1;
      while (used.has(`c${String(n).padStart(2, "0")}`)) n += 1;
      const speaker = d.people.find((p) => p.role === "alumni")?.ref ?? d.people[0]?.ref ?? "";
      const chunk: DraftChunk = {
        key: `c${String(n).padStart(2, "0")}`,
        speaker,
        question: "",
        content: "",
        lines: [],
        topics: [],
        topic_detail: [],
        ai_topics: [],
        confirmed: false,
      };
      return { ...d, chunks: [...d.chunks, chunk] };
    });
  }

  function confirmAllChunks() {
    change((d) => {
      const refs = alumniRefs(d);
      return { ...d, chunks: d.chunks.map((c) => (refs.has(c.speaker) && c.topics.length > 0 ? { ...c, confirmed: true } : c)) };
    });
  }

  function scrollToLine(line: number) {
    const el = rawRef.current?.querySelector(`[data-line="${line}"]`);
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }

  // ---- 저장·공개·다시 분석
  async function save(): Promise<boolean> {
    if (!draft) return false;
    setBusy("save");
    try {
      const saved = await saveImportDraft(id, draft);
      setDetail(saved);
      setDirty(false);
      setMessage({ text: "저장했어요.", error: false });
      return true;
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "저장하지 못했어요.", error: true });
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function publish() {
    setConfirm(null);
    if (dirty && !(await save())) return;
    setBusy("publish");
    try {
      const result = await publishImport(id);
      setMessage({ text: `공개했어요. 조각 ${result.chunks}개가 이제 학생 답변에 쓰여요. (글 번호 ${result.source_id})`, error: false });
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "공개하지 못했어요.", error: true });
    } finally {
      setBusy(null);
    }
  }

  // 수정 시작: 공개된 내용은 그대로 둔 채 화면의 초안만 고칠 수 있게 연다. 개인정보 확인은 풀어서 한 번 더 보게 한다
  function startEditing() {
    setDraft((d) => (d ? { ...d, pii_checked: false } : d));
    setEditing(true);
    setDirty(false);
    setMessage(null);
  }
  function cancelEditing() {
    setDraft(detail?.draft ?? null);
    setEditing(false);
    setDirty(false);
    setMessage(null);
  }
  // 수정한 내용 공개: 내리지 않고 고친 내용으로 바로 바꾼다 (실패하면 예전에 공개한 내용이 그대로 남는다)
  async function republish() {
    setConfirm(null);
    if (!draft) return;
    setBusy("republish");
    try {
      const result = await republishImport(id, draft);
      setEditing(false);
      setMessage({ text: `수정한 내용으로 다시 공개했어요. 조각 ${result.chunks}개가 이제 학생 답변에 쓰여요.`, error: false });
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "수정한 내용을 공개하지 못했어요. 공개된 내용은 그대로예요.", error: true });
    } finally {
      setBusy(null);
    }
  }

  // 공개 취소: 공개한 조각·글을 지우고 '검토 필요'로 되돌린다 (고쳐서 다시 공개하거나 파일을 지울 수 있다)
  async function unpublish() {
    setConfirm(null);
    setBusy("unpublish");
    try {
      const result = await unpublishImport(id);
      setMessage({
        text: `공개를 취소했어요. 조각 ${result.chunks}개를 지웠고 이제 학생 답변에 쓰이지 않아요. 고쳐서 다시 공개하거나, 목록에서 이 파일을 지워 주세요.`,
        error: false,
      });
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "공개를 취소하지 못했어요.", error: true });
    } finally {
      setBusy(null);
    }
  }

  async function reanalyze() {
    setConfirm(null);
    setBusy("analyze");
    try {
      await reanalyzeImport(id);
      setMessage(null);
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "다시 분석하지 못했어요.", error: true });
    } finally {
      setBusy(null);
    }
  }

  if (loadError) {
    return (
      <Shell filename={id}>
        <ErrorNotice message={loadError} />
      </Shell>
    );
  }
  if (!detail) {
    return (
      <Shell filename="">
        <p className="text-[14px] text-muted">불러오는 중…</p>
      </Shell>
    );
  }

  const { item } = detail;
  if (item.status === "cleaning") return <ImportScanReview id={id} detail={detail} onChanged={load} />;
  const published = item.status === "published";
  const locked = published && !editing; // 공개한 채 보기만 하는 상태 (칸이 잠긴다)
  // 공개한 글의 졸업생 인물 → '멘토로 추가하기' 링크 (멘토 참여 동의는 인터뷰 공개 동의와 따로다)
  const mentorCandidates = published ? (draft?.people ?? []).filter((p) => p.role === "alumni" && p.person_id) : [];
  const noRaw = !detail.raw_text.trim(); // 공개했다가 취소한 파일: 원문은 공개할 때 지워서 없다
  const refs = draft ? alumniRefs(draft) : new Set<string>();
  const alumniChunks = draft?.chunks.filter((c) => refs.has(c.speaker)) ?? [];

  return (
    <Shell
      filename={item.filename}
      status={item.status}
      actions={
        <>
          {(item.status === "review" || item.status === "failed") && !noRaw && (
            <button type="button" onClick={() => (item.status === "failed" ? reanalyze() : setConfirm("analyze"))} disabled={busy !== null} className={smallBtn}>
              {busy === "analyze" ? "요청하는 중…" : "다시 분석"}
            </button>
          )}
          {published && editing && (
            <>
              <button type="button" onClick={cancelEditing} disabled={busy !== null} className={smallBtn}>
                수정 취소
              </button>
              <button
                type="button"
                onClick={() => setConfirm("republish")}
                disabled={!dirty || problems.length > 0 || busy !== null}
                title={problems.length > 0 ? "남은 할 일을 먼저 끝내 주세요" : !dirty ? "바꾼 내용이 없어요" : undefined}
                className={mainBtn}
              >
                {busy === "republish" ? "공개하는 중…" : "수정한 내용 공개"}
              </button>
            </>
          )}
          {locked && (
            <button type="button" onClick={startEditing} disabled={busy !== null || !draft} className={smallBtn}>
              수정
            </button>
          )}
          {locked && (
            <button
              type="button"
              onClick={() => setConfirm("unpublish")}
              disabled={busy !== null}
              className="h-10 rounded-full border border-danger/50 bg-surface px-5 text-[13px] font-bold text-danger-dark hover:bg-sky disabled:opacity-50"
            >
              {busy === "unpublish" ? "취소하는 중…" : "공개 취소"}
            </button>
          )}
          {item.status === "review" && (
            <>
              <button
                type="button"
                onClick={save}
                disabled={!dirty || busy !== null}
                className={saveBtn}
              >
                {busy === "save" ? "저장하는 중…" : dirty ? "저장" : "저장됨"}
              </button>
              <button
                type="button"
                onClick={() => setConfirm("publish")}
                disabled={problems.length > 0 || busy !== null}
                title={problems.length > 0 ? "남은 할 일을 먼저 끝내 주세요" : undefined}
                className={mainBtn}
              >
                {busy === "publish" ? "공개하는 중…" : "공개"}
              </button>
            </>
          )}
        </>
      }
    >
      {message && (
        <p role={message.error ? "alert" : "status"} className={`mb-4 rounded-2xl px-4 py-3 text-[13px] ${message.error ? "border border-danger/40 bg-surface text-danger" : "bg-sky text-ink"}`}>
          {message.text}
        </p>
      )}

      {item.status === "analyzing" && (
        <div className="rounded-2xl bg-sky px-5 py-6 text-[14px] text-ink">
          AI가 이 파일을 분석하고 있어요. 보통 1분 안팎 걸려요. 이 화면은 끝나면 저절로 바뀌어요.
        </div>
      )}
      {item.status === "scanning" && (
        <div className="rounded-2xl bg-sky px-5 py-6 text-[14px] text-ink">
          AI가 가리거나 뺄 곳을 찾고 있어요. 보통 1분 안팎 걸려요. 끝나면 이 화면이 원문 확인 화면으로 바뀌어요.
        </div>
      )}
      {item.status === "failed" && <ErrorNotice message={item.error ?? "분석하지 못했어요. '다시 분석'을 눌러 주세요."} />}
      {!draft && <UsageNotice lines={detail.usage} summary={item.usage} />}
      {item.status === "review" && noRaw && (
        <div className="mb-6 rounded-2xl bg-sky px-5 py-4 text-[13px] leading-6 text-ink">
          공개를 취소한 파일이에요. 원문은 처음 공개할 때 지워서 없어요 (다시 분석할 수 없어요). 아래 조각을 직접 고치고 개인정보를 다시 확인한 뒤 공개하거나, 목록에서 이
          파일을 지워 주세요.
        </div>
      )}
      {published && (
        <div className="mb-6 rounded-2xl bg-sky px-5 py-4 text-[13px] leading-6 text-ink">
          {formatDateTime(item.published_at)}에 공개했어요 (글 번호 <b>{item.source_id}</b>). 올린 원문은 지웠고, 아래는 공개한 내용이에요.{" "}
          {editing
            ? "지금 고치는 중이에요. '수정한 내용 공개'를 누르기 전까지는 학생에게 예전 내용이 그대로 보여요. 그만두려면 '수정 취소'."
            : "고치려면 위의 '수정'을 눌러 주세요 (내리지 않고 바로 바꿔요). 아예 내리려면 '공개 취소'."}
          {mentorCandidates.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line/60 pt-3">
              <span>멘토 참여에도 동의한 분이면:</span>
              {mentorCandidates.map((p) => (
                <Link
                  key={p.person_id}
                  href={`/admin/mentors?person=${encodeURIComponent(p.person_id)}`}
                  className="rounded-full border border-brand bg-surface px-3 py-1 text-[12px] font-bold text-brand hover:bg-brand hover:text-white"
                >
                  {p.nickname || p.person_id} 멘토로 추가하기
                </Link>
              ))}
              <span className="text-[12px] text-muted">(이미 멘토면 그 멘토의 수정 창이 열려요)</span>
            </div>
          )}
        </div>
      )}

      {draft && (
        <div className={`grid gap-6 ${published || noRaw ? "" : "lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]"}`}>
          {/* 왼쪽: 원문 */}
          {!published && !noRaw && (
            <section aria-label="원문" className="lg:sticky lg:top-6 lg:self-start">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-[14px] font-bold text-ink">원문</h2>
                <span className="text-[12px] text-muted">
                  {lines.length}줄 · <span className="rounded bg-butter px-1">노란 줄</span> 개인정보 의심
                </span>
              </div>
              <div ref={rawRef} className="max-h-[70dvh] overflow-auto rounded-2xl border border-line bg-surface py-3 lg:max-h-[calc(100dvh-9rem)]">
                {lines.map((line, i) => {
                  const n = i + 1;
                  const inChunk = activeRange && activeRange.length === 2 && n >= activeRange[0] && n <= activeRange[1];
                  return (
                    <div key={n} data-line={n} className={`flex gap-3 px-3 text-[13px] leading-6 ${inChunk ? "bg-sky" : piiLines.has(n) ? "bg-butter" : ""}`}>
                      <span className="w-9 shrink-0 text-right text-[11px] leading-6 text-placeholder select-none">{n}</span>
                      <span className="min-w-0 break-words whitespace-pre-wrap text-ink">{line || " "}</span>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* 오른쪽: 편집 */}
          <fieldset disabled={locked || busy !== null} className="flex min-w-0 flex-col gap-8">
            {!locked && (
              <ProblemsBox
                problems={problems}
                doneText={editing ? "모두 확인했어요. 수정한 내용을 공개할 수 있어요." : "모두 확인했어요. 공개할 수 있어요."}
                todoTitle={editing ? "수정한 내용을 공개하기 전에 남은 할 일" : "공개 전에 남은 할 일"}
              />
            )}

            {/* 글 정보 */}
            <Section title="글 정보">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="제목" className="sm:col-span-2">
                  <input className={inputCls} value={draft.source.title} maxLength={200} onChange={(e) => change((d) => ({ ...d, source: { ...d.source, title: e.target.value } }))} />
                </Field>
                <Field label="종류">
                  <select
                    className={inputCls}
                    value={draft.source.source_type}
                    onChange={(e) => change((d) => ({ ...d, source: { ...d.source, source_type: e.target.value as ImportDraft["source"]["source_type"] } }))}
                  >
                    <option>졸업생 인터뷰</option>
                    <option>졸업생 에세이</option>
                  </select>
                </Field>
                <Field label="날짜 (인터뷰·글을 쓴 날)">
                  <input
                    type="date"
                    className={inputCls}
                    value={draft.source.published_at ?? ""}
                    onChange={(e) => change((d) => ({ ...d, source: { ...d.source, published_at: e.target.value || null } }))}
                  />
                </Field>
                <Field label="공개 등급" className="sm:col-span-2" hint="확실하지 않으면 L1. L3은 본인이 실명·원문 공개에 동의했을 때만 (docs/DATA.md 2장)">
                  <select
                    className={inputCls}
                    value={draft.source.visibility}
                    onChange={(e) => change((d) => ({ ...d, source: { ...d.source, visibility: e.target.value as ImportDraft["source"]["visibility"] } }))}
                  >
                    <option value="L1">L1 · 익명으로 답변 근거로만</option>
                    <option value="L2">L2 · 익명으로 원문 구간까지 보여줌</option>
                    <option value="L3">L3 · 제목·원문 링크·원문 구간 공개</option>
                  </select>
                </Field>
              </div>
              {draft.note && <p className="mt-3 rounded-xl border border-line bg-surface px-3 py-2 text-[12px] text-body">AI 메모: {draft.note}</p>}
              {draft.prep && <PrepNotice prep={draft.prep} />}
              <UsageNotice lines={detail.usage} summary={item.usage} />
            </Section>

            {/* 개인정보 */}
            <Section title={`개인정보 의심 부분 ${draft.pii.length}개`}>
              {draft.pii.length === 0 ? (
                <p className="text-[13px] text-muted">찾은 부분이 없어요. 그래도 원문을 한 번 훑어봐 주세요.</p>
              ) : (
                <ul className="flex flex-col gap-1">
                  {draft.pii.map((f) => (
                    <li key={`${f.line}-${f.text}`}>
                      <button type="button" onClick={() => scrollToLine(f.line)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-[13px] hover:bg-sky">
                        <span className="w-12 shrink-0 text-[11px] text-muted">{f.line}줄</span>
                        <span className="rounded bg-butter px-1.5 text-ink">{f.text}</span>
                        <span className="text-[11px] text-muted">
                          {PII_KIND[f.kind] ?? f.kind}
                          {f.by === "rule" ? " · 규칙" : ""}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <label className="mt-3 flex cursor-pointer items-start gap-2 rounded-xl border border-line bg-surface px-3 py-3 text-[13px] text-ink">
                <input
                  type="checkbox"
                  checked={draft.pii_checked}
                  onChange={(e) => change((d) => ({ ...d, pii_checked: e.target.checked }))}
                  className="mt-0.5 size-4 accent-brand"
                />
                <span>
                  모두 확인했어요. 학생에게 보이면 안 되는 부분은 아래 조각 내용에서 지웠어요.
                  <span className="block text-[12px] text-muted">조각 내용만 학생 답변에 쓰여요. 원문은 공개할 때 지워져요.</span>
                </span>
              </label>
            </Section>

            {/* 사람 */}
            <Section title={`말한 사람 ${draft.people.length}명`} hint="졸업생의 말만 조각이 돼요. 인터뷰어·그 밖의 사람의 말은 공개되지 않아요.">
              <div className="flex flex-col gap-4">
                {draft.people.map((p) => (
                  <PersonCard key={p.ref} draft={draft} person={p} options={personOptions} existingIds={existingIds} onChange={(patch) => updatePerson(p.ref, patch)} />
                ))}
              </div>
            </Section>

            {/* 조각 */}
            <Section
              title={`조각 ${alumniChunks.length}개 (확인 ${alumniChunks.filter((c) => c.confirmed).length})`}
              hint="AI가 원문에서 잘라 온 그대로예요. 학생에게 보이면 안 되는 부분은 내용에서 지워 주세요."
              action={
                !locked && (
                  <button type="button" onClick={confirmAllChunks} className={smallBtn} title="태그가 있는 졸업생 조각을 모두 확인으로 바꿔요">
                    태그 있는 조각 모두 확인
                  </button>
                )
              }
            >
              <div className="flex flex-col gap-4">
                {draft.chunks.map((c, i) => (
                  <ChunkCard
                    key={c.key}
                    chunk={c}
                    people={draft.people}
                    isAlumni={refs.has(c.speaker)}
                    active={activeChunk === c.key}
                    canMerge={i > 0}
                    onHover={() => setActiveChunk(c.key)}
                    onFocus={() => {
                      setActiveChunk(c.key);
                      if (c.lines[0]) scrollToLine(c.lines[0]);
                    }}
                    onChange={(patch) => updateChunk(c.key, patch)}
                    onMerge={() => mergeWithPrevious(c.key)}
                    onRemove={() => removeChunk(c.key)}
                  />
                ))}
                {!locked && (
                  <button type="button" onClick={addChunk} className="h-11 rounded-2xl border-2 border-dashed border-line text-[13px] text-body hover:border-brand hover:text-brand">
                    + 조각 직접 추가
                  </button>
                )}
              </div>
            </Section>
          </fieldset>
        </div>
      )}

      {confirm === "publish" && draft && (
        <ConfirmDialog
          title="공개할까요?"
          body={ADMIN_DEMO_ENABLED ? `예시 조각 ${alumniChunks.length}개를 담은 인터뷰를 이 탭에서 공개 상태로 바꿔요.`
            : `졸업생 조각 ${alumniChunks.length}개가 바로 학생 답변의 근거로 쓰여요. 공개하면 올린 원문은 지워지고, 이 화면에서는 더 고칠 수 없어요.`}
          cancelLabel="취소"
          confirmLabel="공개"
          onCancel={() => setConfirm(null)}
          onConfirm={publish}
        />
      )}
      {confirm === "republish" && draft && (
        <ConfirmDialog
          title="수정한 내용으로 다시 공개할까요?"
          body={ADMIN_DEMO_ENABLED ? "이 탭에서 공개된 예시 인터뷰를 수정한 내용으로 교체해요."
            : `지금 공개된 내용을 내리지 않고, 고친 내용(졸업생 조각 ${alumniChunks.length}개)으로 바로 바꿔요. 학생 답변에 곧바로 반영돼요. 임베딩을 다시 만들어서 비용이 조금 들어요 (1센트 미만).`}
          warning={ADMIN_DEMO_ENABLED ? undefined : "이미 학생에게 나간 답변(학생 화면의 대화, 질문 기록)은 바뀌지 않아요."}
          cancelLabel="취소"
          confirmLabel="수정한 내용 공개"
          onCancel={() => setConfirm(null)}
          onConfirm={republish}
        />
      )}
      {confirm === "unpublish" && (
        <ConfirmDialog
          title="공개를 취소할까요?"
          body={ADMIN_DEMO_ENABLED ? "이 탭에서 예시 인터뷰를 '검토 필요' 상태로 되돌려요."
            : `이 파일이 공개한 조각 ${alumniChunks.length}개와 글을 지워요. 지우면 학생 답변에 더 쓰이지 않고, 파일은 '검토 필요'로 돌아가 고쳐서 다시 공개할 수 있어요.`}
          warning={ADMIN_DEMO_ENABLED ? undefined : "이미 학생에게 나간 답변(학생 화면의 대화, 질문 기록)은 되돌릴 수 없어요."}
          tone="danger"
          cancelLabel="닫기"
          confirmLabel="공개 취소"
          onCancel={() => setConfirm(null)}
          onConfirm={unpublish}
        />
      )}
      {confirm === "analyze" && (
        <ConfirmDialog
          title={ADMIN_DEMO_ENABLED ? "준비된 예시 초안을 다시 불러올까요?" : "AI 분석을 다시 할까요?"}
          body="지금까지 고친 사람·조각·태그는 모두 사라지고 새 초안으로 바뀌어요."
          cancelLabel="취소"
          confirmLabel="다시 분석"
          onCancel={() => setConfirm(null)}
          onConfirm={reanalyze}
        />
      )}
    </Shell>
  );
}

const PREP_FORMAT: Record<PrepReport["format"], string> = {
  speaker_time: "받아쓰기 대본 (말한 사람 + 시간)",
  participant_time: "받아쓰기 대본 (참석자 번호 + 시간)",
  time_only: "받아쓰기 대본 (시간만, 말한 사람 표시 없음)",
  plain: "일반 글 (기사형 인터뷰·에세이·문단만 있는 대본)",
};
const PREP_HEADER: Record<string, string> = { title: "제목", date: "인터뷰 날짜", nickname: "별명", speakers: "화자", visibility: "공개 등급", mask_request: "가려 달라는 요청", memo: "메모" };

// 올릴 때 자동으로 정리한 내용 (AI 가 아니라 규칙으로 한 일). 원문에서 무엇이 바뀌었는지 사람이 알 수 있게 보여 준다.
function PrepNotice({ prep }: { prep: PrepReport }) {
  const header = Object.entries(prep.header);
  const hidden = prep.corrections_total - prep.corrections.length;
  return (
    <div className="mt-3 rounded-xl border border-line bg-surface px-3 py-2 text-[12px] leading-relaxed text-body">
      <p className="font-bold">올릴 때 자동으로 정리한 내용</p>
      <ul className="mt-1 list-disc pl-4">
        <li>알아본 형식: {PREP_FORMAT[prep.format]}</li>
        {prep.format !== "plain" && <li>시간 표시를 지우고, 말한 사람이 바뀔 때마다 빈 줄로 나눴어요 (말 차례 {prep.turns}개).</li>}
        {prep.format === "time_only" && <li>말한 사람 표시가 없는 대본이에요. 누가 말했는지는 AI가 내용으로 짐작했으니 조각마다 꼭 확인해 주세요.</li>}
        {prep.dropped_backchannels > 0 && <li>&quot;네&quot;, &quot;음&quot; 같은 맞장구만 있는 말 {prep.dropped_backchannels}개를 뺐어요. 왼쪽 원문에도 보이지 않아요.</li>}
        {prep.removed_footer_lines > 0 && <li>맨 끝의 내보내기 꼬리 줄 {prep.removed_footer_lines}개를 뺐어요.</li>}
        {header.length > 0 && <li>머리말에서 읽은 값: {header.map(([key, value]) => `${PREP_HEADER[key] ?? key} ${value}`).join(" · ")}</li>}
        {prep.cleaned && (
          <li>
            원문 확인에서 처리한 내용: 뺀 줄 {prep.cleaned.dropped_lines}개 · 가린 곳 {prep.cleaned.masked}개 · 고쳐 쓴 곳 {prep.cleaned.rewritten}개 · 그대로 둔 곳{" "}
            {prep.cleaned.kept}개
          </li>
        )}
      </ul>
      {prep.corrections_total > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer font-bold">받아쓰기 교정 {prep.corrections_total}곳 (눌러서 확인)</summary>
          <p className="mt-1 text-muted">
            단어장에 있는 말을 자동으로 바꿨어요. 잘못 바꾼 곳이 있으면 그 줄의 조각 내용을 직접 고쳐 주세요.
            {prep.cleaned && " 원문 확인에서 줄을 빼거나 고쳐 써서, 아래 줄 번호는 지금 왼쪽 원문과 다를 수 있어요 (원문 확인 전 기준)."}
          </p>
          <ul className="mt-1 list-disc pl-4">
            {prep.corrections.map((c, i) => (
              <li key={i}>
                {c.line}번째 줄: {c.before} → {c.after}
              </li>
            ))}
            {hidden > 0 && <li>그 밖에 {hidden}곳</li>}
          </ul>
        </details>
      )}
    </div>
  );
}

// 쉼표 목록 칸: 칸을 떠날 때 내용이 바뀌었으면만 저장한다 (그냥 지나가면 '확인함'이 풀리지 않게)
function ListInput({ value, placeholder, onCommit }: { value: string[]; placeholder?: string; onCommit: (v: string[]) => void }) {
  return (
    <input
      className={inputCls}
      placeholder={placeholder}
      defaultValue={joinList(value)}
      onBlur={(e) => {
        const next = splitList(e.target.value);
        if (joinList(next) !== joinList(value)) onCommit(next);
      }}
    />
  );
}

// 태그 고르기. AI 가 추천한 태그에는 작은 'AI' 표시
function TagChips({
  options,
  selected,
  ai,
  max,
  onChange,
}: {
  options: Record<string, string>;
  selected: string[];
  ai: string[];
  max?: number;
  onChange: (next: string[]) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {Object.entries(options).map(([code, name]) => {
        const on = selected.includes(code);
        const full = max !== undefined && !on && selected.length >= max;
        return (
          <button
            key={code}
            type="button"
            aria-pressed={on}
            disabled={full}
            onClick={() => onChange(on ? selected.filter((x) => x !== code) : [...selected, code])}
            className={`inline-flex h-8 items-center gap-1 rounded-full border px-3 text-[12px] transition-colors disabled:opacity-40 ${
              on ? "border-brand bg-brand font-bold text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"
            }`}
          >
            {name}
            {ai.includes(code) && (
              <span className={`rounded px-1 text-[9px] leading-4 font-bold ${on ? "bg-white/25 text-white" : "bg-butter text-ink"}`} title="AI 추천">
                AI
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

function ConfirmToggle({ confirmed, onChange }: { confirmed: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      aria-pressed={confirmed}
      onClick={() => onChange(!confirmed)}
      className={`h-8 shrink-0 rounded-full px-4 text-[12px] font-bold transition-colors ${
        confirmed ? "bg-brand text-white" : "border border-brand bg-surface text-brand hover:bg-sky"
      }`}
    >
      {confirmed ? "확인함 ✓" : "확인"}
    </button>
  );
}

// ---------------------------------------------------------------- 사람 카드
// 선배 카드에 그대로 보이는 두 말 (근황·택한 길). 규칙을 어기면 칸 아래에 바로 보여 준다 (lib/importChecks.ts)
function CardTextFields({ draft, person: p, linked, edit }: { draft: ImportDraft; person: DraftPerson; linked?: PersonOption; edit: (patch: Partial<DraftPerson>) => void }) {
  const problems = personCardProblems(draft, p, linked);
  const existingLabel = p.link === "existing" ? (linked?.path_label ?? "").trim() : "";
  // 갱신하지 않는 연결: 이미 있는 택한 길은 바꾸지 않는다 (칸 대신 지금 값을 보여 준다)
  const lockedLabel = p.link === "existing" && !p.update_person && !!existingLabel;
  const warn = (list: string[]) => (list.length ? "border-danger" : "");
  return (
    <div className="rounded-xl border border-line bg-canvas px-3 py-3">
      <p className="text-[12px] font-bold text-ink">선배 카드에 보이는 말</p>
      <p className="mt-0.5 text-[12px] text-muted">학생에게 선배 카드로 보이는 말이에요. 학교·회사 이름은 빼 주세요.</p>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {lockedLabel ? (
          <div className="flex min-w-0 flex-col gap-1.5">
            <span className="text-[12px] font-bold text-body">택한 길</span>
            <p className="flex min-h-10 items-center rounded-xl border border-line bg-canvas px-3 text-[13px] text-ink">{existingLabel}</p>
            <span className="text-[11px] text-muted">이 인물에 이미 정해진 값이에요. 바꾸려면 아래 &apos;인물 정보 갱신&apos;을 켜 주세요.</span>
          </div>
        ) : (
          <Field
            label={`택한 길 (8~${PATH_LABEL_MAX_CHARS}자, 예: 검정고시로 대학에 간 길)`}
            hint={
              problems.pathLabel[0] ??
              (existingLabel ? `이 값으로 바꿔요. 이 인물의 다른 글 카드도 함께 바뀌어요 (옛 값: ${existingLabel})` : `${(p.path_label ?? "").trim().length}자`)
            }
          >
            <input
              className={`${inputCls} ${warn(problems.pathLabel)}`}
              value={p.path_label ?? ""}
              maxLength={40}
              placeholder="예: 인턴 거쳐 마케터가 된 길"
              onChange={(e) => edit({ path_label: e.target.value })}
            />
            {existingLabel && (p.path_label ?? "").trim() !== existingLabel && (
              <button type="button" onClick={() => edit({ path_label: existingLabel })} className={`${smallBtn} self-start`}>
                옛 값 그대로 쓰기
              </button>
            )}
          </Field>
        )}
        <Field label={`인터뷰 당시 근황 (${STATUS_MAX_CHARS}자 이내, 예: 대학 졸업 준비)`} hint={problems.status[0] ?? `${(p.status_at_interview ?? "").trim().length}자 · 이 글을 쓴 때 기준`}>
          <input
            className={`${inputCls} ${warn(problems.status)}`}
            value={p.status_at_interview ?? ""}
            maxLength={40}
            placeholder="예: 대학 재학 · 개발 인턴"
            onChange={(e) => edit({ status_at_interview: e.target.value })}
          />
        </Field>
      </div>
    </div>
  );
}

function PersonCard({
  draft,
  person: p,
  options,
  existingIds,
  onChange,
}: {
  person: DraftPerson;
  draft: ImportDraft;
  options: PersonOption[];
  existingIds: Set<string>;
  onChange: (patch: Partial<DraftPerson>) => void;
}) {
  const alumni = p.role === "alumni";
  const linked = p.link === "existing" ? options.find((o) => o.id === p.person_id) : undefined;
  const idTaken = p.link === "new" && existingIds.has(p.person_id);
  // 같은 별명이 DB 에 있으면 연결을 먼저 제안한다
  const sameName = p.link === "new" && p.nickname ? options.find((o) => o.nickname === p.nickname) : undefined;
  const edit = (patch: Partial<DraftPerson>) => onChange({ ...patch, confirmed: false });

  return (
    <article className={`rounded-2xl border px-4 py-4 ${alumni ? "border-line bg-surface" : "border-dashed border-line bg-canvas"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-sky px-2.5 py-0.5 text-[11px] font-bold text-brand">{p.ref}</span>
        <span className="text-[14px] font-bold text-ink">{personName(p)}</span>
        {p.label && <span className="text-[12px] text-muted">원문 표시: {p.label}</span>}
        <select
          aria-label={`${personName(p)} 역할`}
          value={p.role}
          onChange={(e) => edit({ role: e.target.value as PersonRole })}
          className="ml-auto h-8 rounded-full border border-line bg-surface px-3 text-[12px] text-ink"
        >
          {Object.entries(ROLE_LABEL).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
        {alumni && <ConfirmToggle confirmed={p.confirmed} onChange={(v) => onChange({ confirmed: v })} />}
      </div>

      {alumni && (
        <div className="mt-4 flex flex-col gap-3">
          <div role="radiogroup" aria-label="인물 연결" className="flex gap-2">
            {(["new", "existing"] as const).map((v) => (
              <button
                key={v}
                type="button"
                role="radio"
                aria-checked={p.link === v}
                onClick={() => edit({ link: v, person_id: v === "existing" ? "" : p.person_id || "p-" })}
                className={`h-8 rounded-full border px-3 text-[12px] ${p.link === v ? "border-brand bg-sky font-bold text-brand" : "border-line bg-surface text-body"}`}
              >
                {v === "new" ? "새 인물로 추가" : "DB에 있는 인물에 연결"}
              </button>
            ))}
          </div>

          {sameName && (
            <p className="rounded-xl bg-butter px-3 py-2 text-[12px] text-ink">
              DB에 같은 별명 &lsquo;{sameName.nickname}&rsquo;({sameName.id})이 있어요. 같은 사람이면{" "}
              <button
                type="button"
                onClick={() => edit({ link: "existing", person_id: sameName.id, update_person: isNewerThanPerson(draft.source.published_at, sameName) })}
                className="font-bold text-brand underline"
              >
                그 인물에 연결
              </button>
              하세요.
            </p>
          )}

          <CardTextFields draft={draft} person={p} linked={linked} edit={edit} />

          {p.link === "existing" ? (
            <>
              <Field label="연결할 인물" hint={linked ? "별명·실명은 DB 값을 그대로 써요." : undefined}>
                <select
                  className={inputCls}
                  value={p.person_id}
                  onChange={(e) => {
                    const picked = options.find((o) => o.id === e.target.value);
                    // 이 글이 그 인물의 기존 정보보다 최신이면 '인물 정보 갱신'을 기본으로 켠다
                    edit({ person_id: e.target.value, update_person: isNewerThanPerson(draft.source.published_at, picked) });
                  }}
                >
                  <option value="">고르세요</option>
                  {options.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.nickname} ({o.id})
                    </option>
                  ))}
                </select>
              </Field>
              {linked && <UpdatePersonFields draft={draft} person={p} linked={linked} edit={edit} />}
            </>
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="별명 (화면·검색에 쓰는 이름)">
                  <input className={inputCls} value={p.nickname} maxLength={50} onChange={(e) => edit({ nickname: e.target.value })} />
                </Field>
                <Field label="인물 ID" hint={idTaken ? "이미 있는 ID예요" : "p- + 영어 소문자·숫자·'-'"}>
                  <input
                    className={`${inputCls} ${idTaken ? "border-danger" : ""}`}
                    value={p.person_id}
                    maxLength={64}
                    onChange={(e) => edit({ person_id: e.target.value.toLowerCase().replace(/\s+/g, "-") })}
                  />
                </Field>
                <Field label="실명 (선택, DB에만 저장)" hint="학생 화면·답변에는 나가지 않아요">
                  <input className={inputCls} value={p.real_name} maxLength={50} onChange={(e) => edit({ real_name: e.target.value })} />
                </Field>
                <Field label="기관 (학교·회사 이름, 쉼표로)">
                  <ListInput value={p.organizations} onCommit={(v) => edit({ organizations: v })} />
                </Field>
                <Field label="진로 경로 한 줄" className="sm:col-span-2">
                  <input className={inputCls} value={p.path_summary} maxLength={300} placeholder="예: 거캠 엑시트 → 특성화고 재입학 → IT 기업 취업" onChange={(e) => edit({ path_summary: e.target.value })} />
                </Field>
              </div>
              <div className="flex flex-col gap-2">
                <span className="text-[12px] font-bold text-body">진로 경로 태그</span>
                <TagChips options={PATH_TAGS} selected={p.career_paths} ai={p.ai_career_paths} onChange={(v) => edit({ career_paths: v })} />
                {p.career_paths.includes("etc") && (
                  <ListInput value={p.path_detail} placeholder="기타 경로 상세 (쉼표로)" onCommit={(v) => edit({ path_detail: v })} />
                )}
              </div>
              <div className="flex flex-col gap-2">
                <span className="text-[12px] font-bold text-body">분야 태그</span>
                <TagChips options={FIELD_TAGS} selected={p.career_fields} ai={p.ai_career_fields} onChange={(v) => edit({ career_fields: v })} />
                <ListInput
                  value={p.field_detail}
                  placeholder={p.career_fields.includes("etc") ? "기타 분야 상세 (필수, 쉼표로)" : "구체적인 전공 등 (선택, 쉼표로)"}
                  onCommit={(v) => edit({ field_detail: v })}
                />
              </div>
            </>
          )}
        </div>
      )}
    </article>
  );
}

// '있는 인물에 연결'일 때: 이 인터뷰 내용으로 인물 정보를 갱신할지 고른다.
// 켜면 진로 경로 한 줄은 옛 값과 새 값을 나란히 보고 고르거나 고치고(택한 길은 위 '선배 카드에 보이는 말'에서), 태그·상세·기관은 기존 값에 합쳐진다.
function UpdatePersonFields({ draft, person: p, linked, edit }: { draft: ImportDraft; person: DraftPerson; linked: PersonOption; edit: (patch: Partial<DraftPerson>) => void }) {
  const newer = isNewerThanPerson(draft.source.published_at, linked);
  const oldSummary = (linked.path_summary ?? "").trim();
  const tagNames = (codes: string[], names: Record<string, string>) => codes.map((c) => names[c] ?? c).join(", ") || "없음";
  return (
    <div className={`rounded-xl border px-3 py-3 ${p.update_person ? "border-brand bg-surface" : "border-line bg-canvas"}`}>
      <label className="flex cursor-pointer items-start gap-2 text-[13px] text-ink">
        <input type="checkbox" className="mt-0.5 size-4 accent-brand" checked={!!p.update_person} onChange={(e) => edit({ update_person: e.target.checked })} />
        <span>
          <b>이 인터뷰 내용으로 인물 정보 갱신</b>
          <span className="block text-[12px] text-muted">
            {draft.source.published_at
              ? newer
                ? `이 글(${draft.source.published_at})이 지금 인물 정보(${linked.as_of_date ?? "날짜 없음"} 기준)보다 최신이에요.`
                : `이 글(${draft.source.published_at})은 지금 인물 정보(${linked.as_of_date} 기준)보다 예전 글이에요. 보통은 끄고 둬요.`
              : "이 글의 날짜가 없어서 최신인지 알 수 없어요. 날짜를 먼저 확인해 주세요."}{" "}
            별명·실명은 바뀌지 않고, 예전 글의 근황도 그대로예요.
          </span>
        </span>
      </label>

      {p.update_person ? (
        <div className="mt-3 flex flex-col gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex min-w-0 flex-col gap-1.5">
              <span className="text-[12px] font-bold text-body">진로 경로 한 줄 · 옛 값</span>
              <p className="min-h-10 rounded-xl border border-line bg-canvas px-3 py-2 text-[13px] leading-6 text-body">{oldSummary || "없음"}</p>
            </div>
            <Field label="진로 경로 한 줄 · 새 값 (이 값으로 바뀌어요)" hint="옛 값에 새 단계를 이어 적어도 돼요.">
              <textarea className={areaCls} rows={2} value={p.path_summary} maxLength={300} onChange={(e) => edit({ path_summary: e.target.value })} />
              {oldSummary && p.path_summary.trim() !== oldSummary && (
                <button type="button" onClick={() => edit({ path_summary: oldSummary })} className={`${smallBtn} self-start`}>
                  옛 값 그대로 쓰기
                </button>
              )}
            </Field>
          </div>
          <p className="text-[12px] text-muted">아래 태그·기관은 덮어쓰지 않고 기존 값에 <b>합쳐져요</b>. 이 인물의 예전 글 조각의 태그도 같이 맞춰져요.</p>
          <div className="flex flex-col gap-2">
            <span className="text-[12px] font-bold text-body">
              진로 경로 태그 (더할 것) <span className="font-normal text-muted">· 기존: {tagNames(linked.career_paths, PATH_TAGS)}</span>
            </span>
            <TagChips options={PATH_TAGS} selected={p.career_paths} ai={p.ai_career_paths} onChange={(v) => edit({ career_paths: v })} />
            {p.career_paths.includes("etc") && <ListInput value={p.path_detail} placeholder="기타 경로 상세 (쉼표로)" onCommit={(v) => edit({ path_detail: v })} />}
          </div>
          <div className="flex flex-col gap-2">
            <span className="text-[12px] font-bold text-body">
              분야 태그 (더할 것) <span className="font-normal text-muted">· 기존: {tagNames(linked.career_fields, FIELD_TAGS)}</span>
            </span>
            <TagChips options={FIELD_TAGS} selected={p.career_fields} ai={p.ai_career_fields} onChange={(v) => edit({ career_fields: v })} />
            <ListInput
              value={p.field_detail}
              placeholder={p.career_fields.includes("etc") ? "기타 분야 상세 (필수, 쉼표로)" : "구체적인 전공 등 (선택, 쉼표로)"}
              onCommit={(v) => edit({ field_detail: v })}
            />
          </div>
          <Field label="기관 (더할 학교·회사 이름, 쉼표로)" hint={`기존: ${(linked.organizations ?? []).join(", ") || "없음"}`}>
            <ListInput value={p.organizations} onCommit={(v) => edit({ organizations: v })} />
          </Field>
        </div>
      ) : (
        <p className="mt-2 text-[12px] text-muted">
          끄면 인물 정보는 그대로 두고 이 글만 연결해요. 진로 경로 한 줄: {oldSummary || "없음"} · 태그는 DB 값을 그대로 써요.
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- 조각 카드
function ChunkCard({
  chunk: c,
  people,
  isAlumni,
  active,
  canMerge,
  onHover,
  onFocus,
  onChange,
  onMerge,
  onRemove,
}: {
  chunk: DraftChunk;
  people: DraftPerson[];
  isAlumni: boolean;
  active: boolean;
  canMerge: boolean;
  onHover: () => void;
  onFocus: () => void;
  onChange: (patch: Partial<DraftChunk>) => void;
  onMerge: () => void;
  onRemove: () => void;
}) {
  const edit = (patch: Partial<DraftChunk>) => onChange({ ...patch, confirmed: false });
  return (
    <article
      onFocusCapture={onFocus}
      onMouseEnter={onHover}
      className={`rounded-2xl border px-4 py-4 transition-colors ${
        !isAlumni ? "border-dashed border-line bg-canvas opacity-70" : c.confirmed ? "border-brand/40 bg-surface" : active ? "border-brand bg-surface" : "border-line bg-surface"
      }`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12px] font-bold text-ink">{c.key}</span>
        <span className="text-[11px] text-muted">{c.lines.length === 2 ? `원문 ${c.lines[0]}–${c.lines[1]}줄` : "직접 추가"}</span>
        <select
          aria-label={`${c.key} 말한 사람`}
          value={c.speaker}
          onChange={(e) => edit({ speaker: e.target.value })}
          className="h-8 rounded-full border border-line bg-surface px-3 text-[12px] text-ink"
        >
          {people.map((p) => (
            <option key={p.ref} value={p.ref}>
              {personName(p)} · {ROLE_LABEL[p.role]}
            </option>
          ))}
        </select>
        {!isAlumni && <span className="text-[11px] text-muted">졸업생이 아니라 공개되지 않아요</span>}
        <div className="ml-auto flex items-center gap-1.5">
          {canMerge && (
            <button type="button" onClick={onMerge} className={smallBtn} title="바로 위 조각에 이 조각 내용을 붙여요">
              위와 합치기
            </button>
          )}
          <button type="button" onClick={onRemove} className={`${smallBtn} hover:text-danger-dark`}>
            빼기
          </button>
          {isAlumni && <ConfirmToggle confirmed={c.confirmed} onChange={(v) => onChange({ confirmed: v })} />}
        </div>
      </div>

      <div className="mt-3 flex flex-col gap-2">
        <textarea aria-label={`${c.key} 질문`} className={areaCls} rows={1} placeholder="질문 (에세이는 비워 두기)" value={c.question} onChange={(e) => edit({ question: e.target.value })} />
        <textarea
          aria-label={`${c.key} 내용`}
          className={areaCls}
          rows={Math.min(10, Math.max(3, Math.ceil(c.content.length / 60)))}
          placeholder="졸업생이 한 말 (원문 그대로)"
          value={c.content}
          onChange={(e) => edit({ content: e.target.value })}
        />
        <div className="flex items-center justify-between text-[11px] text-muted">
          <span>주제 태그 (1~2개)</span>
          <span>{c.content.length.toLocaleString()}자</span>
        </div>
        <TagChips options={TOPIC_TAGS} selected={c.topics} ai={c.ai_topics} max={MAX_TOPICS} onChange={(v) => edit({ topics: v })} />
        {c.topics.includes("etc") && (
          <ListInput value={c.topic_detail} placeholder="기타 주제 상세 (쉼표로)" onCommit={(v) => edit({ topic_detail: v })} />
        )}
      </div>
    </article>
  );
}

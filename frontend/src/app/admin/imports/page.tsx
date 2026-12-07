// 인터뷰 넣기: 올리기 + 파일 목록 (주소 "/admin/imports")
// txt 여러 개를 끌어다 놓거나 골라서 한 번에 올린다 → 파일마다 AI 가 뒤에서 분석한다 (분석 중 → 검토 필요).
// '검토'를 누르면 파일별 검토 화면(/admin/imports/[id])에서 사람·조각·태그·개인정보를 확인하고 공개한다.
// 분석 중인 파일이 있으면 몇 초마다 목록을 다시 받는다.
"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import ConfirmDialog from "@/components/ConfirmDialog";
import { UploadIcon } from "@/components/icons";
import { AdminPage, ErrorNotice, PageTitle, Pagination, tableWrap, td, th } from "@/components/admin/ui";
import { ImportStatusPill } from "@/components/admin/ImportReview";
import { formatUsd, usageTitle } from "@/components/admin/importUi";
import {
  ADMIN_DEMO_ENABLED,
  AdminApiError,
  deleteImport,
  fetchImports,
  formatDateTime,
  MAX_IMPORT_CHARS,
  MAX_IMPORT_FILES,
  PAGE_SIZE,
  reanalyzeImport,
  uploadImports,
  type ImportItem,
  type Paged,
  type UploadMeta,
} from "@/lib/adminApi";
import { MAX_META_TITLE, metaFromHeader, metaProblems, readHeader, readTextFile } from "@/lib/importChecks";
import UploadMetaForm, { type StagedFile } from "@/components/admin/UploadMetaForm";

const POLL_MS = 4000;

export default function ImportsPage() {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Paged<ImportItem> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [toDelete, setToDelete] = useState<ImportItem | null>(null);
  const [staged, setStaged] = useState<StagedFile[]>([]); // 골랐지만 아직 올리지 않은 파일 (칸을 채우는 중)
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    fetchImports({ page })
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((err) => setError(err instanceof AdminApiError ? err.message : "목록을 불러오지 못했어요."));
  }, [page]);

  useEffect(() => {
    load();
  }, [load]);

  // 분석 중이거나 가릴 곳을 찾는 중인 파일이 있으면 몇 초마다 다시 확인
  const analyzing = data?.items.some((i) => i.status === "analyzing" || i.status === "scanning");
  useEffect(() => {
    if (!analyzing) return;
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [analyzing, load]);

  // 1단계: 파일을 고르면 '올릴 파일'에 쌓는다 (txt 머리말이 있으면 그 값으로 칸을 미리 채운다)
  async function handleFiles(list: FileList | File[]) {
    const files = Array.from(list).filter((f) => f.name.toLowerCase().endsWith(".txt"));
    const skipped = Array.from(list).length - files.length;
    if (files.length === 0) {
      setMessage({ text: "txt 파일만 올릴 수 있어요.", error: true });
      return;
    }
    if (staged.length + files.length > MAX_IMPORT_FILES) {
      setMessage({ text: `한 번에 ${MAX_IMPORT_FILES}개까지 올릴 수 있어요. 나눠서 올려 주세요.`, error: true });
      return;
    }
    setMessage(null);
    try {
      const texts = await Promise.all(files.map(async (f) => ({ filename: f.name, text: await readTextFile(f) })));
      const tooLong = texts.find((t) => t.text.length > MAX_IMPORT_CHARS);
      if (tooLong) throw new AdminApiError(422, `${tooLong.filename}: ${MAX_IMPORT_CHARS.toLocaleString()}자를 넘어요. 파일을 나눠 올려 주세요.`);
      const empty = texts.find((t) => !t.text.trim());
      if (empty) throw new AdminApiError(422, `${empty.filename}: 내용이 비어 있어요.`);
      const added: StagedFile[] = texts.map((t) => {
        const header = readHeader(t.text);
        const fromTxt = header ? metaFromHeader(header.values) : {};
        return {
          key: `${t.filename}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          filename: t.filename,
          text: t.text,
          // 제목 기본값: txt 머리말의 제목, 없으면 파일 이름에서 .txt 를 뺀 것 (안 바꾸면 그 이름으로 올라간다)
          meta: { visibility: "L1", title: t.filename.replace(/\.txt$/i, "").slice(0, MAX_META_TITLE), ...fromTxt },
          prefilled: Object.keys(fromTxt).length > 0,
          unread: header?.unread ?? 0,
          speakers: header?.values.speakers ?? null,
        };
      });
      setStaged((s) => [...s, ...added]);
      if (skipped) setMessage({ text: `txt가 아닌 파일 ${skipped}개는 뺐어요.`, error: false });
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "파일을 읽지 못했어요.", error: true });
    } finally {
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  const updateStaged = (key: string, patch: Partial<UploadMeta>) =>
    setStaged((s) => s.map((f) => (f.key === key ? { ...f, meta: { ...f.meta, ...patch } } : f)));

  // 첫 파일의 공개 등급·가려 달라는 요청·메모를 나머지에 복사 (날짜·별명은 파일마다 달라서 복사하지 않는다)
  function copyFirstToAll() {
    setStaged((s) => {
      if (s.length < 2) return s;
      const { visibility, mask_request, mask_note, memo } = s[0].meta;
      return s.map((f, i) => (i === 0 ? f : { ...f, meta: { ...f.meta, visibility, mask_request, mask_note, memo } }));
    });
  }

  const stagedReady = staged.length > 0 && staged.every((f) => metaProblems(f.meta).length === 0);

  // 2단계: 칸을 다 채우면 올린다 → 파일마다 AI 가 뒤에서 분석한다
  async function uploadStaged() {
    if (!stagedReady) return;
    setUploading(true);
    setMessage(null);
    try {
      const saved = await uploadImports(
        staged.map((f) => ({
          filename: f.filename,
          text: f.text,
          meta: {
            title: (f.meta.title ?? "").trim(),
            date: f.meta.date_unknown ? null : f.meta.date ?? null,
            date_unknown: !!f.meta.date_unknown,
            nickname: (f.meta.nickname ?? "").trim(),
            visibility: f.meta.visibility ?? "L1",
            mask_request: f.meta.mask_request ?? "unknown",
            mask_note: f.meta.mask_request === "yes" ? (f.meta.mask_note ?? "").trim() : "",
            memo: (f.meta.memo ?? "").trim(),
          },
        })),
      );
      setStaged([]);
      setMessage({ text: ADMIN_DEMO_ENABLED
        ? `예시 파일 ${saved.length}개를 올렸어요. 목록에서 원문을 확인해 보세요.`
        : `${saved.length}개 파일을 올렸어요. AI가 분석하는 중이에요 (파일마다 1분 안팎).`, error: false });
      setPage(1);
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "파일을 올리지 못했어요.", error: true });
    } finally {
      setUploading(false);
    }
  }

  async function handleReanalyze(item: ImportItem) {
    try {
      await reanalyzeImport(item.id);
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "다시 분석하지 못했어요.", error: true });
    }
  }

  async function handleDelete() {
    if (!toDelete) return;
    const item = toDelete;
    setToDelete(null);
    try {
      await deleteImport(item.id);
      load();
    } catch (err) {
      setMessage({ text: err instanceof AdminApiError ? err.message : "지우지 못했어요.", error: true });
    }
  }

  return (
    <AdminPage>
      <PageTitle sub={ADMIN_DEMO_ENABLED
        ? "목록에 준비된 예시로 원문 확인과 인터뷰 검토를 체험할 수 있어요."
        : "졸업생 인터뷰·에세이 txt를 올리면 AI가 말한 사람·조각·태그·개인정보 의심 부분 초안을 만들어요. 검토하고 공개해야 학생 답변에 쓰여요."}>
        인터뷰 넣기
      </PageTitle>

      {/* 올리기 */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (!uploading) handleFiles(e.dataTransfer.files);
        }}
        className={`flex flex-col items-center gap-3 rounded-[20px] border-2 border-dashed px-6 py-10 text-center transition-colors ${
          dragging ? "border-brand bg-sky" : "border-line bg-surface"
        }`}
      >
        <UploadIcon className="size-8 text-brand" />
        <p className="text-[15px] font-bold text-ink">txt 파일을 여기에 끌어다 놓으세요</p>
        <p className="text-[12px] text-muted">
          {ADMIN_DEMO_ENABLED ? "아래의 예시 인터뷰로 파일 올리기를 체험할 수 있어요."
            : `한 번에 ${MAX_IMPORT_FILES}개까지, 파일 하나에 ${MAX_IMPORT_CHARS.toLocaleString()}자까지. 한 파일에 여러 명의 인터뷰가 섞여 있어도 괜찮아요.`}
        </p>
        <input
          ref={inputRef}
          type="file"
          accept=".txt,text/plain"
          multiple
          className="sr-only"
          id="import-files"
          onChange={(e) => e.target.files && handleFiles(e.target.files)}
          disabled={uploading}
        />
        <label
          htmlFor="import-files"
          className={`mt-1 inline-flex h-11 cursor-pointer items-center rounded-full px-6 text-[14px] font-bold text-white ${
            uploading ? "pointer-events-none bg-line text-muted" : "bg-brand hover:bg-brand-dark"
          }`}
        >
          {staged.length ? "파일 더 고르기" : "파일 고르기"}
        </label>
        {ADMIN_DEMO_ENABLED && (
          <a href="/demo/sample-interview.txt" download className="mt-2 inline-flex min-h-11 items-center text-sm font-bold text-brand underline">
            예시 인터뷰 내려받기
          </a>
        )}
      </div>
      {message && (
        <p role={message.error ? "alert" : "status"} className={`mt-3 text-[13px] ${message.error ? "text-danger" : "text-body"}`}>
          {message.text}
        </p>
      )}

      {/* 올릴 파일: 파일마다 머리말 칸을 채운다 */}
      {staged.length > 0 && (
        <section aria-label="올릴 파일" className="mt-6 flex flex-col gap-3">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 className="text-[16px] font-bold text-ink">올릴 파일 {staged.length}개</h2>
              <p className="mt-0.5 text-[12px] text-muted">녹음을 직접 듣지 않았다면 &apos;모름&apos;을 고르세요. 원문 확인 때 더 꼼꼼히 보면 돼요.</p>
            </div>
            {staged.length > 1 && (
              <button
                type="button"
                onClick={copyFirstToAll}
                disabled={uploading}
                title="공개 등급·가려 달라는 요청·메모만 복사해요. 날짜·별명은 파일마다 넣어 주세요."
                className="h-8 rounded-full border border-line bg-surface px-3 text-[12px] text-body hover:border-brand hover:text-brand disabled:opacity-50"
              >
                첫 파일 값을 모두에 적용
              </button>
            )}
          </div>
          {staged.map((f) => (
            <UploadMetaForm
              key={f.key}
              file={f}
              disabled={uploading}
              onChange={(patch) => updateStaged(f.key, patch)}
              onRemove={() => setStaged((s) => s.filter((x) => x.key !== f.key))}
            />
          ))}
          <div className="flex flex-wrap items-center justify-end gap-2">
            {!stagedReady && <span className="text-[12px] text-muted">모든 파일의 * 칸을 채우면 올릴 수 있어요.</span>}
            <button
              type="button"
              onClick={() => setStaged([])}
              disabled={uploading}
              className="h-10 rounded-full px-4 text-[13px] text-muted hover:bg-sky hover:text-danger-dark disabled:opacity-50"
            >
              모두 지우기
            </button>
            <button
              type="button"
              onClick={uploadStaged}
              disabled={!stagedReady || uploading}
              className="h-10 rounded-full bg-brand px-6 text-[13px] font-bold text-white hover:bg-brand-dark disabled:bg-line disabled:text-muted"
            >
              {uploading ? "올리는 중…" : `${staged.length}개 올리기`}
            </button>
          </div>
        </section>
      )}

      {/* 목록 */}
      <h2 className="mt-10 mb-3 text-[16px] font-bold text-ink">올린 파일</h2>
      {error ? (
        <ErrorNotice message={error} />
      ) : (
        <div className={tableWrap}>
          <table className="w-full min-w-[760px] table-fixed">
            <colgroup>
              <col />
              <col className="w-[140px]" />
              <col className="w-[110px]" />
              <col className="w-[150px]" />
              <col className="w-[110px]" />
              <col className="w-[190px]" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col" className={th}>파일</th>
                <th scope="col" className={th}>올린 시각</th>
                <th scope="col" className={th}>상태</th>
                <th scope="col" className={th}>사람 · 조각(확인)</th>
                <th scope="col" className={th}>
                  AI 비용<span className="font-normal text-muted"> (어림)</span>
                </th>
                <th scope="col" className={th}>
                  <span className="sr-only">동작</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {!data && (
                <tr className="border-t border-line">
                  <td colSpan={6} className={`${td} text-center text-muted`}>불러오는 중…</td>
                </tr>
              )}
              {data?.items.length === 0 && (
                <tr className="border-t border-line">
                  <td colSpan={6} className={`${td} text-center text-muted`}>아직 올린 파일이 없어요.</td>
                </tr>
              )}
              {data?.items.map((item) => (
                <tr key={item.id} className="border-t border-line align-middle">
                  <td className={`${td} truncate`} title={item.filename}>
                    <span className="font-medium">{item.filename}</span>
                    {item.status === "failed" && item.error && <span className="block truncate text-[12px] text-danger">{item.error}</span>}
                  </td>
                  <td className={`${td} text-body`}>{formatDateTime(item.created_at)}</td>
                  <td className={td}>
                    <ImportStatusPill status={item.status} />
                  </td>
                  <td className={`${td} text-body`}>
                    {item.summary ? `${item.summary.people}명 · ${item.summary.chunks}개 (${item.summary.confirmed})` : "—"}
                  </td>
                  <td className={`${td} text-body`} title={item.usage ? usageTitle(item.usage) : undefined}>
                    {item.usage ? formatUsd(item.usage.cost_usd) : "—"}
                  </td>
                  <td className={`${td} text-right whitespace-nowrap`}>
                    {(item.status === "review" || item.status === "published" || item.status === "cleaning") && (
                      <Link
                        href={`/admin/imports/${item.id}`}
                        className="inline-flex h-8 items-center rounded-full border border-brand px-4 text-[12px] font-bold text-brand hover:bg-sky"
                      >
                        {item.status === "review" ? "검토" : item.status === "cleaning" ? "원문 확인" : "보기"}
                      </Link>
                    )}
                    {item.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => handleReanalyze(item)}
                        className="h-8 rounded-full border border-brand px-4 text-[12px] font-bold text-brand hover:bg-sky"
                      >
                        다시 분석
                      </button>
                    )}
                    {item.status !== "analyzing" && item.status !== "scanning" && (
                      <button
                        type="button"
                        onClick={() => setToDelete(item)}
                        aria-label={`${item.filename} 지우기`}
                        className="ml-2 h-8 rounded-full px-3 text-[12px] text-muted hover:bg-sky hover:text-danger-dark"
                      >
                        지우기
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pagination page={page} total={data.total} pageSize={PAGE_SIZE} onChange={setPage} />}

      {toDelete && (
        <ConfirmDialog
          title="이 파일을 지울까요?"
          body={
            toDelete.status === "published"
              ? "목록에서만 지워져요. 이미 공개한 조각은 그대로 학생 답변에 쓰여요."
              : "올린 원문과 검토하던 내용이 모두 지워져요."
          }
          detail={toDelete.filename}
          tone="danger"
          warning={toDelete.status === "published" ? undefined : "지운 파일은 다시 볼 수 없어요."}
          cancelLabel="취소"
          confirmLabel="지우기"
          onCancel={() => setToDelete(null)}
          onConfirm={handleDelete}
        />
      )}
    </AdminPage>
  );
}

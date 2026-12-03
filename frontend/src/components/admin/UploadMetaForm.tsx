// 인터뷰 넣기: 올릴 파일 하나의 머리말 입력 칸 (인터뷰 날짜·별명·공개 등급·가려 달라는 요청·메모)
// 관리자가 txt 에 머리말('---' 사이)을 직접 쓰지 않아도 되게, 서버가 이 값으로 머리말을 만든다 (backend/app/ingest/upload_meta.py).
// txt 에 머리말이 있으면 그 값으로 미리 채운다 (lib/importChecks.ts readHeader·metaFromHeader).
"use client";

import { Field, inputCls } from "./importUi";
import type { UploadMeta } from "@/lib/adminApi";
import { MAX_META_NICKNAME, MAX_META_NOTE, MAX_META_TITLE, metaProblems, VISIBILITY_OPTIONS } from "@/lib/importChecks";

export type StagedFile = {
  key: string;
  filename: string;
  text: string;
  meta: Partial<UploadMeta>;
  prefilled: boolean; // txt 머리말에서 미리 채운 값이 있다
  unread: number; // txt 머리말에서 칸 이름을 알아보지 못한 줄 수
  speakers: string | null; // txt 머리말의 화자 줄 (화면에 칸은 없고, 서버가 그대로 옮긴다)
};

const MASK_OPTIONS: { value: UploadMeta["mask_request"]; label: string }[] = [
  { value: "yes", label: "있음" },
  { value: "no", label: "없음" },
  { value: "unknown", label: "모름" },
];

const NO_NAMES_HINT = "실명·학교·회사 이름을 직접 적지 마세요 (예: '별빛대 이름' 대신 '학교 이름'). 머리말도 DB에 남아요.";

function Choice<T extends string>({
  name,
  options,
  value,
  onChange,
}: {
  name: string;
  options: { value: T; label: string }[];
  value: T | undefined;
  onChange: (v: T) => void;
}) {
  return (
    <div role="radiogroup" aria-label={name} className="flex flex-wrap gap-1.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`h-9 rounded-full border px-4 text-[13px] font-bold ${
            value === o.value ? "border-brand bg-brand text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export default function UploadMetaForm({
  file,
  disabled,
  onChange,
  onRemove,
}: {
  file: StagedFile;
  disabled: boolean;
  onChange: (patch: Partial<UploadMeta>) => void;
  onRemove: () => void;
}) {
  const { meta } = file;
  const missing = metaProblems(meta);
  return (
    <fieldset
      disabled={disabled}
      className={`flex flex-col gap-3 rounded-2xl border bg-surface px-4 py-4 sm:px-5 ${missing.length ? "border-brand/60" : "border-line"}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 truncate text-[14px] font-bold text-ink" title={file.filename}>
          {file.filename}
        </span>
        <span className="text-[12px] text-muted">{file.text.length.toLocaleString()}자</span>
        {file.prefilled && <span className="rounded-full bg-sky px-2 py-0.5 text-[11px] font-bold text-body">txt 머리말에서 미리 채움</span>}
        <button type="button" onClick={onRemove} className="ml-auto text-[12px] text-muted hover:text-danger-dark">
          빼기
        </button>
      </div>
      {file.unread > 0 && (
        <p className="rounded-xl bg-butter px-3 py-2 text-[12px] text-ink">
          txt 머리말에서 읽지 못한 줄이 {file.unread}개 있어요 (칸 이름 오타 등). 아래 칸에 직접 넣어 주세요. 올리면 txt 머리말 대신 아래 값을 써요.
        </p>
      )}

      <Field
        label="제목 *"
        hint={
          (meta.title ?? "").trim() === file.filename.replace(/\.txt$/i, "")
            ? "파일 이름을 그대로 넣어 뒀어요. 바꾸지 않으면 이 이름으로 올라가요. 실명이 들어 있으면 바꿔 주세요 (L3면 학생에게 보이는 제목이에요)."
            : "이 제목으로 올라가요 (관리자 목록의 파일 이름도 이 이름이 돼요). 실명은 넣지 마세요."
        }
      >
        <input
          className={inputCls}
          value={meta.title ?? ""}
          maxLength={MAX_META_TITLE}
          placeholder="예: 졸업생 인터뷰 (2026-11-24)"
          onChange={(e) => onChange({ title: e.target.value })}
        />
      </Field>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className="text-[12px] font-bold text-body">인터뷰 날짜 *</span>
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="date"
              aria-label="인터뷰 날짜"
              className={`${inputCls} w-44`}
              value={meta.date ?? ""}
              disabled={disabled || !!meta.date_unknown}
              onChange={(e) => onChange({ date: e.target.value || null })}
            />
            <label className="flex cursor-pointer items-center gap-1.5 text-[13px] text-ink">
              <input
                type="checkbox"
                className="size-4 accent-brand"
                checked={!!meta.date_unknown}
                onChange={(e) => onChange({ date_unknown: e.target.checked, date: e.target.checked ? null : meta.date ?? null })}
              />
              모름
            </label>
          </div>
        </div>
        <Field label="별명" hint="실명 말고 학생에게 보일 별명. 비우면 AI가 원문에서 짐작해요.">
          <input
            className={inputCls}
            value={meta.nickname ?? ""}
            maxLength={MAX_META_NICKNAME}
            placeholder="예: 감자"
            onChange={(e) => onChange({ nickname: e.target.value })}
          />
        </Field>
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="text-[12px] font-bold text-body">공개 등급 * <span className="font-normal text-muted">(졸업생이 쓴 동의서 기준으로 골라 주세요)</span></span>
        <div role="radiogroup" aria-label="공개 등급" className="grid gap-1.5 sm:grid-cols-3">
          {VISIBILITY_OPTIONS.map((o) => (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={meta.visibility === o.value}
              onClick={() => onChange({ visibility: o.value })}
              className={`rounded-xl border px-3 py-2 text-left text-[12px] ${
                meta.visibility === o.value ? "border-brand bg-sky text-ink" : "border-line bg-surface text-body hover:border-brand"
              }`}
            >
              <b className={meta.visibility === o.value ? "text-brand" : "text-ink"}>{o.value}</b> · {o.label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="text-[12px] font-bold text-body">가려 달라는 요청 *</span>
        <Choice
          name="가려 달라는 요청"
          options={MASK_OPTIONS}
          value={meta.mask_request}
          onChange={(v) => onChange({ mask_request: v, mask_note: v === "yes" ? meta.mask_note ?? "" : "" })}
        />
        {meta.mask_request === "yes" && (
          <Field label="무엇을 가려 달라고 했나요" hint={NO_NAMES_HINT}>
            <input
              className={inputCls}
              value={meta.mask_note ?? ""}
              maxLength={MAX_META_NOTE}
              placeholder="예: 학교 이름, 다니던 곳을 평가한 부분"
              onChange={(e) => onChange({ mask_note: e.target.value })}
            />
          </Field>
        )}
        {meta.mask_request === "unknown" && (
          <p className="text-[12px] text-muted">요청이 있었는지 모르면 원문 확인 화면에서 한 번 더 알려 드려요. 그때 더 꼼꼼히 봐 주세요.</p>
        )}
      </div>

      <Field label="메모" hint={NO_NAMES_HINT}>
        <input className={inputCls} value={meta.memo ?? ""} maxLength={MAX_META_NOTE} placeholder="예: 2차 인터뷰" onChange={(e) => onChange({ memo: e.target.value })} />
      </Field>

      {file.speakers && <p className="text-[12px] text-muted">txt 머리말의 화자 줄({file.speakers})은 그대로 옮겨 붙여요.</p>}
      {missing.length > 0 && <p className="text-[12px] font-bold text-brand">남은 칸: {missing.join(", ")}</p>}
    </fieldset>
  );
}

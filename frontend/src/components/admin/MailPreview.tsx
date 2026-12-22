// 메일 설정 '저장' 전에 띄우는 미리보기 창 ("이대로 저장할까요?")
// - 고친 탭(메일 종류)마다 실제로 받는 사람에게 보일 메일 모양을 카드로 보여 준다.
//   여러 탭을 고쳤으면 위쪽 pill 버튼(고친 메일만)으로 바꿔 가며 본다.
// - 이번에 바꾼 문구에는 노란 형광펜. 학생 이름·제목·내용은 예시다.
// - 메일 구성은 backend/app/mail/templates.py 와 같게 그린다 (그쪽을 바꾸면 여기도 같이 바꾼다).
// - 비운 칸은 실제 메일처럼 기본 문구로 보여 준다 (MAIL_DEFAULTS = backend/app/mail/mail_settings.py 의 DEFAULTS).
"use client";

import { useEffect, useRef, useState } from "react";
import { CloseIcon } from "../icons";

// backend/app/mail/mail_settings.py 의 DEFAULTS 와 같게 (글 칸만)
export const MAIL_DEFAULTS: Record<string, string> = {
  mentorSubjectPrefix: "[꾸로록 문의]",
  mentorFooter: "답장을 보내실 때, 해당 메일 주소로 '답장' 기능을 활용해 보내주세요.",
  studentSubjectPrefix: "[꾸로록 답장]",
  studentForwardIntro: "멘토님이 보내주신 답장을 전달해 드려요.",
  studentForwardFooter: "이 메일에 답장하면 멘토님께 전달돼요.",
  studentCopySubjectPrefix: "[꾸로록 보낸 문의]",
  studentCopyIntro: "멘토님께 아래 문의를 보냈어요. 답장이 오면 이 메일 주소로 전달해 드려요.",
  studentCopyFooter: "이 메일은 보낸 문의의 사본이에요. 이 메일에 답장해도 멘토에게 전달되지 않아요.",
  mentorReminderSubjectPrefix: "[꾸로록 리마인드]",
  mentorReminderIntro: "꾸로록으로 들어온 학생 문의에 아직 답장이 없어서 한 번 더 보내 드려요. 이 메일의 '답장' 버튼으로 회신해 주세요.",
  mentorFollowupSubjectPrefix: "[꾸로록 추가 질문]",
  mentorFollowupIntro: "학생이 멘토님의 답장에 이어서 메시지를 보냈어요.",
};

// 미리보기 종류 = 메일 설정 탭 (횟수 제한은 메일이 아니라 없음)
export type MailKind = "mentor" | "studentForward" | "followup" | "studentCopy" | "reminder";

// 메일 설정 탭마다 그 탭에 있는 글 칸 (이 칸 중 하나라도 바뀌면 그 메일 카드를 보여 준다).
// 멘토 메일의 '맨 아래 안내 문구'(mentorFooter)는 추가 질문·리마인드 메일 맨 아래에도 들어가지만,
// 카드가 너무 많아지지 않게 그 칸이 있는 '멘토에게 가는 메일' 카드만 보여 준다.
export const MAIL_KEYS: Record<MailKind, string[]> = {
  mentor: ["mentorSubjectPrefix", "mentorFooter"],
  studentForward: ["studentSubjectPrefix", "studentForwardIntro", "studentForwardFooter"],
  followup: ["mentorFollowupSubjectPrefix", "mentorFollowupIntro"],
  studentCopy: ["studentCopySubjectPrefix", "studentCopyIntro", "studentCopyFooter"],
  reminder: ["mentorReminderSubjectPrefix", "mentorReminderIntro"],
};

export const MAIL_LABEL: Record<MailKind, string> = {
  mentor: "멘토에게 가는 메일",
  studentForward: "학생에게 전달하는 답장 메일",
  followup: "추가 질문 메일",
  studentCopy: "보낸 문의 사본",
  reminder: "멘토 리마인드",
};

// 예시 값 (실제 학생·멘토 정보가 아님)
const EX = {
  mentor: "파랑",
  student: "김꾸로",
  title: "창업 먼저 한 이유가 궁금해요",
  question: "안녕하세요 선배님!",
  reply: "반가워요! 궁금한 점 편하게 물어봐 주세요.",
  followup: "답장 감사합니다! 하나만 더 여쭤봐도 될까요?",
  inquiryId: "q20261130-0001",
  sentAt: "2026-11-30 15:00",
};

type Props = {
  kinds: MailKind[];
  values: Record<string, string>; // 저장할 값 (고치는 중인 값)
  changedKeys: Set<string>; // 이번에 바꾼 칸 → 형광펜
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
};

export default function MailPreview({ kinds, values, changedKeys, busy, onCancel, onConfirm }: Props) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(0); // 지금 보는 메일 (여러 탭을 고쳤을 때)
  const kind = kinds[Math.min(shown, kinds.length - 1)];

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) onCancel();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onCancel]);

  // 칸 값 (비우면 기본 문구) + 바뀐 칸이면 형광펜
  const text = (key: string) => {
    const value = (values[key] ?? "").trim() || MAIL_DEFAULTS[key] || "";
    return changedKeys.has(key) ? <Mark>{value}</Mark> : value;
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-ink/50 motion-safe:animate-fade-in sm:items-center sm:p-4" onClick={() => !busy && onCancel()}>
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="mail-preview-title"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[92dvh] w-full max-w-[720px] flex-col rounded-t-3xl border-brand bg-canvas focus:outline-none motion-safe:animate-slide-up sm:max-h-[calc(100dvh-32px)] sm:rounded-3xl sm:border-2 sm:motion-safe:animate-pop-in"
      >
        <div className="flex items-center justify-between border-b border-line px-6 py-4 sm:px-8">
          <h2 id="mail-preview-title" className="text-[18px] font-bold text-ink">
            이대로 저장할까요?
          </h2>
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            aria-label="닫기"
            className="flex size-10 items-center justify-center rounded-xl text-body hover:bg-sky hover:text-brand"
          >
            <CloseIcon className="size-5" />
          </button>
        </div>

        {/* 여러 메일을 같이 고쳤을 때: 고친 메일만 pill 버튼으로 바꿔 보기 */}
        {kinds.length > 1 && (
          <div role="tablist" aria-label="고친 메일" className="flex gap-2 overflow-x-auto px-4 pt-4 sm:px-8">
            {kinds.map((k, i) => (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={k === kind}
                onClick={() => setShown(i)}
                className={`h-9 shrink-0 rounded-full border px-4 text-[13px] whitespace-nowrap transition-colors ${
                  k === kind ? "border-brand bg-brand font-bold text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"
                }`}
              >
                {MAIL_LABEL[k]}
              </button>
            ))}
          </div>
        )}

        <div role={kinds.length > 1 ? "tabpanel" : undefined} aria-label={MAIL_LABEL[kind]} className="overflow-y-auto px-4 py-5 sm:px-8">
          <MailCard key={kind} kind={kind} text={text} />
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-line px-6 pt-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:px-8 sm:pb-5">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="h-11 rounded-full px-5 text-[14px] font-bold text-body hover:bg-sky hover:text-brand"
          >
            다시 고치기
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="h-11 rounded-full bg-brand px-6 text-[14px] font-bold text-white hover:bg-brand-dark disabled:bg-line disabled:text-muted"
          >
            {busy ? "저장하는 중…" : "이대로 저장"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Mark({ children }: { children: React.ReactNode }) {
  return <mark className="rounded bg-butter px-0.5 text-inherit shadow-[inset_0_-2px_0_var(--color-accent)]">{children}</mark>;
}

// 메일 한 통 (프로필 머리 + 제목 + 본문). 본문은 실제 메일 HTML 과 같은 모양이라 메일 글꼴·색을 그대로 쓴다.
function MailCard({ kind, text }: { kind: MailKind; text: (key: string) => React.ReactNode }) {
  const toMentor = kind === "mentor" || kind === "followup" || kind === "reminder";
  const prefixKey = {
    mentor: "mentorSubjectPrefix",
    studentForward: "studentSubjectPrefix",
    followup: "mentorFollowupSubjectPrefix",
    studentCopy: "studentCopySubjectPrefix",
    reminder: "mentorReminderSubjectPrefix",
  }[kind];

  return (
    <div className="overflow-hidden rounded-2xl bg-surface shadow-[0_1px_0_var(--color-line),0_8px_24px_rgba(11,37,89,0.08)]">
      <div className="flex items-center gap-3 border-b border-line/60 px-5 py-4">
        <span aria-hidden="true" className="inline-flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-[14px] font-bold text-brand">
          꾸
        </span>
        <div className="min-w-0 text-[13px]">
          <p className="text-ink">
            <b>꾸로록</b> <span className="text-muted">· 나에게({toMentor ? `멘토 ${EX.mentor}` : `학생 ${EX.student}`})</span>
          </p>
          <p className="text-[12px] text-muted">오후 3:00</p>
        </div>
      </div>
      <p className="px-5 pt-4 text-[17px] leading-7 font-bold break-words text-ink">
        {text(prefixKey)} {EX.title}
      </p>
      <div className="px-5 pt-2 pb-5" style={MAIL.wrap}>
        <MailBody kind={kind} text={text} />
      </div>
    </div>
  );
}

// backend/app/mail/templates.py 의 _WRAP·_ROW·_QUOTE 와 같은 모양
const MAIL = {
  wrap: { fontFamily: "sans-serif", fontSize: 14, lineHeight: 1.6, color: "#222" },
  label: { padding: "2px 12px 2px 0", color: "#666" },
  quote: { borderLeft: "3px solid #ccc", padding: "8px 12px", margin: "12px 0", background: "#fafafa" },
  notice: { marginTop: 16, fontSize: 12, color: "#666" },
  idLine: { marginTop: 8, fontSize: 12, color: "#666" },
} satisfies Record<string, React.CSSProperties>;

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <table style={{ borderCollapse: "collapse", margin: "8px 0" }}>
      <tbody>
        {rows.map(([label, value]) => (
          <tr key={label}>
            <td style={MAIL.label}>{label}</td>
            <td>{value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function MailBody({ kind, text }: { kind: MailKind; text: (key: string) => React.ReactNode }) {
  const pre = { whiteSpace: "pre-wrap" } as const;
  const idLine = <p style={MAIL.idLine}>문의번호: {EX.inquiryId}</p>;
  // 멘토 메일 맨 아래: 안내 문구 + 고정 안내 한 줄 (templates.py 의 mentor_notice_line)
  const mentorFooter = (
    <>
      <p style={{ ...pre, marginTop: 24, fontWeight: "bold" }}>{text("mentorFooter")}</p>
      <p style={MAIL.notice}>
        꾸로록에 멘토로 참여해 주셔서 받으신 메일입니다. 학생에게 멘토님의 메일 주소는 보이지 않아요. 더 이상 문의를 받고 싶지 않으시면 꾸로록
        운영진에게 알려주세요.
      </p>
    </>
  );

  switch (kind) {
    case "mentor":
    case "reminder":
      return (
        <>
          {kind === "reminder" && (
            <p style={{ ...pre, padding: "8px 12px", background: "#fff6e0", borderRadius: 4, fontWeight: "bold" }}>{text("mentorReminderIntro")}</p>
          )}
          <p>
            안녕하세요, {EX.mentor}님.
            <br />
            꾸로록에서 학생 문의가 도착했어요.
          </p>
          <Rows rows={[["학생 이름", EX.student], ["제목", EX.title]]} />
          <div style={MAIL.quote}>{EX.question}</div>
          {mentorFooter}
          {idLine}
        </>
      );
    case "followup":
      return (
        <>
          <p style={pre}>
            안녕하세요, {EX.mentor}님.
            <br />
            {text("mentorFollowupIntro")}
          </p>
          <Rows rows={[["학생 이름", EX.student], ["문의 제목", EX.title]]} />
          <div style={MAIL.quote}>{EX.followup}</div>
          {mentorFooter}
          {idLine}
        </>
      );
    case "studentForward":
      return (
        <>
          <p style={pre}>
            안녕하세요, {EX.student}님.
            <br />
            {text("studentForwardIntro")}
          </p>
          <Rows rows={[["답장한 멘토", EX.mentor], ["내 문의 제목", EX.title]]} />
          <div style={MAIL.quote}>{EX.reply}</div>
          <p style={{ ...pre, marginTop: 24, fontSize: 12, color: "#666" }}>{text("studentForwardFooter")}</p>
          {idLine}
        </>
      );
    case "studentCopy":
      return (
        <>
          <p style={pre}>
            안녕하세요, {EX.student}님.
            <br />
            {text("studentCopyIntro")}
          </p>
          <Rows rows={[["받는 멘토", EX.mentor], ["제목", EX.title], ["보낸 일시", EX.sentAt]]} />
          <div style={MAIL.quote}>{EX.question}</div>
          <p style={{ ...pre, marginTop: 24, fontSize: 12, color: "#666" }}>{text("studentCopyFooter")}</p>
        </>
      );
  }
}

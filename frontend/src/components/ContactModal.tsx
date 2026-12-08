// 멘토에게 메일 쓰기 창(모달). (와이어프레임 03-2 ~ 03-4)
// 학생이 쓴 내용은 꾸로록 backend(/contact-requests)로 가고, 꾸로록이 선배에게 이메일로 전달한다.
// (backend 의 MAIL_ENABLED=true 일 때 실제로 메일을 보내고, 꺼져 있으면 서버 로그에만 남긴다. backend/app/services/contact.py)
// 상태: 작성 중(editing) → 전송 중(sending) → 완료(done)  /  실패하면 작성 중으로 돌아와 오류 문구를 보여준다
// - 이름·메일 주소·제목·내용 중 하나라도 비어 있으면 '보내기'가 흐리고 누를 수 없다. (03-2-2, 03-2-3)
// - 작성 중인 내용이 있을 때 X·바깥 배경·Esc 를 누르면 확인 창을 먼저 띄운다. (03-2-1)
// - '보내기'를 누르면 바로 보내지 않고 "이대로 보낼까요?" 확인 창을 먼저 띄운다 (메일 제목·받는 선배·답장 받을 메일 주소를 한 번 더 보여줌).
"use client";

import { useEffect, useState } from "react";
import { sendContactRequest, type Mentor } from "@/lib/api";
import ConfirmDialog from "./ConfirmDialog";
import { KkuramiPhoto } from "./MentorCard";
import SeniorAvatar from "./SeniorAvatar";
import { mentorFaceOrder } from "@/lib/avatar";
import { CloseIcon, PlaneIcon } from "./icons";
import { mentorStatusLine } from "@/lib/mentor";

type Props = {
  mentor: Mentor;
  onClose: () => void;
  // 머리의 꾸라미 얼굴 번호(faceOrder)와 원 색 순번(toneOrder). 채팅 추천 카드에서 열면 그 카드의 값을 넘겨 같은 꾸라미 아바타를 보여 준다.
  // 안 넘기면(멘토 찾아보기) 꾸라미 대신 선배 아바타(파스텔 원 + 꾸로록 눈)를 보여 준다.
  //   원 색 3가지(연노랑 → 민트 → 연보라)는 toneOrder(멘토 목록에서의 순서)로 돌려 쓴다. 없으면 멘토마다 정해진 번호(lib/avatar.ts mentorFaceOrder)
  faceOrder?: number;
  toneOrder?: number;
};

type Status = "editing" | "sending" | "done";

const fieldClass =
  "w-full bg-transparent px-5 py-4 text-base text-ink placeholder:text-placeholder focus:bg-sky/40 focus:outline-none sm:px-8 sm:py-5";

export default function ContactModal({ mentor, onClose, faceOrder, toneOrder }: Props) {
  const fromChatCard = faceOrder !== undefined; // 채팅 추천 카드에서 열었는지
  const face = faceOrder ?? mentorFaceOrder(mentor);
  const [senderName, setSenderName] = useState("");
  const [replyEmail, setReplyEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [status, setStatus] = useState<Status>("editing");
  const [error, setError] = useState<string | null>(null);
  const [confirmClose, setConfirmClose] = useState(false);
  const [confirmSend, setConfirmSend] = useState(false); // '이대로 보낼까요?' 확인 창

  const filled = [senderName, replyEmail, subject, message].every((v) => v.trim() !== "");
  const dirty = senderName !== "" || replyEmail !== "" || subject !== "" || message !== "";

  // 닫기 요청: 작성 중인 내용이 있으면 확인 창, 없으면 바로 닫기. 전송 중에는 닫지 않는다.
  function requestClose() {
    if (status === "sending") return;
    if (status === "editing" && dirty) setConfirmClose(true);
    else onClose();
  }

  // Esc 키로 닫기 (확인 창이 떠 있으면 확인 창이 먼저 처리한다)
  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !confirmClose && !confirmSend) requestClose();
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  });

  // '보내기': 바로 보내지 않고 확인 창부터
  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!filled) return;
    setConfirmSend(true);
  }

  // 확인 창에서 '보내기'를 눌렀을 때 실제로 보낸다
  async function send() {
    setConfirmSend(false);
    setStatus("sending");
    setError(null);
    try {
      await sendContactRequest({
        mentor_id: mentor.id,
        sender_name: senderName.trim(),
        reply_email: replyEmail.trim(),
        subject: subject.trim(),
        message: message.trim(),
      });
      setStatus("done");
    } catch (err) {
      setError(err instanceof Error ? err.message : "보내지 못했어요. 잠시 후 다시 시도해 주세요.");
      setStatus("editing");
    }
  }

  const closeButton = (
    <button
      type="button"
      onClick={requestClose}
      aria-label="닫기"
      className="inline-flex size-11 shrink-0 items-center justify-center rounded-xl text-brand hover:bg-sky"
    >
      <CloseIcon className="size-6" />
    </button>
  );

  return (
    // 바깥 어두운 배경. 누르면 닫기 요청
    // 휴대폰(sm 미만)에서는 아래에서 올라오는 시트, 넓은 화면에서는 가운데 창
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-ink/50 motion-safe:animate-fade-in sm:items-center sm:p-4"
      onClick={requestClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="contact-title"
        className="relative flex h-[92dvh] w-full max-w-[720px] flex-col overflow-hidden rounded-t-3xl border-2 border-b-0 border-brand bg-surface motion-safe:animate-slide-up sm:h-[720px] sm:max-h-[calc(100dvh-32px)] sm:rounded-3xl sm:border-b-2 sm:motion-safe:animate-pop-in"
        onClick={(e) => e.stopPropagation()} // 창 안쪽을 눌렀을 때는 닫히지 않게
      >
        {status === "sending" && (
          <div className="flex flex-1 flex-col items-center justify-center gap-6 px-5 sm:px-8" role="status">
            {/* 노란 동그라미는 가만히 있고, 그 안에서 종이비행기만 계속 날아간다 */}
            <span className="inline-flex size-24 items-center justify-center overflow-hidden rounded-full bg-accent">
              <PlaneIcon className="size-14 text-brand motion-safe:animate-fly" />
            </span>
            <p id="contact-title" className="text-2xl font-bold text-ink">
              메일을 보내는 중이에요...
            </p>
          </div>
        )}

        {status === "done" && (
          <>
            <div className="absolute top-4 right-4 sm:top-10 sm:right-7">{closeButton}</div>
            <div className="flex flex-1 flex-col items-center justify-center gap-3 px-5 text-center sm:px-8" role="status">
              <span className="mb-6 inline-flex size-24 items-center justify-center overflow-hidden rounded-full bg-accent motion-safe:animate-pop-in">
                <PlaneIcon className="size-14 text-brand motion-safe:animate-fly-away" />
              </span>
              <p id="contact-title" className="text-2xl font-bold text-ink motion-safe:animate-rise-in">
                메일 전송이 완료되었어요!
              </p>
              <p className="text-base text-muted">작성하신 메일 사본을 적어주신 메일로도 보내드렸어요.</p>
            </div>
          </>
        )}

        {status === "editing" && (
          <form onSubmit={handleSubmit} className="flex min-h-0 flex-1 flex-col">
            <div className="flex items-center justify-between gap-3 px-5 pt-5 pb-4 sm:gap-4 sm:px-8 sm:pt-7 sm:pb-6">
              <div className="flex min-w-0 items-center gap-3">
                {fromChatCard ? <KkuramiPhoto order={toneOrder ?? face} face={face} size="md" /> : <SeniorAvatar order={toneOrder ?? face} size="md" />}
                <h2 id="contact-title" className="shrink-0 text-lg font-bold text-ink sm:text-xl">
                  {mentor.name}
                </h2>
                {/* 근황은 "…"로 자르지 않는다: 좁은 화면에서는 두 줄까지 보여 준다 */}
                <p className="line-clamp-2 min-w-0 text-[15px] leading-snug break-keep text-muted">{mentorStatusLine(mentor)}</p>
              </div>
              {closeButton}
            </div>

            <div className="flex min-h-0 flex-1 flex-col divide-y divide-brand/15 border-t border-brand/15">
              <input
                  aria-label="이름"
                  maxLength={30}
                  value={senderName}
                  onChange={(e) => setSenderName(e.target.value)}
                  placeholder="이름"
                  autoComplete="name"
                  className={fieldClass}
                />
              <input
                  aria-label="본인 메일 주소"
                  type="email"
                  maxLength={254}
                  value={replyEmail}
                  onChange={(e) => setReplyEmail(e.target.value)}
                  placeholder="본인 메일 주소"
                  autoComplete="email"
                  className={fieldClass}
                />
              <input
                  aria-label="메일 제목"
                  maxLength={100}
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="메일 제목"
                  className={fieldClass}
                />
              <textarea
                  aria-label="메일 내용"
                  maxLength={2000}
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  placeholder="메일 내용을 입력하세요."
                  className={`${fieldClass} min-h-24 flex-1 resize-none leading-relaxed`}
                />
            </div>

            <div className="flex items-center justify-end gap-4 px-5 pt-3 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:px-8 sm:pt-4 sm:pb-7">
              {error && (
                <p role="alert" className="mr-auto border-l-4 border-danger pl-3 text-sm text-ink">
                  {error}
                </p>
              )}
              <button
                type="submit"
                disabled={!filled}
                className="min-h-[45px] shrink-0 rounded-[22px] bg-brand px-7 text-[15px] font-bold text-white hover:bg-brand-dark disabled:border-[1.5px] disabled:border-brand disabled:bg-transparent disabled:text-brand disabled:opacity-30"
              >
                보내기
              </button>
            </div>
          </form>
        )}
      </div>

      {confirmSend && (
        <div onClick={(e) => e.stopPropagation()}>
          <ConfirmDialog
            title="이대로 보낼까요?"
            detail={subject.trim()}
            body={`${mentor.name}에게 보내요. 보낸 뒤에는 고칠 수 없어요.`}
            // 메일 주소를 잘못 쓰면 답장을 못 받으니 굵게 한 번 더 보여준다
            warning={`답장 받을 메일: ${replyEmail.trim()}`}
            cancelLabel="다시 확인"
            confirmLabel="보내기"
            onCancel={() => setConfirmSend(false)}
            onConfirm={send}
          />
        </div>
      )}

      {confirmClose && (
        <div onClick={(e) => e.stopPropagation()}>
          <ConfirmDialog
            title="작성을 그만둘까요?"
            body="작성 중인 내용이 사라져요."
            cancelLabel="계속 작성"
            confirmLabel="나가기"
            onCancel={() => setConfirmClose(false)}
            onConfirm={onClose}
          />
        </div>
      )}
    </div>
  );
}

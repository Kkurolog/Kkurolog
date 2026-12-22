"""
메일 제목·본문(글자 버전, HTML 버전) 만들기. 문구는 mail_settings 값을 쓴다.
(예전 apps-script/src/MailTemplates.gs 를 그대로 옮긴 것. 메일 모양은 바뀌지 않는다)

- 멘토 메일: 학생 이름·제목·내용 + 맨 아래 안내 문구 + 작은 글씨 "문의번호: q…" 한 줄
  (문의번호 줄은 멘토가 Reply-To 를 지우고 답장해도 인용된 본문에서 문의를 찾는 단서)
- 학생 메일 주소는 멘토에게 보여 주지 않는다. 멘토 메일 주소는 학생에게 보여 주지 않는다.
- 학생 사본에는 문의번호를 넣지 않는다 (학생이 사본에 답장해도 멘토에게 가지 않게. 멘토가 답하기 전 같은 질문이 두 번 가는 것을 막음)
- 학생에게 전달하는 답장과 멘토에게 전달하는 학생 메시지(추가 질문)에는 Reply-To(중계계정+문의번호)와 문의번호 줄을 넣는다.
  그래서 양쪽이 '답장'으로 계속 주고받을 수 있다 (여러 번 왕복).
- 사용자가 쓴 글은 HTML 로 해석되지 않게 escape 한다.
- 스팸함에 덜 들어가게 (2026-12): 멘토 메일 맨 아래에 "왜 이 메일을 받는지 + 그만두는 방법" 한 줄(mentor_notice_line)을 넣고,
  문의번호 줄을 너무 작고 흐린 글씨(숨긴 글처럼 보임)로 쓰지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from html import escape

from app.mail.timeutil import KST

INQUIRY_ID_LINE_LABEL = "문의번호"


@dataclass(frozen=True)
class Mail:
    subject: str
    text_body: str
    html_body: str


def inquiry_id_line(inquiry_id: str) -> str:
    return f"{INQUIRY_ID_LINE_LABEL}: {inquiry_id}"


def mentor_intro_line(service_name: str) -> str:
    """멘토 메일 둘째 줄. 답장에 원래 메일이 인용 표시 없이 붙어 오면 reply_parser 가 이 줄을 찾아 잘라낸다."""
    return f"{service_name}에서 학생 문의가 도착했어요."


def mentor_notice_line(service_name: str) -> str:
    """멘토에게 가는 메일(문의·리마인드·추가 질문) 맨 아래 안내. 누가 왜 보내는지, 그만두려면 어떻게 하는지.
    처음 보는 주소에서 온 자동 메일이 스팸으로 분류되지 않게 돕는다. 답장에 붙어 오면 reply_parser 가 지운다."""
    return (
        f"{service_name}에 멘토로 참여해 주셔서 받으신 메일입니다. 학생에게 멘토님의 메일 주소는 보이지 않아요. "
        f"더 이상 문의를 받고 싶지 않으시면 {service_name} 운영진에게 알려주세요."
    )


def _e(text: str) -> str:
    return escape(str(text), quote=True)


def _br(html_text: str) -> str:
    return html_text.replace("\n", "<br>")


_WRAP = '<div style="font-family:sans-serif;font-size:14px;line-height:1.6;color:#222">'
_ROW = '<tr><td style="padding:2px 12px 2px 0;color:#666">{label}</td><td>{value}</td></tr>'
_NOTICE = '<p style="margin-top:16px;font-size:12px;color:#666">{text}</p>'
_ID = '<p style="margin-top:8px;font-size:12px;color:#666">{text}</p>'
_QUOTE = '<div style="border-left:3px solid #ccc;padding:8px 12px;margin:12px 0;background:#fafafa">{body}</div>'


def mentor_inquiry_mail(
    settings: dict[str, str], mentor_name: str, inquiry_id: str, student_name: str, title: str, body: str,
    *, reminder: bool = False,
) -> Mail:
    """멘토에게 보낼 문의 메일. reminder=True 면 리마인드 말머리 + 맨 위 리마인드 문구."""
    service_name = settings["serviceName"]
    prefix = settings["mentorReminderSubjectPrefix" if reminder else "mentorSubjectPrefix"]
    footer = settings["mentorFooter"]
    reminder_intro = settings["mentorReminderIntro"] if reminder else ""
    id_line = inquiry_id_line(inquiry_id)

    text_lines = ([reminder_intro, ""] if reminder else []) + [
        f"안녕하세요, {mentor_name}님.",
        mentor_intro_line(service_name),
        "",
        f"- 학생 이름: {student_name}",
        f"- 제목: {title}",
        "",
        "──────────",
        body,
        "──────────",
        "",
        footer,
        "",
        mentor_notice_line(service_name),
        id_line,
    ]
    html = "".join([
        _WRAP,
        f'<p style="padding:8px 12px;background:#fff6e0;border-radius:4px;font-weight:bold">{_br(_e(reminder_intro))}</p>'
        if reminder else "",
        f"<p>안녕하세요, {_e(mentor_name)}님.<br>{_e(mentor_intro_line(service_name))}</p>",
        '<table style="border-collapse:collapse;margin:8px 0">',
        _ROW.format(label="학생 이름", value=_e(student_name)),
        _ROW.format(label="제목", value=_e(title)),
        "</table>",
        _QUOTE.format(body=_br(_e(body))),
        f'<p style="margin-top:24px;font-weight:bold">{_br(_e(footer))}</p>',
        _NOTICE.format(text=_e(mentor_notice_line(service_name))),
        _ID.format(text=_e(id_line)),
        "</div>",
    ])
    return Mail(subject=f"{prefix} {title}", text_body="\n".join(text_lines), html_body=html)


def student_copy_mail(
    settings: dict[str, str], mentor_name: str, student_name: str, title: str, body: str, sent_at: datetime
) -> Mail:
    """학생에게 보낼 "보낸 문의 사본". 문의번호·멘토 이메일 없음."""
    intro = settings["studentCopyIntro"]
    footer = settings["studentCopyFooter"]
    sent = sent_at.astimezone(KST).strftime("%Y-%m-%d %H:%M")
    text = "\n".join([
        f"안녕하세요, {student_name}님.",
        intro,
        "",
        f"- 받는 멘토: {mentor_name}",
        f"- 제목: {title}",
        f"- 보낸 일시: {sent}",
        "",
        "──────────",
        body,
        "──────────",
        "",
        footer,
    ])
    html = "".join([
        _WRAP,
        f"<p>안녕하세요, {_e(student_name)}님.<br>{_br(_e(intro))}</p>",
        '<table style="border-collapse:collapse;margin:8px 0">',
        _ROW.format(label="받는 멘토", value=_e(mentor_name)),
        _ROW.format(label="제목", value=_e(title)),
        _ROW.format(label="보낸 일시", value=_e(sent)),
        "</table>",
        _QUOTE.format(body=_br(_e(body))),
        f'<p style="margin-top:24px;font-size:12px;color:#666">{_br(_e(footer))}</p>',
        "</div>",
    ])
    return Mail(subject=f"{settings['studentCopySubjectPrefix']} {title}", text_body=text, html_body=html)


def student_forward_mail(
    settings: dict[str, str], inquiry_id: str, student_name: str, title: str, mentor_name: str, reply_text: str
) -> Mail:
    """학생에게 전달할 멘토 답장. 멘토 이름만 (멘토 이메일·멘토 안내 문구 없음).
    맨 아래 문의번호 줄: 학생이 답장하면 멘토에게 전달할 때 쓰는 단서 (Reply-To 가 빠진 경우 대비)."""
    intro = settings["studentForwardIntro"]
    footer = settings["studentForwardFooter"]
    id_line = inquiry_id_line(inquiry_id)
    text = "\n".join([
        f"안녕하세요, {student_name}님.",
        intro,
        "",
        f"- 답장한 멘토: {mentor_name}",
        f"- 내 문의 제목: {title}",
        "",
        "──────────",
        reply_text,
        "──────────",
        "",
        footer,
        "",
        id_line,
    ])
    html = "".join([
        _WRAP,
        f"<p>안녕하세요, {_e(student_name)}님.<br>{_br(_e(intro))}</p>",
        '<table style="border-collapse:collapse;margin:8px 0">',
        _ROW.format(label="답장한 멘토", value=_e(mentor_name)),
        _ROW.format(label="내 문의 제목", value=_e(title)),
        "</table>",
        _QUOTE.format(body=_br(_e(reply_text))),
        f'<p style="margin-top:24px;font-size:12px;color:#666">{_br(_e(footer))}</p>',
        _ID.format(text=_e(id_line)),
        "</div>",
    ])
    return Mail(subject=f"{settings['studentSubjectPrefix']} {title}", text_body=text, html_body=html)


def mentor_followup_mail(
    settings: dict[str, str], inquiry_id: str, mentor_name: str, student_name: str, title: str, message_text: str
) -> Mail:
    """학생이 멘토 답장에 다시 답장했을 때 멘토에게 전달할 메일 (추가 질문). 학생 이메일 없음."""
    service_name = settings["serviceName"]
    intro = settings["mentorFollowupIntro"]
    footer = settings["mentorFooter"]
    id_line = inquiry_id_line(inquiry_id)
    text = "\n".join([
        f"안녕하세요, {mentor_name}님.",
        intro,
        "",
        f"- 학생 이름: {student_name}",
        f"- 문의 제목: {title}",
        "",
        "──────────",
        message_text,
        "──────────",
        "",
        footer,
        "",
        mentor_notice_line(service_name),
        id_line,
    ])
    html = "".join([
        _WRAP,
        f"<p>안녕하세요, {_e(mentor_name)}님.<br>{_br(_e(intro))}</p>",
        '<table style="border-collapse:collapse;margin:8px 0">',
        _ROW.format(label="학생 이름", value=_e(student_name)),
        _ROW.format(label="문의 제목", value=_e(title)),
        "</table>",
        _QUOTE.format(body=_br(_e(message_text))),
        f'<p style="margin-top:24px;font-weight:bold">{_br(_e(footer))}</p>',
        _NOTICE.format(text=_e(mentor_notice_line(service_name))),
        _ID.format(text=_e(id_line)),
        "</div>",
    ])
    return Mail(subject=f"{settings['mentorFollowupSubjectPrefix']} {title}", text_body=text, html_body=html)

// 멘토 추가·수정 창 (와이어프레임 04-6 추가, 04-6-1 id 중복, 04-7 수정, 04-7-1 연락 가능 규칙 오류)
// - 추가: 멘토 ID 는 영어 소문자·숫자·'-' 50자까지, 한 번 정하면 바꿀 수 없다.
// - 수정: 멘토 목록에서 연필을 누른 멘토로 열린다. ID 는 회색으로 잠근다. 바뀐 칸만 보낸다. 메일 주소를 비우면 지운다. 바뀐 게 없으면 '바꿀 내용이 없어요.'
// - 연락 가능으로 두려면 참여 동의 + 메일 주소가 모두 있어야 한다.
//   참여 동의가 꺼져 있으면 연락 가능 스위치는 회색으로 잠기고(마우스를 올리면 안내), 참여 동의를 끄면 연락 가능도 같이 꺼진다.
//   메일 주소 없이 연락 가능을 켜면 문구를 보여주고 저장 버튼을 끈다.
// - 참여 동의가 꺼진 채로 추가하면 '학생 화면에 보이지 않아요. 그대로 추가할까요?'를 먼저 묻는다.
// - 맨 위 '인터뷰 인물 연결': 아직 멘토가 아닌 인물을 조각이 많은 순으로 먼저 보여 준다. 추가할 때 인물을 고르면
//   멘토 ID·별명·엑시트 연도·진로 경로·경로 요약을 그 인물 정보로 미리 채운다 (고칠 수 있다. 사람이 고친 칸은 덮어쓰지 않는다).
//   주요 경험 태그·답변 가능 주제도 그 인물의 태그와 조각 주제에서 가져와 채운다 (AI 없음).
//   메일 주소·참여 동의는 인터뷰 정보에 없으므로 늘 직접 넣는다. 다른 멘토에 이미 연결된 인물은 고를 수 없다.
//   값을 못 읽으면 칸 아래에 알리고 '다시 불러오기'를 준다. 칸의 값이 인터뷰 값과 다르면 '태그·주제를 인터뷰 값으로 채우기' 단추가 보인다 (수정 창에서도).
// - 근황: '근황' 칸에 적으면 그 값이, 비우면 연결한 인물의 가장 최근 인터뷰 근황이 학생 화면 소개 줄에 보인다 (인물 칸 아래에 그 값을 미리 보여 준다).
// - 경험 요약 아래 'AI로 초안 만들기': 연결한 인물의 인터뷰를 읽고 요약·주제를 제안한다 (유료, 누를 때마다 1번).
//   제안은 상자에 보여 주기만 하고, '넣기'를 눌러야 칸에 들어간다.
// - 화면에서 멘토 삭제는 하지 않는다. 쉬게 하려면 연락 가능·참여 동의를 끈다.
"use client";

import { useEffect, useId, useRef, useState } from "react";
import {
  ADMIN_DEMO_ENABLED,
  AdminApiError,
  createMentor,
  createMentorDraft,
  fetchImportPeople,
  fetchMentorHints,
  updateMentor,
  type AdminMentor,
  type MentorDraftResult,
  type MentorHints,
  type MentorUpdate,
  type PersonOption,
} from "@/lib/adminApi";
import { formatUsd } from "./importUi";
import { STATUS_MAX_CHARS } from "@/lib/importChecks";
import ConfirmDialog from "../ConfirmDialog";
import { CloseIcon } from "../icons";

// 진로 경로 선택지 (backend 멘토 데이터와 같은 이름)
const CAREER_PATHS = ["대학 진학", "해외 대학", "취업", "창업", "디자인·예술", "개발", "기타 경로"];

const ID_PATTERN = /^[a-z0-9][a-z0-9-]{0,49}$/;
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
export const AVAILABLE_RULE = "연락 가능으로 두려면 참여 동의와 메일 주소가 모두 있어야 해요.";

type Form = {
  id: string;
  name: string;
  exitYear: string;
  email: string;
  careerPaths: string[];
  pathSummary: string;
  statusShort: string; // 멘토에 직접 적는 근황 (연결한 인물에 인터뷰 근황이 없을 때 학생 화면 소개 줄)
  personId: string; // 연결할 인터뷰 인물 (people.id). 빈 값 = 연결 안 함
  summary: string;
  tags: string; // 쉼표로 구분
  topics: string; // 쉼표로 구분
  consent: boolean;
  available: boolean;
};

function toForm(m?: AdminMentor): Form {
  return {
    id: m?.id ?? "",
    name: m?.name ?? "",
    exitYear: m?.exit_year != null ? String(m.exit_year) : "",
    email: m?.email ?? "",
    careerPaths: m?.career_paths ?? [],
    pathSummary: m?.path_summary ?? "",
    statusShort: m?.status_short ?? "",
    personId: m?.person_id ?? "",
    summary: m?.summary ?? "",
    tags: (m?.tags ?? []).join(", "),
    topics: (m?.topics ?? []).join(", "),
    consent: m?.consent ?? false,
    available: m?.available ?? false,
  };
}

const splitList = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);

const sameList = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);

// 인터뷰 인물의 태그(영어 code, docs/TAGS.md) → 멘토 진로 경로 선택지
const PATH_FROM_CODE: Record<string, string> = {
  domestic_university: "대학 진학",
  alternative_university: "대학 진학",
  overseas_university: "해외 대학",
  employment: "취업",
  internship: "취업",
  startup: "창업",
  freelance: "기타 경로",
  gap_year: "기타 경로",
  military_service: "기타 경로",
  training_program: "기타 경로",
  etc: "기타 경로",
};
const PATH_FROM_FIELD: Record<string, string> = { design_art: "디자인·예술", dev_it: "개발" };

export function mentorPathsFromPerson(p: Pick<PersonOption, "career_paths" | "career_fields">): string[] {
  const picked = new Set([...p.career_paths.map((c) => PATH_FROM_CODE[c]), ...p.career_fields.map((c) => PATH_FROM_FIELD[c])]);
  return CAREER_PATHS.filter((x) => picked.has(x));
}

// 인물을 골랐을 때 미리 채울 값 (추가할 때만). 메일 주소·동의·경험 요약은 인터뷰 정보에 없어서 채우지 않는다
type AutoFill = Pick<Form, "id" | "name" | "exitYear" | "careerPaths" | "pathSummary">;
function autoFillFrom(p: PersonOption): AutoFill {
  return {
    id: `mt-${p.id.replace(/^p-/, "")}`.slice(0, 50),
    name: p.nickname,
    exitYear: p.exit_year != null ? String(p.exit_year) : "",
    careerPaths: mentorPathsFromPerson(p),
    pathSummary: (p.path_summary ?? "").slice(0, 300),
  };
}
const sameValue = (a: string | string[], b: string | string[]) => (Array.isArray(a) && Array.isArray(b) ? sameList(a, b) : a === b);
const isEmpty = (v: string | string[]) => (Array.isArray(v) ? v.length === 0 : !v.trim());

// 비어 있거나 지난번에 자동으로 채운 그대로인 칸만 새 인물 값으로 바꾼다 (사람이 고친 칸은 그대로 둔다)
function applyPerson(form: Form, next: AutoFill, prev: AutoFill | null): Form {
  const out: Form = { ...form };
  const keep = (key: keyof AutoFill) => !isEmpty(form[key]) && !(prev && sameValue(form[key], prev[key]));
  if (!keep("id")) out.id = next.id;
  if (!keep("name")) out.name = next.name;
  if (!keep("exitYear")) out.exitYear = next.exitYear;
  if (!keep("careerPaths")) out.careerPaths = next.careerPaths;
  if (!keep("pathSummary")) out.pathSummary = next.pathSummary;
  return out;
}

type Props = {
  mode: "new" | "edit";
  initial?: AdminMentor | null; // 수정: 연필을 누른 멘토
  initialPersonId?: string; // 추가: 처음부터 골라 둘 인터뷰 인물 (인터뷰 공개 화면의 '멘토로 추가하기')
  linkedPeople?: Record<string, string>; // 다른 멘토에 이미 연결된 인물 {person_id: 멘토 이름}
  onClose: () => void;
  onSaved: (m: AdminMentor) => void;
};

const NO_LINKS: Record<string, string> = {};

export default function MentorFormModal({ mode, initial = null, initialPersonId = "", linkedPeople = NO_LINKS, onClose, onSaved }: Props) {
  const editing = mode === "edit";
  const mentor = initial; // 수정 중인 멘토 (추가면 null)
  const [askNoConsent, setAskNoConsent] = useState(false); // 참여 동의가 꺼진 채 추가할지 묻는 창
  const [form, setForm] = useState<Form>(() => ({ ...toForm(initial ?? undefined), ...(mode === "new" && initialPersonId ? { personId: initialPersonId } : {}) }));
  const [filled, setFilled] = useState<AutoFill | null>(null); // 지금 자동으로 채워 둔 값 (추가할 때만)
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null); // 저장 버튼 옆 오류 문구
  const [idError, setIdError] = useState<string | null>(null);
  // 연결할 수 있는 인터뷰 인물 (실명 없음). 못 읽으면 null → ID 를 직접 적는 칸으로 바꾼다
  const [people, setPeople] = useState<PersonOption[] | null | undefined>(undefined);
  useEffect(() => {
    fetchImportPeople()
      .then((list) => {
        setPeople(list);
        // '멘토로 추가하기'로 들어왔으면 그 인물 정보로 미리 채운다
        const picked = mode === "new" && initialPersonId ? list.find((o) => o.id === initialPersonId) : undefined;
        if (picked) {
          const next = autoFillFrom(picked);
          setForm((f) => applyPerson(f, next, null));
          setFilled(next);
        }
      })
      .catch(() => setPeople(null));
  }, [mode, initialPersonId]);
  // 연결한 인물에서 가져온 값: 태그·주제 후보 + 학생 화면에 보일 근황 (AI 없음)
  const [hints, setHints] = useState<{ personId: string; data: MentorHints } | null>(null);
  const hintFill = useRef<{ tags: string; topics: string } | null>(null); // 지금 자동으로 채워 둔 태그·주제
  const [hintFailed, setHintFailed] = useState<string | null>(null); // 값을 못 읽은 인물 ID
  const [hintTry, setHintTry] = useState(0); // '다시 불러오기'를 누른 횟수
  useEffect(() => {
    const personId = form.personId;
    if (!personId) return;
    let alive = true;
    fetchMentorHints(personId)
      .then((data) => {
        if (!alive) return;
        setHints({ personId, data });
        setHintFailed(null);
        if (mode !== "new") return; // 수정할 때는 근황만 보여 주고 칸은 건드리지 않는다
        const next = { tags: data.tags.join(", "), topics: data.topics.join(", ") };
        const prev = hintFill.current;
        hintFill.current = next;
        setForm((f) => ({
          ...f,
          tags: !f.tags.trim() || f.tags === prev?.tags ? next.tags : f.tags,
          topics: !f.topics.trim() || f.topics === prev?.topics ? next.topics : f.topics,
        }));
      })
      .catch(() => {
        if (alive) setHintFailed(personId); // 못 읽으면 채우지 않고, 칸 아래에 알려 준다
      });
    return () => {
      alive = false;
    };
  }, [form.personId, mode, hintTry]);
  const personHints = hints && hints.personId === form.personId ? hints.data : null;
  // 인터뷰에서 가져온 태그·주제 (칸의 값과 다르면 '다시 채우기' 단추를 보여 준다. 누르면 덮어쓴다)
  const hintTags = personHints?.tags.join(", ") ?? "";
  const hintTopics = personHints?.topics.join(", ") ?? "";
  const canRefill = Boolean(personHints) && (hintTags !== form.tags || hintTopics !== form.topics) && Boolean(hintTags || hintTopics);
  function refillFromHints() {
    hintFill.current = { tags: hintTags, topics: hintTopics };
    setForm((f) => ({ ...f, tags: hintTags || f.tags, topics: hintTopics || f.topics }));
    setMessage(null);
  }

  // AI 초안 (유료). 인물을 바꾸면 예전 인물의 초안은 보여 주지 않는다
  const [draft, setDraft] = useState<{ personId: string; result: MentorDraftResult } | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);
  const shownDraft = draft && draft.personId === form.personId ? draft.result : null;
  async function makeDraft() {
    const personId = form.personId;
    if (!personId || drafting) return;
    setDrafting(true);
    setDraftError(null);
    try {
      setDraft({ personId, result: await createMentorDraft(personId) });
    } catch (err) {
      setDraftError(err instanceof AdminApiError ? err.message : "초안을 만들지 못했어요. 잠시 후 다시 눌러 주세요.");
    } finally {
      setDrafting(false);
    }
  }

  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const firstRef = useRef<HTMLInputElement>(null);
  const uid = useId();

  useEffect(() => {
    firstRef.current?.focus(); // 창이 열리면 첫 칸에 바로 쓸 수 있게
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !askNoConsent) onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, askNoConsent]);

  function set<K extends keyof Form>(key: K, value: Form[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    setMessage(null);
    if (key === "id") setIdError(null);
  }

  // 인터뷰 인물을 고른다. 추가할 때는 그 인물 정보로 빈 칸(과 지난번에 자동으로 채운 칸)을 채운다
  function pickPerson(personId: string) {
    const picked = people?.find((o) => o.id === personId);
    if (editing || !picked) {
      set("personId", personId);
      return;
    }
    const next = autoFillFrom(picked);
    setForm((f) => ({ ...applyPerson(f, next, filled), personId }));
    setFilled(next);
    setMessage(null);
    setIdError(null);
  }
  // 고를 수 있는 인물: 조각이 많은 순. 다른 멘토에 이미 연결된 인물은 아래에 따로 (고를 수 없다)
  const sorted = [...(people ?? [])].sort((a, b) => (b.chunk_count ?? 0) - (a.chunk_count ?? 0) || a.nickname.localeCompare(b.nickname, "ko"));
  const freePeople = sorted.filter((o) => !linkedPeople[o.id]);
  const takenPeople = sorted.filter((o) => linkedPeople[o.id]);
  const pickedPerson = people?.find((o) => o.id === form.personId);

  // 참여 동의를 끄면 연락 가능도 같이 끈다 (동의 없이는 연락을 받을 수 없다)
  function setConsent(on: boolean) {
    setForm((f) => ({ ...f, consent: on, available: on ? f.available : false }));
    setMessage(null);
  }

  // ---- 칸별 검사
  const email = form.email.trim();
  const year = form.exitYear.trim();
  const errors = {
    id: !editing && form.id.trim() && !ID_PATTERN.test(form.id.trim()) ? "영어 소문자·숫자·'-'만, 50자까지 쓸 수 있어요." : null,
    name: !form.name.trim() ? "이름을 적어 주세요." : null,
    exitYear: year && !(/^\d{4}$/.test(year) && Number(year) >= 1990 && Number(year) <= 2100) ? "1990~2100 사이 연도를 적거나 비워 두세요." : null,
    email: email && !EMAIL_PATTERN.test(email) ? "메일 주소 형식을 확인해 주세요." : null,
  };
  const ruleBroken = form.available && (!form.consent || !email);
  const requiredMissing = !form.name.trim() || (!editing && !form.id.trim());
  const hasError = Object.values(errors).some(Boolean) || ruleBroken || requiredMissing;

  // ---- 수정일 때 바뀐 칸만 모은다
  function changes(): MentorUpdate {
    if (!mentor) return {};
    const out: MentorUpdate = {};
    const name = form.name.trim();
    if (name !== mentor.name) out.name = name;
    const exitYear = year ? Number(year) : null;
    if (exitYear !== mentor.exit_year) out.exit_year = exitYear;
    if (email !== (mentor.email ?? "")) out.email = email || null; // 비우면 메일 주소를 지운다
    if (!sameList(form.careerPaths, mentor.career_paths)) out.career_paths = form.careerPaths;
    if (form.pathSummary.trim() !== mentor.path_summary) out.path_summary = form.pathSummary.trim();
    if (form.statusShort.trim() !== (mentor.status_short ?? "")) out.status_short = form.statusShort.trim() || null; // 비우면 지운다
    if ((form.personId || null) !== (mentor.person_id ?? null)) out.person_id = form.personId || null;
    if (form.summary.trim() !== mentor.summary) out.summary = form.summary.trim();
    const tags = splitList(form.tags);
    if (!sameList(tags, mentor.tags)) out.tags = tags;
    const topics = splitList(form.topics);
    if (!sameList(topics, mentor.topics)) out.topics = topics;
    if (form.consent !== mentor.consent) out.consent = form.consent;
    if (form.available !== mentor.available) out.available = form.available;
    return out;
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setTouched({ id: true, name: true, exitYear: true, email: true });
    if (hasError || busy) return;
    // 참여 동의가 꺼진 채로 추가하면 학생 화면에 안 보인다 → 그대로 추가할지 먼저 묻는다
    if (!editing && !form.consent) {
      setAskNoConsent(true);
      return;
    }
    void save();
  }

  async function save() {
    setAskNoConsent(false);
    if (hasError || busy) return;

    let body: MentorUpdate | null = null;
    if (mentor) {
      body = changes();
      if (Object.keys(body).length === 0) {
        setMessage("바꿀 내용이 없어요.");
        return;
      }
    }

    setBusy(true);
    setMessage(null);
    try {
      const saved = mentor
        ? await updateMentor(mentor.id, body!)
        : await createMentor({
            id: form.id.trim(),
            name: form.name.trim(),
            exit_year: year ? Number(year) : null,
            email: email || null,
            career_paths: form.careerPaths,
            path_summary: form.pathSummary.trim(),
            status_short: form.statusShort.trim() || null,
            person_id: form.personId || null,
            summary: form.summary.trim(),
            tags: splitList(form.tags),
            topics: splitList(form.topics),
            consent: form.consent,
            available: form.available,
          });
      onSaved(saved);
    } catch (err) {
      const text = err instanceof AdminApiError ? err.message : "저장하지 못했어요. 잠시 후 다시 시도해 주세요.";
      if (err instanceof AdminApiError && err.status === 409) setIdError(text);
      else setMessage(text);
      setBusy(false);
    }
  }

  const fieldError = (key: keyof typeof errors) => (touched[key] ? errors[key] : null);
  const input = (bad: boolean) =>
    `h-11 w-full rounded-full border bg-surface px-4 text-[14px] text-ink placeholder:text-placeholder focus:outline-none disabled:bg-canvas disabled:text-muted ${
      bad ? "border-danger" : "border-line focus:border-brand"
    }`;

  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-ink/50 motion-safe:animate-fade-in sm:items-center sm:p-4" onClick={onClose}>
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${uid}-title`}
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        noValidate
        className="flex max-h-[92dvh] w-full max-w-[640px] flex-col rounded-t-3xl border-brand bg-canvas motion-safe:animate-slide-up sm:max-h-[88dvh] sm:rounded-3xl sm:border-2 sm:motion-safe:animate-pop-in"
      >
        <div className="flex items-center justify-between border-b border-line px-6 py-4 sm:px-8">
          <h2 id={`${uid}-title`} className="text-[18px] font-bold text-ink">
            {editing ? "멘토 수정" : "멘토 추가"}
          </h2>
          <button type="button" onClick={onClose} aria-label="닫기" className="flex size-10 items-center justify-center rounded-xl text-body hover:bg-sky hover:text-brand">
            <CloseIcon className="size-5" />
          </button>
        </div>

        <div className="flex flex-col gap-5 overflow-y-auto px-6 py-5 sm:px-8">
          <Field
            id={`${uid}-person`}
            label="인터뷰 인물 연결"
            hint={
              !editing && filled && pickedPerson
                ? `인물 정보로 채운 칸: 멘토 ID, 별명, 진로 경로, 경로 요약${pickedPerson.exit_year != null ? ", 엑시트 연도" : ""}. 고쳐도 돼요.${
                    pickedPerson.exit_year == null ? " 이 인물은 엑시트 연도가 적혀 있지 않아 직접 넣어야 해요." : ""
                  } 주요 경험 태그와 답변 가능 주제도 인터뷰에서 가져와요. 메일 주소와 참여 동의는 직접 넣어 주세요.`
                : "같은 사람의 인터뷰가 있으면 연결해 주세요. 학생 화면의 멘토 소개 줄에 그 인물의 가장 최근 인터뷰 근황이 보여요 (선배 카드와 같은 말). 인터뷰 공개에 동의했어도 멘토 참여 동의는 따로 받아야 해요."
            }
          >
            {people ? (
              <select id={`${uid}-person`} value={form.personId} onChange={(e) => pickPerson(e.target.value)} className={input(false)}>
                <option value="">연결 안 함</option>
                {form.personId && !people.some((o) => o.id === form.personId) && <option value={form.personId}>{form.personId}</option>}
                <optgroup label="아직 멘토가 아닌 인물 (인터뷰 조각이 많은 순)">
                  {freePeople.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.nickname} · 글 {o.source_count ?? 0}개 · 조각 {o.chunk_count ?? 0}개 ({o.id})
                    </option>
                  ))}
                </optgroup>
                {takenPeople.length > 0 && (
                  <optgroup label="이미 다른 멘토에 연결된 인물">
                    {takenPeople.map((o) => (
                      <option key={o.id} value={o.id} disabled>
                        {o.nickname} · 멘토 &apos;{linkedPeople[o.id]}&apos;에 연결됨
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            ) : (
              <input
                id={`${uid}-person`}
                value={form.personId}
                onChange={(e) => set("personId", e.target.value.trim())}
                placeholder={people === undefined ? "인물 목록을 불러오는 중…" : "인물 ID (예: p-gamja). 비우면 연결 안 함"}
                maxLength={64}
                className={input(false)}
              />
            )}
            {form.personId && hintFailed === form.personId && !personHints && (
              <p role="alert" className="rounded-xl bg-butter px-3 py-2 text-[12px] leading-5 text-ink">
                이 인물의 태그·주제·근황을 불러오지 못했어요.{" "}
                <button type="button" onClick={() => setHintTry((n) => n + 1)} className="font-bold text-brand underline">
                  다시 불러오기
                </button>
              </p>
            )}
            {form.personId && personHints && (
              <p className="rounded-xl bg-sky px-3 py-2 text-[12px] leading-5 text-ink">
                {personHints.status_short ? (
                  <>
                    이 인물의 가장 최근 인터뷰 근황:{" "}
                    <b>
                      {personHints.status_short}
                      {personHints.status_year ? ` (${personHints.status_year}년 인터뷰)` : ""}
                    </b>
                    <br />
                    아래 &apos;근황&apos; 칸을 비워 두면 이 값이 보여요. 멘토 화면에서만 다르게 보이게 하려면 &apos;근황&apos; 칸에 적어 주세요.
                  </>
                ) : (
                  "이 인물은 인터뷰 근황이 없어요. 학생 화면의 멘토 소개 줄에는 아래 경로 요약이 보여요."
                )}
              </p>
            )}
          </Field>

          <Field id={`${uid}-id`} label="멘토 ID" error={idError ?? fieldError("id")} hint={editing ? "ID 는 바꿀 수 없어요." : undefined}>
            <input
              ref={editing ? undefined : firstRef}
              id={`${uid}-id`}
              value={form.id}
              onChange={(e) => set("id", e.target.value.toLowerCase())}
              onBlur={() => setTouched((t) => ({ ...t, id: true }))}
              disabled={editing}
              placeholder="예: mt-11 (정하면 바꿀 수 없어요)"
              maxLength={50}
              autoComplete="off"
              aria-invalid={Boolean(idError ?? fieldError("id"))}
              className={input(Boolean(idError ?? fieldError("id")))}
            />
          </Field>

          <Field id={`${uid}-name`} label="이름 또는 별명" error={fieldError("name")}>
            <input
              ref={editing ? firstRef : undefined}
              id={`${uid}-name`}
              value={form.name}
              onChange={(e) => set("name", e.target.value)}
              onBlur={() => setTouched((t) => ({ ...t, name: true }))}
              placeholder="이름"
              maxLength={50}
              aria-invalid={Boolean(fieldError("name"))}
              className={input(Boolean(fieldError("name")))}
            />
          </Field>

          <Field id={`${uid}-year`} label="엑시트 연도" error={fieldError("exitYear")}>
            <input
              id={`${uid}-year`}
              value={form.exitYear}
              onChange={(e) => set("exitYear", e.target.value.replace(/[^\d]/g, ""))}
              onBlur={() => setTouched((t) => ({ ...t, exitYear: true }))}
              inputMode="numeric"
              placeholder="예: 2022"
              maxLength={4}
              aria-invalid={Boolean(fieldError("exitYear"))}
              className={input(Boolean(fieldError("exitYear")))}
            />
          </Field>

          <Field id={`${uid}-email`} label="메일 주소" error={fieldError("email")} hint={editing ? "비우고 저장하면 메일 주소를 지워요." : undefined}>
            <input
              id={`${uid}-email`}
              type="email"
              value={form.email}
              onChange={(e) => set("email", e.target.value)}
              onBlur={() => setTouched((t) => ({ ...t, email: true }))}
              placeholder="mentor@example.com"
              autoComplete="off"
              aria-invalid={Boolean(fieldError("email"))}
              className={input(Boolean(fieldError("email")))}
            />
          </Field>

          <fieldset className="flex flex-col gap-2">
            <legend className="mb-2 text-[13px] font-bold text-ink">
              진로 경로 <span className="font-normal text-muted">(여러 개 고를 수 있어요)</span>
            </legend>
            <div className="flex flex-wrap gap-2">
              {CAREER_PATHS.map((p) => {
                const on = form.careerPaths.includes(p);
                return (
                  <button
                    key={p}
                    type="button"
                    aria-pressed={on}
                    onClick={() => set("careerPaths", on ? form.careerPaths.filter((x) => x !== p) : [...form.careerPaths, p])}
                    className={`h-9 rounded-full border px-4 text-[13px] transition-colors ${
                      on ? "border-brand bg-brand font-bold text-white" : "border-line bg-surface text-body hover:border-brand hover:text-brand"
                    }`}
                  >
                    {p}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <Field
            id={`${uid}-status`}
            label={`근황 (학생 화면 소개 줄, ${STATUS_MAX_CHARS}자 이내)`}
            hint={
              personHints?.status_short
                ? `${form.statusShort.trim().length}/${STATUS_MAX_CHARS}자 · 적으면 이 값이 보여요. 비우면 연결한 인물의 인터뷰 근황 "${personHints.status_short}"이 보여요.`
                : `${form.statusShort.trim().length}/${STATUS_MAX_CHARS}자 · 명사로 짧게, 학교·회사 이름 없이 (예: 디자인 대학 재학). 비우면 아래 경로 요약이 보여요.`
            }
          >
            <input
              id={`${uid}-status`}
              value={form.statusShort}
              onChange={(e) => set("statusShort", e.target.value)}
              placeholder="예: 창업 후 대학 진학"
              maxLength={STATUS_MAX_CHARS}
              className={input(false)}
            />
          </Field>

          <Field id={`${uid}-path`} label="경로 요약 (추천·검색용 긴 설명)" hint="멘토 추천 점수와 검색에 쓰여요. 근황이 있으면 학생 화면에는 보이지 않아요.">
            <input
              id={`${uid}-path`}
              value={form.pathSummary}
              onChange={(e) => set("pathSummary", e.target.value)}
              placeholder="예: 거캠 엑시트 → 해외 대학 진학"
              maxLength={300}
              className={input(false)}
            />
          </Field>

          <Field id={`${uid}-summary`} label="경험 요약">
            <textarea
              id={`${uid}-summary`}
              value={form.summary}
              onChange={(e) => set("summary", e.target.value)}
              placeholder="멘토의 경험 요약"
              maxLength={1000}
              rows={3}
              className="w-full resize-y rounded-2xl border border-line bg-surface px-4 py-3 text-[14px] leading-6 text-ink placeholder:text-placeholder focus:border-brand focus:outline-none"
            />
          </Field>

          <div className="-mt-2 flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void makeDraft()}
                disabled={!form.personId || drafting}
                className="h-9 shrink-0 rounded-full border border-brand bg-surface px-4 text-[13px] font-bold text-brand hover:bg-brand hover:text-white disabled:cursor-not-allowed disabled:border-line disabled:bg-surface disabled:text-muted"
              >
                {drafting ? "초안 불러오는 중…" : ADMIN_DEMO_ENABLED ? "예시 초안 불러오기" : shownDraft ? "AI로 다시 만들기" : "AI로 초안 만들기"}
              </button>
              <span className="min-w-0 flex-1 text-[12px] text-muted">
                {form.personId
                  ? ADMIN_DEMO_ENABLED ? "연결한 인물에 미리 준비된 경험 요약과 주제를 보여줘요."
                    : "연결한 인물의 인터뷰를 읽고 경험 요약과 주제를 제안해요. 누를 때마다 AI를 한 번 불러요 (1센트 미만)."
                  : "인터뷰 인물을 연결하면 쓸 수 있어요."}
              </span>
            </div>
            {draftError && (
              <p role="alert" className="px-2 text-[12px] text-danger">
                {draftError}
              </p>
            )}
            {shownDraft && (
              <div className="flex flex-col gap-2 rounded-2xl border border-line bg-sky px-4 py-3 text-[13px] leading-6 text-ink">
                {shownDraft.summary ? (
                  <>
                    <p>
                      <b>{ADMIN_DEMO_ENABLED ? "예시 초안" : "AI 초안"}</b> {ADMIN_DEMO_ENABLED
                        ? "(확인하고 고쳐서 이 탭의 예시 멘토에게 적용해 보세요.)"
                        : "(확인하고 고쳐서 쓰세요. 학생 화면에 그대로 보이는 글이에요)"}
                    </p>
                    <p className="rounded-xl bg-surface px-3 py-2">{shownDraft.summary}</p>
                    {shownDraft.topics.length > 0 && <p>주제 제안: {shownDraft.topics.join(", ")}</p>}
                    {shownDraft.warnings.map((w) => (
                      <p key={w} role="alert" className="font-bold text-danger">
                        {w}
                      </p>
                    ))}
                    <div className="flex flex-wrap gap-2">
                      <button type="button" onClick={() => set("summary", shownDraft.summary)} className="h-8 rounded-full bg-brand px-3 text-[12px] font-bold text-white hover:bg-brand-dark">
                        경험 요약에 넣기
                      </button>
                      {shownDraft.topics.length > 0 && (
                        <button type="button" onClick={() => set("topics", shownDraft.topics.join(", "))} className="h-8 rounded-full bg-brand px-3 text-[12px] font-bold text-white hover:bg-brand-dark">
                          답변 가능 주제에 넣기
                        </button>
                      )}
                    </div>
                  </>
                ) : (
                  <p>인터뷰 내용이 적어 초안을 쓰지 못했어요. 직접 적어 주세요.</p>
                )}
                {shownDraft.usage && (
                  <p className="text-[12px] text-muted">
                    이번 호출: {shownDraft.usage.model} · 입력 {shownDraft.usage.input_tokens.toLocaleString()} · 출력 {shownDraft.usage.output_tokens.toLocaleString()} 토큰
                    {shownDraft.usage.cost_usd !== null && ` · 약 ${formatUsd(shownDraft.usage.cost_usd)}`}
                  </p>
                )}
              </div>
            )}
          </div>

          {canRefill && (
            <div className="-mb-2 flex flex-wrap items-center gap-2 text-[12px] text-muted">
              <button type="button" onClick={refillFromHints} className="h-8 rounded-full border border-brand bg-surface px-3 text-[12px] font-bold text-brand hover:bg-brand hover:text-white">
                태그·주제를 인터뷰 값으로 채우기
              </button>
              <span>연결한 인물의 태그와 조각 주제로 아래 두 칸을 바꿔요 (AI 없음, 무료).</span>
            </div>
          )}

          <Field id={`${uid}-tags`} label="주요 경험 태그" hint="쉼표(,)로 나눠 적어요.">
            <input id={`${uid}-tags`} value={form.tags} onChange={(e) => set("tags", e.target.value)} placeholder="예: 해외 대학, 갭이어" className={input(false)} />
          </Field>

          <Field id={`${uid}-topics`} label="답변 가능 주제" hint="쉼표(,)로 나눠 적어요.">
            <input id={`${uid}-topics`} value={form.topics} onChange={(e) => set("topics", e.target.value)} placeholder="예: 해외 지원, 갭이어" className={input(false)} />
          </Field>

          {/* 경고 문구는 흰 박스 아래에 띄운다 (박스 안에 넣으면 문구가 나올 때 박스가 늘어나 어색하다) */}
          <div className="flex flex-col gap-2">
            <div className="flex flex-col gap-4 rounded-2xl border border-line bg-surface px-4 py-4">
              <Toggle label="참여 동의" checked={form.consent} onChange={setConsent} />
              <div aria-hidden="true" className="border-t border-line" />
              {/* 참여 동의가 꺼져 있으면 잠근다 (회색). 마우스를 올리면 이유를 알려 준다 */}
              <Toggle
                label="연락 가능 여부"
                checked={form.available}
                onChange={(v) => set("available", v)}
                disabled={!form.consent}
                title={form.consent ? undefined : "참여 동의를 먼저 켜 주세요"}
              />
            </div>
            {ruleBroken && (
              <p
                role="alert"
                // 문구가 처음 나타날 때 창 아래에 가려지지 않게, 보이는 곳까지 스크롤한다
                ref={(el) => el?.scrollIntoView({ block: "nearest", behavior: "smooth" })}
                className="px-2 text-[13px] font-bold text-danger"
              >
                {AVAILABLE_RULE}
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-line px-6 pt-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:px-8 sm:pb-5">
          {message && (
            <p role="alert" className="mr-auto text-[13px] text-danger">
              {message}
            </p>
          )}
          <button type="button" onClick={onClose} className="h-11 rounded-full px-5 text-[14px] font-bold text-body hover:bg-sky hover:text-brand">
            취소
          </button>
          <button
            type="submit"
            disabled={busy || ruleBroken}
            className="h-11 rounded-full bg-brand px-6 text-[14px] font-bold text-white transition-colors hover:bg-brand-dark disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
          >
            {busy ? "저장하는 중…" : editing ? "저장" : "추가"}
          </button>
        </div>
      </form>

      {askNoConsent && (
        <div onClick={(e) => e.stopPropagation()}>
          <ConfirmDialog
            title="그대로 추가할까요?"
            body="참여 동의가 꺼져 있어 학생 화면에 보이지 않아요."
            cancelLabel="돌아가기"
            confirmLabel="추가"
            onCancel={() => setAskNoConsent(false)}
            onConfirm={() => void save()}
          />
        </div>
      )}

    </div>
  );
}

function Field({ id, label, error, hint, children }: { id: string; label: string; error?: string | null; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-[13px] font-bold text-ink">
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="px-2 text-[12px] text-danger">
          {error}
        </p>
      ) : (
        hint && <p className="px-2 text-[12px] text-muted">{hint}</p>
      )}
    </div>
  );
}

function Toggle({
  label,
  checked,
  onChange,
  disabled = false,
  title,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean; // 잠그면 회색으로 흐려지고 누를 수 없다
  title?: string; // 마우스를 올렸을 때 뜨는 안내
}) {
  return (
    <label title={title} className={`flex items-center justify-between gap-4 ${disabled ? "cursor-not-allowed opacity-40" : "cursor-pointer"}`}>
      <span className="text-[13px] font-bold text-ink">{label}</span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="peer sr-only"
      />
      <span
        aria-hidden="true"
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-brand peer-focus-visible:ring-offset-2 ${
          checked ? "bg-brand" : "bg-line"
        }`}
      >
        <span className={`absolute top-0.5 size-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-[22px]" : "translate-x-0.5"}`} />
      </span>
    </label>
  );
}

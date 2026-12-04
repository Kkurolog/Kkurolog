// 인터뷰 넣기: 공개하기 전에 남은 할 일 (backend/app/ingest/draft.py 의 publish_problems 와 같은 규칙).
// 화면에서 미리 보여주려고 같은 검사를 한 번 더 한다. 최종 검사는 backend 가 한다.
import type { DraftPerson, ImportDraft, PersonOption, UploadMeta } from "./adminApi";

// ---------------------------------------------------------------- 선배 카드에 보이는 말: 근황·택한 길 (backend/app/ingest/card_labels.py 와 같은 규칙)
export const STATUS_MAX_CHARS = 15; // backend/app/ingest/card_labels.py 와 같게 (편지봉투 한 줄에 한글 15자)
export const PATH_LABEL_MIN_CHARS = 8;
export const PATH_LABEL_MAX_CHARS = 16;
const ALLOWED_NAMES = ["거꾸로캠퍼스", "거꾸로 캠퍼스", "거캠"];

// 들어가면 안 되는 글자: 그 인물의 기관 이름, 개인정보 의심 글자, 별명·실명·말한 사람 표시
export function cardBannedWords(draft: ImportDraft, person: DraftPerson, extraOrganizations: string[] = []): string[] {
  const names = draft.people.flatMap((p) => [p.nickname, p.real_name, p.label]);
  const all = [...person.organizations, ...extraOrganizations, ...draft.pii.map((f) => f.text), ...names];
  const words = new Set<string>();
  for (const raw of all) {
    const w = (raw ?? "").trim();
    if (w.length < 2 || ALLOWED_NAMES.includes(w) || !w.replace(/○/g, "")) continue;
    words.add(w);
  }
  return [...words];
}

function commonCardProblems(value: string, name: string, banned: string[]): string[] {
  const out: string[] = [];
  if (/(다|요)[.!?~…]*$/.test(value)) out.push(`${name}은 문장이 아니라 명사로 끝나게 적어 주세요 ('~다', '~요'로 끝나지 않게).`);
  const squashed = value.replace(/ /g, "");
  if (banned.some((w) => value.includes(w) || squashed.includes(w.replace(/ /g, "")))) out.push(`${name}에 이름·학교·회사 이름이 들어 있어요. 빼 주세요.`);
  return out;
}

export function statusProblems(raw: string, banned: string[] = []): string[] {
  const value = (raw ?? "").trim();
  if (!value) return ["근황을 적어 주세요."];
  const out = commonCardProblems(value, "근황", banned);
  if (value.length > STATUS_MAX_CHARS) out.push(`근황은 ${STATUS_MAX_CHARS}자 이내로 적어 주세요 (지금 ${value.length}자).`);
  return out;
}

export function pathLabelProblems(raw: string, banned: string[] = []): string[] {
  const value = (raw ?? "").trim();
  if (!value) return ["택한 길을 적어 주세요."];
  const out = commonCardProblems(value, "택한 길", banned);
  if (value.length < PATH_LABEL_MIN_CHARS || value.length > PATH_LABEL_MAX_CHARS)
    out.push(`택한 길은 ${PATH_LABEL_MIN_CHARS}~${PATH_LABEL_MAX_CHARS}자로 적어 주세요 (지금 ${value.length}자).`);
  return out;
}

// 한 인물의 근황·택한 길 문제. linked: '있는 인물에 연결'한 DB 인물 (이미 택한 길이 있으면 비워 둘 수 있다)
export function personCardProblems(draft: ImportDraft, p: DraftPerson, linked?: PersonOption): { status: string[]; pathLabel: string[] } {
  const banned = cardBannedWords(draft, p, linked?.organizations ?? []);
  // 갱신하지 않는 연결은 기존 택한 길을 그대로 쓴다 (없는 인물이면 적어야 한다)
  const keepsExisting = p.link === "existing" && !p.update_person && !!(linked?.path_label ?? "").trim();
  return { status: statusProblems(p.status_at_interview ?? "", banned), pathLabel: keepsExisting ? [] : pathLabelProblems(p.path_label ?? "", banned) };
}

// ---------------------------------------------------------------- 올리기 화면: 머리말 입력 칸 (backend/app/ingest/upload_meta.py)
export const VISIBILITY_OPTIONS: { value: UploadMeta["visibility"]; label: string }[] = [
  { value: "L1", label: "익명으로 답변 근거로만" },
  { value: "L2", label: "익명으로 원문 구간까지 보여줌" },
  { value: "L3", label: "제목·원문 링크·원문 구간 공개" },
];
export const MAX_META_TITLE = 100;
export const MAX_META_NICKNAME = 50;
export const MAX_META_NOTE = 200;

// 머리말 칸 이름 → 코드 이름 (backend/app/ingest/transcript.py 의 HEADER_KEYS 와 같게)
const HEADER_KEYS: Record<string, string> = {
  제목: "title",
  인터뷰날짜: "date",
  날짜: "date",
  별명: "nickname",
  화자: "speakers",
  공개등급: "visibility",
  가려달라는요청: "mask_request",
  메모: "memo",
};

// txt 맨 위 '---' 두 줄 사이의 머리말을 읽는다 (backend transcript.split_header 와 같은 규칙).
// unread: '이름: 값' 모양인데 칸 이름을 알아보지 못한 줄 수 (오타 등)
export function readHeader(text: string): { values: Record<string, string>; unread: number } | null {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const first = lines.findIndex((l) => l.trim());
  if (first < 0 || lines[first].trim() !== "---") return null;
  let end = -1;
  for (let i = first + 1; i < Math.min(lines.length, first + 30); i += 1) {
    if (lines[i].trim() === "---") {
      end = i;
      break;
    }
  }
  if (end < 0) return null;
  const values: Record<string, string> = {};
  let unread = 0;
  for (const line of lines.slice(first + 1, end)) {
    if (!line.trim()) continue;
    const sep = line.includes(":") ? ":" : line.includes("：") ? "：" : null;
    if (!sep) {
      unread += 1;
      continue;
    }
    const at = line.indexOf(sep);
    const name = HEADER_KEYS[line.slice(0, at).replace(/\s/g, "")];
    const value = line.slice(at + 1).split("#")[0].trim();
    if (name && value) values[name] = value.slice(0, 200);
    else unread += 1;
  }
  return Object.keys(values).length || unread ? { values, unread } : null;
}

// 읽은 머리말 값 → 입력 칸 (모르는 값은 비워 둔다)
export function metaFromHeader(values: Record<string, string>): Partial<UploadMeta> {
  const meta: Partial<UploadMeta> = {};
  if (values.title) meta.title = values.title.slice(0, MAX_META_TITLE);
  const date = (values.date ?? "").replace(/[./]/g, "-").trim();
  if (/^모름|^모르/.test(date)) meta.date_unknown = true;
  else if (/^\d{4}-\d{2}-\d{2}$/.test(date) && !Number.isNaN(Date.parse(date))) meta.date = date;
  if (values.nickname) meta.nickname = values.nickname.slice(0, MAX_META_NICKNAME);
  const level = (values.visibility ?? "").trim().toUpperCase().slice(0, 2);
  if (level === "L1" || level === "L2" || level === "L3") meta.visibility = level;
  const mask = (values.mask_request ?? "").trim();
  if (mask) {
    if (/^(없|아니|x|X|no|No)/.test(mask)) meta.mask_request = "no";
    else if (/^(모름|모르|unknown)/.test(mask)) meta.mask_request = "unknown";
    else {
      meta.mask_request = "yes";
      meta.mask_note = mask.replace(/^있음\s*[-:·]?\s*/, "").slice(0, MAX_META_NOTE);
    }
  }
  if (values.memo) meta.memo = values.memo.slice(0, MAX_META_NOTE);
  return meta;
}

// 올리기 전에 채워야 할 칸 (backend upload_meta.problem 과 같은 규칙. 최종 검사는 backend)
export function metaProblems(meta: Partial<UploadMeta>): string[] {
  const out: string[] = [];
  if (!(meta.title ?? "").trim()) out.push("제목");
  if (!meta.date && !meta.date_unknown) out.push("인터뷰 날짜");
  if (!meta.visibility) out.push("공개 등급");
  if (!meta.mask_request) out.push("가려 달라는 요청");
  for (const [label, value] of [
    ["제목", meta.title ?? ""],
    ["별명", meta.nickname ?? ""],
    ["가려 달라는 요청 메모", meta.mask_note ?? ""],
    ["메모", meta.memo ?? ""],
  ] as const) {
    if (/[\n#]/.test(value)) out.push(`${label}에 '#' 빼기`);
  }
  return out;
}

export const PERSON_ID_PATTERN = /^p-[a-z0-9][a-z0-9-]{0,60}$/;
export const MAX_TOPICS = 2;

export function personName(p: DraftPerson) {
  return p.nickname || p.label || p.ref;
}

export function alumniRefs(draft: ImportDraft) {
  return new Set(draft.people.filter((p) => p.role === "alumni").map((p) => p.ref));
}

export function importProblems(draft: ImportDraft, existingIds: Set<string>, options: PersonOption[] = []): string[] {
  const problems: string[] = [];
  const alumni = draft.people.filter((p) => p.role === "alumni");
  const refs = new Set(alumni.map((p) => p.ref));
  const chunks = draft.chunks.filter((c) => refs.has(c.speaker));

  if (!draft.pii_checked) problems.push("개인정보 의심 부분을 확인해 주세요.");
  if (chunks.length === 0) problems.push("졸업생이 말한 조각이 하나도 없어요.");

  const newIds = new Set<string>();
  for (const p of alumni) {
    const name = personName(p);
    if (!p.confirmed) problems.push(`'${name}' 인물 정보를 확인해 주세요.`);
    const card = personCardProblems(draft, p, p.link === "existing" ? options.find((o) => o.id === p.person_id) : undefined);
    for (const m of [...card.status, ...card.pathLabel]) problems.push(`'${name}': ${m}`);
    if (p.link === "existing") {
      if (!existingIds.has(p.person_id)) problems.push(`'${name}': 연결할 인물을 골라 주세요.`);
      if (p.update_person) {
        if (!p.path_summary.trim()) problems.push(`'${name}': 진로 경로 한 줄을 적어 주세요 (인물 정보를 갱신하려면 필요해요).`);
        if (p.career_paths.includes("etc") && p.path_detail.length === 0) problems.push(`'${name}': 경로가 기타면 상세 내용을 적어 주세요.`);
        if (p.career_fields.includes("etc") && p.field_detail.length === 0) problems.push(`'${name}': 분야가 기타면 상세 내용을 적어 주세요.`);
      }
      continue;
    }
    if (!p.nickname.trim()) problems.push(`'${name}': 별명을 적어 주세요.`);
    if (!PERSON_ID_PATTERN.test(p.person_id)) problems.push(`'${name}': 인물 ID는 p- 로 시작하고 영어 소문자·숫자·'-'만 쓸 수 있어요.`);
    else if (existingIds.has(p.person_id)) problems.push(`'${name}': 인물 ID ${p.person_id} 는 이미 있어요. 다른 ID를 쓰거나 '있는 인물에 연결'을 골라 주세요.`);
    else if (newIds.has(p.person_id)) problems.push(`'${name}': 인물 ID ${p.person_id} 가 이 파일 안에서 겹쳐요.`);
    newIds.add(p.person_id);
    if (p.career_paths.length === 0) problems.push(`'${name}': 진로 경로 태그를 하나 이상 골라 주세요 (맞는 게 없으면 기타).`);
    if (p.career_paths.includes("etc") && p.path_detail.length === 0) problems.push(`'${name}': 경로가 기타면 상세 내용을 적어 주세요.`);
    if (p.career_fields.includes("etc") && p.field_detail.length === 0) problems.push(`'${name}': 분야가 기타면 상세 내용을 적어 주세요.`);
  }

  const unconfirmed = chunks.filter((c) => !c.confirmed).length;
  if (unconfirmed) problems.push(`아직 확인하지 않은 조각이 ${unconfirmed}개 있어요.`);
  for (const c of chunks) {
    if (!c.content.trim()) problems.push(`조각 ${c.key}: 내용이 비어 있어요.`);
    if (c.topics.length < 1 || c.topics.length > MAX_TOPICS) problems.push(`조각 ${c.key}: 주제 태그를 1~2개 골라 주세요.`);
    if (c.topics.includes("etc") && c.topic_detail.length === 0) problems.push(`조각 ${c.key}: 주제가 기타면 상세 내용을 적어 주세요.`);
  }
  return problems;
}

// 새 글이 그 인물의 기존 정보보다 최신인가 (→ '인물 정보 갱신'을 기본으로 켠다). 날짜를 모르면 켜지 않는다
export function isNewerThanPerson(sourceDate: string | null | undefined, person?: PersonOption): boolean {
  if (!sourceDate || !person) return false;
  return !person.as_of_date || sourceDate > person.as_of_date;
}

// txt 파일 읽기: UTF-8 이 아니면(윈도우 메모장의 ANSI 저장 등) EUC-KR 로 다시 읽는다. UTF-16(BOM 있음)도 읽는다.
export async function readTextFile(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return new TextDecoder("utf-16le").decode(bytes);
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return new TextDecoder("utf-16be").decode(bytes);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("euc-kr").decode(bytes);
  }
}

// 쉼표로 나눈 글 ↔ 목록
export const splitList = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
export const joinList = (list: string[]) => list.join(", ");

// 관리자 화면(/admin)에서 backend /admin/* 를 부르는 함수 + 응답 타입.
// 타입은 backend/app/admin/models.py 와 같은 모양이다. (한쪽을 바꾸면 다른 쪽도 같이 바꾼다)
//
// 로그인 흐름
// 1. 비밀번호 → POST /admin/login → token 을 받는다 (12시간 유효)
// 2. token 은 이 탭의 sessionStorage 에만 둔다. 탭을 닫으면 사라진다.
// 3. 이후 요청마다 "Authorization: Bearer <token>" 헤더를 붙인다.
// 4. 401 이 오면 token 을 지우고 로그인 화면으로 돌아간다 ("다시 로그인해 주세요.").
//
// 지켜야 할 것
// - 비밀번호는 코드나 NEXT_PUBLIC_ 환경변수에 넣지 않는다. 사람이 입력한 값을 login() 으로 보내기만 한다.
// - 학생 이름·메일 같은 개인정보가 담긴 응답은 console.log 로 찍지 않는다.
// - 진짜 보안은 backend 가 지킨다. 이 화면은 token 이 없으면 로그인 창을 보여줄 뿐이다.

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
// 로그인 화면의 '테스트 모드로 둘러보기' 버튼. 기본으로 보이고, NEXT_PUBLIC_ADMIN_DEMO=false 면 숨긴다.
export const ADMIN_DEMO_BUTTON = process.env.NEXT_PUBLIC_ADMIN_DEMO !== "false";

const TOKEN_KEY = "kkurolog-admin-token";
const EXPIRES_KEY = "kkurolog-admin-expires";
const AUTH_EVENT = "kkurolog-admin-auth"; // 같은 탭 안에서 로그인 상태가 바뀌었다고 알리는 신호

export const RELOGIN_MESSAGE = "다시 로그인해 주세요.";

// ---------------------------------------------------------------- 타입 (backend/app/admin/models.py)
export type InquiryItem = {
  id: string; // 문의번호. 예: q20261117-0001
  created_at: string; // 보낸 일시 (ISO)
  mentor_id: string;
  mentor_name: string | null; // 멘토가 지워졌으면 null
  student_name: string;
  student_email: string;
  title: string;
  body: string;
  replied: boolean;
  replied_at: string | null; // 첫 답장 시각
  reminded_at: string | null; // 리마인드 보낸 시각
};

export type Paged<T> = { total: number; page: number; page_size: number; items: T[] };

export type ReplyStatus = "forwarded" | "needs_review" | "failed";

export type ReplyItem = {
  message_id: string;
  inquiry_id: string | null;
  from_email: string;
  received_at: string;
  status: ReplyStatus;
  reason: string | null; // sender_mismatch, empty_body 등
  reply_text: string | null;
};

export type InquiryDetail = { item: InquiryItem; replies: ReplyItem[] };

export type ReviewItem = ReplyItem & {
  followup: boolean; // true = 첫 왕복(멘토 첫 답장) 이후 대화에서 생긴 메일. 본문을 저장하지 않아 reply_text 가 항상 null
  inquiry_title: string | null;
  student_name: string | null;
  mentor_id: string | null;
};

export type AdminMentor = {
  id: string;
  name: string;
  exit_year: number | null;
  career_paths: string[];
  path_summary: string;
  summary: string;
  tags: string[];
  topics: string[];
  consent: boolean; // 참여 동의 (false 면 학생 화면 어디에도 안 보임)
  available: boolean; // 지금 문의를 받는지
  email: string | null;
  person_id?: string | null; // 연결된 인터뷰 인물 (people.id). 연결하면 학생 화면에 그 인물의 최근 인터뷰 근황이 보인다
  status_short?: string | null; // 멘토에 직접 적은 근황 (15자 이내). 적혀 있으면 학생 화면에 이 값이 보인다 (비어 있으면 연결한 인물의 인터뷰 근황)
  created_at?: string | null; // 추가한 시각
  updated_at?: string | null; // 마지막으로 고친 시각 (목록의 기본 정렬)
};

export type MentorCreate = Omit<AdminMentor, "email"> & { email: string | null };
// 보낸 칸만 바뀐다. email 에 "" 나 null 을 보내면 메일 주소를 지운다. id 는 바꿀 수 없다.
export type MentorUpdate = Partial<Omit<AdminMentor, "id">>;

export type SettingItem = { key: string; value: string; description: string };

// ---------------------------------------------------------------- token 보관 (sessionStorage)
let lastLogoutReason: string | null = null; // 마지막으로 로그아웃된 이유 (만료·401)
// 테스트 모드: 이 탭의 메모리에만 있는 가짜 관리자 서버 (새로고침하면 사라진다). 있으면 모든 요청이 backend 대신 여기로 간다.
let demo: Promise<ReturnType<typeof import("./demo/adminDemo").createAdminDemo>> | null = null;

export function getAdminSession(): "demo" | "admin" | null {
  if (demo) return "demo";
  return getToken() ? "admin" : null;
}

// 지금 테스트 모드인지 (화면 문구를 테스트용으로 바꿀 때)
export function isAdminDemo(): boolean {
  return demo !== null;
}

export function startAdminDemo() {
  if (!ADMIN_DEMO_BUTTON || demo) return;
  demo = import("./demo/adminDemo").then(({ createAdminDemo }) => createAdminDemo());
  void demo.catch(() => {});
  window.dispatchEvent(new CustomEvent(AUTH_EVENT));
}

// 저장소를 못 쓰는 환경(사생활 보호 모드 등)에서도 화면이 깨지지 않게 try/catch 로 감싼다.
function read(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  const token = read(TOKEN_KEY);
  const expires = Number(read(EXPIRES_KEY));
  if (token && expires && Date.now() >= expires) return null; // 12시간이 지났으면 없는 것으로 본다
  return token;
}

// 저장된 token 이 있었는데 시간이 지나 만료됐는지 (로그인 화면에 '다시 로그인해 주세요.'를 보여줄지)
export function isSessionExpired(): boolean {
  if (typeof window === "undefined") return false;
  const expires = Number(read(EXPIRES_KEY));
  return Boolean(read(TOKEN_KEY) && expires && Date.now() >= expires);
}

function saveToken(token: string, expiresAt: string) {
  try {
    window.sessionStorage.setItem(TOKEN_KEY, token);
    const ms = Date.parse(expiresAt);
    if (ms) window.sessionStorage.setItem(EXPIRES_KEY, String(ms));
  } catch {
    // 저장을 못 하면 로그인 상태를 유지할 수 없다 (브라우저 설정 문제)
  }
  lastLogoutReason = null;
  window.dispatchEvent(new CustomEvent(AUTH_EVENT));
}

// 로그아웃·만료. reason 이 있으면 로그인 화면에 그 문구를 보여준다.
export function clearToken(reason?: string) {
  try {
    window.sessionStorage.removeItem(TOKEN_KEY);
    window.sessionStorage.removeItem(EXPIRES_KEY);
  } catch {
    // 무시
  }
  lastLogoutReason = reason ?? null;
  window.dispatchEvent(new CustomEvent(AUTH_EVENT));
}

// 로그인 화면에 보여줄 '왜 로그아웃됐는지' 문구 (직접 로그아웃했으면 null)
export function getLogoutReason(): string | null {
  return lastLogoutReason ?? (isSessionExpired() ? RELOGIN_MESSAGE : null);
}

// useSyncExternalStore 로 로그인 상태를 구독할 때 쓴다
export function subscribeAuth(callback: () => void) {
  window.addEventListener(AUTH_EVENT, callback);
  return () => window.removeEventListener(AUTH_EVENT, callback);
}

// ---------------------------------------------------------------- 요청
export class AdminApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// FastAPI 오류 응답에서 사람이 읽을 문구를 꺼낸다.
// detail 이 문자열이면 그대로(backend 가 한국어로 써 둠), 입력 검사 실패(배열)면 일반 문구.
async function errorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) return "입력한 내용을 다시 확인해 주세요.";
  } catch {
    // 본문이 JSON 이 아니면 아래 기본 문구
  }
  if (res.status >= 500) return "서버에 문제가 있어요. 잠시 후 다시 시도해 주세요.";
  return "요청을 처리하지 못했어요.";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (demo) {
    const local = await demo;
    return await local(path, init) as T;
  }
  const token = getToken();
  if (!token) {
    clearToken(RELOGIN_MESSAGE);
    throw new AdminApiError(401, RELOGIN_MESSAGE);
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...init.headers },
      cache: "no-store",
    });
  } catch {
    throw new AdminApiError(0, "서버에 연결하지 못했어요. backend 서버가 켜져 있는지 확인해 주세요.");
  }
  if (res.status === 401) {
    clearToken(RELOGIN_MESSAGE);
    throw new AdminApiError(401, RELOGIN_MESSAGE);
  }
  if (!res.ok) throw new AdminApiError(res.status, await errorMessage(res));
  if (res.status === 204) return undefined as T; // 지우기 등 본문이 없는 응답
  return (await res.json()) as T;
}

function query(params: Record<string, string | number | boolean | undefined>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

// ---------------------------------------------------------------- API
export async function login(password: string): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/admin/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
      cache: "no-store",
    });
  } catch {
    throw new AdminApiError(0, "서버에 연결하지 못했어요. backend 서버가 켜져 있는지 확인해 주세요.");
  }
  if (!res.ok) throw new AdminApiError(res.status, await errorMessage(res));
  const data = (await res.json()) as { token: string; expires_at: string };
  saveToken(data.token, data.expires_at);
}

export function logout() {
  if (demo) {
    demo = null;
    window.dispatchEvent(new CustomEvent(AUTH_EVENT));
    return;
  }
  clearToken();
}

export const PAGE_SIZE = 10; // 관리자 목록 한 쪽에 보일 줄 수 (PC 한 화면에 스크롤 없이 들어가게)

// replied: true=답장 받음, false=답장 전, undefined=전체
export function fetchInquiries(opts: { replied?: boolean; page?: number; pageSize?: number } = {}) {
  return request<Paged<InquiryItem>>(
    `/admin/inquiries${query({ replied: opts.replied, page: opts.page ?? 1, page_size: opts.pageSize ?? PAGE_SIZE })}`,
  );
}

export function fetchInquiry(id: string) {
  return request<InquiryDetail>(`/admin/inquiries/${encodeURIComponent(id)}`);
}

export function fetchReview(opts: { page?: number; pageSize?: number } = {}) {
  return request<Paged<ReviewItem>>(
    `/admin/replies/review${query({ page: opts.page ?? 1, page_size: opts.pageSize ?? PAGE_SIZE })}`,
  );
}

export function fetchAdminMentors() {
  return request<AdminMentor[]>("/admin/mentors");
}

export function createMentor(body: MentorCreate) {
  return request<AdminMentor>("/admin/mentors", { method: "POST", body: JSON.stringify(body) });
}

export function updateMentor(id: string, body: MentorUpdate) {
  return request<AdminMentor>(`/admin/mentors/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

// 문의 기록이 있는 멘토는 지울 수 없다 (409, '수정'에서 연락 가능을 끄도록 안내)
export function deleteMentor(id: string) {
  return request<void>(`/admin/mentors/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function fetchSettings() {
  return request<SettingItem[]>("/admin/settings");
}

export function updateSettings(values: Record<string, string>) {
  return request<SettingItem[]>("/admin/settings", { method: "PATCH", body: JSON.stringify({ values }) });
}

// ---------------------------------------------------------------- 인터뷰 넣기 (backend/app/ingest/models.py)
// scanning(AI 가 가릴 곳을 찾는 중) → cleaning(사람이 원문 확인 중)은 backend IMPORT_SCAN_STAGE=true 일 때만 거친다
export type ImportStatus = "scanning" | "cleaning" | "analyzing" | "review" | "published" | "failed";

export type ImportSummary = { people: number; chunks: number; confirmed: number; pii: number };

export type ImportItem = {
  id: string; // 예: imp-20261125-a1b2c3
  filename: string;
  status: ImportStatus;
  error: string | null;
  summary: ImportSummary | null;
  source_id: string | null; // 공개 후 sources.id
  created_at: string;
  updated_at: string;
  analyzed_at: string | null;
  published_at: string | null;
  usage?: UsageSummary | null; // AI·임베딩 사용량 합계와 어림 비용. 기록이 없으면 null
};

// 인터뷰 넣기 AI 사용량 (backend/app/ingest/usage.py). 비용은 backend 가격표로 계산한 어림값(달러)
export type UsageStep = "scan" | "analysis" | "embedding";

export type UsageLine = {
  step: UsageStep;
  model: string;
  input_tokens: number;
  output_tokens: number;
  at: string;
  cost_usd: number | null; // 가격표에 없는 모델이면 null
};

export type UsageSummary = {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number; // 가격표에 있는 모델만 더한 값
  unpriced_calls: number;
  prices_checked: string; // 가격표를 확인한 날
};

export type DraftSource = {
  title: string;
  source_type: "졸업생 인터뷰" | "졸업생 에세이";
  published_at: string | null; // YYYY-MM-DD
  visibility: "L1" | "L2" | "L3";
};

export type PersonRole = "alumni" | "interviewer" | "other";

export type DraftPerson = {
  ref: string; // 초안 안의 이름표 (S1, S2 …)
  label: string; // 원문에서 이 사람을 부르는 표시 (실명일 수 있다)
  role: PersonRole;
  link: "new" | "existing";
  person_id: string;
  nickname: string;
  real_name: string;
  path_summary: string;
  path_label: string; // 택한 길 (선배 카드 제목, 8~16자 명사구)
  // '있는 인물에 연결'일 때: 이 인터뷰 내용으로 인물 정보를 갱신한다 (택한 길·경로 한 줄은 바꾸고, 태그·상세·기관은 합친다. 별명·실명은 그대로)
  update_person?: boolean;
  status_at_interview: string; // 인터뷰 당시 근황 (선배 카드, 15자 이내). 이 글에서 이 사람의 값
  career_paths: string[];
  path_detail: string[];
  career_fields: string[];
  field_detail: string[];
  organizations: string[];
  ai_career_paths: string[];
  ai_career_fields: string[];
  confirmed: boolean;
};

export type DraftChunk = {
  key: string; // 초안 안의 이름표 (c01, c02 …)
  speaker: string; // DraftPerson.ref
  question: string;
  content: string;
  lines: number[]; // 원문 줄 번호 [시작, 끝]
  topics: string[];
  topic_detail: string[];
  ai_topics: string[];
  confirmed: boolean;
};

export type PiiFlag = {
  line: number;
  text: string;
  kind: "name" | "school" | "phone" | "email" | "address" | "other";
  by: "ai" | "rule";
};

// 올릴 때 자동으로 한 정리 기록 (backend/app/ingest/transcript.py 의 PrepReport). 서버가 채우고 화면은 보기만 한다
export type PrepFormat = "speaker_time" | "participant_time" | "time_only" | "plain";

export type PrepReport = {
  format: PrepFormat;
  turns: number; // 말 차례 수 (맞장구를 뺀 뒤)
  dropped_backchannels: number; // 뺀 맞장구("네", "음" …) 수
  removed_footer_lines: number; // 뺀 꼬리 줄(clovanote 주소 등) 수
  header: Record<string, string>; // 머리말에서 읽은 값 (date, nickname, speakers, visibility …)
  corrections: { line: number; before: string; after: string }[]; // 받아쓰기 교정 기록 (최대 300개)
  corrections_total: number;
  cleaned?: CleanStats | null; // 원문 확인을 끝냈으면 그 개수 (훑기 단계를 거치지 않은 파일은 없음)
};

// '원문 확인'에서 고른 처리를 원문에 적용한 개수 (transcript.py 의 CleanStats). 글자는 남지 않는다
export type CleanStats = { dropped_lines: number; masked: number; rewritten: number; kept: number };

export type ImportDraft = {
  source: DraftSource;
  people: DraftPerson[];
  chunks: DraftChunk[];
  pii: PiiFlag[];
  pii_checked: boolean;
  model: string;
  note: string | null;
  prep?: PrepReport | null; // 이 기능 전에 올린 파일에는 없다
};

export type ImportDetail = {
  item: ImportItem;
  raw_text: string;
  draft: ImportDraft | null;
  scan?: ScanState | null; // cleaning 상태일 때만
  usage?: UsageLine[]; // AI·임베딩을 부른 기록 (부를 때마다 한 줄)
};

// ---------------------------------------------------------------- 원문 확인 (backend/app/ingest/scan.py)
export type FindingKind = "pii" | "requested" | "consent_talk" | "trim" | "sensitive" | "conflict";
export type FindingAction = "drop" | "mask" | "rewrite" | "keep";
export type FindingPiiKind = "name" | "school" | "company" | "phone" | "email" | "address" | "other";

export type Finding = {
  id: string; // f001 … (사람이 더한 것은 화면이 붙인 이름, 20자 이하)
  kind: FindingKind;
  start: number; // 줄 번호 (1부터, 끝 포함)
  end: number;
  text: string; // pii 일 때 그 글자 (가리기가 바꿀 대상, 200자 이하)
  pii_kind: FindingPiiKind | null;
  reason: string; // 왜 찾았는지 (300자 이하)
  suggestion: FindingAction; // AI·규칙이 권하는 처리
  by: "ai" | "rule" | "admin";
  action: FindingAction | null; // 사람이 고른 처리 (null = 아직 안 고름)
  replacement: string; // mask: 바꿀 말(비우면 ○○) / rewrite: 고쳐 쓴 글
};

export type ScanState = { findings: Finding[]; header_ack: boolean; model: string; note: string | null };

export type ScanResult = {
  scan: ScanState;
  problems: string[]; // 확정하기 전에 남은 할 일 (비어 있어야 확정할 수 있다)
  cleaned_text: string; // 지금까지 고른 처리를 적용한 미리 보기
};

export const MAX_FINDINGS = 300;
export const DEFAULT_MASK = "○○";

export type PersonOption = {
  id: string;
  nickname: string;
  path_summary: string | null;
  career_paths: string[];
  career_fields: string[];
  path_label?: string | null; // 이미 정해진 택한 길
  as_of_date?: string | null; // 인물 정보 기준일 (YYYY-MM-DD). 새 글이 이보다 최신이면 갱신을 권한다
  path_detail?: string[];
  field_detail?: string[];
  organizations?: string[]; // 근황·택한 길에 넣으면 안 되는 이름 검사용 (화면에 보여 주지 않는다)
  exit_year?: number | null; // 엑시트 연도 (모르면 null)
  source_count?: number; // 연결된 글 수
  chunk_count?: number; // 공개된 조각 수 (멘토 추가 창에서 많은 순으로 보여 준다)
};

export type PublishResult = { source_id: string; people: number; chunks: number };

export const MAX_IMPORT_FILES = 20;
export const MAX_IMPORT_CHARS = 100_000;

// 올리기 화면에서 파일마다 입력한 머리말 값 (backend/app/ingest/upload_meta.py 의 UploadMeta). 서버가 머리말을 만들어 붙인다
export type UploadMeta = {
  title: string; // 글 제목. 화면은 파일 이름(.txt 뺀 것)을 기본값으로 채운다. 비우면 AI 제목·파일 이름 (예전과 같음)
  date: string | null; // YYYY-MM-DD
  date_unknown: boolean;
  nickname: string;
  visibility: "L1" | "L2" | "L3";
  mask_request: "yes" | "no" | "unknown";
  mask_note: string;
  memo: string;
};

export function uploadImports(files: { filename: string; text: string; meta?: UploadMeta }[]) {
  return request<ImportItem[]>("/admin/imports", { method: "POST", body: JSON.stringify({ files }) });
}

export function fetchImports(opts: { page?: number; pageSize?: number } = {}) {
  return request<Paged<ImportItem>>(`/admin/imports${query({ page: opts.page ?? 1, page_size: opts.pageSize ?? PAGE_SIZE })}`);
}

export function fetchImport(id: string) {
  return request<ImportDetail>(`/admin/imports/${encodeURIComponent(id)}`);
}

export function saveImportDraft(id: string, draft: ImportDraft) {
  return request<ImportDetail>(`/admin/imports/${encodeURIComponent(id)}/draft`, {
    method: "PUT",
    body: JSON.stringify(draft),
  });
}

export function reanalyzeImport(id: string) {
  return request<ImportItem>(`/admin/imports/${encodeURIComponent(id)}/analyze`, { method: "POST" });
}

// 수정: 공개한 글을 내리지 않고 고친 초안으로 바로 바꿔 공개한다 (임베딩을 다시 만든다 = 유료, 1센트 미만)
export function republishImport(id: string, draft: ImportDraft) {
  return request<PublishResult>(`/admin/imports/${encodeURIComponent(id)}/republish`, { method: "POST", body: JSON.stringify(draft) });
}

export function publishImport(id: string) {
  return request<PublishResult>(`/admin/imports/${encodeURIComponent(id)}/publish`, { method: "POST" });
}

// 공개 취소: 공개한 조각·글을 지우고 파일을 '검토 필요'로 되돌린다 (이미 학생에게 나간 답변은 되돌릴 수 없다)
export type UnpublishResult = { source_id: string; chunks: number; people: number; sources: number };

export function unpublishImport(id: string) {
  return request<UnpublishResult>(`/admin/imports/${encodeURIComponent(id)}/unpublish`, { method: "POST" });
}

export function deleteImport(id: string) {
  return request<void>(`/admin/imports/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function fetchScan(id: string) {
  return request<ScanResult>(`/admin/imports/${encodeURIComponent(id)}/scan`);
}

export function saveScan(id: string, body: { findings: Finding[]; header_ack: boolean }) {
  return request<ScanResult>(`/admin/imports/${encodeURIComponent(id)}/scan`, { method: "PUT", body: JSON.stringify(body) });
}

export function confirmScan(id: string) {
  return request<ImportItem>(`/admin/imports/${encodeURIComponent(id)}/scan/confirm`, { method: "POST" });
}

export function rerunScan(id: string) {
  return request<ImportItem>(`/admin/imports/${encodeURIComponent(id)}/scan/rerun`, { method: "POST" });
}

export function fetchImportPeople() {
  return request<PersonOption[]>("/admin/imports/people");
}

// 멘토 추가 창: 인터뷰 인물에서 미리 채울 값 (AI 없음)
export type MentorHints = {
  tags: string[]; // 주요 경험 태그 후보 (인물의 진로·분야 태그와 짧은 상세 값)
  topics: string[]; // 답변 가능 주제 후보 (그 인물 조각에 많이 붙은 주제 태그)
  status_short: string | null; // 가장 최근 인터뷰 근황 = 학생 화면 멘토 소개 줄
  status_year: number | null;
  chunk_count: number;
};

// 멘토 추가 창의 'AI로 초안 만들기' 결과 (저장되지 않는다. 창에서 확인하고 넣는다)
export type MentorDraftResult = {
  summary: string;
  topics: string[];
  warnings: string[];
  usage: { model: string; input_tokens: number; output_tokens: number; cost_usd: number | null } | null;
};

export function fetchMentorHints(personId: string) {
  return request<MentorHints>(`/admin/imports/people/${encodeURIComponent(personId)}/mentor-hints`);
}

// 유료: 누를 때마다 AI 를 한 번 부른다
export function createMentorDraft(personId: string) {
  return request<MentorDraftResult>(`/admin/imports/people/${encodeURIComponent(personId)}/mentor-draft`, { method: "POST" });
}

// ---------------------------------------------------------------- 화면 표시 도우미
// "2026.11.17 18:42" (한국 시간)
const dateFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const p = Object.fromEntries(dateFormat.formatToParts(date).map((x) => [x.type, x.value]));
  return `${p.year}.${p.month}.${p.day} ${p.hour}:${p.minute}`;
}

export const REPLY_STATUS_LABEL: Record<ReplyStatus, string> = {
  forwarded: "학생에게 전달함",
  needs_review: "확인 필요",
  failed: "전달 실패",
};

const REASON_LABEL: Record<string, string> = {
  sender_mismatch: "등록된 멘토 메일이 아닌 주소에서 옴",
  empty_body: "전달할 내용이 없음",
};

export function reasonLabel(reason: string | null): string {
  if (!reason) return "—";
  return REASON_LABEL[reason] ?? reason;
}

// ---------------------------------------------------------------- 학생 질문 (질문 기록 ask_logs, 보기 전용)
// 타입은 backend/app/admin/models.py 의 Question* 과 같은 모양이다.
// 이름 없이 저장된 기록이라 누가 물었는지는 어디에도 없다. 그래도 학생의 말이므로 console.log 로 찍지 않는다.
export type QuestionAnswerType = "answer" | "no_evidence" | "off_topic" | "safety";
export type QuestionRating = "up" | "down";

export type QuestionItem = {
  id: string;
  created_at: string; // 한국 시간 (ISO)
  question: string | null; // 민감 기록은 목록에서 null (상세를 열어야 보인다)
  is_follow_up: boolean; // 앞 질문에 이어지는 질문이었는지
  answer_type: QuestionAnswerType;
  route: string; // 어느 길로 끝났나 (search, fixed, emotional, crisis_regex …)
  fixed_reply: string | null; // 고정 문구로 답했으면 그 종류
  topic_indirect: boolean; // 주제를 직접 다룬 글이 없어 가까운 이야기로 답함
  temporary_error: boolean; // 일시 오류 안내가 나감
  no_more: boolean; // 이어지는 질문에 더 전할 이야기가 없었음
  sensitive: boolean; // 위기 안내 또는 감정을 받아 주는 답변이 나간 줄
  rating: QuestionRating | null;
  rating_reason: string | null;
  total_ms: number | null;
};

// 답변 모델에게 전달된 글 하나 (실명·원문 없이 글 번호와 별명만)
export type RetrievedPost = {
  source_id: string;
  nicknames: string[];
  score: number | null;
  tagged: boolean; // 질문이 찾는 길·분야 태그가 맞는 선배의 글인지
  used: boolean; // 답변에 실제로 쓰였는지
};

export type QuestionDetail = Omit<QuestionItem, "question"> & {
  question: string; // 상세에서는 민감 기록도 그대로 보인다
  standalone_question: string | null; // 이어지는 질문을 고쳐 쓴 것
  answer: string | null; // 모델이 쓴 답변 글 (고정 문구면 null)
  intent: string | null;
  about_aspect: string | null;
  question_type: string | null;
  answer_format: string | null;
  emotional_state: string | null;
  user_context: string | null; // 학생이 스스로 밝힌 상황 요약
  posts: RetrievedPost[];
  hits: number | null; // 검색에 걸린 조각 수
  tag_search: boolean;
  career_paths: string[]; // 질문에서 뽑힌 길 태그 (code)
  career_fields: string[];
  used_source_ids: string[];
  used_chunk_ids: string[];
  timings: Record<string, number>; // 단계별 ms: intent, retrieve, context, generate, total
  answer_model: string | null;
  intent_model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  settings: Record<string, string | number | boolean | null>;
  rated_at: string | null;
};

export type QuestionSummary = {
  days: number | null; // null = 전체 기간
  total: number; // 질문 수 (모든 종류)
  searched: number; // 선배 글을 찾은 질문 수 = 비율의 분모
  answered: number;
  no_evidence: number; // 일시 오류 제외
  temporary_error: number;
  topic_indirect: number;
  unanswered: number; // 답하지 못한 질문 수
  answered_rate: number | null; // 0~1. 분모가 0 이면 null
  no_evidence_rate: number | null;
  thumbs_up: number;
  thumbs_down: number;
  crisis: number;
  sensitive: number;
  median_ms: number | null; // 선배 이야기로 답한 질문의 응답 시간 중앙값
  input_tokens: number;
  output_tokens: number;
};

export type QuestionDays = 7 | 30 | null; // null = 전체 기간

export function fetchQuestions(
  opts: {
    days?: QuestionDays;
    answerType?: QuestionAnswerType | null;
    rating?: QuestionRating | null;
    unanswered?: boolean;
    includeSensitive?: boolean;
    page?: number;
    pageSize?: number;
  } = {},
) {
  return request<Paged<QuestionItem>>(
    `/admin/questions${query({
      days: opts.days ?? undefined,
      answer_type: opts.answerType ?? undefined,
      rating: opts.rating ?? undefined,
      unanswered: opts.unanswered || undefined,
      include_sensitive: opts.includeSensitive || undefined,
      page: opts.page ?? 1,
      page_size: opts.pageSize ?? PAGE_SIZE,
    })}`,
  );
}

export function fetchQuestion(id: string) {
  return request<QuestionDetail>(`/admin/questions/${encodeURIComponent(id)}`);
}

export function fetchQuestionSummary(days: QuestionDays) {
  return request<QuestionSummary>(`/admin/questions/summary${query({ days: days ?? undefined })}`);
}

export const ANSWER_TYPE_LABEL: Record<QuestionAnswerType, string> = {
  answer: "선배 이야기로 답함",
  no_evidence: "근거 부족",
  off_topic: "안내 문구",
  safety: "위기 안내",
};

// 고정 문구의 종류 (backend 가 글 대신 종류만 저장한다: app/rag/pipeline.py 의 trace.fixed_reply)
const FIXED_REPLY_LABEL: Record<string, string> = {
  safety: "위기 안내 (전체 문구)",
  safety_short: "위기 안내 (번호만 짧게)",
  T1: "감정 안내: 오래 힘든 마음 (T1, 상담 번호 포함)",
  T2: "감정 안내: 오늘의 감정 (T2)",
  T3: "감정 안내: 힘들지만 해 보겠다는 마음 (T3)",
  T5: "고민 상담도 해 주냐는 질문 (T5)",
  listen: "“편하게 적어 주세요” 안내",
  greeting: "인사에 꾸로록 소개",
  smalltalk: "잡담 안내",
  unclear: "되묻기 (막연한 고민)",
  mentor: "멘토 안내",
  mentor_pointed: "멘토 안내 (답변 속 선배를 가리킴)",
  off_topic: "진로와 무관한 질문 안내",
  no_evidence: "근거 부족 안내",
  no_more: "“여기까지예요” 안내 (이어지는 질문)",
  temporary_error: "일시 오류 안내",
};

const ABOUT_ASPECT_LABEL: Record<string, string> = {
  what: "무엇을 할 수 있는지",
  name: "이름의 뜻",
  why: "왜 만들었는지",
  story: "어떻게 시작됐는지",
  survey: "학생 설문",
  difference: "다른 AI와 다른 점",
  goal: "바라는 것",
  stage: "지금 어느 단계인지",
  who: "누가 만들었는지",
  data: "어떤 자료를 쓰는지",
  trust: "믿어도 되는지",
  privacy: "질문이 저장되는지",
  privacy_who: "누가 보는지",
};

// 답변 범위 밖 질문의 종류 (backend 가 "oos:theory" 처럼 저장한다: app/rag/intent.py 의 OosKind)
const OOS_KIND_LABEL: Record<string, string> = {
  theory: "이론·개념",
  social: "사회 현상·시사",
  realtime: "실시간·공식 정보",
  task: "과제 대행",
  other: "그 밖",
};

export function fixedReplyLabel(kind: string | null): string {
  if (!kind) return "—";
  if (kind.startsWith("about:")) return `꾸로록 소개: ${ABOUT_ASPECT_LABEL[kind.slice(6)] ?? kind.slice(6)}`;
  if (kind.startsWith("oos:")) return `답변 범위 밖 질문: ${OOS_KIND_LABEL[kind.slice(4)] ?? kind.slice(4)}`;
  return FIXED_REPLY_LABEL[kind] ?? kind;
}

// 걸린 시간 표시. 예: 17,800ms → "17.8초"
export function formatSeconds(ms: number | null | undefined): string {
  if (ms == null) return "—";
  return `${(ms / 1000).toFixed(1)}초`;
}

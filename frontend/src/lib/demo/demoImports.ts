import {
  AdminApiError, type ImportDetail, type ImportDraft, type ImportItem, type MentorDraftResult,
  type MentorHints, type PersonOption, type PrepReport, type ScanState, type UploadMeta,
} from "../adminApi";
import { importProblems } from "../importChecks";
import { daysAgo, SEED_PUBLISHED_ID, seedPublishedDraft } from "./fixtures";
import sample from "./sampleImport.json";
import { applyFindings, linesOf, scanProblems } from "./scanRules";

const SAMPLE_PATH = "/demo/sample-interview.txt";
const SCAN_ID = "imp-demo-cleaning";
const REVIEW_ID = "imp-demo-review";
type DemoUpload = { filename: string; text: string; meta?: UploadMeta };
type ScanInput = Pick<ScanState, "findings" | "header_ack">;

function itemFor(id: string, filename: string, status: ImportItem["status"], createdAt: string): ImportItem {
  return {
    id, filename, status, error: null, summary: null, source_id: null,
    created_at: createdAt, updated_at: createdAt, analyzed_at: null, published_at: null,
  };
}

function samplePrep(meta?: UploadMeta): PrepReport {
  const prep: PrepReport = structuredClone(sample.prep) as PrepReport;
  if (meta) {
    prep.header = {
      ...prep.header, title: meta.title, date: meta.date ?? "", nickname: meta.nickname,
      visibility: meta.visibility, mask_request: meta.mask_request === "yes" ? meta.mask_note || "있음" : meta.mask_request === "no" ? "없음" : "모름",
    };
  }
  return prep;
}

function sampleEntry(id: string, filename: string, createdAt: string, prep = samplePrep()): ImportDetail {
  const headers = { 제목: prep.header.title, 인터뷰날짜: prep.header.date || "모름", 별명: prep.header.nickname,
    공개등급: prep.header.visibility, 가려달라는요청: prep.header.mask_request };
  const rawText = sample.raw_text.replace(/^---\n[\s\S]*?\n---/, () =>
    ["---", ...Object.entries(headers).map(([key, value]) => `${key}: ${value.replace(/\s*\r?\n\s*/g, " ")}`), "---"].join("\n"));
  return {
    item: itemFor(id, filename, "cleaning", createdAt),
    raw_text: rawText,
    draft: null,
    scan: { ...structuredClone(sample.scan) as ScanState, model: "demo", note: "미리 준비한 테스트용 탐지 결과입니다." },
  };
}

function summarize(entry: ImportDetail) {
  const draft = entry.draft;
  entry.item.summary = draft ? {
    people: draft.people.filter((p) => p.role === "alumni").length,
    chunks: draft.chunks.length,
    confirmed: draft.chunks.filter((c) => c.confirmed).length,
    pii: draft.pii.length,
  } : null;
  entry.item.updated_at = new Date().toISOString();
}

function sampleDraft(rawText: string, prep: PrepReport): ImportDraft {
  const draft = structuredClone(sample.draft) as ImportDraft;
  draft.source = {
    ...draft.source, title: prep.header.title, published_at: prep.header.date || null,
    visibility: prep.header.visibility as ImportDraft["source"]["visibility"],
  };
  const alumni = draft.people.find((person) => person.role === "alumni");
  if (alumni) alumni.nickname = prep.header.nickname;
  draft.prep = prep;
  draft.model = "demo";
  draft.note = "미리 준비한 테스트 결과입니다. 원문 처리로 바뀐 구간은 예시 조각에서 빠질 수 있어요.";
  const original = linesOf(sample.cleaned_text);
  const cleaned = linesOf(rawText);
  const locate = (span: string[]) => cleaned.findIndex((_, start) => span.every((line, offset) => cleaned[start + offset] === line));
  draft.chunks = draft.chunks.flatMap((chunk) => {
    const [start, end] = chunk.lines;
    const answerLines = original.slice(start - 1, end);
    const at = answerLines.length ? locate(answerLines) : -1;
    if (at < 0) return [];
    const question = chunk.question && rawText.includes(chunk.question) ? chunk.question : "";
    return [{ ...chunk, question, lines: [at + 1, at + answerLines.length] }];
  });
  draft.pii = draft.pii.flatMap((flag) => {
    const at = locate([original[flag.line - 1]]);
    return at < 0 ? [] : [{ ...flag, line: at + 1 }];
  });
  return draft;
}

export function createDemoImports(people: PersonOption[]) {
  const preset = seedPublishedDraft();
  const published: ImportDetail = {
    item: {
      ...itemFor(SEED_PUBLISHED_ID, "모과 인터뷰.txt", "published", daysAgo(10)),
      analyzed_at: daysAgo(10), published_at: daysAgo(9), source_id: "up-demo-mogwa",
    },
    raw_text: preset.chunks.map((chunk) => `Q: ${chunk.question}\n\n모과: ${chunk.content}`).join("\n\n"),
    draft: preset,
  };
  const cleaning = sampleEntry(SCAN_ID, "도토리 인터뷰 — 원문 확인.txt", daysAgo(0, 11));
  const review = sampleEntry(REVIEW_ID, "도토리 인터뷰 — 검토.txt", daysAgo(1, 11));
  review.raw_text = sample.cleaned_text;
  review.draft = sampleDraft(review.raw_text, structuredClone(sample.draft.prep) as PrepReport);
  review.scan = null;
  review.item.status = "review";
  review.item.analyzed_at = review.item.created_at;
  summarize(published);
  summarize(review);
  const entries = new Map([cleaning, review, published].map((entry) => [entry.item.id, entry]));
  const prepById = new Map([[SCAN_ID, samplePrep()]]);
  const mentorPreview = new Map<string, { hints: MentorHints; draft: MentorDraftResult }>();

  function scanResult(entry: ImportDetail, prep: PrepReport, scan: ScanState) {
    const lines = linesOf(entry.raw_text);
    const cleaned = applyFindings(lines, scan.findings, prep.format !== "plain");
    return { scan, cleaned, problems: scanProblems(lines, scan.findings, scan.header_ack, prep.header) };
  }

  function publish(entry: ImportDetail, draft: ImportDraft) {
    const problems = importProblems(draft, new Set(people.map((person) => person.id)), people);
    if (problems.length) throw new AdminApiError(422, problems[0]);
    const sourceId = entry.item.source_id ?? `up-${entry.item.id}`;
    const alumni = draft.people.filter((p) => p.role === "alumni");
    for (const person of alumni) {
      const id = person.person_id;
      if (people.some((existing) => existing.id === id)) continue;
      people.push({
        id, nickname: person.nickname, path_summary: person.path_summary, path_label: person.path_label,
        career_paths: person.career_paths, career_fields: person.career_fields, path_detail: person.path_detail,
        field_detail: person.field_detail, organizations: person.organizations, as_of_date: draft.source.published_at,
        source_count: 1, chunk_count: draft.chunks.filter((chunk) => chunk.speaker === person.ref).length,
      });
      if (entry.item.id !== SEED_PUBLISHED_ID && sample.mentor) {
        mentorPreview.set(id, { hints: sample.mentor.hints, draft: { ...sample.mentor.draft, usage: null } });
      }
      person.link = "existing";
    }
    entry.draft = draft;
    entry.item.status = "published";
    entry.item.source_id = sourceId;
    entry.item.published_at = new Date().toISOString();
    summarize(entry);
    return { source_id: sourceId, people: alumni.length, chunks: draft.chunks.length };
  }

  return {
    list: () => [...entries.values()].map(({ item }) => item).reverse().sort((a, b) => b.created_at.localeCompare(a.created_at)),
    getMentorPreview: (id: string) => mentorPreview.get(id),
    async upload(files: DemoUpload[]) {
      const response = await fetch(SAMPLE_PATH);
      if (!response.ok) throw new AdminApiError(500, "예시 인터뷰 파일을 불러오지 못했어요.");
      const original = linesOf(await response.text()).join("\n");
      if (files.some((file) => linesOf(file.text).join("\n") !== original)) {
        throw new AdminApiError(422, "테스트 모드에서는 이 화면에서 내려받은 예시 인터뷰만 올릴 수 있어요.");
      }
      return files.map((file) => {
        const id = `imp-demo-${crypto.randomUUID()}`;
        const prep = samplePrep(file.meta);
        const entry = sampleEntry(id, file.filename, new Date().toISOString(), prep);
        prepById.set(id, prep);
        entries.set(id, entry);
        return entry.item;
      });
    },
    handle(id: string, action: string, method: string, body: () => unknown) {
      const entry = entries.get(id);
      if (!entry) throw new AdminApiError(404, "테스트 파일을 찾을 수 없어요.");
      const { item } = entry;
      if (!action && method === "GET") return entry;
      if (!action && method === "DELETE") {
        entries.delete(id);
        prepById.delete(id);
        return;
      }
      const prep = prepById.get(id);
      if (entry.scan && prep && item.status === "cleaning") {
        if (action === "scan" && (method === "GET" || method === "PUT")) {
          if (method === "PUT") entry.scan = { ...entry.scan, ...body() as ScanInput };
          const { scan, cleaned, problems } = scanResult(entry, prep, entry.scan);
          return { scan, cleaned_text: cleaned.lines.join("\n"), problems };
        }
        if (action === "scan/rerun" && method === "POST") {
          entry.scan = sampleEntry(id, item.filename, item.created_at).scan;
          return item;
        }
        if (action === "scan/confirm" && method === "POST") {
          const { cleaned, problems } = scanResult(entry, prep, entry.scan);
          if (problems.length) throw new AdminApiError(422, problems[0]);
          entry.raw_text = cleaned.lines.join("\n");
          entry.draft = sampleDraft(entry.raw_text, { ...prep, cleaned: cleaned.stats });
          entry.scan = null;
          item.status = "review";
          item.analyzed_at = new Date().toISOString();
          summarize(entry);
          return item;
        }
      }
      if (item.status === "review" && entry.draft) {
        if (action === "draft" && method === "PUT") {
          entry.draft = body() as ImportDraft;
          summarize(entry);
          return entry;
        }
        if (action === "analyze" && method === "POST") {
          entry.draft = entry.draft.prep ? sampleDraft(entry.raw_text, entry.draft.prep) : seedPublishedDraft();
          item.analyzed_at = new Date().toISOString();
          summarize(entry);
          return item;
        }
        if (action === "publish" && method === "POST") return publish(entry, entry.draft);
      }
      if (item.status === "published" && entry.draft && method === "POST") {
        if (action === "republish") return publish(entry, body() as ImportDraft);
        if (action === "unpublish") {
          const sourceId = item.source_id;
          item.status = "review";
          item.source_id = null;
          item.published_at = null;
          summarize(entry);
          return { source_id: sourceId, chunks: entry.draft.chunks.length, people: 0, sources: 1 };
        }
      }
      throw new AdminApiError(409, "현재 파일 상태에서 처리할 수 없는 동작이에요.");
    },
  };
}

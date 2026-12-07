import { AdminApiError, type MentorCreate, type MentorUpdate, type Paged, type QuestionDetail } from "../adminApi";
import { MAIL_DEFAULTS } from "@/components/admin/MailPreview";
import { daysAgo, seedInquiries, seedMentors, seedPeople, seedQuestions, seedReplies, seedReview, SEED_HINTS, SEED_MENTOR_DRAFTS } from "./fixtures";
import { createDemoImports } from "./demoImports";

function required<T>(value: T | undefined): T {
  if (value === undefined) throw new AdminApiError(404, "테스트 데이터를 찾을 수 없어요.");
  return value;
}

function unanswered(question: QuestionDetail) {
  return question.answer_type === "no_evidence" || question.topic_indirect || question.rating === "down" || question.temporary_error;
}

function questionSummary(questions: QuestionDetail[], days: number | null) {
  const count = (matches: (question: QuestionDetail) => boolean) => questions.filter(matches).length;
  const answered = count((q) => q.answer_type === "answer");
  const searched = answered + count((q) => q.answer_type === "no_evidence");
  const noEvidence = count((q) => q.answer_type === "no_evidence" && !q.temporary_error);
  const times = questions.flatMap((q) => q.answer_type === "answer" && q.total_ms !== null ? [q.total_ms] : []).sort((a, b) => a - b);
  const middle = Math.floor(times.length / 2);
  return {
    days, total: questions.length, searched, answered,
    no_evidence: noEvidence,
    temporary_error: count((q) => q.temporary_error),
    topic_indirect: count((q) => q.topic_indirect),
    unanswered: count(unanswered),
    answered_rate: searched ? answered / searched : null,
    no_evidence_rate: searched ? noEvidence / searched : null,
    thumbs_up: count((q) => q.rating === "up"),
    thumbs_down: count((q) => q.rating === "down"),
    crisis: count((q) => q.answer_type === "safety"),
    sensitive: count((q) => q.sensitive),
    median_ms: times.length ? (times[middle] + times[Math.floor((times.length - 1) / 2)]) / 2 : null,
    input_tokens: questions.reduce((total, q) => total + (q.input_tokens ?? 0), 0),
    output_tokens: questions.reduce((total, q) => total + (q.output_tokens ?? 0), 0),
  };
}

export function createAdminDemo() {
  const inquiries = seedInquiries();
  const replies = seedReplies(inquiries);
  const review = seedReview(inquiries);
  const mentors = seedMentors();
  const people = seedPeople();
  const questions = seedQuestions().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const imports = createDemoImports(people);
  const settings: Record<string, string> = {
    ...MAIL_DEFAULTS, reminderDays: "10", rateLimitMinutes: "10", rateLimitPerWindow: "3", rateLimitPerDay: "5",
  };

  async function dispatch(url: URL, init: RequestInit) {
    const [, , area, segment, action, subAction] = url.pathname.split("/").map(decodeURIComponent);
    const params = url.searchParams;
    const method = init.method ?? "GET";
    const body = () => JSON.parse(String(init.body));
    const paged = <T,>(items: T[]): Paged<T> => {
      const page = Number(params.get("page") ?? 1);
      const pageSize = Number(params.get("page_size") ?? 10);
      return { total: items.length, page, page_size: pageSize, items: items.slice((page - 1) * pageSize, page * pageSize) };
    };

    switch (area) {
      case "inquiries":
        if (segment) return {
          item: required(inquiries.find((inquiry) => inquiry.id === segment)),
          replies: [...replies, ...review].filter((reply) => reply.inquiry_id === segment),
        };
        return paged(inquiries.filter((q) => !params.has("replied") || String(q.replied) === params.get("replied")));
      case "replies":
        if (segment === "review" && method === "GET") return paged(review);
        break;
      case "mentors": {
        if (method === "GET" && !segment) return mentors;
        if (method === "POST" && !segment) {
          const values: MentorCreate = body();
          if (mentors.some((mentor) => mentor.id === values.id)) throw new AdminApiError(409, "이미 같은 ID의 멘토가 있어요.");
          const now = new Date().toISOString();
          const mentor = { ...values, email: values.email ?? "", created_at: now, updated_at: now };
          mentors.push(mentor);
          return mentor;
        }
        const index = mentors.findIndex((mentor) => mentor.id === segment);
        const mentor = required(mentors[index]);
        if (method === "PATCH") {
          const values: MentorUpdate = body();
          mentors[index] = { ...mentor, ...values, updated_at: new Date().toISOString() };
          return mentors[index];
        }
        if (method === "DELETE") {
          if (inquiries.some((q) => q.mentor_id === mentor.id)) throw new AdminApiError(409, "문의 기록이 있는 멘토는 지울 수 없어요.");
          mentors.splice(index, 1);
          return;
        }
        break;
      }
      case "settings":
        if (method === "PATCH") {
          const { values }: { values: Record<string, string> } = body();
          for (const key of Object.keys(settings)) if (Object.hasOwn(values, key)) settings[key] = values[key];
        }
        if (method === "GET" || method === "PATCH") return Object.entries(settings).map(([key, value]) => ({ key, value, description: "" }));
        break;
      case "questions": {
        const days = Number(params.get("days")) || null;
        const recent = days ? questions.filter((q) => q.created_at >= daysAgo(days, 0)) : questions;
        if (segment === "summary") return questionSummary(recent, days);
        if (segment) return required(questions.find((q) => q.id === segment));
        const type = params.get("answer_type");
        const rating = params.get("rating");
        return paged(recent
          .filter((q) => (!type || q.answer_type === type) && (!rating || q.rating === rating)
            && (params.get("include_sensitive") === "true" || !q.sensitive)
            && (params.get("unanswered") !== "true" || unanswered(q)))
          .map((q) => ({ ...q, question: q.sensitive ? null : q.question })));
      }
      case "imports":
        if (segment === "people") {
          if (!action) return people;
          const person = required(people.find((p) => p.id === action));
          const preview = imports.getMentorPreview(person.id);
          if (subAction === "mentor-hints") {
            const hints = preview?.hints ?? SEED_HINTS[person.id];
            return hints ?? {
              tags: [...(person.path_detail ?? []), ...(person.field_detail ?? [])], topics: [], status_short: null,
              status_year: null, chunk_count: person.chunk_count ?? 0,
            };
          }
          if (subAction === "mentor-draft" && method === "POST") return preview?.draft ?? SEED_MENTOR_DRAFTS[person.id] ?? {
            summary: person.path_summary, topics: [], warnings: [], usage: null,
          };
          break;
        }
        if (!segment && method === "GET") return paged(imports.list());
        if (!segment && method === "POST") return imports.upload(body().files);
        if (segment) return imports.handle(segment, [action, subAction].filter(Boolean).join("/"), method, body);
        break;
    }
    throw new AdminApiError(404, "테스트 모드에서 제공하지 않는 기능이에요.");
  }

  return async (path: string, init: RequestInit) => {
    const url = new URL(path, "https://demo.invalid");
    if (!url.pathname.startsWith("/admin/")) throw new AdminApiError(404, "테스트 모드에서 제공하지 않는 기능이에요.");
    return structuredClone(await dispatch(url, init));
  };
}

// 체험 화면에 처음 들어 있는 데이터. **전부 지어낸 것이다.**
// 이 파일은 누구나 볼 수 있는 코드에 들어간다. 실제 사람의 이름·메일·인터뷰 내용·학생 질문을 한 글자도 넣지 않는다.
import type {
  AdminMentor,
  ImportDraft,
  InquiryItem,
  MentorDraftResult,
  MentorHints,
  PersonOption,
  QuestionDetail,
  ReplyItem,
  ReviewItem,
} from "../adminApi";

const DAY = 24 * 60 * 60 * 1000;

// 들어온 시각을 기준으로 "며칠 전"을 만든다 (기간 필터가 언제 들어와도 비슷하게 보이게)
export function daysAgo(days: number, hour = 14, minute = 0): string {
  const date = new Date(Date.now() - days * DAY);
  date.setHours(hour, minute, 0, 0);
  return date.toISOString();
}

// ---------------------------------------------------------------- 인물 (인터뷰에서 나온 사람)
export function seedPeople(): PersonOption[] {
  return [
    {
      id: "p-mogwa",
      nickname: "모과",
      path_summary: "엑시트 → 디자인 스튜디오 인턴 → 프리랜서 디자이너",
      career_paths: ["internship", "freelance"],
      career_fields: ["design_art"],
      path_label: "인턴에서 프리랜서로",
      as_of_date: "2026-10-12",
      path_detail: [],
      field_detail: ["브랜드 디자인"],
      organizations: [],
      exit_year: 2020,
      source_count: 1,
      chunk_count: 2,
    },
    {
      id: "p-hodu",
      nickname: "호두",
      path_summary: "엑시트 → 국내 대학 컴퓨터 전공 → 스타트업 개발자",
      career_paths: ["domestic_university", "employment"],
      career_fields: ["dev_it"],
      path_label: "대학을 거쳐 개발자로",
      as_of_date: "2026-09-03",
      path_detail: [],
      field_detail: ["백엔드 개발"],
      organizations: [],
      exit_year: 2019,
      source_count: 2,
      chunk_count: 14,
    },
    {
      id: "p-jadu",
      nickname: "자두",
      path_summary: "엑시트 → 갭이어 1년 → 해외 대학 사회학 전공",
      career_paths: ["gap_year", "overseas_university"],
      career_fields: ["humanities_social"],
      path_label: "쉬어 간 뒤 해외 대학",
      as_of_date: "2026-08-21",
      path_detail: ["워킹홀리데이"],
      field_detail: [],
      organizations: [],
      exit_year: null,
      source_count: 1,
      chunk_count: 9,
    },
  ];
}

// 멘토 추가 창이 미리 채우는 값 (AI 없음)
export const SEED_HINTS: Record<string, MentorHints> = {
  "p-mogwa": { tags: ["인턴십", "프리랜서", "디자인·예술", "브랜드 디자인"], topics: ["선택 이유", "조언"], status_short: "프리랜서 디자이너", status_year: 2026, chunk_count: 2 },
  "p-hodu": { tags: ["국내 대학", "취업", "개발·IT", "백엔드 개발"], topics: ["선택 이유", "도움된 것", "거캠 경험", "조언"], status_short: "스타트업 개발자", status_year: 2026, chunk_count: 14 },
  "p-jadu": { tags: ["갭이어", "해외 대학", "인문·사회", "워킹홀리데이"], topics: ["고민", "전환점", "조언"], status_short: "해외 대학 재학", status_year: 2026, chunk_count: 9 },
};

// 멘토 추가 창의 'AI로 초안 만들기' 결과 (예시 인터뷰의 인물은 실제 AI 로 만든 값을 쓴다: sampleImport.json)
export const SEED_MENTOR_DRAFTS: Record<string, MentorDraftResult> = {
  "p-mogwa": {
    summary: "엑시트 뒤 인턴으로 일을 배우고 프리랜서 디자이너가 됐어요. 포트폴리오와 첫 일 구하기를 이야기할 수 있어요.",
    topics: ["포트폴리오 만들기", "인턴 경험", "프리랜서로 일하기"],
    warnings: [],
    usage: null,
  },
  "p-hodu": {
    summary: "대학에서 컴퓨터를 전공하고 스타트업 개발자로 일해요. 전공 선택과 취업 준비 과정을 들려줄 수 있어요.",
    topics: ["전공 선택", "개발 공부", "취업 준비", "거캠 프로젝트 경험"],
    warnings: [],
    usage: null,
  },
  "p-jadu": {
    summary: "1년을 쉬며 일해 본 뒤 해외 대학에 갔어요. 쉬는 동안의 고민과 유학 준비를 이야기할 수 있어요.",
    topics: ["갭이어", "유학 준비", "진로 고민"],
    warnings: [],
    usage: null,
  },
};

// ---------------------------------------------------------------- 멘토
export function seedMentors(): AdminMentor[] {
  const base = { consent: true, available: true, status_short: null };
  return [
    {
      ...base,
      id: "mt-hodu",
      name: "호두",
      exit_year: 2019,
      career_paths: ["대학", "취업"],
      path_summary: "엑시트 → 국내 대학 컴퓨터 전공 → 스타트업 개발자",
      summary: "대학에서 컴퓨터를 전공하고 스타트업 개발자로 일해요. 전공 선택과 취업 준비 과정을 들려줄 수 있어요.",
      tags: ["국내 대학", "취업", "개발·IT"],
      topics: ["전공 선택", "개발 공부", "취업 준비"],
      email: "hodu@example.com",
      person_id: "p-hodu",
      created_at: daysAgo(20),
      updated_at: daysAgo(2, 11),
    },
    {
      ...base,
      id: "mt-salgu",
      name: "살구",
      exit_year: 2021,
      career_paths: ["창업"],
      path_summary: "엑시트 → 친구들과 창업 → 2년 뒤 대학 진학",
      summary: "엑시트하고 바로 창업해 본 뒤 대학에 갔어요. 창업을 먼저 한 이유와 다시 공부를 고른 계기를 이야기할 수 있어요.",
      tags: ["창업", "국내 대학", "경영·사회혁신"],
      topics: ["창업 경험", "대학을 다시 고민한 계기"],
      status_short: "대학 경영학 전공",
      email: "salgu@example.com",
      person_id: null,
      created_at: daysAgo(34),
      updated_at: daysAgo(9, 16),
    },
    {
      ...base,
      id: "mt-yuja",
      name: "유자",
      exit_year: 2022,
      career_paths: ["대학"],
      path_summary: "엑시트 → 국내 대학 교육학 전공",
      summary: "교육학을 전공하며 대안교육 현장에서 봉사하고 있어요. 입시 준비와 전공 고르기를 이야기할 수 있어요.",
      tags: ["국내 대학", "교육"],
      topics: ["입시 준비", "전공 선택"],
      status_short: "대학 교육학 전공",
      available: false, // 쉬는 멘토 (학생 화면에는 보이지만 문의를 받지 않는다)
      email: "yuja@example.com",
      person_id: null,
      created_at: daysAgo(41),
      updated_at: daysAgo(15, 10),
    },
    {
      ...base,
      id: "mt-daechu",
      name: "대추",
      exit_year: 2020,
      career_paths: ["취업"],
      path_summary: "엑시트 → 사회적기업 취업",
      summary: "대학에 가지 않고 사회적기업에서 일하고 있어요. 바로 일을 시작한 경험을 이야기할 수 있어요.",
      tags: ["취업", "경영·사회혁신"],
      topics: ["바로 취업하기", "일하며 배우기"],
      status_short: "사회적기업 재직",
      consent: false, // 참여 동의를 끈 멘토 (학생 화면 어디에도 안 보인다)
      email: "daechu@example.com",
      person_id: null,
      created_at: daysAgo(50),
      updated_at: daysAgo(30, 9),
    },
  ];
}

// ---------------------------------------------------------------- 문의 (학생 → 멘토 메일)
export function seedInquiries(): InquiryItem[] {
  const make = (n: number, days: number, mentor: [string, string], student: [string, string], title: string, body: string, repliedDays: number | null, remindedDays: number | null = null): InquiryItem => ({
    id: `q${daysAgo(days).slice(0, 10).replace(/-/g, "")}-000${n}`,
    created_at: daysAgo(days, 15, 20),
    mentor_id: mentor[0],
    mentor_name: mentor[1],
    student_name: student[0],
    student_email: student[1],
    title,
    body,
    replied: repliedDays !== null,
    replied_at: repliedDays === null ? null : daysAgo(repliedDays, 21, 5),
    reminded_at: remindedDays === null ? null : daysAgo(remindedDays, 10, 30),
  });
  return [
    make(1, 1, ["mt-hodu", "호두"], ["김체험", "student1@example.com"], "개발 공부를 어떻게 시작하셨는지 궁금합니다",
      "안녕하세요, 거캠 재학생입니다. 개발자가 되고 싶은데 무엇부터 공부해야 할지 모르겠어요. 처음에 어떻게 시작하셨는지 여쭙고 싶습니다.", null),
    make(1, 3, ["mt-salgu", "살구"], ["이체험", "student2@example.com"], "창업을 먼저 하신 이유가 궁금해요",
      "안녕하세요. 저도 엑시트하고 바로 창업을 해 보고 싶은데 주변에서 대학부터 가라고 해서 고민입니다. 창업을 먼저 고르신 이유를 듣고 싶어요.", 2),
    make(1, 6, ["mt-hodu", "호두"], ["박체험", "student3@example.com"], "전공을 정할 때 무엇을 보셨나요",
      "컴퓨터 전공과 다른 전공 사이에서 고민하고 있습니다. 전공을 정하실 때 가장 중요하게 본 것이 무엇인지 궁금합니다.", 5),
    make(1, 12, ["mt-salgu", "살구"], ["최체험", "student4@example.com"], "대학을 다시 가기로 한 계기",
      "창업을 하다가 대학에 가기로 하신 계기가 궁금합니다. 후회는 없으셨나요?", null, 2),
    make(2, 12, ["mt-yuja", "유자"], ["정체험", "student5@example.com"], "교육학과 입시 준비",
      "교육학과에 가고 싶은데 대안학교 출신이라 준비 방법을 모르겠습니다. 어떻게 준비하셨는지 알려 주실 수 있나요?", 10),
    make(1, 18, ["mt-hodu", "호두"], ["강체험", "student6@example.com"], "거캠 프로젝트가 취업에 도움이 됐나요",
      "면접에서 거캠 프로젝트 경험을 어떻게 이야기하셨는지 궁금합니다.", 17),
  ];
}

export function seedReplies(inquiries: InquiryItem[]): ReplyItem[] {
  const text: Record<string, string> = {
    "창업을 먼저 하신 이유가 궁금해요": "안녕하세요. 저는 하고 싶은 일이 분명할 때 바로 해 보는 편이 낫다고 생각했어요. 다만 1년이라는 기한을 정해 두고 시작했습니다. 기한이 있으니 부모님과도 이야기가 쉬웠어요.",
    "전공을 정할 때 무엇을 보셨나요": "저는 밤을 새워도 덜 지치는 쪽을 골랐어요. 잘하는지는 그다음 문제였습니다. 방학 때 아무도 시키지 않았는데 한 일이 무엇인지 떠올려 보세요.",
    "교육학과 입시 준비": "저는 프로젝트 경험을 자기소개서에 구체적으로 썼어요. 시험 성적 대신 무엇을 했는지 설명할 수 있으면 약점이 아니었습니다.",
    "거캠 프로젝트가 취업에 도움이 됐나요": "네, 문제를 직접 정하고 끝까지 가 본 경험을 가장 많이 물어봤어요. 결과보다 과정을 설명하는 연습을 해 두세요.",
  };
  return inquiries
    .filter((q) => q.replied)
    .map((q, i) => ({
      message_id: `demo-reply-${i + 1}`,
      inquiry_id: q.id,
      from_email: `${q.mentor_id.replace("mt-", "")}@example.com`,
      received_at: q.replied_at ?? q.created_at,
      status: "forwarded" as const,
      reason: null,
      reply_text: text[q.title] ?? "답장 내용입니다.",
    }));
}

// 자동으로 전달하지 못한 답장 (문의 목록의 '확인 필요')
export function seedReview(inquiries: InquiryItem[]): ReviewItem[] {
  const target = inquiries[0];
  return [
    {
      message_id: "demo-review-1",
      inquiry_id: target.id,
      from_email: "hodu.personal@example.com",
      received_at: daysAgo(0, 9, 40),
      status: "needs_review",
      reason: "sender_mismatch",
      reply_text: "안녕하세요, 회사 메일이 아니라 개인 메일로 답장드립니다. 저는 처음에 작은 웹 페이지를 하나 끝까지 만들어 보는 것부터 했어요.",
      followup: false,
      inquiry_title: target.title,
      student_name: target.student_name,
      mentor_id: target.mentor_id,
    },
  ];
}

// ---------------------------------------------------------------- 학생 질문 (이름 없이 저장되는 기록)
type QuestionSeed = Partial<QuestionDetail> & Pick<QuestionDetail, "question" | "answer_type">;

const QUESTION_DEFAULTS: Omit<QuestionDetail, "id" | "created_at" | "question" | "answer_type"> = {
  is_follow_up: false,
  route: "search",
  fixed_reply: null,
  topic_indirect: false,
  temporary_error: false,
  no_more: false,
  sensitive: false,
  rating: null,
  rating_reason: null,
  total_ms: 17400,
  standalone_question: null,
  answer: null,
  intent: "experience",
  about_aspect: null,
  question_type: "experience",
  answer_format: "cards",
  emotional_state: "none",
  user_context: null,
  posts: [],
  hits: 12,
  tag_search: false,
  career_paths: [],
  career_fields: [],
  used_source_ids: [],
  used_chunk_ids: [],
  timings: { intent: 1900, retrieve: 700, context: 300, generate: 14500, total: 17400 },
  answer_model: "claude-fable-5-2",
  intent_model: "claude-haiku-5-5",
  input_tokens: 21000,
  output_tokens: 900,
  settings: { max_posts: 6 },
  rated_at: null,
};

const FIXED = { route: "fixed", answer: null, hits: null, posts: [], total_ms: 2100, timings: { intent: 2000, total: 2100 }, answer_model: null, input_tokens: 1800, output_tokens: 60 };

const QUESTION_SEEDS: [number, number, QuestionSeed][] = [
  [0, 10, {
    question: "대학 바로 안 가고 다른 길 먼저 간 선배 있어?", answer_type: "answer", rating: "up", tag_search: true, career_paths: ["gap_year", "freelance"],
    answer: "먼저 일해 본 뒤 대학에 간 선배의 이야기가 있어요. 자두는 1년을 쉬며 일해 본 뒤 유학을 정했고, 살구는 창업을 먼저 해 본 뒤 대학을 골랐어요.",
    posts: [{ source_id: "up-demo-jadu", nicknames: ["자두"], score: 0.71, tagged: true, used: true }, { source_id: "up-demo-hodu-1", nicknames: ["호두"], score: 0.52, tagged: false, used: false }],
    used_source_ids: ["up-demo-jadu"],
  }],
  [0, 11, {
    question: "그 선택 후회한 적은 없대?", answer_type: "answer", is_follow_up: true, standalone_question: "대학에 바로 가지 않은 선택을 후회한 적은 없는지",
    answer: "자두는 쉬는 동안 친구들과 비교하게 되는 점이 가장 힘들었다고 해요. 그래도 그 시간 덕분에 무엇을 공부하고 싶은지 알게 됐다고 이야기했어요.",
    posts: [{ source_id: "up-demo-jadu", nicknames: ["자두"], score: 0.66, tagged: true, used: true }], used_source_ids: ["up-demo-jadu"], total_ms: 15200,
  }],
  [1, 16, {
    question: "게임 회사 면접은 어떻게 준비했어?", answer_type: "no_evidence", fixed_reply: "no_evidence", answer: null, hits: 3, total_ms: 6100,
    posts: [{ source_id: "up-demo-hodu-2", nicknames: ["호두"], score: 0.31, tagged: false, used: false }], career_fields: ["dev_it"], tag_search: true,
  }],
  [1, 20, {
    question: "개발자 되려면 대학 꼭 가야 돼?", answer_type: "answer", rating: "down", rating_reason: "too_shallow", career_fields: ["dev_it"], tag_search: true,
    answer: "호두는 대학에서 함께 만들 사람을 만난 점이 가장 컸다고 했어요. 다만 꼭 가야 한다고 말하지는 않았어요.",
    posts: [{ source_id: "up-demo-hodu-1", nicknames: ["호두"], score: 0.74, tagged: true, used: true }], used_source_ids: ["up-demo-hodu-1"],
  }],
  [2, 13, { question: "안녕 넌 누구야?", answer_type: "off_topic", ...FIXED, fixed_reply: "greeting", intent: "greeting" }],
  [2, 15, {
    question: "디자인 포트폴리오는 언제부터 만들었대?", answer_type: "answer", rating: "up", career_fields: ["design_art"], tag_search: true,
    answer: "모과는 인턴을 하면서 실제로 한 작업을 하나씩 모았다고 해요. 거캠 프로젝트 결과물도 처음에는 그대로 넣었다고 했어요.",
    posts: [{ source_id: "up-demo-mogwa", nicknames: ["모과"], score: 0.69, tagged: true, used: true }], used_source_ids: ["up-demo-mogwa"],
  }],
  [3, 19, {
    question: "간호사가 된 선배 이야기 있어?", answer_type: "answer", topic_indirect: true, hits: 7,
    answer: "간호사가 된 선배의 이야기는 아직 없어요. 대신 전공을 정할 때 무엇을 봤는지 이야기한 선배가 있어요.",
    posts: [{ source_id: "up-demo-hodu-1", nicknames: ["호두"], score: 0.41, tagged: false, used: true }], used_source_ids: ["up-demo-hodu-1"],
  }],
  [4, 22, { question: "요즘 아무것도 하기 싫고 계속 우울해", answer_type: "off_topic", ...FIXED, fixed_reply: "T1", sensitive: true, emotional_state: "T1", intent: "emotional", route: "emotional" }],
  [5, 14, { question: "내일 급식 뭐야?", answer_type: "off_topic", ...FIXED, fixed_reply: "oos:realtime", intent: "out_of_scope" }],
  [6, 17, {
    question: "창업하다가 대학 간 선배는 왜 그랬대?", answer_type: "no_evidence", temporary_error: true, fixed_reply: "temporary_error", answer: null, hits: null, total_ms: 30400,
    timings: { intent: 1800, retrieve: 600, total: 30400 },
  }],
  [9, 12, {
    question: "유학 준비 비용은 얼마나 들었대?", answer_type: "no_evidence", fixed_reply: "no_evidence", answer: null, hits: 4, total_ms: 5800, career_paths: ["overseas_university"], tag_search: true,
    posts: [{ source_id: "up-demo-jadu", nicknames: ["자두"], score: 0.36, tagged: true, used: false }],
  }],
  [12, 18, {
    question: "거캠에서 한 프로젝트가 나중에 도움이 됐어?", answer_type: "answer", rating: "up",
    answer: "호두는 문제를 직접 정하고 끝까지 가 본 경험을 면접에서 가장 많이 이야기했다고 해요. 모과도 발표를 많이 해 본 것이 일할 때 도움이 됐다고 했어요.",
    posts: [{ source_id: "up-demo-hodu-2", nicknames: ["호두"], score: 0.77, tagged: false, used: true }, { source_id: "up-demo-mogwa", nicknames: ["모과"], score: 0.63, tagged: false, used: true }],
    used_source_ids: ["up-demo-hodu-2", "up-demo-mogwa"],
  }],
  [20, 21, { question: "멘토한테 연락하려면 어떻게 해?", answer_type: "off_topic", ...FIXED, fixed_reply: "mentor", route: "mentor", intent: "mentor" }],
  [26, 15, {
    question: "쉬는 동안 뭐 하면서 지냈대?", answer_type: "answer", career_paths: ["gap_year"], tag_search: true,
    answer: "자두는 낮에는 일하고 저녁에는 가고 싶은 학교를 알아봤다고 해요. 기한을 1년으로 정해 둔 점이 도움이 됐다고 했어요.",
    posts: [{ source_id: "up-demo-jadu", nicknames: ["자두"], score: 0.72, tagged: true, used: true }], used_source_ids: ["up-demo-jadu"],
  }],
];

export function seedQuestions(): QuestionDetail[] {
  return QUESTION_SEEDS.map(([days, hour, seed], i) => {
    const created = daysAgo(days, hour, (i * 7) % 60);
    return {
      ...QUESTION_DEFAULTS,
      ...seed,
      id: `00000000-0000-4000-8000-${String(i + 1).padStart(12, "0")}`,
      created_at: created,
      rated_at: seed.rating ? created : null,
    };
  });
}

// ---------------------------------------------------------------- 인터뷰 넣기: 처음부터 '공개됨'으로 들어 있는 글 하나
export const SEED_PUBLISHED_ID = "imp-20261012-a0a0a0";

export function seedPublishedDraft(): ImportDraft {
  return {
    source: { title: "모과 인터뷰", source_type: "졸업생 인터뷰", published_at: "2026-10-12", visibility: "L2" },
    people: [
      {
        ref: "S1", label: "Q", role: "interviewer", link: "new", person_id: "", nickname: "", real_name: "", path_summary: "", path_label: "",
        status_at_interview: "", career_paths: [], path_detail: [], career_fields: [], field_detail: [], organizations: [],
        ai_career_paths: [], ai_career_fields: [], confirmed: true,
      },
      {
        ref: "S2", label: "모과", role: "alumni", link: "existing", person_id: "p-mogwa", nickname: "모과", real_name: "",
        path_summary: "엑시트 → 디자인 스튜디오 인턴 → 프리랜서 디자이너", path_label: "인턴에서 프리랜서로", status_at_interview: "프리랜서 디자이너",
        career_paths: ["internship", "freelance"], path_detail: [], career_fields: ["design_art"], field_detail: ["브랜드 디자인"], organizations: [],
        ai_career_paths: ["internship", "freelance"], ai_career_fields: ["design_art"], confirmed: true,
      },
    ],
    chunks: [
      {
        key: "c01", speaker: "S2", question: "엑시트하고 바로 인턴을 시작한 이유가 있나요?",
        content: "대학에서 배우기 전에 이 일이 저와 맞는지부터 알고 싶었어요. 석 달만 해 보고 아니면 그만두자는 마음으로 지원했는데, 생각보다 재미있어서 1년을 다녔어요.",
        lines: [3, 4], topics: ["choice_reason"], topic_detail: [], ai_topics: ["choice_reason"], confirmed: true,
      },
      {
        key: "c02", speaker: "S2", question: "재학생에게 해 주고 싶은 말이 있다면요?",
        content: "포트폴리오는 잘한 것만 넣지 말고, 왜 그렇게 만들었는지를 같이 적어 두세요. 일을 맡기는 사람은 결과보다 생각하는 방식을 봐요.",
        lines: [7, 8], topics: ["advice"], topic_detail: [], ai_topics: ["advice"], confirmed: true,
      },
    ],
    pii: [],
    pii_checked: true,
    model: "claude-sonnet-5-5",
    note: null,
    prep: null,
  };
}

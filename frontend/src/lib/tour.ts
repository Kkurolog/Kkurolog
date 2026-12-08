// 온보딩 투어의 단계 표와 저장 키. 화면은 components/OnboardingTour.tsx 가 그린다.
// 계획: docs/proposals/onboarding-tour-plan.md (기준 시연: docs/proposals/tour-live-demo.js)
//
// 단계마다 비출 곳은 화면 코드의 data-tour 속성으로 찾는다 (선택자·문구를 화면 코드에 흩어 두지 않는다).
// 같은 이름이 두 개 있으면(PC 레일·휴대폰 막대) 화면에 보이는 것만 쓴다.

export const TOUR_DONE_KEY = "kkurolog-tour-done"; // 건너뛰기·시작하기를 누르면 TOUR_VERSION 을 남긴다 (localStorage)
export const TOUR_VERSION = "v1"; // 투어 내용이 크게 바뀌면 v2 로 올려 다시 보여 준다
export const TOUR_SESSION_KEY = "kkurolog-tour-session"; // 투어 중인 단계 (sessionStorage: 같은 탭 새로고침만 이어 한다)
export const TOUR_START_EVENT = "kkurolog:tour-start"; // 다시 보기 (가이드 안 "투어 다시 보기"가 보낸다)
export const TOUR_DONE_EVENT = "kkurolog:tour-done"; // 투어가 끝났다 (가이드 말풍선이 이걸 기다린다)
// 투어가 사이드바를 열고 닫는 신호 (detail: { open: boolean }). NavBar 가 받는다.
// 열 때는 목록 자리에 예시 대화(TOUR_DEMO_TITLE) 하나만 보여 준다 (저장하지 않는다)
export const TOUR_SIDEBAR_EVENT = "kkurolog:tour-sidebar";
export const TOUR_DEMO_TITLE = "반가워요!";

export type TourPlace = "below" | "right" | "above" | "left";

// 비출 곳 하나. 여러 개를 union 으로 묶으면 그 둘레를 감싼 사각형 하나가 된다
export type TourTarget = {
  tour: string; // data-tour 이름
  firstRow?: boolean; // 그 안의 <li> 중 첫 줄만 (봉투 그리드)
};

export type TourHole = {
  targets: TourTarget[]; // 여러 개면 하나의 사각형으로 감싼다
  shape: "rect" | "circle";
  pad: number; // 둘레 여백 (px)
  radius?: number; // 사각형 모서리 둥글기 (px)
};

export type TourStep = {
  page: "/" | "/mentors";
  sidebar?: boolean; // 이 단계에서 사이드바를 열어 둔다 (예시 대화 하나와 함께)
  // false 면 이 단계로 들어오거나 나갈 때 스포트라이트(구멍·노란 테두리)가 미끄러지지 않고 새 자리에 바로 생긴다.
  // 화면 반대편으로 크게 옮겨 가 어색한 단계에 쓴다 (말풍선은 그대로 사라졌다 떠오른다)
  glide?: boolean;
  // 스포트라이트를 미끄러뜨리지 않는 넘김으로 이 단계에 들어올 때, 말풍선을 기본 기다림(NO_GLIDE_HOLD_MS)보다 이만큼(ms) 더 늦게 띄운다.
  // 음수면 그만큼 더 빨리 띄운다
  extraHoldMs?: number;
  // true 면 이 단계 동안 멘토 화면의 첫 봉투를 열어 둔다 (편지지가 올라와 '메일 보내기' 버튼이 보인다)
  openEnvelope?: boolean;
  holes: (mobile: boolean) => TourHole[];
  place: (mobile: boolean) => TourPlace; // 첫 구멍을 기준으로 말풍선을 둘 쪽 (안 들어가면 다른 쪽)
  title: string;
  body: (mobile: boolean) => string;
};

// 시작 화면(첫 인사). 메인 화면에서는 노란 꾸로록 위에 말풍선으로 뜬다 (꾸로록이 말을 거는 것처럼)
export const TOUR_WELCOME = {
  title: "꾸로록에 온 걸 환영해요!",
  body: ["꾸로록의 주요 기능을 하나씩 안내해 드릴게요.", "함께 살펴볼까요?"], // 한 줄씩
};
// 첫 인사 때 회색 막이 나타나는 시간. 처음 방문 인트로가 이어서 화면 요소를 같은 속도로 나타나게 한다 (FirstVisitIntro)
export const GREET_FADE_MS = 450;

export const TOUR_STEPS: TourStep[] = [
  {
    page: "/",
    holes: () => [
      { targets: [{ tour: "ask-form" }], shape: "rect", pad: 6, radius: 40 },
      { targets: [{ tour: "kkuro-dome" }], shape: "circle", pad: 2 },
    ],
    place: () => "below",
    title: "고민을 편하게 적어 보세요",
    body: () =>
      "진로, 진학, 선배들의 선택까지 무엇이든 괜찮아요. 선배 이야기로 답할 때는 어느 선배의 글인지 출처가 함께 붙어요. 노란 꾸로록을 누르면 질문을 추천해 드려요.",
  },
  {
    page: "/",
    // 사이드바를 펼쳐 비춘다 (예시 대화 "반가워요!" 하나와 함께).
    // PC·태블릿: 사이드바 전체를 위아래로 길게. 휴대폰: 사이드바가 화면을 거의 다 덮어 말풍선 자리가 없으므로 메뉴와 예시 대화 첫 줄만
    sidebar: true,
    glide: false, // 입력창 → 왼쪽 사이드바, 사이드바 → 멘토 분야 버튼으로 크게 옮겨 간다
    holes: (mobile) =>
      mobile
        ? [{ targets: [{ tour: "sidebar-menu" }, { tour: "sidebar-history", firstRow: true }], shape: "rect", pad: 8, radius: 16 }]
        : [{ targets: [{ tour: "sidebar" }], shape: "rect", pad: 0, radius: 0 }],
    place: (mobile) => (mobile ? "below" : "right"),
    title: "대화는 이렇게 관리해요",
    body: (mobile) =>
      mobile
        ? "새 채팅 버튼으로 다시 시작하고, ☰ 메뉴에서 지난 대화와 멘토 리스트를 볼 수 있어요. 대화 목록은 이 기기의 브라우저에만 남아요."
        : "새 채팅으로 주제를 바꿔 다시 시작할 수 있어요. 왼쪽을 펼치면 지난 대화가 보여요. 대화 목록은 지금 쓰는 이 기기의 브라우저에만 남고, 휴지통 버튼으로 지울 수 있어요.",
  },
  {
    page: "/mentors",
    holes: () => [
      {
        targets: [{ tour: "mentor-filters" }, { tour: "envelope-grid", firstRow: true }],
        shape: "rect",
        pad: 10,
        radius: 16,
      },
    ],
    place: () => "below",
    extraHoldMs: 350, // 멘토 화면이 뜬 뒤 봉투들을 먼저 볼 수 있게
    title: "선배를 직접 찾아볼 수도 있어요",
    body: () => "봉투마다 선배가 거쳐 온 길과 경험 태그가 담겨 있어요. 위의 분야 버튼으로 골라 볼 수도 있어요.",
  },
  {
    page: "/mentors",
    openEnvelope: true,
    holes: () => [{ targets: [{ tour: "first-envelope" }], shape: "rect", pad: 8, radius: 14 }],
    place: (mobile) => (mobile ? "below" : "right"),
    title: "궁금한 선배에게 메일을 보내요",
    body: () =>
      "봉투를 열면 메일 보내기 버튼이 있어요. 꾸로록이 선배에게 대신 전하고, 선배의 연락처는 공개되지 않아요. 답장은 적어 준 메일로 와요.",
  },
  {
    page: "/",
    holes: () => [{ targets: [{ tour: "guide-corner" }], shape: "rect", pad: 4, radius: 6 }],
    place: () => "above",
    glide: false, // 멘토 봉투 → 첫 화면 오른쪽 아래 귀퉁이로 화면을 바꾸며 크게 옮겨 간다
    extraHoldMs: -130, // 화면을 바꾸느라 이미 시간이 걸리므로 말풍선은 기다리지 않고 거의 바로 띄운다 (늦게 뜨면 멈춘 것처럼 보였다)
    title: "언제든 다시 볼 수 있어요",
    body: () => "종이 귀퉁이를 넘기면 사용 가이드를 볼 수 있어요. 이 안내도 거기서 다시 볼 수 있어요.",
  },
];

// 멘토 화면 단계(3·4단계)의 번호. 투어 중에는 멘토 화면이 예시 선배(lib/tourMentors.ts)를 바로 그리므로 기다릴 일이 없다.
// 그래도 봉투가 15초 안에 안 보이면(화면 코드를 못 받은 경우 등) 두 단계를 건너뛴다
export const MENTOR_STEPS = TOUR_STEPS.flatMap((s, i) => (s.page === "/mentors" ? [i] : []));
export const MENTOR_WAIT_MS = 15_000; // 멘토 화면의 봉투를 기다리는 최대 시간
export const SCREEN_WAIT_MS = 6_000; // 그 밖의 화면 요소를 기다리는 최대 시간
export const MENTOR_LOADING_TEXT = "선배 목록을 불러오고 있어요";

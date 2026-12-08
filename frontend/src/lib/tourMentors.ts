// 온보딩 투어가 멘토 화면을 설명할 때 보여 주는 예시 선배들 (지어낸 데이터. 실제 사람이 아니다).
// 투어 중에는 서버에서 받은 목록 대신 늘 이 예시를 그린다 (app/(student)/mentors/page.tsx).
// 까닭: 서버가 느리거나 연결이 안 되는 곳에서는 목록을 기다리느라 투어가 멘토 단계에서 멈췄다.
// 투어가 끝나면 예시는 사라지고 서버에서 받은 진짜 목록만 보인다. 예시 선배에게는 메일 창이 열리지 않는다.
// 이름은 채팅 답변의 "선배 A/B/C"처럼 누가 봐도 예시인 이름만 쓴다. 실명·실제 경력을 넣지 않는다.
import type { Mentor } from "./api";

export const TOUR_SAMPLE_MENTORS: Mentor[] = [
  {
    id: "tour-sample-1",
    name: "선배 A",
    exit_year: 2022,
    career_paths: ["대학 진학"],
    path_summary: "엑시트 후 국내 대학에 진학",
    status_short: "대학에서 교육학 공부 중",
    tags: ["대학 진학", "전공 선택"],
    topics: [],
    available: true,
  },
  {
    id: "tour-sample-2",
    name: "선배 B",
    exit_year: 2021,
    career_paths: ["창업"],
    path_summary: "엑시트 후 팀을 꾸려 창업",
    status_short: "작은 팀을 꾸려 창업",
    tags: ["창업", "팀 프로젝트"],
    topics: [],
    available: true,
  },
  {
    id: "tour-sample-3",
    name: "선배 C",
    exit_year: 2023,
    career_paths: ["개발"],
    path_summary: "엑시트 후 개발자로 일하는 중",
    status_short: "스타트업 개발자",
    tags: ["개발", "포트폴리오"],
    topics: [],
    available: true,
  },
  {
    id: "tour-sample-4",
    name: "선배 D",
    exit_year: 2020,
    career_paths: ["해외 대학"],
    path_summary: "엑시트 후 해외 대학에 진학",
    status_short: "해외 대학 재학 중",
    tags: ["해외 대학", "입시 준비"],
    topics: [],
    available: true,
  },
  {
    id: "tour-sample-5",
    name: "선배 E",
    exit_year: 2022,
    career_paths: ["디자인·예술"],
    path_summary: "엑시트 후 디자인 일을 시작",
    status_short: "프리랜서 디자이너",
    tags: ["디자인", "진로 고민"],
    topics: [],
    available: true,
  },
  {
    id: "tour-sample-6",
    name: "선배 F",
    exit_year: 2021,
    career_paths: ["취업"],
    path_summary: "엑시트 후 바로 취업",
    status_short: "회사에서 기획 일",
    tags: ["취업", "인턴십"],
    topics: [],
    available: true,
  },
];

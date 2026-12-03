// 멘토를 학생 화면에 한 줄로 소개하는 말.
// 짧은 경력(career_short, 예: "시각디자인 전공 · 스타트업 PM")이 있으면 그것, 아직 비어 있으면 긴 경로 요약(path_summary, "거캠 엑시트 → …").
// 멘토 찾아보기 편지봉투(MentorEnvelope)·채팅의 멘토 추천 카드(MentorCard)·연락하기 창 머리(ContactModal)가 모두 이 함수를 쓴다.
// 화면마다 따로 고르지 않는다 (같은 멘토가 화면마다 다르게 소개되지 않게).
// path_summary 는 지우지 않는다: backend 의 멘토 추천 점수·검색에 계속 쓰인다 (backend/app/services/mentors.py).
import type { Mentor } from "./api";

export function mentorCareerLine(mentor: Pick<Mentor, "career_short" | "path_summary">): string {
  return mentor.career_short?.trim() || mentor.path_summary;
}

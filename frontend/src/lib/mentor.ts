// 멘토를 학생 화면에 한 줄로 소개하는 말. 세 화면이 모두 이 파일을 쓴다:
// 멘토 찾아보기 편지봉투(MentorEnvelope)·채팅의 멘토 추천 카드(MentorCard)·연락하기 창 머리(ContactModal).
// - 근황(status_short, 12자 이내): 인터뷰 인물과 연결된 멘토는 그 인물의 가장 최근 인터뷰 근황(선배 카드와 같은 값),
//   연결이 없으면 멘토에 직접 적은 근황. backend 가 골라서 준다 (backend/app/services/mentors.py).
// - 근황이 없는 멘토만 긴 경로 요약(path_summary)을 보여 준다.
// - 인터뷰한 해(status_year)는 근황 글에 붙이지 않고 따로 보여 준다 (붙이면 한 줄이 넘쳐 잘린다).
//   인터뷰 당시의 말이라 "2026년 인터뷰"를 곁에 둔다 (지금 상태라고 단정하지 않게. 선배 카드의 'OOOO년 인터뷰' 배지와 같은 뜻).
// path_summary 는 지우지 않는다: backend 의 멘토 추천 점수·검색에 계속 쓰인다.
import type { Mentor } from "./api";

export function mentorStatusLine(mentor: Pick<Mentor, "status_short" | "path_summary">): string {
  return mentor.status_short?.trim() || mentor.path_summary;
}

// "2026년 인터뷰" (인터뷰 근황일 때만. 멘토에 직접 적은 근황·경로 요약이면 빈 글자)
export function mentorInterviewNote(mentor: Pick<Mentor, "status_short" | "status_year">): string {
  return mentor.status_short?.trim() && mentor.status_year ? `${mentor.status_year}년 인터뷰` : "";
}

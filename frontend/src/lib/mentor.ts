// 멘토를 학생 화면에 한 줄로 소개하는 말.
// 인터뷰 인물과 연결된 멘토는 '근황'(그 인물의 가장 최근 인터뷰 당시 근황 = 답변의 선배 카드와 같은 값)을 보여 준다.
// 인터뷰 당시의 말이라 "(2025년 인터뷰)"를 붙인다 (지금 상태라고 단정하지 않게. 선배 카드의 'OOOO년 인터뷰' 배지와 같은 뜻).
// 근황이 없는 멘토(연결 안 됨)는 지금처럼 긴 경로 요약(path_summary, "거캠 엑시트 → …")을 보여 준다.
// 멘토 찾아보기 편지봉투(MentorEnvelope)·채팅의 멘토 추천 카드(MentorCard)·연락하기 창 머리(ContactModal)가 모두 이 함수를 쓴다.
// path_summary 는 지우지 않는다: backend 의 멘토 추천 점수·검색에 계속 쓰인다 (backend/app/services/mentors.py).
import type { Mentor } from "./api";

export function mentorStatusLine(mentor: Pick<Mentor, "status_short" | "status_year" | "path_summary">): string {
  const status = mentor.status_short?.trim();
  if (!status) return mentor.path_summary;
  return mentor.status_year ? `${status} (${mentor.status_year}년 인터뷰)` : status;
}

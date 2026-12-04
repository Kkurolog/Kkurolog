// 멘토를 학생 화면에 한 줄로 소개하는 말. 세 화면이 모두 이 함수를 쓴다:
// 멘토 찾아보기 편지봉투(MentorEnvelope)·채팅의 멘토 추천 카드(MentorCard)·연락하기 창 머리(ContactModal).
// - 근황(status_short, 15자 이내): backend 가 골라서 준다 (backend/app/services/mentors.py).
//   멘토에 직접 적은 근황(관리자 멘토 수정 창)이 있으면 그 값, 없으면 연결한 인터뷰 인물의 가장 최근 인터뷰 근황.
// - 근황이 없는 멘토만 긴 경로 요약(path_summary)을 보여 준다.
// - 인터뷰한 해는 붙이지 않는다 (붙이면 한 줄이 넘쳐 잘린다. 편지봉투에는 엑시트 연도 줄이 따로 있다).
// path_summary 는 지우지 않는다: backend 의 멘토 추천 점수·검색에 계속 쓰인다.
import type { Mentor } from "./api";

export function mentorStatusLine(mentor: Pick<Mentor, "status_short" | "path_summary">): string {
  return mentor.status_short?.trim() || mentor.path_summary;
}

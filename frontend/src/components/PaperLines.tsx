// 노트 줄 바탕. 화면(창) 전체에 고정된 층으로 깔아서, 스크롤해도 글만 움직이고 줄은 그 자리에 있다.
// background-attachment: fixed 는 아이폰 사파리가 지원하지 않아서, 대신 position: fixed 층을 쓴다 (모든 브라우저에서 고정).
// -z-10: 모든 내용 뒤, body 의 크림색 바탕 위. 사이드바처럼 색 바탕이 있는 곳은 그 바탕이 줄을 가린다.
// 줄 모양은 globals.css 의 paper-lines (64px 마다 1px 줄).
export default function PaperLines() {
  return <div aria-hidden="true" className="paper-lines pointer-events-none fixed inset-0 -z-10" />;
}

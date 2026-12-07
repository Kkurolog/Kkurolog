// 선배 아바타 (C안). 파스텔 민무늬 원 안에 꾸로록 눈(senior-eyes.svg)을 꽉 차게 넣는다.
// 쓰는 곳: 채팅의 선배 이야기 머리(48px), 멘토 찾아보기에서 연 메일 쓰기 창 머리(56px).
// 바탕색은 순번(order, 1부터)대로 연노랑 → 민트 → 연보라를 돌려 쓴다. 사람 일러스트(avatar-0X.svg)는 쓰지 않는다.
// 바로 옆에 이름·제목이 있으니 화면 읽기 프로그램에는 읽히지 않게 한다 (alt="", aria-hidden).
import { SENIOR_EYES_SRC } from "@/lib/avatar";

const SENIOR_CIRCLE = ["bg-pastel-yellow", "bg-pastel-mint", "bg-pastel-purple"];

export default function SeniorAvatar({ order, size = "sm" }: { order: number; size?: "sm" | "md" }) {
  const circle = SENIOR_CIRCLE[(Math.max(1, order) - 1) % SENIOR_CIRCLE.length];
  const px = size === "md" ? 56 : 48;
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center overflow-hidden rounded-full ${size === "md" ? "size-14" : "size-12"} ${circle}`}
    >
      {/* 작은 SVG 파일이라 next/image 의 최적화가 필요 없다 → 일반 img 를 쓴다 */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={SENIOR_EYES_SRC} alt="" aria-hidden="true" width={px} height={px} className="size-full" />
    </span>
  );
}

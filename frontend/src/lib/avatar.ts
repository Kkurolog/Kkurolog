// 선배 아바타 번호 → 그림 주소.
// backend 가 'avatar-1'~'avatar-7' 를 보내면 public/avatars/avatar-01.svg ~ avatar-07.svg 를 쓴다.
// 번호는 backend(app/avatars.py)가 정한다. 같은 선배는 어느 화면에서든 같은 번호다.
// 그림 수를 바꾸면 여기 AVATAR_COUNT 와 backend/app/avatars.py 의 AVATAR_COUNT 를 같이 바꾼다.
const AVATAR_COUNT = 7;

// 모르는 값(비었거나 범위 밖)이면 null → 화면은 원래 자리 표시(순번·이름 첫 글자)를 보여준다.
export function avatarSrc(avatarId: string | null | undefined): string | null {
  const match = /^avatar-(\d+)$/.exec(avatarId ?? "");
  if (!match) return null;
  const n = Number(match[1]);
  if (n < 1 || n > AVATAR_COUNT) return null;
  return `/avatars/avatar-${String(n).padStart(2, "0")}.svg`;
}

// ── 아바타 얼굴 (디자인팀 확정안 C안) ────────────────────────────────
// 선배 아바타·멘토 카드 아바타는 사람 일러스트(avatar-0X.svg) 대신
// '파스텔 민무늬 원 + 꾸로록 얼굴'로 그린다. 그림 파일은 public/avatars 에 있다.
// (사람 일러스트 avatar-0X.svg 와 avatarSrc() 는 이제 학생 화면 어디에서도 쓰지 않는다. 되돌릴 때를 위해 남겨 두었다)

// 선배 아바타 안에 넣는 꾸로록 눈. 원 크기에 맞춰 늘려 쓴다 (viewBox 42×42).
// 답변 머리의 '빼꼼 꾸로록'(components/Kkuro.tsx)과는 다른 그림이다. 서로 바꿔 쓰지 않는다.
export const SENIOR_EYES_SRC = "/avatars/senior-eyes.svg";

// 멘토 아바타에 넣는 꾸라미 얼굴 7가지. 번호(1~7)로 고른다.
const KKURAMI_FACES = ["happy", "hands", "sparkle", "basic", "smile", "surprised", "curious"] as const;

// order: 1부터 센 카드 순번. 얼굴 수(7개)를 넘으면 처음 얼굴로 돌아간다.
export function kkuramiSrc(order: number): string {
  const face = KKURAMI_FACES[(Math.max(1, order) - 1) % KKURAMI_FACES.length];
  return `/avatars/kkurami-${face}.svg`;
}

// 멘토 한 명에게 늘 같은 얼굴을 주고 싶을 때 쓰는 순번 (메일 쓰기 창을 멘토 찾아보기에서 열었을 때).
// backend 가 준 avatar_id("avatar-3" → 3)를 쓰고, 없으면(demo 멘토) 멘토 id 글자로 1~7 사이 수를 만든다.
// 같은 멘토는 언제 열어도 같은 얼굴·같은 원 색이다.
export function mentorFaceOrder(mentor: { id: string; avatar_id?: string | null }): number {
  const match = /^avatar-(\d+)$/.exec(mentor.avatar_id ?? "");
  if (match) return Number(match[1]);
  let sum = 0;
  for (const ch of mentor.id) sum += ch.charCodeAt(0);
  return (sum % KKURAMI_FACES.length) + 1;
}

// 추천 카드 묶음(최대 3명)에 쓸 꾸라미 얼굴 번호를 고른다. 7가지 얼굴이 골고루 나오게 하려는 것이다.
// 멘토마다 정해진 얼굴(mentorFaceOrder)을 먼저 쓰고, 앞 카드와 겹치면 다음 번호의 안 쓴 얼굴로 넘어간다.
// 같은 멘토는 보통 같은 얼굴로 나오고, 한 화면의 카드끼리는 얼굴이 겹치지 않는다.
export function pickMentorFaces(mentors: { id: string; avatar_id?: string | null }[]): number[] {
  const used = new Set<number>();
  return mentors.map((mentor) => {
    let face = ((mentorFaceOrder(mentor) - 1) % KKURAMI_FACES.length) + 1;
    for (let tries = 0; used.has(face) && tries < KKURAMI_FACES.length; tries++) face = (face % KKURAMI_FACES.length) + 1;
    used.add(face);
    return face;
  });
}

// 휴대폰 멘토 화면의 카테고리 고르기 창 (아래에서 올라오는 시트).
// 멘토 화면에서는 칩 줄 대신 "카테고리 전체 ⌄" 버튼 하나만 두고, 누르면 이 창이 열린다.
// 칩을 누르면 그 카테고리를 고르고 바로 닫힌다. 바깥 어두운 곳·닫기·Esc 로도 닫힌다.
// 칩마다 그 진로 경로의 멘토 수를 붙인다. 넓은 화면(640px 이상)은 칩 줄이 다 보이므로 이 창을 쓰지 않는다.
"use client";

import { useEffect, useRef } from "react";
import { CloseIcon } from "@/components/icons";

type Props = {
  categories: string[];
  counts: Record<string, number>; // 카테고리 이름 → 멘토 수
  selected: string;
  onSelect: (name: string) => void;
  onClose: () => void;
};

export default function CategorySheet({ categories, counts, selected, onSelect, onClose }: Props) {
  const selectedRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    // 열리면 고른 칩에 초점을 두고, 뒤 화면이 스크롤되지 않게 막는다
    selectedRef.current?.focus();
    const body = document.body;
    const prev = body.style.overflow;
    body.style.overflow = "hidden";
    // Esc 로 닫기. 화면이 넓어지면(칩 줄이 보이면) 창은 필요 없으니 닫는다
    const wide = window.matchMedia("(min-width: 640px)");
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    function handleWide() {
      if (wide.matches) onClose();
    }
    window.addEventListener("keydown", handleKey);
    wide.addEventListener("change", handleWide);
    return () => {
      body.style.overflow = prev;
      window.removeEventListener("keydown", handleKey);
      wide.removeEventListener("change", handleWide);
    };
  }, [onClose]);

  return (
    // 바깥 어두운 배경. 누르면 닫는다
    <div className="fixed inset-0 z-50 flex items-end bg-ink/40 motion-safe:animate-fade-in" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="category-sheet-title"
        onClick={(e) => e.stopPropagation()} // 창 안쪽을 눌렀을 때는 닫히지 않게
        className="w-full rounded-t-3xl border-2 border-b-0 border-brand bg-surface px-5 pt-2.5 pb-[calc(24px+env(safe-area-inset-bottom))] motion-safe:animate-slide-up"
      >
        <div aria-hidden="true" className="mx-auto mb-2 h-1.5 w-10 rounded-full bg-line" />
        <div className="flex items-center justify-between gap-3">
          <h2 id="category-sheet-title" className="text-lg font-bold text-ink">
            어떤 길을 간 선배를 볼까요?
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="-mr-2 inline-flex size-11 shrink-0 items-center justify-center rounded-xl text-brand active:bg-sky"
          >
            <CloseIcon className="size-6" />
          </button>
        </div>
        <p className="text-[13px] text-muted">하나를 고르면 바로 그 선배들만 보여요</p>
        <div role="group" aria-label="카테고리" className="mt-4 flex flex-wrap gap-x-2 gap-y-2.5">
          {categories.map((name) => {
            const on = name === selected;
            return (
              <button
                key={name}
                ref={on ? selectedRef : undefined}
                type="button"
                aria-pressed={on}
                onClick={() => {
                  onSelect(name);
                  onClose();
                }}
                className="inline-flex h-10 cursor-pointer items-center gap-1 rounded-full border-2 border-brand bg-surface px-4 text-sm font-bold whitespace-nowrap text-brand aria-pressed:bg-brand aria-pressed:text-white"
              >
                {name}
                <span className="font-medium opacity-70">
                  {counts[name] ?? 0}
                  <span className="sr-only">명</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

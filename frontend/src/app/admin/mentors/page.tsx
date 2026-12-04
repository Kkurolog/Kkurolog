// 관리자 멘토 목록 (주소 "/admin/mentors", 와이어프레임 04-5)
// 참여 동의하지 않은 멘토와 메일 주소까지 모두 보인다 (관리자만).
// 줄마다 오른쪽 끝 연필 아이콘을 누르면 그 멘토의 수정 창이 바로 뜬다. '멘토 추가'는 오른쪽 아래.
// '연락 가능'은 읽기 전용 체크 표시. 바꾸려면 연필(수정).
// 화면에는 멘토 삭제 버튼을 두지 않는다 (쉬게 하려면 수정 창에서 연락 가능·참여 동의를 끈다).
// 주소에 ?person=<인물 ID> 가 있으면(인터뷰 공개 화면의 '멘토로 추가하기') 그 인물이 골라진 추가 창을 바로 연다.
// 그 인물에 이미 연결된 멘토가 있으면 그 멘토의 수정 창을 연다.
// 순서: 최근에 추가하거나 고친 멘토가 위 (updated_at). 검색창은 이름·멘토 ID·메일 주소·근황·태그·주제·진로 경로에서 찾는다.
// backend 는 멘토 전체를 한 번에 주므로, 쪽 나누기(10명씩)는 화면에서만 한다.
"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import MentorFormModal from "@/components/admin/MentorFormModal";
import { AdminPage, ErrorNotice, PageTitle, Pagination, tableWrap, td, th } from "@/components/admin/ui";
import { PencilIcon } from "@/components/icons";
import { AdminApiError, fetchAdminMentors, PAGE_SIZE, type AdminMentor } from "@/lib/adminApi";

const pillButton =
  "h-11 shrink-0 rounded-full bg-brand px-6 text-[14px] font-bold text-white hover:bg-brand-dark disabled:bg-line disabled:text-muted";

type Editing = { mode: "new"; personId?: string } | { mode: "edit"; initial: AdminMentor };

export default function AdminMentorsPage() {
  // useSearchParams 를 쓰는 화면은 Suspense 로 감싸야 한다 (Next.js 규칙)
  return (
    <Suspense fallback={null}>
      <MentorsPage />
    </Suspense>
  );
}

function MentorsPage() {
  const router = useRouter();
  const personParam = useSearchParams().get("person") ?? "";
  const [mentors, setMentors] = useState<AdminMentor[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // 열린 창: 추가 / 수정(연필을 누른 멘토) / 닫힘(null)
  const [editing, setEditing] = useState<Editing | null>(null);
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");

  useEffect(() => {
    fetchAdminMentors()
      .then((list) => {
        setMentors(list);
        if (!personParam) return;
        const linked = list.find((m) => m.person_id === personParam);
        setEditing(linked ? { mode: "edit", initial: linked } : { mode: "new", personId: personParam });
        router.replace("/admin/mentors"); // 새로 고침 때 창이 또 열리지 않게 주소에서 지운다
      })
      .catch((err) => setError(err instanceof AdminApiError ? err.message : "멘토 목록을 불러오지 못했어요."));
    // 처음 들어올 때 한 번만 본다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 다른 멘토에 이미 연결된 인물 {person_id: 멘토 이름} (지금 수정 중인 멘토 자신은 뺀다)
  const editingId = editing?.mode === "edit" ? editing.initial.id : null;
  const linkedPeople = useMemo(() => {
    const out: Record<string, string> = {};
    for (const m of mentors ?? []) if (m.person_id && m.id !== editingId) out[m.person_id] = m.name;
    return out;
  }, [mentors, editingId]);

  const close = useCallback(() => setEditing(null), []);

  function handleSaved(saved: AdminMentor) {
    setMentors((list) => {
      if (!list) return [saved];
      const i = list.findIndex((m) => m.id === saved.id);
      if (i === -1) return [...list, saved];
      const next = [...list];
      next[i] = saved;
      return next;
    });
    setNotice({ text: editing?.mode === "new" ? `'${saved.name}' 멘토를 추가했어요.` : `'${saved.name}' 멘토 정보를 저장했어요.`, error: false });
    setEditing(null);
  }

  // 최근에 추가하거나 고친 멘토가 위로 (시각이 없으면 맨 아래, 같으면 ID 순) → 검색어로 거른다
  const listed = useMemo(() => {
    if (!mentors) return null;
    const time = (m: AdminMentor) => Date.parse(m.updated_at ?? m.created_at ?? "") || 0;
    const sorted = [...mentors].sort((a, b) => time(b) - time(a) || a.id.localeCompare(b.id));
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length === 0) return sorted;
    return sorted.filter((m) => {
      const text = [m.name, m.id, m.email ?? "", m.status_short ?? "", m.path_summary, ...m.tags, ...m.topics, ...m.career_paths, String(m.exit_year ?? "")]
        .join(" ")
        .toLowerCase();
      return words.every((w) => text.includes(w));
    });
  }, [mentors, query]);

  // 지금 쪽에 보일 멘토 (쪽이 범위를 넘으면 마지막 쪽으로)
  const lastPage = Math.max(1, Math.ceil((listed?.length ?? 0) / PAGE_SIZE));
  const shownPage = Math.min(page, lastPage);
  const shown = listed?.slice((shownPage - 1) * PAGE_SIZE, shownPage * PAGE_SIZE);

  function openEditor(target: Editing) {
    setNotice(null);
    setEditing(target);
  }

  return (
    <AdminPage>
      <PageTitle>멘토 목록</PageTitle>

      {notice && (
        <p
          role={notice.error ? "alert" : "status"}
          className={`mb-4 rounded-2xl px-4 py-3 text-[13px] ${notice.error ? "border border-danger/40 bg-surface text-danger" : "bg-sky text-ink"}`}
        >
          {notice.text}
        </p>
      )}

      {!error && (
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="이름·ID·메일·근황·태그로 찾기"
            aria-label="멘토 찾기"
            className="h-10 w-full max-w-[320px] rounded-full border border-line bg-surface px-4 text-[14px] text-ink placeholder:text-placeholder focus:border-brand focus:outline-none"
          />
          {mentors && (
            <span className="text-[12px] text-muted">
              {query.trim() ? `${listed?.length ?? 0}명 찾음 (전체 ${mentors.length}명)` : `전체 ${mentors.length}명 · 최근에 추가·수정한 순`}
            </span>
          )}
        </div>
      )}

      {error ? (
        <ErrorNotice message={error} />
      ) : (
        <div className={tableWrap}>
          <table className="w-full min-w-[760px] table-fixed">
            <colgroup>
              <col className="w-[180px]" />
              <col className="w-[130px]" />
              <col className="w-[100px]" />
              <col />
              <col className="w-[90px]" />
              <col className="w-[64px]" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col" className={th}>이름</th>
                <th scope="col" className={th}>멘토 ID</th>
                <th scope="col" className={th}>엑시트 연도</th>
                <th scope="col" className={th}>메일 주소</th>
                <th scope="col" className={`${th} text-center`}>연락 가능</th>
                <th scope="col" className={th}>
                  <span className="sr-only">수정</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {!mentors && (
                <tr className="border-t border-line">
                  <td colSpan={6} className={`${td} text-center text-muted`}>불러오는 중…</td>
                </tr>
              )}
              {mentors?.length === 0 && (
                <tr className="border-t border-line">
                  <td colSpan={6} className={`${td} text-center text-muted`}>아직 등록된 멘토가 없어요.</td>
                </tr>
              )}
              {mentors && mentors.length > 0 && listed?.length === 0 && (
                <tr className="border-t border-line">
                  <td colSpan={6} className={`${td} text-center text-muted`}>찾는 멘토가 없어요. 검색어를 바꿔 보세요.</td>
                </tr>
              )}
              {shown?.map((m) => {
                return (
                  <tr key={m.id} className="border-t border-line">
                    <td className={td}>
                      <span className="flex min-w-0 items-center gap-2">
                        <span className="truncate font-medium">{m.name}</span>
                        {!m.consent && (
                          <span className="shrink-0 rounded-full border border-line px-2 text-[11px] leading-5 text-muted" title="참여 동의를 하지 않아 학생 화면에 보이지 않아요">
                            동의 안 함
                          </span>
                        )}
                      </span>
                    </td>
                    <td className={`${td} truncate text-body`} title={m.id}>{m.id}</td>
                    <td className={`${td} text-body`}>{m.exit_year ?? "—"}</td>
                    <td className={`${td} truncate ${m.email ? "text-body" : "text-muted"}`} title={m.email ?? undefined}>
                      {m.email ?? "—"}
                    </td>
                    <td className={`${td} text-center`}>
                      {/* 읽기 전용: 바꾸려면 '멘토 수정' */}
                      <input
                        type="checkbox"
                        checked={m.available}
                        readOnly
                        disabled
                        aria-label={m.available ? "연락 가능" : "연락 불가"}
                        className="size-4 align-middle accent-brand opacity-60"
                      />
                    </td>
                    <td className={`${td} text-center`}>
                      <button
                        type="button"
                        onClick={() => openEditor({ mode: "edit", initial: m })}
                        aria-label={`${m.name} 수정`}
                        title="수정"
                        className="inline-flex size-9 items-center justify-center rounded-full text-body hover:bg-sky"
                      >
                        <PencilIcon className="size-[18px]" />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* 아래 줄: (빈칸) · 가운데 쪽 번호 · 오른쪽 '멘토 추가' */}
      <div className="mt-4 flex flex-col gap-3 sm:grid sm:grid-cols-[1fr_auto_1fr] sm:items-center">
        <span />
        {/* 쪽이 하나뿐이면 Pagination 이 아무것도 그리지 않으므로, 칸 자리를 늘 남겨 둬야 버튼이 오른쪽 칸에 머문다 */}
        <div>{mentors && <Pagination page={shownPage} total={listed?.length ?? 0} pageSize={PAGE_SIZE} onChange={setPage} className="" />}</div>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={() => openEditor({ mode: "new" })} disabled={!mentors} className={pillButton}>
            멘토 추가
          </button>
        </div>
      </div>

      {editing && (
        <MentorFormModal
          mode={editing.mode}
          initial={editing.mode === "edit" ? editing.initial : null}
          initialPersonId={editing.mode === "new" ? editing.personId : undefined}
          linkedPeople={linkedPeople}
          onClose={close}
          onSaved={handleSaved}
        />
      )}
    </AdminPage>
  );
}

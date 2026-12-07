// 체험 화면용: 원문 확인(훑기) 단계의 서버 계산을 브라우저에서 똑같이 한다.
// backend/app/ingest/scan.py 의 apply()·problems() 를 옮긴 것이다. 그쪽 규칙을 바꾸면 여기도 같이 바꾼다.
// (실제 관리자 화면은 이 파일을 쓰지 않는다. 서버가 계산한다.)
import type { CleanStats, Finding } from "../adminApi";

const DEFAULT_MASK = "○○";
const LABEL = /^[^:：\s][^:：]{0,29}: /; // 받아쓰기 대본의 말머리 ("참석자 1: ")

export function linesOf(text: string): string[] {
  return normalize(text).split("\n");
}

function normalize(text: string): string {
  const cleaned = text.replace(/﻿/g, "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").replace(/\t/g, "    ");
  return cleaned
    .split("\n")
    .map((line) => line.replace(/\s+$/, ""))
    .join("\n")
    .replace(/^\n+|\n+$/g, "");
}

const count = (line: string, word: string) => (word ? line.split(word).length - 1 : 0);
const replaceAll = (line: string, word: string, next: string) => line.split(word).join(next);
const byLongest = (pairs: [string, string][]) => [...pairs].sort((a, b) => b[0].length - a[0].length);

// 사람이 고른 처리를 원문에 적용한다. 겹칠 때: 빼기 → 고쳐 쓰기 → 남은 줄에 가리기
export function applyFindings(lines: string[], findings: Finding[], carryLabels: boolean): { lines: string[]; stats: CleanStats } {
  const total = lines.length;
  const stats: CleanStats = { dropped_lines: 0, masked: 0, rewritten: 0, kept: findings.filter((f) => f.action === "keep").length };
  const valid = findings.filter((f) => 1 <= f.start && f.start <= f.end && f.end <= total);

  const dropped = new Set<number>();
  for (const f of valid) if (f.action === "drop") for (let n = f.start; n <= f.end; n++) dropped.add(n);

  // 개인정보 가리기는 그 글자를 원문 전체에서 가린다 (같은 글자를 '그대로'로 고른 줄만 빼고)
  const masks = new Map<number, [string, string][]>();
  const add = (n: number, pair: [string, string]) => masks.set(n, [...(masks.get(n) ?? []), pair]);
  const everywhere = new Map<string, string>();
  const keptPii = new Set<string>();
  for (const f of valid) {
    if (f.kind === "pii" && f.action === "keep" && f.text) for (let n = f.start; n <= f.end; n++) keptPii.add(`${n}|${f.text}`);
  }
  for (const f of valid) {
    if (f.action !== "mask" || !f.text) continue;
    const next = f.replacement.trim() || DEFAULT_MASK;
    if (f.kind === "pii") {
      if (!everywhere.has(f.text)) everywhere.set(f.text, next);
    } else {
      for (let n = f.start; n <= f.end; n++) add(n, [f.text, next]);
    }
  }
  for (let n = 1; n <= total; n++) {
    for (const [text, next] of everywhere) if (!keptPii.has(`${n}|${text}`)) add(n, [text, next]);
  }

  const maskedLabel = (n: number): string => {
    const label = carryLabels ? LABEL.exec(lines[n - 1]) : null;
    if (!label) return "";
    let text = label[0];
    for (const [old, next] of byLongest(masks.get(n) ?? [])) text = replaceAll(text, old, next);
    return text;
  };

  const replaced = new Map<number, string[]>();
  const gone = new Set<number>();
  const rewrites = valid.filter((f) => f.action === "rewrite" && f.replacement.trim()).sort((a, b) => a.start - b.start);
  for (const f of rewrites) {
    const span: number[] = [];
    for (let n = f.start; n <= f.end; n++) if (!dropped.has(n) && !gone.has(n)) span.push(n);
    if (span.length === 0) continue;
    const spanMasks = new Map<string, [string, string]>();
    for (const n of span) for (const pair of masks.get(n) ?? []) spanMasks.set(pair.join("\u0000"), pair);
    let newLines = normalize(f.replacement).split("\n");
    for (const [old, next] of byLongest([...spanMasks.values()])) {
      const found = newLines.reduce((sum, line) => sum + count(line, old), 0);
      if (found) {
        newLines = newLines.map((line) => replaceAll(line, old, next));
        stats.masked += found;
      }
    }
    const label = maskedLabel(span[0]);
    if (label && !LABEL.test(newLines[0])) newLines[0] = label + newLines[0];
    replaced.set(span[0], newLines);
    for (const n of span) gone.add(n);
    stats.rewritten += 1;
  }

  const out: string[] = [];
  let pendingLabel = "";
  lines.forEach((original, index) => {
    const n = index + 1;
    let line = original;
    if (!line.trim()) pendingLabel = "";
    if (replaced.has(n)) {
      out.push(...(replaced.get(n) ?? []));
      pendingLabel = "";
      return;
    }
    if (gone.has(n)) return;
    if (dropped.has(n)) {
      stats.dropped_lines += 1;
      pendingLabel = maskedLabel(n) || pendingLabel;
      return;
    }
    for (const [old, next] of byLongest(masks.get(n) ?? [])) {
      const found = count(line, old);
      if (found) {
        line = replaceAll(line, old, next);
        stats.masked += found;
      }
    }
    if (pendingLabel && line.trim()) {
      if (!LABEL.test(line)) line = pendingLabel + line;
      pendingLabel = "";
    }
    out.push(line);
  });

  const text = out.join("\n").replace(/\n{3,}/g, "\n\n").replace(/^\n+|\n+$/g, "");
  return { lines: text ? text.split("\n") : [], stats };
}

function wantsMasking(header: Record<string, string>): boolean {
  const value = (header.mask_request ?? "").trim();
  return Boolean(value) && !["없", "아니", "모름", "모르", "x", "X", "no", "No", "unknown"].some((word) => value.startsWith(word));
}

// 확정하기 전에 남은 할 일 (비어 있어야 확정할 수 있다)
export function scanProblems(lines: string[], findings: Finding[], headerAck: boolean, header: Record<string, string>): string[] {
  const out: string[] = [];
  const total = lines.length;
  const where = (f: Finding) => (f.start === f.end ? `${f.start}번째 줄` : `${f.start}~${f.end}번째 줄`);
  const inRange = (f: Finding) => 1 <= f.start && f.start <= f.end && f.end <= total;

  if (new Set(findings.map((f) => f.id)).size !== findings.length) out.push("찾은 곳 이름표가 겹쳐요. 새로고침한 뒤 다시 해 주세요.");
  const waiting = findings.filter((f) => f.action === null).length;
  if (waiting) out.push(`아직 처리를 고르지 않은 곳이 ${waiting}개 있어요.`);
  for (const f of findings) {
    if (!inRange(f)) {
      out.push(`${where(f)}: 줄 번호가 원문 범위를 벗어났어요.`);
      continue;
    }
    if (f.action === "mask") {
      if (!f.text) out.push(`${where(f)}: 가릴 글자를 적어 주세요 (또는 '고쳐 쓰기'를 골라 주세요).`);
      else if (!lines.slice(f.start - 1, f.end).some((line) => line.includes(f.text)))
        out.push(`${where(f)}: 가릴 글자가 그 줄에 없어요. '고쳐 쓰기'로 직접 고쳐 주세요.`);
    }
    if (f.action === "rewrite" && !f.replacement.trim()) out.push(`${where(f)}: 고쳐 쓴 글을 적어 주세요.`);
  }
  const rewrites = findings
    .filter((f) => f.action === "rewrite" && f.replacement.trim() && inRange(f))
    .sort((a, b) => a.start - b.start || a.end - b.end);
  let seenEnd = 0;
  for (const f of rewrites) {
    if (f.start <= seenEnd)
      out.push(`${where(f)}: 고쳐 쓰기가 다른 곳과 겹쳐요. 한 곳만 고쳐 쓰고(필요한 내용을 모두 담아서) 나머지는 '그대로'로 바꿔 주세요.`);
    seenEnd = Math.max(seenEnd, f.end);
  }
  if (wantsMasking(header) && !headerAck) {
    const handled = findings.some((f) => f.kind === "requested" && (f.action === "drop" || f.action === "mask" || f.action === "rewrite"));
    if (!handled) out.push("머리말에 '가려달라는요청'이 있는데 가리거나 고친 구간이 없어요. 구간을 더하거나, 확인했다고 표시해 주세요.");
  }
  if (out.length === 0 && !applyFindings(lines, findings, false).lines.some((line) => line.trim())) out.push("처리하고 나면 남는 글이 없어요.");
  return out;
}

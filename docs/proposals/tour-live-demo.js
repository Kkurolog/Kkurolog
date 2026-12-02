// 꾸로록 온보딩 투어 시연 스크립트 (5단계)
// 쓰는 법: localhost:3000 첫 화면(대화 전)에서 개발자 도구 콘솔에 붙여 넣고 실행.
// 실제 화면 요소를 찾아 비추고, 사이트의 색·글꼴(brand #0056c7, ink #0b2559, Jua)을 따른다.
// 저장소 코드는 바꾸지 않고, 브라우저에도 아무것도 저장하지 않는다(새로고침하면 사라짐).
(() => {
  if (window.__kTour) window.__kTour.destroy();
  const C = { brand: '#0056c7', brandDark: '#00449e', ink: '#0b2559', body: '#2f4470', muted: '#5b6b8c', accent: '#f7de5f', line: '#d6e3f5' };
  const mobile = () => window.innerWidth < 640;
  const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const q = (sel) => [...document.querySelectorAll(sel)].find(vis);
  const byLabel = (label) => q(`[aria-label="${label}"]`);
  const byLabelStart = (s) => [...document.querySelectorAll('[aria-label]')].find((e) => vis(e) && e.getAttribute('aria-label').startsWith(s));
  const union = (els, pad = 6, radius = 14) => {
    const rs = els.filter(vis).map((e) => e.getBoundingClientRect());
    if (!rs.length) return null;
    const l = Math.min(...rs.map((r) => r.left)), t = Math.min(...rs.map((r) => r.top));
    const rr = Math.max(...rs.map((r) => r.right)), b = Math.max(...rs.map((r) => r.bottom));
    return { shape: 'rect', x: l - pad, y: t - pad, w: rr - l + pad * 2, h: b - t + pad * 2, r: radius };
  };
  const circle = (el, pad = 4) => {
    const r = el.getBoundingClientRect();
    return { shape: 'circle', cx: r.left + r.width / 2, cy: r.top + r.height / 2, rad: r.width / 2 + pad, x: r.left - pad, y: r.top - pad, w: r.width + pad * 2, h: r.height + pad * 2 };
  };

  const STEPS = [
    {
      page: '/',
      holes: () => {
        const form = q('form'); const dome = byLabelStart('꾸로록에게 추천');
        return [union([form], 6, 40), dome && circle(dome, 2)].filter(Boolean);
      },
      place: 'below', anchor: 0,
      title: '고민을 편하게 적어 보세요',
      body: () => '진로, 진학, 선배들의 선택까지 무엇이든 괜찮아요. 선배 이야기로 답할 때는 어느 선배의 글인지 출처가 함께 붙어요. 노란 꾸로록을 누르면 질문을 추천해 드려요.',
    },
    {
      page: '/',
      holes: () => mobile()
        ? [union([byLabel('메뉴 열기'), byLabel('새 채팅')], 6, 14)]
        : [union([byLabel('새 채팅'), byLabel('멘토 리스트'), byLabel('최근 대화 보기')], 6, 14)],
      place: () => (mobile() ? 'below' : 'right'), anchor: 0,
      title: '대화는 이렇게 관리해요',
      body: () => mobile()
        ? '새 채팅 버튼으로 다시 시작하고, ☰ 메뉴에서 지난 대화와 멘토 리스트를 볼 수 있어요. 대화 목록은 이 기기의 브라우저에만 남아요.'
        : '새 채팅으로 주제를 바꿔 다시 시작할 수 있어요. 왼쪽을 펼치면 지난 대화가 보여요. 대화 목록은 지금 쓰는 이 기기의 브라우저에만 남고, 휴지통 버튼으로 지울 수 있어요.',
    },
    {
      page: '/mentors',
      ready: () => document.querySelector('ul.envelope-grid > li'),
      holes: () => {
        const items = [...document.querySelectorAll('ul.envelope-grid > li')].filter(vis);
        if (!items.length) return [];
        const top = items[0].getBoundingClientRect().top;
        return [union(items.filter((li) => Math.abs(li.getBoundingClientRect().top - top) < 4), 10, 16)];
      },
      place: 'below', anchor: 0,
      title: '선배를 직접 찾아볼 수도 있어요',
      body: () => '봉투마다 선배가 거쳐 온 길과 경험 태그가 담겨 있어요.',
    },
    {
      page: '/mentors',
      ready: () => document.querySelector('ul.envelope-grid article'),
      holes: () => [union([document.querySelector('ul.envelope-grid article')], 8, 14)],
      place: () => (mobile() ? 'below' : 'right'), anchor: 0,
      title: '궁금한 선배에게 메일을 보내요',
      body: () => '봉투를 열면 메일 보내기 버튼이 있어요. 꾸로록이 선배에게 대신 전하고, 선배의 연락처는 공개되지 않아요. 답장은 적어 준 메일로 와요.',
    },
    {
      page: '/',
      ready: () => byLabelStart('종이를 넘겨'),
      holes: () => [union([byLabelStart('종이를 넘겨')], 4, 6)],
      place: 'above', anchor: 0,
      title: '언제든 다시 볼 수 있어요',
      body: () => '종이 귀퉁이를 넘기면 사용 가이드를 볼 수 있어요. 이 안내도 거기서 다시 볼 수 있어요.',
    },
  ];

  // ---------- 화면 틀 ----------
  const root = document.createElement('div');
  root.id = 'k-tour';
  root.style.cssText = 'position:fixed;inset:0;z-index:2147483000;pointer-events:none;font-family:"Noto Sans KR",Pretendard,"Apple SD Gothic Neo",sans-serif;';
  const veil = document.createElement('div');
  veil.style.cssText = 'position:absolute;inset:0;background:rgba(11,37,89,0.38);backdrop-filter:blur(3px);-webkit-backdrop-filter:blur(3px);pointer-events:auto;';
  const rings = document.createElement('div');
  const tip = document.createElement('div');
  tip.setAttribute('role', 'dialog');
  tip.setAttribute('aria-modal', 'true');
  tip.style.cssText = `position:absolute;width:340px;max-width:calc(100vw - 32px);box-sizing:border-box;background:#fff;border:2px solid ${C.brand};border-radius:16px;box-shadow:0 6px 16px rgba(11,37,89,.12);padding:18px 20px 14px;pointer-events:auto;color:${C.ink};transition:left .3s ease,top .3s ease;`;
  root.append(veil, rings, tip);
  document.body.appendChild(root);

  const btn = (label, kind) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    const base = 'font:inherit;cursor:pointer;border:none;border-radius:999px;font-size:14px;font-weight:700;';
    b.style.cssText = base + (kind === 'primary'
      ? `height:40px;padding:0 20px;background:${C.brand};color:#fff;`
      : kind === 'ghost' ? `height:40px;padding:0 10px;background:transparent;color:${C.brand};`
      : `height:40px;padding:0 4px;background:transparent;color:${C.muted};font-weight:500;`);
    return b;
  };

  // ---------- 흐림 막의 구멍 (mask) ----------
  const setMask = (holes) => {
    const W = window.innerWidth, H = window.innerHeight;
    let d = `M0 0H${W}V${H}H0Z`;
    holes.forEach((h) => {
      if (h.shape === 'circle') {
        const { cx, cy, rad } = h;
        d += ` M${cx - rad} ${cy}A${rad} ${rad} 0 1 0 ${cx + rad} ${cy}A${rad} ${rad} 0 1 0 ${cx - rad} ${cy}Z`;
      } else {
        const { x, y, w, h: hh } = h; const r = Math.min(h.r, w / 2, hh / 2);
        d += ` M${x + r} ${y}H${x + w - r}A${r} ${r} 0 0 1 ${x + w} ${y + r}V${y + hh - r}A${r} ${r} 0 0 1 ${x + w - r} ${y + hh}H${x + r}A${r} ${r} 0 0 1 ${x} ${y + hh - r}V${y + r}A${r} ${r} 0 0 1 ${x + r} ${y}Z`;
      }
    });
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='${W}' height='${H}' viewBox='0 0 ${W} ${H}'><path fill-rule='evenodd' d='${d}'/></svg>`;
    const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}") 0 0 / 100% 100% no-repeat`;
    veil.style.webkitMask = url; veil.style.mask = url;
    rings.innerHTML = '';
    holes.forEach((h) => {
      const ring = document.createElement('div');
      ring.style.cssText = `position:absolute;left:${h.x}px;top:${h.y}px;width:${h.w}px;height:${h.h}px;border-radius:${h.shape === 'circle' ? '50%' : h.r + 'px'};box-shadow:0 0 0 3px ${C.accent},0 0 0 6px rgba(247,222,95,.35);pointer-events:none;`;
      rings.appendChild(ring);
    });
  };

  // ---------- 말풍선 자리 ----------
  const placeTip = (a, place) => {
    const W = window.innerWidth, H = window.innerHeight, gap = 16, tw = tip.offsetWidth, th = tip.offsetHeight;
    const clampX = (x) => Math.max(16, Math.min(x, W - tw - 16));
    const clampY = (y) => Math.max(16, Math.min(y, H - th - 16));
    const tries = { right: [a.x + a.w + gap, a.y], below: [a.x + a.w / 2 - tw / 2, a.y + a.h + gap], above: [a.x + a.w - tw, a.y - th - gap], left: [a.x - tw - gap, a.y] };
    const fits = (p) => { const [x, y] = tries[p]; return x >= 8 && y >= 8 && x + tw <= W - 8 && y + th <= H - 8; };
    const order = [place, 'below', 'right', 'above', 'left'];
    const p = order.find(fits) || place;
    const [x, y] = tries[p];
    tip.style.left = clampX(x) + 'px';
    tip.style.top = clampY(y) + 'px';
  };

  // ---------- 화면 이동 ----------
  const waitFor = (fn, ms = 6000) => new Promise((res) => {
    const t0 = Date.now();
    const tick = () => { const v = fn(); if (v || Date.now() - t0 > ms) return res(v); setTimeout(tick, 120); };
    tick();
  });
  const go = async (path) => {
    if (location.pathname === path) return;
    // 휴대폰에서는 멘토 링크가 닫힌 메뉴 안에 숨어 있다. 보이지 않아도 링크를 눌러 화면만 바꾼다.
    if (path === '/mentors') (document.querySelector('a[href="/mentors"]') || {}).click?.();
    // '새 채팅' 버튼은 멘토 화면에서 페이지를 새로 불러와 투어가 사라진다. 화면 전환 링크(a[href="/"])를 쓴다.
    else (document.querySelector('a[href="/"]') || {}).click?.();
    await waitFor(() => location.pathname === path);
    window.scrollTo(0, 0);
  };

  // ---------- 그리기 ----------
  let k = -1, busy = false;
  const welcome = () => {
    setMask([]);
    tip.style.width = '360px';
    tip.innerHTML = '';
    const h = document.createElement('h2');
    h.id = 'k-tour-title';
    h.textContent = '꾸로록에 온 걸 환영해요!';
    h.style.cssText = `margin:4px 0 8px;font-family:Jua,"Noto Sans KR",sans-serif;font-weight:400;font-size:26px;color:${C.brand};`;
    const p = document.createElement('p');
    p.textContent = '꾸로록의 주요 기능을 하나씩 안내해 드릴게요. 함께 살펴볼까요?';
    p.style.cssText = `margin:0 0 16px;font-size:15px;line-height:1.65;color:${C.body};`;
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;justify-content:flex-end;gap:8px;align-items:center;';
    const skip = btn('건너뛰기', 'text'); skip.onclick = destroy;
    const startB = btn('둘러보기', 'primary'); startB.onclick = () => show(0);
    row.append(skip, startB);
    tip.append(h, p, row);
    tip.setAttribute('aria-labelledby', 'k-tour-title');
    tip.style.left = (window.innerWidth - tip.offsetWidth) / 2 + 'px';
    tip.style.top = (window.innerHeight - tip.offsetHeight) / 2 + 'px';
    startB.focus();
  };
  const render = () => {
    const s = STEPS[k];
    const holes = s.holes().filter(Boolean);
    setMask(holes);
    tip.style.width = '340px';
    tip.innerHTML = '';
    const top = document.createElement('div');
    top.style.cssText = 'display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;';
    const dots = document.createElement('div');
    dots.style.cssText = 'display:flex;gap:4px;align-items:center;';
    STEPS.forEach((_, i) => {
      const d = document.createElement('span');
      d.style.cssText = `height:6px;border-radius:3px;width:${i === k ? 16 : 6}px;background:${i === k ? C.brand : C.line};transition:width .3s;`;
      dots.appendChild(d);
    });
    const cnt = document.createElement('span');
    cnt.textContent = `${k + 1} / ${STEPS.length}`;
    cnt.style.cssText = `font-size:12.5px;color:${C.muted};`;
    top.append(dots, cnt);
    const h = document.createElement('h3');
    h.id = 'k-tour-title';
    h.textContent = s.title;
    h.style.cssText = `margin:2px 0 6px;font-family:Jua,"Noto Sans KR",sans-serif;font-weight:400;font-size:20px;color:${C.brand};`;
    const p = document.createElement('p');
    p.textContent = s.body();
    p.style.cssText = `margin:0 0 10px;font-size:14.5px;line-height:1.65;color:${C.body};word-break:keep-all;`;
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;justify-content:space-between;align-items:center;';
    const skip = btn('건너뛰기', 'text'); skip.onclick = destroy;
    const right = document.createElement('div');
    right.style.cssText = 'display:flex;gap:4px;align-items:center;';
    if (k > 0) { const prev = btn('이전', 'ghost'); prev.onclick = () => show(k - 1); right.appendChild(prev); }
    const next = btn(k === STEPS.length - 1 ? '시작하기' : '다음', 'primary');
    next.onclick = () => (k === STEPS.length - 1 ? destroy() : show(k + 1));
    right.appendChild(next);
    row.append(skip, right);
    tip.append(top, h, p, row);
    tip.setAttribute('aria-labelledby', 'k-tour-title');
    const place = typeof s.place === 'function' ? s.place() : s.place;
    if (holes[s.anchor]) placeTip(holes[s.anchor], place);
    next.focus({ preventScroll: true });
  };
  const show = async (i) => {
    if (busy) return; busy = true;
    k = i;
    const s = STEPS[k];
    tip.style.opacity = '0.4';
    await go(s.page);
    if (s.ready) await waitFor(s.ready);
    await new Promise((r) => setTimeout(r, 250));
    render();
    tip.style.opacity = '1';
    busy = false;
  };
  const onResize = () => { if (k >= 0 && !busy) render(); else if (k < 0) welcome(); };
  const onKey = (e) => {
    if (e.key === 'Escape') destroy();
    if (k < 0) return;
    if (e.key === 'ArrowRight') show(Math.min(k + 1, STEPS.length - 1));
    if (e.key === 'ArrowLeft' && k > 0) show(k - 1);
  };
  function destroy() {
    window.removeEventListener('resize', onResize);
    window.removeEventListener('keydown', onKey, true);
    root.remove();
    delete window.__kTour;
  }
  window.addEventListener('resize', onResize);
  window.addEventListener('keydown', onKey, true);
  window.__kTour = { destroy, show };
  welcome();
})();

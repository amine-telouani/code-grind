(() => {
  'use strict';

  const PROBLEMS = window.PROBLEMS || [];
  const BY_SLUG = new Map(PROBLEMS.map((p, i) => { p.idx = i; return [p.slug, p]; }));
  const DIFFS = ['Easy', 'Medium', 'Hard'];
  const DIFF_RANK = { Easy: 0, Medium: 1, Hard: 2 };
  const PAGE_SIZE = 50;
  const TOP_TOPICS = 24;

  // ---------------- persistence ----------------
  const KEY = 'codegrind:v1';
  const blank = () => ({ status: {}, solvedAt: {}, starred: {}, notes: {}, code: {}, time: {}, lang: 'python' });
  let S;
  try { S = Object.assign(blank(), JSON.parse(localStorage.getItem(KEY) || '{}')); } catch { S = blank(); }
  let saveTimer;
  const persist = () => { clearTimeout(saveTimer); saveTimer = setTimeout(() => localStorage.setItem(KEY, JSON.stringify(S)), 150); };
  const persistNow = () => { clearTimeout(saveTimer); localStorage.setItem(KEY, JSON.stringify(S)); };
  window.addEventListener('beforeunload', persistNow);

  const statusOf = slug => S.status[slug] || 'todo';
  function setStatus(slug, st) {
    if (st === 'todo') { delete S.status[slug]; delete S.solvedAt[slug]; }
    else {
      S.status[slug] = st;
      if (st === 'solved') S.solvedAt[slug] = Date.now(); else delete S.solvedAt[slug];
    }
    persist();
  }
  const toggleStar = slug => { S.starred[slug] ? delete S.starred[slug] : (S.starred[slug] = 1); persist(); };

  // ---------------- filters ----------------
  const F = Object.assign(
    { q: '', diff: '', status: '', sort: 'popularity', topics: [], page: 1, showAllTopics: false },
    JSON.parse(sessionStorage.getItem('codegrind:filters') || '{}')
  );
  const saveFilters = () => sessionStorage.setItem('codegrind:filters', JSON.stringify(F));

  const TOPIC_COUNTS = (() => {
    const m = new Map();
    PROBLEMS.forEach(p => p.topics.forEach(t => m.set(t, (m.get(t) || 0) + 1)));
    return [...m].sort((a, b) => b[1] - a[1]);
  })();

  function filtered() {
    const q = F.q.trim().toLowerCase();
    let list = PROBLEMS.filter(p => {
      if (F.diff && p.difficulty !== F.diff) return false;
      if (F.status) {
        if (F.status === 'starred') { if (!S.starred[p.slug]) return false; }
        else if (statusOf(p.slug) !== F.status) return false;
      }
      if (F.topics.length && !F.topics.every(t => p.topics.includes(t))) return false;
      if (q && !p.title.toLowerCase().includes(q) && !p.slug.includes(q)) return false;
      return true;
    });
    if (F.sort === 'title') list.sort((a, b) => a.title.localeCompare(b.title));
    else if (F.sort === 'difficulty') list.sort((a, b) => DIFF_RANK[a.difficulty] - DIFF_RANK[b.difficulty] || b.popularity - a.popularity);
    return list; // default order is already by popularity
  }

  // ---------------- helpers ----------------
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const app = $('#app');
  const mount = id => { app.replaceChildren($(id).content.cloneNode(true)); app.scrollTop = 0; };
  const lcUrl = slug => `https://leetcode.com/problems/${slug}/`;
  const statusIcon = st => st === 'solved' ? '<span class="s-solved" title="Solved">✓</span>'
    : st === 'attempted' ? '<span class="s-attempted" title="Attempted">◐</span>' : '';

  function ring(size = 120) {
    const total = { Easy: 0, Medium: 0, Hard: 0 }, done = { Easy: 0, Medium: 0, Hard: 0 };
    PROBLEMS.forEach(p => { total[p.difficulty]++; if (statusOf(p.slug) === 'solved') done[p.difficulty]++; });
    const solved = done.Easy + done.Medium + done.Hard;
    const r = size / 2 - 8, C = 2 * Math.PI * r;
    let offset = 0;
    const arcs = DIFFS.map(d => {
      const len = C * done[d] / PROBLEMS.length;
      const a = `<circle r="${r}" cx="${size / 2}" cy="${size / 2}" fill="none" stroke="var(--${d.toLowerCase()})" stroke-width="7"
        stroke-dasharray="${len} ${C}" stroke-dashoffset="${-offset}" stroke-linecap="butt"/>`;
      offset += len; return a;
    }).join('');
    return `<div class="ring">
      <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" style="transform:rotate(-90deg)">
        <circle r="${r}" cx="${size / 2}" cy="${size / 2}" fill="none" stroke="var(--bg-3)" stroke-width="7"/>${arcs}
        <g style="transform:rotate(90deg);transform-origin:center">
          <text x="50%" y="47%" text-anchor="middle" fill="var(--text)" font-size="${size / 5}" font-weight="700">${solved}</text>
          <text x="50%" y="64%" text-anchor="middle" fill="var(--muted)" font-size="${size / 10}">/ ${PROBLEMS.length}</text>
        </g>
      </svg>
      <div class="legend">${DIFFS.map(d => `<div><span class="diff ${d}">${d}</span><span>${done[d]}/${total[d]}</span></div>`).join('')}</div>
    </div>`;
  }

  // ---------------- list view ----------------
  function renderList() {
    mount('#tpl-list');
    const search = $('#search'), fd = $('#fDifficulty'), fs = $('#fStatus'), fo = $('#fSort');
    search.value = F.q; fd.value = F.diff; fs.value = F.status; fo.value = F.sort;

    const update = (resetPage = true) => { if (resetPage) F.page = 1; saveFilters(); drawRows(); drawChips(); };
    search.addEventListener('input', () => { F.q = search.value; update(); });
    fd.addEventListener('change', () => { F.diff = fd.value; update(); });
    fs.addEventListener('change', () => { F.status = fs.value; update(); });
    fo.addEventListener('change', () => { F.sort = fo.value; update(); });
    $('#clearFilters').addEventListener('click', () => {
      Object.assign(F, { q: '', diff: '', status: '', sort: 'popularity', topics: [], page: 1 });
      search.value = ''; fd.value = ''; fs.value = ''; fo.value = 'popularity'; update();
    });
    $('#toggleTopics').addEventListener('click', () => { F.showAllTopics = !F.showAllTopics; saveFilters(); drawChips(); });

    $('#rows').addEventListener('click', e => {
      const star = e.target.closest('.star-btn');
      if (star) { toggleStar(star.dataset.slug); star.classList.toggle('on'); star.textContent = S.starred[star.dataset.slug] ? '★' : '☆'; }
    });
    $('#topicChips').addEventListener('click', e => {
      const c = e.target.closest('.chip'); if (!c) return;
      const t = c.dataset.topic;
      F.topics = F.topics.includes(t) ? F.topics.filter(x => x !== t) : [...F.topics, t];
      update();
    });
    $('#pager').addEventListener('click', e => {
      const b = e.target.closest('button[data-page]'); if (!b || b.disabled) return;
      F.page = +b.dataset.page; saveFilters(); drawRows(); app.scrollTop = 0;
    });

    $('#ringSmall').innerHTML = ring(110);
    drawChips(); drawRows();
  }

  function drawChips() {
    const box = $('#topicChips'); if (!box) return;
    // selected topics go first so they stay visible when the row is collapsed
    const sel = TOPIC_COUNTS.filter(([t]) => F.topics.includes(t));
    const rest = TOPIC_COUNTS.filter(([t]) => !F.topics.includes(t));
    const show = [...sel, ...(F.showAllTopics ? rest : rest.slice(0, TOP_TOPICS))];
    box.innerHTML = show.map(([t, n]) =>
      `<button class="chip ${F.topics.includes(t) ? 'on' : ''}" data-topic="${esc(t)}">${esc(t)}<span class="n">${n}</span></button>`).join('');
    box.classList.toggle('expanded', F.showAllTopics);
    box.scrollTop = 0;
    $('#toggleTopics').textContent = F.showAllTopics ? 'Collapse' : `Show all ${TOPIC_COUNTS.length} topics`;
  }

  function drawRows() {
    const list = filtered();
    const pages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
    F.page = Math.min(Math.max(1, F.page), pages);
    const slice = list.slice((F.page - 1) * PAGE_SIZE, F.page * PAGE_SIZE);
    $('#resultCount').textContent = `${list.length.toLocaleString()} of ${PROBLEMS.length.toLocaleString()} questions`;
    $('#rows').innerHTML = slice.length ? slice.map(p => `
      <div class="row">
        <div class="c-status">${statusIcon(statusOf(p.slug))}</div>
        <div class="c-title"><a href="#/problems/${p.slug}" title="${esc(p.title)}">${esc(p.title)}</a></div>
        <div class="c-topics" title="${esc(p.topics.join(', '))}">${esc(p.topics.join(' · '))}</div>
        <div class="c-pop"><div class="bar" title="${p.popularity}"><span style="width:${Math.max(2, p.popularity)}%"></span></div></div>
        <div class="c-diff"><span class="diff ${p.difficulty}">${p.difficulty === 'Medium' ? 'Med.' : p.difficulty}</span></div>
        <div class="c-star"><button class="star-btn ${S.starred[p.slug] ? 'on' : ''}" data-slug="${p.slug}" title="Star">${S.starred[p.slug] ? '★' : '☆'}</button></div>
      </div>`).join('') : '<div class="empty">No questions match these filters.</div>';
    drawPager(pages);
  }

  function drawPager(pages) {
    const cur = F.page, set = new Set([1, pages, cur - 1, cur, cur + 1, cur - 2, cur + 2]);
    const nums = [...set].filter(n => n >= 1 && n <= pages).sort((a, b) => a - b);
    let html = `<button data-page="${cur - 1}" ${cur === 1 ? 'disabled' : ''}>‹</button>`, last = 0;
    nums.forEach(n => { if (n - last > 1) html += '<span class="gap">…</span>'; html += `<button data-page="${n}" class="${n === cur ? 'on' : ''}">${n}</button>`; last = n; });
    html += `<button data-page="${cur + 1}" ${cur === pages ? 'disabled' : ''}>›</button>`;
    $('#pager').innerHTML = pages > 1 ? html : '';
  }

  // ---------------- problem view ----------------
  const STARTERS = {
    python: 'class Solution:\n    def solve(self):\n        pass\n',
    javascript: '/**\n * @return {*}\n */\nvar solve = function() {\n    \n};\n',
    typescript: 'function solve(): void {\n    \n}\n',
    java: 'class Solution {\n    public void solve() {\n        \n    }\n}\n',
    cpp: 'class Solution {\npublic:\n    void solve() {\n        \n    }\n};\n',
    go: 'func solve() {\n    \n}\n',
    rust: 'impl Solution {\n    pub fn solve() {\n        \n    }\n}\n',
    csharp: 'public class Solution {\n    public void Solve() {\n        \n    }\n}\n',
  };

  let timerInt = null;
  function stopTimer() { clearInterval(timerInt); timerInt = null; }

  function similarTo(p, n = 6) {
    if (!p.topics.length) return [];
    const mine = new Set(p.topics);
    return PROBLEMS.filter(o => o !== p).map(o => {
      let inter = 0; o.topics.forEach(t => mine.has(t) && inter++);
      return [o, inter / (mine.size + o.topics.length - inter)];
    }).filter(([, s]) => s > 0).sort((a, b) => b[1] - a[1] || b[0].popularity - a[0].popularity).slice(0, n).map(([o]) => o);
  }

  function renderProblem(slug) {
    const p = BY_SLUG.get(slug);
    if (!p) { location.hash = '#/'; return; }
    mount('#tpl-problem');
    document.title = `${p.title} - CodeGrind`;

    // neighbours inside the current filtered list
    let list = filtered();
    if (!list.includes(p)) list = PROBLEMS;
    const i = list.indexOf(p);
    const prev = i > 0 ? list[i - 1] : null, next = i >= 0 && i < list.length - 1 ? list[i + 1] : null;
    const navLink = (el, q) => { if (q) { el.href = `#/problems/${q.slug}`; el.title = q.title; } else el.classList.add('disabled'); };
    navLink($('#prevProb'), prev); navLink($('#nextProb'), next);

    $('#pTitle').textContent = p.title;
    const d = $('#pDiff'); d.textContent = p.difficulty; d.classList.add(p.difficulty);
    $('#pTags').innerHTML = p.topics.map(t => `<span class="tag" data-topic="${esc(t)}">${esc(t)}</span>`).join('') || '<span class="muted small">No topics</span>';
    $('#pTags').addEventListener('click', e => {
      const t = e.target.closest('.tag'); if (!t) return;
      Object.assign(F, { topics: [t.dataset.topic], q: '', diff: '', status: '', page: 1 }); saveFilters(); location.hash = '#/';
    });
    $('#pLink').href = lcUrl(p.slug);
    $('#pPop').style.width = Math.max(2, p.popularity) + '%';
    $('#pPopNum').textContent = `${p.popularity} / 100 — how often this shows up across interview lists`;
    $('#pSimilar').innerHTML = similarTo(p).map(o =>
      `<li><a href="#/problems/${o.slug}"><span>${statusIcon(statusOf(o.slug))} ${esc(o.title)}</span><span class="diff ${o.difficulty}">${o.difficulty}</span></a></li>`).join('');

    const drawStatus = () => {
      const st = statusOf(p.slug), pill = $('#pStatus');
      pill.className = 'status-pill ' + st;
      pill.textContent = st === 'solved' ? '✓ Solved' : st === 'attempted' ? '◐ Attempted' : '';
      $$('[data-mark]').forEach(b => b.classList.toggle('on', b.dataset.mark === st));
      const star = $('#pStar'); star.classList.toggle('on', !!S.starred[p.slug]); star.textContent = S.starred[p.slug] ? '★' : '☆';
    };
    $$('[data-mark]').forEach(b => b.addEventListener('click', () => { setStatus(p.slug, b.dataset.mark); drawStatus(); }));
    $('#pStar').addEventListener('click', () => { toggleStar(p.slug); drawStatus(); });
    $('#submitBtn').addEventListener('click', () => { saveCode(); setStatus(p.slug, 'solved'); stopTimer(); $('#timer').classList.remove('running'); drawStatus(); });
    drawStatus();

    // tabs
    $$('.tab').forEach(t => t.addEventListener('click', () => {
      $$('.tab').forEach(x => x.classList.toggle('active', x === t));
      $$('[data-panel]').forEach(pn => pn.classList.toggle('hidden', pn.dataset.panel !== t.dataset.tab));
    }));

    // notes
    const notes = $('#pNotes');
    notes.value = S.notes[p.slug] || '';
    notes.addEventListener('input', () => { notes.value ? (S.notes[p.slug] = notes.value) : delete S.notes[p.slug]; persist(); });

    // editor
    const code = $('#code'), gutter = $('#gutter'), lang = $('#lang'), saveState = $('#saveState');
    lang.value = S.lang in STARTERS ? S.lang : 'python';
    const key = () => `${p.slug}|${lang.value}`;
    const drawGutter = () => {
      const n = code.value.split('\n').length;
      if (gutter._n !== n) { gutter._n = n; gutter.textContent = Array.from({ length: n }, (_, k) => k + 1).join("\n"); }
      gutter.scrollTop = code.scrollTop;
    };
    const load = () => { code.value = S.code[key()] ?? STARTERS[lang.value]; drawGutter(); saveState.textContent = S.code[key()] ? 'Saved' : ''; };
    function saveCode() {
      if (code.value === STARTERS[lang.value]) delete S.code[key()]; else S.code[key()] = code.value;
      if (S.code[key()] && statusOf(p.slug) === 'todo') { setStatus(p.slug, 'attempted'); drawStatus(); }
      persist(); saveState.textContent = 'Saved';
    }
    let autoSave;
    code.addEventListener('input', () => { drawGutter(); saveState.textContent = 'Editing…'; clearTimeout(autoSave); autoSave = setTimeout(saveCode, 800); });
    code.addEventListener('scroll', () => { gutter.scrollTop = code.scrollTop; });
    code.addEventListener('keydown', e => editorKeys(e, code, () => { drawGutter(); clearTimeout(autoSave); autoSave = setTimeout(saveCode, 800); }));
    lang.addEventListener('change', () => { S.lang = lang.value; persist(); load(); });
    $('#saveCode').addEventListener('click', saveCode);
    $('#resetCode').addEventListener('click', () => {
      if (!confirm('Reset code to the starter template? Your saved code for this language will be lost.')) return;
      delete S.code[key()]; persist(); load();
    });
    load();
    app._saveCode = saveCode;

    // timer
    stopTimer();
    const timer = $('#timer');
    let secs = S.time[p.slug] || 0;
    const drawT = () => { const h = Math.floor(secs / 3600), m = Math.floor(secs / 60) % 60, s = secs % 60;
      timer.textContent = '⏱ ' + (h ? h + ':' : '') + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0'); };
    drawT();
    timer.addEventListener('click', () => {
      if (timerInt) { stopTimer(); timer.classList.remove('running'); }
      else { timer.classList.add('running'); timerInt = setInterval(() => { secs++; S.time[p.slug] = secs; drawT(); if (secs % 10 === 0) persist(); }, 1000); }
    });
    timer.addEventListener('dblclick', () => { stopTimer(); timer.classList.remove('running'); secs = 0; delete S.time[p.slug]; persist(); drawT(); });

    // splitter
    const left = $('.pane.left'), sp = $('#splitter'), ws = $('.workspace');
    if (S.split) left.style.flexBasis = S.split + '%';
    sp.addEventListener('pointerdown', e => {
      sp.setPointerCapture(e.pointerId); sp.classList.add('drag');
      const move = ev => {
        const r = ws.getBoundingClientRect();
        const pct = Math.min(75, Math.max(20, (ev.clientX - r.left) / r.width * 100));
        left.style.flexBasis = pct + '%'; S.split = Math.round(pct);
      };
      const up = () => { sp.classList.remove('drag'); sp.removeEventListener('pointermove', move); persist(); };
      sp.addEventListener('pointermove', move); sp.addEventListener('pointerup', up, { once: true });
    });
  }

  function editorKeys(e, ta, changed) {
    const { selectionStart: s, selectionEnd: en, value: v } = ta;
    const IND = '    ';
    const replace = (from, to, text, selS, selE) => {
      ta.setRangeText(text, from, to); ta.selectionStart = selS; ta.selectionEnd = selE ?? selS; changed();
    };
    if (e.key === 'Tab') {
      e.preventDefault();
      const ls = v.lastIndexOf('\n', s - 1) + 1;
      if (s === en && !e.shiftKey) return replace(s, en, IND, s + IND.length);
      const le = v.indexOf('\n', en - (en > s && v[en - 1] === '\n' ? 1 : 0)); const end = le === -1 ? v.length : le;
      const lines = v.slice(ls, end).split('\n');
      const out = lines.map(l => e.shiftKey ? l.replace(/^ {1,4}|^\t/, '') : IND + l).join('\n');
      const firstDelta = e.shiftKey ? -(lines[0].length - lines[0].replace(/^ {1,4}|^\t/, '').length) : IND.length;
      return replace(ls, end, out, Math.max(ls, s + firstDelta), s === en ? Math.max(ls, s + firstDelta) : ls + out.length);
    }
    if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      const ls = v.lastIndexOf('\n', s - 1) + 1;
      const line = v.slice(ls, s);
      let ind = line.match(/^\s*/)[0];
      const before = v[s - 1], after = v[s];
      if (/[:{\[(]\s*$/.test(line)) {
        if ((before === '{' && after === '}') || (before === '[' && after === ']') || (before === '(' && after === ')')) {
          const ins = '\n' + ind + IND + '\n' + ind;
          return replace(s, en, ins, s + 1 + ind.length + IND.length);
        }
        ind += IND;
      }
      return replace(s, en, '\n' + ind, s + 1 + ind.length);
    }
    const pairs = { '(': ')', '[': ']', '{': '}' };
    if (pairs[e.key] && s === en) { e.preventDefault(); return replace(s, en, e.key + pairs[e.key], s + 1); }
    if (Object.values(pairs).includes(e.key) && s === en && v[s] === e.key) { e.preventDefault(); ta.selectionStart = ta.selectionEnd = s + 1; return; }
    if (e.key === 'Backspace' && s === en && s > 0 && pairs[v[s - 1]] && v[s] === pairs[v[s - 1]]) { e.preventDefault(); return replace(s - 1, s + 1, '', s - 1); }
  }

  // ---------------- progress view ----------------
  function renderProgress() {
    mount('#tpl-progress');
    $('#ringBig').innerHTML = ring(170);
    const total = { Easy: 0, Medium: 0, Hard: 0 }, done = { Easy: 0, Medium: 0, Hard: 0 };
    PROBLEMS.forEach(p => { total[p.difficulty]++; if (statusOf(p.slug) === 'solved') done[p.difficulty]++; });
    $('#diffBars').innerHTML = DIFFS.map(d => `<div><div class="lbl"><span class="diff ${d}">${d}</span><span>${done[d]} / ${total[d]}</span></div>
      <div class="bar big ${d}"><span style="width:${100 * done[d] / total[d]}%"></span></div></div>`).join('');

    $('#topicProgress').innerHTML = TOPIC_COUNTS.slice(0, 30).map(([t, n]) => {
      const solved = PROBLEMS.filter(p => p.topics.includes(t) && statusOf(p.slug) === 'solved').length;
      return `<div><div class="lbl"><span>${esc(t)}</span><span>${solved} / ${n}</span></div><div class="bar"><span style="width:${100 * solved / n}%"></span></div></div>`;
    }).join('');

    const recent = Object.entries(S.solvedAt).sort((a, b) => b[1] - a[1]).slice(0, 15).filter(([s]) => BY_SLUG.has(s));
    $('#recent').innerHTML = recent.length ? recent.map(([s, ts]) => {
      const p = BY_SLUG.get(s);
      return `<li><a href="#/problems/${s}"><span>${esc(p.title)} <span class="diff ${p.difficulty} small">${p.difficulty}</span></span><span class="muted small">${new Date(ts).toLocaleDateString()}</span></a></li>`;
    }).join('') : '<li class="muted">Nothing solved yet. Pick a problem and get going.</li>';

    $('#exportBtn').addEventListener('click', () => {
      persistNow();
      const blob = new Blob([JSON.stringify(S, null, 2)], { type: 'application/json' });
      const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: `codegrind-progress-${new Date().toISOString().slice(0, 10)}.json` });
      a.click(); URL.revokeObjectURL(a.href);
    });
    $('#importFile').addEventListener('change', async e => {
      const f = e.target.files[0]; if (!f) return;
      try { S = Object.assign(blank(), JSON.parse(await f.text())); persistNow(); renderProgress(); }
      catch { alert('That file is not a valid progress export.'); }
    });
    $('#wipeBtn').addEventListener('click', () => {
      if (!confirm('Delete ALL progress, notes and saved code in this browser? This cannot be undone.')) return;
      S = blank(); persistNow(); renderProgress();
    });
  }

  // ---------------- router ----------------
  function route() {
    stopTimer();
    app._saveCode = null;
    const h = location.hash.replace(/^#/, '') || '/';
    let nav = 'list';
    const m = h.match(/^\/problems\/([^/?#]+)/);
    if (m) renderProblem(decodeURIComponent(m[1]));
    else if (h === '/progress') { nav = 'progress'; document.title = 'Progress - CodeGrind'; renderProgress(); }
    else { document.title = 'CodeGrind'; renderList(); }
    $$('[data-nav]').forEach(a => a.classList.toggle('active', !m && a.dataset.nav === nav));
  }
  window.addEventListener('hashchange', route);

  function goRandom() {
    const list = filtered(); const pool = list.length ? list : PROBLEMS;
    const unsolved = pool.filter(p => statusOf(p.slug) !== 'solved');
    const pick = (unsolved.length ? unsolved : pool)[Math.floor(Math.random() * (unsolved.length || pool.length))];
    location.hash = `#/problems/${pick.slug}`;
  }
  $('#randomBtn').addEventListener('click', goRandom);

  document.addEventListener('keydown', e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); app._saveCode && app._saveCode(); return; }
    if (e.key === 'Escape' && location.hash.startsWith('#/problems/')) { if (typing) document.activeElement.blur(); else location.hash = '#/'; return; }
    if (typing) return;
    if (e.key === '/' && $('#search')) { e.preventDefault(); $('#search').focus(); }
    else if (e.key.toLowerCase() === 'r' && !e.ctrlKey && !e.metaKey) goRandom();
  });

  route();
})();

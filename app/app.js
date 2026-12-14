'use strict';

let db = null;
let books = [];
let certFilter = '전체';
let curBook = null;
let curBookState = null; // { lastPage, bookmarks: { [idx]: { note, bookmarked, updated } } }
let curPageIdx = 0;      // 0-based
let viewMode = 'single'; // single | double | scroll
let zoomMode = 'fit';    // fit | custom
let zoomPct = 100;
let activeUrls = [];
let toastTimer = null;

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 2600) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

function revokeUrls() {
  for (const u of activeUrls) URL.revokeObjectURL(u);
  activeUrls = [];
}

function defaultBookState() {
  return { lastPage: 0, bookmarks: {} };
}

async function loadPrefs() {
  const prefs = await getState(db, 'prefs', { dark: false, viewMode: 'single', zoomMode: 'fit', zoomPct: 100 });
  document.body.classList.toggle('dark', !!prefs.dark);
  $('btnDark').textContent = prefs.dark ? '라이트' : '다크';
  viewMode = prefs.viewMode || 'single';
  zoomMode = prefs.zoomMode || 'fit';
  zoomPct = prefs.zoomPct || 100;
}

async function savePrefs() {
  await setState(db, 'prefs', {
    dark: document.body.classList.contains('dark'),
    viewMode,
    zoomMode,
    zoomPct,
  });
}

function currentTocEntry(book, pageIdx) {
  if (!book?.toc?.length) return null;
  const page1 = pageIdx + 1;
  let best = null;
  for (const item of book.toc) {
    if (item.page <= page1) best = item;
  }
  return best;
}

async function renderLibrary() {
  revokeUrls();
  curBook = null;
  $('libraryView').hidden = false;
  $('readerView').hidden = true;
  $('readerFooter').hidden = true;
  $('readerControls').hidden = true;
  $('btnHome').hidden = true;
  $('btnToggleToc').hidden = true;
  $('topTitle').textContent = '자격증 이론 뷰어';

  books = await listBooks(db);
  const certs = ['전체', ...Array.from(new Set(books.map((b) => b.certificate || '기타')))];
  if (!certs.includes(certFilter)) certFilter = '전체';

  const bar = $('certFilterBar');
  bar.innerHTML = '';
  for (const c of certs) {
    const btn = document.createElement('button');
    btn.className = 'filter-pill' + (c === certFilter ? ' active' : '');
    btn.textContent = c;
    btn.onclick = () => { certFilter = c; renderLibrary(); };
    bar.append(btn);
  }

  const filtered = certFilter === '전체' ? books : books.filter((b) => (b.certificate || '기타') === certFilter);
  const grid = $('bookGrid');
  grid.innerHTML = '';
  $('emptyLibrary').hidden = filtered.length > 0;

  for (const b of filtered) {
    const st = await getState(db, `book:${b.id}`, defaultBookState());
    const last = Math.min(b.pages.length - 1, st.lastPage || 0);
    const pct = b.pages.length > 1 ? Math.round(((last + 1) / b.pages.length) * 100) : 100;
    const bmCount = Object.values(st.bookmarks || {}).filter((x) => x.bookmarked).length;
    const noteCount = Object.values(st.bookmarks || {}).filter((x) => (x.note || '').trim()).length;

    const card = document.createElement('article');
    card.className = 'book-card';
    card.innerHTML = `
      <span class="book-badge">${b.certificate || '이론'} · ${b.preset === 'phone-scan' ? '보정판' : '원본판'}</span>
      <h3 class="book-title">${b.title}</h3>
      <div class="book-meta">
        <span>총 ${b.pages.length}쪽</span>
        <span>최근 ${last + 1}쪽 (${pct}%)</span>
        <span>북마크 ${bmCount} · 메모 ${noteCount}</span>
      </div>
      <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
      <div class="book-actions">
        <button class="btn-open">${last > 0 ? `${last + 1}쪽 이어서 보기` : '읽기 시작'}</button>
        <button class="btn-del" title="교재 삭제">삭제</button>
      </div>
    `;
    card.querySelector('.btn-open').onclick = () => openBook(b);
    card.querySelector('.btn-del').onclick = async () => {
      if (!confirm(`"${b.title}" 교재를 서재에서 삭제할까요?\n(원본 ZIP 파일은 삭제되지 않습니다.)`)) return;
      await deleteBook(db, b);
      showToast('교재를 삭제했습니다.');
      renderLibrary();
    };
    grid.append(card);
  }
}

async function openBook(book) {
  curBook = book;
  curBookState = await getState(db, `book:${book.id}`, defaultBookState());
  if (!curBookState.bookmarks) curBookState.bookmarks = {};
  curPageIdx = Math.max(0, Math.min(book.pages.length - 1, curBookState.lastPage || 0));

  $('libraryView').hidden = true;
  $('readerView').hidden = false;
  $('readerFooter').hidden = false;
  $('readerControls').hidden = false;
  $('btnHome').hidden = false;
  $('btnToggleToc').hidden = false;
  $('topTitle').textContent = book.title;
  $('pageSlider').max = String(book.pages.length);
  $('pageNumInput').max = String(book.pages.length);
  $('pageTotalLabel').textContent = `/ ${book.pages.length}`;
  $('noteDrawer').hidden = true;

  syncViewButtons();
  renderSidebar();
  await renderPages();
}

function syncViewButtons() {
  document.querySelectorAll('[data-view]').forEach((b) => {
    b.classList.toggle('active', b.dataset.view === viewMode);
  });
  $('btnZoomFit').textContent = zoomMode === 'fit' ? '맞춤' : `${zoomPct}%`;
}

function renderSidebar() {
  if (!curBook) return;
  const tocEl = $('tocList');
  tocEl.innerHTML = '';
  const activeToc = currentTocEntry(curBook, curPageIdx);
  if (!curBook.toc || !curBook.toc.length) {
    tocEl.innerHTML = '<p class="muted" style="padding:12px;">등록된 목차가 없습니다.</p>';
  } else {
    for (const item of curBook.toc) {
      const btn = document.createElement('button');
      btn.className = `toc-item level-${item.level || 1}` + (activeToc === item ? ' active' : '');
      btn.innerHTML = `<span>${item.title}</span><span class="toc-pg">${item.page}쪽</span>`;
      btn.onclick = () => goToPage(item.page - 1);
      tocEl.append(btn);
    }
  }

  const bmEl = $('bmList');
  bmEl.innerHTML = '';
  const entries = Object.entries(curBookState.bookmarks || {})
    .map(([k, v]) => ({ idx: Number(k), ...v }))
    .filter((x) => x.bookmarked || (x.note || '').trim())
    .sort((a, b) => a.idx - b.idx);
  $('bmCountBadge').textContent = String(entries.length);

  if (!entries.length) {
    bmEl.innerHTML = '<p class="muted" style="padding:12px;">북마크나 메모가 있는 쪽이 없습니다.</p>';
  } else {
    for (const it of entries) {
      const btn = document.createElement('button');
      btn.className = 'toc-item' + (it.idx === curPageIdx ? ' active' : '');
      const preview = (it.note || '').trim().slice(0, 28);
      btn.innerHTML = `<span>${it.bookmarked ? '★ ' : '✎ '}${it.idx + 1}쪽${preview ? ' · ' + preview : ''}</span>`;
      btn.onclick = () => goToPage(it.idx);
      bmEl.append(btn);
    }
  }
}

async function makePageFrame(pageIdx) {
  const pg = curBook.pages[pageIdx];
  const blob = await getPageBlob(db, curBook.id, pg.file);
  const url = URL.createObjectURL(blob);
  activeUrls.push(url);

  const frame = document.createElement('div');
  frame.className = 'page-frame';
  frame.dataset.pageIdx = String(pageIdx);

  const img = document.createElement('img');
  img.src = url;
  img.alt = `${curBook.title} ${pageIdx + 1}쪽`;
  img.decoding = 'async';

  const stageW = Math.max(320, $('stageWrap').clientWidth - 44);
  if (zoomMode === 'fit') {
    const targetW = viewMode === 'double' ? Math.floor((stageW - 16) / 2) : Math.min(stageW, 960);
    img.style.width = `${targetW}px`;
  } else {
    const baseW = viewMode === 'double' ? Math.floor((stageW - 16) / 2) : Math.min(stageW, 920);
    img.style.width = `${Math.round(baseW * (zoomPct / 100))}px`;
  }

  const tag = document.createElement('span');
  tag.className = 'page-tag';
  tag.textContent = pg.label ? `${pageIdx + 1}쪽 (${pg.label})` : `${pageIdx + 1}쪽`;

  frame.append(img, tag);
  return frame;
}

async function renderPages() {
  if (!curBook) return;
  revokeUrls();
  const stage = $('pageStage');
  stage.innerHTML = '';
  stage.className = `page-stage mode-${viewMode}`;

  if (viewMode === 'single') {
    stage.append(await makePageFrame(curPageIdx));
  } else if (viewMode === 'double') {
    stage.append(await makePageFrame(curPageIdx));
    if (curPageIdx + 1 < curBook.pages.length) {
      stage.append(await makePageFrame(curPageIdx + 1));
    }
  } else {
    // Scroll window: render 7 pages around curPageIdx for smooth scrolling without RAM blowup
    const lo = Math.max(0, curPageIdx - 2);
    const hi = Math.min(curBook.pages.length - 1, curPageIdx + 5);
    for (let i = lo; i <= hi; i++) {
      stage.append(await makePageFrame(i));
    }
  }

  $('stageWrap').scrollTop = 0;
  updateFooterAndNote();
  curBookState.lastPage = curPageIdx;
  await setState(db, `book:${curBook.id}`, curBookState);
}

function updateFooterAndNote() {
  if (!curBook) return;
  const total = curBook.pages.length;
  $('pageSlider').value = String(curPageIdx + 1);
  $('pageNumInput').value = String(curPageIdx + 1);
  $('btnPrev').disabled = curPageIdx <= 0;
  const step = viewMode === 'double' ? 2 : 1;
  $('btnNext').disabled = curPageIdx + step >= total;

  const toc = currentTocEntry(curBook, curPageIdx);
  $('chapterLabel').textContent = toc ? toc.title : '';

  const bm = curBookState.bookmarks[curPageIdx] || {};
  $('btnBookmark').classList.toggle('active', !!bm.bookmarked);
  $('btnBookmark').textContent = bm.bookmarked ? '★ 북마크됨' : '☆ 북마크';
  $('btnToggleNote').classList.toggle('active', !!(bm.note || '').trim());
  $('notePageTitle').textContent = `${curPageIdx + 1}쪽 메모`;
  $('noteInput').value = bm.note || '';
  renderSidebar();
}

async function goToPage(idx) {
  if (!curBook) return;
  const clamped = Math.max(0, Math.min(curBook.pages.length - 1, idx));
  if (clamped === curPageIdx && $('pageStage').children.length > 0) return;
  curPageIdx = clamped;
  await renderPages();
}

async function handleImportZips(files) {
  if (!files || !files.length) return;
  const badge = $('statusBadge');
  badge.hidden = false;
  let imported = 0;
  try {
    for (const f of files) {
      badge.textContent = `읽는 중: ${f.name}`;
      const { book, entries } = await readTheoryZip(f);
      await saveBookPackage(db, book, entries, (done, total) => {
        badge.textContent = `저장 중 (${done}/${total}쪽): ${book.title}`;
      });
      imported++;
    }
    showToast(`이론 교재 ${imported}권 가져오기 완료`);
    await renderLibrary();
  } catch (err) {
    alert(`가져오기 실패: ${err.message}`);
  } finally {
    badge.hidden = true;
    $('fileInputZip').value = '';
  }
}

function bindEvents() {
  $('btnHome').onclick = () => renderLibrary();
  $('btnToggleToc').onclick = () => { $('tocSidebar').classList.toggle('collapsed'); if (zoomMode === 'fit' && curBook) renderPages(); };
  $('btnDark').onclick = async () => {
    const isDark = document.body.classList.toggle('dark');
    $('btnDark').textContent = isDark ? '라이트' : '다크';
    await savePrefs();
  };

  $('btnImport').onclick = () => $('fileInputZip').click();
  $('fileInputZip').onchange = (e) => handleImportZips([...e.target.files]);

  $('btnExportState').onclick = async () => {
    const payload = await exportAllState(db);
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `theory-viewer-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    showToast('북마크·메모 백업 파일을 내려받았습니다.');
  };
  $('btnImportState').onclick = () => $('fileInputState').click();
  $('fileInputState').onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const payload = JSON.parse(await f.text());
      await importAllState(db, payload);
      showToast('북마크·메모 백업을 복원했습니다.');
      await renderLibrary();
    } catch (err) {
      alert(`복원 실패: ${err.message}`);
    } finally {
      $('fileInputState').value = '';
    }
  };

  document.querySelectorAll('[data-view]').forEach((btn) => {
    btn.onclick = async () => {
      viewMode = btn.dataset.view;
      syncViewButtons();
      await savePrefs();
      await renderPages();
    };
  });

  $('btnZoomOut').onclick = async () => {
    zoomMode = 'custom';
    zoomPct = Math.max(50, zoomPct - 15);
    syncViewButtons();
    await savePrefs();
    await renderPages();
  };
  $('btnZoomIn').onclick = async () => {
    zoomMode = 'custom';
    zoomPct = Math.min(220, zoomPct + 15);
    syncViewButtons();
    await savePrefs();
    await renderPages();
  };
  $('btnZoomFit').onclick = async () => {
    zoomMode = 'fit';
    zoomPct = 100;
    syncViewButtons();
    await savePrefs();
    await renderPages();
  };

  $('btnBookmark').onclick = async () => {
    if (!curBook) return;
    const prev = curBookState.bookmarks[curPageIdx] || { bookmarked: false, note: '' };
    curBookState.bookmarks[curPageIdx] = { ...prev, bookmarked: !prev.bookmarked, updated: Date.now() };
    await setState(db, `book:${curBook.id}`, curBookState);
    updateFooterAndNote();
    showToast(curBookState.bookmarks[curPageIdx].bookmarked ? `${curPageIdx + 1}쪽 북마크 추가` : `${curPageIdx + 1}쪽 북마크 해제`, 1400);
  };

  $('btnToggleNote').onclick = () => {
    $('noteDrawer').hidden = !$('noteDrawer').hidden;
    if (zoomMode === 'fit' && curBook) renderPages();
    if (!$('noteDrawer').hidden) $('noteInput').focus();
  };
  $('btnCloseNote').onclick = () => { $('noteDrawer').hidden = true; if (zoomMode === 'fit' && curBook) renderPages(); };
  window.addEventListener('resize', () => { if (zoomMode === 'fit' && curBook) renderPages(); });

  let noteSaveTimer = null;
  $('noteInput').oninput = () => {
    if (!curBook) return;
    clearTimeout(noteSaveTimer);
    $('noteSavedHint').textContent = '저장 중...';
    noteSaveTimer = setTimeout(async () => {
      const prev = curBookState.bookmarks[curPageIdx] || { bookmarked: false, note: '' };
      curBookState.bookmarks[curPageIdx] = { ...prev, note: $('noteInput').value, updated: Date.now() };
      await setState(db, `book:${curBook.id}`, curBookState);
      $('noteSavedHint').textContent = '자동 저장됨';
      updateFooterAndNote();
    }, 350);
  };
  $('btnClearNote').onclick = async () => {
    if (!curBook) return;
    const prev = curBookState.bookmarks[curPageIdx] || { bookmarked: false, note: '' };
    curBookState.bookmarks[curPageIdx] = { ...prev, note: '', updated: Date.now() };
    await setState(db, `book:${curBook.id}`, curBookState);
    $('noteInput').value = '';
    updateFooterAndNote();
  };

  document.querySelectorAll('.stab').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('.stab').forEach((x) => x.classList.remove('active'));
      btn.classList.add('active');
      const isToc = btn.dataset.stab === 'toc';
      $('tocList').hidden = !isToc;
      $('bmList').hidden = isToc;
    };
  });

  $('btnPrev').onclick = () => goToPage(curPageIdx - (viewMode === 'double' ? 2 : 1));
  $('btnNext').onclick = () => goToPage(curPageIdx + (viewMode === 'double' ? 2 : 1));
  $('pageSlider').oninput = (e) => goToPage(Number(e.target.value) - 1);
  $('pageNumInput').onchange = (e) => goToPage(Number(e.target.value) - 1);

  document.addEventListener('keydown', (e) => {
    if (e.target.matches('input, textarea')) return;
    if (e.key === 'd' || e.key === 'D') { $('btnDark').click(); return; }
    if (!curBook) return;
    if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); $('btnNext').click(); }
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); $('btnPrev').click(); }
    else if (e.key === 'Home') { e.preventDefault(); goToPage(0); }
    else if (e.key === 'End') { e.preventDefault(); goToPage(curBook.pages.length - 1); }
    else if (e.key === 'b' || e.key === 'B') { $('btnBookmark').click(); }
    else if (e.key === 'm' || e.key === 'M') { $('btnToggleToc').click(); }
    else if (e.key === '+' || e.key === '=') { $('btnZoomIn').click(); }
    else if (e.key === '-') { $('btnZoomOut').click(); }
    else if (e.key === '0') { $('btnZoomFit').click(); }
  });
}

(async function init() {
  db = await openTheoryDB();
  await loadPrefs();
  bindEvents();
  await renderLibrary();
  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    navigator.serviceWorker.register('./sw.js').catch(() => {});
  }
})();

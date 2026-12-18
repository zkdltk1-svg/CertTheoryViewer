'use strict';

let db = null;
let books = [];
let certFilter = '전체';
let curBook = null;
let curBookState = null; // { lastPage, bookmarks: { [idx]: { bookmarked, updated } } }
let curPageIdx = 0;      // 0-based
let viewMode = 'single'; // single | double | scroll
let zoomMode = 'fit';    // fit | fit-height | custom
let zoomPct = 100;
let activeUrls = [];
let toastTimer = null;
let renderGen = 0;
let scrollObserver = null;
let loadedScrollMap = new Map(); // pageIdx -> { url, frame }
let scrollBookId = null;
let scrollRaf = 0;
let savePageTimer = null;
let programmaticScrollTarget = null;
let resizeTimer = null;

function isOverlayLayout() {
  return window.innerWidth <= 1180;
}

function syncDrawerBackdrop() {
  const tocOpen = !$('tocSidebar').classList.contains('collapsed');
  $('btnToggleToc').classList.toggle('active', tocOpen);
  $('drawerBackdrop').hidden = !(isOverlayLayout() && tocOpen);
}

function closeAllDrawers() {
  $('tocSidebar').classList.add('collapsed');
  syncDrawerBackdrop();
}

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 2600) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

function revokeUrls() {
  if (scrollObserver) {
    scrollObserver.disconnect();
    scrollObserver = null;
  }
  for (const entry of loadedScrollMap.values()) {
    URL.revokeObjectURL(entry.url);
  }
  loadedScrollMap.clear();
  scrollBookId = null;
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
  renderGen++;
  pdfReader.close();
  $('pageStage').replaceChildren();
  revokeUrls();
  if (curBook) highlighter.cancel();
  curBook = null;
  document.body.classList.remove('in-reader');
  $('libraryView').hidden = false;
  $('readerView').hidden = true;
  $('readerFooter').hidden = true;
  $('readerControls').hidden = true;
  $('btnHome').hidden = true;
  $('btnToggleToc').hidden = true;
  document.querySelectorAll('.reader-only').forEach((el) => { el.hidden = true; });
  closeAllDrawers();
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

    const card = document.createElement('article');
    card.className = 'book-card';
    card.innerHTML = `
      <span class="book-badge">${b.certificate || '이론'} · ${b.preset === 'phone-scan' ? '보정판' : '원본판'}</span>
      <h3 class="book-title"></h3>
      <div class="book-meta">
        <span>총 ${b.pages.length}쪽</span>
        <span>최근 ${last + 1}쪽 (${pct}%)</span>
        <span>북마크 ${bmCount}</span>
      </div>
      <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
      <div class="book-actions">
        <button class="btn-open">${last > 0 ? `${last + 1}쪽 이어서 보기` : '읽기 시작'}</button>
        <button class="btn-del" title="교재 삭제">삭제</button>
      </div>
    `;
    card.querySelector('.book-title').textContent = b.title;
    card.querySelector('.btn-open').onclick = async () => {
      grid.inert = true;
      try { await openBook(b); }
      catch (err) { alert(err.message); await renderLibrary(); }
      finally { grid.inert = false; }
    };
    card.querySelector('.btn-del').onclick = async () => {
      if (!confirm(`"${b.title}" 교재를 서재에서 삭제할까요?\n(원본 파일은 삭제되지 않습니다.)`)) return;
      await deleteBook(db, b);
      showToast('교재를 삭제했습니다.');
      renderLibrary();
    };
    grid.append(card);
  }
}

async function openBook(book) {
  highlighter.reset();
  const pdf = book.preset === 'pdf';
  if (pdf) await pdfReader.open(db, book);
  $('pdfTab').hidden = !pdf;
  $('query').value = '';
  $('searchHits').replaceChildren();
  $('searchStatus').textContent = '문자 정보가 있는 PDF에서 검색할 수 있습니다.';
  document.querySelector('[data-stab="toc"]').click();
  curBook = book;
  curBookState = await getState(db, `book:${book.id}`, defaultBookState());
  if (!curBookState.bookmarks) curBookState.bookmarks = {};
  curPageIdx = Math.max(0, Math.min(book.pages.length - 1, curBookState.lastPage || 0));

  document.body.classList.add('in-reader');
  $('libraryView').hidden = true;
  $('readerView').hidden = false;
  $('readerFooter').hidden = false;
  $('readerControls').hidden = false;
  $('btnHome').hidden = false;
  $('btnToggleToc').hidden = false;
  document.querySelectorAll('.reader-only').forEach((el) => { el.hidden = false; });
  $('topTitle').textContent = book.title;
  $('pageSlider').max = String(book.pages.length);
  $('pageNumInput').max = String(book.pages.length);
  $('pageTotalLabel').textContent = `/ ${book.pages.length}`;
  closeAllDrawers();

  syncViewButtons();
  renderSidebar();
  await renderPages();
}

function syncViewButtons() {
  document.querySelectorAll('[data-view]').forEach((b) => {
    b.classList.toggle('active', b.dataset.view === viewMode);
  });
  $('btnZoomFit').classList.toggle('active', zoomMode === 'fit');
  $('btnZoomFit').textContent = zoomMode === 'custom' ? `${zoomPct}%` : '폭맞춤';
  $('btnZoomFitHeight').classList.toggle('active', zoomMode === 'fit-height');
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
      btn.innerHTML = `<span></span><span class="toc-pg">${item.page}쪽</span>`;
      btn.firstElementChild.textContent = item.title;
      btn.onclick = () => { if (isOverlayLayout()) closeAllDrawers(); goToPage(item.page - 1); };
      tocEl.append(btn);
    }
  }

  const bmEl = $('bmList');
  bmEl.innerHTML = '';
  const entries = Object.entries(curBookState.bookmarks || {})
    .map(([k, v]) => ({ idx: Number(k), ...v }))
    .filter((x) => x.bookmarked)
    .sort((a, b) => a.idx - b.idx);
  $('bmCountBadge').textContent = String(entries.length);

  if (!entries.length) {
    bmEl.innerHTML = '<p class="muted" style="padding:12px;">북마크가 있는 쪽이 없습니다.</p>';
  } else {
    for (const it of entries) {
      const btn = document.createElement('button');
      btn.className = 'toc-item' + (it.idx === curPageIdx ? ' active' : '');
      btn.textContent = '★ ' + (it.idx + 1) + '쪽';
      btn.onclick = () => { if (isOverlayLayout()) closeAllDrawers(); goToPage(it.idx); };
      bmEl.append(btn);
    }
  }
}

function computePageSize(pg) {
  const wrap = $('stageWrap');
  const cs = getComputedStyle(wrap);
  const padX = (parseFloat(cs.paddingLeft) || 12) + (parseFloat(cs.paddingRight) || 12);
  const padY = (parseFloat(cs.paddingTop) || 12) + (parseFloat(cs.paddingBottom) || 12);
  const gapPx = window.innerWidth <= 560 ? 6 : window.innerWidth <= 820 ? 8 : 12;
  const stageW = Math.max(240, wrap.clientWidth - padX - 4);
  const stageH = Math.max(240, wrap.clientHeight - padY - 4);
  const ar = (pg && pg.w && pg.h) ? (pg.w / pg.h) : (1450 / 2081);

  if (zoomMode === 'fit-height') {
    let h = stageH;
    let w = Math.round(h * ar);
    const maxW = viewMode === 'double' ? Math.floor((stageW - gapPx) / 2) : stageW;
    if (w > maxW) {
      w = maxW;
      h = Math.round(w / ar);
    }
    return { w: Math.max(120, w), h: Math.max(160, h) };
  }

  if (zoomMode === 'fit') {
    const w = viewMode === 'double' ? Math.floor((stageW - gapPx) / 2) : Math.min(stageW, 980);
    return { w: Math.max(120, w), h: Math.max(160, Math.round(w / ar)) };
  }

  const baseW = viewMode === 'double' ? Math.floor((stageW - gapPx) / 2) : Math.min(stageW, 920);
  const w = Math.max(120, Math.round(baseW * (zoomPct / 100)));
  return { w, h: Math.max(160, Math.round(w / ar)) };
}

function createPlaceholderFrame(pageIdx) {
  const pg = curBook.pages[pageIdx];
  const { w, h } = computePageSize(pg);
  const frame = document.createElement('div');
  frame.className = 'page-frame placeholder';
  frame.dataset.pageIdx = String(pageIdx);
  frame.style.width = `${w}px`;
  frame.style.height = `${h}px`;

  const tag = document.createElement('span');
  tag.className = 'page-tag';
  tag.textContent = pg.label ? `${pageIdx + 1}쪽 (${pg.label})` : `${pageIdx + 1}쪽`;
  frame.append(tag);
  return frame;
}

async function fillFrame(frame, index, gen, scroll) {
  const book = curBook;
  const valid = () => gen === renderGen && book === curBook &&
    (!scroll || book.preset !== 'pdf' || Math.abs(index - curPageIdx) <= 4 ||
      frame.getBoundingClientRect().bottom >= 0 && frame.getBoundingClientRect().top <= innerHeight);
  try {
    const blob = book.preset === 'pdf'
      ? await pdfReader.render(index, parseFloat(frame.style.width), valid)
      : await getPageBlob(db, book.id, book.pages[index].file);
    if (!blob || !valid()) return;
    const url = URL.createObjectURL(blob);
    if (scroll) loadedScrollMap.set(index, { url, frame });
    else activeUrls.push(url);
    const img = document.createElement('img');
    img.src = url;
    img.alt = book.title + ' ' + (index + 1) + '쪽';
    img.decoding = 'async';
    frame.classList.remove('placeholder');
    frame.prepend(img);
    highlighter.mount(frame, index);
  } catch (err) {
    if (valid()) showToast((index + 1) + '쪽을 표시하지 못했습니다. ' + err.message);
  }
}

async function makePageFrame(pageIdx) {
  const frame = createPlaceholderFrame(pageIdx);
  await fillFrame(frame, pageIdx, renderGen, false);
  return frame;
}

async function loadScrollPage(pageIdx, gen) {
  if (!curBook || gen !== renderGen || viewMode !== 'scroll' || loadedScrollMap.has(pageIdx)) return;
  const frame = $('pageStage').children[pageIdx];
  if (!frame || frame.dataset.loading) return;
  frame.dataset.loading = '1';
  try { await fillFrame(frame, pageIdx, gen, true); }
  finally { delete frame.dataset.loading; }
}

function pruneScrollMemory(centerIdx) {
  const keepRadius = curBook?.preset === 'pdf' ? 4 : 14;
  for (const [idx, entry] of loadedScrollMap.entries()) {
    if (Math.abs(idx - centerIdx) > keepRadius) {
      const img = entry.frame.querySelector('img');
      if (img) img.remove();
      entry.frame.querySelector(".ink")?.remove();
      entry.frame.classList.add('placeholder');
      URL.revokeObjectURL(entry.url);
      loadedScrollMap.delete(idx);
    }
  }
}

function scrollToScrollFrame(idx) {
  const stage = $('pageStage');
  const frame = stage.children[idx];
  if (!frame) return;
  const targetTop = Math.max(0, frame.offsetTop - 8);
  programmaticScrollTarget = targetTop;
  $('stageWrap').scrollTop = targetTop;
}

function scheduleSaveLastPage(idx) {
  if (!curBook) return;
  curBookState.lastPage = idx;
  clearTimeout(savePageTimer);
  savePageTimer = setTimeout(() => {
    if (curBook) setState(db, `book:${curBook.id}`, curBookState).catch(() => {});
  }, 350);
}

function syncScrollCurrentPage() {
  if (!curBook || viewMode !== 'scroll') return;
  const wrap = $('stageWrap');
  if (programmaticScrollTarget !== null) {
    const isSame = Math.abs(wrap.scrollTop - programmaticScrollTarget) <= 4;
    programmaticScrollTarget = null;
    if (isSame) return;
  }
  const frames = $('pageStage').children;
  if (!frames.length) return;

  const probeY = wrap.scrollTop + Math.min(220, wrap.clientHeight * 0.25);
  // Binary search for frame covering probeY
  let lo = 0;
  let hi = frames.length - 1;
  let found = 0;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const top = frames[mid].offsetTop;
    const bottom = top + frames[mid].offsetHeight;
    if (probeY < top) {
      hi = mid - 1;
    } else if (probeY > bottom) {
      found = mid;
      lo = mid + 1;
    } else {
      found = mid;
      break;
    }
  }
  // If scrolled to the very bottom, snap to last page
  if (wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 12) {
    found = frames.length - 1;
  }

  if (found !== curPageIdx) {
    curPageIdx = found;
    updateFooter();
    scheduleSaveLastPage(curPageIdx);
  }
  const gen = renderGen;
  loadScrollPage(found, gen);
  loadScrollPage(found + 1, gen);
  loadScrollPage(found - 1, gen);
  pruneScrollMemory(found);
}

async function renderPages() {
  highlighter.cancel();
  if (!curBook) return;
  const myGen = ++renderGen;
  revokeUrls();
  const stage = $('pageStage');
  stage.innerHTML = '';
  stage.className = `page-stage mode-${viewMode}`;

  if (viewMode === 'single') {
    const f = await makePageFrame(curPageIdx);
    if (myGen !== renderGen) return;
    stage.append(f);
    $('stageWrap').scrollTop = 0;
  } else if (viewMode === 'double') {
    const f1 = await makePageFrame(curPageIdx);
    if (myGen !== renderGen) return;
    stage.append(f1);
    if (curPageIdx + 1 < curBook.pages.length) {
      const f2 = await makePageFrame(curPageIdx + 1);
      if (myGen !== renderGen) return;
      stage.append(f2);
    }
    $('stageWrap').scrollTop = 0;
  } else {
    // Full-book virtualized continuous scroll: all pages 1..N present with exact aspect placeholders
    scrollBookId = curBook.id;
    const frag = document.createDocumentFragment();
    for (let i = 0; i < curBook.pages.length; i++) {
      frag.append(createPlaceholderFrame(i));
    }
    stage.append(frag);

    scrollObserver = new IntersectionObserver(
      (entries) => {
        if (myGen !== renderGen) return;
        for (const entry of entries) {
          if (entry.isIntersecting) {
            const idx = Number(entry.target.dataset.pageIdx);
            loadScrollPage(idx, myGen);
          }
        }
      },
      { root: $('stageWrap'), rootMargin: '1400px 0px' }
    );
    for (const child of stage.children) {
      scrollObserver.observe(child);
    }

    scrollToScrollFrame(curPageIdx);
    await Promise.all([
      loadScrollPage(curPageIdx, myGen),
      loadScrollPage(curPageIdx + 1, myGen),
      loadScrollPage(curPageIdx - 1, myGen),
    ]);
  }

  if (myGen !== renderGen || !curBook) return;
  updateFooter();
  curBookState.lastPage = curPageIdx;
  await setState(db, `book:${curBook.id}`, curBookState);
}

function updateFooter() {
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
  const bmIco = $('btnBookmark').querySelector('.btn-ico');
  const bmLbl = $('btnBookmark').querySelector('.btn-lbl');
  if (bmIco) bmIco.textContent = bm.bookmarked ? '★' : '☆';
  if (bmLbl) bmLbl.textContent = bm.bookmarked ? ' 북마크됨' : ' 북마크';
  renderSidebar();
}

async function goToPage(idx) {
  if (!curBook) return;
  const clamped = Math.max(0, Math.min(curBook.pages.length - 1, idx));
  if (viewMode === 'scroll' && scrollBookId === curBook.id && $('pageStage').children.length === curBook.pages.length) {
    curPageIdx = clamped;
    scrollToScrollFrame(clamped);
    const gen = renderGen;
    await Promise.all([
      loadScrollPage(clamped, gen),
      loadScrollPage(clamped + 1, gen),
      loadScrollPage(clamped - 1, gen),
    ]);
    if (gen !== renderGen || !curBook) return;
    pruneScrollMemory(clamped);
    updateFooter();
    scheduleSaveLastPage(clamped);
    return;
  }
  if (clamped === curPageIdx && $('pageStage').children.length > 0) return;
  curPageIdx = clamped;
  await renderPages();
}

async function handleImportBooks(files) {
  if (!files || !files.length) return;
  const badge = $('statusBadge');
  badge.hidden = false;
  $('btnImport').disabled = true;
  let imported = 0;
  try {
    for (const f of files) {
      badge.textContent = `읽는 중: ${f.name}`;
      // iPad file providers may supply an empty or incorrect MIME type.
      const header = await f.slice(0, 1024).text();
      const zip = header.startsWith('PK\x03\x04');
      if (!zip && header.includes('%PDF-')) {
        await pdfReader.importFile(db, f, (n, total) => {
          badge.textContent = 'PDF 확인 중 · ' + n + '/' + total + '쪽';
        });
        imported++;
        continue;
      }
      if (!zip) {
        throw new Error(f.name + ' · PDF 또는 이론팩 ZIP 형식을 확인할 수 없습니다.');
      }
      const { book, entries } = await readTheoryZip(f);
      await saveBookPackage(db, book, entries, (done, total) => {
        badge.textContent = `저장 중 (${done}/${total}쪽): ${book.title}`;
      });
      imported++;
    }
    showToast(`이론 교재 ${imported}권 가져오기 완료`);
  } catch (err) {
    alert(`가져오기 실패: ${err.message}`);
  } finally {
    badge.hidden = true;
    $('btnImport').disabled = false;
    $('fileInputZip').value = '';
    if (imported) { certFilter = '전체'; await renderLibrary(); }
  }
}

function bindEvents() {
  const fullscreen = $('btnFullscreen');
  if (document.fullscreenEnabled && document.documentElement.requestFullscreen) {
    fullscreen.hidden = false;
    document.addEventListener('fullscreenchange', () => {
      fullscreen.textContent = document.fullscreenElement ? '화면 복귀' : '전체화면';
    });
    fullscreen.onclick = async () => {
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await document.documentElement.requestFullscreen();
      } catch {
        showToast('전체화면을 열 수 없습니다. 홈 화면에 추가해 실행해 보세요.');
      }
    };
  }

  $('btnHome').onclick = () => renderLibrary();
  $('btnToggleToc').onclick = () => {
    $('tocSidebar').classList.toggle('collapsed');
    syncDrawerBackdrop();
    if (!isOverlayLayout() && (zoomMode === 'fit' || zoomMode === 'fit-height') && curBook) renderPages();
  };
  $('btnCloseToc').onclick = () => {
    $('tocSidebar').classList.add('collapsed');
    syncDrawerBackdrop();
    if (!isOverlayLayout() && (zoomMode === 'fit' || zoomMode === 'fit-height') && curBook) renderPages();
  };
  $('drawerBackdrop').onclick = () => closeAllDrawers();
  $('btnDark').onclick = async () => {
    const isDark = document.body.classList.toggle('dark');
    $('btnDark').textContent = isDark ? '라이트' : '다크';
    await savePrefs();
  };

  $('btnImport').onclick = () => $('fileInputZip').click();
  $('fileInputZip').onchange = (e) => handleImportBooks([...e.target.files]);

  $('btnExportState').onclick = async () => {
    const payload = await exportAllState(db);
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `theory-viewer-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    showToast('북마크·필기·형광펜 백업 파일을 내려받았습니다.');
  };
  $('btnImportState').onclick = () => $('fileInputState').click();
  $('fileInputState').onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const payload = JSON.parse(await f.text());
      await importAllState(db, payload);
      showToast('북마크·필기·형광펜 백업을 복원했습니다.');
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
  $('btnZoomFitHeight').onclick = async () => {
    zoomMode = 'fit-height';
    zoomPct = 100;
    syncViewButtons();
    await savePrefs();
    await renderPages();
  };

  $('stageWrap').addEventListener('scroll', () => {
    if (viewMode !== 'scroll' || !curBook) return;
    if (scrollRaf) return;
    scrollRaf = requestAnimationFrame(() => {
      scrollRaf = 0;
      syncScrollCurrentPage();
    });
  }, { passive: true });

  $('btnBookmark').onclick = async () => {
    if (!curBook) return;
    const prev = curBookState.bookmarks[curPageIdx] || { bookmarked: false };
    curBookState.bookmarks[curPageIdx] = { ...prev, bookmarked: !prev.bookmarked, updated: Date.now() };
    await setState(db, `book:${curBook.id}`, curBookState);
    updateFooter();
    showToast(curBookState.bookmarks[curPageIdx].bookmarked ? `${curPageIdx + 1}쪽 북마크 추가` : `${curPageIdx + 1}쪽 북마크 해제`, 1400);
  };

  // Automatically re-fit on Fold 7 fold/unfold, iPad rotation, or Split View resize
  const handleStageResize = () => {
    syncDrawerBackdrop();
    if (!curBook) return;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (curBook && (zoomMode === 'fit' || zoomMode === 'fit-height')) renderPages();
    }, 90);
  };
  if (typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(handleStageResize).observe($('stageWrap'));
  } else {
    window.addEventListener('resize', handleStageResize);
  }

  // Touch horizontal swipe for 1-page / 2-page modes (disabled when zoomed horizontally)
  let touchStartX = 0;
  let touchStartY = 0;
  let touchActive = false;
  $('stageWrap').addEventListener('touchstart', (e) => {
    if (highlighter.blocksSwipe(e)) { touchActive = false; return; }
    if (e.touches.length !== 1 || viewMode === 'scroll') { touchActive = false; return; }
    touchStartX = e.touches[0].clientX;
    touchStartY = e.touches[0].clientY;
    touchActive = true;
  }, { passive: true });
  $('stageWrap').addEventListener('touchend', (e) => {
    if (highlighter.blocksSwipe(e)) { touchActive = false; return; }
    if (!touchActive || !curBook || viewMode === 'scroll') return;
    touchActive = false;
    const wrap = $('stageWrap');
    if (wrap.scrollWidth > wrap.clientWidth + 8) return; // user is panning zoomed page
    const t = e.changedTouches[0];
    const dx = t.clientX - touchStartX;
    const dy = t.clientY - touchStartY;
    if (Math.abs(dx) >= 60 && Math.abs(dx) > Math.abs(dy) * 1.6) {
      const step = viewMode === 'double' ? 2 : 1;
      if (dx < 0) goToPage(curPageIdx + step);
      else goToPage(curPageIdx - step);
    }
  }, { passive: true });

  document.querySelectorAll('.stab').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('.stab').forEach((x) => x.classList.remove('active'));
      btn.classList.add('active');
      const isToc = btn.dataset.stab === 'toc';
      $('tocList').hidden = !isToc;
      $('bmList').hidden = btn.dataset.stab !== 'bookmarks';
      $('pdfSearch').hidden = btn.dataset.stab !== 'search';
    };
  });

  $('searchForm').onsubmit = async e => {
    e.preventDefault();
    const hits = $('searchHits'), status = $('searchStatus');
    if (!$('query').value.trim()) return;
    hits.replaceChildren();
    status.textContent = '검색 중…';
    try {
      await pdfReader.search($('query').value, (n, total, hit, count) => {
        status.textContent = n === total ? count + '개 쪽에서 찾음' : n + '/' + total + '쪽 검색 중';
        if (!hit) return;
        const btn = document.createElement('button');
        btn.className = 'toc-item';
        btn.textContent = n + '쪽';
        btn.onclick = () => { if (isOverlayLayout()) closeAllDrawers(); goToPage(n - 1); };
        hits.append(btn);
      });
    } catch { status.textContent = '본문을 검색할 수 없습니다.'; }
  };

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
    else if (e.key === 'h' || e.key === 'H') { $('btnZoomFitHeight').click(); }
  });
}

(async function init() {
  db = await openTheoryDB();
  await loadPrefs();
  bindEvents();
  await renderLibrary();
  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' }).catch(() => {});
  }
})();

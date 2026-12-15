// Store strokes in page units (1000 units wide), independent of display zoom.
const highlighter = (() => {
  const ns = 'http://www.w3.org/2000/svg';
  const colors = [...document.querySelectorAll('#inkBar [data-color]')];
  const history = [];
  let color = colors[0].dataset.color;
  let active = null;
  let erase = false;
  let straight = true;

  function cancel() {
    active?.line.remove();
    active = null;
  }

  function visible(show) {
    cancel();
    document.body.classList.toggle('ink-hidden', !show);
    $('inkVisible').textContent = show ? '숨기기' : '표시';
  }

  function toggle(open) {
    cancel();
    $('inkBar').hidden = !open;
    $('inkToggle').setAttribute('aria-expanded', open);
    document.body.classList.toggle('inking', open);
    if (open) visible(true);
  }

  function select(next, deleting) {
    visible(true);
    color = next;
    erase = deleting;
    $('inkErase').setAttribute('aria-pressed', erase);
    for (const btn of colors) btn.setAttribute('aria-pressed', !erase && btn.dataset.color === color);
  }

  for (const btn of colors) {
    btn.style.background = btn.dataset.color;
    btn.onclick = () => select(btn.dataset.color, false);
  }
  $('inkToggle').onclick = () => toggle($('inkBar').hidden);
  $('inkClose').onclick = () => toggle(false);
  $('inkVisible').onclick = () => visible(document.body.classList.contains('ink-hidden'));
  $('inkErase').onclick = () => select(color, !erase);
  $('inkStraight').onclick = () => {
    straight = !straight;
    $('inkStraight').setAttribute('aria-pressed', straight);
  };

  function save() {
    $('inkUndo').disabled = !history.length;
    setState(db, 'book:' + curBook.id, curBookState)
      .catch(() => showToast('형광펜 저장 실패 · 기기 저장 공간을 확인하세요.'));
  }

  function edit(page, index, stroke, deleting) {
    const pages = curBookState.highlights ??= {};
    const strokes = pages[page] ??= [];
    strokes.splice(index, deleting ? 1 : 0, ...(deleting ? [] : [stroke]));
    const svg = $('pageStage').querySelector('[data-page-idx="' + page + '"] .ink');
    if (svg) paint(svg, strokes);
    save();
  }

  function change(page, index, stroke, deleting) {
    history.push({ page, index, stroke, deleting });
    if (history.length > 100) history.shift();
    edit(page, index, stroke, deleting);
  }

  $('inkUndo').onclick = () => {
    visible(true);
    const action = history.pop();
    if (!action) return;
    const { page, index, stroke, deleting } = action;
    edit(page, index, stroke, !deleting);
    showToast((page + 1) + '쪽 형광펜 작업 취소');
  };

  function draw(svg, stroke) {
    const line = document.createElementNS(ns, 'polyline');
    line.setAttribute('stroke', stroke.color);
    line.setAttribute('stroke-width', stroke.width);
    line.setAttribute('points', stroke.points.join(' '));
    svg.append(line);
    return line;
  }

  function paint(svg, strokes) {
    svg.replaceChildren();
    for (const stroke of strokes) draw(svg, stroke);
  }

  function sample(e) {
    const { svg, stroke, line } = active;
    const rect = svg.getBoundingClientRect();
    const x = Math.round((e.clientX - rect.left) * 1000 / rect.width);
    const y = Math.round((e.clientY - rect.top) * svg.viewBox.baseVal.height / rect.height);
    const points = stroke.points;
    if (points.length && points.at(-1)[0] === x && points.at(-1)[1] === y) return;
    points.push([x, y]);
    line.setAttribute('points', points.join(' '));
  }

  function finish(e) {
    if (active?.id !== e.pointerId) return;
    sample(e);
    const { page, stroke } = active;
    const points = stroke.points;
    const [x, y] = points[0];
    const [end, bottom] = points.at(-1);
    // Only straighten long, nearly horizontal strokes within one line of text.
    if (straight && Math.abs(end - x) >= 80 &&
        points.every(p => Math.abs(p[1] - y) <= stroke.width * 0.6)) {
      const mid = Math.round((y + bottom) / 2);
      stroke.points = [[x, mid], [end, mid]];
    }
    if (points.length === 1) points.push([x + 0.1, y]);
    active = null;
    change(page, curBookState.highlights?.[page]?.length || 0, stroke, false);
  }

  function mount(frame, page) {
    const svg = document.createElementNS(ns, 'svg');
    svg.classList.add('ink');
    const pg = curBook.pages[page];
    const ratio = pg.w && pg.h ? pg.h / pg.w : 2081 / 1450;
    svg.setAttribute('viewBox', '0 0 1000 ' + 1000 * ratio);
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('stroke-opacity', '0.52');
    paint(svg, curBookState.highlights?.[page] || []);
    frame.append(svg);

    svg.onpointerdown = e => {
      if (active || e.pointerType === 'touch' || e.button !== 0) return;
      e.preventDefault();
      if (erase) {
        const index = [...svg.children].indexOf(e.target);
        if (index >= 0) change(page, index, curBookState.highlights[page][index], true);
        return;
      }
      svg.setPointerCapture(e.pointerId);
      const stroke = { color, width: Number($('inkWidth').value), points: [] };
      active = { id: e.pointerId, svg, page, stroke, line: draw(svg, stroke) };
      sample(e);
    };
    svg.onpointermove = e => {
      if (active?.id === e.pointerId) sample(e);
    };
    svg.onpointerup = finish;
    svg.onpointercancel = svg.onlostpointercapture = e => {
      if (active?.id === e.pointerId) cancel();
    };
  }

  // Safari exposes Pencil touches as stylus. Leave finger panning and pinch native.
  function blocksSwipe(e) {
    return !$('inkBar').hidden && !document.body.classList.contains('ink-hidden') && (active !== null ||
      Array.from(e.changedTouches).some(t => t.touchType === 'stylus'));
  }
  $('pageStage').addEventListener('touchstart', e => {
    if (blocksSwipe(e) && e.cancelable) e.preventDefault();
  }, { passive: false });

  function reset() {
    toggle(false);
    visible(true);
    select(color, false);
    history.length = 0;
    $('inkUndo').disabled = true;
  }

  return { mount, cancel, reset, blocksSwipe };
})();

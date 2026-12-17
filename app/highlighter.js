// Store strokes in page units (1000 units wide), independent of display zoom.
const highlighter = (() => {
  const ns = 'http://www.w3.org/2000/svg';
  const colors = [...document.querySelectorAll('#inkBar [data-color]')];
  const history = [];
  const palettes = {
    marker: colors.map(btn => [btn.dataset.color, btn.getAttribute('aria-label')]),
    pen: [['#172033','검정'], ['#d92238','빨강'], ['#175bdd','파랑'], ['#057449','초록']]
  };
  const selected = { marker: 0, pen: 0 };
  const palm = { marker: false, pen: true };
  let tool = 'marker';
  let active = null;
  let erase = false;
  let straight = true;

  const taps = new Map();

  function cancel() {
    taps.clear();
    if (active) finish();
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

  function syncPalm() {
    const locked = palm[tool];
    $('inkPalm').textContent = '팜리젝션 ' + (locked ? 'ON' : 'OFF');
    $('inkPalm').setAttribute('aria-pressed', locked);
    document.body.classList.toggle('palm-lock', locked);
  }

  function select(next, deleting = false) {
    visible(true);
    tool = next;
    erase = deleting;
    $('inkErase').setAttribute('aria-pressed', erase);
    $('inkPen').setAttribute('aria-pressed', !erase && tool === 'pen');
    $('inkMarker').setAttribute('aria-pressed', !erase && tool === 'marker');
    $('inkStraight').hidden = tool === 'pen';
    colors.forEach((btn, i) => {
      const [color, label] = palettes[tool][i];
      btn.style.background = btn.dataset.color = color;
      btn.setAttribute('aria-label', label);
      btn.setAttribute('aria-pressed', !erase && selected[tool] === i);
    });
    syncPalm();
  }

  colors.forEach((btn, i) => {
    btn.onclick = () => { selected[tool] = i; select(tool); };
  });
  $('inkToggle').onclick = () => toggle($('inkBar').hidden);
  $('inkClose').onclick = () => toggle(false);
  $('inkVisible').onclick = () => visible(document.body.classList.contains('ink-hidden'));
  $('inkPen').onclick = () => select('pen');
  $('inkMarker').onclick = () => select('marker');
  $('inkErase').onclick = () => select(tool, !erase);
  $('inkPalm').onclick = () => { palm[tool] = !palm[tool]; syncPalm(); };
  $('inkStraight').onclick = () => {
    straight = !straight;
    $('inkStraight').setAttribute('aria-pressed', straight);
  };

  function save() {
    $('inkUndo').disabled = !history.length;
    setState(db, 'book:' + curBook.id, curBookState)
      .catch(() => showToast('필기 저장 실패 · 기기 저장 공간을 확인하세요.'));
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

  $('inkUndo').title = '교재 위에서 두 손가락으로 짧게 탭해도 실행 취소됩니다.';
  $('inkUndo').onclick = () => {
    visible(true);
    const action = history.pop();
    if (!action) return;
    const { page, index, stroke, deleting } = action;
    edit(page, index, stroke, !deleting);
    showToast((page + 1) + '쪽 필기 작업 취소');
  };

  function draw(svg, stroke) {
    const line = document.createElementNS(ns, 'polyline');
    line.setAttribute('stroke', stroke.color);
    if (stroke.tool === 'pen') line.setAttribute('stroke-opacity', '1');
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
    const point = svg.createSVGPoint();
    point.x = x;
    point.y = y;
    line.points.appendItem(point);
  }

  function finish(e) {
    if (!active) return;
    if (e) sample(e);
    const { page, stroke } = active;
    const points = stroke.points;
    const [x, y] = points[0];
    const [end, bottom] = points.at(-1);
    // Only straighten long, nearly horizontal strokes within one line of text.
    if (stroke.tool !== 'pen' && straight && Math.abs(end - x) >= 80 &&
        points.every(p => Math.abs(p[1] - y) <= stroke.width * 0.6)) {
      const mid = Math.round((y + bottom) / 2);
      stroke.points = [[x, mid], [end, mid]];
    }
    if (points.length === 1) points.push([x + 0.1, y]);
    active = null;
    change(page, curBookState.highlights?.[page]?.length || 0, stroke, false);
  }

  // WebKit may report the same tap through both event families. Consume both
  // candidates together and leave normal scrolling and zooming to the browser.
  function contact(source, phase, id, point, time) {
    if (active || $('inkBar').hidden || document.body.classList.contains('ink-hidden')) {
      taps.clear();
      return;
    }
    let tap = taps.get(source);
    if (phase === 'start') {
      if (!tap || time - tap.start > 400) {
        tap = { start: time, fingers: new Map(), invalid: false };
        taps.set(source, tap);
      }
      if (time - tap.start > 210 || tap.fingers.size >= 2 || tap.fingers.has(id)) {
        tap.invalid = true;
        return;
      }
      tap.fingers.set(id, { x: point.clientX, y: point.clientY });
    }
    const origin = tap?.fingers.get(id);
    if (!origin) return;
    if (phase === 'cancel' || time - tap.start > 400 ||
        Math.hypot(point.clientX - origin.x, point.clientY - origin.y) > 12) tap.invalid = true;
    if (phase !== 'end' && phase !== 'cancel') return;
    origin.up = true;
    if ([...tap.fingers.values()].some(f => !f.up)) return;
    taps.delete(source);
    if (!tap.invalid && tap.fingers.size === 2) {
      taps.clear();
      $('inkUndo').click();
    }
  }

  const stage = $('pageStage');
  for (const [type, phase] of Object.entries({
    pointerdown: 'start', pointermove: 'move', pointerup: 'end', pointercancel: 'cancel'
  })) {
    stage.addEventListener(type, e => {
      if (e.pointerType === 'touch') contact('pointer', phase, e.pointerId, e, e.timeStamp);
    });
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

    function begin(e, id, stylus = null) {
      taps.clear();
      const color = palettes[tool][selected[tool]][0];
      const width = tool === 'pen' ? [2, 3.5, 6][$('inkWidth').selectedIndex] : Number($('inkWidth').value);
      const stroke = { tool, color, width, points: [] };
      active = { id, stylus, svg, page, stroke, line: draw(svg, stroke) };
      sample(e);
    }

    svg.onpointerdown = e => {
      if (e.pointerType === 'touch' || e.button !== 0) return;
      e.preventDefault();
      taps.clear();
      if (active?.svg === svg && active.id === null && e.pointerType === 'pen') {
        active.id = e.pointerId;
        sample(e);
        return;
      }
      finish();
      if (erase) {
        // Enlarge the hit area of thin pen strokes without changing their appearance.
        const matrix = svg.getScreenCTM().inverse();
        const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix);
        const index = [...svg.children].findLastIndex(line => {
          const width = Number(line.getAttribute('stroke-width'));
          line.style.strokeWidth = Math.max(width, 16 * matrix.a);
          const hit = line.isPointInStroke(point);
          line.style.removeProperty('stroke-width');
          return hit;
        });
        if (index >= 0) change(page, index, curBookState.highlights[page][index], true);
        return;
      }
      begin(e, e.pointerId);
      if (e.isTrusted && !svg.hasPointerCapture(e.pointerId)) svg.setPointerCapture(e.pointerId);
    };
    svg.onpointermove = e => {
      if (!active && !erase && e.pointerType === 'pen' && (e.buttons & 1)) begin(e, e.pointerId);
      if (active?.svg !== svg || active.id !== e.pointerId) return;
      for (const event of e.getCoalescedEvents?.() || []) sample(event);
      sample(e);
    };
    svg.onpointerup = e => {
      if (active?.svg === svg && active.id === e.pointerId) finish(e);
    };
    svg.onpointercancel = svg.onlostpointercapture = e => {
      if (active?.svg !== svg || active.id !== e.pointerId) return;
      if (active.stylus !== null) active.id = null;
      else finish();
    };

    // A Pencil touch may outlive pointer capture. Keep the same stroke and
    // history entry, using touch coordinates only if the pointer stream stops.
    function touch(e) {
      for (const t of e.changedTouches) {
        if (t.touchType !== 'stylus') {
          contact('touch', e.type.slice(5), t.identifier, t, e.timeStamp);
          continue;
        }
        taps.clear();
        if (erase) continue;
        if (e.type === 'touchstart') {
          if (!active) begin(t, null, t.identifier);
          else if (active.svg === svg) active.stylus = t.identifier;
        } else if (active?.svg === svg && active.stylus === t.identifier) {
          if (e.type === 'touchmove') {
            if (active.id === null) sample(t);
          } else if (e.type === 'touchend') finish(t);
          else if (active.id === null) finish();
          else active.stylus = null;
        }
      }
    }
    for (const type of ['touchstart', 'touchmove', 'touchend', 'touchcancel']) {
      svg.addEventListener(type, touch, { passive: true });
    }
  }

  // Safari exposes Pencil touches as stylus. Allow finger gestures when unlocked.
  function blocksSwipe(e) {
    return !$('inkBar').hidden && !document.body.classList.contains('ink-hidden') && (palm[tool] || active !== null ||
      Array.from(e.changedTouches).some(t => t.touchType === 'stylus'));
  }
  $('pageStage').addEventListener('touchstart', e => {
    if (blocksSwipe(e) && e.cancelable) e.preventDefault();
  }, { passive: false });

  function reset() {
    toggle(false);
    visible(true);
    select('marker');
    history.length = 0;
    $('inkUndo').disabled = true;
  }

  return { mount, cancel, reset, blocksSwipe };
})();

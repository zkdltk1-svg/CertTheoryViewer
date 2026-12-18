// PDF.js 5.4.624 (legacy ESM build). All dependencies are served locally.
const pdfReader = (() => {
  const base = new URL('./pdfjs/', document.baseURI).href;
  let current = null;
  let searchId = 0;
  let queue = Promise.resolve();

  async function load(blob) {
    const lib = await import('./pdfjs/pdf.js');
    lib.GlobalWorkerOptions.workerSrc = base + 'pdf.worker.js';
    // Read ranges from IndexedDB's Blob without a second whole-file ArrayBuffer.
    const chunk = 512 * 1024;
    const first = new Uint8Array(await blob.slice(0, chunk).arrayBuffer());
    const range = new lib.PDFDataRangeTransport(blob.size, first);
    let closed = false;
    range.abort = () => { closed = true; };
    range.requestDataRange = async (begin, end) => {
      const bytes = new Uint8Array(await blob.slice(begin, end).arrayBuffer());
      if (!closed) range.onDataRange(begin, bytes);
    };
    const task = lib.getDocument({
      range, length: blob.size, rangeChunkSize: chunk, disableStream: true,
      disableAutoFetch: true, isEvalSupported: false, cMapPacked: true,
      cMapUrl: base + 'cmaps/', standardFontDataUrl: base + 'standard_fonts/',
      wasmUrl: base + 'wasm/'
    });
    try {
      return await task.promise;
    } catch (err) {
      await task.destroy();
      if (err.name === 'PasswordException') throw new Error('암호를 해제한 PDF를 선택해 주세요.');
      throw new Error('PDF를 열 수 없습니다. 파일 손상 여부를 확인해 주세요.');
    }
  }

  async function outline(doc) {
    const result = [];
    async function visit(nodes, level) {
      for (const node of nodes || []) {
        try {
          const dest = typeof node.dest === 'string' ? await doc.getDestination(node.dest) : node.dest;
          if (dest?.length) {
            const idx = Number.isInteger(dest[0]) ? dest[0] : await doc.getPageIndex(dest[0]);
            if (idx >= 0 && idx < doc.numPages) result.push({ title: node.title, level, page: idx + 1 });
          }
        } catch { /* Skip invalid destinations, keeping their children. */ }
        await visit(node.items, level + 1);
      }
    }
    await visit(await doc.getOutline(), 1);
    return result;
  }

  // A PDF trailer ID can be missing or shared by revisions. Hash bounded chunks
  // so renamed copies retain annotations and different editions stay separate.
  async function bookId(file) {
    const chunkSize = 4 * 1024 * 1024;
    const hashes = new Uint8Array(Math.ceil(file.size / chunkSize) * 32);
    for (let start = 0; start < file.size; start += chunkSize) {
      const bytes = await file.slice(start, start + chunkSize).arrayBuffer();
      hashes.set(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), start / chunkSize * 32);
    }
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', hashes));
    return 'pdf-' + Array.from(digest, b => b.toString(16).padStart(2, '0')).join('');
  }

  async function importFile(db, file, progress) {
    const doc = await load(file);
    try {
      const pages = [];
      for (let i = 1; i <= doc.numPages; i++) {
        const page = await doc.getPage(i);
        const { width: w, height: h } = page.getViewport({ scale: 1 });
        pages.push({ w, h });
        if (i % 20 === 0 || i === doc.numPages) progress(i, doc.numPages);
      }
      const toc = await outline(doc).catch(() => []);
      const id = await bookId(file);
      const book = { id, title: file.name.replace(/\.pdf$/i, ''), certificate: 'PDF',
        preset: 'pdf', pages, toc, importedAt: Date.now() };
      const tx = db.transaction(['books','pages'], 'readwrite');
      tx.objectStore('pages').put(file.slice(0, file.size, 'application/pdf'), id + '/original.pdf');
      tx.objectStore('books').put(book);
      await txDone(tx);
    } finally { await doc.destroy(); }
  }

  function close() {
    searchId++;
    const old = current;
    current = null;
    old?.destroy().catch(() => {});
  }

  async function open(db, book) {
    close();
    const blob = await getPageBlob(db, book.id, 'original.pdf');
    if (!blob) throw new Error('저장된 PDF가 없습니다. 다시 가져와 주세요.');
    current = await load(blob);
  }

  // Serialize canvas allocations and discard stale work during rapid page turns.
  function render(idx, width, valid) {
    const doc = current;
    const work = queue.then(async () => {
      if (!doc || current !== doc || !valid()) return null;
      const page = await doc.getPage(idx + 1);
      const canvas = document.createElement('canvas');
      try {
        const size = page.getViewport({ scale: 1 });
        const scale = Math.min(width * Math.min(devicePixelRatio || 1, 2.5) / size.width,
          4096 / Math.max(size.width, size.height), Math.sqrt(5000000 / (size.width * size.height)));
        const viewport = page.getViewport({ scale });
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        await page.render({ canvasContext: canvas.getContext('2d'), viewport }).promise;
        if (current !== doc || !valid()) return null;
        const image = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.94));
        if (!image) throw new Error('PDF 페이지를 그릴 수 없습니다.');
        return image;
      } finally {
        canvas.width = canvas.height = 0;
        page.cleanup();
      }
    });
    queue = work.catch(() => {});
    return work;
  }

  async function search(query, report) {
    const token = ++searchId;
    const doc = current;
    const clean = s => s.normalize('NFKC').toLowerCase().replace(/\s+/g, '');
    const target = clean(query);
    if (!doc || !target) return;
    let count = 0;
    for (let i = 1; i <= doc.numPages && token === searchId; i++) {
      const page = await doc.getPage(i);
      const text = await page.getTextContent();
      page.cleanup();
      if (token !== searchId) return;
      const hit = clean(text.items.map(item => item.str).join('')).includes(target);
      if (hit) count++;
      report(i, doc.numPages, hit, count);
    }
  }

  return { importFile, open, close, render, search };
})();

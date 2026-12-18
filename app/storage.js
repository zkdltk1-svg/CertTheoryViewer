'use strict';

const DB_NAME = 'theory-viewer-v1';
const DB_VERSION = 1;

function openTheoryDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains('books')) db.createObjectStore('books', { keyPath: 'id' });
      if (!db.objectStoreNames.contains('pages')) db.createObjectStore('pages');
      if (!db.objectStoreNames.contains('state')) db.createObjectStore('state');
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function idbReq(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function txDone(tx) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error('트랜잭션이 중단되었습니다.'));
  });
}

async function listBooks(db) {
  const tx = db.transaction('books', 'readonly');
  const all = await idbReq(tx.objectStore('books').getAll());
  return all.sort((a, b) => (b.importedAt || 0) - (a.importedAt || 0));
}

async function saveBookPackage(db, book, entries, onProgress) {
  // Store pages in batches of 25 so UI stays responsive and memory stays low
  const batchSize = 25;
  const total = book.pages.length;
  for (let i = 0; i < total; i += batchSize) {
    const slice = book.pages.slice(i, i + batchSize);
    const tx = db.transaction('pages', 'readwrite');
    const store = tx.objectStore('pages');
    for (const pg of slice) {
      const raw = entries.get(pg.file);
      if (!raw) throw new Error(`누락된 페이지 파일: ${pg.file}`);
      const mime = pg.file.endsWith('.webp') ? 'image/webp' : pg.file.endsWith('.png') ? 'image/png' : 'image/jpeg';
      const blob = new Blob([raw], { type: mime });
      store.put(blob, `${book.id}/${pg.file}`);
    }
    await txDone(tx);
    if (onProgress) onProgress(Math.min(i + batchSize, total), total);
  }

  // Save metadata last so partial failures never leave a broken book entry
  const meta = { ...book, importedAt: Date.now() };
  const tx = db.transaction('books', 'readwrite');
  tx.objectStore('books').put(meta);
  await txDone(tx);
  return meta;
}

async function getPageBlob(db, bookId, file) {
  const tx = db.transaction('pages', 'readonly');
  return idbReq(tx.objectStore('pages').get(`${bookId}/${file}`));
}

async function deleteBook(db, book) {
  if (book.preset === 'pdf') {
    const tx = db.transaction(['books','pages'], 'readwrite');
    tx.objectStore('pages').delete(book.id + '/original.pdf');
    tx.objectStore('books').delete(book.id);
    return txDone(tx);
  }
  // Delete pages in batches then book metadata
  const batchSize = 60;
  for (let i = 0; i < book.pages.length; i += batchSize) {
    const slice = book.pages.slice(i, i + batchSize);
    const tx = db.transaction('pages', 'readwrite');
    const store = tx.objectStore('pages');
    for (const pg of slice) store.delete(`${book.id}/${pg.file}`);
    await txDone(tx);
  }
  const tx = db.transaction(['books', 'state'], 'readwrite');
  tx.objectStore('books').delete(book.id);
  await txDone(tx);
}

async function getState(db, key, fallback = null) {
  const tx = db.transaction('state', 'readonly');
  const v = await idbReq(tx.objectStore('state').get(key));
  return v === undefined ? fallback : v;
}

async function setState(db, key, value) {
  const tx = db.transaction('state', 'readwrite');
  tx.objectStore('state').put(value, key);
  await txDone(tx);
}

async function exportAllState(db) {
  const tx = db.transaction('state', 'readonly');
  const store = tx.objectStore('state');
  const keys = await idbReq(store.getAllKeys());
  const vals = await idbReq(store.getAll());
  const data = {};
  keys.forEach((k, i) => { data[k] = vals[i]; });
  return { format: 1, app: 'theory-viewer', exportedAt: new Date().toISOString(), state: data };
}

async function importAllState(db, payload) {
  if (!payload || payload.app !== 'theory-viewer' || typeof payload.state !== 'object') {
    throw new Error('올바른 이론 뷰어 백업 JSON 파일이 아닙니다.');
  }
  const tx = db.transaction('state', 'readwrite');
  const store = tx.objectStore('state');
  for (const [k, v] of Object.entries(payload.state)) {
    store.put(v, k);
  }
  await txDone(tx);
}

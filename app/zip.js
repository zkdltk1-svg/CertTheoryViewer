'use strict';

// Zero-dependency ZIP_STORED reader for theory-pack format=1 archives.
async function readTheoryZip(file) {
  const buf = await file.arrayBuffer();
  const view = new DataView(buf);
  const bytes = new Uint8Array(buf);
  const decoder = new TextDecoder('utf-8');

  // Locate End of Central Directory (EOCD)
  const minPos = Math.max(0, bytes.length - 65557);
  let eocd = -1;
  for (let i = bytes.length - 22; i >= minPos; i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      eocd = i;
      break;
    }
  }
  if (eocd < 0) throw new Error('유효한 ZIP 파일이 아닙니다.');

  const totalEntries = view.getUint16(eocd + 10, true);
  const cdOffset = view.getUint32(eocd + 16, true);
  const entries = new Map();

  let off = cdOffset;
  for (let i = 0; i < totalEntries; i++) {
    if (view.getUint32(off, true) !== 0x02014b50) {
      throw new Error('ZIP 중앙 디렉터리 손상');
    }
    const method = view.getUint16(off + 10, true);
    if (method !== 0) {
      throw new Error('무압축(ZIP_STORED) 이론팩 ZIP만 지원합니다.');
    }
    const compSize = view.getUint32(off + 20, true);
    const nameLen = view.getUint16(off + 28, true);
    const extraLen = view.getUint16(off + 30, true);
    const commentLen = view.getUint16(off + 32, true);
    const localOff = view.getUint32(off + 42, true);
    const name = decoder.decode(bytes.subarray(off + 46, off + 46 + nameLen));

    const lNameLen = view.getUint16(localOff + 26, true);
    const lExtraLen = view.getUint16(localOff + 28, true);
    const dataStart = localOff + 30 + lNameLen + lExtraLen;
    entries.set(name, bytes.subarray(dataStart, dataStart + compSize));

    off += 46 + nameLen + extraLen + commentLen;
  }

  if (!entries.has('book.json')) throw new Error('book.json 파일이 없습니다.');
  const bookBytes = entries.get('book.json');
  const book = JSON.parse(decoder.decode(bookBytes));
  if (book.format !== 1 || !book.id || !Array.isArray(book.pages) || !book.pages.length) {
    throw new Error('지원하지 않는 이론팩 형식입니다.');
  }

  if (entries.has('book.sha256') && crypto?.subtle) {
    const expected = decoder.decode(entries.get('book.sha256')).trim().toLowerCase();
    const actualBuf = await crypto.subtle.digest('SHA-256', bookBytes);
    const actual = Array.from(new Uint8Array(actualBuf)).map((b) => b.toString(16).padStart(2, '0')).join('');
    if (expected && actual !== expected) {
      throw new Error('book.json 무결성 검증(SHA-256) 실패');
    }
  }

  return { book, entries };
}

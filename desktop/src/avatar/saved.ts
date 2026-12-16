/**
 * The karakter a person loaded, kept in this window's own storage (IndexedDB) so it is there the
 * next time the app opens. It never leaves the computer and is not written into the vault: a
 * face made from a photo of someone is theirs to share, not the vault's to sync.
 */

const DB = 'cortex-karakter';
const STORE = 'model';
const KEY = 'current';

export interface SavedModel {
  name: string;
  bytes: ArrayBuffer;
}

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest): Promise<unknown> {
  const db = await open();
  try {
    return await new Promise<unknown>((resolve, reject) => {
      const request = work(db.transaction(STORE, mode).objectStore(STORE));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } finally {
    db.close();
  }
}

export async function loadSaved(): Promise<SavedModel | null> {
  try {
    return ((await run('readonly', (store) => store.get(KEY))) as SavedModel | undefined) ?? null;
  } catch {
    return null;
  }
}

export async function save(model: SavedModel | null): Promise<void> {
  try {
    await run('readwrite', (store) => (model ? store.put(model, KEY) : store.delete(KEY)));
  } catch {
    /* kept for this run only */
  }
}

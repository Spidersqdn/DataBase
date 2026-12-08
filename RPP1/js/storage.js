// Local-only IndexedDB Storage (Zero Cloud, 100% Offline in user's browser)
// Stores draft JSON, photo (data URL), sketch map (data URL), and last saved timestamp

(function (global) {
  const DB_NAME = 'rpp1_offline_local_db';
  const DB_VERSION = 1;
  const STORE_NAME = 'drafts';
  const RECORD_KEY = 'current_draft';
  const FALLBACK_KEY = 'rpp1_offline_draft_fallback_v1';

  function openDb() {
    return new Promise((resolve, reject) => {
      if (!('indexedDB' in global)) {
        reject(new Error('IndexedDB not supported'));
        return;
      }
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error('IndexedDB open failed'));
    });
  }

  async function saveDraft(payload) {
    const record = {
      data: payload.data,
      photoDataUrl: payload.photoDataUrl || '',
      sketchMapDataUrl: payload.sketchMapDataUrl || '',
      updatedAt: new Date().toISOString(),
    };
    try {
      const db = await openDb();
      await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).put(record, RECORD_KEY);
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
      db.close();
      return record.updatedAt;
    } catch {
      try {
        localStorage.setItem(FALLBACK_KEY, JSON.stringify(record));
      } catch {
        // Ignore quota errors on fallback
      }
      return record.updatedAt;
    }
  }

  async function loadDraft() {
    try {
      const db = await openDb();
      const rec = await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const req = tx.objectStore(STORE_NAME).get(RECORD_KEY);
        req.onsuccess = () => resolve(req.result || null);
        req.onerror = () => reject(req.error);
      });
      db.close();
      if (rec) return rec;
    } catch {
      // Fallback to localStorage
    }
    try {
      const raw = localStorage.getItem(FALLBACK_KEY);
      if (raw) return JSON.parse(raw);
    } catch {
      // Ignore
    }
    return null;
  }

  async function clearDraft() {
    try {
      const db = await openDb();
      await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).delete(RECORD_KEY);
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
      db.close();
    } catch {
      // Ignore
    }
    try {
      localStorage.removeItem(FALLBACK_KEY);
    } catch {
      // Ignore
    }
  }

  global.Rpp1Storage = {
    saveDraft,
    loadDraft,
    clearDraft,
  };
})(window);

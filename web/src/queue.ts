// Yükleme kuyruğu: çekilen fotoğraflar önce telefonda (IndexedDB) saklanır,
// bağlantı olduğunda sırayla gönderilir. İnternet yokken de tarama yapılabilir.
//
// Her fotoğrafın ve yeni belgenin kimliği burada üretilir; sunucu aynı kimlik
// ikinci kez gelirse yeni kayıt açmaz. Bu yüzden yarıda kalan gönderimler güvenle
// tekrarlanır.

import { createStore, del, entries, set } from "idb-keyval";
import { ApiError, api, hasSession, NetworkError, uuid } from "./api";

export interface NewDoc {
  id: string;
  title: string;
  kind: "document" | "book";
  folder_id: string | null;
}

export interface QueueItem {
  id: string; // sayfanın client_id'si
  docId: string;
  docTitle: string;
  newDoc?: NewDoc; // belge henüz sunucuda yoksa
  file: Blob;
  fileName: string;
  spread: boolean | null;
  createdAt: number;
  tries: number;
  error?: string; // kalıcı hata (ör. bozuk dosya); kullanıcı silebilir
}

const store = createStore("kitap-tarama", "kuyruk");
type Listener = (items: QueueItem[], busy: boolean) => void;
const listeners = new Set<Listener>();
let busy = false;
let cache: QueueItem[] = [];

async function all(): Promise<QueueItem[]> {
  const rows = await entries<string, QueueItem>(store);
  return rows.map(([, v]) => v).sort((a, b) => a.createdAt - b.createdAt);
}

async function notify() {
  cache = await all();
  listeners.forEach((fn) => fn(cache, busy));
}

export function subscribe(fn: Listener) {
  listeners.add(fn);
  fn(cache, busy);
  void notify();
  return () => {
    listeners.delete(fn);
  };
}

export async function enqueue(
  item: Omit<QueueItem, "id" | "createdAt" | "tries">,
): Promise<QueueItem> {
  const full: QueueItem = { ...item, id: uuid(), createdAt: Date.now(), tries: 0 };
  await set(full.id, full, store);
  await notify();
  void processQueue();
  return full;
}

export async function remove(id: string) {
  await del(id, store);
  await notify();
}

export async function retry(id: string) {
  const item = cache.find((i) => i.id === id);
  if (item) {
    await set(id, { ...item, error: undefined, tries: 0 }, store);
    await notify();
    void processQueue();
  }
}

const createdDocs = new Set<string>();

async function send(item: QueueItem) {
  if (item.newDoc && !createdDocs.has(item.newDoc.id)) {
    await api("/documents", { json: item.newDoc });
    createdDocs.add(item.newDoc.id);
  }
  const form = new FormData();
  form.append("file", item.file, item.fileName);
  form.append("client_id", item.id);
  if (item.spread !== null) form.append("spread", String(item.spread));
  await api(`/documents/${item.docId}/pages`, { form });
}

/** Kuyruktaki fotoğrafları sırayla gönderir. Bağlantı koparsa durur, sonra kaldığı yerden devam eder. */
export async function processQueue(): Promise<void> {
  if (busy || !hasSession()) return;
  busy = true;
  await notify();
  try {
    for (const item of await all()) {
      if (item.error) continue;
      try {
        await send(item);
        await del(item.id, store);
      } catch (e) {
        if (e instanceof NetworkError) break; // çevrim dışı: sonra tekrar dene
        if (e instanceof ApiError && (e.status === 401 || e.status >= 500 || e.status === 503)) break;
        // 4xx: dosya veya istek kalıcı olarak hatalı
        const msg = e instanceof ApiError ? e.message : "Gönderilemedi.";
        await set(item.id, { ...item, tries: item.tries + 1, error: msg }, store);
      }
      await notify();
    }
  } finally {
    busy = false;
    await notify();
  }
}

let started = false;

/** Uygulama açılınca, bağlantı gelince ve belirli aralıklarla kuyruğu çalıştırır. */
export function startQueue() {
  if (started) return;
  started = true;
  window.addEventListener("online", () => void processQueue());
  setInterval(() => void processQueue(), 30_000);
  void processQueue();
}

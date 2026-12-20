// Sunucu ile iletişim: oturum, otomatik yenileme, medya bağlantıları.

import { Capacitor } from "@capacitor/core";

// ---------------------------------------------------------------- türler

export type Role = "admin" | "member";
export type DocStatus = "draft" | "processing" | "ready" | "failed";
export type PageStatus = "uploaded" | "processing" | "needs_review" | "ready" | "failed";
export type OcrStatus = "pending" | "processing" | "done" | "failed";
export type PageFilter = "original" | "color" | "gray" | "bw";
export type Kind = "document" | "book";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface Tag {
  id: string;
  name: string;
  color: string;
}

export interface Folder {
  id: string;
  name: string;
  parent_id: string | null;
  document_count: number;
}

export interface Page {
  id: string;
  document_id: string;
  position: number;
  status: PageStatus;
  filter: PageFilter;
  rotation: number;
  revision: number;
  corners: number[][] | null;
  split: "none" | "left" | "right";
  split_at: number | null;
  dewarp: boolean;
  original_width: number;
  original_height: number;
  width: number | null;
  height: number | null;
  ocr_status: OcrStatus;
  ocr_confidence: number | null;
  updated_at: string;
}

export interface Doc {
  id: string;
  title: string;
  kind: Kind;
  status: DocStatus;
  folder_id: string | null;
  ocr_language: string;
  page_count: number;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  tags: Tag[];
  cover_page_id: string | null;
}

export interface DocDetail extends Doc {
  pages: Page[];
}

export interface Job {
  id: string;
  type: string;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface Settings {
  app_name: string;
  primary_color: string;
  ocr_languages: string[];
}

export interface SearchResult {
  document: Doc;
  hits: { page_id: string; position: number; snippet: string }[];
  title_match: boolean;
}

export interface Backup {
  name: string;
  size: number;
  created_at: string;
  automatic: boolean;
}

// ---------------------------------------------------------------- sunucu adresi

const SERVER_KEY = "kt.sunucu";
const SESSION_KEY = "kt.oturum";
const MEDIA_KEY = "kt.medya";

export const isNative = Capacitor.isNativePlatform();

/** Web'de panel ile API aynı adrestedir. Mobil uygulamada sunucu adresi kullanıcıdan alınır. */
export function getServer(): string {
  return (localStorage.getItem(SERVER_KEY) || "").replace(/\/+$/, "");
}

export function setServer(url: string) {
  localStorage.setItem(SERVER_KEY, url.trim().replace(/\/+$/, ""));
}

export function needsServer(): boolean {
  return isNative && !getServer();
}

function base(): string {
  return `${getServer()}/api/v1`;
}

// ---------------------------------------------------------------- oturum

interface Session {
  access: string;
  refresh: string;
}

function loadSession(): Session | null {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
  } catch {
    return null;
  }
}

let session: Session | null = loadSession();
const listeners = new Set<() => void>();

export function onSessionChange(fn: () => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function saveSession(s: Session | null) {
  session = s;
  if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s));
  else {
    localStorage.removeItem(SESSION_KEY);
    localStorage.removeItem(MEDIA_KEY);
    media = null;
  }
  listeners.forEach((fn) => fn());
}

export function hasSession() {
  return session !== null;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Bağlantı yok / sunucuya ulaşılamıyor. */
export class NetworkError extends Error {}

function detailOf(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d) && d.length) {
      const first = d[0] as { msg?: string; loc?: string[] };
      return first.msg ? first.msg.replace(/^Value error, /, "") : "Geçersiz bilgi.";
    }
  }
  if (status >= 500) return "Sunucuda bir hata oluştu.";
  return `İstek başarısız (${status}).`;
}

let refreshing: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  if (!session) return false;
  refreshing ??= (async () => {
    try {
      const r = await fetch(`${base()}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: session!.refresh }),
      });
      if (!r.ok) {
        saveSession(null);
        return false;
      }
      const t = await r.json();
      saveSession({ access: t.access_token, refresh: t.refresh_token });
      return true;
    } catch {
      return false; // ağ hatası: oturumu silme
    } finally {
      setTimeout(() => (refreshing = null), 0);
    }
  })();
  return refreshing;
}

interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
  auth?: boolean;
  signal?: AbortSignal;
}

export async function api<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { method = opts.json || opts.form ? "POST" : "GET", json, form, auth = true, signal } = opts;
  const send = async () => {
    const headers: Record<string, string> = {};
    if (json !== undefined) headers["Content-Type"] = "application/json";
    if (auth && session) headers.Authorization = `Bearer ${session.access}`;
    try {
      return await fetch(`${base()}${path}`, {
        method,
        headers,
        body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
        signal,
      });
    } catch (e) {
      if ((e as Error).name === "AbortError") throw e;
      throw new NetworkError("Sunucuya ulaşılamıyor.");
    }
  };
  let r = await send();
  if (r.status === 401 && auth && session && (await refreshSession())) r = await send();
  if (r.status === 401 && auth) saveSession(null);
  if (r.status === 204) return undefined as T;
  const body = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(r.status, detailOf(body, r.status));
  return body as T;
}

export async function login(email: string, password: string) {
  const t = await api<{ access_token: string; refresh_token: string }>("/auth/login", {
    json: { email, password },
    auth: false,
  });
  saveSession({ access: t.access_token, refresh: t.refresh_token });
  await ensureMediaToken(true);
}

/** Sistemde hiç kullanıcı yoksa true döner (ilk kurulum). */
export async function setupNeeded(): Promise<boolean> {
  const r = await api<{ needed: boolean }>("/auth/setup", { auth: false });
  return r.needed;
}

/** İlk yönetici hesabını oluşturur ve oturum açar. */
export async function setupAdmin(fullName: string, email: string, password: string) {
  const t = await api<{ access_token: string; refresh_token: string }>("/auth/setup", {
    json: { full_name: fullName, email, password },
    auth: false,
  });
  saveSession({ access: t.access_token, refresh: t.refresh_token });
  await ensureMediaToken(true);
}

export function logout() {
  saveSession(null);
}

export async function changePassword(current: string, next: string) {
  const t = await api<{ access_token: string; refresh_token: string }>("/auth/change-password", {
    json: { current_password: current, new_password: next },
  });
  saveSession({ access: t.access_token, refresh: t.refresh_token });
  await ensureMediaToken(true);
}

// ---------------------------------------------------------------- görseller ve indirmeler

interface MediaToken {
  token: string;
  until: number;
}

let media: MediaToken | null = (() => {
  try {
    return JSON.parse(localStorage.getItem(MEDIA_KEY) || "null");
  } catch {
    return null;
  }
})();

/** <img> etiketleri başlık gönderemediği için görsellere kısa ömürlü bir anahtar eklenir. */
export async function ensureMediaToken(force = false): Promise<void> {
  if (!session) return;
  if (!force && media && media.until - Date.now() > 30 * 60 * 1000) return;
  const t = await api<{ token: string; expires_in: number }>("/auth/media-token", { method: "POST" });
  media = { token: t.token, until: Date.now() + t.expires_in * 1000 };
  localStorage.setItem(MEDIA_KEY, JSON.stringify(media));
}

export function imageUrl(page: Pick<Page, "id" | "revision">, variant: "original" | "processed" | "thumbnail") {
  return `${base()}/pages/${page.id}/image/${variant}?t=${media?.token ?? ""}&v=${page.revision}`;
}

export function downloadUrl(jobId: string) {
  return `${base()}/jobs/${jobId}/download?t=${media?.token ?? ""}`;
}

export function backupUrl(name: string) {
  return `${base()}/backups/${encodeURIComponent(name)}/download?t=${media?.token ?? ""}`;
}

/** İşin bitmesini bekler; ilerleme bildirir. */
export async function waitJob(id: string, onProgress?: (j: Job) => void, signal?: AbortSignal): Promise<Job> {
  for (;;) {
    const job = await api<Job>(`/jobs/${id}`, { signal });
    onProgress?.(job);
    if (job.status === "done" || job.status === "failed") return job;
    await new Promise((r) => setTimeout(r, 1200));
    if (signal?.aborted) throw new DOMException("İptal", "AbortError");
  }
}

// ---------------------------------------------------------------- yardımcılar

export function uuid(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError || e instanceof NetworkError) return e.message;
  return "Beklenmeyen bir hata oluştu.";
}

export const LANGUAGE_NAMES: Record<string, string> = {
  tur: "Türkçe",
  eng: "İngilizce",
  deu: "Almanca",
  fra: "Fransızca",
  ara: "Arapça",
  ota: "Osmanlıca",
  rus: "Rusça",
  spa: "İspanyolca",
  ita: "İtalyanca",
  fas: "Farsça",
};

export function languageName(code: string) {
  return code
    .split("+")
    .map((c) => LANGUAGE_NAMES[c] ?? c)
    .join(" + ");
}

export function formatDate(iso: string) {
  return new Date(iso).toLocaleString("tr-TR", { dateStyle: "medium", timeStyle: "short" });
}

export function formatSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

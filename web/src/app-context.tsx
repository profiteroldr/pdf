import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  api,
  ensureMediaToken,
  hasSession,
  needsServer,
  onSessionChange,
  type Settings,
  type User,
} from "./api";
import { startQueue } from "./queue";

interface AppState {
  user: User | null;
  settings: Settings;
  ready: boolean;
  reloadUser: () => Promise<void>;
  reloadSettings: () => Promise<void>;
  toast: (message: string, kind?: "ok" | "error") => void;
}

const DEFAULT_SETTINGS: Settings = { app_name: "Kitap Tarama", primary_color: "#2563EB", ocr_languages: ["tur"] };
const SETTINGS_CACHE = "kt.ayarlar";

const Ctx = createContext<AppState | null>(null);

export function useApp() {
  const v = useContext(Ctx);
  if (!v) throw new Error("AppProvider eksik");
  return v;
}

/** Ana renge göre üzerindeki yazının siyah mı beyaz mı olacağını seçer. */
function contrastText(hex: string) {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.6 ? "#111827" : "#FFFFFF";
}

function applyTheme(s: Settings) {
  const root = document.documentElement.style;
  root.setProperty("--primary", s.primary_color);
  root.setProperty("--primary-text", contrastText(s.primary_color));
  document.title = s.app_name;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", s.primary_color);
}

interface Toast {
  id: number;
  message: string;
  kind: "ok" | "error";
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [settings, setSettings] = useState<Settings>(() => {
    try {
      return { ...DEFAULT_SETTINGS, ...JSON.parse(localStorage.getItem(SETTINGS_CACHE) || "{}") };
    } catch {
      return DEFAULT_SETTINGS;
    }
  });

  const toast = useCallback((message: string, kind: "ok" | "error" = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, message, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 6000 : 3000);
  }, []);

  const reloadSettings = useCallback(async () => {
    if (needsServer()) return;
    try {
      const s = await api<Settings>("/settings", { auth: false });
      setSettings(s);
      localStorage.setItem(SETTINGS_CACHE, JSON.stringify(s));
    } catch {
      /* çevrim dışı: önbellekteki ayarlar kullanılır */
    }
  }, []);

  const reloadUser = useCallback(async () => {
    if (!hasSession()) {
      setUser(null);
      setReady(true);
      return;
    }
    try {
      const u = await api<User>("/auth/me");
      setUser(u);
      localStorage.setItem("kt.kullanici", JSON.stringify(u));
      await ensureMediaToken();
    } catch {
      // Çevrim dışıysa son bilinen kullanıcıyla devam et (tarama kuyruğa alınabilsin)
      if (hasSession()) {
        try {
          setUser(JSON.parse(localStorage.getItem("kt.kullanici") || "null"));
        } catch {
          setUser(null);
        }
      } else setUser(null);
    }
    setReady(true);
  }, []);

  useEffect(() => applyTheme(settings), [settings]);

  useEffect(() => {
    void reloadSettings();
    void reloadUser();
    startQueue();
    const off = onSessionChange(() => {
      if (!hasSession()) {
        setUser(null);
        localStorage.removeItem("kt.kullanici");
      }
    });
    // Medya anahtarı 8 saat geçerli; açık kalan sekmede yenilensin.
    const timer = setInterval(() => void ensureMediaToken().catch(() => {}), 15 * 60 * 1000);
    return () => {
      off();
      clearInterval(timer);
    };
  }, [reloadSettings, reloadUser]);

  return (
    <Ctx.Provider value={{ user, settings, ready, reloadUser, reloadSettings, toast }}>
      {children}
      <div className="toasts" role="status">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            {t.message}
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

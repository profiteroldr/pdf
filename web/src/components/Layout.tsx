import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useApp } from "../app-context";
import { subscribe, type QueueItem } from "../queue";

function useQueue() {
  const [state, setState] = useState<{ items: QueueItem[]; busy: boolean }>({ items: [], busy: false });
  useEffect(() => subscribe((items, busy) => setState({ items, busy })), []);
  return state;
}

function useOnline() {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  return online;
}

export default function Layout() {
  const { settings, user } = useApp();
  const { items, busy } = useQueue();
  const online = useOnline();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const pending = items.length;
  const failed = items.filter((i) => i.error).length;

  return (
    <div className="app">
      <header className="topbar">
        <NavLink to="/" className="brand">
          <span className="logo" aria-hidden>
            ▤
          </span>
          <span className="brand-name">{settings.app_name}</span>
        </NavLink>
        <form
          className="search"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            if (q.trim().length >= 2) navigate(`/ara?q=${encodeURIComponent(q.trim())}`);
          }}
        >
          <input
            type="search"
            placeholder="Belgelerde ara"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Belgelerde ara"
          />
        </form>
        <nav className="topnav">
          <NavLink to="/" end>
            Arşiv
          </NavLink>
          <NavLink to="/tara">Tara</NavLink>
          {user?.role === "admin" && <NavLink to="/yonetim">Yönetim</NavLink>}
          <NavLink to="/hesap" className="queue-link">
            Hesap
            {pending > 0 && (
              <span className={`queue-count ${failed ? "error" : busy ? "busy" : ""}`} title="Gönderilmeyi bekleyen fotoğraf">
                {pending}
              </span>
            )}
          </NavLink>
        </nav>
      </header>
      {!online && (
        <div className="offline-bar">
          Çevrim dışı. Çektiğin fotoğraflar telefonda saklanıyor, bağlantı gelince gönderilecek.
        </div>
      )}
      <main className="content">
        <Outlet />
      </main>
      <nav className="bottomnav">
        <NavLink to="/" end>
          <span aria-hidden>▤</span>Arşiv
        </NavLink>
        <NavLink to="/tara" className="scan">
          <span aria-hidden>◉</span>Tara
        </NavLink>
        <NavLink to="/ara">
          <span aria-hidden>⌕</span>Ara
        </NavLink>
        <NavLink to="/hesap">
          <span aria-hidden>☰</span>
          {pending > 0 ? `Kuyruk (${pending})` : "Hesap"}
        </NavLink>
      </nav>
    </div>
  );
}

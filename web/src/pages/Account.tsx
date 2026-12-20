import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { changePassword, errorText, formatDate, formatSize, getServer, isNative, logout } from "../api";
import { useApp } from "../app-context";
import { Spinner } from "../components/ui";
import { processQueue, remove, retry, subscribe, type QueueItem } from "../queue";

export default function Account() {
  const { user, toast } = useApp();
  const navigate = useNavigate();
  const [items, setItems] = useState<QueueItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(
    () =>
      subscribe((list, b) => {
        setItems(list);
        setBusy(b);
      }),
    [],
  );

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (next !== again) {
      toast("Yeni şifreler eşleşmiyor.", "error");
      return;
    }
    setSaving(true);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setAgain("");
      toast("Şifre değiştirildi. Diğer cihazlardaki oturumlar kapatıldı.");
    } catch (err) {
      toast(errorText(err), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="account">
      <h1>Hesap</h1>
      <section className="card">
        <div className="kv">
          <span>Ad</span>
          <b>{user?.full_name}</b>
          <span>E-posta</span>
          <b>{user?.email}</b>
          <span>Rol</span>
          <b>{user?.role === "admin" ? "Yönetici" : "Üye"}</b>
          {isNative && (
            <>
              <span>Sunucu</span>
              <b>{getServer()}</b>
            </>
          )}
        </div>
        <button
          className="btn"
          onClick={() => {
            if (items.length && !confirm(`${items.length} fotoğraf henüz gönderilmedi. Çıkış yapılırsa gönderim durur. Devam edilsin mi?`)) return;
            logout();
            navigate("/giris");
          }}
        >
          Çıkış yap
        </button>
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Gönderim kuyruğu</h2>
          {items.length > 0 && (
            <button className="btn" disabled={busy} onClick={() => void processQueue()}>
              {busy ? <Spinner small /> : "Şimdi gönder"}
            </button>
          )}
        </div>
        {items.length === 0 ? (
          <p className="muted">Bekleyen fotoğraf yok.</p>
        ) : (
          <ul className="queue-list">
            {items.map((i) => (
              <li key={i.id}>
                <div>
                  <b>{i.docTitle}</b>
                  <div className="muted small">
                    {formatDate(new Date(i.createdAt).toISOString())} · {formatSize(i.file.size)}
                  </div>
                  {i.error && <div className="form-error small">{i.error}</div>}
                </div>
                <div className="row">
                  {i.error && (
                    <button className="btn" onClick={() => void retry(i.id)}>
                      Tekrar dene
                    </button>
                  )}
                  <button
                    className="btn danger subtle"
                    onClick={() => confirm("Bu fotoğraf kuyruktan silinsin mi?") && void remove(i.id)}
                  >
                    Sil
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <h2>Şifre değiştir</h2>
        <form className="form narrow" onSubmit={submit}>
          <label>
            Mevcut şifre
            <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
          </label>
          <label>
            Yeni şifre
            <input
              type="password"
              autoComplete="new-password"
              minLength={10}
              value={next}
              onChange={(e) => setNext(e.target.value)}
              required
            />
          </label>
          <label>
            Yeni şifre (tekrar)
            <input
              type="password"
              autoComplete="new-password"
              minLength={10}
              value={again}
              onChange={(e) => setAgain(e.target.value)}
              required
            />
          </label>
          <button className="btn primary" disabled={saving}>
            Şifreyi değiştir
          </button>
        </form>
      </section>
    </div>
  );
}

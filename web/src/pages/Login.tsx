import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, errorText, getServer, isNative, login, setServer } from "../api";
import { useApp } from "../app-context";
import { Spinner } from "../components/ui";

export default function Login() {
  const { user, settings, reloadUser, reloadSettings } = useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const [server, setServerInput] = useState(getServer() || "https://");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const from = (location.state as { from?: string } | null)?.from || "/";

  if (user && !(isNative && !getServer())) return <Navigate to={from} replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (isNative) {
        const url = server.trim();
        if (!/^https?:\/\/[^/]+/.test(url)) throw new Error("Sunucu adresini https://ornek.com biçiminde yazın.");
        setServer(url);
        await api("/health", { auth: false }).catch(() => {
          throw new Error("Bu adreste sunucuya ulaşılamadı.");
        });
        await reloadSettings();
      }
      await login(email, password);
      await reloadUser();
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof Error && !("status" in err) ? err.message : errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-screen">
      <form className="login-card" onSubmit={submit}>
        <div className="login-brand">
          <span className="logo" aria-hidden>
            ▤
          </span>
          <h1>{settings.app_name}</h1>
        </div>
        {isNative && (
          <label>
            Sunucu adresi
            <input
              type="url"
              inputMode="url"
              autoCapitalize="off"
              value={server}
              onChange={(e) => setServerInput(e.target.value)}
              required
            />
          </label>
        )}
        <label>
          E-posta
          <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Şifre
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        {error && <div className="form-error">{error}</div>}
        <button className="btn primary block" disabled={busy}>
          {busy ? <Spinner small /> : "Giriş yap"}
        </button>
      </form>
    </div>
  );
}

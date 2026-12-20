import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  api,
  backupUrl,
  errorText,
  formatDate,
  formatSize,
  isNative,
  waitJob,
  type Backup,
  type Job,
  type Settings,
  type Tag,
  type User,
} from "../api";
import { useApp } from "../app-context";
import { Modal, Spinner, TagChip } from "../components/ui";

const TABS = [
  ["kullanicilar", "Kullanıcılar"],
  ["etiketler", "Etiketler"],
  ["gorunum", "Görünüm"],
  ["yedekler", "Yedekler"],
] as const;

const HEX = /^#[0-9A-Fa-f]{6}$/;

function Users() {
  const { toast, user: me } = useApp();
  const [users, setUsers] = useState<User[] | null>(null);
  const [editing, setEditing] = useState<User | "new" | null>(null);

  const load = useCallback(async () => {
    try {
      setUsers(await api<User[]>("/users"));
    } catch (e) {
      toast(errorText(e), "error");
    }
  }, [toast]);
  useEffect(() => void load(), [load]);

  if (!users) return <Spinner />;
  return (
    <>
      <div className="card-head">
        <h2>Ekip</h2>
        <button className="btn primary" onClick={() => setEditing("new")}>
          + Kullanıcı ekle
        </button>
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Ad</th>
            <th>E-posta</th>
            <th>Rol</th>
            <th>Son giriş</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id} className={u.is_active ? "" : "inactive"}>
              <td>
                {u.full_name}
                {u.id === me?.id && <span className="muted small"> (siz)</span>}
              </td>
              <td>{u.email}</td>
              <td>{u.role === "admin" ? "Yönetici" : "Üye"}</td>
              <td className="muted small">{u.is_active ? (u.last_login_at ? formatDate(u.last_login_at) : "—") : "Kapalı"}</td>
              <td>
                <button className="btn subtle" onClick={() => setEditing(u)}>
                  Düzenle
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing && (
        <UserForm
          user={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void load();
          }}
        />
      )}
    </>
  );
}

function UserForm({ user, onClose, onSaved }: { user: User | null; onClose: () => void; onSaved: () => void }) {
  const { toast } = useApp();
  const [name, setName] = useState(user?.full_name ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [role, setRole] = useState(user?.role ?? "member");
  const [active, setActive] = useState(user?.is_active ?? true);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      if (user) {
        const body: Record<string, unknown> = { full_name: name, role, is_active: active };
        if (password) body.password = password;
        await api(`/users/${user.id}`, { method: "PATCH", json: body });
      } else {
        await api("/users", { json: { full_name: name, email, role, password } });
      }
      toast("Kaydedildi");
      onSaved();
    } catch (e) {
      toast(errorText(e), "error");
      setBusy(false);
    }
  }

  return (
    <Modal
      title={user ? "Kullanıcıyı düzenle" : "Yeni kullanıcı"}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>
            Vazgeç
          </button>
          <button className="btn primary" onClick={save} disabled={busy || !name || (!user && (!email || password.length < 10))}>
            Kaydet
          </button>
        </>
      }
    >
      <div className="form">
        <label>
          Ad soyad
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        {!user && (
          <label>
            E-posta
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
        )}
        <label>
          Rol
          <select value={role} onChange={(e) => setRole(e.target.value as User["role"])}>
            <option value="member">Üye</option>
            <option value="admin">Yönetici</option>
          </select>
        </label>
        <label>
          {user ? "Yeni şifre (değiştirmek için)" : "Şifre (en az 10 karakter)"}
          <input type="text" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {user && (
          <label className="check">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
            Hesap açık
          </label>
        )}
      </div>
    </Modal>
  );
}

function Tags() {
  const { toast } = useApp();
  const [tags, setTags] = useState<Tag[] | null>(null);
  const [name, setName] = useState("");
  const [color, setColor] = useState("#2563EB");

  const load = useCallback(async () => {
    try {
      setTags(await api<Tag[]>("/tags"));
    } catch (e) {
      toast(errorText(e), "error");
    }
  }, [toast]);
  useEffect(() => void load(), [load]);

  async function run(fn: () => Promise<unknown>) {
    try {
      await fn();
      await load();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  if (!tags) return <Spinner />;
  return (
    <>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim() || !HEX.test(color)) return;
          void run(() => api("/tags", { json: { name, color } })).then(() => setName(""));
        }}
      >
        <input placeholder="Etiket adı" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} />
        <ColorInput value={color} onChange={setColor} />
        <button className="btn primary">Ekle</button>
      </form>
      <ul className="tag-list">
        {tags.map((t) => (
          <li key={t.id}>
            <TagChip name={t.name} color={t.color} />
            <ColorInput
              value={t.color}
              onChange={(c) => HEX.test(c) && c.toUpperCase() !== t.color && void run(() => api(`/tags/${t.id}`, { method: "PATCH", json: { color: c } }))}
            />
            <button
              className="btn subtle"
              onClick={() => {
                const n = prompt("Etiketin yeni adı", t.name);
                if (n?.trim() && n !== t.name) void run(() => api(`/tags/${t.id}`, { method: "PATCH", json: { name: n } }));
              }}
            >
              Yeniden adlandır
            </button>
            <button
              className="btn danger subtle"
              onClick={() => confirm(`"${t.name}" etiketi silinsin mi? Belgelerden de kaldırılır.`) && void run(() => api(`/tags/${t.id}`, { method: "DELETE" }))}
            >
              Sil
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

/** Renk seçici + HEX kutusu. */
function ColorInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <span className="color-input">
      <input type="color" value={HEX.test(text) ? text : "#000000"} onChange={(e) => {
        setText(e.target.value.toUpperCase());
        onChange(e.target.value.toUpperCase());
      }} aria-label="Renk seç" />
      <input
        className="hex"
        value={text}
        maxLength={7}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => HEX.test(text) ? onChange(text.toUpperCase()) : setText(value)}
        aria-label="HEX renk kodu"
      />
    </span>
  );
}

function Appearance() {
  const { settings, reloadSettings, toast } = useApp();
  const [name, setName] = useState(settings.app_name);
  const [color, setColor] = useState(settings.primary_color);

  async function save() {
    try {
      await api<Settings>("/settings", { method: "PUT", json: { app_name: name, primary_color: color } });
      await reloadSettings();
      toast("Kaydedildi");
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  return (
    <div className="form narrow">
      <label>
        Uygulama adı
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} />
      </label>
      <label>
        Ana renk
        <ColorInput value={color} onChange={setColor} />
      </label>
      <div className="preview-swatch" style={{ background: HEX.test(color) ? color : undefined }}>
        Örnek düğme
      </div>
      <button className="btn primary" onClick={save} disabled={!name.trim() || !HEX.test(color)}>
        Kaydet
      </button>
    </div>
  );
}

function Backups() {
  const { toast } = useApp();
  const [list, setList] = useState<Backup[] | null>(null);
  const [working, setWorking] = useState<string | null>(null);
  const [restoring, setRestoring] = useState<Backup | null>(null);
  const [confirmText, setConfirmText] = useState("");

  const load = useCallback(async () => {
    try {
      setList(await api<Backup[]>("/backups"));
    } catch (e) {
      toast(errorText(e), "error");
    }
  }, [toast]);
  useEffect(() => void load(), [load]);

  async function runJob(label: string, start: () => Promise<Job>) {
    setWorking(label);
    try {
      const job = await start();
      const done = await waitJob(job.id).catch((e) => {
        // Geri yüklemeden sonra oturum değişmiş olabilir
        if ((e as { status?: number }).status === 401) location.href = "/giris";
        throw e;
      });
      if (done.status === "failed") throw new Error(done.error || "İşlem başarısız.");
      toast(`${label} tamamlandı`);
    } catch (e) {
      toast(e instanceof Error && !("status" in e) ? e.message : errorText(e), "error");
    } finally {
      setWorking(null);
      void load();
    }
  }

  async function upload(file: File) {
    const form = new FormData();
    form.append("file", file, file.name);
    setWorking("Yükleme");
    try {
      await api("/backups/upload", { form });
      toast("Yedek yüklendi");
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      setWorking(null);
      void load();
    }
  }

  if (!list) return <Spinner />;
  return (
    <>
      <div className="card-head">
        <h2>Yedekler</h2>
        <div className="row">
          <label className="btn">
            Yedek dosyası yükle
            <input type="file" accept=".zip" hidden onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} />
          </label>
          <button
            className="btn primary"
            disabled={!!working}
            onClick={() => void runJob("Yedekleme", () => api<Job>("/backups", { method: "POST" }))}
          >
            {working === "Yedekleme" ? <Spinner small /> : "Şimdi yedekle"}
          </button>
        </div>
      </div>
      <p className="muted small">
        Otomatik yedek her gün alınır ve son 7 tanesi tutulur. Sunucu arızasına karşı yedekleri düzenli olarak indirip
        başka bir yerde saklayın.
      </p>
      {list.length === 0 ? (
        <p className="muted">Henüz yedek yok.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Yedek</th>
              <th>Tarih</th>
              <th>Boyut</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {list.map((b) => (
              <tr key={b.name}>
                <td>
                  {b.name}
                  {b.automatic && <span className="badge muted">otomatik</span>}
                </td>
                <td>{formatDate(b.created_at)}</td>
                <td>{formatSize(b.size)}</td>
                <td className="row">
                  <a className="btn subtle" href={backupUrl(b.name)} download target={isNative ? "_blank" : undefined}>
                    İndir
                  </a>
                  <button className="btn subtle" disabled={!!working} onClick={() => setRestoring(b)}>
                    Geri yükle
                  </button>
                  <button
                    className="btn danger subtle"
                    disabled={!!working}
                    onClick={async () => {
                      if (!confirm(`${b.name} silinsin mi?`)) return;
                      await api(`/backups/${encodeURIComponent(b.name)}`, { method: "DELETE" }).catch((e) => toast(errorText(e), "error"));
                      void load();
                    }}
                  >
                    Sil
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {working === "Geri yükleme" && (
        <div className="notice">
          <Spinner small /> Geri yükleniyor, lütfen bekleyin…
        </div>
      )}
      {restoring && (
        <Modal
          title="Yedeği geri yükle"
          onClose={() => setRestoring(null)}
          footer={
            <>
              <button className="btn" onClick={() => setRestoring(null)}>
                Vazgeç
              </button>
              <button
                className="btn danger"
                disabled={confirmText.trim().toLocaleUpperCase("tr") !== "GERİ YÜKLE"}
                onClick={() => {
                  const b = restoring;
                  setRestoring(null);
                  setConfirmText("");
                  void runJob("Geri yükleme", () => api<Job>("/backups/restore", { json: { name: b.name, confirm: "GERİ YÜKLE" } }));
                }}
              >
                Geri yükle
              </button>
            </>
          }
        >
          <p>
            <b>{restoring.name}</b> geri yüklenecek. Şu anki tüm belgeler, kullanıcılar ve dosyalar bu yedektekilerle
            değiştirilir. Bu işlem geri alınamaz; önce "Şimdi yedekle" ile güncel durumu yedeklemeniz önerilir.
          </p>
          <label>
            Onaylamak için <b>GERİ YÜKLE</b> yazın
            <input value={confirmText} onChange={(e) => setConfirmText(e.target.value)} />
          </label>
        </Modal>
      )}
    </>
  );
}

export default function Admin() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("sekme") ?? "kullanicilar";
  return (
    <div className="admin">
      <h1>Yönetim</h1>
      <div className="tabs">
        {TABS.map(([key, label]) => (
          <button key={key} className={tab === key ? "on" : ""} onClick={() => setParams({ sekme: key })}>
            {label}
          </button>
        ))}
      </div>
      <section className="card">
        {tab === "kullanicilar" && <Users />}
        {tab === "etiketler" && <Tags />}
        {tab === "gorunum" && <Appearance />}
        {tab === "yedekler" && <Backups />}
      </section>
    </div>
  );
}

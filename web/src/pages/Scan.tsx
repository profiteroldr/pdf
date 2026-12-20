import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, uuid, type Doc, type DocDetail, type Folder } from "../api";
import { useApp } from "../app-context";
import { pickImages, takePhoto, type Shot } from "../capture";
import { Spinner } from "../components/ui";
import { enqueue, subscribe, type NewDoc, type QueueItem } from "../queue";
import { folderOptions } from "./Archive";

interface Target {
  id: string;
  title: string;
  kind: "document" | "book";
  newDoc?: NewDoc;
}

function defaultTitle() {
  return `Tarama ${new Date().toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "short" })}`;
}

export default function Scan() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { toast } = useApp();
  const presetId = params.get("belge");
  const [target, setTarget] = useState<Target | null>(null);
  const [recent, setRecent] = useState<Doc[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [title, setTitle] = useState(defaultTitle);
  const [kind, setKind] = useState<"document" | "book">("document");
  const [folder, setFolder] = useState("");
  const [shots, setShots] = useState<{ id: string; url: string }[]>([]);
  const [spread, setSpread] = useState(true);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [shooting, setShooting] = useState(false);

  useEffect(() => subscribe((items) => setQueue(items)), []);

  useEffect(() => {
    if (presetId) {
      api<DocDetail>(`/documents/${presetId}`)
        .then((d) => setTarget({ id: d.id, title: d.title, kind: d.kind }))
        .catch(() => toast("Belge açılamadı.", "error"));
      return;
    }
    api<{ items: Doc[] }>("/documents?limit=8")
      .then((r) => setRecent(r.items))
      .catch(() => {});
    api<Folder[]>("/folders")
      .then(setFolders)
      .catch(() => {});
  }, [presetId, toast]);

  // Sayfadan çıkınca önizleme adreslerini bellekten temizle
  const urls = useRef<string[]>([]);
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), []);

  const pending = useMemo(() => (target ? queue.filter((q) => q.docId === target.id) : []), [queue, target]);

  function startNew() {
    const id = uuid();
    const doc: NewDoc = { id, title: title.trim() || defaultTitle(), kind, folder_id: folder || null };
    setTarget({ id, title: doc.title, kind, newDoc: doc });
  }

  async function add(list: Shot[]) {
    if (!target) return;
    for (const shot of list) {
      await enqueue({
        docId: target.id,
        docTitle: target.title,
        newDoc: target.newDoc,
        file: shot.blob,
        fileName: shot.name,
        spread: target.kind === "book" ? spread : null,
      });
      const url = URL.createObjectURL(shot.blob);
      urls.current.push(url);
      setShots((s) => [...s, { id: uuid(), url }]);
    }
  }

  async function shoot() {
    setShooting(true);
    try {
      const shot = await takePhoto();
      if (shot) await add([shot]);
    } finally {
      setShooting(false);
    }
  }

  if (!target) {
    return (
      <div className="scan">
        <h1>Tarama</h1>
        <section className="card">
          <h2>Yeni belge</h2>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              startNew();
            }}
          >
            <label>
              Başlık
              <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} />
            </label>
            <div className="segmented" role="radiogroup" aria-label="Tür">
              <button type="button" className={kind === "document" ? "on" : ""} onClick={() => setKind("document")}>
                Belge
              </button>
              <button type="button" className={kind === "book" ? "on" : ""} onClick={() => setKind("book")}>
                Kitap
              </button>
            </div>
            {folders.length > 0 && (
              <label>
                Klasör
                <select value={folder} onChange={(e) => setFolder(e.target.value)}>
                  <option value="">Klasörsüz</option>
                  {folderOptions(folders).map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button className="btn primary block big">Taramaya başla</button>
          </form>
        </section>
        {recent.length > 0 && (
          <section className="card">
            <h2>Var olan belgeye ekle</h2>
            <div className="recent-list">
              {recent.map((d) => (
                <button key={d.id} className="recent" onClick={() => setTarget({ id: d.id, title: d.title, kind: d.kind })}>
                  <span>{d.title}</span>
                  <span className="muted small">
                    {d.kind === "book" ? "Kitap" : "Belge"} · {d.page_count} sayfa
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}
      </div>
    );
  }

  return (
    <div className="scan">
      <div className="scan-head">
        <div>
          <div className="muted small">{target.kind === "book" ? "Kitap" : "Belge"}</div>
          <h1>{target.title}</h1>
        </div>
      </div>

      {target.kind === "book" && (
        <div className="segmented">
          <button className={spread ? "on" : ""} onClick={() => setSpread(true)}>
            Çift sayfa
          </button>
          <button className={!spread ? "on" : ""} onClick={() => setSpread(false)}>
            Tek sayfa
          </button>
        </div>
      )}

      <button className="shutter" onClick={shoot} disabled={shooting}>
        {shooting ? <Spinner /> : <span aria-hidden>◉</span>}
        <div>{shots.length ? "Sonraki sayfayı çek" : "Fotoğraf çek"}</div>
      </button>
      <div className="row center-row">
        <button className="btn" onClick={async () => void add(await pickImages())}>
          Galeriden seç
        </button>
      </div>
      <p className="hint">İpucu: Kâğıdı koyu renkli bir zemine koyun, sayfanın tamamı görünsün.</p>

      {shots.length > 0 && (
        <>
          <div className="shot-strip">
            {shots.map((s, i) => (
              <div key={s.id} className="shot">
                <img src={s.url} alt={`Çekim ${i + 1}`} />
                <span>{i + 1}</span>
              </div>
            ))}
          </div>
          <div className="scan-status">
            {pending.length === 0 ? (
              <span className="ok-text">Tümü gönderildi</span>
            ) : navigator.onLine ? (
              <span>
                <Spinner small /> {pending.length} fotoğraf gönderiliyor
              </span>
            ) : (
              <span>{pending.length} fotoğraf bağlantı bekliyor (telefonda saklanıyor)</span>
            )}
          </div>
        </>
      )}

      <div className="row center-row">
        {shots.length > 0 ? (
          <button className="btn primary big" onClick={() => navigate(pending.length && !navigator.onLine ? "/" : `/belge/${target.id}`)}>
            Bitti
          </button>
        ) : (
          <Link className="btn" to={presetId ? `/belge/${presetId}` : "/"}>
            Vazgeç
          </Link>
        )}
      </div>
    </div>
  );
}

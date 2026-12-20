import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  api,
  downloadUrl,
  isNative,
  errorText,
  languageName,
  waitJob,
  type DocDetail,
  type Folder,
  type Job,
  type Page,
  type Tag,
} from "../api";
import { useApp } from "../app-context";
import { pickImages } from "../capture";
import { DocBadge, OcrBadge, PageBadge, Spinner, TagChip, Thumb, usePolling } from "../components/ui";
import { enqueue, subscribe, type QueueItem } from "../queue";
import { folderOptions } from "./Archive";

const EXPORTS = [
  { format: "pdf", label: "PDF (aranabilir)" },
  { format: "docx", label: "Word (DOCX)" },
  { format: "txt", label: "Metin (TXT)" },
] as const;

export default function DocumentPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { toast, settings, user } = useApp();
  const [doc, setDoc] = useState<DocDetail | null>(null);
  const [missing, setMissing] = useState(false);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [queued, setQueued] = useState<QueueItem[]>([]);
  const [exporting, setExporting] = useState<{ format: string; progress: number } | null>(null);
  const [editingTitle, setEditingTitle] = useState(false);
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropActive, setDropActive] = useState(false);
  const titleRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      setDoc(await api<DocDetail>(`/documents/${id}`));
    } catch (e) {
      if ((e as { status?: number }).status === 404) setMissing(true);
      else toast(errorText(e), "error");
    }
  }, [id, toast]);

  useEffect(() => {
    void load();
    void Promise.all([api<Folder[]>("/folders"), api<Tag[]>("/tags")])
      .then(([f, t]) => {
        setFolders(f);
        setTags(t);
      })
      .catch(() => {});
  }, [load]);

  useEffect(() => subscribe((items) => setQueued(items.filter((i) => i.docId === id))), [id]);

  // Kuyruktan sayfa gönderildikçe listeyi tazele
  const prevQueued = useRef(0);
  useEffect(() => {
    if (queued.length < prevQueued.current) void load();
    prevQueued.current = queued.length;
  }, [queued.length, load]);

  const working =
    !!doc &&
    (doc.status === "processing" ||
      doc.pages.some((p) => p.ocr_status === "pending" || p.ocr_status === "processing"));
  usePolling(() => void load(), working, 2000);

  if (missing) {
    return (
      <div className="empty">
        Belge bulunamadı. <Link to="/">Arşive dön</Link>
      </div>
    );
  }
  if (!doc) {
    return (
      <div className="center">
        <Spinner />
      </div>
    );
  }
  const d = doc;

  async function patch(body: Record<string, unknown>) {
    try {
      await api(`/documents/${d.id}`, { method: "PATCH", json: body });
      await load();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function setDocTags(ids: string[]) {
    try {
      await api(`/documents/${d.id}/tags`, { method: "PUT", json: { tag_ids: ids } });
      await load();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function newTag() {
    const name = prompt("Yeni etiket adı");
    if (!name?.trim()) return;
    try {
      const t = await api<Tag>("/tags", { json: { name: name.trim() } });
      setTags((list) => [...list, t]);
      await setDocTags([...tagIds, t.id]);
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function addFiles(files: { blob: Blob; name: string }[]) {
    for (const f of files) {
      await enqueue({ docId: d.id, docTitle: d.title, file: f.blob, fileName: f.name, spread: null });
    }
    if (files.length) toast(`${files.length} görsel yükleniyor`);
  }

  async function exportAs(format: string) {
    setExporting({ format, progress: 0 });
    try {
      const job = await api<Job>(`/documents/${d.id}/export`, { json: { format, include_images: format === "docx" } });
      const done = await waitJob(job.id, (j) => setExporting({ format, progress: j.progress }));
      if (done.status === "failed") throw new Error(done.error || "Dışa aktarma başarısız.");
      if (isNative) {
        // Uygulama içi tarayıcı dosya indiremez; telefonun tarayıcısı indirir.
        window.open(downloadUrl(done.id), "_blank");
      } else {
        const a = document.createElement("a");
        a.href = downloadUrl(done.id);
        a.download = String(done.result?.filename ?? "");
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
      if (Number(done.result?.skipped_pages)) toast(`${done.result?.skipped_pages} sayfa hazır olmadığı için atlandı`);
    } catch (e) {
      toast(e instanceof Error && !("status" in e) ? e.message : errorText(e), "error");
    } finally {
      setExporting(null);
    }
  }

  async function reorder(ids: string[]) {
    try {
      await api(`/documents/${d.id}/pages/order`, { method: "PUT", json: { page_ids: ids } });
      await load();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  function move(page: Page, delta: number) {
    const ids = d.pages.map((p) => p.id);
    const i = ids.indexOf(page.id);
    const j = i + delta;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    void reorder(ids);
  }

  function dropOn(target: Page) {
    if (!dragging || dragging === target.id) return;
    const ids = d.pages.map((p) => p.id).filter((x) => x !== dragging);
    ids.splice(ids.indexOf(target.id), 0, dragging);
    setDragging(null);
    void reorder(ids);
  }

  async function removeDoc() {
    if (!confirm(`"${d.title}" ve tüm sayfaları kalıcı olarak silinsin mi?`)) return;
    try {
      await api(`/documents/${d.id}`, { method: "DELETE" });
      toast("Belge silindi");
      navigate("/");
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function reocr() {
    try {
      await api(`/documents/${d.id}/reocr`, { method: "POST" });
      toast("Metinler yeniden okunuyor");
      await load();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  const tagIds = d.tags.map((t) => t.id);
  const freeTags = tags.filter((t) => !tagIds.includes(t.id));
  const review = d.pages.filter((p) => p.status === "needs_review").length;
  const canDelete = user?.role === "admin" || d.created_by_id === user?.id;
  const languages = Array.from(new Set([d.ocr_language, ...settings.ocr_languages, "tur+eng"]));

  return (
    <div
      className={`document ${dropActive ? "drop-active" : ""}`}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setDropActive(true);
        }
      }}
      onDragLeave={(e) => e.currentTarget === e.target && setDropActive(false)}
      onDrop={(e) => {
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        setDropActive(false);
        void addFiles([...e.dataTransfer.files].filter((f) => f.type.startsWith("image/") || /\.hei[cf]$/i.test(f.name)).map((f) => ({ blob: f, name: f.name })));
      }}
    >
      <div className="doc-head">
        <Link to={d.folder_id ? `/?klasor=${d.folder_id}` : "/"} className="back">
          ← Arşiv
        </Link>
        {editingTitle ? (
          <input
            ref={titleRef}
            className="title-input"
            defaultValue={d.title}
            autoFocus
            maxLength={300}
            onBlur={(e) => {
              setEditingTitle(false);
              const v = e.target.value.trim();
              if (v && v !== d.title) void patch({ title: v });
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
              if (e.key === "Escape") setEditingTitle(false);
            }}
          />
        ) : (
          <h1 className="editable" onClick={() => setEditingTitle(true)} title="Başlığı düzenle">
            {d.title}
          </h1>
        )}
        <DocBadge status={d.status} />
      </div>

      <div className="doc-props">
        <label>
          Tür
          <select value={d.kind} onChange={(e) => void patch({ kind: e.target.value })}>
            <option value="document">Belge</option>
            <option value="book">Kitap (çift sayfa)</option>
          </select>
        </label>
        <label>
          Klasör
          <select value={d.folder_id ?? ""} onChange={(e) => void patch({ folder_id: e.target.value || null })}>
            <option value="">Klasörsüz</option>
            {folderOptions(folders).map((f) => (
              <option key={f.id} value={f.id}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Metin dili
          <select
            value={d.ocr_language}
            onChange={async (e) => {
              await patch({ ocr_language: e.target.value });
              if (d.pages.length && confirm("Sayfaların metni yeni dille yeniden okunsun mu?")) await reocr();
            }}
          >
            {languages.map((l) => (
              <option key={l} value={l}>
                {languageName(l)}
              </option>
            ))}
          </select>
        </label>
        <div className="prop-tags">
          <span className="prop-label">Etiketler</span>
          <div className="chips">
            {d.tags.map((t) => (
              <TagChip key={t.id} name={t.name} color={t.color} onRemove={() => void setDocTags(tagIds.filter((x) => x !== t.id))} />
            ))}
            <select
              className="add-tag"
              value=""
              onChange={(e) => {
                const v = e.target.value;
                if (v === "__yeni__") void newTag();
                else if (v) void setDocTags([...tagIds, v]);
              }}
              aria-label="Etiket ekle"
            >
              <option value="">+ Etiket</option>
              {freeTags.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
              <option value="__yeni__">Yeni etiket…</option>
            </select>
          </div>
        </div>
      </div>

      <div className="doc-actions">
        <Link className="btn primary" to={`/tara?belge=${d.id}`}>
          ◉ Kamerayla tara
        </Link>
        <button className="btn" onClick={async () => void addFiles(await pickImages())}>
          + Görsel ekle
        </button>
        <div className="spacer" />
        {EXPORTS.map((x) => (
          <button key={x.format} className="btn" disabled={!!exporting || !d.page_count} onClick={() => void exportAs(x.format)}>
            {exporting?.format === x.format ? (
              <>
                <Spinner small /> %{exporting.progress}
              </>
            ) : (
              x.label
            )}
          </button>
        ))}
        {canDelete && (
          <button className="btn danger" onClick={removeDoc}>
            Sil
          </button>
        )}
      </div>

      {review > 0 && (
        <div className="notice warn">
          {review} sayfada belge kenarı otomatik bulunamadı. Sayfaya tıklayıp köşeleri ayarlayın.
        </div>
      )}

      {d.pages.length === 0 && queued.length === 0 ? (
        <div className="dropzone">
          Görselleri buraya sürükleyin ya da yukarıdan tarama başlatın.
        </div>
      ) : (
        <div className="page-grid">
          {d.pages.map((p) => (
            <div
              key={p.id}
              className={`page-card ${dragging === p.id ? "dragging" : ""}`}
              draggable
              onDragStart={(e) => {
                setDragging(p.id);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDragEnd={() => setDragging(null)}
              onDragOver={(e) => dragging && e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                dropOn(p);
              }}
            >
              <Link to={`/sayfa/${p.id}`} className="page-link" draggable={false}>
                <Thumb page={p} />
              </Link>
              <div className="page-foot">
                <span className="page-no">
                  {p.position}
                  {p.split !== "none" && <small>{p.split === "left" ? " sol" : " sağ"}</small>}
                </span>
                <span className="page-moves">
                  <button className="icon-btn" onClick={() => move(p, -1)} disabled={p.position === 1} aria-label="Öne al">
                    ‹
                  </button>
                  <button
                    className="icon-btn"
                    onClick={() => move(p, 1)}
                    disabled={p.position === d.pages.length}
                    aria-label="Arkaya al"
                  >
                    ›
                  </button>
                </span>
              </div>
              <div className="page-badges">
                {p.status !== "ready" && <PageBadge status={p.status} />}
                {p.status === "ready" && p.ocr_status !== "done" && <OcrBadge status={p.ocr_status} />}
              </div>
            </div>
          ))}
          {queued.map((q) => (
            <div key={q.id} className="page-card queued">
              <div className="thumb placeholder">{q.error ? "!" : <Spinner />}</div>
              <div className="page-foot">
                <span className="muted small">{q.error ? q.error : navigator.onLine ? "Gönderiliyor" : "Bağlantı bekleniyor"}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, errorText, formatDate, type Doc, type Folder, type Tag } from "../api";
import { useApp } from "../app-context";
import { DocBadge, Empty, Modal, Spinner, TagChip, Thumb, usePolling } from "../components/ui";

const PAGE_SIZE = 40;

interface FolderNode extends Folder {
  children: FolderNode[];
}

function buildTree(folders: Folder[]): FolderNode[] {
  const map = new Map<string, FolderNode>(folders.map((f) => [f.id, { ...f, children: [] }]));
  const roots: FolderNode[] = [];
  for (const node of map.values()) {
    const parent = node.parent_id ? map.get(node.parent_id) : undefined;
    (parent ? parent.children : roots).push(node);
  }
  return roots;
}

/** Klasör seçimi için girintili liste. */
export function folderOptions(folders: Folder[]): { id: string; label: string }[] {
  const out: { id: string; label: string }[] = [];
  const walk = (nodes: FolderNode[], depth: number) =>
    nodes.forEach((n) => {
      out.push({ id: n.id, label: `${"  ".repeat(depth)}${depth ? "└ " : ""}${n.name}` });
      walk(n.children, depth + 1);
    });
  walk(buildTree(folders), 0);
  return out;
}

export function NewDocumentModal({
  folders,
  defaultFolder,
  onClose,
}: {
  folders: Folder[];
  defaultFolder: string | null;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const { toast } = useApp();
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<"document" | "book">("document");
  const [folder, setFolder] = useState(defaultFolder ?? "");
  const [busy, setBusy] = useState(false);

  async function create() {
    if (!title.trim()) return;
    setBusy(true);
    try {
      const doc = await api<Doc>("/documents", { json: { title, kind, folder_id: folder || null } });
      navigate(`/belge/${doc.id}`);
    } catch (e) {
      toast(errorText(e), "error");
      setBusy(false);
    }
  }

  return (
    <Modal
      title="Yeni belge"
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>
            Vazgeç
          </button>
          <button className="btn primary" onClick={create} disabled={busy || !title.trim()}>
            Oluştur
          </button>
        </>
      }
    >
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          void create();
        }}
      >
        <label>
          Başlık
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} required />
        </label>
        <div className="segmented" role="radiogroup" aria-label="Tür">
          <button type="button" className={kind === "document" ? "on" : ""} onClick={() => setKind("document")}>
            Belge
          </button>
          <button type="button" className={kind === "book" ? "on" : ""} onClick={() => setKind("book")}>
            Kitap (çift sayfa)
          </button>
        </div>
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
      </form>
    </Modal>
  );
}

function FolderTree({
  nodes,
  selected,
  onSelect,
  onRename,
  onDelete,
  onAdd,
}: {
  nodes: FolderNode[];
  selected: string | null;
  onSelect: (id: string) => void;
  onRename: (f: Folder) => void;
  onDelete: (f: Folder) => void;
  onAdd: (parent: Folder) => void;
}) {
  return (
    <ul className="tree">
      {nodes.map((n) => (
        <li key={n.id}>
          <div className={`tree-row ${selected === n.id ? "on" : ""}`}>
            <button className="tree-name" onClick={() => onSelect(n.id)}>
              <span aria-hidden>▸</span> {n.name}
              {n.document_count > 0 && <span className="count">{n.document_count}</span>}
            </button>
            <span className="tree-actions">
              <button className="icon-btn" title="Alt klasör" onClick={() => onAdd(n)}>
                +
              </button>
              <button className="icon-btn" title="Yeniden adlandır" onClick={() => onRename(n)}>
                ✎
              </button>
              <button className="icon-btn" title="Sil" onClick={() => onDelete(n)}>
                🗑
              </button>
            </span>
          </div>
          {n.children.length > 0 && (
            <FolderTree
              nodes={n.children}
              selected={selected}
              onSelect={onSelect}
              onRename={onRename}
              onDelete={onDelete}
              onAdd={onAdd}
            />
          )}
        </li>
      ))}
    </ul>
  );
}

export default function Archive() {
  const { toast } = useApp();
  const [params, setParams] = useSearchParams();
  const folderId = params.get("klasor");
  const tagId = params.get("etiket");
  const unfiled = params.get("klasorsuz") === "1";
  const kind = params.get("tur") ?? "";
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [total, setTotal] = useState(0);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [creating, setCreating] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [sidebar, setSidebar] = useState(false);

  const query = useMemo(() => {
    const q = new URLSearchParams();
    if (folderId) q.set("folder_id", folderId);
    if (unfiled) q.set("unfiled", "true");
    if (tagId) q.set("tag_id", tagId);
    if (kind) q.set("kind", kind);
    return q;
  }, [folderId, tagId, unfiled, kind]);

  const load = useCallback(
    async (offset = 0) => {
      const q = new URLSearchParams(query);
      q.set("limit", String(offset ? PAGE_SIZE : Math.max(PAGE_SIZE, docs?.length ?? 0)));
      q.set("offset", String(offset));
      try {
        const r = await api<{ items: Doc[]; total: number }>(`/documents?${q}`);
        setDocs((prev) => (offset ? [...(prev ?? []), ...r.items] : r.items));
        setTotal(r.total);
      } catch (e) {
        toast(errorText(e), "error");
        setDocs((d) => d ?? []);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [query, toast],
  );

  const loadSide = useCallback(async () => {
    try {
      const [f, t] = await Promise.all([api<Folder[]>("/folders"), api<Tag[]>("/tags")]);
      setFolders(f);
      setTags(t);
    } catch {
      /* çevrim dışı */
    }
  }, []);

  useEffect(() => {
    setDocs(null);
    void load(0);
  }, [load]);
  useEffect(() => void loadSide(), [loadSide]);
  usePolling(() => void load(0), !!docs?.some((d) => d.status === "processing"), 4000);

  const tree = useMemo(() => buildTree(folders), [folders]);
  const currentFolder = folders.find((f) => f.id === folderId);
  const currentTag = tags.find((t) => t.id === tagId);

  function select(next: Record<string, string | null>) {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(next)) if (v) p.set(k, v);
    if (kind && !("tur" in next)) p.set("tur", kind);
    setParams(p);
    setSidebar(false);
  }

  async function addFolder(parent: Folder | null) {
    const name = prompt(parent ? `"${parent.name}" içinde yeni klasör adı` : "Yeni klasör adı");
    if (!name?.trim()) return;
    try {
      await api("/folders", { json: { name, parent_id: parent?.id ?? null } });
      await loadSide();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function renameFolder(f: Folder) {
    const name = prompt("Klasörün yeni adı", f.name);
    if (!name?.trim() || name === f.name) return;
    try {
      await api(`/folders/${f.id}`, { method: "PATCH", json: { name } });
      await loadSide();
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function deleteFolder(f: Folder) {
    if (!confirm(`"${f.name}" ve alt klasörleri silinsin mi? İçindeki belgeler silinmez, klasörsüz kalır.`)) return;
    try {
      await api(`/folders/${f.id}`, { method: "DELETE" });
      if (folderId === f.id) select({});
      await Promise.all([loadSide(), load(0)]);
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  async function more() {
    setLoadingMore(true);
    await load(docs?.length ?? 0);
    setLoadingMore(false);
  }

  const heading = currentFolder?.name ?? (unfiled ? "Klasörsüz" : currentTag ? `Etiket: ${currentTag.name}` : "Tüm belgeler");

  return (
    <div className="archive">
      <aside className={`sidebar ${sidebar ? "open" : ""}`}>
        <button className={`side-item ${!folderId && !unfiled && !tagId ? "on" : ""}`} onClick={() => select({})}>
          Tüm belgeler
        </button>
        <button className={`side-item ${unfiled ? "on" : ""}`} onClick={() => select({ klasorsuz: "1" })}>
          Klasörsüz
        </button>
        <div className="side-head">
          <span>Klasörler</span>
          <button className="icon-btn" title="Yeni klasör" onClick={() => void addFolder(null)}>
            +
          </button>
        </div>
        <FolderTree
          nodes={tree}
          selected={folderId}
          onSelect={(id) => select({ klasor: id })}
          onRename={renameFolder}
          onDelete={deleteFolder}
          onAdd={(p) => void addFolder(p)}
        />
        {tags.length > 0 && (
          <>
            <div className="side-head">
              <span>Etiketler</span>
            </div>
            <div className="side-tags">
              {tags.map((t) => (
                <button
                  key={t.id}
                  className={`tag-filter ${tagId === t.id ? "on" : ""}`}
                  onClick={() => select({ etiket: tagId === t.id ? null : t.id })}
                >
                  <TagChip name={t.name} color={t.color} />
                </button>
              ))}
            </div>
          </>
        )}
      </aside>
      <section className="archive-main">
        <div className="toolbar">
          <button className="btn sidebar-toggle" onClick={() => setSidebar((s) => !s)}>
            ☰ Klasörler
          </button>
          <h1>{heading}</h1>
          <span className="muted">{total} belge</span>
          <div className="spacer" />
          <select
            value={kind}
            onChange={(e) => {
              const p = new URLSearchParams(params);
              if (e.target.value) p.set("tur", e.target.value);
              else p.delete("tur");
              setParams(p);
            }}
            aria-label="Tür"
          >
            <option value="">Tüm türler</option>
            <option value="document">Belgeler</option>
            <option value="book">Kitaplar</option>
          </select>
          <button className="btn primary" onClick={() => setCreating(true)}>
            + Yeni belge
          </button>
        </div>
        {docs === null ? (
          <div className="center">
            <Spinner />
          </div>
        ) : docs.length === 0 ? (
          <Empty>
            Burada henüz belge yok.
            <div className="empty-actions">
              <Link className="btn primary" to="/tara">
                Tarama başlat
              </Link>
              <button className="btn" onClick={() => setCreating(true)}>
                Dosyadan belge oluştur
              </button>
            </div>
          </Empty>
        ) : (
          <>
            <div className="doc-grid">
              {docs.map((d) => (
                <Link key={d.id} to={`/belge/${d.id}`} className="doc-card">
                  <DocCover doc={d} />
                  <div className="doc-info">
                    <div className="doc-title" title={d.title}>
                      {d.title}
                    </div>
                    <div className="doc-meta">
                      {d.kind === "book" ? "Kitap" : "Belge"} · {d.page_count} sayfa · {formatDate(d.updated_at)}
                    </div>
                    <div className="doc-tags">
                      {d.status !== "ready" && <DocBadge status={d.status} />}
                      {d.tags.map((t) => (
                        <TagChip key={t.id} name={t.name} color={t.color} />
                      ))}
                    </div>
                  </div>
                </Link>
              ))}
            </div>
            {docs.length < total && (
              <div className="center">
                <button className="btn" onClick={more} disabled={loadingMore}>
                  {loadingMore ? <Spinner small /> : "Daha fazla göster"}
                </button>
              </div>
            )}
          </>
        )}
      </section>
      {creating && <NewDocumentModal folders={folders} defaultFolder={folderId} onClose={() => setCreating(false)} />}
    </div>
  );
}

function DocCover({ doc }: { doc: Doc }) {
  if (!doc.cover_page_id) return <div className="thumb placeholder cover">{doc.kind === "book" ? "📖" : "📄"}</div>;
  // Kapak için yalnızca kimlik yeterli; revizyon bilinmediğinden belge güncellenme zamanı kullanılır.
  const page = {
    id: doc.cover_page_id,
    revision: new Date(doc.updated_at).getTime(),
    position: 1,
    width: 1,
    status: "ready",
  } as never;
  return (
    <div className="cover">
      <Thumb page={page} alt={doc.title} />
    </div>
  );
}

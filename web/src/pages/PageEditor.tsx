import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, errorText, imageUrl, type DocDetail, type Page, type PageFilter } from "../api";
import { useApp } from "../app-context";
import { OcrBadge, PageBadge, Spinner, usePolling } from "../components/ui";

type Pt = [number, number];

const FILTERS: { value: PageFilter; label: string }[] = [
  { value: "color", label: "Renkli belge" },
  { value: "gray", label: "Gri" },
  { value: "bw", label: "Siyah-beyaz" },
  { value: "original", label: "Orijinal" },
];

function fullFrame(p: Page): Pt[] {
  const w = p.original_width - 1;
  const h = p.original_height - 1;
  return [
    [0, 0],
    [w, 0],
    [w, h],
    [0, h],
  ];
}

const lerp = (a: Pt, b: Pt, t: number): Pt => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

/** Orijinal fotoğraf üzerinde köşe (ve kitapta cilt çizgisi) düzenleyici. */
function CornerEditor({
  page,
  corners,
  onCorners,
  split,
  onSplit,
}: {
  page: Page;
  corners: Pt[];
  onCorners: (c: Pt[]) => void;
  split: number | null;
  onSplit: (s: number) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<number | "split" | null>(null);
  const W = page.original_width;
  const H = page.original_height;
  const r = Math.max(W, H) * 0.018;

  const toSvg = (e: React.PointerEvent): Pt => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return [Math.min(W - 1, Math.max(0, p.x)), Math.min(H - 1, Math.max(0, p.y))];
  };

  const onMove = (e: React.PointerEvent) => {
    if (drag === null) return;
    const p = toSvg(e);
    if (drag === "split") {
      const [tl, tr] = corners;
      const dx = tr[0] - tl[0];
      const dy = tr[1] - tl[1];
      const t = ((p[0] - tl[0]) * dx + (p[1] - tl[1]) * dy) / (dx * dx + dy * dy || 1);
      onSplit(Math.round(Math.min(0.8, Math.max(0.2, t)) * 1000) / 1000);
    } else {
      const next = corners.map((c, i) => (i === drag ? p : c)) as Pt[];
      onCorners(next);
    }
  };

  const [tl, tr, br, bl] = corners;
  const splitTop = split !== null ? lerp(tl, tr, split) : null;
  const splitBottom = split !== null ? lerp(bl, br, split) : null;

  return (
    <div className="corner-wrap">
    <div className="corner-editor">
      <img src={imageUrl(page, "original")} alt="Orijinal fotoğraf" draggable={false} />
      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        onPointerMove={onMove}
        onPointerUp={() => setDrag(null)}
        onPointerCancel={() => setDrag(null)}
      >
        <polygon
          points={corners.map((c) => c.join(",")).join(" ")}
          className="quad"
          strokeWidth={Math.max(W, H) * 0.004}
        />
        {splitTop && splitBottom && (
          <>
            <line
              x1={splitTop[0]}
              y1={splitTop[1]}
              x2={splitBottom[0]}
              y2={splitBottom[1]}
              className="split-line"
              strokeWidth={Math.max(W, H) * 0.004}
            />
            <circle
              cx={(splitTop[0] + splitBottom[0]) / 2}
              cy={(splitTop[1] + splitBottom[1]) / 2}
              r={r}
              className="handle split"
              onPointerDown={(e) => {
                (e.target as Element).setPointerCapture(e.pointerId);
                setDrag("split");
              }}
            />
          </>
        )}
        {corners.map((c, i) => (
          <circle
            key={i}
            cx={c[0]}
            cy={c[1]}
            r={r}
            className="handle"
            onPointerDown={(e) => {
              (e.target as Element).setPointerCapture(e.pointerId);
              setDrag(i);
            }}
          />
        ))}
      </svg>
    </div>
    </div>
  );
}

export default function PageEditor() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { toast, user } = useApp();
  const [page, setPage] = useState<Page | null>(null);
  const [doc, setDoc] = useState<DocDetail | null>(null);
  const [corners, setCorners] = useState<Pt[] | null>(null);
  const [split, setSplit] = useState<number | null>(null);
  const [cornersDirty, setCornersDirty] = useState(false);
  const [splitDirty, setSplitDirty] = useState(false);
  const [tab, setTab] = useState<"duzelt" | "metin">("duzelt");
  const [text, setText] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const p = await api<Page>(`/pages/${id}`);
      setPage(p);
      return p;
    } catch (e) {
      toast(errorText(e), "error");
      return null;
    }
  }, [id, toast]);

  useEffect(() => {
    setCorners(null);
    setCornersDirty(false);
    setSplitDirty(false);
    setText(null);
    void load().then((p) => {
      if (!p) return;
      setCorners((p.corners as Pt[] | null) ?? fullFrame(p));
      setSplit(p.split !== "none" ? (p.split_at ?? 0.5) : null);
      void api<DocDetail>(`/documents/${p.document_id}`).then(setDoc).catch(() => {});
    });
  }, [load]);

  const busy = !!page && (page.status === "processing" || page.ocr_status === "processing" || page.ocr_status === "pending");
  usePolling(
    () =>
      void load().then((p) => {
        if (p && p.status !== "processing") {
          if (!cornersDirty) setCorners((p.corners as Pt[] | null) ?? fullFrame(p));
          if (!splitDirty && p.split !== "none") setSplit(p.split_at ?? 0.5);
        }
      }),
    busy,
    1500,
  );

  useEffect(() => {
    if (tab === "metin" && page?.ocr_status === "done") {
      void api<{ text: string | null }>(`/pages/${id}/text`)
        .then((t) => setText(t.text ?? ""))
        .catch(() => setText(""));
    }
  }, [tab, page?.ocr_status, page?.revision, id]);

  if (!page || !corners) {
    return (
      <div className="center">
        <Spinner />
      </div>
    );
  }
  const p = page;

  async function save(extra: Record<string, unknown> = {}) {
    const body: Record<string, unknown> = { ...extra };
    if (cornersDirty) body.corners = corners;
    if (splitDirty && p.split !== "none") body.split_at = split;
    if (!Object.keys(body).length) return;
    setSaving(true);
    try {
      const r = await api<{ page: Page }>(`/pages/${p.id}`, { method: "PATCH", json: body });
      setPage(r.page);
      setCornersDirty(false);
      setSplitDirty(false);
      setText(null);
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!confirm("Bu sayfa silinsin mi?")) return;
    try {
      await api(`/pages/${p.id}`, { method: "DELETE" });
      navigate(`/belge/${p.document_id}`);
    } catch (e) {
      toast(errorText(e), "error");
    }
  }

  const pages = doc?.pages ?? [];
  const idx = pages.findIndex((x) => x.id === p.id);
  const prev = idx > 0 ? pages[idx - 1] : null;
  const next = idx >= 0 && idx < pages.length - 1 ? pages[idx + 1] : null;
  const canDelete = user?.role === "admin" || doc?.created_by_id === user?.id;

  return (
    <div className="editor">
      <div className="editor-head">
        <Link to={`/belge/${p.document_id}`} className="back">
          ← {doc?.title ?? "Belge"}
        </Link>
        <h1>
          Sayfa {p.position}
          {p.split !== "none" && <small> ({p.split === "left" ? "sol" : "sağ"})</small>}
        </h1>
        <PageBadge status={p.status} />
        {p.status === "ready" && <OcrBadge status={p.ocr_status} />}
        <div className="spacer" />
        <button className="btn" disabled={!prev} onClick={() => prev && navigate(`/sayfa/${prev.id}`)}>
          ‹ Önceki
        </button>
        <button className="btn" disabled={!next} onClick={() => next && navigate(`/sayfa/${next.id}`)}>
          Sonraki ›
        </button>
      </div>

      <div className="tabs">
        <button className={tab === "duzelt" ? "on" : ""} onClick={() => setTab("duzelt")}>
          Düzelt
        </button>
        <button className={tab === "metin" ? "on" : ""} onClick={() => setTab("metin")}>
          Metin {p.ocr_confidence != null && <small>%{Math.round(p.ocr_confidence)}</small>}
        </button>
      </div>

      {tab === "duzelt" ? (
        <div className="editor-body">
          <section className="editor-pane">
            <div className="pane-title">Orijinal fotoğraf</div>
            <CornerEditor
              page={p}
              corners={corners}
              onCorners={(c) => {
                setCorners(c);
                setCornersDirty(true);
              }}
              split={split}
              onSplit={(s) => {
                setSplit(s);
                setSplitDirty(true);
              }}
            />
            <div className="row">
              <button className="btn" onClick={() => void save({ auto_detect: true })} disabled={saving}>
                Köşeleri otomatik bul
              </button>
              <button
                className="btn"
                onClick={() => {
                  setCorners(fullFrame(p));
                  setCornersDirty(true);
                }}
              >
                Tüm fotoğraf
              </button>
              <div className="spacer" />
              <button
                className="btn primary"
                disabled={(!cornersDirty && !splitDirty) || saving}
                onClick={() => void save()}
              >
                {saving ? <Spinner small /> : "Uygula"}
              </button>
            </div>
          </section>
          <section className="editor-pane">
            <div className="pane-title">Sonuç</div>
            <div className="preview">
              {p.status === "processing" ? (
                <div className="preview-wait">
                  <Spinner />
                </div>
              ) : p.width ? (
                <img src={imageUrl(p, "processed")} alt="İşlenmiş sayfa" />
              ) : (
                <div className="preview-wait">Önizleme yok</div>
              )}
            </div>
            <div className="controls">
              <div className="segmented" role="radiogroup" aria-label="Filtre">
                {FILTERS.map((f) => (
                  <button
                    key={f.value}
                    className={p.filter === f.value ? "on" : ""}
                    disabled={saving}
                    onClick={() => p.filter !== f.value && void save({ filter: f.value })}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <div className="row">
                <button className="btn" disabled={saving} onClick={() => void save({ rotation: (p.rotation + 270) % 360 })}>
                  ⟲ Sola döndür
                </button>
                <button className="btn" disabled={saving} onClick={() => void save({ rotation: (p.rotation + 90) % 360 })}>
                  ⟳ Sağa döndür
                </button>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={p.dewarp}
                    disabled={saving}
                    onChange={(e) => void save({ dewarp: e.target.checked })}
                  />
                  Kıvrım düzeltme
                </label>
              </div>
              {canDelete && (
                <button className="btn danger subtle" onClick={remove}>
                  Sayfayı sil
                </button>
              )}
            </div>
          </section>
        </div>
      ) : (
        <div className="text-pane">
          {p.ocr_status !== "done" ? (
            <div className="center">
              {p.ocr_status === "failed" ? "Metin okunamadı." : <Spinner />}
            </div>
          ) : text === null ? (
            <div className="center">
              <Spinner />
            </div>
          ) : (
            <>
              <div className="row">
                <button
                  className="btn"
                  onClick={() => void navigator.clipboard?.writeText(text).then(() => toast("Metin kopyalandı"))}
                >
                  Metni kopyala
                </button>
              </div>
              <pre className="ocr-text">{text || "Bu sayfada metin bulunamadı."}</pre>
            </>
          )}
        </div>
      )}
    </div>
  );
}

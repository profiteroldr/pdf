import { useEffect, useRef, useState, type ReactNode } from "react";
import { imageUrl, type DocStatus, type OcrStatus, type Page, type PageStatus } from "../api";

export function Spinner({ small }: { small?: boolean }) {
  return <span className={small ? "spinner small" : "spinner"} aria-label="Yükleniyor" />;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

const DOC_STATUS: Record<DocStatus, [string, string]> = {
  draft: ["Boş", "muted"],
  processing: ["İşleniyor", "info"],
  ready: ["Hazır", "ok"],
  failed: ["Hata var", "error"],
};

const PAGE_STATUS: Record<PageStatus, [string, string]> = {
  uploaded: ["Yüklendi", "muted"],
  processing: ["İşleniyor", "info"],
  needs_review: ["Kontrol et", "warn"],
  ready: ["Hazır", "ok"],
  failed: ["Hata", "error"],
};

const OCR_STATUS: Record<OcrStatus, [string, string]> = {
  pending: ["Metin bekliyor", "muted"],
  processing: ["Metin okunuyor", "info"],
  done: ["Metin hazır", "ok"],
  failed: ["Metin okunamadı", "error"],
};

export function Badge({ label, tone }: { label: string; tone: string }) {
  return <span className={`badge ${tone}`}>{label}</span>;
}

export function DocBadge({ status }: { status: DocStatus }) {
  const [l, t] = DOC_STATUS[status];
  return <Badge label={l} tone={t} />;
}

export function PageBadge({ status }: { status: PageStatus }) {
  const [l, t] = PAGE_STATUS[status];
  return <Badge label={l} tone={t} />;
}

export function OcrBadge({ status }: { status: OcrStatus }) {
  const [l, t] = OCR_STATUS[status];
  return <Badge label={l} tone={t} />;
}

/** Sayfa küçük görseli; işlenmemişse yer tutucu gösterir. */
export function Thumb({ page, alt }: { page: Page | null; alt?: string }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [page?.id, page?.revision]);
  if (!page || !page.width || failed) {
    return (
      <div className="thumb placeholder">
        {page && (page.status === "processing" || page.status === "uploaded") ? <Spinner /> : <span>—</span>}
      </div>
    );
  }
  return (
    <img
      className="thumb"
      src={imageUrl(page, "thumbnail")}
      alt={alt ?? `Sayfa ${page.position}`}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}

export function Modal({
  title,
  onClose,
  children,
  footer,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    ref.current?.querySelector<HTMLElement>("input, select, textarea, button")?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Kapat">
            ✕
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

/** Ekranda kalan sürece belirli aralıkla çalışan yenileme. */
export function usePolling(fn: () => void, active: boolean, ms = 2000) {
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => saved.current(), ms);
    return () => clearInterval(t);
  }, [active, ms]);
}

export function TagChip({ name, color, onRemove }: { name: string; color: string; onRemove?: () => void }) {
  return (
    <span className="tag-chip">
      <span className="dot" style={{ background: color }} />
      {name}
      {onRemove && (
        <button className="chip-x" onClick={onRemove} aria-label={`${name} etiketini kaldır`}>
          ✕
        </button>
      )}
    </span>
  );
}

import { Fragment, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorText, type SearchResult } from "../api";
import { useApp } from "../app-context";
import { Empty, Spinner, TagChip } from "../components/ui";

/** Sunucunun «» ile işaretlediği eşleşmeleri vurgular (HTML kullanılmadan). */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(«[^»]*»)/g);
  return (
    <span>
      {parts.map((part, i) =>
        part.startsWith("«") ? <mark key={i}>{part.slice(1, -1)}</mark> : <Fragment key={i}>{part}</Fragment>,
      )}
    </span>
  );
}

export default function SearchPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const { toast } = useApp();
  const [input, setInput] = useState(q);
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [total, setTotal] = useState(0);

  useEffect(() => {
    setInput(q);
    if (q.trim().length < 2) {
      setResults(null);
      return;
    }
    setResults(null);
    const ctrl = new AbortController();
    api<{ items: SearchResult[]; total: number }>(`/search?q=${encodeURIComponent(q)}&limit=50`, { signal: ctrl.signal })
      .then((r) => {
        setResults(r.items);
        setTotal(r.total);
      })
      .catch((e) => {
        if ((e as Error).name !== "AbortError") {
          toast(errorText(e), "error");
          setResults([]);
        }
      });
    return () => ctrl.abort();
  }, [q, toast]);

  return (
    <div className="search-page">
      <form
        className="search-big"
        onSubmit={(e) => {
          e.preventDefault();
          setParams(input.trim() ? { q: input.trim() } : {});
        }}
      >
        <input
          type="search"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={'Kelime veya "kelime öbeği"'}
          autoFocus
          aria-label="Ara"
        />
        <button className="btn primary">Ara</button>
      </form>
      {q.trim().length < 2 ? (
        <p className="muted">Belge başlıklarında ve taranmış sayfaların metninde arar.</p>
      ) : results === null ? (
        <div className="center">
          <Spinner />
        </div>
      ) : results.length === 0 ? (
        <Empty>"{q}" için sonuç bulunamadı.</Empty>
      ) : (
        <>
          <p className="muted">{total} belgede bulundu</p>
          <div className="results">
            {results.map((r) => (
              <div key={r.document.id} className="result">
                <Link to={`/belge/${r.document.id}`} className="result-title">
                  {r.document.title}
                </Link>
                <div className="doc-tags">
                  {r.document.tags.map((t) => (
                    <TagChip key={t.id} name={t.name} color={t.color} />
                  ))}
                </div>
                {r.hits.map((h) => (
                  <Link key={h.page_id} to={`/sayfa/${h.page_id}`} className="hit">
                    <span className="hit-page">Sayfa {h.position}</span>
                    <Snippet text={h.snippet} />
                  </Link>
                ))}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

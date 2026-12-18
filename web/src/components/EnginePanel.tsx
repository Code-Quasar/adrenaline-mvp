import type { EngineCatalog } from "../types";

interface Props {
  open: boolean;
  catalog: EngineCatalog | null;
  onClose: () => void;
}

export function EnginePanel({ open, catalog, onClose }: Props) {
  if (!open) return null;
  return (
    <div className="drawer-backdrop" role="presentation" onMouseDown={onClose}>
      <aside className="engine-drawer" role="dialog" aria-modal="true" aria-label="Engine catalog" onMouseDown={(event) => event.stopPropagation()}>
        <div className="drawer-heading">
          <div><span className="eyebrow">Read-only</span><h2>Engine catalog</h2></div>
          <button type="button" onClick={onClose}>×</button>
        </div>
        {!catalog && <div className="drawer-loading">Loading catalog…</div>}
        {catalog && (
          <>
            <h3>Models</h3>
            <div className="model-list">
              {catalog.models.map((model) => (
                <details key={String(model.id)}>
                  <summary>
                    <div><strong>{String(model.display_name)}</strong><code>{String(model.id)}</code></div>
                    <span>{String((model.limits as Record<string, unknown>).kind)}</span>
                  </summary>
                  <pre>{JSON.stringify(model, null, 2)}</pre>
                </details>
              ))}
            </div>
            <h3>Price versions</h3>
            <div className="price-table">
              {catalog.prices.map((price, index) => (
                <div key={`${String(price.model)}-${String(price.unit)}-${index}`}>
                  <span><strong>{String(price.unit).replaceAll("_", " ")}</strong><small>{String(price.model)}</small></span>
                  <b>${String(price.usd_per_million)} / 1M</b>
                  <time>{String(price.effective_from)}</time>
                </div>
              ))}
            </div>
          </>
        )}
      </aside>
    </div>
  );
}

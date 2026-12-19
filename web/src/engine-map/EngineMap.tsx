import { useCallback, useEffect, useMemo, useState } from "react";
import { layoutTree } from "./tree";
import { TreeView } from "./TreeView";
import type { CostClass, EngineGraph, EngineNode, NodeStatus } from "./types";
import "./engine-map.css";

const STATUS_LABEL: Record<NodeStatus, string> = {
  working: "Working",
  partial: "Partial",
  planned: "Planned",
};

const COST_LABEL: Record<CostClass, string> = { free: "free", reasoning: "reasoning ¢", paid: "paid $" };

interface Props {
  load: () => Promise<EngineGraph>;
}

/** The engine, drawn from its manifests: the feature tree, the middleware around it, the platform under it. */
export function EngineMap({ load }: Props) {
  const [graph, setGraph] = useState<EngineGraph | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [hidden, setHidden] = useState<Set<NodeStatus>>(new Set());
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const refresh = useCallback(() => {
    setError(null);
    load()
      .then(setGraph)
      .catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Could not load the graph"));
  }, [load]);
  useEffect(refresh, [refresh]);

  const index = useMemo(() => buildIndex(graph), [graph]);
  const tree = useMemo(
    () => (graph ? layoutTree(graph, index.children, collapsed, hidden) : null),
    [graph, index, collapsed, hidden],
  );
  const focus = hovered ?? selected;
  const lit = useMemo(() => (focus ? related(index, focus) : null), [index, focus]);

  if (error) return <div className="map-empty">{error}</div>;
  if (!graph || !tree) return <div className="map-empty">Reading the engine…</div>;

  const flip = <T,>(set: Set<T>, value: T) => {
    const next = new Set(set);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    return next;
  };
  const focused = focus ? index.byId.get(focus) : undefined;
  const chain = graph.middleware.map((id) => index.byId.get(id)).filter((n): n is EngineNode => !!n);
  const platform = graph.nodes.filter((n) => (n.area === "platform" || n.area === "app") && n.kind !== "layer" && n.kind !== "group");
  const detail = selected ? index.byId.get(selected) : undefined;

  return (
    <section className="engine-map">
      <header className="map-toolbar">
        <div>
          <span className="eyebrow">Read from the manifests on disk</span>
          <h1>Engine map</h1>
        </div>
        <div className="map-filters">
          {(["working", "partial", "planned"] as const).map((status) => (
            <button
              key={status}
              type="button"
              className={`map-filter status-${status} ${hidden.has(status) ? "off" : ""}`}
              onClick={() => setHidden((current) => flip(current, status))}
            >
              <i />
              {STATUS_LABEL[status]} <b>{graph.counts[status]}</b>
            </button>
          ))}
          <button type="button" className="map-refresh" onClick={refresh}>
            Refresh
          </button>
        </div>
      </header>

      <div className="chain-strip">
        <span className="chain-label">Every call runs through</span>
        <div className="chain">
          {chain.map((step, at) => {
            const wraps = !focused?.cost || focused.area !== "feature" || (step.applies ?? []).includes(focused.cost);
            return (
              <span key={step.id} className="chain-step">
                {at > 0 && <span className="chain-arrow">→</span>}
                <button
                  type="button"
                  className={`chain-chip status-${step.status} ${selected === step.id ? "selected" : ""} ${wraps ? "" : "off"}`}
                  onClick={() => setSelected(step.id)}
                  onMouseEnter={() => setHovered(step.id)}
                  onMouseLeave={() => setHovered(null)}
                >
                  <i />
                  {step.title}
                </button>
              </span>
            );
          })}
          <span className="chain-arrow">→</span>
          <span className="chain-feature">{focused?.area === "feature" && focused.kind !== "layer" ? focused.title : "the feature"}</span>
        </div>
      </div>

      <div className="map-body">
        <div className="map-main">
          <TreeView
            tree={tree}
            selected={selected}
            lit={lit}
            collapsed={collapsed}
            onSelect={setSelected}
            onHover={setHovered}
            onToggle={(id) => setCollapsed((current) => flip(current, id))}
          />
          <details className="platform-panel">
            <summary>
              Platform and entry points <b>{platform.length}</b>
              <small>the plumbing under the engine, not part of the map</small>
            </summary>
            <div className="platform-chips">
              {platform.map((node) => (
                <button
                  key={node.id}
                  type="button"
                  className={`chain-chip status-${node.status} ${selected === node.id ? "selected" : ""}`}
                  onClick={() => setSelected(node.id)}
                >
                  <i />
                  {node.title}
                  <code>{node.id}</code>
                </button>
              ))}
            </div>
          </details>
        </div>

        <aside className="map-detail">
          {!detail && (
            <div className="map-hint">
              <h2>Pick a box</h2>
              <p>
                The tree holds only what shapes the ad. Each line joins a parent to its own children; pill-shaped boxes are a
                feature's tools. Green is working, amber partial, red designed but not built.
              </p>
              <p>
                Cost, approval, the ledger and the other steps above the tree wrap every call, so they are drawn once. Pick a
                feature to see which of them wrap it, and what it uses.
              </p>
              <p>Add a feature or a tool and refresh; it appears with no other change:</p>
              <pre>{"uv run python -m adrenaline.kernel new decide.environment.weather\nuv run python -m adrenaline.kernel new decide.voice.tools.from_sample"}</pre>
            </div>
          )}
          {detail && <Detail node={detail} index={index} chain={chain} onSelect={setSelected} />}
        </aside>
      </div>
    </section>
  );
}

function Detail({
  node,
  index,
  chain,
  onSelect,
}: {
  node: EngineNode;
  index: Index;
  chain: EngineNode[];
  onSelect: (id: string) => void;
}) {
  const link = (id: string) => (
    <button key={id} type="button" className="map-link" onClick={() => onSelect(id)}>
      {index.byId.get(id)?.title ?? id}
      <code>{id}</code>
    </button>
  );
  const children = index.children.get(node.id) ?? [];
  const tools = children.filter((child) => child.kind === "tool");
  const parts = children.filter((child) => child.kind !== "tool");
  const wrappedBy = node.cost && node.area === "feature" ? chain.filter((step) => (step.applies ?? []).includes(node.cost as CostClass)) : [];
  const wraps =
    node.kind === "middleware"
      ? [...index.byId.values()].filter(
          (n) => n.area === "feature" && n.cost && (n.kind === "capability" || n.kind === "tool") && (node.applies ?? []).includes(n.cost),
        )
      : [];
  const uses = (index.uses.get(node.id) ?? []).filter((id) => index.byId.get(id)?.area !== "platform");
  const platform = (index.uses.get(node.id) ?? []).filter((id) => index.byId.get(id)?.area === "platform");
  const usedBy = index.usedBy.get(node.id) ?? [];
  const kind = node.kind === "layer" ? (node.area === "feature" ? "branch" : node.area) : node.kind === "capability" && node.area === "feature" ? "feature" : node.kind;
  const consumes = node.consumes ?? [];
  const produces = node.produces ?? [];
  const others = [...index.byId.values()].filter((other) => other.id !== node.id);
  const makers = others.filter((other) => (other.produces ?? []).some((type) => consumes.includes(type)));
  const takers = others.filter((other) => (other.consumes ?? []).some((type) => produces.includes(type)));

  return (
    <div className="map-detail-body">
      <span className="eyebrow">{kind}</span>
      <h2>{node.title}</h2>
      <div className="map-pills">
        <span className={`pill status-${node.status}`}>{STATUS_LABEL[node.status]}</span>
        {node.cost && node.kind !== "middleware" && <span className={`pill cost-${node.cost}`}>{COST_LABEL[node.cost]}</span>}
        {node.kind === "middleware" && <span className="pill">step {node.order}</span>}
      </div>
      <p>{node.summary}</p>
      {node.partial && <p className="map-partial">Missing: {node.partial}</p>}
      <code className="map-path">src/adrenaline/{node.id.replaceAll(".", "/")}/</code>
      {node.hands_on && (
        <>
          <h3>Hands on</h3>
          <p className="map-tool">
            <strong>{node.hands_on}</strong>, defined in <code>{node.id}/handoff.py</code>
          </p>
        </>
      )}
      {(consumes.length > 0 || produces.length > 0) && (
        <>
          <h3>Takes → gives</h3>
          <p className="map-tool map-types">
            {consumes.map((type) => <code key={type}>{type}</code>)}
            <span>→</span>
            {produces.map((type) => <strong key={type}>{type}</strong>)}
          </p>
        </>
      )}
      {makers.length > 0 && (
        <>
          <h3>Takes it from</h3>
          {makers.map((other) => link(other.id))}
        </>
      )}
      {takers.length > 0 && (
        <>
          <h3>Feeds</h3>
          {takers.map((other) => link(other.id))}
        </>
      )}
      {node.kind === "tool" && (
        <>
          <h3>Turns</h3>
          <p className="map-tool">
            {(node.sources ?? []).join(", ") || "a source"} → <strong>{node.fills ?? "a setting"}</strong> setting of{" "}
            <button type="button" className="inline-link" onClick={() => node.parent && onSelect(node.parent)}>
              {index.byId.get(node.parent ?? "")?.title}
            </button>
          </p>
        </>
      )}
      {parts.length > 0 && (
        <>
          <h3>Contains</h3>
          {parts.map((child) => link(child.id))}
        </>
      )}
      {tools.length > 0 && (
        <>
          <h3>Tools</h3>
          {tools.map((child) => link(child.id))}
        </>
      )}
      {(node.settings?.length ?? 0) > 0 && (
        <>
          <h3>Settings</h3>
          <ul className="map-settings">
            {node.settings?.map((setting) => (
              <li key={setting.name}>
                <strong>{setting.name}</strong>
                <em>{setting.control}</em>
                <span>{setting.summary}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {wrappedBy.length > 0 && (
        <>
          <h3>Wrapped by, in order</h3>
          <div className="map-chain-list">
            {wrappedBy.map((step) => (
              <button key={step.id} type="button" className={`chain-chip status-${step.status}`} onClick={() => onSelect(step.id)}>
                <i />
                {step.title}
              </button>
            ))}
          </div>
        </>
      )}
      {node.kind === "middleware" && (
        <>
          <h3>Wraps</h3>
          <p>
            {(node.applies ?? []).map((c) => COST_LABEL[c]).join(", ")} calls: {wraps.length} features and tools today.
          </p>
        </>
      )}
      {uses.length > 0 && (
        <>
          <h3>Uses</h3>
          {uses.map(link)}
        </>
      )}
      {usedBy.length > 0 && (
        <>
          <h3>Used by</h3>
          {usedBy.map(link)}
        </>
      )}
      {platform.length > 0 && (
        <>
          <h3>Stands on</h3>
          <div className="map-chain-list">
            {platform.map((id) => (
              <button key={id} type="button" className="chain-chip plain" onClick={() => onSelect(id)}>
                {index.byId.get(id)?.title ?? id}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

interface Index {
  byId: Map<string, EngineNode>;
  children: Map<string, EngineNode[]>;
  usedBy: Map<string, string[]>;
  uses: Map<string, string[]>;
}

function buildIndex(graph: EngineGraph | null): Index {
  const index: Index = { byId: new Map(), children: new Map(), usedBy: new Map(), uses: new Map() };
  if (!graph) return index;
  for (const node of graph.nodes) {
    index.byId.set(node.id, node);
    if (node.parent) index.children.set(node.parent, [...(index.children.get(node.parent) ?? []), node]);
  }
  for (const edge of graph.edges) {
    index.uses.set(edge.source, [...(index.uses.get(edge.source) ?? []), edge.target]);
    index.usedBy.set(edge.target, [...(index.usedBy.get(edge.target) ?? []), edge.source]);
  }
  return index;
}

/** What stays bright while a node is focused: it, its subtree, its path to the root, what it uses and what uses it. */
function related(index: Index, focus: string): Set<string> {
  const lit = new Set<string>(["engine"]);
  const up = (id: string) => {
    let current: string | null | undefined = id;
    while (current) {
      lit.add(current);
      current = index.byId.get(current)?.parent;
    }
  };
  const down = (id: string) => {
    lit.add(id);
    for (const child of index.children.get(id) ?? []) down(child.id);
  };
  up(focus);
  down(focus);
  for (const id of [...(index.uses.get(focus) ?? []), ...(index.usedBy.get(focus) ?? [])]) up(id);
  return lit;
}

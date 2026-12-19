import { type PointerEvent, useEffect, useMemo, useRef, useState } from "react";
import { ROOT_ID, type TreeLayout, linkPath } from "./tree";
import type { NodeStatus } from "./types";

const STATUS_COLOR: Record<NodeStatus, string> = {
  working: "var(--green)",
  partial: "var(--amber)",
  planned: "var(--red)",
};
const COST_MARK = { free: "", reasoning: "¢", paid: "$" } as const;

interface Props {
  tree: TreeLayout;
  selected: string | null;
  lit: Set<string> | null;
  collapsed: Set<string>;
  onSelect: (id: string | null) => void;
  onHover: (id: string | null) => void;
  onToggle: (id: string) => void;
}

interface View {
  x: number;
  y: number;
  k: number;
}

/** The feature tree: a line joins each parent to its own children, and nothing else. */
export function TreeView({ tree, selected, lit, collapsed, onSelect, onHover, onToggle }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 16, y: 16, k: 1 });
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const size = useMemo(() => ({ w: tree.width, h: tree.height }), [tree.width, tree.height]);

  const fit = () => {
    const box = frame.current?.getBoundingClientRect();
    if (!box) return;
    // Fit the width; the tree is read top to bottom, so it scrolls.
    const k = Math.min((box.width - 32) / size.w, 1.15);
    setView({ k, x: (box.width - size.w * k) / 2, y: 18 });
  };
  useEffect(fit, [size]);

  // Plain scrolling moves through the tree; Ctrl or Cmd with the wheel zooms.
  // A native listener, so the page itself does not scroll underneath.
  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const onWheel = (event: globalThis.WheelEvent) => {
      event.preventDefault();
      const box = element.getBoundingClientRect();
      if (!event.ctrlKey && !event.metaKey) {
        setView((v) => {
          const lowest = Math.min(18, box.height - 24 - size.h * v.k);
          return { ...v, x: v.x - event.deltaX, y: Math.min(18, Math.max(lowest, v.y - event.deltaY)) };
        });
        return;
      }
      const px = event.clientX - box.left;
      const py = event.clientY - box.top;
      setView((v) => {
        const k = Math.min(2.5, Math.max(0.25, v.k * (event.deltaY < 0 ? 1.12 : 1 / 1.12)));
        return { k, x: px - ((px - v.x) * k) / v.k, y: py - ((py - v.y) * k) / v.k };
      });
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, [size]);

  const onPointerDown = (event: PointerEvent) => {
    drag.current = { x: event.clientX, y: event.clientY, moved: false };
  };
  const onPointerMove = (event: PointerEvent) => {
    const start = drag.current;
    if (!start || event.buttons !== 1) return;
    const dx = event.clientX - start.x;
    const dy = event.clientY - start.y;
    if (!start.moved && Math.hypot(dx, dy) < 4) return;
    start.moved = true;
    start.x = event.clientX;
    start.y = event.clientY;
    setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
  };
  const released = (id: string | null) => (event: PointerEvent) => {
    event.stopPropagation();
    if (!drag.current?.moved) onSelect(id);
    drag.current = null;
  };
  const dim = (id: string) => (lit && !lit.has(id) ? "dim" : "");

  return (
    <div className="tree-frame" ref={frame}>
      <div className="graph-controls">
        <button type="button" onClick={() => setView((v) => ({ ...v, k: Math.min(2.5, v.k * 1.2) }))}>+</button>
        <button type="button" onClick={() => setView((v) => ({ ...v, k: Math.max(0.25, v.k / 1.2) }))}>−</button>
        <button type="button" onClick={fit}>Fit</button>
      </div>
      <svg className="graph-svg" onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={released(null)}>
        <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
          {tree.links.map(({ from, to }) => (
            <path
              key={`${from.node.id}>${to.node.id}`}
              d={linkPath(from, to)}
              className={`tree-link ${to.node.kind === "tool" ? "tool" : ""} ${lit && !(lit.has(from.node.id) && lit.has(to.node.id)) ? "faint" : ""}`}
            />
          ))}
          {[...tree.placed.values()].map(({ node, x, y, w, h, hasChildren }) => {
            const isTool = node.kind === "tool";
            const isBranch = node.kind === "layer";
            const label =
              node.id === ROOT_ID || isTool
                ? ""
                : isBranch
                  ? node.hands_on
                    ? `→ ${node.hands_on}`
                    : ""
                  : node.id.split(".").slice(1).join(".");
            return (
              <g
                key={node.id}
                className={`tree-node ${node.kind} ${dim(node.id)} ${selected === node.id ? "selected" : ""}`}
                transform={`translate(${x},${y})`}
                onPointerUp={released(node.id === ROOT_ID ? null : node.id)}
                onPointerEnter={() => onHover(node.id === ROOT_ID ? null : node.id)}
                onPointerLeave={() => onHover(null)}
              >
                <title>{node.summary}</title>
                <rect width={w} height={h} rx={isTool ? h / 2 : 9} className="tree-body" />
                <rect x={0} y={isTool ? h / 2 - 5 : 8} width={3} height={isTool ? 10 : h - 16} rx={1.5} fill={STATUS_COLOR[node.status]} />
                <text x={12} y={isTool || !label ? h / 2 + 4.5 : 17} className={isBranch ? "tree-title branch" : "tree-title"}>
                  {clip(node.title, Math.floor((w - 30) / 7.2))}
                  {node.cost && COST_MARK[node.cost] ? <tspan className={`tree-cost ${node.cost}`}> {COST_MARK[node.cost]}</tspan> : null}
                </text>
                {!isTool && label && (
                  <text x={12} y={31} className="tree-id">
                    {clip(label, Math.floor((w - 20) / 6.2))}
                  </text>
                )}
                {hasChildren && node.id !== ROOT_ID && (
                  <g
                    className="tree-toggle"
                    transform={`translate(${w - 14},${h / 2})`}
                    onPointerUp={(event) => {
                      event.stopPropagation();
                      if (!drag.current?.moved) onToggle(node.id);
                      drag.current = null;
                    }}
                  >
                    <circle r={8} />
                    <text y={4} textAnchor="middle">{collapsed.has(node.id) ? "+" : "−"}</text>
                  </g>
                )}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}

const clip = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);

import type { EngineGraph, EngineNode, NodeStatus } from "./types";

export const NODE_W = 172;
export const NODE_H = 40;
export const TOOL_H = 28;
const COLUMN = 214;
const INDENT = 20;
const ROW = 48;
const TOOL_ROW = 36;
const BRANCH_Y = 78;
const LIST_Y = 150;

export const ROOT_ID = "engine";

export interface Placed {
  node: EngineNode;
  x: number;
  y: number;
  w: number;
  h: number;
  depth: number;
  hasChildren: boolean;
}

export interface TreeLayout {
  placed: Map<string, Placed>;
  links: { from: Placed; to: Placed }[];
  width: number;
  height: number;
}

/**
 * The feature tree, read top-down: the engine, its branches in a row, and each
 * branch's features listed beneath it like folders, tools indented under their
 * feature. Lines run only from a parent to its own children.
 */
export function layoutTree(
  graph: EngineGraph,
  children: Map<string, EngineNode[]>,
  collapsed: Set<string>,
  hidden: Set<NodeStatus>,
): TreeLayout {
  const branches = graph.layers
    .map((id) => graph.nodes.find((n) => n.id === id))
    .filter((n): n is EngineNode => !!n && n.area === "feature");
  const root: EngineNode = {
    id: ROOT_ID,
    kind: "layer",
    title: "Engine",
    summary: "Everything that shapes the ad, branch by branch.",
    layer: ROOT_ID,
    area: "feature",
    parent: null,
    status: rollUp(branches),
  };

  // A node shows if it, or something under it, passes the status filter.
  const shows = (node: EngineNode): boolean =>
    (!hidden.has(node.status) && node.kind !== "group") || (children.get(node.id) ?? []).some(shows);
  const kids = (node: EngineNode): EngineNode[] => {
    const list = (children.get(node.id) ?? []).filter(shows);
    // A feature's tools come first, right under it; then its parts, alphabetically by title.
    const byTitle = (a: EngineNode, b: EngineNode) => a.title.localeCompare(b.title);
    return [...list.filter((n) => n.kind === "tool").sort(byTitle), ...list.filter((n) => n.kind !== "tool").sort(byTitle)];
  };

  const placed = new Map<string, Placed>();
  const links: TreeLayout["links"] = [];
  const width = Math.max(branches.length, 1) * COLUMN - (COLUMN - NODE_W);
  const top: Placed = { node: root, x: width / 2 - NODE_W / 2, y: 0, w: NODE_W, h: NODE_H, depth: 0, hasChildren: true };
  placed.set(ROOT_ID, top);
  let height = LIST_Y;

  branches.forEach((branch, column) => {
    const x0 = column * COLUMN;
    const head: Placed = {
      node: branch,
      x: x0,
      y: BRANCH_Y,
      w: NODE_W,
      h: NODE_H,
      depth: 1,
      hasChildren: kids(branch).length > 0,
    };
    placed.set(branch.id, head);
    links.push({ from: top, to: head });
    let y = LIST_Y;
    const walk = (parent: Placed, depth: number) => {
      if (collapsed.has(parent.node.id)) return;
      for (const node of kids(parent.node)) {
        const tool = node.kind === "tool";
        const indent = (depth - 2) * INDENT;
        const me: Placed = {
          node,
          x: x0 + indent,
          y,
          w: NODE_W - indent,
          h: tool ? TOOL_H : NODE_H,
          depth,
          hasChildren: kids(node).length > 0,
        };
        placed.set(node.id, me);
        links.push({ from: parent, to: me });
        y += tool ? TOOL_ROW : ROW;
        walk(me, depth + 1);
      }
    };
    walk(head, 2);
    height = Math.max(height, y);
  });

  return { placed, links, width, height };
}

/** A parent's line to its child: down from the parent, then across into the child. */
export function linkPath(from: Placed, to: Placed): string {
  if (from.depth === 0) {
    // The engine fans out to its branches over one shared rail.
    const sx = from.x + from.w / 2;
    const rail = from.y + from.h + (to.y - from.y - from.h) / 2;
    const tx = to.x + to.w / 2;
    return `M${sx},${from.y + from.h} V${rail} H${tx} V${to.y}`;
  }
  const sx = from.x + 10;
  const ty = to.y + to.h / 2;
  return `M${sx},${from.y + from.h} V${ty - 6} Q${sx},${ty} ${sx + 6},${ty} H${to.x}`;
}

export function rollUp(nodes: EngineNode[]): NodeStatus {
  const statuses = new Set(nodes.map((n) => n.status));
  if (statuses.size === 0 || (statuses.size === 1 && statuses.has("planned"))) return "planned";
  return statuses.size === 1 && statuses.has("working") ? "working" : "partial";
}

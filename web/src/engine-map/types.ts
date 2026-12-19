export type NodeStatus = "working" | "partial" | "planned";
export type NodeKind = "layer" | "group" | "capability" | "tool" | "middleware";
export type CostClass = "free" | "reasoning" | "paid";
export type Area = "app" | "feature" | "middleware" | "platform";

export interface EngineSetting {
  name: string;
  summary: string;
  control: "auto" | "suggest" | "lock";
}

export interface EngineNode {
  id: string;
  kind: NodeKind;
  title: string;
  summary: string;
  layer: string;
  area: Area;
  parent: string | null;
  status: NodeStatus;
  rank?: number;
  hands_on?: string | null;
  cost?: CostClass;
  depends_on?: string[];
  consumes?: string[];
  produces?: string[];
  settings?: EngineSetting[];
  partial?: string | null;
  sources?: string[];
  fills?: string | null;
  order?: number;
  applies?: CostClass[];
}

export interface EngineEdge {
  source: string;
  target: string;
}

export interface EngineGraph {
  version: number;
  layers: string[];
  middleware: string[];
  nodes: EngineNode[];
  edges: EngineEdge[];
  counts: Record<NodeStatus, number>;
}

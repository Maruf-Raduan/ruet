"use client";

import {
  BaseEdge,
  Controls,
  EdgeLabelRenderer,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  getBezierPath,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo } from "react";
import { Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { formatTaka, formatTime } from "@/lib/format";
import { useMoneyMap } from "@/lib/queries";
import type { MoneyMapData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { layOut, NODE, type Flow, type Lane, type Placed } from "./map-layout";

type MoneyNode = Node<{ node: Placed }, "money">;
type LaneNode = Node<{ lane: Lane }, "lane">;

type FlowEdge = Edge<{ amount: string; time: string }, "flow">;

const nodeTypes = { money: MoneyBox, lane: LaneBand };
const edgeTypes = { flow: FlowArrow };

export function MoneyMap({ caseId }: { caseId: string }) {
  const map = useMoneyMap(caseId);
  return (
    <QueryState query={map}>
      {(data) =>
        data.transfers.length === 0 ? (
          <Empty title="No payment traced yet">The map appears when the service finds the payment in the bank records.</Empty>
        ) : (
          <>
            <Drawing data={data} />
            <TransferList data={data} />
          </>
        )
      }
    </QueryState>
  );
}

function Drawing({ data }: { data: MoneyMapData }) {
  const { nodes, edges, height } = useMemo(() => draw(data), [data]);
  return (
    <Panel style={{ height }}>
      {/* The key fits the view again only when the map gets another shape. */}
      <ReactFlow
        key={nodes.length}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={{ padding: 0.03, maxZoom: 1 }}
        minZoom={0.3}
        maxZoom={1.6}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        zoomOnScroll={false}
        preventScrolling={false}
      >
        <Controls showInteractive={false} position="top-right" orientation="horizontal" />
      </ReactFlow>
    </Panel>
  );
}

function draw(data: MoneyMapData) {
  const { nodes, lanes, flows } = layOut(data);
  const most = Math.max(...flows.map((flow) => flow.amount));
  const bands: LaneNode[] = lanes.map((lane) => ({
    id: lane.id,
    type: "lane",
    position: { x: 0, y: lane.y },
    data: { lane },
    zIndex: -1,
    width: lane.width,
    height: lane.height,
  }));
  const boxes: MoneyNode[] = nodes.map((node) => ({
    id: node.id,
    type: "money",
    position: { x: node.x, y: node.y },
    data: { node },
    width: NODE.width,
    height: NODE.height,
  }));
  const bottom = Math.max(...lanes.map((lane) => lane.y + lane.height));
  return {
    nodes: [...bands, ...boxes],
    edges: flows.map((flow) => arrow(flow, most)),
    height: Math.min(560, Math.max(260, bottom + 24)),
  };
}

/** The more money, the thicker the arrow. */
function arrow(flow: Flow, most: number): FlowEdge {
  const color = flow.toCash ? "var(--lost-fill)" : "var(--moving-fill)";
  const count = flow.times.length;
  const time = formatTime(flow.times[0]);
  return {
    id: flow.id,
    source: flow.from,
    target: flow.to,
    type: "flow",
    data: { amount: formatTaka(flow.amount), time: count > 1 ? `${count} times from ${time}` : time },
    style: { stroke: color, strokeWidth: 1.5 + 4.5 * (flow.amount / most) },
    markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16, markerUnits: "userSpaceOnUse" },
  };
}

/** The label sits at the arrow's end, where arrows from one account have parted. */
function FlowArrow({ data, style, markerEnd, ...ends }: EdgeProps<FlowEdge>) {
  const [path] = getBezierPath(ends);
  return (
    <>
      <BaseEdge path={path} style={style} markerEnd={markerEnd} />
      <EdgeLabelRenderer>
        <p
          className="absolute rounded-sm bg-card px-1.5 text-center text-[0.8125rem] leading-tight whitespace-nowrap"
          style={{ transform: `translate(-100%, -50%) translate(${ends.targetX - 22}px, ${ends.targetY}px)` }}
        >
          <span className="block font-semibold">{data?.amount}</span>
          <span className="text-muted-foreground">{data?.time}</span>
        </p>
      </EdgeLabelRenderer>
    </>
  );
}

function LaneBand({ data: { lane } }: NodeProps<LaneNode>) {
  return (
    <div className="h-full w-full rounded-md bg-muted/60 p-3">
      <p className="text-base font-semibold text-muted-foreground">{lane.label}</p>
    </div>
  );
}

function MoneyBox({ data: { node } }: NodeProps<MoneyNode>) {
  return (
    <>
      <Handle type="target" position={Position.Left} className="invisible" />
      <div
        className={cn(
          "flex h-full w-full flex-col overflow-hidden rounded-md border bg-popover px-3 pt-2",
          node.kind === "account" && node.account.own && "border-2 border-primary",
          node.kind === "hidden" && "border-dashed border-input bg-transparent",
          node.kind === "cash" && "border-lost-fill bg-lost-fill/15",
        )}
      >
        <BoxText node={node} />
      </div>
      <Handle type="source" position={Position.Right} className="invisible" />
    </>
  );
}

function BoxText({ node }: { node: Placed }) {
  if (node.kind === "cash") {
    return (
      <>
        <p className="font-semibold text-lost">Taken out as cash</p>
        <p>{formatTaka(node.amount)} of the stolen money</p>
      </>
    );
  }
  if (node.kind === "hidden") {
    return (
      <>
        <p className="font-semibold">•••• ••••</p>
        <p className="text-sm text-muted-foreground">Unknown account. {node.bank} isn&apos;t connected.</p>
      </>
    );
  }
  const { account, frozen, temporary } = node;
  const arrived = account.arrived ?? 0;
  return (
    <>
      <p className="font-semibold">{account.account_id}</p>
      <p className="truncate text-sm text-muted-foreground">
        {account.role === "SOURCE" ? "The money left here" : account.owner || (!account.connected && "Bank isn't connected")}
      </p>
      {arrived > 0 && <p className="text-sm">{formatTaka(arrived)} arrived</p>}
      {frozen + temporary > 0 && (
        <FrozenPart frozen={frozen} temporary={temporary} whole={Math.max(arrived, frozen + temporary)} />
      )}
    </>
  );
}

/** The frozen part fills the foot of the box, as large as its share of what arrived. */
function FrozenPart({ frozen, temporary, whole }: { frozen: number; temporary: number; whole: number }) {
  return (
    <div className="relative -mx-3 mt-auto h-[22px] bg-moving-fill/25">
      <div className="absolute inset-0 flex">
        <span className="bg-frozen-fill/70" style={{ width: `${(frozen / whole) * 100}%` }} />
        <span className="bg-frozen-stripes opacity-70" style={{ width: `${(temporary / whole) * 100}%` }} />
      </div>
      <p className="relative px-3 text-[0.8125rem] leading-[22px] font-semibold">
        {formatTaka(frozen + temporary)} frozen{temporary > 0 && frozen === 0 && " for now"}
      </p>
    </div>
  );
}

function TransferList({ data }: { data: MoneyMapData }) {
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-muted-foreground">
        All {data.transfers.length} payments and how we trace mixed money
      </summary>
      {data.assumption && <p className="mt-2 max-w-[75ch]">{data.assumption}</p>}
      <ul className="mt-2 max-w-[75ch] divide-y border-y">
        {data.transfers.map((transfer) => (
          <li key={transfer.ref} className="grid grid-cols-[3.5rem_7rem_minmax(0,1fr)] gap-2 py-1">
            <span>{formatTime(transfer.at)}</span>
            <span className="text-right font-medium">{formatTaka(transfer.amount)}</span>
            <span>
              {transfer.from_account ?? `unknown at ${transfer.from_bank}`} to{" "}
              {transfer.to_bank === "CASH" ? "cash" : (transfer.to_account ?? `unknown at ${transfer.to_bank}`)}
              <span className="text-muted-foreground">
                {" "}
                ({transfer.ref}
                {transfer.memo && `, “${transfer.memo}”`})
              </span>
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

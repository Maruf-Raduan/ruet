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
import { formatTaka, formatTimeNear } from "@/lib/format";
import { useMoneyMap } from "@/lib/queries";
import type { CaseRow, MoneyMapData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { NOT_STOLEN } from "./money-bar";
import { layOut, NODE, type Flow, type Lane, type Placed } from "./map-layout";
import { ReplayBar, useReplay, type Moment } from "./replay";

type MoneyNode = Node<{ node: Placed; judgedStolen: boolean; waiting?: boolean; isNow?: boolean }, "money">;
type LaneNode = Node<{ lane: Lane }, "lane">;

type FlowEdge = Edge<{ amount: string; time: string }, "flow">;

const nodeTypes = { money: MoneyBox, lane: LaneBand };
const edgeTypes = { flow: FlowArrow };

const NO_PAYMENT: Record<CaseRow["kind"], string> = {
  THEFT: "The map appears when the service finds the payment in the bank records.",
  RELEASE: "The payment appears when the service has decided which money the freeze is about.",
};

export function MoneyMap({ caseId, kind, openedAt }: { caseId: string; kind: CaseRow["kind"]; openedAt: string }) {
  const map = useMoneyMap(caseId);
  return (
    <QueryState query={map}>
      {(data) =>
        data.transfers.length === 0 ? (
          <Empty title="No payment traced yet">{NO_PAYMENT[kind]}</Empty>
        ) : (
          <>
            {!data.judged_stolen && <p className="mb-2 text-muted-foreground">{NOT_STOLEN}</p>}
            <Drawing data={data} openedAt={openedAt} />
            <TransferList data={data} openedAt={openedAt} />
          </>
        )
      }
    </QueryState>
  );
}

function Drawing({ data, openedAt }: { data: MoneyMapData; openedAt: string }) {
  const full = useMemo(() => draw(data, openedAt), [data, openedAt]);
  const replay = useReplay(data);
  const { nodes, edges } = useMemo(
    () => (replay.shown === null ? full : until(full, data, openedAt, replay.moments.slice(0, replay.shown))),
    [full, data, openedAt, replay.shown, replay.moments],
  );
  const { height } = full;
  // The drawing uses fixed sizes, so on a projector it grows with the rest of the page.
  const scale = parseFloat(getComputedStyle(document.documentElement).fontSize) / 16;
  return (
    <>
    {replay.moments.length > 1 && <ReplayBar replay={replay} openedAt={openedAt} />}
    <Panel style={{ height: height * scale }}>
      {/* The key fits the view again only when the map gets another shape. */}
      <ReactFlow
        key={nodes.length}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={{ padding: 0.03, maxZoom: scale }}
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
    </>
  );
}

function draw(data: MoneyMapData, openedAt: string) {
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
    data: { node, judgedStolen: data.judged_stolen },
    width: NODE.width,
    height: NODE.height,
  }));
  const bottom = Math.max(...lanes.map((lane) => lane.y + lane.height));
  return {
    nodes: [...bands, ...boxes],
    edges: flows.map((flow) => arrow(flow, most, openedAt, data.judged_stolen)),
    height: Math.min(560, Math.max(190, bottom + 24)),
  };
}

/** The map as it was after these moments. Boxes keep their places, so nothing jumps. */
function until(full: ReturnType<typeof draw>, data: MoneyMapData, openedAt: string, past: Moment[]) {
  const last = past[past.length - 1];
  const end = Date.parse(last.at);
  const happened = (at: string) => Date.parse(at) <= end;
  // A freeze of the same minute as the last payment comes in its own step.
  const holds = past.filter((moment) => moment.isFreeze).length;
  const freezes = data.freezes
    .filter(({ status }) => status !== "RELEASED" && status !== "LAPSED")
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))
    .slice(0, holds);
  const then = { ...data, transfers: data.transfers.filter(({ at }) => happened(at)), freezes };
  const soFar = draw(then, openedAt);
  const known = new Map(soFar.nodes.map((node) => [node.id, node]));
  const reached = new Set(soFar.edges.flatMap((edge) => [edge.source, edge.target]));
  const nodes = full.nodes.map((node) => {
    if (node.type !== "money") return node;
    const early = known.get(node.id);
    const box = early?.type === "money" ? early.data.node : node.data.node;
    return {
      ...node,
      data: { ...node.data, node: { ...box, x: node.position.x, y: node.position.y }, waiting: !reached.has(node.id), isNow: node.id === last.account },
    };
  });
  const edges = soFar.edges.map((edge) => ({ ...edge, animated: !last.isFreeze && edge.target === last.account }));
  return { nodes, edges };
}

/** The more money, the thicker the arrow. Only stolen money has a colour. */
function arrow(flow: Flow, most: number, openedAt: string, judgedStolen: boolean): FlowEdge {
  const color = !judgedStolen ? "var(--input)" : flow.toCash ? "var(--lost-fill)" : "var(--moving-fill)";
  const count = flow.times.length;
  const time = formatTimeNear(flow.times[0], openedAt);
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
          className="absolute rounded-sm bg-card px-[6px] text-center text-[13px] leading-[16px] whitespace-nowrap"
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
    <div className="h-full w-full rounded-md bg-muted/60 p-[12px]">
      <p className="text-[16px] leading-[20px] font-semibold text-muted-foreground">{lane.label}</p>
    </div>
  );
}

function MoneyBox({ data: { node, judgedStolen, waiting, isNow } }: NodeProps<MoneyNode>) {
  return (
    <>
      <Handle type="target" position={Position.Left} className="invisible" />
      <div
        className={cn(
          "flex h-full w-full flex-col overflow-hidden rounded-md border bg-popover px-[12px] pt-[8px] text-[15px] leading-[19px]",
          node.kind === "account" && node.account.own && "border-2 border-primary",
          node.kind === "hidden" && "border-dashed border-input bg-transparent",
          node.kind === "cash" && judgedStolen && "border-lost-fill bg-lost-fill/15",
          "transition-[opacity,box-shadow] duration-500",
          waiting && "opacity-25",
          isNow && "ring-4 ring-frozen-fill/50",
        )}
      >
        <BoxText node={node} judgedStolen={judgedStolen} />
      </div>
      <Handle type="source" position={Position.Right} className="invisible" />
    </>
  );
}

function BoxText({ node, judgedStolen }: { node: Placed; judgedStolen: boolean }) {
  if (node.kind === "cash") {
    return (
      <>
        <p className={cn("font-semibold", judgedStolen && "text-lost")}>Taken out as cash</p>
        <p>{formatTaka(node.amount)} of the {judgedStolen ? "stolen" : "reported"} money</p>
      </>
    );
  }
  if (node.kind === "hidden") {
    return (
      <>
        <p className="font-semibold">•••• ••••</p>
        <p className="text-[13px] leading-[17px] text-muted-foreground">Unknown account. {node.bank} isn&apos;t connected.</p>
      </>
    );
  }
  const { account, frozen, temporary } = node;
  const arrived = account.arrived ?? 0;
  return (
    <>
      <p className="font-semibold">{account.account_id}</p>
      <p className="truncate text-[13px] leading-[17px] text-muted-foreground">
        {account.role === "SOURCE" || account.role === "SENDER" ? "The money left here" : account.owner || (!account.connected && "Bank isn't connected")}
      </p>
      {arrived > 0 && <p className="text-[13px] leading-[17px]">{formatTaka(arrived)} arrived</p>}
      {frozen + temporary > 0 && (
        <FrozenPart
          frozen={frozen}
          temporary={temporary}
          whole={Math.max(arrived, frozen + temporary)}
          judgedStolen={judgedStolen}
        />
      )}
    </>
  );
}

type FrozenProps = { frozen: number; temporary: number; whole: number; judgedStolen: boolean };

/** The frozen part fills the foot of the box, as large as its share of what arrived. */
function FrozenPart({ frozen, temporary, whole, judgedStolen }: FrozenProps) {
  return (
    <div className={cn("relative -mx-[12px] mt-auto h-[22px]", judgedStolen ? "bg-moving-fill/25" : "bg-muted")}>
      <div className="absolute inset-0 flex">
        <span className="bg-frozen-fill/70" style={{ width: `${(frozen / whole) * 100}%` }} />
        <span className="bg-frozen-stripes opacity-70" style={{ width: `${(temporary / whole) * 100}%` }} />
      </div>
      <p className="relative px-[12px] text-[13px] leading-[22px] font-semibold">
        {formatTaka(frozen + temporary)} frozen{temporary > 0 && frozen === 0 && " for now"}
      </p>
    </div>
  );
}

function TransferList({ data, openedAt }: { data: MoneyMapData; openedAt: string }) {
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-muted-foreground">
        {data.transfers.length === 1 ? "The payment" : `All ${data.transfers.length} payments`}
        {data.assumption && " and how we trace mixed money"}
      </summary>
      {data.assumption && <p className="mt-2 max-w-[75ch]">{data.assumption}</p>}
      <ul className="mt-2 max-w-[75ch] divide-y border-y">
        {data.transfers.map((transfer) => (
          <li key={transfer.ref} className="grid grid-cols-[6.5rem_7rem_minmax(0,1fr)] gap-2 py-1">
            <span>{formatTimeNear(transfer.at, openedAt)}</span>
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

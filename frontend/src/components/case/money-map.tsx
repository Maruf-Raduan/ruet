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
import { ArrowRight, Banknote, CircleHelp, Snowflake, Timer, type LucideIcon } from "lucide-react";
import { useMemo } from "react";
import { Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { formatTaka, formatTimeNear } from "@/lib/format";
import { useMoneyMap } from "@/lib/queries";
import type { CaseRow, MoneyMapData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { NOT_STOLEN } from "./money-bar";
import { layOut, NODE, type Flow, type Lane, type Placed } from "./map-layout";

type MoneyNode = Node<{ node: Placed; judgedStolen: boolean }, "money">;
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
    <QueryState query={map} loading="Drawing the map">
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
  const { nodes, edges, width, height } = useMemo(() => draw(data, openedAt), [data, openedAt]);
  // The drawing uses fixed sizes, so on a projector it grows with the rest of the page.
  const scale = parseFloat(getComputedStyle(document.documentElement).fontSize) / 16;
  return (
    // As wide as the page, and as high as that needs: up to 1.25 times its own size, and one
    // screen at most unless the text would get too small.
    <Panel
      className="w-full"
      style={{
        aspectRatio: `${width} / ${height}`,
        maxHeight: `min(${(height * 1.25) / 16}rem, max(95dvh, ${(height * 0.85) / 16}rem))`,
      }}
    >
      {/* The key fits the view again only when the map gets another shape. */}
      <ReactFlow
        key={nodes.length}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={{ padding: 0.01, maxZoom: 1.25 * scale }}
        minZoom={0.3}
        maxZoom={2}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        zoomOnScroll={false}
        preventScrolling={false}
        // Otherwise the map takes the space bar from the whole page, also from the decisions below.
        panActivationKeyCode={null}
      >
        <Controls showInteractive={false} position="bottom-left" orientation="horizontal" />
      </ReactFlow>
    </Panel>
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
    width: lanes[0].width + 24,
    height: bottom + 24,
  };
}

/** Broken lines lead to money that nobody can freeze: cash, or an account we can't see. */
const DASHES: Record<Flow["end"], string | undefined> = { account: undefined, cash: "10 6", hidden: "3 6" };

/** The more money, the thicker the arrow. Only stolen money has a colour. */
function arrow(flow: Flow, most: number, openedAt: string, judgedStolen: boolean): FlowEdge {
  const color = !judgedStolen ? "var(--input)" : flow.end === "cash" ? "var(--lost-fill)" : "var(--moving-fill)";
  const count = flow.times.length;
  const time = formatTimeNear(flow.times[0], openedAt);
  return {
    id: flow.id,
    source: flow.from,
    target: flow.to,
    type: "flow",
    data: { amount: formatTaka(flow.amount), time: count > 1 ? `${count} payments` : time },
    style: { stroke: color, strokeWidth: 2.5 + 4 * (flow.amount / most), strokeDasharray: DASHES[flow.end] },
    markerEnd: { type: MarkerType.ArrowClosed, color, width: 20, height: 20, markerUnits: "userSpaceOnUse" },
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
          className="absolute rounded-sm bg-card px-[6px] text-center text-[15px] leading-[18px] whitespace-nowrap"
          style={{ transform: `translate(-100%, -50%) translate(${ends.targetX - 20}px, ${ends.targetY}px)` }}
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
    <div className="h-full w-full rounded-md bg-muted/60 px-[12px] py-[10px]">
      <p className="text-[18px] leading-[22px] font-semibold text-muted-foreground">{lane.label}</p>
    </div>
  );
}

/** Each kind has its own border, icon and words, so the map works without colour too. */
function MoneyBox({ data: { node, judgedStolen } }: NodeProps<MoneyNode>) {
  return (
    <>
      <Handle type="target" position={Position.Left} className="invisible" />
      <div
        className={cn(
          "flex h-full w-full flex-col overflow-hidden rounded-md border-2 border-input bg-popover text-[15px] leading-[19px]",
          node.kind === "account" && node.frozen + node.temporary > 0 && "border-frozen-fill",
          node.kind === "hidden" && "border-[3px] border-dashed bg-transparent",
          node.kind === "cash" && "rounded-none border-[5px] border-double",
          node.kind === "cash" && judgedStolen && "border-lost-fill",
        )}
      >
        {node.kind === "account" && <AccountBox node={node} judgedStolen={judgedStolen} />}
        {node.kind === "hidden" && (
          <>
            <BoxText title="Unknown account">{node.bank} isn&apos;t connected</BoxText>
            <Foot icon={CircleHelp}>We can&apos;t see it</Foot>
          </>
        )}
        {node.kind === "cash" && (
          <>
            <BoxText title="Taken out as cash">{formatTaka(node.amount)}</BoxText>
            <Foot icon={Banknote} className={judgedStolen ? "bg-lost-fill/25 text-lost" : undefined}>
              {judgedStolen ? "Gone" : "Cash"}
            </Foot>
          </>
        )}
      </div>
      <Handle type="source" position={Position.Right} className="invisible" />
    </>
  );
}

function BoxText({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="min-h-0 flex-1 px-[10px] pt-[6px]">
      <p className="text-[17px] leading-[21px] font-semibold">{title}</p>
      {children}
    </div>
  );
}

function Foot({ icon: Icon, className, children }: { icon: LucideIcon; className?: string; children: React.ReactNode }) {
  return (
    <p className={cn("flex items-center gap-[6px] bg-muted px-[10px] leading-[25px] font-semibold", className)}>
      <Icon aria-hidden className="size-[16px] shrink-0" />
      {children}
    </p>
  );
}

function AccountBox({ node, judgedStolen }: { node: Extract<Placed, { kind: "account" }>; judgedStolen: boolean }) {
  const { account, frozen, temporary } = node;
  const isStart = account.role === "SOURCE" || account.role === "SENDER";
  const arrived = account.arrived ?? 0;
  return (
    <>
      <BoxText title={account.account_id}>
        <p className="truncate text-muted-foreground">
          {isStart ? "The money left here" : account.owner || (!account.connected && "Bank isn't connected")}
        </p>
        {arrived > 0 && <p>{formatTaka(arrived)} arrived</p>}
      </BoxText>
      {frozen + temporary > 0 ? (
        <>
          <Foot icon={frozen > 0 ? Snowflake : Timer} className="bg-frozen-fill/25">
            {formatTaka(frozen + temporary)} frozen{frozen === 0 && " for now"}
          </Foot>
          <FrozenShare frozen={frozen} temporary={temporary} whole={Math.max(arrived, frozen + temporary)} />
        </>
      ) : (
        judgedStolen && account.role === "TRAIL" && arrived > 0 && <NotFrozen left={arrived - node.sent} />
      )}
    </>
  );
}

function NotFrozen({ left }: { left: number }) {
  if (left <= 0) return <Foot icon={ArrowRight}>All moved on</Foot>;
  return (
    <Foot icon={ArrowRight} className="bg-moving-fill/30">
      {formatTaka(left)} not frozen
    </Foot>
  );
}

/** How much of what arrived is frozen. Stripes mean only for a short time. */
function FrozenShare({ frozen, temporary, whole }: { frozen: number; temporary: number; whole: number }) {
  return (
    <div className="flex h-[7px] shrink-0 bg-muted">
      <span className="bg-frozen-fill" style={{ width: `${(frozen / whole) * 100}%` }} />
      <span className="bg-frozen-stripes" style={{ width: `${(temporary / whole) * 100}%` }} />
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

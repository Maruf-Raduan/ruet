import type { Account, Freeze, MoneyMapData, Transfer } from "@/lib/types";

/** Banks are rows, and money flows from left to right. Each column is one move further on. */

export const NODE = { width: 212, height: 104 };
const COLUMN = 340;
const GAP = 14; // Between two accounts of one bank
const ROW = NODE.height + GAP;
const LANE = { padding: 12, label: 84, gap: 8 };

export type MapNode =
  | { id: string; kind: "account"; account: Account; frozen: number; temporary: number; sent: number }
  | { id: string; kind: "hidden"; bank: string }
  | { id: string; kind: "cash"; amount: number };

export type Placed = MapNode & { x: number; y: number };
export type Lane = { id: string; label: string; y: number; width: number; height: number };
export type Flow = { id: string; from: string; to: string; amount: number; times: string[]; end: "account" | "hidden" | "cash" };

const CASH = "CASH";
const LIVE: Freeze["status"][] = ["STARTING", "ACTIVE", "UNDER_REVIEW"];

/** An account that only sent money to the ones in the case. */
function sender(id: string, transfers: Transfer[]): Account {
  const transfer = transfers.find(({ from_account, to_account }) => id === from_account || id === to_account);
  const bank = (transfer?.from_account === id ? transfer.from_bank : transfer?.to_bank) ?? null;
  return { account_id: id, bank, role: "SENDER", connected: true, arrived: null, own: false };
}

export function layOut(data: MoneyMapData): { nodes: Placed[]; lanes: Lane[]; flows: Flow[] } {
  const flows = joinTransfers(data);
  const depths = depthsOf(flows, data.accounts);
  const nodes = nodesOf(data, flows);

  const byLane = Map.groupBy(nodes, laneOf);
  const firstDepth = (members: MapNode[]) => Math.min(...members.map((node) => depths.get(node.id) ?? 0));
  const order = [...byLane].sort(
    ([a, one], [b, two]) => Number(a === CASH) - Number(b === CASH) || firstDepth(one) - firstDepth(two),
  );
  const width = LANE.label + (Math.max(0, ...depths.values()) + 1) * COLUMN - (COLUMN - NODE.width) + LANE.padding;

  const placed: Placed[] = [];
  const lanes: Lane[] = [];
  let top = 0;
  for (const [bank, members] of order) {
    const used = new Map<number, number>(); // How many nodes each column of this lane has
    for (const node of members) {
      const depth = depths.get(node.id) ?? 0;
      const row = used.get(depth) ?? 0;
      used.set(depth, row + 1);
      placed.push({ ...node, x: LANE.label + depth * COLUMN, y: top + LANE.padding + row * ROW });
    }
    const height = Math.max(...used.values()) * ROW - GAP + 2 * LANE.padding;
    lanes.push({ id: `lane-${bank}`, label: bank === CASH ? "Cash" : bank, y: top, width, height });
    top += height + LANE.gap;
  }
  return { nodes: placed, lanes, flows };
}

/** Payments between the same two accounts become one arrow. */
function joinTransfers({ transfers }: MoneyMapData): Flow[] {
  const flows = new Map<string, Flow>();
  for (const transfer of transfers) {
    const from = transfer.from_account ?? `hidden-${transfer.from_bank}`;
    const toCash = transfer.to_bank === CASH;
    const to = toCash ? CASH : (transfer.to_account ?? `hidden-${transfer.to_bank}`);
    const end = toCash ? "cash" : transfer.to_account ? "account" : "hidden";
    const id = `${from}>${to}`;
    const flow = flows.get(id) ?? { id, from, to, amount: 0, times: [], end };
    flow.amount += transfer.amount;
    flow.times.push(transfer.at);
    flows.set(id, flow);
  }
  return [...flows.values()];
}

/** Flows are in the order of time, so a sender is placed before its receiver. */
function depthsOf(flows: Flow[], accounts: Account[]): Map<string, number> {
  const depths = new Map<string, number>();
  for (const account of accounts) if (account.role === "SOURCE") depths.set(account.account_id, 0);
  for (const { from, to } of flows) {
    if (!depths.has(from)) depths.set(from, 0);
    if (!depths.has(to)) depths.set(to, depths.get(from)! + 1);
  }
  return depths;
}

function nodesOf({ accounts, freezes, transfers, cash_out }: MoneyMapData, flows: Flow[]): MapNode[] {
  const nodes = new Map<string, MapNode>();
  const sentFrom = (id: string) => flows.filter((flow) => flow.from === id).reduce((sum, flow) => sum + flow.amount, 0);
  const frozenIn = (id: string, kind: Freeze["kind"]) =>
    freezes
      .filter((freeze) => freeze.account_id === id && freeze.kind === kind && LIVE.includes(freeze.status))
      .reduce((sum, freeze) => sum + freeze.amount, 0);
  for (const account of accounts) {
    const id = account.account_id;
    const frozen = frozenIn(id, "PERMANENT") || (account.held ?? 0);
    nodes.set(id, { id, kind: "account", account, frozen, temporary: frozenIn(id, "TEMPORARY"), sent: sentFrom(id) });
  }
  for (const id of flows.flatMap((flow) => [flow.from, flow.to])) {
    if (nodes.has(id)) continue;
    if (id === CASH) nodes.set(id, { id, kind: "cash", amount: cash_out });
    else if (id.startsWith("hidden-")) nodes.set(id, { id, kind: "hidden", bank: id.slice("hidden-".length) });
    else nodes.set(id, { id, kind: "account", account: sender(id, transfers), frozen: 0, temporary: 0, sent: sentFrom(id) });
  }
  return [...nodes.values()];
}

function laneOf(node: MapNode): string {
  if (node.kind === "cash") return CASH;
  return node.kind === "hidden" ? node.bank : (node.account.bank ?? "Unknown");
}

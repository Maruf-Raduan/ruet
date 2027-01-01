import { ArrowRightLeft, CircleHelp, Clock, TriangleAlert } from "lucide-react";
import { Tag, type Tone } from "@/components/page";
import { minutesBetween } from "@/lib/format";
import type { CaseRow, Flag, Freeze } from "@/lib/types";

const FLAG_ICONS = { ENDING_SOON: Clock, MOVING: ArrowRightLeft, FAILED: TriangleAlert, UNSURE: CircleHelp };

export const FLAGS: Record<Flag, { label: string; tone: Tone }> = {
  ENDING_SOON: { label: "Freeze ending soon", tone: "moving" },
  MOVING: { label: "Money still moving", tone: "moving" },
  FAILED: { label: "Action failed", tone: "lost" },
  UNSURE: { label: "Unsure", tone: "quiet" },
};

const OUTCOMES: Record<string, { label: string; tone: Tone }> = {
  RECOVERED: { label: "Recovered", tone: "frozen" },
  PARTIAL: { label: "Partly recovered", tone: "frozen" },
  LOST: { label: "Lost", tone: "lost" },
  REJECTED: { label: "Rejected, nothing frozen", tone: "quiet" },
  DUPLICATE: { label: "Duplicate report", tone: "quiet" },
  RELEASED: { label: "Freeze lifted", tone: "good" },
  RELEASE_REFUSED: { label: "Freeze stays", tone: "quiet" },
};

export function outcomeOf(code: string) {
  return OUTCOMES[code] ?? { label: code, tone: "quiet" as Tone };
}

export function CaseState({ row }: { row: Pick<CaseRow, "status" | "outcome"> }) {
  if (row.status === "OPEN") return <Tag tone="moving">Open</Tag>;
  const { label, tone } = outcomeOf(row.outcome ?? "Closed");
  return <Tag tone={tone}>{label}</Tag>;
}

export function FlagTags({ row }: { row: Pick<CaseRow, "flags" | "next_freeze_end" | "city_now"> }) {
  return row.flags.map((flag) => {
    const Icon = FLAG_ICONS[flag];
    return (
      <Tag key={flag} tone={FLAGS[flag].tone}>
        <Icon aria-hidden className="mr-1 inline size-3.5 align-[-0.15em]" />
        {flag === "ENDING_SOON" && row.next_freeze_end
          ? `Freeze ends in ${minutesBetween(row.city_now, row.next_freeze_end)} min`
          : FLAGS[flag].label}
      </Tag>
    );
  });
}

const FREEZE_STATUS: Record<Freeze["status"], { label: string; tone: Tone }> = {
  STARTING: { label: "Starting", tone: "moving" },
  ACTIVE: { label: "Active", tone: "frozen" },
  UNDER_REVIEW: { label: "Under review", tone: "moving" },
  LAPSED: { label: "Ended by itself", tone: "lost" },
  RELEASED: { label: "Lifted", tone: "quiet" },
};

export const freezeStatusOf = (status: string) =>
  FREEZE_STATUS[status as Freeze["status"]] ?? { label: status, tone: "quiet" as Tone };

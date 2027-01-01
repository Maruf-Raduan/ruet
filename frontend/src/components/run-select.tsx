"use client";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { formatDayTime } from "@/lib/format";
import { useRuns } from "@/lib/queries";
import type { Run } from "@/lib/types";

const ALL = "all";

/** The city counts from R-1 again in every container, so the start time tells runs apart. */
const labelOf = (run: Run) => `${run.city_run_id}, ${formatDayTime(run.created_at)}`;

export function RunSelect({
  value,
  onChange,
  allLabel = "All runs",
}: {
  value: string;
  onChange: (run: string) => void;
  allLabel?: string;
}) {
  const { data: runs = [] } = useRuns();
  const items = { [ALL]: allLabel, ...Object.fromEntries(runs.map((run) => [String(run.id), labelOf(run)])) };
  return (
    <Select items={items} value={value || ALL} onValueChange={(next) => onChange(!next || next === ALL ? "" : next)}>
      <SelectTrigger aria-label="Run" className="min-w-56 bg-card">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {runs.map((run) => (
          <SelectItem key={run.id} value={String(run.id)}>
            {labelOf(run)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

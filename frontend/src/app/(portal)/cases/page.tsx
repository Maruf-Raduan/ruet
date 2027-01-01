"use client";

import Link from "next/link";
import { useState } from "react";
import { CaseState, FLAGS, FlagTags } from "@/components/case/labels";
import { MoneyBar } from "@/components/case/money-bar";
import { Page, Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { Button } from "@/components/ui/button";
import { formatTaka, formatTime, readable } from "@/lib/format";
import { useCases } from "@/lib/queries";
import type { CaseRow, Flag } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUSES = [
  { value: "", label: "All" },
  { value: "OPEN", label: "Open" },
  { value: "CLOSED", label: "Closed" },
];

export default function CasesPage() {
  const [run, setRun] = useState("");
  const [status, setStatus] = useState("");
  const [flag, setFlag] = useState("");
  const cases = useCases({ run, status, flag });
  const isFiltered = Boolean(run || status || flag);

  function clear() {
    setRun("");
    setStatus("");
    setFlag("");
  }

  return (
    <Page title="Cases" intro="The most urgent ones come first." actions={<RunSelect value={run} onChange={setRun} />}>
      <div className="mb-3 flex flex-wrap gap-x-6 gap-y-2">
        <Choices label="Status" options={STATUSES} value={status} onChange={setStatus} />
        <Choices
          label="Flag"
          options={Object.entries(FLAGS).map(([value, { label }]) => ({ value, label }))}
          value={flag}
          onChange={(next) => setFlag(next === flag ? "" : next)}
        />
      </div>
      <QueryState query={cases} loading="Loading the cases">
        {(rows) => {
          if (rows.length > 0) return <CaseList rows={rows} />;
          if (!isFiltered) {
            return <Empty title="No cases yet">A case appears here by itself when one of your customers or accounts is in it.</Empty>;
          }
          return (
            <Empty title="No case matches these filters">
              <Button variant="outline" size="sm" className="mt-2" onClick={clear}>
                Show all cases
              </Button>
            </Empty>
          );
        }}
      </QueryState>
    </Page>
  );
}

function Choices({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1">
      {options.map((option) => (
        <Button
          key={option.value}
          size="sm"
          variant={option.value === value ? "default" : "outline"}
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
    </div>
  );
}

function CaseList({ rows }: { rows: CaseRow[] }) {
  return (
    <Panel>
      <ul className="divide-y">
        {rows.map((row) => (
          <li key={row.id}>
            <Link
              href={`/cases/${row.id}`}
              className={cn(
                "grid gap-x-6 gap-y-1 border-l-4 px-4 py-3 -outline-offset-2 outline-ring hover:bg-accent/50 focus-visible:outline-2 lg:grid-cols-[minmax(0,1fr)_17rem]",
                isUrgent(row) ? "border-moving-fill" : "border-transparent",
              )}
            >
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{row.city_case_id}</span>
                  <CaseState row={row} />
                  <FlagTags row={row} />
                  <span className="text-sm text-muted-foreground">
                    {row.bank}, {formatTime(row.opened_at)}, run {row.city_run_id}
                  </span>
                </p>
                <p className="mt-1 line-clamp-2">{readable(row.what_happened[0])}</p>
                <p className="font-medium">{row.what_happened[1]}</p>
              </div>
              {row.money.stolen > 0 && (
                <div className="self-center">
                  <p
                    className={cn(
                      "mb-1 text-right text-lg leading-none font-semibold",
                      !row.judged_stolen && "text-muted-foreground",
                    )}
                  >
                    {formatTaka(row.money.stolen)}
                  </p>
                  <MoneyBar money={row.money} isOpen={row.status === "OPEN"} judgedStolen={row.judged_stolen} />
                </div>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

const URGENT: Flag[] = ["ENDING_SOON", "MOVING"];
const isUrgent = (row: CaseRow) => row.flags.some((flag) => URGENT.includes(flag));

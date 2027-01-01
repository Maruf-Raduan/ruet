"use client";

import { ChevronRight, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Page, Panel, Tag } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { formatSeconds, formatTime, langOf, plainWords, readable } from "@/lib/format";
import { useActivity } from "@/lib/queries";
import type { Activity } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function ActivityPage() {
  const [run, setRun] = useState("");
  const activity = useActivity(run);
  return (
    <Page
      title="Activity"
      intro="The newest 200 steps of the service, across all banks. Open a step to read all of it."
      actions={<RunSelect value={run} onChange={setRun} />}
    >
      <QueryState query={activity} loading="Loading the steps">
        {(rows) =>
          rows.length === 0 ? (
            <Empty title="Nothing has happened yet">Steps appear here as soon as a run starts.</Empty>
          ) : (
            <Steps rows={rows} />
          )
        }
      </QueryState>
    </Page>
  );
}

const COLUMNS = "grid grid-cols-[1.25rem_3.5rem_6rem_3.5rem_11rem_minmax(0,1fr)] gap-x-3 px-3";

/** One line for each step. It opens for the full text and the less important facts. */
function Steps({ rows }: { rows: Activity[] }) {
  return (
    <Panel className="overflow-x-auto">
      <div className="min-w-[44rem]">
        <p aria-hidden className={cn(COLUMNS, "border-b py-2 text-sm font-semibold")}>
          <span />
          <span>Time</span>
          <span>Case</span>
          <span>Bank</span>
          <span>Step</span>
          <span>What happened</span>
        </p>
        <ul className="divide-y">
          {rows.map((row) => (
            <li key={row.id}>
              <Step row={row} />
            </li>
          ))}
        </ul>
      </div>
    </Panel>
  );
}

function Step({ row }: { row: Activity }) {
  const failed = row.status === "FAILED";
  const text = readable(row.summary);
  return (
    <details className={cn("group", failed && "bg-lost-fill/10")}>
      <summary
        className={cn(
          COLUMNS,
          "cursor-pointer list-none items-center py-1.5 group-open:font-medium hover:bg-accent/50 focus-visible:-outline-offset-2",
        )}
      >
        <ChevronRight aria-hidden className="size-4 text-muted-foreground group-open:rotate-90" />
        <span>{row.city_time && formatTime(row.city_time)}</span>
        <span>{row.city_case_id ? `${row.city_case_id}, ${row.city_run_id}` : row.city_run_id}</span>
        <span>{row.bank}</span>
        <span className="truncate">{plainWords(row.name)}</span>
        <span className="flex min-w-0 items-center gap-2">
          {failed && (
            <Tag tone="lost" icon={TriangleAlert}>
              Failed
            </Tag>
          )}
          <span className="truncate text-muted-foreground group-open:invisible">{text}</span>
        </span>
      </summary>
      <div className="pr-4 pb-3 pl-11">
        <p lang={langOf(text)} className="max-w-[90ch] whitespace-pre-wrap">
          {text}
        </p>
        <p className="mt-1 text-sm text-muted-foreground">
          Run {row.city_run_id}, at {formatSeconds(row.at)} on our clock
        </p>
      </div>
    </details>
  );
}

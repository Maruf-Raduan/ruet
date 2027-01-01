"use client";

import { useState } from "react";
import { Page, Panel, Tag } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatSeconds, formatTime, plainWords, readable } from "@/lib/format";
import { useActivity } from "@/lib/queries";

export default function ActivityPage() {
  const [run, setRun] = useState("");
  const activity = useActivity(run);
  return (
    <Page title="Activity" intro="The newest 200 steps of the service, across all banks." actions={<RunSelect value={run} onChange={setRun} />}>
      <QueryState query={activity} loading="Loading the steps">
        {(rows) =>
          rows.length === 0 ? (
            <Empty title="Nothing has happened yet">Steps appear here as soon as a run starts.</Empty>
          ) : (
            <Panel>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>City time</TableHead>
                    <TableHead>Our time</TableHead>
                    <TableHead>Run</TableHead>
                    <TableHead>Case</TableHead>
                    <TableHead>Bank</TableHead>
                    <TableHead>Step</TableHead>
                    <TableHead className="w-full">What happened</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => (
                    <TableRow key={row.id}>
                      <TableCell>{row.city_time && formatTime(row.city_time)}</TableCell>
                      <TableCell className="text-muted-foreground">{formatSeconds(row.at)}</TableCell>
                      <TableCell>{row.city_run_id}</TableCell>
                      <TableCell>{row.city_case_id}</TableCell>
                      <TableCell>{row.bank}</TableCell>
                      <TableCell>{plainWords(row.name)}</TableCell>
                      <TableCell className="whitespace-normal">
                        {row.status === "FAILED" && <Tag tone="lost">Failed</Tag>} {readable(row.summary)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Panel>
          )
        }
      </QueryState>
    </Page>
  );
}

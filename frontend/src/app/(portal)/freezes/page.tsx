"use client";

import Link from "next/link";
import { useState } from "react";
import { freezeStatusOf } from "@/components/case/labels";
import { Page, Panel, Tag } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatTaka, formatTime, minutesBetween } from "@/lib/format";
import { useFreezes } from "@/lib/queries";
import type { FreezeRow } from "@/lib/types";

export default function FreezesPage() {
  const [run, setRun] = useState("");
  const freezes = useFreezes(run);
  return (
    <Page
      title="Freezes"
      intro="Every freeze in the cases you can see. The one that ends first is on top."
      actions={<RunSelect value={run} onChange={setRun} />}
    >
      <QueryState query={freezes} loading="Loading the freezes">
        {(rows) =>
          rows.length === 0 ? (
            <Empty title="No freezes">Money that a bank freezes for a case appears here.</Empty>
          ) : (
            <Panel>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Account</TableHead>
                    <TableHead>Bank</TableHead>
                    <TableHead className="text-right">Amount</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Lasts</TableHead>
                    <TableHead>Since</TableHead>
                    <TableHead>Basis</TableHead>
                    <TableHead>Case</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row, index) => (
                    <FreezeLine key={index} row={row} />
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

function FreezeLine({ row }: { row: FreezeRow }) {
  const { freeze } = row;
  const { label, tone } = freezeStatusOf(freeze.status);
  return (
    <TableRow>
      <TableCell className="font-semibold">{freeze.account_id}</TableCell>
      <TableCell>{freeze.bank}</TableCell>
      <TableCell className="text-right">{formatTaka(freeze.amount)}</TableCell>
      <TableCell>
        <Tag tone={tone}>{label}</Tag>
      </TableCell>
      <TableCell>
        <Duration row={row} />
      </TableCell>
      <TableCell>{formatTime(freeze.starts_at)}</TableCell>
      <TableCell>{freeze.basis}</TableCell>
      <TableCell>
        <Link href={`/cases/${row.case_id}`} className="underline underline-offset-4">
          {row.city_case_id} in run {row.city_run_id}
        </Link>
      </TableCell>
    </TableRow>
  );
}

function Duration({ row: { freeze, city_now } }: { row: FreezeRow }) {
  if (freeze.kind === "PERMANENT") return "Until lifted";
  if (!freeze.ends_at) return "Short time";
  const left = minutesBetween(city_now, freeze.ends_at);
  const end = formatTime(freeze.ends_at);
  return left >= 0 ? <Tag tone="moving">{`${left} min left, until ${end}`}</Tag> : `Until ${end}`;
}

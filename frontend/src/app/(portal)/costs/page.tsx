"use client";

import { useState } from "react";
import { Page, Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatUsd, plainWords } from "@/lib/format";
import { useCosts } from "@/lib/queries";
import type { Costs } from "@/lib/types";

export default function CostsPage() {
  const [run, setRun] = useState("");
  const costs = useCosts(run);
  return (
    <Page title="LLM cost" intro="Estimated from tokens and the providers' list prices." actions={<RunSelect value={run} onChange={setRun} />}>
      <QueryState query={costs} loading="Adding up the cost">
        {(data) => (data.calls === 0 ? <Empty title="No LLM calls yet" /> : <CostReport costs={data} />)}
      </QueryState>
    </Page>
  );
}

function CostReport({ costs }: { costs: Costs }) {
  const inCases = Number(costs.total_usd) - Number(costs.outside_cases_usd);
  const perCase = costs.by_case.length ? inCases / costs.by_case.length : 0;
  return (
    <div className="space-y-6">
      <p className="max-w-[75ch] text-lg">
        <strong className="text-2xl font-semibold">{formatUsd(costs.total_usd)}</strong> for {costs.calls} calls
        {costs.failed_calls > 0 && `, ${costs.failed_calls} of them failed`}. Of this, {formatUsd(costs.outside_cases_usd)} was
        spent outside cases, such as reading bank documents.
        {costs.by_case.length > 0 && ` A case costs ${formatUsd(perCase)} on average.`}
      </p>
      <div className="grid items-start gap-6 xl:grid-cols-2">
        <CostTable
          title="Per case"
          head="Case"
          empty="No case has used the LLM yet."
          rows={costs.by_case.map((row) => ({
            key: String(row.case_id),
            name: `${row.city_case_id} in run ${row.city_run_id}`,
            calls: row.calls,
            cost: row.cost_usd,
          }))}
        />
        <div className="space-y-6">
          <CostTable
            title="Per purpose"
            head="Purpose"
            rows={costs.by_purpose.map((row) => ({ key: row.name, name: plainWords(row.name), calls: row.calls, cost: row.cost_usd }))}
          />
          <CostTable
            title="Per model"
            head="Model"
            rows={costs.by_model.map((row) => ({ key: row.name, name: row.name, calls: row.calls, cost: row.cost_usd }))}
          />
        </div>
      </div>
    </div>
  );
}

type Row = { key: string; name: string; calls: number; cost: string };

function CostTable({ title, head, rows, empty }: { title: string; head: string; rows: Row[]; empty?: string }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">{title}</h2>
      {rows.length === 0 ? (
        <p className="text-muted-foreground">{empty}</p>
      ) : (
        <Panel>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-full">{head}</TableHead>
                <TableHead className="text-right">Calls</TableHead>
                <TableHead className="text-right">Cost</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.key}>
                  <TableCell>{row.name}</TableCell>
                  <TableCell className="text-right">{row.calls}</TableCell>
                  <TableCell className="text-right">{formatUsd(row.cost)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Panel>
      )}
    </section>
  );
}

"use client";

import { ChevronRight, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Page, Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDayTime, plainWords, readable } from "@/lib/format";
import { useFailures } from "@/lib/queries";
import type { Failures } from "@/lib/types";

export default function FailuresPage() {
  const [run, setRun] = useState("");
  const failures = useFailures(run);
  return (
    <Page title="Failures" intro="Steps and LLM calls that did not work. Many are tried again." actions={<RunSelect value={run} onChange={setRun} />}>
      <QueryState query={failures} loading="Loading the failures">
        {({ steps, llm_calls }) =>
          steps.length + llm_calls.length === 0 ? (
            <Empty title="Nothing has failed">Every step and every LLM call worked.</Empty>
          ) : (
            <div className="space-y-6">
              {steps.length > 0 && <FailedSteps steps={steps} />}
              {llm_calls.length > 0 && <FailedCalls calls={llm_calls} />}
            </div>
          )
        }
      </QueryState>
    </Page>
  );
}

function FailedSteps({ steps }: { steps: Failures["steps"] }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">Steps</h2>
      <Panel className="divide-y">
        {steps.map((step) => (
          <details key={step.id} className="group px-3 py-2">
            <summary className="grid cursor-pointer list-none grid-cols-[1.25rem_1.25rem_minmax(0,1fr)] gap-x-2">
              <ChevronRight aria-hidden className="mt-0.5 size-4 text-muted-foreground group-open:rotate-90" />
              <TriangleAlert aria-hidden className="mt-0.5 size-4 text-lost" />
              <span>
                <span className="font-semibold">{plainWords(step.name)}.</span> {readable(step.summary)}
              </span>
              <span className="col-start-3 text-sm text-muted-foreground">
                {formatDayTime(step.at)}, run {step.city_run_id}
                {step.city_case_id && `, case ${step.city_case_id}`}
                {step.bank && `, ${step.bank}`}
              </span>
            </summary>
            <pre className="mt-2 overflow-x-auto rounded-sm bg-muted p-3 text-sm whitespace-pre-wrap">
              {JSON.stringify(step.detail, null, 2)}
            </pre>
          </details>
        ))}
      </Panel>
    </section>
  );
}

function FailedCalls({ calls }: { calls: Failures["llm_calls"] }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">LLM calls</h2>
      <Panel>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Time</TableHead>
              <TableHead>Case</TableHead>
              <TableHead>Purpose</TableHead>
              <TableHead>Model</TableHead>
              <TableHead className="w-full">Result</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {calls.map((call) => (
              <TableRow key={call.id}>
                <TableCell>{formatDayTime(call.at)}</TableCell>
                <TableCell>{call.city_case_id}</TableCell>
                <TableCell>{plainWords(call.purpose)}</TableCell>
                <TableCell>{call.model}</TableCell>
                <TableCell>{plainWords(call.status)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Panel>
    </section>
  );
}

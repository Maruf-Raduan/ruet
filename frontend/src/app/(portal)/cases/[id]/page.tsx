"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { CaseState, FlagTags, outcomeOf } from "@/components/case/labels";
import { MoneyBar } from "@/components/case/money-bar";
import { MoneyMap } from "@/components/case/money-map";
import { Timeline } from "@/components/case/timeline";
import { Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { ApiError } from "@/lib/api";
import { formatTaka, formatTime, formatUsd, plainWords } from "@/lib/format";
import { useCase, useMe } from "@/lib/queries";
import type { CaseDetail, CaseMessage } from "@/lib/types";

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const query = useCase(id);
  const { data: me } = useMe();
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <main className="min-w-0 flex-1 space-y-6 px-6 py-5">
      {missing ? (
        <Empty title="No such case">
          None of your customers or accounts is in a case with this number.{" "}
          <Link href="/cases" className="text-foreground underline underline-offset-4">
            Show all cases
          </Link>
        </Empty>
      ) : (
        <QueryState query={query}>
          {(data) => (
            <>
              <Top data={data} />
              <section>
                <h2 className="mb-2 text-lg font-semibold">Where the money went</h2>
                <MoneyMap caseId={id} />
              </section>
              <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_21rem]">
                <section>
                  <h2 className="mb-1 text-lg font-semibold">What the service did</h2>
                  <p className="mb-2 text-muted-foreground">Open a decision to see its reasons.</p>
                  <Timeline data={data} canCorrect={me?.role === "OFFICER"} />
                </section>
                <div className="space-y-6">
                  <LinkedCases data={data} />
                  <Messages messages={data.messages} />
                  {data.report_to_bank && (
                    <Side title="Report to the bank">
                      <p className="whitespace-pre-wrap">{data.report_to_bank}</p>
                    </Side>
                  )}
                </div>
              </div>
            </>
          )}
        </QueryState>
      )}
    </main>
  );
}

function Top({ data }: { data: CaseDetail }) {
  return (
    <header>
      <p className="flex flex-wrap items-center gap-2">
        <Link href="/cases" className="text-muted-foreground underline underline-offset-4">
          Cases
        </Link>
        <span className="font-semibold">{data.city_case_id}</span>
        <CaseState row={data} />
        <FlagTags row={data} />
        <span className="text-muted-foreground">
          Run {data.city_run_id}, opened {formatTime(data.opened_at)}
          {data.closed_at && `, closed ${formatTime(data.closed_at)}`}
        </span>
      </p>
      <h1 className="mt-2 max-w-[62ch] text-[1.375rem] leading-snug font-semibold">{data.what_happened.join(" ")}</h1>
      <div className="mt-4 grid items-start gap-x-10 gap-y-4 lg:grid-cols-[auto_minmax(0,1fr)_auto]">
        {data.money.stolen > 0 && (
          <>
            <Figure label="Stolen" value={formatTaka(data.money.stolen)} />
            <MoneyBar money={data.money} isOpen={data.status === "OPEN"} large />
          </>
        )}
        <Figure label="LLM cost" value={formatUsd(data.llm_cost_usd)} />
      </div>
    </header>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-muted-foreground">{label}</p>
      <p className="text-2xl leading-tight font-semibold whitespace-nowrap">{value}</p>
    </div>
  );
}

function Side({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">{title}</h2>
      <Panel className="p-3">{children}</Panel>
    </section>
  );
}

function LinkedCases({ data }: { data: CaseDetail }) {
  if (data.linked.length === 0) return null;
  return (
    <Side title="Linked cases">
      <ul className="space-y-1">
        {data.linked.map((linked) => (
          <li key={`${linked.id}-${linked.account_id}`}>
            <Link href={`/cases/${linked.id}`} className="font-semibold underline underline-offset-4">
              {linked.city_case_id}
            </Link>{" "}
            also leads to {linked.account_id}
            <span className="text-muted-foreground"> ({linked.outcome ? outcomeOf(linked.outcome).label.toLowerCase() : "open"})</span>
          </li>
        ))}
      </ul>
    </Side>
  );
}

function Messages({ messages }: { messages: CaseMessage[] }) {
  if (messages.length === 0) return null;
  return (
    <Side title="Messages">
      <ul className="space-y-4">
        {messages.map((message, index) => (
          <li key={index}>
            <p className="text-sm text-muted-foreground">
              {headingOf(message)}, {formatTime(message.at)}
            </p>
            <p className="whitespace-pre-wrap">{message.text || "No answer given."}</p>
            {message.files.length > 0 && <p className="text-sm text-muted-foreground">Files: {message.files.join(", ")}</p>}
          </li>
        ))}
      </ul>
    </Side>
  );
}

function headingOf(message: CaseMessage): string {
  if (message.kind === "REPLY") return "Our reply";
  if (message.kind === "ANSWER") return `Answer about ${plainWords(message.asked ?? "").toLowerCase()}`;
  return message.customer ?? "Customer";
}

"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { FlagTags, outcomeOf } from "@/components/case/labels";
import { Figure, MoneyBar, MoneyFigures } from "@/components/case/money-bar";
import { MoneyMap } from "@/components/case/money-map";
import { Timeline } from "@/components/case/timeline";
import { Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { ApiError } from "@/lib/api";
import { formatTaka, formatTime, formatUsd, langOf, plainWords, readable } from "@/lib/format";
import { useCase, useMe } from "@/lib/queries";
import type { CaseDetail, CaseMessage, LinkedCase } from "@/lib/types";

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const query = useCase(id);
  const { data: me } = useMe();
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <main className="min-w-0 flex-1 space-y-5 px-6 py-4">
      {missing ? (
        <Empty title="No such case">
          None of your customers or accounts is in a case with this number.{" "}
          <Link href="/cases" className="text-foreground underline underline-offset-4">
            Show all cases
          </Link>
        </Empty>
      ) : (
        <QueryState query={query} loading="Opening the case">
          {(data) => (
            <>
              <Top data={data} />
              <section>
                <h2 className="mb-2 text-lg font-semibold">{data.kind === "RELEASE" ? "The frozen money" : "Where the money went"}</h2>
                <MoneyMap caseId={id} kind={data.kind} openedAt={data.opened_at} />
              </section>
              <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_21rem]">
                <section>
                  <h2 className="mb-1 text-lg font-semibold">What the service did</h2>
                  <Timeline data={data} canCorrect={me?.role === "OFFICER"} />
                </section>
                <div className="space-y-6">
                  <LinkedCases linked={data.linked} />
                  <Messages messages={data.messages} />
                  {data.report_to_bank && (
                    <Side title="Report to the bank">
                      <p className="whitespace-pre-wrap">{readable(data.report_to_bank)}</p>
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
  const [story, now] = data.what_happened;
  const money = { money: data.money, isOpen: data.status === "OPEN", judgedStolen: data.judged_stolen };
  const held = data.accounts.reduce((sum, account) => sum + (account.held ?? 0), 0);
  return (
    <header>
      <p className="flex flex-wrap items-center gap-2">
        <Link href="/cases" className="text-muted-foreground underline underline-offset-4">
          Cases
        </Link>
        <span className="font-semibold">{data.city_case_id}</span>
        <FlagTags row={data} />
        <span className="text-muted-foreground">
          Run {data.city_run_id}, opened {formatTime(data.opened_at)}
          {data.closed_at && `, closed ${formatTime(data.closed_at)}`}
        </span>
        {data.linked.length > 0 && (
          <span>
            Linked with{" "}
            {[...new Map(data.linked.map((one) => [one.id, one])).values()].map((one, index) => (
              <span key={one.id}>
                {index > 0 && ", "}
                <Link href={`/cases/${one.id}`} className="font-semibold underline underline-offset-4">
                  {one.city_case_id}
                </Link>
              </span>
            ))}
          </span>
        )}
      </p>
      <h1 className="mt-2 max-w-[90ch] text-lg leading-snug">
        {story && <span className="block">{readable(story)}</span>}
        <span className="mt-1 block text-[1.375rem] font-semibold">{now}</span>
      </h1>
      <Panel className="mt-3">
        <dl className="flex flex-wrap divide-x">
          <Figure label="Outcome">{data.status === "OPEN" ? "Still open" : outcomeOf(data.outcome ?? "Closed").label}</Figure>
          <MoneyFigures {...money} />
          {held > 0 && (
            <Figure label="Frozen in the account" fill="bg-frozen-fill">
              {formatTaka(held)}
            </Figure>
          )}
          <div className="ml-auto">
            <Figure label="LLM cost">{formatUsd(data.llm_cost_usd)}</Figure>
          </div>
        </dl>
        {data.judged_stolen && data.money.stolen > 0 && (
          <div className="px-4 pb-3">
            <MoneyBar {...money} />
          </div>
        )}
      </Panel>
    </header>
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

function linkOf({ kind, outcome }: LinkedCase) {
  if (kind === "RELEASE") return "asks to lift the freeze on";
  return outcome === "REJECTED" ? "reported a payment to" : "follows stolen money to";
}

function LinkedCases({ linked }: { linked: LinkedCase[] }) {
  return (
    <Side title="Linked cases">
      {linked.length === 0 && <p className="text-muted-foreground">No other case is about the same accounts.</p>}
      <ul className="space-y-1">
        {linked.map((one) => (
          <li key={`${one.id}-${one.account_id}`}>
            <Link href={`/cases/${one.id}`} className="font-semibold underline underline-offset-4">
              {one.city_case_id}
            </Link>{" "}
            {linkOf(one)} {one.account_id}
            <span className="text-muted-foreground"> ({one.outcome ? outcomeOf(one.outcome).label.toLowerCase() : "open"})</span>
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
            <p lang={langOf(message.text)} className="whitespace-pre-wrap">
              {message.text || "Nothing to give."}
            </p>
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

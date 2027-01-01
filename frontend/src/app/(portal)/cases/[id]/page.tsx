"use client";

import { ArrowLeft, FileText, Link2, ListChecks, MessageSquare, Route, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Countdowns } from "@/components/case/countdown";
import { CaseState, FlagTags, outcomeOf } from "@/components/case/labels";
import { MoneyBar, NOT_STOLEN } from "@/components/case/money-bar";
import { MoneyMap } from "@/components/case/money-map";
import { Timeline } from "@/components/case/timeline";
import { Panel } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { buttonVariants } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import { formatTaka, formatTime, formatUsd, plainWords, readable } from "@/lib/format";
import { useCase, useMe } from "@/lib/queries";
import type { CaseDetail, CaseMessage, LinkedCase } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const query = useCase(id);
  const { data: me } = useMe();
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <main className="min-w-0 flex-1 space-y-8 px-4 py-6 md:px-8 md:py-8">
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
                <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
                  <Route aria-hidden className="size-[1.125rem] text-muted-foreground" />
                  {data.kind === "RELEASE" ? "The frozen money" : "Where the money went"}
                </h2>
                <MoneyMap caseId={id} kind={data.kind} openedAt={data.opened_at} />
              </section>
              <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_21rem]">
                <section>
                  <h2 className="mb-2 flex items-center gap-2 text-lg font-bold">
                    <ListChecks aria-hidden className="size-[1.125rem] text-muted-foreground" />
                    What the service did
                  </h2>
                  <Timeline data={data} canCorrect={me?.role === "OFFICER"} />
                </section>
                <div className="space-y-6">
                  <LinkedCases linked={data.linked} />
                  <Messages messages={data.messages} />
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
  return (
    <header>
      <p className="flex flex-wrap items-center gap-2">
        <Link href="/cases" className="inline-flex items-center gap-1 text-muted-foreground underline underline-offset-4">
          <ArrowLeft aria-hidden className="size-4" />
          Cases
        </Link>
        <span className="font-semibold">{data.city_case_id}</span>
        <CaseState row={data} />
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
      <h1 className="mt-4 max-w-[80ch] text-base leading-relaxed">
        {story && <span className="block text-muted-foreground">{readable(story)}</span>}
        <span className="mt-2 block text-[1.5rem] leading-snug font-bold">{now}</span>
      </h1>
      <div className="mt-5 grid items-start gap-x-12 gap-y-4 rounded-xl border bg-card p-5 lg:grid-cols-[auto_minmax(0,1fr)_auto]">
        {data.money.stolen > 0 && (
          <>
            <div>
              <Figure label={data.judged_stolen ? "Stolen" : NOT_STOLEN} value={formatTaka(data.money.stolen)} />
              {data.judged_stolen && (
                <p className="font-semibold whitespace-nowrap">
                  {Math.round(((data.money.returned + data.money.frozen + data.money.temporary) / data.money.stolen) * 100)}% safe so far
                </p>
              )}
            </div>
            {data.judged_stolen ? (
              <MoneyBar money={data.money} isOpen={data.status === "OPEN"} judgedStolen large />
            ) : (
              <span />
            )}
          </>
        )}
        <Figure label="LLM cost" value={formatUsd(data.llm_cost_usd)} />
      </div>
      <Countdowns freezes={data.freezes} now={data.city_now} />
      {data.report_to_bank && <Report text={data.report_to_bank} />}
    </header>
  );
}

function Report({ text }: { text: string }) {
  return (
    <details className="group mt-3">
      <summary className={cn(buttonVariants(), "cursor-pointer list-none [&::-webkit-details-marker]:hidden")}>
        <FileText aria-hidden />
        <span className="group-open:hidden">Report to the bank</span>
        <span className="hidden group-open:inline">Hide the report</span>
      </summary>
      <Panel className="mt-3 max-w-[85ch] p-5 leading-relaxed">
        <p className="whitespace-pre-wrap">{readable(text)}</p>
      </Panel>
    </details>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-muted-foreground">{label}</p>
      <p className="text-[1.75rem] leading-tight font-bold whitespace-nowrap">{value}</p>
    </div>
  );
}

function Side({ title, icon: Icon, children }: { title: string; icon: LucideIcon; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
        <Icon aria-hidden className="size-[1.125rem] text-muted-foreground" />
        {title}
      </h2>
      <Panel className="p-4">{children}</Panel>
    </section>
  );
}

function linkOf({ kind, outcome }: LinkedCase) {
  if (kind === "RELEASE") return "asks to lift the freeze on";
  return outcome === "REJECTED" ? "reported a payment to" : "follows stolen money to";
}

function LinkedCases({ linked }: { linked: LinkedCase[] }) {
  return (
    <Side title="Linked cases" icon={Link2}>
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
    <Side title="Messages" icon={MessageSquare}>
      <ul className="space-y-4">
        {messages.map((message, index) => (
          <li key={index}>
            <p className="text-sm text-muted-foreground">
              {headingOf(message)}, {formatTime(message.at)}
            </p>
            <p className="whitespace-pre-wrap">{message.text || "Nothing to give."}</p>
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

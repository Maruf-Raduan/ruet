"use client";

import { ChevronRight, Gavel } from "lucide-react";
import { useState } from "react";
import { Tag } from "@/components/page";
import { Button } from "@/components/ui/button";
import { formatTime, plainWords, readable } from "@/lib/format";
import type { CaseDetail, TimelineItem } from "@/lib/types";
import { cn } from "@/lib/utils";
import { DecisionDetails, decisionTitle } from "./decision";
import { freezeStatusOf, outcomeOf } from "./labels";
import { mainSteps } from "./main-steps";

export function Timeline({ data, canCorrect }: { data: CaseDetail; canCorrect: boolean }) {
  const [showsAll, setShowsAll] = useState(false);
  const main = mainSteps(data);
  const shown = showsAll ? data.timeline : main;
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        {data.decisions.length > 0 && <p className="text-muted-foreground">Open a decision to see its reasons.</p>}
        {main.length < data.timeline.length && (
          <Button variant="outline" size="sm" aria-pressed={showsAll} onClick={() => setShowsAll(!showsAll)}>
            {showsAll ? "Show only the main steps" : `Show all ${data.timeline.length} steps`}
          </Button>
        )}
      </div>
      <Steps items={shown} data={data} canCorrect={canCorrect} />
    </>
  );
}

function Steps({ items, data, canCorrect }: { items: TimelineItem[]; data: CaseDetail; canCorrect: boolean }) {
  return (
    <ol>
      {items.map((item, index) => (
        <li key={`${item.at}-${item.kind}-${item.decision_id ?? item.text}`} className="grid grid-cols-[2.75rem_1.75rem_minmax(0,1fr)] gap-x-2">
          <time dateTime={item.at} className={cn("text-right", item.kind === "DECISION" ? "pt-2.5 font-semibold" : "pt-1 text-sm text-muted-foreground")}>
            {formatTime(item.at)}
          </time>
          <Marker item={item} isLast={index === items.length - 1} />
          <div className="pt-1 pb-1.5">
            <Entry item={item} data={data} canCorrect={canCorrect} />
          </div>
        </li>
      ))}
    </ol>
  );
}

/** A decision has a large sign on the line, and every other step only a dot. */
function Marker({ item, isLast }: { item: TimelineItem; isLast: boolean }) {
  return (
    <span aria-hidden className="relative flex justify-center">
      {!isLast && <span className="absolute top-3 -bottom-3 w-px bg-input" />}
      {item.kind === "DECISION" ? (
        <span className="relative mt-1.5 flex size-7 items-center justify-center rounded-full bg-primary text-primary-foreground">
          <Gavel className="size-4" />
        </span>
      ) : (
        <span className={cn("relative mt-2 size-2 rounded-full", dotOf(item))} />
      )}
    </span>
  );
}

function dotOf(item: TimelineItem): string {
  if (item.failed) return "bg-lost-fill";
  return item.kind === "FREEZE" ? "bg-frozen-fill" : "bg-input";
}

function Entry({ item, data, canCorrect }: { item: TimelineItem; data: CaseDetail; canCorrect: boolean }) {
  if (item.kind === "DECISION") {
    const decision = data.decisions.find(({ id }) => id === item.decision_id);
    if (!decision) return null;
    return (
      <details className="group my-1 rounded-md border border-l-4 border-l-primary bg-card open:pb-3">
        <summary className="flex cursor-pointer list-none items-start gap-2 px-3 py-2 hover:bg-accent/40">
          <ChevronRight aria-hidden className="mt-0.5 size-5 shrink-0 group-open:rotate-90" />
          <span className="min-w-0">
            <span className="text-base font-semibold">{decisionTitle(decision)}</span>
            {decision.corrections.length > 0 && (
              <span className="ml-2">
                <Tag tone="moving">Corrected by an officer</Tag>
              </span>
            )}
            <span className="mt-0.5 line-clamp-2">{readable(decision.reason)}</span>
          </span>
        </summary>
        <DecisionDetails decision={decision} caseId={data.id} canCorrect={canCorrect} />
      </details>
    );
  }
  return (
    <p className={cn("text-sm", item.failed ? "font-medium" : "text-muted-foreground")}>
      {item.text}
      {item.kind === "FREEZE" && ` at ${item.bank}`}
      <Result item={item} />
    </p>
  );
}

function Result({ item }: { item: TimelineItem }) {
  if (item.kind === "FREEZE") {
    const { label, tone } = freezeStatusOf(item.result ?? "");
    return (
      <span className="ml-2">
        <Tag tone={tone}>{label}</Tag>
      </span>
    );
  }
  if (item.kind === "CASE") return item.result && <span>: {outcomeOf(item.result).label.toLowerCase()}</span>;
  if (item.is_reply) return <span>. Read it under Messages</span>;
  if (item.kind === "MESSAGE") return item.result && <span className="block max-w-[75ch]">{readable(item.result)}</span>;
  if (item.kind !== "ACTION") return null;
  return (
    <span className="ml-2">
      <Tag tone={item.failed ? "lost" : "quiet"}>{actionResult(item)}</Tag>
      {item.basis && <span className="ml-2">Basis {item.basis}</span>}
    </span>
  );
}

const RESULTS: Record<string, string> = { AVAILABLE: "Answered", NONE: "They have none" };

function actionResult(item: TimelineItem): string {
  if (item.result) {
    const reason = item.reason ? `: ${plainWords(item.reason).toLowerCase()}` : "";
    return `${RESULTS[item.result] ?? plainWords(item.result)}${reason}`;
  }
  if (item.state === "RUNNING") return item.ready_at ? `Waiting, answer at ${formatTime(item.ready_at)}` : "Waiting";
  if (item.state === "DONE") return "Done";
  return item.state === "REFUSED" ? "Refused" : "Not sent yet";
}

"use client";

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
        <li key={`${item.at}-${item.kind}-${item.decision_id ?? item.text}`} className="grid grid-cols-[3.25rem_1rem_minmax(0,1fr)] gap-x-3">
          <time dateTime={item.at} className="pt-1.5 text-right text-muted-foreground">
            {formatTime(item.at)}
          </time>
          <Marker item={item} isLast={index === items.length - 1} />
          <div className="pt-1.5 pb-3">
            <Entry item={item} data={data} canCorrect={canCorrect} />
          </div>
        </li>
      ))}
    </ol>
  );
}

function Marker({ item, isLast }: { item: TimelineItem; isLast: boolean }) {
  const fill = item.failed ? "bg-lost-fill" : item.kind === "DECISION" ? "bg-primary" : item.kind === "FREEZE" ? "bg-frozen-fill" : "bg-input";
  return (
    <span aria-hidden className="relative flex justify-center">
      {!isLast && <span className="absolute top-3 -bottom-3 w-px bg-input" />}
      <span className={cn("relative mt-2.5 rounded-full", fill, item.kind === "DECISION" ? "size-3" : "mt-3 size-2")} />
    </span>
  );
}

function Entry({ item, data, canCorrect }: { item: TimelineItem; data: CaseDetail; canCorrect: boolean }) {
  if (item.kind === "DECISION") {
    const decision = data.decisions.find(({ id }) => id === item.decision_id);
    if (!decision) return null;
    return (
      <details className="rounded-lg border bg-card open:pb-4">
        <summary className="cursor-pointer px-4 py-3">
          <span className="font-semibold">{decisionTitle(decision)}</span>
          {decision.corrections.length > 0 && (
            <span className="ml-2">
              <Tag tone="moving">Corrected by an officer</Tag>
            </span>
          )}
          <span className="mt-0.5 line-clamp-2 text-muted-foreground">{readable(decision.reason)}</span>
        </summary>
        <DecisionDetails decision={decision} caseId={data.id} canCorrect={canCorrect} />
      </details>
    );
  }
  return (
    <p>
      <span className="font-medium">{item.text}</span>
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
  if (item.is_reply) return <span className="text-muted-foreground">. Read it under Messages</span>;
  if (item.kind === "MESSAGE") return item.result && <span className="block text-muted-foreground">{readable(item.result)}</span>;
  if (item.kind !== "ACTION") return null;
  return (
    <span className="ml-2">
      <Tag tone={item.failed ? "lost" : "quiet"}>{actionResult(item)}</Tag>
      {item.basis && <span className="ml-2 text-sm text-muted-foreground">Basis {item.basis}</span>}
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

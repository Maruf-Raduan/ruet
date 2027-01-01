"use client";

import { useState } from "react";
import { ErrorNote } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { formatDayTime, plainWords, readable } from "@/lib/format";
import { useChange } from "@/lib/queries";
import type { Decision, Signal } from "@/lib/types";

const TITLES: Record<string, string> = {
  FREEZE: "Freeze",
  NO_FREEZE: "Don't freeze",
  NOTHING_LEFT: "Nothing left to freeze in",
  WAIT_FOR_PROOF: "Wait for proof on",
  CANNOT_FREEZE: "Can't freeze",
  RELEASE: "Lift the freeze on",
  KEEP_FREEZE: "Keep the freeze on",
  RELEASE_OWN_FREEZE: "Lift our own freeze",
  ASK_FOR_PAYMENT: "Ask which payment it was",
};

const BANDS = { HIGH: "strong", MEDIUM: "unclear", LOW: "weak" };
const MODEL_VIEWS = { MORE: "more likely than the score says", SAME: "as likely as the score says", LESS: "less likely than the score says" };

export function decisionTitle({ subject, decision }: Decision): string {
  const title = TITLES[decision] ?? plainWords(decision);
  return subject === "CASE" ? `Decision on the case: ${title.toLowerCase()}` : `${title} ${subject}`;
}

export function DecisionDetails({ decision, caseId, canCorrect }: { decision: Decision; caseId: number; canCorrect: boolean }) {
  const supporting = decision.signals.filter(({ weight }) => weight > 0);
  const opposing = decision.signals.filter(({ weight }) => weight < 0);
  const isRelease = decision.decision.includes("RELEASE") || decision.decision === "KEEP_FREEZE";
  const used = decision.model_view?.corrections ?? [];
  return (
    <div className="space-y-5 px-4 pt-1 leading-relaxed">
      {decision.band && (
        <p>
          The evidence {isRelease ? "for lifting the freeze" : "of theft"} is <strong className="font-semibold">{BANDS[decision.band]}</strong>
          {decision.score !== null && `, with a score of ${decision.score}`}.
          {decision.model_view && ` The model found it ${MODEL_VIEWS[decision.model_view.view]}.`}
        </p>
      )}
      {decision.signals.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          <Signals title={isRelease ? "Reasons to lift the freeze" : "Reasons to freeze"} signals={supporting} empty="None" />
          <Signals title={isRelease ? "Reasons to keep it" : "Reasons not to freeze"} signals={opposing} empty="None found" />
        </div>
      )}
      <Texts title="What the model said" texts={decision.model_view?.reasons} />
      <Texts title="What we were unsure about" texts={decision.doubts} />
      {decision.documents.map((document) => (
        <section key={document.id}>
          <h4 className="font-semibold">
            Document {document.document_id}: {document.title}
          </h4>
          {document.passages.map((passage) => (
            <blockquote key={passage} className="mt-1 max-w-[75ch] border-l-4 border-frozen-fill pl-3 italic">
              “{passage}”
            </blockquote>
          ))}
        </section>
      ))}
      <Texts title="Other options we rejected" texts={decision.alternatives} />
      {decision.evidence.length > 0 && (
        <p>
          <span className="font-semibold">Evidence:</span> {decision.evidence.join(", ")}
        </p>
      )}
      <Texts title="Earlier officer corrections used here" texts={used.map(({ reason }) => reason)} />
      {decision.corrections.map((correction) => (
        <p key={correction.id} className="border-l-4 border-moving-fill pl-3">
          <span className="font-semibold">{correction.officer} marked this as wrong:</span> {correction.reason}{" "}
          <span className="text-sm text-muted-foreground">{formatDayTime(correction.created_at)}</span>
        </p>
      ))}
      {typeof decision.regression === "number" && <Experiment chance={decision.regression} />}
      {canCorrect && <CorrectionForm decisionId={decision.id} caseId={caseId} />}
    </div>
  );
}

/** Runs beside the real score. No decision uses it, so it stays folded and last. */
function Experiment({ chance }: { chance: number }) {
  return (
    <details className="text-sm text-muted-foreground">
      <summary className="cursor-pointer">Experimental, not used in any decision</summary>
      <p className="mt-1 max-w-[75ch]">
        A small regression model gives a {Math.round(chance * 100)}% chance of theft. It has learned only from cases that we made up, so
        don&apos;t rely on it. Officer corrections on real cases could train it properly later.
      </p>
    </details>
  );
}

function Signals({ title, signals, empty }: { title: string; signals: Signal[]; empty: string }) {
  return (
    <section>
      <h4 className="font-semibold">{title}</h4>
      {signals.length === 0 && <p className="text-muted-foreground">{empty}</p>}
      <ul className="space-y-1">
        {signals.map((signal) => (
          <li key={signal.name + signal.reason} className="grid grid-cols-[2.5rem_minmax(0,1fr)]">
            <span className="font-medium text-muted-foreground">{signal.weight > 0 ? `+${signal.weight}` : `−${-signal.weight}`}</span>
            <span>
              {readable(signal.reason)}
              {signal.evidence.length > 0 && <span className="text-sm text-muted-foreground"> ({signal.evidence.join(", ")})</span>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Texts({ title, texts = [] }: { title: string; texts?: string[] }) {
  if (texts.length === 0) return null;
  return (
    <section>
      <h4 className="font-semibold">{title}</h4>
      <ul className="max-w-[75ch] list-disc pl-5">
        {texts.map((text) => (
          <li key={text}>{readable(text)}</li>
        ))}
      </ul>
    </section>
  );
}

function CorrectionForm({ decisionId, caseId }: { decisionId: number; caseId: number }) {
  const [open, setOpen] = useState(false);
  const save = useChange((fields: unknown) => api(`/decisions/${decisionId}/corrections`, "POST", fields), "case");
  const field = `correction-${caseId}-${decisionId}`;

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(Object.fromEntries(new FormData(event.currentTarget)), { onSuccess: () => setOpen(false) });
  }

  if (!open) {
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        Mark as wrong
      </Button>
    );
  }
  return (
    <form onSubmit={submit} className="max-w-[75ch] space-y-2">
      {save.isError && <ErrorNote message={save.error.message} />}
      <Label htmlFor={field}>Why is this decision wrong?</Label>
      <Textarea id={field} name="reason" required minLength={5} maxLength={1000} rows={3} autoFocus />
      <p className="text-sm text-muted-foreground">This doesn&apos;t change any freeze. It is kept for similar accounts of your bank.</p>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>
          Save correction
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

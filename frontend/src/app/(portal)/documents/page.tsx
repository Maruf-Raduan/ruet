"use client";

import { ExternalLink, Search } from "lucide-react";
import { useState } from "react";
import { Markdown } from "@/components/markdown";
import { Page, Panel, Tag, type Tone } from "@/components/page";
import { Empty, QueryState } from "@/components/query-state";
import { RunSelect } from "@/components/run-select";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatDay, formatTaka, plainWords } from "@/lib/format";
import { useDocument, useDocuments } from "@/lib/queries";
import type { DocumentRow, DocumentStatus, Rule } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<DocumentStatus, { label: string; tone: Tone }> = {
  IN_FORCE: { label: "In force", tone: "good" },
  NOT_YET: { label: "Not in force yet", tone: "moving" },
  REPLACED: { label: "Replaced", tone: "quiet" },
  NO_AUTHORITY: { label: "Issuer has no authority", tone: "lost" },
};

export default function DocumentsPage() {
  const [run, setRun] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const documents = useDocuments(run);

  function changeRun(next: string) {
    setRun(next);
    setSelected(null);
  }

  return (
    <Page
      title="Documents"
      intro="The bank rules that the service follows, and the rules it read in each one."
      actions={
        <>
          <div className="relative">
            <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              type="search"
              aria-label="Search documents"
              placeholder="Search id, title or issuer"
              className="w-72 bg-card pl-9"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <RunSelect value={run} onChange={changeRun} allLabel="Before any run" />
        </>
      }
    >
      <QueryState query={documents}>
        {(rows) => {
          const found = rows.filter((row) =>
            `${row.document_id} ${row.title} ${row.issuer}`.toLowerCase().includes(search.trim().toLowerCase()),
          );
          if (rows.length === 0) {
            return <Empty title="No documents yet">They appear here once the service has read the city's documents.</Empty>;
          }
          if (found.length === 0) return <Empty title={`No document matches "${search}"`} />;
          const open = found.find((row) => row.id === selected) ?? found[0];
          return (
            <div className="grid gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
              <Panel className="max-h-[calc(100dvh-10rem)] overflow-y-auto">
                <DocumentList rows={found} openId={open.id} onOpen={setSelected} />
              </Panel>
              <DocumentView id={open.id} />
            </div>
          );
        }}
      </QueryState>
    </Page>
  );
}

function DocumentList({ rows, openId, onOpen }: { rows: DocumentRow[]; openId: number; onOpen: (id: number) => void }) {
  return (
    <ul className="divide-y">
      {rows.map((row) => (
        <li key={row.id}>
          <button
            type="button"
            aria-current={row.id === openId}
            onClick={() => onOpen(row.id)}
            className={cn(
              "w-full px-4 py-3 text-left -outline-offset-2 outline-ring hover:bg-accent/60 focus-visible:outline-2",
              row.id === openId && "bg-accent",
            )}
          >
            <span className="flex items-baseline justify-between gap-2">
              <span className="font-semibold">{row.document_id}</span>
              <Tag tone={STATUS[row.status].tone}>{STATUS[row.status].label}</Tag>
            </span>
            <span className="block">{row.title}</span>
            <span className="text-sm text-muted-foreground">
              {row.issuer}, from {formatDay(row.effective)}
              {row.from_rule_change && ". Changed during this run"}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function DocumentView({ id }: { id: number }) {
  const document = useDocument(id);
  return (
    <div className="min-w-0">
      <QueryState query={document}>
        {(data) => (
          <Panel className="p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-2xl leading-snug font-bold">{data.title}</h2>
                <p className="text-muted-foreground">
                  {data.document_id} by {data.issuer}, issued {formatDay(data.issued)}, in force from {formatDay(data.effective)}
                  {data.replaced_by && `. Replaced by ${data.replaced_by}`}
                </p>
              </div>
              {data.has_pdf && (
                <a
                  href={`/api/documents/${data.id}/file`}
                  target="_blank"
                  rel="noreferrer"
                  className={cn(buttonVariants({ variant: "outline", size: "sm" }))}
                >
                  <ExternalLink aria-hidden />
                  Open the PDF
                </a>
              )}
            </div>
            {data.summary && <p className="mt-3 max-w-[75ch]">{data.summary}</p>}
            {data.extraction && data.extraction.rules.length > 0 && (
              <section className="mt-5">
                <h3 className="mb-2 font-semibold">Rules the service read</h3>
                <ul className="space-y-3">
                  {data.extraction.rules.map((rule, index) => (
                    <RuleItem key={index} rule={rule} />
                  ))}
                </ul>
              </section>
            )}
            <section className="mt-5">
              <h3 className="mb-2 font-semibold">Full text</h3>
              {data.text ? (
                <Markdown text={data.text} />
              ) : (
                <p className="text-muted-foreground">The text is only in the PDF.</p>
              )}
            </section>
          </Panel>
        )}
      </QueryState>
    </div>
  );
}

function RuleItem({ rule }: { rule: Rule }) {
  const limits = [
    rule.amount_above !== null && `above ${formatTaka(rule.amount_above)}`,
    rule.amount_up_to !== null && `up to ${formatTaka(rule.amount_up_to)}`,
  ].filter(Boolean);
  return (
    <li className="border-l-4 border-frozen-fill pl-3">
      <p>
        <span className="font-medium">{plainWords(rule.topic)}</span>
        {limits.length > 0 && ` ${limits.join(", ")}`}
        {rule.evidence.length > 0 && `. Needs: ${rule.evidence.map((item) => plainWords(item).toLowerCase()).join(", ")}`}
      </p>
      {rule.conditions && <p className="text-muted-foreground">{rule.conditions}</p>}
      <blockquote className="mt-1 max-w-[75ch] italic">“{rule.passage}”</blockquote>
    </li>
  );
}

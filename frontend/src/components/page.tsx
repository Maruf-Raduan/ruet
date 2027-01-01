import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export function Page({
  title,
  intro,
  actions,
  children,
}: {
  title: string;
  intro?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <main className="min-w-0 flex-1 px-6 py-5">
      <header className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl leading-tight font-semibold">{title}</h1>
          {intro && <p className="max-w-[75ch] text-muted-foreground">{intro}</p>}
        </div>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </header>
      {children}
    </main>
  );
}

export function Panel({ className, ...props }: React.ComponentProps<"section">) {
  return <section className={cn("overflow-hidden rounded-md border bg-card", className)} {...props} />;
}

const TONES = {
  quiet: "bg-muted text-muted-foreground",
  good: "bg-safe/12 text-safe",
  moving: "bg-moving-fill/20 text-moving",
  frozen: "bg-frozen-fill/20 text-frozen",
  lost: "bg-lost-fill/15 text-lost",
  /** Needs an officer now. */
  alert: "bg-moving-fill font-semibold text-[#2b1b00]",
  /** The service itself has doubts. */
  doubt: "border border-dashed border-foreground/60 bg-card text-foreground",
};

export type Tone = keyof typeof TONES;

/** A short state in words. Colour only repeats what the words say. */
export function Tag({ tone = "quiet", icon: Icon, children }: { tone?: Tone; icon?: LucideIcon; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-sm px-1.5 py-0.5 text-[0.8125rem] font-medium whitespace-nowrap", TONES[tone])}>
      {Icon && <Icon aria-hidden className="size-3.5 shrink-0" />}
      {children}
    </span>
  );
}

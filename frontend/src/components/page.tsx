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
    <main className="min-w-0 flex-1 px-4 py-6 md:px-8 md:py-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[1.75rem] leading-tight font-bold">{title}</h1>
          {intro && <p className="mt-1 max-w-[75ch] text-muted-foreground">{intro}</p>}
        </div>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </header>
      {children}
    </main>
  );
}

export function Panel({ className, ...props }: React.ComponentProps<"section">) {
  return <section className={cn("overflow-hidden rounded-xl border bg-card", className)} {...props} />;
}

const TONES = {
  quiet: "bg-secondary text-muted-foreground",
  good: "bg-safe/12 text-safe",
  moving: "bg-moving-fill/20 text-moving",
  frozen: "bg-frozen-fill/20 text-frozen",
  lost: "bg-lost-fill/15 text-lost",
};

export type Tone = keyof typeof TONES;

/** A short state in words. Colour only repeats what the words say. */
export function Tag({ tone = "quiet", children }: { tone?: Tone; children: React.ReactNode }) {
  return (
    <span className={cn("inline-block rounded-full px-2.5 py-0.5 text-[0.8125rem] font-semibold whitespace-nowrap", TONES[tone])}>
      {children}
    </span>
  );
}

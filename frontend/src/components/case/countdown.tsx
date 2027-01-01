import { Hourglass } from "lucide-react";
import { formatTaka, formatTime, minutesBetween } from "@/lib/format";
import type { Freeze } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Minutes of the city's clock under which a freeze is about to end. */
const SOON = 10;

const RUNNING: Freeze["status"][] = ["STARTING", "ACTIVE", "UNDER_REVIEW"];

export const endsLater = (freeze: Freeze, now: string) =>
  freeze.kind === "TEMPORARY" &&
  RUNNING.includes(freeze.status) &&
  freeze.ends_at !== null &&
  minutesBetween(now, freeze.ends_at) >= 0;

/** The time a temporary freeze has left, as a number and as a bar that empties. */
export function Countdown({ freeze, now }: { freeze: Freeze & { ends_at: string }; now: string }) {
  const left = Math.max(0, minutesBetween(now, freeze.ends_at));
  const whole = Math.max(1, minutesBetween(freeze.starts_at, freeze.ends_at));
  const isSoon = left <= SOON;
  return (
    <div className="min-w-44">
      <p className={cn("font-semibold whitespace-nowrap", isSoon && "text-lost")}>
        {left} city min left
        <span className="font-normal text-muted-foreground">, until {formatTime(freeze.ends_at)}</span>
      </p>
      <div aria-hidden className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted">
        <div
          className={cn("h-full rounded-full transition-[width] duration-1000", isSoon ? "bg-lost-fill" : "bg-moving-fill")}
          style={{ width: `${Math.min(100, (left / whole) * 100)}%` }}
        />
      </div>
    </div>
  );
}

/** Every temporary freeze of a case that is still running, the one that ends first on top. */
export function Countdowns({ freezes, now }: { freezes: Freeze[]; now: string }) {
  const running = freezes
    .filter((freeze): freeze is Freeze & { ends_at: string } => endsLater(freeze, now))
    .sort((a, b) => Date.parse(a.ends_at) - Date.parse(b.ends_at));
  if (running.length === 0) return null;
  return (
    <ul className="mt-3 divide-y rounded-xl border bg-card px-5">
      {running.map((freeze) => (
        <li key={freeze.freeze_id ?? `${freeze.account_id}-${freeze.starts_at}`} className="flex flex-wrap items-center gap-x-6 gap-y-2 py-3">
          <Hourglass aria-hidden className="size-5 text-muted-foreground" />
          <p>
            <span className="font-semibold">{formatTaka(freeze.amount)}</span> in {freeze.account_id} is frozen for a short time
          </p>
          <Countdown freeze={freeze} now={now} />
        </li>
      ))}
    </ul>
  );
}

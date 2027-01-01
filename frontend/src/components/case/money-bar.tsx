import { formatTaka } from "@/lib/format";
import type { Money } from "@/lib/types";
import { cn } from "@/lib/utils";

type Share = { key: keyof Money; label: string; fill: string };

/** One order everywhere: what is safe on the left, what is gone on the right. */
function sharesOf(isOpen: boolean): Share[] {
  return [
    { key: "returned", label: "Came back", fill: "bg-safe" },
    { key: "frozen", label: "Frozen", fill: "bg-frozen-fill" },
    { key: "temporary", label: "Frozen for a short time", fill: "bg-frozen-stripes" },
    { key: "loose", label: isOpen ? "Still moving" : "Not frozen", fill: "bg-moving-fill" },
    { key: "lost", label: "Gone", fill: "bg-lost-fill" },
  ];
}

/** The stolen money as one bar, split by where it is now. */
export function MoneyBar({ money, isOpen, large }: { money: Money; isOpen: boolean; large?: boolean }) {
  if (money.stolen === 0) return null;
  const shares = sharesOf(isOpen).filter(({ key }) => money[key] > 0);
  const total = shares.reduce((sum, { key }) => sum + money[key], 0);
  const words = shares.map(({ key, label }) => `${label}: ${formatTaka(money[key])}`).join(", ");
  return (
    <div>
      <div
        role="img"
        aria-label={words}
        title={words}
        className={cn("flex w-full gap-0.5 overflow-hidden rounded-sm", large ? "h-5" : "h-2.5")}
      >
        {shares.map(({ key, fill }) => (
          <span key={key} className={cn("min-w-1", fill)} style={{ width: `${(money[key] / total) * 100}%` }} />
        ))}
      </div>
      {large && (
        <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-2">
          {shares.map(({ key, label, fill }) => (
            <div key={key}>
              <dt className="flex items-center gap-2 text-muted-foreground">
                <span aria-hidden className={cn("size-2.5 rounded-[2px]", fill)} />
                {label}
              </dt>
              <dd className="text-xl font-semibold">{formatTaka(money[key])}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

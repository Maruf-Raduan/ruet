import { formatTaka } from "@/lib/format";
import type { Money } from "@/lib/types";
import { cn } from "@/lib/utils";

type Share = { key: keyof Money; label: string; fill: string };

export const NOT_STOLEN = "Reported, not judged stolen";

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

type Props = { money: Money; isOpen: boolean; judgedStolen: boolean };

/** The stolen money as one bar, split by where it is now. Money that wasn't stolen has no such
    places, so a rejected report gets words in quiet ink instead. */
export function MoneyBar({ money, isOpen, judgedStolen }: Props) {
  if (money.stolen === 0) return null;
  if (!judgedStolen) return <p className="text-right text-sm text-muted-foreground">{NOT_STOLEN}</p>;
  const shares = sharesOf(isOpen).filter(({ key }) => money[key] > 0);
  const total = shares.reduce((sum, { key }) => sum + money[key], 0);
  const words = shares.map(({ key, label }) => `${label}: ${formatTaka(money[key])}`).join(", ");
  return (
    <div role="img" aria-label={words} title={words} className="flex h-2.5 w-full gap-0.5 overflow-hidden rounded-sm">
      {shares.map(({ key, fill }) => (
        <span key={key} className={cn("min-w-1", fill)} style={{ width: `${(money[key] / total) * 100}%` }} />
      ))}
    </div>
  );
}

/** The same places as figures side by side. Frozen and gone are there even when they are zero,
    because that is what an officer looks for first. */
export function MoneyFigures({ money, isOpen, judgedStolen }: Props) {
  if (money.stolen === 0) return null;
  if (!judgedStolen) return <Figure label={NOT_STOLEN}>{formatTaka(money.stolen)}</Figure>;
  return (
    <>
      <Figure label="Stolen">{formatTaka(money.stolen)}</Figure>
      {sharesOf(isOpen)
        .filter(({ key }) => money[key] > 0 || key === "frozen" || key === "lost")
        .map(({ key, label, fill }) => (
          <Figure key={key} label={label} fill={fill} isQuiet={money[key] === 0}>
            {formatTaka(money[key])}
          </Figure>
        ))}
    </>
  );
}

type FigureProps = { label: string; fill?: string; isQuiet?: boolean; children: React.ReactNode };

/** One cell of a description list. */
export function Figure({ label, fill, isQuiet, children }: FigureProps) {
  return (
    <div className="px-4 py-2.5">
      <dt className="flex items-center gap-2 text-muted-foreground">
        {fill && <span aria-hidden className={cn("size-3 rounded-[2px]", fill)} />}
        {label}
      </dt>
      <dd className={cn("text-2xl leading-tight font-semibold whitespace-nowrap", isQuiet && "font-normal text-muted-foreground")}>
        {children}
      </dd>
    </div>
  );
}

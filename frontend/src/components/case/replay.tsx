"use client";

import { Pause, Play, RotateCcw, Snowflake } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { formatTaka, formatTimeNear } from "@/lib/format";
import type { MoneyMapData } from "@/lib/types";

const STEP_MS = 1200;

/** One thing that happened, in the order of city time. */
export type Moment = { at: string; text: string; account: string | null; isFreeze: boolean };

function momentsOf({ transfers, freezes }: MoneyMapData): Moment[] {
  const moves = transfers.map((transfer) => {
    const from = transfer.from_account ?? `an account at ${transfer.from_bank}`;
    const to = transfer.to_bank === "CASH" ? "cash" : (transfer.to_account ?? `an account at ${transfer.to_bank}`);
    return { at: transfer.at, text: `${formatTaka(transfer.amount)} moved from ${from} to ${to}`, account: transfer.to_account, isFreeze: false };
  });
  const holds = freezes
    .filter(({ status }) => status !== "RELEASED" && status !== "LAPSED")
    .map((freeze) => ({ at: freeze.starts_at, text: `${formatTaka(freeze.amount)} frozen in ${freeze.account_id}`, account: freeze.account_id, isFreeze: true }));
  // A freeze in the same minute as a payment comes after it.
  return [...moves, ...holds].sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || Number(a.isFreeze) - Number(b.isFreeze));
}

/** `shown` counts the moments on the map. Null means all of them, with no replay. */
export function useReplay(data: MoneyMapData) {
  const moments = useMemo(() => momentsOf(data), [data]);
  const [shown, setShown] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const isRunning = playing && shown !== null && shown < moments.length;

  useEffect(() => {
    if (!isRunning) return;
    const timer = setTimeout(() => setShown((count) => (count ?? 0) + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [isRunning, shown]);

  return {
    moments,
    shown,
    isRunning,
    play: () => {
      if (shown === null || shown >= moments.length) setShown(1);
      setPlaying(true);
    },
    pause: () => setPlaying(false),
    seek: (count: number) => {
      setPlaying(false);
      setShown(count);
    },
    reset: () => {
      setPlaying(false);
      setShown(null);
    },
  };
}

export function ReplayBar({ replay, openedAt }: { replay: ReturnType<typeof useReplay>; openedAt: string }) {
  const { moments, shown, isRunning } = replay;
  const now = shown === null ? null : moments[shown - 1];
  return (
    <div className="mb-3 flex flex-wrap items-center gap-3">
      <Button size="sm" onClick={isRunning ? replay.pause : replay.play}>
        {isRunning ? <Pause aria-hidden /> : <Play aria-hidden />}
        {isRunning ? "Pause" : "Replay the money"}
      </Button>
      {shown !== null && (
        <>
          <input
            type="range"
            min={1}
            max={moments.length}
            value={shown}
            onChange={(event) => replay.seek(Number(event.target.value))}
            aria-label="Step of the replay"
            className="w-40 accent-primary"
          />
          <Button size="sm" variant="outline" onClick={replay.reset}>
            <RotateCcw aria-hidden />
            Show all
          </Button>
        </>
      )}
      {now && (
        <p aria-live="polite" className="flex items-center gap-2 font-semibold">
          {now.isFreeze && <Snowflake aria-hidden className="size-4 text-frozen-fill" />}
          <span className="text-muted-foreground">{formatTimeNear(now.at, openedAt)}</span>
          {now.text}
        </p>
      )}
    </div>
  );
}

"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Loading, error and data states for one query. Old data stays visible when a refresh fails. */
export function QueryState<T>({
  query,
  loading = "Loading",
  children,
}: {
  query: UseQueryResult<T>;
  /** What is being loaded, in words. */
  loading?: string;
  children: (data: T) => React.ReactNode;
}) {
  if (query.data !== undefined) {
    return (
      <>
        {query.isError && (
          <ErrorNote message={`This may be out of date. ${query.error.message}`} onRetry={query.refetch} />
        )}
        {children(query.data)}
      </>
    );
  }
  if (query.isError) return <ErrorNote message={query.error.message} onRetry={query.refetch} />;
  return (
    <div className="space-y-2" role="status">
      <p className="text-muted-foreground">{loading}…</p>
      {[0, 1, 2, 3].map((row) => (
        <Skeleton key={row} className="h-10 w-full" />
      ))}
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="mb-3 flex items-center gap-3 border-l-4 border-lost-fill bg-card px-3 py-2">
      <TriangleAlert aria-hidden className="size-5 shrink-0 text-lost" />
      <p className="font-medium text-lost">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={() => onRetry()}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-input bg-card/50 px-6 py-8">
      <p className="text-lg font-semibold">{title}</p>
      {children && <p className="mt-1 max-w-[65ch] text-muted-foreground">{children}</p>}
    </div>
  );
}

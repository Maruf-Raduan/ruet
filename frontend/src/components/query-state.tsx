"use client";

import { RotateCw, TriangleAlert } from "lucide-react";
import type { UseQueryResult } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Loading, error and data states for one query. Old data stays visible when a refresh fails. */
export function QueryState<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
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
    <div className="space-y-2" role="status" aria-label="Loading">
      {[0, 1, 2, 3].map((row) => (
        <Skeleton key={row} className="h-10 w-full" />
      ))}
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="mb-3 flex items-center gap-3 rounded-md border border-lost-fill/40 bg-lost-fill/10 px-4 py-3">
      <TriangleAlert aria-hidden className="size-4 shrink-0 text-lost" />
      <p className="text-lost">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={() => onRetry()}>
          <RotateCw aria-hidden />
          Try again
        </Button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-input bg-card px-6 py-12">
      <p className="text-lg font-semibold">{title}</p>
      {children && <p className="mt-1 max-w-[65ch] text-muted-foreground">{children}</p>}
    </div>
  );
}

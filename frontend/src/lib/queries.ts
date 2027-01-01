"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import type { Activity, Bank, Costs, DocumentDetail, DocumentRow, Failures, Me, Notice, Run } from "./types";

/** How often live pages ask again. */
const LIVE_MS = 4000;

const forRun = (run: string) => (run ? `?run=${run}` : "");

export const useMe = () =>
  useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/auth/me"),
    // Notices an approval or a suspension without a new sign-in.
    refetchInterval: (query) => (query.state.data ? 10_000 : false),
  });

export const useBanks = () =>
  useQuery({ queryKey: ["banks"], queryFn: () => api<Bank[]>("/admin/banks"), refetchInterval: LIVE_MS });

export const useRuns = () =>
  useQuery({ queryKey: ["runs"], queryFn: () => api<Run[]>("/runs"), refetchInterval: LIVE_MS });

export const useActivity = (run: string) =>
  useQuery({
    queryKey: ["activity", run],
    queryFn: () => api<Activity[]>(`/admin/activity${forRun(run)}`),
    refetchInterval: LIVE_MS,
  });

export const useFailures = (run: string) =>
  useQuery({
    queryKey: ["failures", run],
    queryFn: () => api<Failures>(`/admin/failures${forRun(run)}`),
    refetchInterval: LIVE_MS,
  });

export const useCosts = (run: string) =>
  useQuery({
    queryKey: ["costs", run],
    queryFn: () => api<Costs>(`/admin/costs${forRun(run)}`),
    refetchInterval: LIVE_MS,
  });

export const useDocuments = (run: string) =>
  useQuery({ queryKey: ["documents", run], queryFn: () => api<DocumentRow[]>(`/documents${forRun(run)}`) });

export const useDocument = (id: number | null) =>
  useQuery({
    queryKey: ["document", id],
    queryFn: () => api<DocumentDetail>(`/documents/${id}`),
    enabled: id !== null,
  });

export const useNotices = () => useQuery({ queryKey: ["notices"], queryFn: () => api<Notice[]>("/notices") });

/** Runs a change, then loads the lists it touches again. */
export function useChange<Input, Output = void>(change: (input: Input) => Promise<Output>, key: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: () => client.invalidateQueries({ queryKey: [key] }),
  });
}

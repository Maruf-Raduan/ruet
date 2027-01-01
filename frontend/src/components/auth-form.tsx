"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ErrorNote } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";
import type { Me } from "@/lib/types";

/** The frame of sign in and sign up: what the service does on one side, the form on the other. */
export function AuthLayout({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="flex flex-col justify-between gap-10 border-border bg-card p-8 text-muted-foreground max-md:border-b md:border-r md:p-12">
        <p className="flex items-center gap-2 text-lg font-bold tracking-tight text-foreground">
          <span aria-hidden className="size-2.5 rounded-full bg-moving-fill" />
          Golden Hour
        </p>
        <div>
          <p className="max-w-[18ch] text-4xl leading-[1.15] font-bold tracking-tight text-balance text-foreground">
            Stolen money is cashed out in minutes.
          </p>
          <ul className="mt-8 space-y-2">
            <Legend className="bg-moving-fill">Gold is money still moving.</Legend>
            <Legend className="bg-frozen-fill">Blue is money a bank has frozen.</Legend>
            <Legend className="bg-lost-fill">Red is money that is gone.</Legend>
          </ul>
        </div>
        <p className="max-w-[50ch] text-sm">
          The service traces and freezes on its own. This portal shows your bank what it did and why.
        </p>
      </aside>
      <main className="flex items-center p-8 md:p-16">
        <div className="w-full max-w-sm">
          <h1 className="mb-6 text-2xl font-semibold">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  );
}

function Legend({ className, children }: { className: string; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-3">
      <span aria-hidden className={`h-2 w-10 rounded-full ${className}`} />
      {children}
    </li>
  );
}

export function Field({ label, hint, ...input }: { label: string; hint?: string } & React.ComponentProps<typeof Input>) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={input.name}>{label}</Label>
      <Input id={input.name} required className="h-11 bg-card" {...input} />
      {hint && <p className="text-sm text-muted-foreground">{hint}</p>}
    </div>
  );
}

/** Sends the fields to the backend, which sets the session cookie. */
export function AuthForm({ path, button, children }: { path: string; button: string; children: React.ReactNode }) {
  const router = useRouter();
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>(path, "POST", fields);
      client.clear();
      client.setQueryData(["me"], me);
      router.replace("/");
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {error && <ErrorNote message={error} />}
      {children}
      <Button type="submit" disabled={busy} className="h-11 w-full">
        {button}
      </Button>
    </form>
  );
}

/** One button for each demo officer. Shows nothing unless the server offers demo sign in. */
export function DemoLogin() {
  const router = useRouter();
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { data: banks } = useQuery({ queryKey: ["demo-banks"], queryFn: () => api<string[]>("/auth/demo") });

  async function signIn(bank: string) {
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>("/auth/demo", "POST", { bank });
      client.clear();
      client.setQueryData(["me"], me);
      router.replace("/");
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
      setBusy(false);
    }
  }

  if (!banks?.length) return null;
  return (
    <div className="mt-6 space-y-3 border-t border-border pt-6">
      <p className="text-sm text-muted-foreground">Try the demo, no password needed</p>
      {error && <ErrorNote message={error} />}
      {banks.map((bank) => (
        <Button key={bank} variant="outline" disabled={busy} className="h-11 w-full" onClick={() => signIn(bank)}>
          Sign in as {bank} officer
        </Button>
      ))}
    </div>
  );
}

"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { ErrorNote } from "@/components/query-state";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { useMe } from "@/lib/queries";
import type { Me } from "@/lib/types";
import { cn } from "@/lib/utils";

type NavItem = { href: string; label: string };

const ADMIN_PAGES: NavItem[] = [
  { href: "/banks", label: "Banks" },
  { href: "/cases", label: "Cases" },
  { href: "/freezes", label: "Freezes" },
  { href: "/activity", label: "Activity" },
  { href: "/failures", label: "Failures" },
  { href: "/costs", label: "LLM cost" },
  { href: "/documents", label: "Documents" },
];

const OFFICER_PAGES: NavItem[] = [
  { href: "/cases", label: "Cases" },
  { href: "/freezes", label: "Freezes" },
  { href: "/documents", label: "Documents" },
  { href: "/notices", label: "Notices" },
];

export const pagesOf = (me: Me) => (me.role === "ADMIN" ? ADMIN_PAGES : OFFICER_PAGES);

/** Navigation around every page behind the login. What it hides, the backend refuses too. */
export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const client = useQueryClient();
  const me = useMe();
  const signedOut = me.error instanceof ApiError && me.error.status === 401;

  useEffect(() => {
    if (!signedOut) return;
    client.clear();
    router.replace("/login");
  }, [signedOut, client, router]);

  if (signedOut) return null;
  if (me.isPending) {
    return (
      <p role="status" className="p-8 text-muted-foreground">
        Opening the portal…
      </p>
    );
  }
  if (!me.data) {
    return (
      <div className="p-8">
        <ErrorNote message={me.error!.message} onRetry={me.refetch} />
      </div>
    );
  }

  const closed = me.data.role === "OFFICER" && me.data.bank_status !== "APPROVED";
  return (
    <div className="flex min-h-dvh max-md:flex-col">
      <Sidebar me={me.data} pages={closed ? [] : pagesOf(me.data)} />
      {closed ? <ClosedPortal me={me.data} /> : children}
    </div>
  );
}

function Sidebar({ me, pages }: { me: Me; pages: NavItem[] }) {
  const pathname = usePathname();
  return (
    <aside className="flex shrink-0 gap-4 bg-sidebar p-3 text-sidebar-foreground max-md:items-center md:sticky md:top-0 md:h-dvh md:w-48 md:flex-col md:py-5">
      <div className="px-2">
        <p className="font-semibold text-white">Golden Hour</p>
        <p className="text-sm">{me.bank ?? "All banks"}</p>
      </div>
      <nav className="flex flex-1 gap-0.5 overflow-x-auto md:flex-col" aria-label="Main">
        {pages.map(({ href, label }) => {
          const current = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              aria-current={current ? "page" : undefined}
              className={cn(
                "rounded-sm px-2 py-1.5 whitespace-nowrap outline-sidebar-ring hover:bg-sidebar-accent hover:text-white focus-visible:outline-2",
                current && "bg-sidebar-accent font-medium text-white",
              )}
            >
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-1 max-md:hidden">
        <p className="truncate px-2 text-sm" title={me.email}>
          {me.name}
        </p>
        <ThemeToggle />
        <SignOut />
      </div>
      <div className="md:hidden">
        <SignOut />
      </div>
    </aside>
  );
}

function SignOut() {
  const router = useRouter();
  const client = useQueryClient();
  async function signOut() {
    await api("/auth/logout", "POST");
    client.clear();
    router.replace("/login");
  }
  return (
    <Button variant="ghost" size="sm" className="w-full justify-start px-2 hover:bg-sidebar-accent hover:text-white" onClick={signOut}>
      Sign out
    </Button>
  );
}

function ClosedPortal({ me }: { me: Me }) {
  const waiting = me.bank_status === "PENDING";
  return (
    <main className="flex flex-1 items-center p-8 md:p-16">
      <div className="max-w-[60ch] border-l-4 border-moving-fill pl-6">
        <h1 className="text-2xl font-semibold">
          {waiting ? `${me.bank} is waiting for approval` : `The ${me.bank} portal is suspended`}
        </h1>
        <p className="mt-2 text-muted-foreground">
          {waiting
            ? "An admin has to approve your bank first. This page opens by itself when that happens, so you can leave it open."
            : "An admin has closed this portal. The service keeps handling your bank's cases. Ask the admin to open the portal again."}
        </p>
      </div>
    </main>
  );
}

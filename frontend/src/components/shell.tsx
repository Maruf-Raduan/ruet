"use client";

import { Activity, CircleDollarSign, FileText, FolderSearch, Landmark, LogOut, Megaphone, Snowflake, TriangleAlert, type LucideIcon } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { ErrorNote } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { useMe } from "@/lib/queries";
import type { Me } from "@/lib/types";
import { cn } from "@/lib/utils";

type NavItem = { href: string; label: string; icon: LucideIcon };

const ADMIN_PAGES: NavItem[] = [
  { href: "/banks", label: "Banks", icon: Landmark },
  { href: "/cases", label: "Cases", icon: FolderSearch },
  { href: "/freezes", label: "Freezes", icon: Snowflake },
  { href: "/activity", label: "Activity", icon: Activity },
  { href: "/failures", label: "Failures", icon: TriangleAlert },
  { href: "/costs", label: "LLM cost", icon: CircleDollarSign },
  { href: "/documents", label: "Documents", icon: FileText },
];

const OFFICER_PAGES: NavItem[] = [
  { href: "/cases", label: "Cases", icon: FolderSearch },
  { href: "/freezes", label: "Freezes", icon: Snowflake },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/notices", label: "Notices", icon: Megaphone },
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

  if (signedOut || (!me.data && !me.isError)) return null;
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
    <aside className="flex shrink-0 gap-6 border-sidebar-border bg-sidebar p-3 text-sidebar-foreground max-md:flex-wrap max-md:items-center max-md:justify-between max-md:gap-y-2 max-md:border-b md:sticky md:top-0 md:h-dvh md:w-56 md:flex-col md:border-r md:py-6">
      <div className="px-2">
        <p className="flex items-center gap-2 text-lg leading-tight font-bold tracking-tight whitespace-nowrap text-foreground">
          <span aria-hidden className="size-2.5 rounded-full bg-moving-fill" />
          Golden Hour
        </p>
        <p className="pl-[1.125rem] text-sm">{me.bank ?? "All banks"}</p>
      </div>
      <nav className="flex flex-1 gap-1 overflow-x-auto max-md:order-last max-md:basis-full md:flex-col" aria-label="Main">
        {pages.map(({ href, label, icon: Icon }) => {
          const current = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              aria-current={current ? "page" : undefined}
              className={cn(
                "flex items-center gap-2.5 rounded-md px-3 py-2 font-medium whitespace-nowrap outline-sidebar-ring hover:bg-sidebar-accent hover:text-foreground focus-visible:outline-2",
                current && "bg-sidebar-primary font-semibold text-sidebar-primary-foreground hover:bg-sidebar-primary hover:text-sidebar-primary-foreground",
              )}
            >
              <Icon aria-hidden className="size-[1.125rem] shrink-0 max-md:hidden" />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-1 border-t pt-3 max-md:hidden">
        <p className="truncate px-3 text-sm font-semibold text-foreground" title={me.email}>
          {me.name}
        </p>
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
    <Button variant="ghost" size="sm" className="w-full justify-start px-3" onClick={signOut}>
      <LogOut aria-hidden />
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

"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { pagesOf, Shell } from "@/components/shell";
import { useMe } from "@/lib/queries";

/** Sends everyone to their first page. The shell handles a missing sign-in or approval. */
export default function Home() {
  const router = useRouter();
  const { data: me } = useMe();
  const open = me && (me.role === "ADMIN" || me.bank_status === "APPROVED");

  useEffect(() => {
    if (open) router.replace(pagesOf(me)[0].href);
  }, [open, me, router]);

  return <Shell>{null}</Shell>;
}

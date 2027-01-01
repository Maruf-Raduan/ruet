"use client";

import { Ban, Check } from "lucide-react";
import { ConfirmButton } from "@/components/confirm";
import { Page, Panel, Tag, type Tone } from "@/components/page";
import { Empty, ErrorNote, QueryState } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatDayTime } from "@/lib/format";
import { useBanks, useChange } from "@/lib/queries";
import type { Bank, BankStatus } from "@/lib/types";

const STATUS: Record<BankStatus, { label: string; tone: Tone }> = {
  PENDING: { label: "Waiting for approval", tone: "moving" },
  APPROVED: { label: "Approved", tone: "good" },
  SUSPENDED: { label: "Suspended", tone: "lost" },
};

export default function BanksPage() {
  const banks = useBanks();
  return (
    <Page title="Banks" intro="Approval opens a bank's portal. The service handles every connected bank's cases either way.">
      <QueryState query={banks}>
        {(rows) => (rows.length ? <BankTable banks={rows} /> : <Empty title="No bank has registered yet" />)}
      </QueryState>
    </Page>
  );
}

function BankTable({ banks }: { banks: Bank[] }) {
  const change = useChange(
    ({ id, action }: { id: number; action: "approve" | "suspend" }) => api<void>(`/admin/banks/${id}/${action}`, "POST"),
    "banks",
  );
  return (
    <>
      {change.isError && <ErrorNote message={change.error.message} />}
      <Panel>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Bank</TableHead>
              <TableHead>Portal</TableHead>
              <TableHead>Officer</TableHead>
              <TableHead>Registered</TableHead>
              <TableHead className="text-right">Runs connected</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {banks.map((bank) => (
              <TableRow key={bank.id}>
                <TableCell className="text-base font-semibold">{bank.code}</TableCell>
                <TableCell>
                  <Tag tone={STATUS[bank.status].tone}>{STATUS[bank.status].label}</Tag>
                </TableCell>
                <TableCell>
                  {bank.officers.map((officer) => (
                    <p key={officer.email}>
                      {officer.name} <span className="text-muted-foreground">{officer.email}</span>
                    </p>
                  ))}
                </TableCell>
                <TableCell>{formatDayTime(bank.created_at)}</TableCell>
                <TableCell className="text-right">{bank.connected_runs}</TableCell>
                <TableCell className="text-right">
                  {bank.status === "APPROVED" ? (
                    <ConfirmButton
                      label="Suspend"
                      icon={<Ban aria-hidden />}
                      title={`Suspend the ${bank.code} portal?`}
                      description="Its officers lose access at once. The service keeps handling the bank's cases."
                      disabled={change.isPending}
                      onConfirm={() => change.mutate({ id: bank.id, action: "suspend" })}
                    />
                  ) : (
                    <Button size="sm" disabled={change.isPending} onClick={() => change.mutate({ id: bank.id, action: "approve" })}>
                      <Check aria-hidden />
                      Approve
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Panel>
    </>
  );
}

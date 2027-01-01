"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { ConfirmButton } from "@/components/confirm";
import { Page, Panel } from "@/components/page";
import { Empty, ErrorNote, QueryState } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { formatDayTime } from "@/lib/format";
import { useChange, useNotices } from "@/lib/queries";
import type { Notice } from "@/lib/types";

export default function NoticesPage() {
  const notices = useNotices();
  const [editing, setEditing] = useState<Notice | "new" | null>(null);
  const remove = useChange((id: number) => api<void>(`/notices/${id}`, "DELETE"), "notices");

  return (
    <Page
      title="Notices"
      intro="The service uses your notices to answer customers' questions. A notice can never allow a freeze."
      actions={<Button onClick={() => setEditing("new")}>
          <Plus aria-hidden />
          Add notice
        </Button>}
    >
      {remove.isError && <ErrorNote message={remove.error.message} />}
      <QueryState query={notices}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty title="No notices yet">
              Add what customers often ask about, such as changed opening hours or a service that is down tonight.
            </Empty>
          ) : (
            <Panel className="divide-y">
              {rows.map((notice) => (
                <article key={notice.id} className="flex items-start justify-between gap-6 px-5 py-4">
                  <div className="min-w-0">
                    <h2 className="font-semibold">{notice.title}</h2>
                    <p className="max-w-[75ch] whitespace-pre-wrap">{notice.body}</p>
                    <p className="mt-1 text-sm text-muted-foreground">Last changed {formatDayTime(notice.updated_at)}</p>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <Button variant="outline" size="sm" onClick={() => setEditing(notice)}>
                      <Pencil aria-hidden />
                      Replace
                    </Button>
                    <ConfirmButton
                      label="Remove"
                      icon={<Trash2 aria-hidden />}
                      title={`Remove "${notice.title}"?`}
                      description="The service stops using it in new answers."
                      disabled={remove.isPending}
                      onConfirm={() => remove.mutate(notice.id)}
                    />
                  </div>
                </article>
              ))}
            </Panel>
          )
        }
      </QueryState>
      {editing && <NoticeDialog notice={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </Page>
  );
}

function NoticeDialog({ notice, onClose }: { notice: Notice | null; onClose: () => void }) {
  const save = useChange(
    (fields: unknown) => (notice ? api(`/notices/${notice.id}`, "PUT", fields) : api("/notices", "POST", fields)),
    "notices",
  );

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(Object.fromEntries(new FormData(event.currentTarget)), { onSuccess: onClose });
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-xl">
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>{notice ? "Replace notice" : "Add notice"}</DialogTitle>
            <DialogDescription>Write it the way a customer should understand it.</DialogDescription>
          </DialogHeader>
          {save.isError && <ErrorNote message={save.error.message} />}
          <div className="space-y-1.5">
            <Label htmlFor="title">Title</Label>
            <Input id="title" name="title" required maxLength={200} defaultValue={notice?.title} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="body">Text</Label>
            <Textarea id="body" name="body" required maxLength={5000} rows={6} defaultValue={notice?.body} />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {notice ? "Replace notice" : "Add notice"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

"use client";

import { useState } from "react";
import { useAct } from "@/components/act";
import { Button, Dialog, Field, Textarea } from "@/components/ui";
import type { TransactionDetail } from "@/lib/types";

type Look = "primary" | "quiet" | "danger";
const ACTIONS: Record<string, { label: string; path: string; look: Look; done: string; ask?: string; body?: object }> = {
  sign: { label: "Record signature", path: "sign", look: "primary", done: "Signature recorded" },
  submit: { label: "Submit", path: "submit", look: "primary", done: "Submitted" },
  approve: { label: "Approve", path: "decision", look: "primary", done: "Approval recorded", body: { approve: true } },
  reject: { label: "Reject", path: "decision", look: "danger", done: "Rejection recorded", ask: "Why are you rejecting it?", body: { approve: false } },
  instruct: { label: "Release instruction", path: "instruct", look: "primary", done: "Simulated instruction released" },
  accept_partial: { label: "Accept partial amount", path: "accept-partial", look: "primary", done: "Recorded" },
  retry: { label: "Retry failed step", path: "retry", look: "primary", done: "Retry started", ask: "What was fixed?" },
  re_evaluate: { label: "Check eligibility again", path: "re-evaluate", look: "primary", done: "New evaluation started", ask: "What changed since the last evaluation?" },
  close: { label: "Close as rejected", path: "close", look: "danger", done: "Closed", ask: "Why close it?" },
  abandon: { label: "Abandon and undo", path: "abandon", look: "danger", done: "Undo started", ask: "Why abandon it?" },
  cancel: { label: "Cancel subscription", path: "cancel", look: "quiet", done: "Cancellation recorded", ask: "Why cancel it?" },
};

export function TransactionActions({ row }: { row: TransactionDetail }) {
  const act = useAct();
  const [asking, setAsking] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(name: string, extra: object = {}) {
    const a = ACTIONS[name]!;
    setBusy(true);
    await act(`/transactions/${row.id}/${a.path}`, { body: { ...a.body, ...extra }, done: a.done });
    setBusy(false);
    setAsking(null);
    setReason("");
  }

  const current = asking ? ACTIONS[asking] : null;
  return (
    <>
      {row.actions.filter((name) => ACTIONS[name]).map((name) => {
        const a = ACTIONS[name]!;
        return <Button key={name} look={a.look} disabled={busy} onClick={() => (a.ask ? setAsking(name) : run(name))}>{a.label}</Button>;
      })}
      {current && (
        <Dialog open onOpenChange={() => setAsking(null)} title={current.label} description={`${row.reference}, ${row.investor_name}`}>
          <form onSubmit={(e) => { e.preventDefault(); void run(asking!, { reason }); }} className="space-y-4">
            <Field label={current.ask!} hint="Your answer is kept in the audit trail.">
              <Textarea autoFocus required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <Button type="submit" look={current.look === "quiet" ? "primary" : current.look} className="w-full" disabled={busy}>{current.label}</Button>
          </form>
        </Dialog>
      )}
    </>
  );
}

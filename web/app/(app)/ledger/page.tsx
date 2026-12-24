"use client";

import { CheckCircle2, Search, XCircle } from "lucide-react";
import { useState } from "react";
import { useAct } from "@/components/act";
import { JournalEntry } from "@/components/journals";
import { Button, Card, Cell, Dialog, Empty, Field, Input, Loading, PageHead, Problem, Row, StateTag, Table, TabList, TabPanel, Tabs, Textarea } from "@/components/ui";
import { useApi } from "@/lib/api";
import { exactMoney, moment, words } from "@/lib/format";
import type { Adjustment, Journal, Me, TrialBalance } from "@/lib/types";

export default function Ledger() {
  const { data: me } = useApi<Me>("/me");
  const { data: trial, error } = useApi<TrialBalance>("/ledger/trial-balance", { refreshInterval: 5000 });
  const { data: requests } = useApi<Adjustment[]>("/ledger/adjustments", { refreshInterval: 5000 });
  const [reference, setReference] = useState("");
  const [purpose, setPurpose] = useState("");
  const query = new URLSearchParams({ limit: "60", ...(reference && { reference }), ...(purpose && { purpose }) });
  const { data: journals } = useApi<Journal[]>(`/ledger/journals?${query}`, { refreshInterval: 5000 });
  const [reversing, setReversing] = useState<Journal | null>(null);
  const [reason, setReason] = useState("");
  const act = useAct();
  const controller = me?.roles.includes("finance_controller");
  const mayRequest = me?.roles.some((r) => r === "finance_controller" || r === "operations_manager");
  if (error) return <Problem error={error} />;
  if (!trial) return <Loading rows={8} />;
  const reversals = journals?.filter((j) => j.reverses || j.reversed_by) ?? [];

  return (
    <>
      <PageHead title="Ledger" note="Posted journals are never edited or deleted. A mistake is corrected with a new journal that reverses it." />
      <Card className="mb-5 grid items-center gap-6 px-6 py-5 md:grid-cols-[1fr_auto_1fr_1.4fr]">
        <div className="md:text-right"><p className="text-sm text-muted">Debits</p><p className="text-2xl font-semibold tracking-tight">{exactMoney(trial.debits)}</p></div>
        <div aria-hidden className="hidden text-3xl text-accent md:block">{trial.balanced ? "=" : "≠"}</div>
        <div><p className="text-sm text-muted">Credits</p><p className="text-2xl font-semibold tracking-tight">{exactMoney(trial.credits)}</p></div>
        <ul className="space-y-1 text-sm">
          {[[trial.balanced, "Debits equal credits"], [trial.matches_journals, "Balances match the sum of every journal line"]].map(([ok, text]) => (
            <li key={String(text)} className="flex items-center gap-2">{ok ? <CheckCircle2 className="size-4 text-good" aria-label="Passed" /> : <XCircle className="size-4 text-bad" aria-label="Failed" />}{text}</li>
          ))}
        </ul>
      </Card>
      <Tabs defaultValue="journals">
        <Card>
          <TabList tabs={[{ value: "journals", label: "Journals" }, { value: "trial", label: "Trial balance", count: trial.rows.length }, { value: "corrections", label: "Corrections", count: requests?.length }]} />
          <TabPanel value="journals">
            <div className="flex flex-wrap gap-3 border-b border-line p-4">
              <label className="relative w-full max-w-xs">
                <span className="sr-only">Transaction reference</span>
                <Search className="absolute top-3 left-3 size-4 text-faint" aria-hidden />
                <Input className="pl-9" placeholder="Transaction, such as SUB-10050" value={reference} onChange={(e) => setReference(e.target.value.trim())} />
              </label>
              <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Purpose">
                {["", "RESERVE", "INSTRUCT", "SETTLE_CASH", "RECORD_INTEREST", "DEPOSIT"].map((p) => (
                  <Button key={p} size="sm" look={p === purpose ? "quiet" : "ghost"} aria-pressed={p === purpose} onClick={() => setPurpose(p)}>{p ? words(p) : "All"}</Button>
                ))}
              </div>
            </div>
            {!journals ? <Loading /> : journals.length === 0 ? <Empty title="No journals match">Check the reference or choose another purpose.</Empty> : journals.map((j) => (
              <JournalEntry key={j.id} journal={j}>
                {mayRequest && !j.reversed_by && !j.reverses && <Button look="ghost" size="sm" className="mt-1 -ml-3" onClick={() => setReversing(j)}>Request a reversal</Button>}
              </JournalEntry>
            ))}
          </TabPanel>
          <TabPanel value="trial">
            <Table label="Trial balance" head={["Account", "Name", "Category", "Belongs to", { label: "Debit", right: true }, { label: "Credit", right: true }]}>
              {trial.rows.filter((r) => Number(r.debit) || Number(r.credit)).map((r) => (
                <Row key={r.code}>
                  <Cell className="num font-medium">{r.code}</Cell><Cell>{r.name}</Cell><Cell className="text-muted">{words(r.category)}</Cell><Cell className="num text-muted">{r.owner}</Cell>
                  <Cell right>{Number(r.debit) ? exactMoney(r.debit) : ""}</Cell><Cell right>{Number(r.credit) ? exactMoney(r.credit) : ""}</Cell>
                </Row>
              ))}
              <tr className="border-t-4 border-double border-line-strong font-semibold"><Cell colSpan={4}>Total</Cell><Cell right>{exactMoney(trial.debits)}</Cell><Cell right>{exactMoney(trial.credits)}</Cell></tr>
            </Table>
          </TabPanel>
          <TabPanel value="corrections">
            {reversals.length > 0 && <div>{reversals.map((j) => <JournalEntry key={j.id} journal={j} />)}</div>}
            {!requests?.length ? <Empty title="No corrections requested">Request a reversal from any journal. A different person must approve it.</Empty> : (
              <Table label="Correction requests" head={["Requested", "Reason", "By", "Status", ""]}>
                {requests.map((r) => (
                  <Row key={r.id}>
                    <Cell className="whitespace-nowrap text-muted">{moment(r.requested_at)}</Cell><Cell>{r.reason}</Cell><Cell>{r.requested_by}</Cell><Cell><StateTag state={r.status} /></Cell>
                    <Cell right>{controller && r.status === "PENDING" && r.requested_by !== me?.id && (
                      <span className="flex justify-end gap-2">
                        <Button size="sm" onClick={() => act(`/ledger/adjustments/${r.id}/decision`, { body: { approve: true }, done: "Correction approved" })}>Approve</Button>
                        <Button size="sm" look="danger" onClick={() => act(`/ledger/adjustments/${r.id}/decision`, { body: { approve: false }, done: "Correction refused" })}>Refuse</Button>
                      </span>)}</Cell>
                  </Row>
                ))}
              </Table>
            )}
          </TabPanel>
        </Card>
      </Tabs>
      {reversing && (
        <Dialog open onOpenChange={() => setReversing(null)} title={`Reverse journal ${reversing.number}`} description="A finance controller who did not ask for it must approve. The original stays on record.">
          <form className="space-y-4" onSubmit={async (e) => {
            e.preventDefault();
            if (await act("/ledger/adjustments", { body: { journal_id: reversing.id, reason }, done: "Reversal requested" })) { setReversing(null); setReason(""); }
          }}>
            <Field label="Why is it wrong?"><Textarea autoFocus required minLength={5} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
            <Button type="submit" className="w-full">Request the reversal</Button>
          </form>
        </Dialog>
      )}
    </>
  );
}

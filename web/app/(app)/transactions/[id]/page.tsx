"use client";

import { CheckCircle2, Link2, MessageSquareText, ShieldCheck, ShieldX, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { TransactionActions } from "@/components/actions";
import { JournalEntry } from "@/components/journals";
import { TransactionLine } from "@/components/line";
import { Button, Card, CardHead, Cell, Empty, Facts, Loading, PageHead, Problem, Row, StateTag, Table, TabList, TabPanel, Tabs, Tag } from "@/components/ui";
import { useApi } from "@/lib/api";
import { ROLE_NAMES } from "@/lib/domain";
import { exactMoney, moment, money, words } from "@/lib/format";
import type { AuditTrail, Me, TransactionDetail } from "@/lib/types";

const AUDIT_ROLES = ["auditor", "compliance_officer", "finance_controller", "operations_manager"];

export default function TransactionPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useApi<Me>("/me");
  const { data: t, error } = useApi<TransactionDetail>(`/transactions/${id}`, { refreshInterval: 2000 });
  const mayAudit = !!me?.roles.some((r) => AUDIT_ROLES.includes(r));
  if (error) return <Problem error={error} />;
  if (!t || !me) return <Loading rows={8} />;
  const staff = !me.roles.includes("investor");
  const repeats = t.messages.reduce((n, m) => n + m.handled_by.reduce((a, h) => a + h.duplicates_ignored, 0), 0);

  return (
    <>
      <PageHead title={`${t.investor_name}, ${t.fund_name}`} note={<span className="num">{t.reference}, account {t.investor_account}</span>}>
        {staff && !me.roles.includes("system_administrator") && (
          <Button asChild look="quiet"><Link href={`/assistant?ask=${encodeURIComponent(`Why is ${t.reference} in this state, and what should happen next?`)}`}><MessageSquareText className="size-4" /> Ask the assistant</Link></Button>
        )}
        <TransactionActions row={t} />
      </PageHead>

      <Card className="mb-5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 pt-4">
          <StateTag state={t.state} />
          {t.status_reason && <p className="text-sm">{t.status_reason}</p>}
          {t.undo_status === "PENDING" && <Tag tone="warn">Undo in progress</Tag>}
          {t.deadline_at && staff && <p className="text-sm text-muted sm:ml-auto">{words(t.deadline_action ?? "Next check")} at {moment(t.deadline_at)}</p>}
        </div>
        <TransactionLine state={t.state} origin={t.origin_state} timeline={t.timeline} />
        <div className="border-t border-line pt-5">
          <Facts items={[
            ["Commitment", exactMoney(t.commitment)],
            ["First capital call", exactMoney(t.amount_due)],
            ["Settled cash", t.settled_amount ? exactMoney(t.settled_amount) : "Not yet"],
            ["Sponsor reference", t.settlement?.sponsor_reference ?? "Not yet"],
            ["Asset class", words(t.asset_class)],
          ]} />
        </div>
      </Card>

      <Tabs defaultValue="checks">
        <Card>
          <TabList tabs={[
            { value: "checks", label: "Checks and approvals" },
            { value: "timeline", label: "Timeline", count: t.timeline.length },
            ...(staff ? [
              { value: "ledger", label: "Ledger", count: t.journals.length },
              { value: "messages", label: "Messages", count: t.messages.length },
            ] : []),
            ...(t.breaks.length ? [{ value: "breaks", label: "Breaks", count: t.breaks.length }] : []),
            ...(mayAudit ? [{ value: "audit", label: "Audit" }] : []),
          ]} />

          <TabPanel value="checks" className="grid lg:grid-cols-2 lg:divide-x lg:divide-line">
            <div>
              <CardHead title="Eligibility" note={t.eligibility ? `Decided by rule set ${t.eligibility.rule_set}, ${moment(t.eligibility.decided_at)}` : undefined}>
                {t.eligibility && <Tag tone={t.eligibility.approved ? "good" : "bad"}>{t.eligibility.approved ? "Eligible" : "Not eligible"}</Tag>}
              </CardHead>
              {!t.eligibility ? <Empty title="Not evaluated yet">The rules run after submission.</Empty> : (
                <ul className="px-5 pb-5">
                  {[...t.eligibility.results].sort((a, b) => Number(a.passed) - Number(b.passed)).map((r) => (
                    <li key={r.rule} className="flex gap-3 border-t border-line py-2.5 text-sm first:border-0">
                      {r.passed ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-good" aria-label="Passed" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-bad" aria-label="Failed" />}
                      <span><span className="font-medium">{r.title}</span><span className="block text-muted">{r.explanation}</span></span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="divide-y divide-line max-lg:border-t max-lg:border-line">
              <div>
                <CardHead title="Funding">{t.funding && <StateTag state={t.funding.status} />}</CardHead>
                <Facts items={t.funding ? [["Reserved amount", exactMoney(t.funding.amount)], ["Attempts", t.funding.attempts], ...(t.funding.reason ? [["Reason", t.funding.reason] as [string, string]] : [])] : [["Status", "Cash is reserved after eligibility passes"]]} />
              </div>
              <div>
                <CardHead title="Approvals">{t.approval && <StateTag state={t.approval.status} tone={t.approval.status === "APPROVED" ? "good" : undefined} />}</CardHead>
                {!t.approval ? <Facts items={[["Status", "Requested after cash is reserved"]]} /> : (
                  <ul className="space-y-3 px-5 pb-5 text-sm">
                    {t.approval.decisions?.map((d) => (
                      <li key={d.role + d.at} className="flex gap-3">
                        {d.approved ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-good" aria-label="Approved" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-bad" aria-label="Rejected" />}
                        <span><span className="font-medium">{d.decided_by_name}</span> as {ROLE_NAMES[d.role].toLowerCase()}, {moment(d.at)}
                          {d.on_behalf_of && <span className="block text-muted">Delegated by {d.on_behalf_of}</span>}
                          {d.reason && <span className="block text-muted">{d.reason}</span>}</span>
                      </li>
                    ))}
                    {t.approval.waiting_for?.map((r) => (
                      <li key={r} className="flex gap-3 text-muted"><span className="mt-1 size-3.5 shrink-0 rounded-full border-2 border-line-strong" aria-hidden />Waiting for a {ROLE_NAMES[r].toLowerCase()}</li>
                    ))}
                    {!staff && <li className="text-muted">{t.approval.status === "OPEN" ? "The team is reviewing your subscription." : "The review is finished."}</li>}
                  </ul>
                )}
              </div>
              <div>
                <CardHead title="Settlement" note="Simulated sponsor">{t.settlement && <StateTag state={t.settlement.status} />}</CardHead>
                <Facts items={t.settlement ? [
                  ["Instructed", exactMoney(t.settlement.amount)],
                  ["Confirmed", t.settlement.confirmed_amount ? exactMoney(t.settlement.confirmed_amount) : "Waiting"],
                  ["Sent", moment(t.settlement.sent_at)],
                  ["Confirmations received", t.settlement.confirmations_received],
                ] : [["Status", "Starts when a settlement officer releases it"]]} />
              </div>
            </div>
          </TabPanel>

          <TabPanel value="timeline">
            <ol className="px-5 py-4">
              {[...t.timeline].reverse().map((c, i) => (
                <li key={i} className="relative flex gap-4 pb-5 last:pb-0">
                  {i < t.timeline.length - 1 && <span aria-hidden className="absolute top-4 left-[5px] h-full w-0.5 bg-line" />}
                  <span aria-hidden className={`relative mt-1.5 size-3 shrink-0 rounded-full ${c.to_state === "EXCEPTION" ? "bg-bad" : "bg-accent"}`} />
                  <div className="text-sm">
                    <p><span className="font-semibold">{words(c.to_state)}</span> <span className="text-muted">{moment(c.at)}</span></p>
                    <p className="text-muted">{c.actor_name}{c.reason && `. ${c.reason}`}</p>
                  </div>
                </li>
              ))}
            </ol>
          </TabPanel>

          <TabPanel value="ledger">
            {t.journals.length === 0 ? <Empty title="Nothing is posted">Journals appear once cash is reserved.</Empty> : t.journals.map((j) => <JournalEntry key={j.id} journal={j} />)}
          </TabPanel>

          <TabPanel value="messages">
            <p className="px-5 pt-4 text-sm text-muted">
              Every message that moved this transaction. {repeats > 0 ? <span className="font-semibold text-ink">{repeats} repeated {repeats === 1 ? "delivery was" : "deliveries were"} recognised and ignored.</span> : "No repeats so far."}
            </p>
            <Table label="Messages" head={["Message", "Created", "Handled by", { label: "Repeats ignored", right: true }]}>
              {t.messages.map((m) => {
                const ignored = m.handled_by.reduce((n, h) => n + h.duplicates_ignored, 0);
                return (
                  <Row key={m.event_id}>
                    <Cell><span className="font-medium">{m.event_type}</span> <span className="text-muted">{m.kind}</span><span className="num block text-[0.8125rem] text-faint">{m.event_id}</span></Cell>
                    <Cell className="whitespace-nowrap text-muted">{moment(m.created_at)}</Cell>
                    <Cell>{m.handled_by.map((h) => words(h.consumer)).join(", ") || <span className="text-muted">No one needed it</span>}</Cell>
                    <Cell right>{ignored > 0 ? <Tag tone="warn">{ignored}</Tag> : 0}</Cell>
                  </Row>
                );
              })}
            </Table>
          </TabPanel>

          <TabPanel value="breaks">
            <Table label="Breaks" head={["Break", "Problem", { label: "Difference", right: true }, "Status"]}>
              {t.breaks.map((b) => (
                <Row key={b.id}>
                  <Cell><Link href={`/reconciliation?break=${b.id}`} className="num font-semibold text-accent hover:underline">{b.number}</Link></Cell>
                  <Cell>{b.detail}{b.note && <span className="block text-muted">{b.note}</span>}</Cell>
                  <Cell right>{money(b.difference)}</Cell>
                  <Cell><StateTag state={b.status} /></Cell>
                </Row>
              ))}
            </Table>
          </TabPanel>
          {mayAudit && <TabPanel value="audit"><Audit id={id} /></TabPanel>}
        </Card>
      </Tabs>
    </>
  );
}

function Audit({ id }: { id: string }) {
  const { data, error } = useApi<AuditTrail>(`/transactions/${id}/audit`);
  if (error) return <Problem error={error} />;
  if (!data) return <Loading />;
  return (
    <>
      <p className="flex items-center gap-2 px-5 py-4 text-sm">
        {data.intact ? <ShieldCheck className="size-4 text-good" /> : <ShieldX className="size-4 text-bad" />}
        {data.intact ? "Each record carries the hash of the one before it, and the whole chain was checked just now." : "The chain is broken. A record was changed or removed."}
      </p>
      <Table label="Audit records" head={["Time", "Who", "Action", "Detail", "Hash"]}>
        {data.records.map((r) => (
          <Row key={r.seq}>
            <Cell className="whitespace-nowrap text-muted">{moment(r.at)}</Cell>
            <Cell>{r.actor}<span className="block text-muted">{r.role && words(r.role)}</span></Cell>
            <Cell className="whitespace-nowrap">{r.action}</Cell>
            <Cell className="max-w-[28rem] text-muted">{Object.entries(r.detail).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${words(k)}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join("; ")}</Cell>
            <Cell><span className="num flex items-center gap-1 text-faint" title={r.hash}><Link2 className="size-3.5" aria-hidden />{r.hash.slice(0, 10)}</span></Cell>
          </Row>
        ))}
      </Table>
    </>
  );
}

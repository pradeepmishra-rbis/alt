"use client";

import { ArrowUpRight, Info } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { AssetClassBars, WeeklyChart } from "@/components/charts";
import { DeskLine } from "@/components/line";
import { Card, CardHead, Cell, Empty, Loading, PageHead, Problem, Row, StateTag, Table } from "@/components/ui";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, compactMoney, count, day, money, percent } from "@/lib/format";
import type { Dashboard } from "@/lib/types";

function Figure({ label, value, note, href, title, loud }: {
  label: string; value: ReactNode; note?: string; href?: string; title?: string; loud?: boolean;
}) {
  const body = (
    <>
      <span className="flex items-center gap-1 text-sm text-muted">
        {label}
        {title && <span title={title}><Info className="size-3.5" aria-label={title} /></span>}
        {href && <ArrowUpRight className="ml-auto size-3.5 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />}
      </span>
      <span className={cn("mt-0.5 block text-2xl font-semibold tracking-tight", loud && "text-bad")}>{value}</span>
      {note && <span className="block text-sm text-muted">{note}</span>}
    </>
  );
  const box = "group block bg-surface px-5 py-4";
  return href ? <Link href={href} className={cn(box, "hover:bg-raised")}>{body}</Link> : <div className={box}>{body}</div>;
}

export default function DashboardPage() {
  const { data, error } = useApi<Dashboard>("/dashboard", { refreshInterval: 5000 });
  if (error) return <Problem error={error} />;
  if (!data) return <Loading rows={8} />;
  const k = data.kpis;
  return (
    <>
      <PageHead title="Where every subscription stands" note={`As of ${day(data.as_of)}. Updates every few seconds.`} />
      <Card className="mb-5 overflow-hidden"><DeskLine states={data.by_state} /></Card>
      <div className="mb-5 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-card md:grid-cols-3 xl:grid-cols-5">
        <Figure label="Subscribed" value={compactMoney(k.submitted_volume)} note={`${count(k.submitted_count)} subscriptions`} href="/transactions" />
        <Figure label="Settled" value={compactMoney(k.settled_volume)} note={`${compactMoney(k.settled_cash)} cash called`} href="/transactions?state=RECONCILED&state=SETTLED" />
        <Figure label="Straight-through" value={percent(k.stp_rate, 1)} note="No manual repair" title={data.definitions.stp_rate} />
        <Figure label="Submission to settlement" value={k.average_hours === null ? "–" : `${k.average_hours} h`} note="Average" title={data.definitions.average_hours} />
        <Figure label="Reconciliation breaks" value={count(k.open_breaks)} note="Open now" href="/reconciliation" loud={k.open_breaks > 0} />
        <Figure label="Awaiting approval" value={count(k.awaiting_approval)} href="/transactions?state=APPROVAL_PENDING" />
        <Figure label="Funding pending" value={count(k.funding_pending)} note="Including short cash" href="/transactions?state=FUNDING_PENDING&state=EXCEPTION" />
        <Figure label="Settlement pending" value={count(k.settlement_pending)} note="Approved or sent" href="/transactions?state=APPROVED&state=SETTLEMENT_PENDING" />
        <Figure label="Exceptions" value={count(k.exceptions)} note="Need repair" href="/transactions?state=EXCEPTION" loud={k.exceptions > 0} />
        <Figure label="Settled count" value={count(k.settled_count)} note="Since launch" />
      </div>
      <div className="mb-5 grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card><CardHead title="Commitments by week" note="Last twelve weeks, by submission and settlement date" /><WeeklyChart data={data.weekly} /></Card>
        <Card><CardHead title="Settled by asset class" note="Commitment value" /><AssetClassBars data={data.by_asset_class} /></Card>
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardHead title="Waiting for someone" note="Oldest first" />
          {data.attention.length === 0 ? <Empty title="Nothing is waiting">New work appears here as it arrives.</Empty> : (
            <Table label="Waiting" head={["Subscription", "Investor", { label: "Commitment", right: true }, "State", "Since"]}>
              {data.attention.map((t) => (
                <Row key={t.id}>
                  <Cell><Link href={`/transactions/${t.id}`} className="num font-semibold text-accent hover:underline">{t.reference}</Link></Cell>
                  <Cell>{t.investor_name}<span className="block text-muted">{t.fund_name}</span></Cell>
                  <Cell right>{money(t.commitment)}</Cell>
                  <Cell><StateTag state={t.state} /></Cell>
                  <Cell className="whitespace-nowrap text-muted">{ago(t.updated_at)}</Cell>
                </Row>
              ))}
            </Table>
          )}
        </Card>
        <Card>
          <CardHead title="Recent alerts" />
          {data.alerts.length === 0 ? <Empty title="No alerts" /> : (
            <ul className="divide-y divide-line border-t border-line">
              {data.alerts.map((a) => (
                <li key={a.id} className="flex gap-3 px-5 py-3 text-sm">
                  <span aria-hidden className={cn("mt-1.5 size-2 shrink-0 rounded-full", a.severity === "high" ? "bg-bad" : "bg-warn")} />
                  <span className="min-w-0">
                    {a.transaction_id ? <Link href={`/transactions/${a.transaction_id}`} className="hover:underline">{a.message}</Link> : a.message}
                    <span className="block text-muted"><span className="sr-only">{a.severity} severity, </span>{ago(a.raised_at)}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

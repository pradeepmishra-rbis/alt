"use client";

import Link from "next/link";
import { useState } from "react";
import { PositionTable } from "@/components/positions";
import { AssetClassBars } from "@/components/charts";
import { SubscribeDialog } from "@/components/subscribe";
import { Button, Card, CardHead, Empty, Loading, PageHead, Problem, StateTag } from "@/components/ui";
import { useApi } from "@/lib/api";
import { day, exactMoney, money } from "@/lib/format";
import type { Investor, Position, Transaction } from "@/lib/types";

export default function Portfolio() {
  const { data: positions, error } = useApi<Position[]>("/positions", { refreshInterval: 5000 });
  const { data: people } = useApi<Investor[]>("/investors", { refreshInterval: 5000 });
  const { data: orders } = useApi<{ items: Transaction[] }>("/transactions?limit=6", { refreshInterval: 5000 });
  const [buying, setBuying] = useState(false);
  if (error) return <Problem error={error} />;
  const me = people?.[0];
  if (!positions || !me) return <Loading rows={8} />;
  const value = positions.reduce((n, p) => n + Number(p.current_value), 0);
  const unfunded = positions.reduce((n, p) => n + Number(p.unfunded), 0);
  const classes = Object.entries(Object.groupBy(positions, (p) => p.asset_class)).map(([asset_class, rows]) => ({
    asset_class, value: String(rows!.reduce((n, p) => n + Number(p.current_value), 0)),
  }));
  return (
    <>
      <PageHead title={me.legal_name} note={`Account ${me.accounts[0]?.number}. Simulated balances.`}>
        <Button onClick={() => setBuying(true)}>New subscription</Button>
      </PageHead>
      <Card className="mb-5 grid gap-6 p-6 sm:grid-cols-[2fr_1fr_1fr_1fr]">
        {[["Private investments", value], ["Cash available", me.cash?.available], ["Cash reserved", me.cash?.reserved], ["Still to be called", unfunded]].map(([k, v], i) => (
          <div key={String(k)}><p className="text-sm text-muted">{k}</p><p className={i === 0 ? "text-4xl font-semibold tracking-tight" : "text-xl font-semibold"}>{exactMoney(v ?? 0)}</p></div>
        ))}
      </Card>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardHead title="Positions" />
          {positions.length === 0 ? <Empty title="No private investments yet">They appear here once a subscription settles. <Link href="/products" className="text-accent underline">See the funds</Link></Empty> : <PositionTable rows={positions} />}
        </Card>
        <div className="space-y-5">
          {classes.length > 0 && <Card><CardHead title="By asset class" /><AssetClassBars data={classes} /></Card>}
          <Card>
            <CardHead title="Your subscriptions" />
            {orders?.items.length ? (
              <ul className="divide-y divide-line border-t border-line text-sm">
                {orders.items.map((t) => (
                  <li key={t.id}><Link href={`/transactions/${t.id}`} className="flex items-start justify-between gap-3 px-5 py-3 hover:bg-raised">
                    <span><span className="font-medium">{t.fund_name}</span><span className="num block text-muted">{money(t.commitment)}, {day(t.created_at)}</span></span><StateTag state={t.state} />
                  </Link></li>
                ))}
              </ul>
            ) : <Empty title="None yet" />}
          </Card>
        </div>
      </div>
      {buying && <SubscribeDialog onClose={() => setBuying(false)} />}
    </>
  );
}

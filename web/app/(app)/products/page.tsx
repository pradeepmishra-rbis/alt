"use client";

import { useState } from "react";
import { NavLine } from "@/components/charts";
import { SubscribeDialog } from "@/components/subscribe";
import { Button, Card, Loading, PageHead, Problem, Select, Tag } from "@/components/ui";
import { useApi } from "@/lib/api";
import { ASSET_CLASSES } from "@/lib/domain";
import { day, decimal, money, percent, words } from "@/lib/format";
import type { Fund, Me } from "@/lib/types";

export default function Products() {
  const { data: funds, error } = useApi<Fund[]>("/funds");
  const { data: me } = useApi<Me>("/me");
  const [kind, setKind] = useState("");
  const [buying, setBuying] = useState<string | null>(null);
  const mayBuy = me?.roles.some((r) => r === "investor" || r === "operations_analyst");
  if (error) return <Problem error={error} />;
  if (!funds) return <Loading rows={8} />;
  return (
    <>
      <PageHead title="Products" note="Synthetic funds from simulated sponsors. Net asset values change monthly.">
        <Select aria-label="Asset class" value={kind} onChange={(e) => setKind(e.target.value)} className="w-52">
          <option value="">All asset classes</option>
          {Object.entries(ASSET_CLASSES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
      </PageHead>
      <div className="grid grid-cols-1 gap-5 md:grid-cols-2 2xl:grid-cols-3">
        {funds.filter((f) => !kind || f.asset_class === kind).map((f) => {
          const first = Number(f.nav_history[0]?.nav ?? f.nav_per_unit);
          const change = Number(f.nav_per_unit) / first - 1;
          return (
            <Card key={f.code} className="flex flex-col p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="font-display text-xl leading-snug font-medium">{f.name}</h2>
                  <p className="text-sm text-muted">{f.sponsor_name}, {words(f.asset_class).toLowerCase()}</p>
                </div>
                <Tag tone={f.window_open ? "good" : "neutral"}>{f.window_open ? "Open" : "Closed"}</Tag>
              </div>
              <p className="mt-3 text-sm">{f.summary}</p>
              <div className="mt-4 grid grid-cols-[auto_1fr] items-end gap-4">
                <div>
                  <p className="text-sm text-muted">NAV per unit</p>
                  <p className="text-2xl font-semibold tracking-tight">${decimal(f.nav_per_unit)}</p>
                  <p className="num text-sm text-muted">{change >= 0 ? "Up" : "Down"} {percent(Math.abs(change), 1)} since {day(f.nav_history[0]?.date)}</p>
                </div>
                <NavLine fund={f} />
              </div>
              <dl className="mt-4 mb-5 grid grid-cols-2 gap-x-4 gap-y-2.5 border-t border-line pt-4 text-sm">
                {[
                  ["Minimum", money(f.minimum_investment)],
                  ["First capital call", percent(f.initial_call_pct)],
                  ["Window", `${day(f.window_opens)} to ${day(f.window_closes)}`],
                  ["Lock-up", `${f.lockup_months} months`],
                  ["Redemptions", f.liquidity],
                  ["Who may invest", f.requires_qualified_purchaser ? "Qualified purchasers" : "Accredited investors"],
                ].map(([k, v]) => <div key={k}><dt className="text-muted">{k}</dt><dd className="num font-medium">{v}</dd></div>)}
              </dl>
              {mayBuy && <Button look="quiet" className="mt-auto" disabled={!f.window_open} onClick={() => setBuying(f.code)}>{f.window_open ? "Start a subscription" : "Window closed"}</Button>}
            </Card>
          );
        })}
      </div>
      {buying && <SubscribeDialog fundCode={buying} onClose={() => setBuying(null)} />}
    </>
  );
}

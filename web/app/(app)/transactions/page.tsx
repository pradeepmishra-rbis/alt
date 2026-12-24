"use client";

import { ChevronLeft, ChevronRight, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { SubscribeDialog } from "@/components/subscribe";
import { Button, Card, Cell, Empty, Input, Loading, PageHead, Problem, Row, Select, StateTag, Table } from "@/components/ui";
import { useApi } from "@/lib/api";
import { ALL_STATES } from "@/lib/domain";
import { count, day, money, words } from "@/lib/format";
import type { Fund, Me, Transaction } from "@/lib/types";

const SIZE = 25;

function Transactions() {
  const params = useSearchParams();
  const router = useRouter();
  const [adding, setAdding] = useState(false);
  const { data: me } = useApi<Me>("/me");
  const { data: funds } = useApi<Fund[]>("/funds");
  const states = params.getAll("state");
  const offset = Number(params.get("offset") ?? 0);
  const [text, setText] = useState(params.get("q") ?? "");

  function change(next: Record<string, string | string[]>) {
    const p = new URLSearchParams(params);
    p.delete("offset");
    for (const [k, v] of Object.entries(next)) {
      p.delete(k);
      for (const item of [v].flat()) if (item) p.append(k, item);
    }
    router.replace(`/transactions?${p}`);
  }

  useEffect(() => {
    if (text === (params.get("q") ?? "")) return;
    const timer = setTimeout(() => change({ q: text }), 250);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only typing should trigger a search
  }, [text]);

  const query = new URLSearchParams(params);
  query.set("limit", String(SIZE));
  const { data, error } = useApi<{ items: Transaction[]; total: number }>(`/transactions?${query}`, { refreshInterval: 5000 });
  const mayAdd = me?.roles.some((r) => r === "investor" || r === "operations_analyst");
  const filtered = states.length > 0 || params.get("q") || params.get("fund_code") || params.get("minimum");

  return (
    <>
      <PageHead title="Transactions" note={data && `${count(data.total)} ${filtered ? "match" : "in total"}`}>
        {mayAdd && <Button onClick={() => setAdding(true)}><Plus className="size-4" /> New subscription</Button>}
      </PageHead>
      <Card>
        <div className="grid gap-3 border-b border-line p-4 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_auto]">
          <label className="relative">
            <span className="sr-only">Search</span>
            <Search className="absolute top-3 left-3 size-4 text-faint" aria-hidden />
            <Input type="search" placeholder="Reference, investor or account" value={text} onChange={(e) => setText(e.target.value)} className="pl-9" />
          </label>
          <Select aria-label="State" value={states.length === 1 ? states[0] : states.length ? "several" : ""} onChange={(e) => change({ state: e.target.value })}>
            <option value="">All states</option>
            {states.length > 1 && <option value="several" disabled>{states.map(words).join(", ")}</option>}
            {ALL_STATES.map((s) => <option key={s} value={s}>{words(s)}</option>)}
          </Select>
          <Select aria-label="Fund" value={params.get("fund_code") ?? ""} onChange={(e) => change({ fund_code: e.target.value })}>
            <option value="">All funds</option>
            {funds?.map((f) => <option key={f.code} value={f.code}>{f.name}</option>)}
          </Select>
          <Select aria-label="Smallest commitment" value={params.get("minimum") ?? ""} onChange={(e) => change({ minimum: e.target.value })}>
            <option value="">Any size</option>
            {[100000, 250000, 1000000].map((n) => <option key={n} value={n}>{money(n)} or more</option>)}
          </Select>
          <Button look="ghost" disabled={!filtered} onClick={() => { setText(""); router.replace("/transactions"); }}>Clear</Button>
        </div>
        {error && <Problem error={error} />}
        {!data && !error && <Loading />}
        {data?.items.length === 0 && (
          <Empty title={filtered ? "No transactions match" : "No subscriptions yet"}>
            {filtered ? "Try a different state or clear the filters." : "Start one with New subscription."}
          </Empty>
        )}
        {!!data?.items.length && (
          <Table label="Transactions" head={["Reference", "Investor", "Fund", { label: "Commitment", right: true }, { label: "Due now", right: true }, "State", "Created"]}>
            {data.items.map((t) => (
              <Row key={t.id}>
                <Cell><Link href={`/transactions/${t.id}`} className="num font-semibold text-accent hover:underline">{t.reference}</Link></Cell>
                <Cell>{t.investor_name}<span className="num block text-muted">{t.investor_account}</span></Cell>
                <Cell>{t.fund_name}<span className="block text-muted">{words(t.asset_class)}</span></Cell>
                <Cell right className="font-medium">{money(t.commitment)}</Cell>
                <Cell right>{money(t.amount_due)}</Cell>
                <Cell><StateTag state={t.state} /></Cell>
                <Cell className="whitespace-nowrap text-muted">{day(t.created_at)}</Cell>
              </Row>
            ))}
          </Table>
        )}
        {data && data.total > SIZE && (
          <div className="num flex items-center justify-end gap-3 border-t border-line px-4 py-3 text-sm text-muted">
            {offset + 1} to {Math.min(offset + SIZE, data.total)} of {count(data.total)}
            <Button look="quiet" size="icon" aria-label="Previous page" disabled={offset === 0} onClick={() => change({ offset: String(Math.max(0, offset - SIZE)) })}><ChevronLeft className="size-4" /></Button>
            <Button look="quiet" size="icon" aria-label="Next page" disabled={offset + SIZE >= data.total} onClick={() => change({ offset: String(offset + SIZE) })}><ChevronRight className="size-4" /></Button>
          </div>
        )}
      </Card>
      {adding && <SubscribeDialog onClose={() => setAdding(false)} />}
    </>
  );
}

export default function Page() {
  return <Suspense><Transactions /></Suspense>;
}

"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAct } from "@/components/act";
import { Button, Dialog, Field, Input, Select } from "@/components/ui";
import { useApi } from "@/lib/api";
import { day, exactMoney, money, percent } from "@/lib/format";
import type { Fund, Investor, Transaction } from "@/lib/types";

export function SubscribeDialog({ fundCode, onClose }: { fundCode?: string; onClose: () => void }) {
  const { data: funds } = useApi<Fund[]>("/funds");
  const { data: investors } = useApi<Investor[]>("/investors");
  const act = useAct();
  const router = useRouter();
  const [form, setForm] = useState({ investor: "", fund: fundCode ?? "", amount: "", signed: false });
  const [key] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const open = funds?.filter((f) => f.window_open) ?? [];
  const fund = funds?.find((f) => f.code === form.fund);
  const who = investors?.find((i) => i.id === form.investor) ?? (investors?.length === 1 ? investors[0] : undefined);
  const amount = Number(form.amount || 0);
  const due = fund ? amount * Number(fund.initial_call_pct) : 0;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!who || !fund) return;
    setBusy(true);
    const row = await act<Transaction>("/transactions", {
      key,
      body: {
        investor_id: who.id, investor_account: who.accounts[0]!.number, fund_code: fund.code,
        commitment: form.amount, agreement_signed: form.signed,
      },
    });
    if (row && form.signed) await act(`/transactions/${row.id}/submit`, { key: `${key}-submit`, done: `${row.reference} submitted` });
    setBusy(false);
    if (row) router.push(`/transactions/${row.id}`);
  }

  return (
    <Dialog open onOpenChange={onClose} title="New subscription" description="A simulated order. The platform checks eligibility and reserves simulated cash.">
      <form onSubmit={submit} className="space-y-4">
        {(investors?.length ?? 0) > 1 && (
          <Field label="Investor">
            <Select required value={form.investor} onChange={(e) => setForm({ ...form, investor: e.target.value })}>
              <option value="">Choose an investor</option>
              {investors!.map((i) => <option key={i.id} value={i.id}>{i.legal_name}, {i.accounts[0]?.number}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Fund" hint={fund && `Open until ${day(fund.window_closes)}. Minimum ${money(fund.minimum_investment)}.`}>
          <Select required value={form.fund} onChange={(e) => setForm({ ...form, fund: e.target.value })}>
            <option value="">Choose a fund</option>
            {open.map((f) => <option key={f.code} value={f.code}>{f.name}</option>)}
          </Select>
        </Field>
        <Field label="Commitment in US dollars" hint={who?.cash && `${exactMoney(who.cash.available)} of simulated cash is available.`}>
          <Input required type="number" min="1" step="0.01" inputMode="decimal" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} className="num" />
        </Field>
        {fund && amount > 0 && (
          <p className="rounded-lg bg-raised px-3 py-2 text-sm">
            <span className="num font-semibold">{exactMoney(due)}</span> is due now, which is {percent(fund.initial_call_pct)} of
            the commitment. The rest is called later.
          </p>
        )}
        <label className="flex gap-2.5 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 accent-[var(--accent)]" checked={form.signed} onChange={(e) => setForm({ ...form, signed: e.target.checked })} />
          The investor signed the synthetic subscription agreement
        </label>
        <Button type="submit" className="w-full" disabled={busy}>{form.signed ? "Create and submit" : "Save as draft"}</Button>
      </form>
    </Dialog>
  );
}

"use client";

import { useState } from "react";
import { useAct } from "@/components/act";
import { PositionTable } from "@/components/positions";
import { Button, Card, Dialog, Empty, Field, Input, Loading, PageHead, Problem } from "@/components/ui";
import { useApi } from "@/lib/api";
import { compactMoney, money } from "@/lib/format";
import type { Me, Position } from "@/lib/types";

export default function Positions() {
  const { data, error } = useApi<Position[]>("/positions", { refreshInterval: 5000 });
  const { data: me } = useApi<Me>("/me");
  const [doing, setDoing] = useState<{ position: Position; kind: "CAPITAL_CALL" | "DISTRIBUTION" } | null>(null);
  if (error) return <Problem error={error} />;
  if (!data) return <Loading rows={8} />;
  const sum = (k: "committed" | "funded" | "current_value") => data.reduce((n, p) => n + Number(p[k]), 0);
  const calls = me?.roles.includes("settlement_officer");
  const pays = me?.roles.includes("finance_controller");
  return (
    <>
      <PageHead title="Positions" note={`${data.length} positions. ${compactMoney(sum("committed"))} committed, ${compactMoney(sum("funded"))} funded, ${compactMoney(sum("current_value"))} current value.`} />
      <Card>
        {data.length === 0 ? <Empty title="No positions yet">A position opens when a subscription settles.</Empty> : (
          <PositionTable rows={data} showInvestor action={calls || pays ? (p) => (
            <Button size="sm" look="quiet" disabled={calls && Number(p.unfunded) === 0} onClick={() => setDoing({ position: p, kind: calls ? "CAPITAL_CALL" : "DISTRIBUTION" })}>
              {calls ? "Call capital" : "Distribute"}
            </Button>
          ) : undefined} />
        )}
      </Card>
      {doing && <Activity {...doing} onClose={() => setDoing(null)} />}
    </>
  );
}

function Activity({ position: p, kind, onClose }: { position: Position; kind: "CAPITAL_CALL" | "DISTRIBUTION"; onClose: () => void }) {
  const act = useAct();
  const [amount, setAmount] = useState("");
  const [key] = useState(() => crypto.randomUUID());
  const call = kind === "CAPITAL_CALL";
  return (
    <Dialog open onOpenChange={onClose} title={call ? "Simulated capital call" : "Simulated distribution"} description={`${p.investor_name}, ${p.fund_name}`}>
      <form className="space-y-4" onSubmit={async (e) => {
        e.preventDefault();
        if (await act(`/positions/${p.id}/activity`, { key, body: { kind, amount }, done: "Sent to the ledger" })) onClose();
      }}>
        <Field label="Amount in US dollars" hint={call ? `${money(p.unfunded)} is still unfunded.` : "The position changes after the ledger posts."}>
          <Input autoFocus required type="number" min="0.01" step="0.01" max={call ? Number(p.unfunded) : undefined} value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Button type="submit" className="w-full">{call ? "Call capital" : "Distribute"}</Button>
      </form>
    </Dialog>
  );
}

"use client";

import { Bot, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useAct } from "@/components/act";
import { Button, Card, CardHead, Cell, Empty, Field, Loading, PageHead, Problem, Row, Select, StateTag, Table, TabList, TabPanel, Tabs, Textarea } from "@/components/ui";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count, exactMoney, money, moment, words } from "@/lib/format";
import type { Break, Me, Reconciliation, Sources } from "@/lib/types";

function outside(lines: Sources["bank"]): string | null {
  return lines?.length ? lines.map((l) => exactMoney(l.amount)).join(" and ") : null;
}

/** The five records that should agree, side by side. The one that differs stands out. */
function FiveSources({ sources, expected }: { sources: Sources; expected: string | null }) {
  const rows: [string, string, string | null, boolean][] = [
    ["Transaction", "Platform", sources.transaction ? exactMoney(sources.transaction) : null, false],
    ["Ledger", "Platform", sources.ledger ? exactMoney(sources.ledger) : null, false],
    ["Position", "Platform", sources.position ? exactMoney(sources.position) : null, false],
    ["Bank statement", "Outside", outside(sources.bank), !!expected && !!sources.bank?.some((l) => Number(l.amount) !== Number(expected))],
    ["Fund sponsor", "Outside", outside(sources.sponsor), !!expected && !!sources.sponsor?.some((l) => Number(l.amount) !== Number(expected))],
  ];
  return (
    <dl className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-5">
      {rows.map(([name, side, value, odd]) => (
        <div key={name} className={cn("bg-surface px-3 py-3", odd && "bg-bad-wash")}>
          <dt className="text-sm">{name}<span className="block text-xs text-muted">{side}</span></dt>
          <dd className={cn("num mt-1 font-semibold", odd && "text-bad", !value && "font-normal text-muted")}>{value ?? "No record"}</dd>
        </div>
      ))}
    </dl>
  );
}

const FITS: Record<string, string[]> = {
  AMOUNT_MISMATCH: ["SPONSOR_CORRECTION", "ACCEPT_DIFFERENCE"],
  DUPLICATE_EXTERNAL: ["DISCARD_EXTERNAL"],
  UNMATCHED_EXTERNAL: ["DISCARD_EXTERNAL"],
};

function BreakPanel({ b, me, resolutions }: { b: Break; me: Me; resolutions: Record<string, string> }) {
  const act = useAct();
  const options = FITS[b.type] ?? [];
  const [action, setAction] = useState(options[0] ?? "");
  const [note, setNote] = useState("");
  const operations = me.roles.some((r) => r === "operations_analyst" || r === "operations_manager");
  const controller = me.roles.includes("finance_controller");
  return (
    <Card>
      <CardHead title={`${b.number}: ${words(b.type).toLowerCase()}`} note={b.detail}><StateTag state={b.status} /></CardHead>
      <div className="space-y-5 px-5 pb-5">
        <FiveSources sources={b.sources} expected={b.expected} />
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          {b.difference && <span>Difference <span className="num font-semibold">{exactMoney(b.difference)}</span></span>}
          <span className="text-muted">Opened {moment(b.opened_at)}</span>
          {b.transaction_id && <Link className="num text-accent hover:underline" href={`/transactions/${b.transaction_id}`}>{b.transaction_reference}</Link>}
          <Button asChild look="quiet" size="sm" className="ml-auto"><Link href={`/assistant?ask=${encodeURIComponent(`Why did ${b.number} happen and what should we do?`)}`}><Bot className="size-4" /> Investigate with the assistant</Link></Button>
        </div>
        {b.note && (
          <div className="rounded-lg bg-raised p-4 text-sm">
            <p className="font-medium">{b.action && resolutions[b.action]}</p>
            <p>{b.note}</p>
            <p className="mt-1 text-muted">Proposed by {b.proposed_by}{b.decided_by && `, decided by ${b.decided_by} ${moment(b.decided_at)}`}</p>
          </div>
        )}
        {b.status === "OPEN" && operations && (options.length === 0 ? <p className="text-sm text-muted">This kind of break is not closed by hand. Find the missing or wrong record, then run matching again.</p> : (
          <form className="grid gap-4 border-t border-line pt-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); void act(`/reconciliation/breaks/${b.id}/proposal`, { body: { action, note }, done: "Resolution proposed" }); }}>
            <Field label="Resolution"><Select value={action} onChange={(e) => setAction(e.target.value)}>{options.map((o) => <option key={o} value={o}>{resolutions[o]}</option>)}</Select></Field>
            <Field label="What did you find?"><Textarea className="min-h-10" required minLength={5} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <Button type="submit" className="sm:col-span-2 sm:justify-self-start">Propose the resolution</Button>
          </form>
        ))}
        {b.status === "PROPOSED" && controller && (
          <div className="flex gap-2 border-t border-line pt-5">
            <Button onClick={() => act(`/reconciliation/breaks/${b.id}/decision`, { body: { approve: true }, done: `${b.number} resolved` })}>Approve the resolution</Button>
            <Button look="danger" onClick={() => act(`/reconciliation/breaks/${b.id}/decision`, { body: { approve: false }, done: "Returned to operations" })}>Return it</Button>
          </div>
        )}
        {b.status === "PROPOSED" && !controller && <p className="border-t border-line pt-4 text-sm text-muted">Waiting for a finance controller. The person who proposed a resolution cannot approve it.</p>}
      </div>
    </Card>
  );
}

function Screen() {
  const { data, error } = useApi<Reconciliation>("/reconciliation", { refreshInterval: 5000 });
  const { data: me } = useApi<Me>("/me");
  const wanted = useSearchParams().get("break");
  const [picked, setPicked] = useState<string | null>(wanted);
  const [busy, setBusy] = useState(false);
  const act = useAct();
  if (error) return <Problem error={error} />;
  if (!data || !me) return <Loading rows={8} />;
  const open = data.breaks.filter((b) => b.status !== "RESOLVED");
  const chosen = data.breaks.find((b) => b.id === picked) ?? open[0];
  const mayRun = me.roles.some((r) => ["operations_analyst", "operations_manager", "finance_controller"].includes(r));
  const total = (data.outcomes.MATCHED ?? 0) + (data.outcomes.BREAK ?? 0);
  return (
    <>
      <PageHead title="Reconciliation" note="Compares the transaction, ledger and position with what the bank and the fund sponsor report.">
        {mayRun && <Button disabled={busy} onClick={async () => { setBusy(true); await act("/reconciliation/runs", { done: "Matching finished" }); setBusy(false); }}><RefreshCw className={cn("size-4", busy && "animate-spin")} /> Run matching</Button>}
      </PageHead>
      <div className="mb-5 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-card sm:grid-cols-4">
        {[["Matched", count(data.outcomes.MATCHED ?? 0), total ? `of ${total} checked` : ""], ["Open breaks", count(open.filter((b) => b.status === "OPEN").length), "Need investigation"], ["Awaiting approval", count(open.filter((b) => b.status === "PROPOSED").length), "By a finance controller"], ["Resolved", count(data.resolved), "All time"]].map(([k, v, n]) => (
          <div key={k} className="bg-surface px-5 py-4"><p className="text-sm text-muted">{k}</p><p className="text-2xl font-semibold">{v}</p><p className="text-sm text-muted">{n}</p></div>
        ))}
      </div>
      <Tabs defaultValue="breaks">
        <Card className="mb-5">
          <TabList tabs={[{ value: "breaks", label: "Breaks", count: data.breaks.length }, { value: "matches", label: "Matches", count: data.matches.length }, { value: "runs", label: "Runs" }, { value: "files", label: "Files", count: data.files.length }]} />
          <TabPanel value="breaks">
            {data.breaks.length === 0 ? <Empty title="Everything matches">New differences appear here after each run.</Empty> : (
              <Table label="Breaks" head={["Break", "Transaction", "Problem", { label: "Expected", right: true }, { label: "Reported", right: true }, { label: "Difference", right: true }, "Status"]}>
                {data.breaks.map((b) => (
                  <Row key={b.id} className={cn(b.id === chosen?.id && "bg-raised")}>
                    <Cell><button onClick={() => setPicked(b.id)} aria-pressed={b.id === chosen?.id} className="num cursor-pointer font-semibold text-accent hover:underline">{b.number}</button></Cell>
                    <Cell className="num">{b.transaction_reference ?? "None"}</Cell><Cell>{words(b.type)}</Cell>
                    <Cell right>{money(b.expected)}</Cell><Cell right>{money(b.actual)}</Cell><Cell right>{money(b.difference)}</Cell><Cell><StateTag state={b.status} /></Cell>
                  </Row>
                ))}
              </Table>
            )}
          </TabPanel>
          <TabPanel value="matches">
            <Table label="Matches" head={["Transaction", "Result", { label: "Ledger", right: true }, { label: "Bank", right: true }, { label: "Sponsor", right: true }]}>
              {data.matches.map((m) => (
                <Row key={m.transaction_id + m.outcome}><Cell><Link href={`/transactions/${m.transaction_id}`} className="num font-semibold text-accent hover:underline">{m.reference}</Link></Cell><Cell><StateTag state={m.outcome === "BREAK" ? "EXCEPTION" : m.outcome} /></Cell><Cell right>{money(m.sources.ledger)}</Cell><Cell right>{outside(m.sources.bank) ?? "–"}</Cell><Cell right>{outside(m.sources.sponsor) ?? "–"}</Cell></Row>
              ))}
            </Table>
          </TabPanel>
          <TabPanel value="runs">
            <Table label="Runs" head={["Started", "By", { label: "Checked", right: true }, { label: "Matched", right: true }, { label: "In transit", right: true }, { label: "New breaks", right: true }]}>
              {data.runs.map((r) => <Row key={r.id}><Cell>{moment(r.started_at)}</Cell><Cell>{r.started_by === "system" ? "Schedule" : r.started_by}</Cell><Cell right>{r.checked}</Cell><Cell right>{r.matched}</Cell><Cell right>{r.in_transit}</Cell><Cell right>{r.breaks}</Cell></Row>)}
            </Table>
          </TabPanel>
          <TabPanel value="files">
            {data.files.length === 0 ? <Empty title="No statement files yet">Files dropped in the simulated SFTP folder are checked against their checksum, record count and total, then loaded.</Empty> : (
              <Table label="Files" head={["File", "Received", "Status", { label: "Records", right: true }, { label: "Control total", right: true }, "Problems"]}>
                {data.files.map((f) => <Row key={f.id}><Cell className="font-medium">{f.filename}</Cell><Cell className="text-muted">{moment(f.received_at)}</Cell><Cell><StateTag state={f.status} /></Cell><Cell right>{f.loaded_count} of {f.record_count}</Cell><Cell right>{money(f.control_total)}</Cell><Cell className="text-muted">{f.problems.join(" ") || "None"}</Cell></Row>)}
              </Table>
            )}
          </TabPanel>
        </Card>
        {chosen && <TabPanel value="breaks"><BreakPanel key={chosen.id + chosen.status} b={chosen} me={me} resolutions={data.resolutions} /></TabPanel>}
      </Tabs>
    </>
  );
}

export default function Page() {
  return <Suspense><Screen /></Suspense>;
}

"use client";

import { CheckCircle2, XCircle } from "lucide-react";
import { useAct } from "@/components/act";
import { Button, Card, CardHead, Cell, Empty, Loading, PageHead, Problem, Row, Table } from "@/components/ui";
import { useApi } from "@/lib/api";
import { ago, count, words } from "@/lib/format";
import type { ControlReport, Me, Operations } from "@/lib/types";

export default function OperationsPage() {
  const { data, error } = useApi<Operations>("/operations", { refreshInterval: 3000 });
  const { data: me } = useApi<Me>("/me");
  const mayReport = me?.roles.some((r) => ["auditor", "compliance_officer", "finance_controller"].includes(r));
  const { data: report } = useApi<ControlReport>(mayReport ? "/controls/report" : null);
  const act = useAct();
  if (error) return <Problem error={error} />;
  if (!data) return <Loading rows={8} />;
  const waiting = data.dead_letters.filter((d) => !d.replayed_at).length;
  return (
    <>
      <PageHead title="Operations" note="Health of the messages that carry every transaction." />
      <div className="mb-5 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-card lg:grid-cols-4">
        {[
          ["Waiting to publish", count(data.outbox_waiting), data.outbox_waiting ? `Oldest ${Math.round(data.oldest_waiting_seconds)} s` : "Outbox is clear"],
          ["Event handling, 95th percentile", data.event_p95_seconds === null ? "–" : `${data.event_p95_seconds} s`, "Last hour, target 5 s"],
          ["Repeats ignored", count(data.consumers.reduce((n, c) => n + c.duplicates_ignored, 0)), "Recognised by message ID"],
          ["Failed messages", count(waiting), waiting ? "Need a decision" : "None waiting"],
        ].map(([k, v, n]) => <div key={k} className="bg-surface px-5 py-4"><p className="text-sm text-muted">{k}</p><p className="text-2xl font-semibold">{v}</p><p className="text-sm text-muted">{n}</p></div>)}
      </div>
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[3fr_2fr]">
        <Card>
          <CardHead title="Consumers" note="Each context reads its own copy of the stream" />
          <Table label="Consumers" head={["Context", { label: "Handled", right: true }, { label: "Repeats ignored", right: true }, "Last message"]}>
            {data.consumers.map((c) => <Row key={c.name}><Cell className="font-medium">{words(c.name)}</Cell><Cell right>{count(c.handled)}</Cell><Cell right>{c.duplicates_ignored}</Cell><Cell className="text-muted">{ago(c.last)}</Cell></Row>)}
          </Table>
        </Card>
        <Card>
          <CardHead title="Service targets" note="Demonstration assumptions, not commitments" />
          <dl className="divide-y divide-line border-t border-line text-sm">{data.slo.map((s) => <div key={s.name} className="flex justify-between gap-4 px-5 py-2.5"><dt>{s.name}</dt><dd className="text-right text-muted">{s.target}</dd></div>)}</dl>
        </Card>
        <Card>
          <CardHead title="Failed messages" note="Kept after all retries, never dropped" />
          {data.dead_letters.length === 0 ? <Empty title="No failed messages">A message that fails every retry waits here for an operations manager.</Empty> : (
            <Table label="Failed messages" head={["Message", "Error", "Failed", ""]}>
              {data.dead_letters.map((d) => (
                <Row key={d.id}><Cell><span className="font-medium">{d.event_type}</span><span className="block text-muted">{words(d.consumer)}</span></Cell><Cell className="max-w-sm break-words text-muted">{d.error}</Cell><Cell className="whitespace-nowrap text-muted">{ago(d.failed_at)}</Cell>
                  <Cell right>{d.replayed_at ? <span className="text-muted">Replayed by {d.replayed_by}</span> : me?.roles.includes("operations_manager") && <Button size="sm" look="quiet" onClick={() => act(`/operations/dead-letters/${d.id}/replay`, { done: "Queued again" })}>Replay</Button>}</Cell></Row>
              ))}
            </Table>
          )}
        </Card>
        {report && (
          <Card>
            <CardHead title={report.title} note={report.notice} />
            <ul className="space-y-2.5 px-5 pb-5 text-sm">
              {report.checks.map((c) => <li key={c.control} className="flex gap-2.5">{c.passed ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-good" aria-label="Passed" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-bad" aria-label="Failed" />}{c.control}</li>)}
              {report.problems.map((p) => <li key={p} className="text-bad">{p}</li>)}
              <li className="text-muted">{report.transactions_checked} transactions checked just now.</li>
            </ul>
          </Card>
        )}
      </div>
    </>
  );
}

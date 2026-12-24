"use client";

import { CheckCircle2, Loader2, Play, XCircle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useAct } from "@/components/act";
import { Initials } from "@/components/shell";
import { Button, Card, Loading, PageHead, Problem } from "@/components/ui";
import { useApi } from "@/lib/api";
import type { ScenarioRun, Scenarios } from "@/lib/types";

const PEOPLE: Record<string, string> = {
  priya: "Priya Nair", marcus: "Marcus Bell", helena: "Helena Ortiz", tomas: "Tomas Lind", grace: "Grace Okafor",
  owen: "Owen Park", system: "Workflow engine", sponsor: "Fund sponsor", check: "Check",
};

export default function ScenariosPage() {
  const { data, error } = useApi<Scenarios>("/demo/scenarios", {
    refreshInterval: (d) => (d?.runs.some((r) => r.status === "RUNNING") ? 500 : 5000),
  });
  const act = useAct();
  const [picked, setPicked] = useState(1);
  if (error) return <Problem error={error} />;
  if (!data) return <Loading rows={8} />;
  const latest = (n: number) => data.runs.find((r) => r.number === n);
  const chosen = data.scenarios.find((s) => s.number === picked)!;
  const run = latest(picked);
  return (
    <>
      <PageHead title="Scenarios" note="Each one runs through the real API as the people who would do each step, then checks the outcome." />
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <Card className="overflow-hidden">
          <ol className="divide-y divide-line">
            {data.scenarios.map((s) => {
              const r = latest(s.number);
              return (
                <li key={s.number}>
                  <button onClick={() => setPicked(s.number)} aria-pressed={picked === s.number} className="flex w-full cursor-pointer gap-3 px-4 py-3.5 text-left hover:bg-raised aria-pressed:bg-raised">
                    <span className="num mt-0.5 w-4 font-display text-lg leading-none text-muted">{s.number}</span>
                    <span className="flex-1"><span className="font-semibold">{s.title}</span><span className="block text-sm text-muted">{s.summary}</span></span>
                    <Mark run={r} />
                  </button>
                </li>
              );
            })}
          </ol>
        </Card>
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
            <div>
              <h2 className="font-display text-xl font-medium">{chosen.title}</h2>
              <p className="text-sm text-muted">{run ? (run.status === "RUNNING" ? "Running now" : `${run.status === "PASSED" ? "Passed" : "Failed"} in ${run.seconds} seconds`) : "Not run yet"}{run?.transaction_id && <>, <Link className="num text-accent underline" href={`/transactions/${run.transaction_id}`}>{run.reference}</Link></>}</p>
            </div>
            <Button disabled={run?.status === "RUNNING"} onClick={() => act(`/demo/scenarios/${picked}/runs`)}><Play className="size-4" /> {run ? "Run again" : "Run"}</Button>
          </div>
          {!run ? <p className="px-5 py-12 text-center text-muted">{chosen.summary} Press Run to watch it happen.</p> : (
            <ol className="px-5 py-4" aria-live="polite">
              {run.steps.map((s, i) => (
                <li key={i} className="relative flex gap-3.5 pb-5 last:pb-0">
                  {i < run.steps.length - 1 && <span aria-hidden className="absolute top-8 bottom-0 left-4 w-0.5 -translate-x-1/2 bg-line" />}
                  {s.passed === null ? <Initials name={PEOPLE[s.actor] ?? s.actor} /> : <span className={`grid size-8 shrink-0 place-items-center rounded-full ${s.passed ? "bg-good-wash text-good" : "bg-bad-wash text-bad"}`}>{s.passed ? <CheckCircle2 className="size-4.5" aria-label="Check passed" /> : <XCircle className="size-4.5" aria-label="Check failed" />}</span>}
                  <div className="min-w-0 pt-1 text-sm">
                    <p><span className="font-semibold">{s.title}</span>{s.passed === null && <span className="text-muted"> {PEOPLE[s.actor]}</span>}</p>
                    {s.detail && <p className="max-w-[75ch] break-words text-muted">{s.detail}</p>}
                  </div>
                </li>
              ))}
              {run.status === "RUNNING" && <li className="flex items-center gap-3.5 pt-5 text-sm text-muted"><Loader2 className="mx-2 size-4 animate-spin" aria-hidden /> Working</li>}
            </ol>
          )}
        </Card>
      </div>
    </>
  );
}

function Mark({ run }: { run?: ScenarioRun }) {
  if (!run) return null;
  if (run.status === "RUNNING") return <Loader2 className="mt-0.5 size-4 animate-spin text-muted" aria-label="Running" />;
  return run.status === "PASSED" ? <CheckCircle2 className="mt-0.5 size-4 text-good" aria-label="Passed" /> : <XCircle className="mt-0.5 size-4 text-bad" aria-label="Failed" />;
}
